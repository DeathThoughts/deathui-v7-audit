"""The image editor of Afterlife (afterlife/erofs.py) on a small image from mkfs.erofs."""
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'afterlife'))
import erofs  # noqa: E402

BLOCK = erofs.BLOCK


def text(seed, lines):
    """Text that LZ4 makes about half as long, so that a piece of the image holds more than its own size."""
    numbers = random.Random(seed)
    return ''.join(f'line {i:06} has {numbers.randrange(10 ** 9):09} and {numbers.randrange(10 ** 6):06}\n' for i in range(lines)).encode()


@unittest.skipUnless(shutil.which('mkfs.erofs') and shutil.which('fsck.erofs'), 'erofs-utils is not installed')
class GraftTests(unittest.TestCase):
    def setUp(self):
        place = Path(tempfile.mkdtemp(prefix='erofs-test-'))
        self.addCleanup(shutil.rmtree, place)
        self.files = {'/app/first': text(1, 9000), '/app/second': text(2, 9000), '/code/old': text(3, 30000), '/etc/list': text(4, 40)}
        for path, data in self.files.items():
            file = place / 'tree' / path[1:]
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(data)
        self.path = place / 'image'
        # The same kind of image as the system's: LZ4 in pieces of up to 16 blocks.
        subprocess.run(['mkfs.erofs', '-zlz4hc,12', '-C65536', '-T1700000000', '--all-root', self.path, place / 'tree'], check=True, capture_output=True)
        self.before = self.path.read_bytes()

    def check(self, want):
        """The image has these files, is clean for fsck.erofs, and is as large as before. The answer: the changed blocks."""
        image = erofs.Image(self.path)
        self.addCleanup(image.file.close)
        held = {path: image.read(path) for path, nid in image.walk() if image.inode(nid).is_file}
        self.assertEqual(held, want)
        subprocess.run(['fsck.erofs', '--extract', self.path], check=True, capture_output=True)
        after = self.path.read_bytes()
        self.assertEqual(len(after), len(self.before))
        return [i // BLOCK for i in range(0, len(after), BLOCK) if after[i:i + BLOCK] != self.before[i:i + BLOCK]]

    def graft(self):
        graft = erofs.Graft(self.path)
        self.addCleanup(graft.image.file.close)
        return graft

    def place(self, path):
        image = erofs.Image(self.path)
        self.addCleanup(image.file.close)
        return image.extents(image.lookup(path))[0].block

    def test_an_edited_file_stays_where_it_is(self):
        place, old = self.place('/app/first'), self.files['/app/first']
        at = old.index(b'line 004500')
        new = old[:at] + b' ' * 40 + old[at + 40:]  # mkfs.erofs fills a piece to its end, so there is room for less only
        graft = self.graft()
        graft.edit('/app/first', new)
        graft.commit()
        changed = self.check({**self.files, '/app/first': new})
        self.assertEqual(self.place('/app/first'), place)
        self.assertTrue(0 < len(changed) <= erofs.PIECE, changed)

    def test_an_edit_that_does_not_fit_is_refused(self):
        old, graft = self.files['/app/first'], self.graft()
        for new, problem in ((old + b'\n', 'same length'),
                             (random.Random(5).randbytes(len(old)), 'does not fit'),  # needs more room than there is
                             (bytes(len(old)), 'does not fit')):  # needs so little that the kernel would not find it
            with self.assertRaisesRegex(ValueError, problem):
                graft.edit('/app/first', new)

    def test_the_files_behind_a_held_place_stay_where_they_are(self):
        """BUILD 1 put a small file first, and two big ones behind it. In the next one the small file and the first big one are
        longer. The second one still has to be at its place, and so has the beginning of the first."""
        big, other = text(6, 9000), text(8, 9000)  # several pieces each
        graft = self.graft()
        graft.replace('/etc/list', b'short\n')
        graft.replace('/app/first', big)
        graft.replace('/app/second', other)
        graft.remove('/code/old')
        graft.commit()
        first, second, old = self.place('/app/first'), self.place('/app/second'), self.path.read_bytes()
        self.path.write_bytes(self.before)
        graft, small, big = self.graft(), text(7, 400), big + text(9, 3000)
        graft.replace('/app/second', other)
        graft.replace('/etc/list', small)
        graft.replace('/app/first', big)
        graft.remove('/code/old')
        graft.commit(hold=(2, second - first))  # the short text and its inode, and the first big file
        self.assertEqual((self.place('/app/first'), self.place('/app/second')), (first, second))
        want = {'/app/first': big, '/app/second': other, '/etc/list': small}
        self.check(want)
        new = self.path.read_bytes()
        self.assertEqual(new[(first - 2) * BLOCK:first * BLOCK], bytes(2 * BLOCK))
        size = erofs.PIECE * BLOCK
        self.assertEqual(new[first * BLOCK:][:size], old[first * BLOCK:][:size])  # the pieces before the first change are the same
        self.assertEqual(new[second * BLOCK:][:size], old[second * BLOCK:][:size])


if __name__ == '__main__':
    unittest.main()
