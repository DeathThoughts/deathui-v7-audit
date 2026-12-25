"""Tries pack/to_sourceforge.sh on an SSH server of its own, with throwaway keys, and looks at the workflow that calls it.

The server needs sshd and rsync. Without them these tests are skipped, except in the workflow, which sets NO_SKIP."""
import getpass
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'pack/to_sourceforge.sh'
WORKFLOW = (ROOT / '.github/workflows/deathui9-sourceforge.yml').read_text()
SSHD = shutil.which('sshd') or shutil.which('sshd', path='/usr/sbin')
READY = SSHD and all(map(shutil.which, ('rsync', 'sftp', 'ssh-keygen', 'ssh-keyscan')))


def make_key(path, passphrase=''):
    subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', passphrase, '-f', path], check=True)
    return path


@unittest.skipUnless(READY or os.environ.get('NO_SKIP'), 'needs sshd and rsync')
class Upload(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.tmp)
        host, cls.key = make_key(cls.tmp / 'host'), make_key(cls.tmp / 'user')
        shutil.copy(f'{cls.key}.pub', cls.tmp / 'authorized')
        with socket.socket() as s:
            s.bind(('127.0.0.1', 0))
            cls.port = s.getsockname()[1]
        if os.geteuid() == 0:
            os.makedirs('/run/sshd', exist_ok=True)
        (cls.tmp / 'config').write_text(
            f'Port {cls.port}\nListenAddress 127.0.0.1\nHostKey {host}\nAuthorizedKeysFile {cls.tmp}/authorized\nPidFile none\n'
            'StrictModes no\nUsePAM no\nPermitRootLogin yes\nPasswordAuthentication no\nSubsystem sftp internal-sftp\n')
        server = subprocess.Popen([SSHD, '-D', '-e', '-f', cls.tmp / 'config'], stderr=subprocess.DEVNULL)
        cls.addClassCleanup(server.wait)
        cls.addClassCleanup(server.terminate)
        for _ in range(50):
            with socket.socket() as s:
                if s.connect_ex(('127.0.0.1', cls.port)) == 0:
                    break
            time.sleep(0.1)
        cls.pin = subprocess.run(['ssh-keygen', '-lf', f'{host}.pub'], check=True, capture_output=True, text=True).stdout.split()[1]

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(dir=self.tmp))
        (self.root / 'deathui').mkdir()
        self.there = self.root / 'deathui/DeathUI-9-Revived'
        self.zip = self.root / 'pack.zip'
        self.zip.write_bytes(os.urandom(3 << 20))

    def send(self, *args, key=None, **env):
        env = {**os.environ, 'SF_HOST': '127.0.0.1', 'SF_PORT': str(self.port), 'SF_ROOT': str(self.root), 'SF_PIN': self.pin,
               'SF_PAUSE': '0', 'TMPDIR': str(self.root), 'SOURCEFORGE_KEY': self.key.read_text() if key is None else key, **env}
        run = subprocess.run([SCRIPT, *(args or (getpass.getuser(), 'deathui', 'DeathUI-9-Revived', self.zip))],
                             env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(list(self.root.glob('tmp.*')), [], 'the private key stays behind')
        secret = self.key.read_text().splitlines()[1]
        self.assertNotIn(secret, run.stdout + run.stderr)
        return run

    # Ends a slow transfer in the middle.
    BREAK = '"$real" --bwlimit=1000 "$@" & sleep 0.8; kill $!; wait $!'

    def with_rsync(self, body):
        """Puts a script in front of rsync. In it, $n is the number of the call and $real is the real one."""
        folder = self.root / 'bin'
        folder.mkdir()
        (folder / 'rsync').write_text(f'#!/bin/bash\nreal={shutil.which("rsync")}\necho >> {folder}/calls\n'
                                      f'n=$(wc -l < {folder}/calls)\n{body}\n')
        (folder / 'rsync').chmod(0o755)
        return {'PATH': f'{folder}:{os.environ["PATH"]}'}

    def refused(self, run, words):
        self.assertEqual(run.returncode, 1, run.stdout + run.stderr)
        self.assertIn(words, run.stderr)

    def test_a_file_arrives_whole_and_its_link_is_named(self):
        text = self.root / 'README.txt'
        text.write_text('hello\n')
        run = self.send(getpass.getuser(), 'DeathUI', 'DeathUI-9-Revived', self.zip, text)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual((self.there / 'pack.zip').read_bytes(), self.zip.read_bytes())
        self.assertEqual(sorted(p.name for p in self.there.iterdir()), ['README.txt', 'pack.zip'])
        self.assertIn('https://sourceforge.net/projects/deathui/files/DeathUI-9-Revived/pack.zip/download', run.stdout)

    def test_a_key_from_a_windows_editor_works(self):
        self.assertEqual(self.send(key=self.key.read_text().replace('\n', '\r\n').rstrip()).returncode, 0)

    def test_a_transfer_that_breaks_off_goes_on(self):
        run = self.send(SF_PAUSE='1', **self.with_rsync(f'[ $n -gt 2 ] && exec "$real" "$@"\n{self.BREAK}'))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn('Try 2 broke off', run.stdout)
        # Only the try that finished prints its numbers. It found the first part of the file on the server.
        self.assertGreater(float(re.search(r'Matched data: ([\d.]+)', run.stdout)[1]), 0)
        self.assertEqual([p.name for p in self.there.iterdir()], ['pack.zip'])

    def test_half_a_file_never_has_the_name_of_the_whole_one(self):
        self.zip.write_bytes(os.urandom(12 << 20))  # more than six short tries can send, because each one continues
        self.refused(self.send(**self.with_rsync(self.BREAK)), 'broke off six times')
        self.assertTrue([p for p in self.there.rglob('*') if p.is_file()], 'nothing was ever sent')
        self.assertFalse((self.there / 'pack.zip').exists())

    def test_a_project_that_is_not_there_is_refused(self):
        self.refused(self.send(getpass.getuser(), 'other', 'DeathUI-9-Revived', self.zip), 'does not let')

    def test_other_bytes_on_the_server_are_noticed(self):
        run = self.send(**self.with_rsync(f'"$real" "$@"; code=$?\n[ $n = 1 ] && printf x >> {self.there}/pack.zip\nexit $code'))
        self.refused(run, 'other bytes')
        self.assertNotIn('/download', run.stdout)

    def test_wrong_keys_are_refused_before_anything_is_sent(self):
        stranger = make_key(self.root / 'stranger').read_text()
        locked = make_key(self.root / 'locked', 'secret').read_text()
        for key, words in (('', 'holds the private key'), (Path(f'{self.key}.pub').read_text(), 'not a private key'),
                           (locked, 'not a private key'), (stranger, 'does not let')):
            with self.subTest(words):
                self.refused(self.send(key=key), words)
        self.refused(self.send(SF_PIN='SHA256:other'), 'shows the host key')
        self.assertFalse(self.there.exists())

    def test_names_that_do_not_belong_in_a_path_are_refused(self):
        for args in (('-oProxyCommand=x', 'deathui', 'f'), ('user', '../x', 'f'), ('user', 'deathui', '../f'), ('user', 'deathui', 'a b')):
            with self.subTest(args):
                self.refused(self.send(*args, self.zip), 'this is not')


class Workflow(unittest.TestCase):
    def test_only_a_manual_run_sends_and_sees_the_key(self):
        check, upload = WORKFLOW.split('\n  upload:\n')
        self.assertIn("    if: github.event_name == 'workflow_dispatch'\n", upload)
        self.assertNotIn('secrets.', check)
        self.assertEqual(upload.count('secrets.'), 1)
        for script in re.findall(r'run: \|\n((?: {10}.*\n)+)', WORKFLOW):
            self.assertNotIn('${{', script)

    def test_it_sends_the_zip_that_the_documents_name(self):
        digest, = re.findall(r'SHA256: ([0-9a-f]{64})', WORKFLOW)
        artifact, = re.findall(r"ARTIFACT: '(\d+)'", WORKFLOW)
        pack = (ROOT / 'docs/AFTERLIFE.md').read_text().split('\n## The pack\n')[1].split('\n**Experimental')[0]
        self.assertIn(digest, pack)
        self.assertIn(f'/artifacts/{artifact}.zip', pack)


if __name__ == '__main__':
    unittest.main()
