"""The name of the kernel and of its root managers, in the places that show them."""
import json
from pathlib import Path
import subprocess
import unittest

KERNEL = Path(__file__).resolve().parents[1] / 'kernel'
PINS = json.loads((KERNEL / 'pins.json').read_text(encoding='utf-8'))


class Name(unittest.TestCase):
    def test_the_version_line_is_plain(self):
        """A kernel takes the version of a module up to the first space, and the build scripts use it unquoted."""
        release = PINS['lts_version'] + PINS['release_suffix']
        self.assertRegex(release, r'^6\.1\.\d+-android14-11-[A-Za-z0-9.-]+$')
        self.assertLessEqual(len(release), 64)

    def test_the_recovery_shows_the_name(self):
        script = KERNEL / 'anykernel.sh'
        name = [line for line in script.read_text(encoding='utf-8').splitlines() if line.startswith('kernel.string=')]
        self.assertEqual(len(name), 1)
        self.assertTrue(name[0].startswith(f'kernel.string={PINS["name"]} '), name)
        self.assertTrue(name[0].endswith(', @MANAGER@'), name)
        # The properties stand between single quotes, so a straight apostrophe in the name would end them.
        subprocess.run(['sh', '-n', str(script)], check=True)

    def test_every_root_manager_is_pinned(self):
        *managers, last = PINS['managers']
        self.assertEqual([manager['zip'] for manager in managers], ['KSUNext', 'KernelSU', 'SukiSU'])
        # The last zip has no root: nothing to fetch, and no app.
        self.assertEqual(last, {'zip': 'NoRoot', 'name': 'no root'})
        for manager in managers:
            self.assertRegex(manager['commit'], r'^[0-9a-f]{40}$')
            self.assertRegex(manager['name'], r'^[A-Za-z ]+ v[0-9.]+$')
            self.assertTrue(manager['app'].startswith(manager['repo'] + '/releases/download/v'), manager['app'])
            self.assertTrue(manager['app'].endswith('.apk'), manager['app'])
            self.assertIn(manager['name'].split()[-1], manager['app'])
            self.assertGreaterEqual(manager['driver'], 30000)


if __name__ == '__main__':
    unittest.main()
