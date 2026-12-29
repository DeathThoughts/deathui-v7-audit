import contextlib
import hashlib
import http.client
from http.server import ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import random
import re
import shutil
import socketserver
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock
import zipfile
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'phone'))
import disk  # noqa: E402
import policy  # noqa: E402
import start  # noqa: E402
import start_image  # noqa: E402
import update  # noqa: E402
import make_slot_test  # noqa: E402
import next_build  # noqa: E402
import over_the_air  # noqa: E402
import shell  # noqa: E402

PHONE = Path(disk.__file__).parent
# Its numbers have 32 bits. A sum that is right in another shell can be negative on a phone.
ANDROIDS_SHELL = shutil.which('mksh') or 'sh'


def fields(data):
    """The fields of a protobuf message as (number, value)."""
    at, found = 0, []

    def varint():
        nonlocal at
        value = shift = 0
        while True:
            byte = data[at]
            at += 1
            value |= (byte & 127) << shift
            shift += 7
            if byte < 128:
                return value

    while at < len(data):
        key = varint()
        if key & 7 == 0:
            found.append((key >> 3, varint()))
        else:
            size = {2: varint, 5: lambda: 4}[key & 7]()
            found.append((key >> 3, data[at:at + size]))
            at += size
    return found


class DiskTest(unittest.TestCase):
    def test_the_table_of_super_has_its_checksums_and_every_partition(self):
        head = disk.super_table([('system_a', 1, 'group_basic_a', [(2048, 80)]), ('system_b', 1, 'group_basic_b', []),
                                 ('dyndata', 0, 'default', [(4096, 8), (2200, 8)])])
        self.assertEqual(len(head), 1 << 20)
        self.assertEqual(head[4096:8192], head[8192:12288])
        geometry = head[4096:4096 + 52]
        self.assertEqual(geometry[8:40], hashlib.sha256(geometry[:8] + bytes(32) + geometry[40:]).digest())
        size, slots, block = struct.unpack('<3I', geometry[40:])
        self.assertEqual((size, slots, block), (65536, 3, 4096))
        copies = [head[12288 + size * number:12288 + size * (number + 1)] for number in range(2 * slots)]
        self.assertEqual(len(set(copies)), 1)
        table = copies[0]
        self.assertEqual(struct.unpack('<IHHI', table[:12]), (0x414C5030, 10, 2, 256))
        self.assertEqual(table[12:44], hashlib.sha256(table[:12] + bytes(32) + table[44:256]).digest())
        length, = struct.unpack('<I', table[44:48])
        tables = table[256:256 + length]
        self.assertEqual(table[48:80], hashlib.sha256(tables).digest())
        (rows, count, each), (extents, number, _), *_ = (struct.unpack('<III', table[80 + 12 * n:92 + 12 * n])
                                                         for n in range(4))
        partitions = [struct.unpack('<36s4I', tables[rows + each * n:rows + each * (n + 1)]) for n in range(count)]
        self.assertEqual([(name.rstrip(b'\0'), *rest) for name, *rest in partitions],
                         [(b'system_a', 1, 0, 1, 1), (b'system_b', 1, 1, 0, 2), (b'dyndata', 0, 1, 2, 0)])
        places = [struct.unpack('<QIQI', tables[extents + 24 * n:extents + 24 * (n + 1)]) for n in range(number)]
        self.assertEqual(places, [(80, 0, 2048, 0), (8, 0, 4096, 0), (8, 0, 2200, 0)])
        self.assertEqual(struct.unpack('<I', table[128:132]), (1,), 'not marked as virtual A/B')

    def test_only_fastboot_makes_system_as_small_as_the_image(self):
        with tempfile.TemporaryDirectory() as folder:
            image = Path(folder) / 'image'
            image.write_bytes(bytes(8192))
            stock = {name: disk.place_in_super(name, image, 'recovery') for name in disk.PLACES}
            self.assertEqual(stock, disk.PLACES)
            small = {name: disk.place_in_super(name, image, 'fastboot') for name in disk.PLACES}
            self.assertEqual(small, disk.PLACES | {'system': (2048, 16), 'vendor': (17801216, 16)})
            os.truncate(image, 8 << 30)
            with self.assertRaisesRegex(ValueError, 'does not fit into system'):
                disk.place_in_super('system', image, 'recovery')
        ends = [(first, first + sectors) for first, sectors in sorted(disk.PLACES.values())]
        for (_, end), (first, _) in zip(ends, ends[1:]):
            self.assertLessEqual(end, first)

    def test_the_stock_odm_tells_which_model_the_phone_is(self):
        with tempfile.TemporaryDirectory() as folder:
            odm, pins = Path(folder) / 'odm_a.img', Path(folder) / 'references/eb-beta1.json'
            odm.write_bytes(b'odm of the E')
            pins.parent.mkdir()
            pins.write_text(json.dumps({'profiles': {
                'SM-A556B': {'firmware': 'BYI1', 'stock': {'odm': {'sha256': '0' * 64}}},
                'SM-A556E': {'firmware': 'BYI4', 'stock': {'odm': {'sha256': hashlib.sha256(b'odm of the E').hexdigest()}}}}}))
            with mock.patch.object(disk, 'HERE', Path(folder) / 'phone'):
                self.assertEqual(disk.identity(odm), {'em.model': 'SM-A556E', 'bootloader': 'BYI4'})
                odm.write_bytes(b'something else')
                with self.assertRaisesRegex(ValueError, 'is not the odm of a firmware'):
                    disk.identity(odm)

    def test_the_partition_table_is_valid_at_both_ends(self):
        total = 64 << 20
        first, last = disk.partition_table([('misc', 1 << 20, 1 << 20), ('slotinfo', 2 << 20, 65536)], total)
        self.assertEqual(first[510:512], b'\x55\xaa')
        entries = first[8192:]
        self.assertEqual(entries, last[:-4096])
        for header, own, other in ((first[4096:8192], 1, total // 4096 - 1), (last[-4096:], total // 4096 - 1, 1)):
            self.assertEqual(struct.unpack('<QQ', header[24:40]), (own, other))
            self.assertEqual(struct.unpack('<I', header[16:20])[0],
                             zlib.crc32(header[:16] + bytes(4) + header[20:92]))
            self.assertEqual(struct.unpack('<I', header[88:92])[0], zlib.crc32(entries))
        names = [entries[128 * n + 56:128 * (n + 1)].decode('utf-16le').rstrip('\0') for n in range(3)]
        self.assertEqual(names, ['misc', 'slotinfo', ''])
        self.assertEqual(struct.unpack('<QQ', entries[128 + 32:128 + 48]), (512, 527))

    def test_the_start_script_runs_the_test_and_waits_for_no_key(self):
        text = 'on post-fs\n' + ''.join(f'    {command}\n' for command in disk.LEFT_OUT) + '    start vold\n'
        changed = disk.start_script(text)
        for command in disk.LEFT_OUT:
            self.assertNotRegex(changed, rf'(?m)^ *{command}$')
        self.assertIn('on post-fs\n    start phonelog\n', changed)
        self.assertIn('    start vold\n', changed)
        self.assertIn('on zygote-start\n    start phonetest\n', changed)
        with self.assertRaisesRegex(ValueError, 'has no command'):
            disk.start_script(text.replace('    start zygote\n', ''))

    def test_the_mount_table_keeps_the_partitions(self):
        text = '\n'.join((
            '# comment', 'system /system erofs ro slotselect,wait,logical,avb=vbmeta_system,avb_keys=/avb',
            '/dev/block/by-name/userdata /data f2fs noatime,inlinecrypt latemount,wait,quota,ddp,'
            'fileencryption=aes-256-xts:v2+a,metadata_encryption=aes-256-xts:b,keydirectory=/metadata/vold',
            '/dev/block/by-name/prism /prism ext4 ro,barrier=1 slotselect,nofail,avb,first_stage_mount',
            '/devices/platform/13200000.usb* auto vfat default voldmanaged=usb:auto',
            '/dev/block/by-name/slotinfo /slotinfo emmc defaults defaults'))
        lines = disk.mount_table(text).split('\n')
        self.assertEqual(lines[:2], ['# comment', 'system /system erofs ro slotselect,wait,logical'])
        # With ddp, /data gets the free end of super, as on the phone.
        self.assertEqual(lines[2:], [
            '/dev/block/by-name/userdata /data f2fs noatime latemount,wait,quota,ddp',
            '/dev/block/by-name/prism /prism ext4 ro,barrier=1 slotselect,nofail,first_stage_mount',
            '/dev/block/by-name/slotinfo /slotinfo emmc defaults defaults'])


@unittest.skipUnless(shutil.which('openssl'), 'needs openssl')
class UpdateTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.old = random.Random(1).randbytes(64 * 4096)
        self.image = self.root / 'system.img'
        self.image.write_bytes(self.old)
        self.changes = {8 * 4096: b'new ' * 1024, 40 * 4096: random.Random(2).randbytes(3 * 4096)}
        self.new = bytearray(self.old)
        for at, data in self.changes.items():
            self.new[at:at + len(data)] = data
        self.key, self.certificate = self.root / 'key', self.root / 'certificate'
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-subj', '/CN=test', '-keyout',
                        self.key, '-out', self.certificate], check=True, capture_output=True)

    def make(self, compression='lz4', **more):
        return update.package(self.image, self.changes, self.key, compression, 1793750174, '2026-11-05', **more)

    def parse(self, data):
        magic, version, size, signed = struct.unpack('>4sQQI', data[:24])
        self.assertEqual((magic, version), (b'CrAU', 2))
        self.manifest = data[24:24 + size]
        blobs = data[24 + size + signed:]
        return dict(fields(self.manifest)), data[:24 + size], data[24 + size:24 + size + signed], blobs

    def verify(self, content, signature):
        signed = dict(fields(dict(fields(signature))[1]))
        (self.root / 'signature').write_bytes(signed[2])
        public = subprocess.run(['openssl', 'x509', '-in', self.certificate, '-noout', '-pubkey'], check=True,
                                capture_output=True).stdout
        (self.root / 'public').write_bytes(public)
        result = subprocess.run(['openssl', 'dgst', '-sha256', '-verify', self.root / 'public', '-signature',
                                 self.root / 'signature'], input=content, capture_output=True, text=False)
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_the_steps_turn_the_old_image_into_the_new_one(self):
        data, digest, head_size = self.make()
        manifest, head, head_signature, blobs = self.parse(data)
        self.assertEqual(len(head), head_size)
        self.assertEqual((manifest[3], manifest[16]), (4096, 1), 'no partial update in blocks of 4096 bytes')
        system = fields(manifest[13])
        self.assertEqual(dict(system)[1], b'system')
        built = bytearray(len(self.old))
        for step in (dict(fields(value)) for name, value in system if name == 8):
            place = dict(fields(step[6]))
            at, size = place[1] * 4096, place[2] * 4096
            if step[1] == update.SOURCE_COPY:
                source = dict(fields(step[4]))
                content = self.old[source[1] * 4096:source[1] * 4096 + source[2] * 4096]
                self.assertEqual(hashlib.sha256(content).digest(), step[9])
            else:
                content = blobs[step[2]:step[2] + step[3]]
                self.assertEqual(hashlib.sha256(content).digest(), step[8])
                if step[1] == update.REPLACE_BZ:
                    content = update.bz2.decompress(content)
            self.assertEqual(len(content), size)
            built[at:at + size] = content
        self.assertEqual(built, self.new)
        self.assertEqual(digest, hashlib.sha256(self.new).digest())
        pins = {name: dict(fields(value)) for name, value in system if name in (6, 7)}
        self.assertEqual(pins, {6: {1: len(self.old), 2: hashlib.sha256(self.old).digest()},
                                7: {1: len(self.new), 2: digest}})
        self.verify(head, head_signature)
        self.assertEqual(len(blobs), manifest[4] + manifest[5])
        self.verify(head + blobs[:manifest[4]], blobs[manifest[4]:])

    def test_the_engine_gets_its_room_only_with_compression(self):
        for compression, snapuserd in (('lz4', True), ('none', False)):
            manifest = self.parse(self.make(compression)[0])[0]
            dynamic = dict(fields(manifest[15]))
            self.assertEqual(dynamic[2], 1, 'snapshots are off')
            self.assertEqual((3 in dynamic, 19 in dict(fields(manifest[13]))), (snapuserd, snapuserd))

    def test_a_package_for_another_system_has_other_source_hashes(self):
        steps = [dict(fields(value)) for name, value in fields(self.parse(self.make(break_base=True)[0])[0][13])
                 if name == 8]
        self.assertEqual({step[9] for step in steps if step[1] == update.SOURCE_COPY}, {bytes(32)})

    def test_a_partition_that_is_replaced_as_a_whole(self):
        content = random.Random(3).randbytes(update.PIECE) + bytes(update.PIECE)
        image = self.root / 'init_boot.img'
        image.write_bytes(content)
        manifest, _, _, blobs = self.parse(self.make(whole={'init_boot': image})[0])
        # The names repeat in the manifest, so look at the list instead of the dictionary.
        system, start_image_part = (fields(value) for name, value in fields(self.manifest) if name == 13)
        self.assertEqual((dict(system)[1], dict(start_image_part)[1]), (b'system', b'init_boot'))
        self.assertNotIn(6, dict(start_image_part), 'it does not matter what was there before')
        self.assertNotIn(19, dict(start_image_part), 'it needs no room in super')
        built = b''
        for step in (dict(fields(value)) for name, value in start_image_part if name == 8):
            data = blobs[step[2]:step[2] + step[3]]
            self.assertEqual(hashlib.sha256(data).digest(), step[8])
            built += update.bz2.decompress(data) if step[1] == update.REPLACE_BZ else data
        self.assertEqual(built, content)
        self.assertEqual(len(blobs), manifest[4] + manifest[5])

    def test_only_whole_blocks(self):
        with self.assertRaisesRegex(ValueError, 'whole blocks'):
            update.package(self.image, {5: b'x' * 4096}, self.key, 'lz4', 1, '')

    def test_the_changes_of_a_small_update_zip(self):
        path = self.root / 'update.zip'
        with zipfile.ZipFile(path, 'w') as small:
            small.writestr('system.pieces', b'a' * 4096 + b'b' * 8192)
            small.writestr('META-INF/com/deathui/install.json', json.dumps({'images': [{
                'file': 'system.pieces', 'sha256': 'pin', 'pieces': [[0, 4096], [40960, 8192]]}]}))
        self.assertEqual(update.zip_changes(path), ({0: b'a' * 4096, 40960: b'b' * 8192}, 'pin'))


@unittest.skipUnless(shutil.which('lz4'), 'needs lz4')
class StartImageTest(unittest.TestCase):
    def image(self, **files):
        empty = b'ANDROID!' + bytes(4) + struct.pack('<I', 0) + b'the other fields'.ljust(4080, b'.')
        entries = {name.replace('__', '/'): start.images.CpioEntry(0o100755, data) for name, data in files.items()}
        return start_image.write(empty.ljust(65536, b'\0'), entries)

    def test_only_the_program_is_new(self):
        stock = self.image(init=b'first', system__bin__snapuserd_ramdisk=b'old')
        donor = self.image(init=b'other', system__bin__snapuserd_ramdisk=b'new \0ublk\0')
        repaired = start_image.repair(stock, donor)
        self.assertEqual(len(repaired), len(stock))
        self.assertEqual(repaired[16:4096], stock[16:4096])
        files = start_image.read(repaired)
        self.assertEqual({name: entry.data for name, entry in files.items() if entry.data},
                         {'init': b'first', 'system/bin/snapuserd_ramdisk': b'old', start_image.PLACE: b'new \0ublk\0'})
        self.assertEqual(oct(files['first_stage_ramdisk/system/bin'].mode), '0o40755')
        self.assertFalse(repaired[4096:].rstrip(b'\0').endswith(b'AVBf'), 'a footer out of nothing')
        with self.assertRaisesRegex(ValueError, 'does not know the option'):
            start_image.repair(stock, stock)
        with self.assertRaisesRegex(ValueError, 'no init_boot'):
            start_image.read(b'something else'.ljust(8192))

    def test_the_part_of_avb_moves_behind_the_new_ramdisk(self):
        stock = bytearray(self.image(init=b'first', system__bin__snapuserd_ramdisk=b'old'))
        ramdisk, = struct.unpack('<I', stock[12:16])
        end = -(-(4096 + ramdisk) // 4096) * 4096
        stock[end:end + 11] = b'SignerVer03'
        stock[end + 4096:end + 4100] = b'AVB0'
        stock[-64:] = start.images.AVB_FOOTER.pack(b'AVBf', 1, 0, end + 784, end + 4096, 2112)
        donor = self.image(system__bin__snapuserd_ramdisk=random.Random(4).randbytes(9000) + b'\0ublk\0')
        repaired = start_image.repair(bytes(stock), donor)
        self.assertEqual(len(repaired), len(stock))
        magic, _, _, size, place, length = start.images.AVB_FOOTER.unpack(repaired[-64:])
        self.assertEqual((magic, size, length), (b'AVBf', place, 2112))
        self.assertGreater(place, end)
        self.assertEqual(repaired[place:place + 4], b'AVB0')
        self.assertNotIn(b'SignerVer', repaired)

    def test_the_start_image_wins_over_the_recovery(self):
        entry = start.images.CpioEntry
        recovery = {'fstab': entry(0o100644, b'recovery'), 'snapuserd': entry(0o100755, b'old'),
                    'lib/modules/a.ko': entry(0o100644, b'module')}
        started = self.image(init=b'x\0/system/bin/init\0y', snapuserd=b'new')
        reader, own = start.images.fragment_files, start.images.Fragment
        with mock.patch.object(start.images, 'parse_image', return_value=mock.Mock(fragments=[mock.Mock(kind=1)])), \
                mock.patch.object(start.images, 'fragment_files',
                                  side_effect=lambda part: reader(part) if isinstance(part, own) else recovery), \
                tempfile.NamedTemporaryFile() as more:
            more.write(b'more')
            more.flush()
            files = start.images.parse_cpio(start.ramdisk(started, b'', ['fstab'], [('extra', more.name)]))
        self.assertEqual({name: files[name].data for name in files},
                         {'init': b'x\0/metadata/stage2\0y', 'snapuserd': b'new', 'extra': b'more'})

    def test_the_recovery_starts_only_with_a_script(self):
        entry, own, reader = start.images.CpioEntry, start.images.Fragment, start.images.fragment_files
        parts = [mock.Mock(kind=1, files={'fstab': entry(0o100644, b'fstab')}),
                 mock.Mock(kind=2, files={'system/bin/recovery': entry(0o100755, b'recovery')})]
        started = self.image(init=b'x\0/system/bin/init\0y')
        with mock.patch.object(start.images, 'parse_image', return_value=mock.Mock(fragments=parts)), \
                mock.patch.object(start.images, 'fragment_files',
                                  side_effect=lambda part: reader(part) if isinstance(part, own) else part.files), \
                tempfile.NamedTemporaryFile() as script:
            script.write(b'finish')
            script.flush()
            android, recovery = (start.images.parse_cpio(start.ramdisk(started, b'', [], [], path))
                                 for path in (None, Path(script.name)))
        self.assertEqual(sorted(android), ['fstab', 'init'])
        self.assertEqual(recovery['init'].data, b'x\0/system/bin/init\0y', 'the recovery has its own second stage')
        self.assertEqual(recovery['system/bin/recovery'].data, b'recovery')
        self.assertEqual(recovery['phonetest/test.sh'].data, b'finish')
        self.assertIn(b'/phonetest/test.sh', recovery['system/etc/init/phonetest.rc'].data)


class StartTest(unittest.TestCase):
    def test_the_log_lines_that_end_a_run(self):
        self.assertRegex('@phone end', start.END)
        self.assertRegex('[   13.121784] [0:           init:    1] reboot: Restarting system', start.END)
        self.assertNotRegex('switch_slot_on_reboot: true', start.END)


class PolicyTest(unittest.TestCase):
    def test_the_label_depends_on_the_name_of_the_disk(self):
        with tempfile.TemporaryDirectory() as folder:
            contexts = Path(folder, 'contexts')
            contexts.write_text('/dev/block(/.*)?  u:object_r:block_device:s0  # all others\n'
                                '/dev/block/sd[a-z][0-9]*  -b  u:object_r:root_block_device:s0\n'
                                '/dev/block/(.*/)?by-name/dtbo_[a-z]*  u:object_r:dtbo_block_device:s0\n'
                                '/dev/block/platform/.+/by-name/boot_[ab]  u:object_r:boot_block_device:s0\n'
                                '/dev/block/zram0  --  u:object_r:not_for_devices:s0\n'
                                '/dev/block/by\\.name/super  u:object_r:super_block_device:s0\n')
            rules = policy.read_rules([contexts])
        for wanted, *paths in (
                ('root', '/dev/block/sda20', '/dev/block/by-name/dtbo_a'),
                ('dtbo', '/dev/block/nvme0n1p20', '/dev/block/by-name/dtbo_a'),
                ('boot', '/dev/block/sda21', '/dev/block/platform/1.ufs/by-name/boot_a', '/dev/block/by-name/boot_a'),
                ('super', '/dev/block/sda50', '/dev/block/by.name/super')):
            self.assertEqual(policy.label(rules, *paths), f'u:object_r:{wanted}_block_device:s0')
        self.assertEqual(policy.label(rules, '/dev/block/zram0'), 'u:object_r:block_device:s0')
        self.assertIsNone(policy.label(rules, '/data'))

    def test_only_the_lines_that_the_compiler_does_not_know_are_left_out(self):
        self.assertTrue(policy.UNKNOWN.match('(allowx a b (nlmsg netlink_route_socket (0x10)))'))
        self.assertFalse(policy.UNKNOWN.match('(class netlink_route_socket (nlmsg_read nlmsg ))'))
        self.assertFalse(policy.UNKNOWN.match('(allow a b (netlink_route_socket (read nlmsg)))'))


class SlotTestTest(unittest.TestCase):
    """The file for a tester, without a phone: what it holds, and the phones that it refuses."""
    PHONE = {'ro.boot.em.model': 'SM-A556B', 'ro.boot.bootloader': 'FIRMWARE', 'ro.boot.slot_suffix': '_a',
             'ro.build.display.id': 'DeathUI-REVIVED [A55X] [S741BXXS3AZK1] [STABLE - BUILD 1]',
             'sys.boot_completed': '1'}

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.file = self.root / 'test.sh'
        self.make('e' * 64)
        self.fake('id', 'echo 0')
        self.fake('update_engine_client', 'echo "onStatusUpdate(UPDATE_STATUS_IDLE (0), 0)"')
        self.fake('pidof', 'echo 1')

    def make(self, start_image):
        script = make_slot_test.fill((PHONE / 'slot-test.sh').read_text(), 'f' * 64, 6278476, {'SM-A556B': {
            'firmware_wanted': 'FIRMWARE', 'start_image': start_image, 'package_at': 6,
            'package_headers': 'A=1\nB=2'}})
        self.file.write_bytes(make_slot_test.join(script.encode(), [b'certificate', b'package' * 1000]))

    def fake(self, name, script):
        (self.root / name).write_text(f'#!/bin/sh\n{script}\n')
        (self.root / name).chmod(0o755)

    def run_on(self, **others):
        phone = self.PHONE | {name.replace('__', '.'): value for name, value in others.items()}
        self.fake('getprop', 'case $1 in\n' + ''.join(f"{name}) echo '{value}' ;;\n" for name, value in phone.items())
                  + 'esac')
        result = subprocess.run([ANDROIDS_SHELL, self.file], capture_output=True, text=True,
                                env={'PATH': f'{self.root}:/usr/bin:/bin'})
        return result.returncode, result.stdout

    def test_every_part_is_where_the_script_looks_for_it(self):
        data = self.file.read_bytes()
        first, second = (make_slot_test.SCRIPT_BLOCKS * 4096 + 4096 * number for number in range(2))
        self.assertTrue(data[:first].rstrip(b'\n').endswith(b'exit 0'), 'the shell would read on into the packages')
        self.assertEqual(data[first:first + 11], b'certificate')
        self.assertEqual(data[second:second + 7000], b'package' * 1000)
        part = re.search(r'(?m)^part\(\) .*$', data[:first].decode())[0]
        taken = subprocess.run([ANDROIDS_SHELL, '-c', f'{part}; part 6 7000', self.file], capture_output=True, check=True).stdout
        self.assertEqual(taken, b'package' * 1000)

    def test_a_phone_that_does_not_fit_is_refused_before_anything_changes(self):
        for reason, phone in {
                'no Galaxy A55': {'ro__boot__em__model': 'SM-A566B'},
                'the firmware is': {'ro__boot__bootloader': 'NEWER'},
                'already runs from slot B': {'ro__boot__slot_suffix': '_b'},
                'the system is': {'ro__build__display__id': 'DeathUI-ELITE [A55X] [STABLE - BUILD 7]'},
                'not finished its start': {'sys__boot_completed': ''}, 'init_boot is not the one': {}}.items():
            code, output = self.run_on(**phone)
            self.assertEqual(code, 1, output)
            self.assertRegex(output, f'(?s)STOP: .*{reason}.*Nothing was changed')
            self.assertNotIn('Installing', output)

    def sizes(self, data, room, partition, system):
        """A phone with these sizes in KiB: /data, the device that it is on, its partition, and system."""
        self.fake('df', f'echo "Filesystem 1K-blocks Used Available Use% Mounted on"\n'
                        f'echo "/dev/block/dm-6 {data} 5000 1000 1% /data"')
        self.fake('blockdev', f'case $2 in */dm-6) echo {room * 2} ;; */userdata) echo {partition * 2} ;;\n'
                              f'*/system_a) echo {system * 2} ;; esac')

    def test_data_that_could_grow_in_the_other_slot_is_refused(self):
        self.make(hashlib.sha256(b'').hexdigest())  # what the script finds without an init_boot
        for (data, system), reason in {
                (3274752, 7042140): '/data uses room of the system partitions',  # in the lent part, after the zip
                (3274752, 6278476): 'less than 300 MB', (1570816, 7042140): 'less than 300 MB'}.items():
            self.sizes(data, 3276800, 1572864, system)
            code, output = self.run_on()
            self.assertEqual(code, 1, output)
            self.assertRegex(output, f'STOP: .*{reason}')

    def test_data_that_grew_is_noticed_in_the_old_slot(self):
        functions = '\n'.join(re.findall(r'(?ms)^(?:size_of\(\) .*?$|data_is_too_large\(\) \{.*?^\}$)',
                                         (PHONE / 'slot-test.sh').read_text()))
        for data, answer in ((3274752, 'fits'), (3930112, 'too large')):
            self.sizes(data, 3276800, 1572864, 7042140)
            said = subprocess.run([ANDROIDS_SHELL, '-c', f'{functions}\ndata_is_too_large && echo too large || echo fits'],
                                  capture_output=True, text=True, check=True,
                                  env={'PATH': f'{self.root}:/usr/bin:/bin'})
            self.assertEqual(said.stdout.strip(), answer)

    def test_the_mark_of_the_bootloader_is_emptied_and_nothing_else(self):
        for script in (PHONE / 'slot-test.sh', PHONE.parent / 'afterlife/update.sh'):
            self.empties_the_mark_and_nothing_else(script.read_text())

    def empties_the_mark_and_nothing_else(self, script):
        functions = re.findall(r'(?ms)^(?:first_stage\(\) .*?$|without_mark\(\) .*?$|empty_the_mark\(\) \{.*?^\}$)',
                               script)
        self.assertEqual(len(functions), 3)
        functions = 'here=a other=b\n' + '\n'.join(functions).replace('/dev/block/by-name', str(self.root))
        stage = disk.first_stage(random.Random(7).randbytes, started=True)
        emptied = stage[:43 * 4096] + bytes(4096) + stage[44 * 4096:]
        no_settings = stage[:42 * 4096] + bytes(4096) + stage[43 * 4096:]
        no_mark = stage[:43 * 4096] + b'something else'.ljust(4096) + stage[44 * 4096:]
        other_end = stage[:-1] + bytes([stage[-1] ^ 1])
        for name, slot_b, code, after in (
                ('copied', stage, 0, emptied), ('empty already', emptied, 0, emptied),
                ('without settings', no_settings, 1, no_settings), ('unknown mark', no_mark, 1, no_mark),
                ('another end', other_end, 1, other_end[:43 * 4096] + bytes(4096) + other_end[44 * 4096:])):
            with self.subTest(name):
                (self.root / 'fld_a').write_bytes(stage)
                (self.root / 'fld_b').write_bytes(slot_b)
                said = subprocess.run([ANDROIDS_SHELL, '-c', f'blockdev() {{ :; }}\n{functions}\nempty_the_mark'],
                                      capture_output=True, text=True, check=False)
                self.assertEqual((said.returncode, said.stderr), (code, ''))
                self.assertEqual((self.root / 'fld_a').read_bytes(), stage)
                self.assertTrue((self.root / 'fld_b').read_bytes() == after)

    def test_the_report_holds_no_setting_of_the_bootloader(self):
        log = self.root / 'last_kmsg'
        log.write_text('[0: 4.05] [EXAB] Current Slot: B\n'
                       '[0: 5.00] cmdline: DDP androidboot.serialno=R5XSECRET androidboot.em.did=20SECRET\n'
                       '[    0.0] Kernel panic on another line, androidboot.slot_suffix=_b serialno=R5XSECRET\n'
                       '[    3.9] Kernel panic - not syncing: Attempted to kill init!\n')
        script = (PHONE / 'slot-test.sh').read_text().replace('/proc/last_kmsg', str(log))
        function = re.search(r'(?ms)^last_start\(\) \{.*?^\}$', script)[0]
        lines = subprocess.run(['bash', '-c', f'{function}; last_start'], capture_output=True, text=True,
                               check=True).stdout.splitlines()
        self.assertEqual([line[:9] for line in lines], ['[0: 4.05]', '[    3.9]'])

    def test_only_with_root(self):
        self.fake('id', 'echo 2000')
        self.assertRegex(self.run_on()[1], 'STOP: this needs root')

    def test_the_script_has_to_fit(self):
        with self.assertRaisesRegex(ValueError, 'does not fit'):
            make_slot_test.join(bytes(make_slot_test.SCRIPT_BLOCKS * 4096 + 1), [])


class ServerTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        (Path(folder.name) / 'build3').mkdir()
        (Path(folder.name) / 'build3/payload.bin').write_bytes(bytes(range(200)))
        (Path(folder.name) / 'root.key').write_text('stays here')
        handler = type('Handler', (over_the_air.Releases,), {'folder': Path(folder.name), 'log_message': print})
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def get(self, path, **headers):
        connection = http.client.HTTPConnection(*self.server.server_address)
        self.addCleanup(connection.close)
        with contextlib.redirect_stdout(io.StringIO()):
            connection.request('GET', path, headers=headers)
            answer = connection.getresponse()
            return answer, answer.read()

    def test_the_server_answers_like_github_releases(self):
        answer, content = self.get('/releases/download/build3/payload.bin', Range='bytes=0-199')
        self.assertEqual((answer.status, content), (302, b''))
        place = answer.headers['Location']
        answer, content = self.get(place, Range='bytes=20-49')
        self.assertEqual((answer.status, answer.headers['Content-Range']), (206, 'bytes 20-49/200'))
        self.assertEqual(content, bytes(range(20, 50)))
        self.assertEqual(self.get(place, Range='bytes=190-')[1], bytes(range(190, 200)))
        self.assertEqual(self.get(place)[1], bytes(range(200)))

    def test_the_server_gives_nothing_but_packages(self):
        for path in ('/asset/build3/payload.bin', '/root.key', '/asset/../root.key?signature=throwaway', '/',
                     '/asset/build4/payload.bin?signature=throwaway'):
            self.assertEqual(self.get(path)[0].status, 404, path)


    def test_its_certificate_fits_the_address_and_has_the_name_that_android_looks_for(self):
        with tempfile.TemporaryDirectory() as folder:
            over_the_air.certificates(Path(folder))
            root, = (Path(folder) / 'cacerts').iterdir()
            self.assertRegex(root.name, r'^[0-9a-f]{8}\.0$')
            subprocess.run(['openssl', 'verify', '-CAfile', root, '-verify_ip', '10.0.2.2', f'{folder}/server.crt'],
                           check=True, capture_output=True)


class NextBuildTest(unittest.TestCase):
    TEXT = ('# These properties identify this partition image.\nro.build.version.incremental=S741BXXS3AZK1.rev9\n'
            'ro.other=1.rev9\nro.build.display.id=DeathUI-REVIVED [A55X] [S741BXXS3AZK1] [STABLE - BUILD 9]\n')

    def test_the_next_build_has_the_same_length(self):
        new = next_build.renamed(self.TEXT, ['ro.build.version.incremental'], 'experimental')
        self.assertEqual(len(new), len(self.TEXT))
        self.assertIn('incremental=S741BXXS3AZK1.rev10\n', new)
        self.assertIn('ro.other=1.rev9\n', new)
        self.assertIn('[EXPERIMENTAL - BUILD 10]\n', new)
        self.assertRegex(new, r'^# These properties identify this partiti?o?n?\n')
        back = next_build.renamed(new, ['ro.build.version.incremental'], 'stable')
        self.assertEqual(len(back), len(self.TEXT))
        self.assertIn('[STABLE - BUILD 11]\n', back)

    def test_another_system_is_refused(self):
        with self.assertRaises(ValueError):
            next_build.renamed('# remark\nro.build.display.id=A57\n', ['ro.build.version.incremental'], 'stable')


class ShellTest(unittest.TestCase):
    """shell.py against a small server that behaves like the phone: a shell for each connection. Like the one of Android,
    bash does not read ahead of a command."""

    def setUp(self):
        server = socketserver.ThreadingTCPServer(('127.0.0.1', 0), type('Shell', (socketserver.BaseRequestHandler,), {
            'handle': lambda self: subprocess.run(['bash'], stdin=self.request, stdout=self.request, stderr=self.request)}))
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        address = mock.patch.object(shell, 'ADDRESS', server.server_address)
        address.start()
        self.addCleanup(address.stop)

    def test_a_script_runs_and_its_words_come_back(self):
        shown = io.StringIO()
        with contextlib.redirect_stdout(shown):
            said = shell.run('for word in one two three; do echo "$word"; sleep 0.1; done; printf "no end"')
        self.assertEqual(said.split(), ['one', 'two', 'three', 'no', 'end'])
        self.assertIn('one\ntwo\nthree\n', shown.getvalue())
        self.assertNotIn('@@end', shown.getvalue())

    def test_a_script_that_takes_too_long_is_an_error(self):
        with self.assertRaises(TimeoutError), contextlib.redirect_stdout(io.StringIO()):
            shell.run('sleep 5', seconds=1)

    def test_files_go_in_and_out_unchanged(self):
        data = bytes(range(256)) * 700 + b'\r\n@@end 0\n'
        with tempfile.TemporaryDirectory() as folder:
            shell.put(data, f'{folder}/file')
            self.assertEqual((Path(folder) / 'file').read_bytes(), data)
            self.assertEqual(shell.get(f'{folder}/file'), data)
            with self.assertRaises(OSError):
                shell.put(data, f'{folder}/none/file')


class ScriptTest(unittest.TestCase):
    def test_the_scripts_are_valid_and_say_when_they_end(self):
        for file in PHONE.glob('*.sh'):
            subprocess.run(['bash' if file.name == 'fetch.sh' else ANDROIDS_SHELL, '-n', file], check=True)
        self.assertRegex((PHONE / 'functions.sh').read_text(), r'(?m)^    echo "@phone end"$')
        for script in (PHONE / name for name in ('update-test.sh', 'slot-test-check.sh')):
            self.assertIn('\n. /metadata/test/functions.sh\n', script.read_text())
            self.assertRegex(script.read_text().rstrip().splitlines()[-1], '^finish ')

    def test_no_function_has_the_name_of_an_alias_of_mksh(self):
        # Android's shell would run the alias instead.
        aliases = {'autoload', 'functions', 'hash', 'history', 'integer', 'local', 'login', 'nameref', 'nohup', 'r',
                   'source', 'stop', 'suspend', 'type'}
        for file in PHONE.glob('*.sh'):
            names = re.findall(r'(?m)^(\w+)\(\)', file.read_text())
            self.assertFalse(aliases & set(names), file)


if __name__ == '__main__':
    unittest.main()
