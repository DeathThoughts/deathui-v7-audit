import hashlib
from pathlib import Path
import shutil
import stat
import struct
import subprocess
import sys
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import a55x_vendor_boot as vendor_boot


PAGE = 2048


def pad(data, boundary=PAGE):
    return data + b'\0' * (-len(data) % boundary)


def cpio_entry(name, payload=b'', mode=stat.S_IFREG | 0o644):
    name = name.encode() + b'\0'
    fields = [0, mode, 0, 0, 1, 0, len(payload), 0, 0, 0, 0, len(name), 0]
    header = b'070701' + ''.join(f'{value:08x}' for value in fields).encode()
    return pad(header + name, 4) + pad(payload, 4)


def image_fixture():
    payloads = [b'platform', b'recovery ramdisk']
    dtb = b'test dtb'
    bootconfig = b'androidboot.em.model=SM-A556E\n'
    header = struct.pack('<8s5I2048sI16sIIQ4I', b'VNDRBOOT', 4, PAGE, 0, 0,
                         sum(map(len, payloads)), b'cmdline', 0, b'board', 2128,
                         len(dtb), 0, 2 * 108, 2, 108, len(bootconfig))
    # Report the on-disk table order even when it differs from the ramdisk layout.
    fragments = (
        struct.pack('<III32s16I', len(payloads[1]), len(payloads[0]), 2, b'recovery', *range(16))
        + struct.pack('<III32s16I', len(payloads[0]), 0, 1, b'', *([0] * 16))
    )
    return pad(header) + pad(b''.join(payloads)) + pad(dtb) + pad(fragments) + pad(bootconfig)


def image_with_hash_descriptor():
    image = image_fixture() + b'SignerVer03 example'
    salt = b'salt'
    digest = hashlib.sha256(salt + image).digest()
    payload = b'vendor_boot' + salt + digest
    # The fixture is unsigned metadata for checking digest comparison behavior.
    following = (116 + len(payload) + 7) // 8 * 8
    descriptor = struct.pack('>QQQ32s4I60x', 2, following, len(image), b'sha256',
                             len(b'vendor_boot'), len(salt), len(digest), 0) + payload
    descriptor = pad(descriptor, 8)
    header = struct.pack('>4sIIQQI11QII47sx80x', b'AVB0', 1, 0, 0, len(descriptor), 0,
                         *([0] * 9), len(descriptor), 0, 0, 0, b'test data')
    footer = struct.pack('>4sIIQQQ28x', b'AVBf', 1, 0, len(image), len(image),
                         len(header) + len(descriptor))
    return image + header + descriptor + footer


class VendorBootTests(unittest.TestCase):
    def test_read_header_and_fragments(self):
        data = image_fixture()
        image = vendor_boot.parse_image(data)
        self.assertEqual(image.header, data[:2128])
        self.assertEqual(image.board, 'board')
        self.assertEqual(image.cmdline, 'cmdline')
        self.assertEqual(image.page_size, PAGE)
        self.assertEqual(image.offsets['ramdisk'], 2 * PAGE)
        self.assertEqual(image.dtb, b'test dtb')
        self.assertEqual(image.bootconfig, b'androidboot.em.model=SM-A556E\n')
        self.assertEqual([(f.kind, f.name, f.offset, f.data) for f in image.fragments],
                         [(2, 'recovery', 8, b'recovery ramdisk'), (1, '', 0, b'platform')])
        self.assertEqual(image.fragments[0].board_id, tuple(range(16)))
        self.assertEqual(vendor_boot.metadata(image)['sha256'], hashlib.sha256(data).hexdigest())
        self.assertIsNone(image.avb)

    def test_bounds_and_fragment_layout(self):
        for offset, value in ((12, 433), (2096, 2112), (2116, 0), (4 * PAGE + 4, 1)):
            with self.subTest(offset=offset, value=value):
                broken = bytearray(image_fixture())
                struct.pack_into('<I', broken, offset, value)
                with self.assertRaises(ValueError):
                    vendor_boot.parse_image(bytes(broken))
        with self.assertRaisesRegex(ValueError, 'bootconfig'):
            vendor_boot.parse_image(image_fixture()[:5 * PAGE + 1])

    def test_existing_avb_digest_comparison_and_oem_trailer(self):
        data = image_with_hash_descriptor()
        image = vendor_boot.parse_image(data)
        self.assertEqual(image.signer_version, 'SignerVer03')
        self.assertEqual(image.signer_offset, len(image_fixture()))
        self.assertEqual(image.avb['footer_offset'], len(data) - 64)
        self.assertTrue(image.avb['hash_descriptors'][0]['digest_matches'])
        modified = bytearray(data)
        modified[image.offsets['ramdisk']] ^= 1
        self.assertFalse(vendor_boot.parse_image(bytes(modified)).avb['hash_descriptors'][0]['digest_matches'])

    def test_reject_invalid_avb_offsets(self):
        data = bytearray(image_with_hash_descriptor())
        struct.pack_into('>Q', data, len(data) - 44, len(data) + 1)
        with self.assertRaisesRegex(ValueError, 'AVB footer offsets'):
            vendor_boot.parse_image(bytes(data))

    def test_cpio_inventory_and_concatenation(self):
        first = cpio_entry('./system/bin/recovery', b'first') + cpio_entry('TRAILER!!!')
        second = (cpio_entry('system/bin/recovery', b'second')
                  + cpio_entry('link', b'/target', stat.S_IFLNK | 0o777)
                  + cpio_entry('TRAILER!!!'))
        parsed = vendor_boot.parse_cpio(pad(first, 512) + second)
        self.assertEqual(parsed['system/bin/recovery'].data, b'second')
        self.assertTrue(stat.S_ISLNK(parsed['link'].mode))
        self.assertEqual(parsed['link'].data, b'/target')

    def test_cpio_rejects_invalid_archive(self):
        with self.assertRaisesRegex(ValueError, 'unsafe CPIO path'):
            vendor_boot.parse_cpio(cpio_entry('safe/../elsewhere') + cpio_entry('TRAILER!!!'))
        with self.assertRaisesRegex(ValueError, 'missing its trailer'):
            vendor_boot.parse_cpio(cpio_entry('system/bin/recovery'))
        with self.assertRaisesRegex(ValueError, 'unrecognized compression'):
            vendor_boot.fragment_files(vendor_boot.Fragment('recovery', 2, (), b'garbage', 0))

    @unittest.skipUnless(shutil.which('lz4'), 'lz4 executable is unavailable')
    def test_legacy_lz4_fragment(self):
        archive = cpio_entry('system/bin/recovery', b'synthetic payload') + cpio_entry('TRAILER!!!')
        data = subprocess.run(['lz4', '-lqc'], input=archive, capture_output=True,
                              check=True, timeout=5).stdout
        self.assertEqual(vendor_boot.compression(data), 'lz4-legacy')
        fragment = vendor_boot.Fragment('recovery', 2, (), data, 0)
        self.assertEqual(vendor_boot.fragment_files(fragment)['system/bin/recovery'].data,
                         b'synthetic payload')


if __name__ == '__main__':
    unittest.main()
