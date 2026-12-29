import contextlib
import gzip
import hashlib
import io
from pathlib import Path
import shutil
import stat
import struct
import sys
import tempfile
import unittest
from unittest import mock
import zipfile


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT / 'recovery/a55x'))
sys.path.insert(0, str(ROOT / 'tests'))
import a55x_vendor_boot as vendor_boot
import build_image
from test_a55x_vendor_boot import PAGE, cpio_entry, pad


DTB = b'stock dtb'
BOOTCONFIG = b'androidboot.em.model=SM-A556B\n'


def lz4_legacy(data):
    """One legacy frame holding a single literal-only block, so the fixtures need no encoder."""
    rest = len(data) - 15
    length = bytes([15 << 4]) + b'\xff' * (rest // 255) + bytes([rest % 255]) if rest >= 0 else bytes([len(data) << 4])
    return vendor_boot.LZ4_LEGACY + struct.pack('<I', len(length + data)) + length + data


def archive(**files):
    entries = [cpio_entry(path, data) for path, data in files.items()]
    return lz4_legacy(b''.join(entries) + cpio_entry('TRAILER!!!'))


def vendor_boot_image(platform, dlkm, recovery, trailer=b''):
    payloads = ((1, b'', platform), (3, b'dlkm', dlkm), (2, b'recovery', recovery))
    table = b''
    offset = 0
    for kind, name, data in payloads:
        table += vendor_boot.FRAGMENT.pack(len(data), offset, kind, name, *range(16))
        offset += len(data)
    header = struct.pack('<8s5I2048sI16sIIQ4I', b'VNDRBOOT', 4, PAGE, 0x10000000, 0x11000000, offset,
                         b'bootconfig', 0x10000100, b'SRPWK16A010', 2128, len(DTB), 0x12000000,
                         len(table), len(payloads), vendor_boot.FRAGMENT.size, len(BOOTCONFIG))
    ramdisk = b''.join(data for _, _, data in payloads)
    return b''.join(pad(part) for part in (header, ramdisk, DTB, table, BOOTCONFIG)) + trailer


STOCK_PLATFORM = {'first_stage_ramdisk/fstab': b'stock fstab', 'lib/firmware/same.bin': b'same'}
STOCK_DLKM = {'lib/modules/scsc_mx.ko': b'stock scsc_mx'}


def stock_image(trailer=b''):
    return vendor_boot_image(archive(**STOCK_PLATFORM), archive(**STOCK_DLKM),
                             archive(**{'system/bin/recovery': b'stock recovery'}), trailer)


def tree_image(recovery, platform=None):
    files = {'first_stage_ramdisk/fstab': b'tree fstab', 'lib/firmware/same.bin': b'same', 'extra': b'tree only'}
    return vendor_boot_image(platform or archive(**files), archive(**STOCK_DLKM), recovery)


class AssembleTests(unittest.TestCase):
    def test_stock_recovery_gives_the_stock_image_back(self):
        # The OEM trailer after the bootconfig is dropped: the CI adds an AVB footer there.
        data = stock_image(b'SignerVer03 example')
        stock = vendor_boot.parse_image(data)
        rebuilt = build_image.assemble(stock, build_image.recovery_fragment(stock))
        self.assertEqual(rebuilt, stock_image())

    def test_only_the_recovery_and_its_size_change(self):
        stock = vendor_boot.parse_image(stock_image())
        recovery = archive(**{'system/bin/recovery': b'a longer CI recovery binary' * 200})
        built = build_image.recovery_fragment(vendor_boot.parse_image(tree_image(recovery)))
        result = vendor_boot.parse_image(build_image.assemble(stock, built))
        changed = [index for index in range(len(stock.header)) if stock.header[index] != result.header[index]]
        self.assertTrue(changed and all(24 <= index < 28 for index in changed), changed)
        self.assertEqual([(f.kind, f.name, f.board_id) for f in result.fragments],
                         [(f.kind, f.name, f.board_id) for f in stock.fragments])
        self.assertEqual([f.data for f in result.fragments[:2]], [f.data for f in stock.fragments[:2]])
        self.assertEqual(result.fragments[2].data, recovery)
        self.assertEqual((result.dtb, result.bootconfig), (DTB, BOOTCONFIG))

    def test_refuse_another_compression(self):
        # The kernel of these phones fails when the fragments mix compressions.
        stock = vendor_boot.parse_image(stock_image())
        recovery = vendor_boot.Fragment('recovery', 2, tuple(range(16)), vendor_boot.ZSTD + b'data', 0)
        with self.assertRaisesRegex(ValueError, 'LZ4 legacy'):
            build_image.assemble(stock, recovery)


def ramdisk(files):
    """The CPIO archive of a recovery ramdisk that lists its own files, as AERA's build writes it."""
    names = [*files, 'ramdisk-files.txt', 'ramdisk-files.sha256sum']
    listed = ''.join(f'{name}\n' for name in names).encode()
    sums = [(files | {'ramdisk-files.txt': listed}).get(name) for name in names]
    sums = ''.join(f'{hashlib.sha256(data).hexdigest()}  ./{name}\n'
                   for name, data in zip(names, sums) if data is not None).encode()
    entries = [cpio_entry(name, data) for name, data in files.items()]
    entries += [cpio_entry('ramdisk-files.txt', listed), cpio_entry('ramdisk-files.sha256sum', sums)]
    return pad(b''.join(entries) + cpio_entry('TRAILER!!!'), 256)


class TrimTests(unittest.TestCase):
    FILES = {'system/bin/7za': b'archiver', 'system/bin/recovery': b'recovery!', 'twres/fonts/cjk.ttf': b'font',
             'init.rc': b'service'}

    def test_nothing_else_changes(self):
        kept = {name: data for name, data in self.FILES.items() if name in ('system/bin/recovery', 'init.rc')}
        self.assertEqual(build_image.trim(ramdisk(self.FILES), ['twres/fonts/cjk.ttf', 'system/bin/7za']), ramdisk(kept))
        self.assertEqual(build_image.trim(ramdisk(self.FILES), []), ramdisk(self.FILES))

    def test_owner_mode_and_padding_are_copied(self):
        fields = [7, stat.S_IFREG | 0o755, 0, 2000, 1, 9, 5, 1, 2, 3, 4, len('system/bin/sh') + 1, 0]
        entry = b'070701' + ''.join(f'{value:08x}' for value in fields).encode() + b'system/bin/sh\0'
        entry = pad(entry, 4) + b'shell\0\0\0'
        data = pad(cpio_entry('system/bin/7za', b'archiver') + entry + cpio_entry('TRAILER!!!'), 256)
        self.assertEqual(build_image.trim(data, ['system/bin/7za']), pad(entry + cpio_entry('TRAILER!!!'), 256))

    def test_refuse_a_list_that_does_not_fit_the_ramdisk(self):
        # A file that is gone from the sources, or a link that would be left without its target.
        with self.assertRaisesRegex(ValueError, "not in the recovery ramdisk: .'system/bin/zip'"):
            build_image.trim(ramdisk(self.FILES), ['system/bin/7za', 'system/bin/zip'])
        data = (cpio_entry('system', mode=stat.S_IFDIR | 0o755) + cpio_entry('sbin/magiskboot', b'tool') +
                cpio_entry('system/bin/magiskboot', b'/sbin/magiskboot', stat.S_IFLNK | 0o777) +
                cpio_entry('system/bin/mb', b'../../sbin/magiskboot', stat.S_IFLNK | 0o777) + cpio_entry('TRAILER!!!'))
        for left_out in (['sbin/magiskboot'], ['sbin/magiskboot', 'system/bin/mb']):
            with self.subTest(left_out=left_out), self.assertRaisesRegex(ValueError, 'links to files .*magiskboot'):
                build_image.trim(data, left_out)
        self.assertEqual(build_image.trim(data, ['sbin/magiskboot', 'system/bin/mb', 'system/bin/magiskboot']),
                         pad(cpio_entry('system', mode=stat.S_IFDIR | 0o755) + cpio_entry('TRAILER!!!'), 256))
        with self.assertRaisesRegex(ValueError, 'only files and links'):
            build_image.trim(data, ['system'])

    def test_refuse_a_second_archive(self):
        # What follows the first archive would be dropped without a word.
        with self.assertRaisesRegex(ValueError, 'more than one CPIO archive'):
            build_image.trim(ramdisk(self.FILES) + ramdisk({'more': b'data'}), [])

    def test_the_repository_list_names_only_programs_and_fonts(self):
        # Leaving a library out would stop the programs linked to it.
        paths = build_image.left_out_paths(build_image.AERA_LEFT_OUT)
        self.assertTrue(paths)
        self.assertEqual(len(paths), len(set(paths)))
        for path in paths:
            self.assertRegex(path, r'^(sbin|system/bin|twres/fonts)/[^/]+$')
            self.assertNotIn(Path(path).name, ('recovery', 'init', 'sh', 'linker64', 'adbd', 'fastbootd', 'busybox'))


@unittest.skipUnless(shutil.which('lz4'), 'lz4 executable is unavailable')
class RepackTests(unittest.TestCase):
    def repack(self, recovery, platform=None, flavor='hdeath', left_out=''):
        with tempfile.TemporaryDirectory() as work:
            work = Path(work)
            image = work / 'vendor_boot-build.img'
            (work / 'stock').mkdir()
            (work / 'stock/vendor_boot.img').write_bytes(stock_image(b'SignerVer03 example'))
            image.write_bytes(tree_image(recovery, platform))
            (work / 'left_out.txt').write_text(left_out)
            output = io.StringIO()
            argv = ['build_image.py', 'repack', 'SM-A556B', flavor, str(work / 'stock'), '/dev/null', str(image)]
            try:
                with mock.patch.object(sys, 'argv', argv), contextlib.redirect_stdout(output), \
                        mock.patch.object(build_image, 'AERA_LEFT_OUT', work / 'left_out.txt'):
                    build_image.main()
            except ValueError:
                # A refused recovery must not leave a repacked image behind.
                self.assertEqual(image.read_bytes(), tree_image(recovery, platform))
                raise
            return vendor_boot.parse_image(image.read_bytes()), output.getvalue().splitlines()

    def test_repack_keeps_stock_and_lists_what_it_replaced(self):
        recovery = archive(**{'system/bin/recovery': b'CI recovery'})
        result, lines = self.repack(recovery)
        stock = vendor_boot.parse_image(stock_image())
        self.assertEqual([f.data for f in result.fragments], [f.data for f in stock.fragments[:2]] + [recovery])
        self.assertEqual(lines, ['not in stock  platform:extra',
                                 'differs from stock  platform:first_stage_ramdisk/fstab'])

    def test_aera_leaves_out_the_listed_files(self):
        files = {'system/bin/recovery': b'CI recovery' * 99, 'system/bin/7za': b'archiver'}
        result, lines = self.repack(lz4_legacy(ramdisk(files)), flavor='aera',
                                    left_out='# why\n\nsystem/bin/7za\n')
        self.assertEqual(vendor_boot.fragment_archive(result.fragments[2]),
                         ramdisk({'system/bin/recovery': b'CI recovery' * 99}))
        self.assertEqual(result.fragments[2].data[:4], vendor_boot.LZ4_LEGACY)
        self.assertEqual(lines[0], 'left out  recovery:system/bin/7za (8 bytes)')
        self.assertEqual(len(lines), 3)

    def test_a_fragment_that_cannot_be_listed_does_not_fail_the_repack(self):
        recovery = archive(**{'system/bin/recovery': b'CI recovery'})
        result, lines = self.repack(recovery, platform=gzip.compress(b'tree platform'))
        self.assertEqual(result.fragments[0].data, archive(**STOCK_PLATFORM))
        self.assertEqual(lines, ["not listed  platform: unrecognized compression for fragment ''"])

    def test_refuse_nuker_and_its_callers(self):
        for path, data in (('system/bin/nuker.sh', b'#!/system/bin/sh\n'),
                           ('system/bin/decrypt', b'#!/system/bin/sh\n/system/bin/nuker.sh\n')):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, 'unexpected recovery ramdisk'):
                self.repack(archive(**{'system/bin/recovery': b'CI recovery', path: data}))

    def test_refuse_a_ramdisk_without_a_recovery(self):
        with self.assertRaisesRegex(ValueError, 'unexpected recovery ramdisk'):
            self.repack(archive(**{'system/bin/sh': b'shell'}))


class UnpackStockTests(unittest.TestCase):
    def unpack(self, members, partitions, **changes):
        with tempfile.TemporaryDirectory() as work:
            work = Path(work)
            stock_zip = work / 'stock.zip'
            with zipfile.ZipFile(stock_zip, 'w') as target:
                for name, data in members.items():
                    target.writestr(name, data)
            pins = {name: {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
                    for name, data in (('vendor_boot', b'boot'), ('vendor', b'vendor'))}
            for name, change in changes.items():
                pins[name].update(change)
            profile = {'stock_archive_sha256': build_image.digest(stock_zip), 'stock': pins}
            build_image.unpack_stock(stock_zip, profile, work / 'out', partitions)
            return {path.name: path.read_bytes() for path in (work / 'out').iterdir()}

    def test_slot_a_name_is_written_under_the_partition_name(self):
        files = self.unpack({'AP/vendor_boot.img': b'boot', 'AP/vendor_a.img': b'vendor'}, ['vendor_boot', 'vendor'])
        self.assertEqual(files, {'vendor_boot.img': b'boot', 'vendor.img': b'vendor'})

    def test_refuse_a_file_that_differs_from_its_pin(self):
        members = {'vendor_boot.img': b'boot'}
        with self.assertRaisesRegex(ValueError, 'unexpected size'):
            self.unpack(members, ['vendor_boot'], vendor_boot={'bytes': 5})
        with self.assertRaisesRegex(ValueError, 'SHA-256 differs'):
            self.unpack(members, ['vendor_boot'], vendor_boot={'sha256': '0' * 64})

    def test_refuse_a_missing_or_repeated_partition(self):
        with self.assertRaisesRegex(ValueError, 'expected one vendor_boot.img'):
            self.unpack({'other.img': b'boot'}, ['vendor_boot'])
        with self.assertRaisesRegex(ValueError, 'expected one vendor.img'):
            self.unpack({'vendor_boot.img': b'boot'}, ['vendor_boot', 'vendor'])
        with self.assertRaisesRegex(ValueError, 'expected one vendor.img'):
            self.unpack({'vendor.img': b'vendor', 'vendor_a.img': b'vendor'}, ['vendor'])


if __name__ == '__main__':
    unittest.main()
