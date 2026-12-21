import os
from pathlib import Path
import stat
import sys
import tempfile
from types import SimpleNamespace
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import a55x_selector_smoke as smoke
from a55x_vendor_boot import CpioEntry


def regular(data=b'', mode=0o644):
    return CpioEntry(stat.S_IFREG | mode, data)


def directory(mode=0o755):
    return CpioEntry(stat.S_IFDIR | mode, b'')


def symlink(target):
    return CpioEntry(stat.S_IFLNK | 0o777, target.encode())


class UnpackTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name) / 'root'
        self.root.mkdir()
        self.outside = Path(work.name) / 'outside'
        self.outside.mkdir()

    def test_refuses_an_entry_below_an_archive_symlink(self):
        # The smoke test runs as root, so this would otherwise write outside the ramdisk.
        entries = [('lib', symlink(str(self.outside))), ('lib/planted', regular(b'x'))]
        with self.assertRaisesRegex(ValueError, 'symlink'):
            smoke.unpack(entries, self.root)
        self.assertEqual(list(self.outside.iterdir()), [])

    def test_later_entries_replace_earlier_ones(self):
        entries = [
            ('a', regular(b'first')),
            ('a', symlink('b')),
            ('d', directory(0o700)),
            ('d', directory(0o755)),
            ('d/f', regular(b'kept', 0o755)),
            ('dev', CpioEntry(stat.S_IFCHR | 0o600, b'')),
        ]
        merged, skipped = smoke.unpack(entries, self.root)
        self.assertEqual(os.readlink(self.root / 'a'), 'b')
        self.assertEqual(stat.S_IMODE((self.root / 'd').stat().st_mode), 0o755)
        self.assertEqual((self.root / 'd/f').read_bytes(), b'kept')
        self.assertEqual(stat.S_IMODE((self.root / 'd/f').stat().st_mode), 0o755)
        self.assertEqual(skipped, ['dev'])
        self.assertEqual(merged['a'], symlink('b'))
        self.assertEqual(smoke.regular_file(merged, 'd/f'), smoke.sha(b'kept'))
        self.assertIsNone(smoke.regular_file(merged, 'a'))

    def test_creates_missing_parents_and_refuses_a_file_parent(self):
        smoke.unpack([('x/y/z', regular(b'z'))], self.root)
        self.assertEqual((self.root / 'x/y/z').read_bytes(), b'z')
        with self.assertRaisesRegex(ValueError, 'not a directory'):
            smoke.unpack([('x/y/z/w', regular(b'w'))], self.root)

    def test_place_replaces_a_link_instead_of_writing_through_it(self):
        victim = self.outside / 'victim'
        victim.write_bytes(b'host file')
        (self.root / 'init').symlink_to(victim)
        smoke.place(self.root, 'init', b'stub')
        self.assertEqual(victim.read_bytes(), b'host file')
        self.assertFalse((self.root / 'init').is_symlink())
        self.assertEqual((self.root / 'init').read_bytes(), b'stub')
        (self.root / 'dir').mkdir()
        with self.assertRaisesRegex(ValueError, 'directory'):
            smoke.place(self.root, 'dir', b'stub')


class ImageTests(unittest.TestCase):
    def test_rdinit_from_bootconfig_or_cmdline(self):
        path = '/first_stage_ramdisk/system/bin/a55x_module_init'
        image = SimpleNamespace(bootconfig=f'buildtime_bootconfig=enable\nkernel.rdinit = "{path}"\n'.encode(),
                                cmdline='')
        self.assertEqual(smoke.rdinit_path(image), path)
        self.assertEqual(smoke.rdinit_path(SimpleNamespace(bootconfig=b'', cmdline=f'quiet rdinit={path}')), path)
        self.assertIsNone(smoke.rdinit_path(SimpleNamespace(bootconfig=b'androidboot.x=1\n', cmdline='')))
        with self.assertRaisesRegex(ValueError, 'conflicting'):
            smoke.rdinit_path(SimpleNamespace(bootconfig=f'kernel.rdinit={path}\n'.encode(),
                                              cmdline='rdinit=/other'))

    def test_aarch64_elf_check(self):
        header = bytearray(64)
        header[:6] = b'\x7fELF\x02\x01'
        header[18:20] = (183).to_bytes(2, 'little')
        self.assertTrue(smoke.is_aarch64_elf(bytes(header)))
        header[18:20] = (62).to_bytes(2, 'little')
        self.assertFalse(smoke.is_aarch64_elf(bytes(header)))
        self.assertFalse(smoke.is_aarch64_elf(b'#!/bin/sh\n'))

    def test_new_kernel_lines_after_a_rotation(self):
        self.assertEqual(smoke.new_lines(['a'], ['a', 'b']), ['b'])
        self.assertEqual(smoke.new_lines(['x', 'a'], ['a', 'b']), ['a', 'b'])
        self.assertIsNone(smoke.new_lines(None, ['a']))


if __name__ == '__main__':
    unittest.main()
