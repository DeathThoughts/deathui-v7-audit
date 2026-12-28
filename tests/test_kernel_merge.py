from pathlib import Path
import os
import re
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import kernel_merge  # noqa: E402

CONFLICT = 'a\n<<<<<<< ours\nx\n||||||| base\ny\n=======\nz\n>>>>>>> lts\nb\n'


class Resolve(unittest.TestCase):
    def test_choices(self):
        for choice, middle in (('ours', 'x'), ('lts', 'z'), ('both', 'x\nz'), ('bothr', 'z\nx'), ('\nq\n', 'q')):
            self.assertEqual(kernel_merge.resolve('f', CONFLICT, [choice]), f'a\n{middle}\nb\n')
        self.assertEqual(kernel_merge.resolve('f', CONFLICT, ['']), 'a\nb\n')

    def test_hunk_count_and_edits_are_checked(self):
        with self.assertRaises(SystemExit):
            kernel_merge.resolve('f', CONFLICT, ['ours', 'lts'])
            with self.assertRaises(SystemExit):  # a misspelt name is not a line of code
                kernel_merge.resolve('f', CONFLICT, ['sam', 'lts'])
        with self.assertRaises(SystemExit):
            kernel_merge.edit('f', 'aa', [('a', 'b')])
        self.assertEqual(kernel_merge.edit('f', 'ab', [('a', 'c')]), 'cb')
        self.assertEqual(kernel_merge.edit('f', 'aa', [('a', 'b', 2)]), 'bb')


class Merge(unittest.TestCase):
    def test_a_whole_merge_on_a_small_repository(self):
        with tempfile.TemporaryDirectory() as work:
            repo = Path(work) / 'repo'
            env = {'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@invalid', 'GIT_COMMITTER_NAME': 't',
                   'GIT_COMMITTER_EMAIL': 't@invalid'}

            def git(*args):
                return kernel_merge.git(repo, *args, env=env).decode().strip()

            def commit(files, parent=None):
                if parent:
                    git('read-tree', parent)
                    git('checkout-index', '-a', '-f')
                for name, text in files.items():
                    path = repo / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(text)
                git('add', '-A')
                tree = git('write-tree')
                return git('commit-tree', tree, *(['-p', parent] if parent else []), '-m', 'c')

            subprocess.run(['git', 'init', '-q', str(repo)], check=True)
            base = commit({'c.c': 'one\ntwo\nthree\n', 'gone': 'old\n', 'hub.h': 'struct s;\n', 'list': 'a\n'})
            lts = commit({'c.c': 'one\nTWO\nthree\n', 'gone': 'new\n'}, base)
            (repo / 'gone').unlink()
            (repo / 'list').unlink()
            device = commit({'c.c': 'one\n2\nthree\n'}, None)
            pins = {'base': {'commit': base}, 'lts': {'commit': lts}, 'device': {'commit': device}}
            tree, conflicted = kernel_merge.merge(repo, pins)
            self.assertEqual(sorted(conflicted), ['c.c', 'gone'])
            with self.assertRaises(SystemExit):
                kernel_merge.settle(repo, pins, tree, conflicted, {'c.c': ['both']}, {})
            final = kernel_merge.settle(repo, pins, tree, conflicted, {'c.c': ['both'], 'gone': 'delete'},
                                        {'hub.h': [('struct s;', 'struct s { int x; };')]}, ['list'])
            out = Path(work) / 'out'
            kernel_merge.extract(repo, final, out)
            self.assertEqual((out / 'c.c').read_text(), 'one\n2\nTWO\nthree\n')
            self.assertEqual((out / 'hub.h').read_text(), 'struct s { int x; };\n')
            self.assertFalse((out / 'gone').exists())
            self.assertEqual((out / 'list').read_text(), 'a\n')  # taken back from upstream

    def test_fetch_gets_the_three_commits_and_leaves_nothing_running(self):
        with tempfile.TemporaryDirectory() as work:
            work = Path(work)
            env = {'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@invalid', 'GIT_COMMITTER_NAME': 't',
                   'GIT_COMMITTER_EMAIL': 't@invalid'}
            pins = {}
            for part in ('base', 'device', 'lts'):
                source = work / part
                subprocess.run(['git', 'init', '-q', str(source)], check=True)
                (source / 'name').write_text(part)
                kernel_merge.git(source, 'add', 'name')
                kernel_merge.git(source, 'commit', '-q', '-m', 'c', env=env)
                pins[part] = {'repo': source.as_uri(), 'commit': kernel_merge.rev(source, 'HEAD')}
            log = work / 'trace'
            with unittest.mock.patch.dict(os.environ, GIT_TRACE=str(log)):
                kernel_merge.fetch(work / 'repo', pins)
            for part in pins:
                self.assertEqual(kernel_merge.git(work / 'repo', 'show', f'{pins[part]["commit"]}:name').decode(), part)
            # Git's own tidying in the background changes the list of shallow commits under the next fetch.
            self.assertNotRegex(log.read_text(), r'maintenance run|gc --auto')


class LockWords(unittest.TestCase):
    def test_the_kernel_and_the_system_give_a_word_the_same_number(self):
        """The system of BUILD 2 repairs the same fault (UsbHook), and a phone can have both repairs."""
        scope = {}
        exec(kernel_merge.RESOLUTIONS.read_text(), scope)
        code = ''.join(after for _, after in scope['E']['drivers/base/core.c'])
        kernel = dict(re.findall(r'\{ "(\w+)", "(\d)" \}', code))
        java = (ROOT / 'afterlife/java/services/com/deathui/afterlife/hooks/UsbHook.java').read_text()
        system, words = {}, []
        for word, number in re.findall(r'case "(\w+)":|return "(\d)";', java):
            if word:
                words.append(word)
            else:
                system.update(dict.fromkeys(words, number))
                words = []
        self.assertEqual(kernel, system)
        self.assertEqual(len(kernel), 4)


if __name__ == '__main__':
    unittest.main()
