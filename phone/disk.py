#!/usr/bin/env python3
"""Make the disk of a virtual Galaxy A55, to start DeathUI 9 on a PC without a phone.

The disk has the phone's partitions: both slots, and a super partition with the logical partitions in the places and
sizes that a phone reported. The images of system and vendor are not copied. The disk is a VMware description that
points into them, and start.py lays an overlay for all writes over it.

--flashed-with says how DeathUI came onto the phone. The zip leaves system and vendor as large as the firmware made
them, and nothing is free in super. fastboot cuts both to the size of the image, and the rest of their place is free.
An update needs room for the blocks that change, so both have to be tried.

What differs from a phone, on purpose:
- The vendor is cut down to its SELinux policy, its properties and its slot service. The other services look for
  hardware and only cost time. Its mount table keeps the partitions, but without encryption and verity.
- The start script of the system leaves out what waits for key hardware and what starts the apps, and runs the test.
- The second slot holds other data than the first, as on a phone that was flashed with a PC.

Needs root, because it mounts the images, and mkfs.f2fs, sload.f2fs, mke2fs, mkfs.erofs, qemu-img and
aarch64-linux-gnu-gcc. Nothing that it makes may be published: it holds files of Samsung.
"""
import argparse
import contextlib
import hashlib
import json
import os
import random
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import uuid
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
MIB, SECTOR = 1 << 20, 4096
SUPER_SIZE = 13421772800
GROUPS = [('default', 0), ('group_basic_a', 13417578496), ('group_basic_b', 13417578496)]
# First sector (512 bytes) of each logical partition and its size with the stock firmware, as an SM-A556B reported them.
PLACES = {'system': (2048, 14084280), 'odm': (14088192, 3104), 'product': (14092288, 3683504),
          'system_dlkm': (17776640, 24328), 'vendor': (17801216, 2893232), 'vendor_dlkm': (20695040, 10472)}
# The ROM lends the free end of super to /data: so many bytes after fastboot, as on that phone, and so many after the
# zip, as the ROM decided on the virtual phone.
BORROWED = {'fastboot': 5505024 * 512, 'recovery': 3407872 * 512}
# Every partition that exists twice and that we have no image of, in KiB as on that phone.
FIRMWARE = {'bootloader': 6580, 'cp_debug': 7680, 'drm_plugin': 3072, 'harx': 3072, 'keystorage': 512, 'ldfw': 8192,
            'radio': 81920, 'sld': 1256, 'tzar': 6144, 'tzsw': 2048, 'uh': 2048, 'up_param': 8192, 'dtbo': 8192,
            'vbmeta': 64, 'vbmeta_system': 64}
# The first stage of the bootloader is not in the partition table: it has two disks of its own, sdb and sdc.
FIRST_STAGE = ('fld_a.img', 'fld_b.img')


def identity(odm):
    """What the bootloader of the phone says about itself. The stock odm tells the models apart."""
    found = hashlib.sha256(odm.read_bytes()).hexdigest()
    for model, profile in json.loads((HERE.parent / 'references/eb-beta1.json').read_text())['profiles'].items():
        if profile['stock']['odm']['sha256'] == found:
            return {'em.model': model, 'bootloader': profile['firmware']}
    raise ValueError(f'{odm} is not the odm of a firmware that DeathUI 9 takes')


def first_stage(noise, started=False):
    """Page 42 has the settings of the bootloader's own try counter, page 43 the mark that it has started from here."""
    def page(content):
        content = (b'EXDM' + content).ljust(4092, b'\0')
        return content + struct.pack('<I', zlib.crc32(content))
    settings = struct.pack('<II20x12sII', 1, 0x14f4b000, b'System', 1, 0x9f) + b'sld'
    mark = page(struct.pack('<I', 1)) if started else bytes(4096)
    return noise(42 * 4096) + page(settings) + mark + noise(4 * MIB - 44 * 4096)
# The slot service of our recoveries looks for the version of the running bootloader in its partition.
VERSIONS = b'\0A556BXXSABYI1\0A556EXXSABYI4\0'
# The two with the settings of the operators, and the label of their files.
OPERATOR = {'prism': (800 * MIB, 'system_file'), 'optics': (30 * MIB, 'vendor_file')}
SLOT_SERVICE = 'bin/hw/android.hardware.boot-service.exynos'
VENDOR_START_FILES = {'android.hardware.boot-service.exynos.rc', 'init.s5e8845.rc'}
# Commands of init.rc that wait for key hardware, start the apps or take the labels of the test's files away.
LEFT_OUT = ('exec - system system -- /system/bin/vdc keymaster earlyBootEnded',
            'wait_for_prop keystore.module_hash.sent true', 'wait_for_prop odsign.key.done 1',
            'wait_for_prop odsign.verification.done 1', 'restorecon_recursive /metadata', 'class_start core',
            'class_start hal', 'class_start main', 'class_start late_start', 'start zygote', 'start zygote_secondary')
LOG_TAGS = 'update_engine:V snapuserd:V gsid:V update_verifier:V *:E'
SERVICES = f'''
on zygote-start
    start phonetest

service phonelog /system/bin/sh -c "exec /system/bin/logcat -b main,system,crash -v brief -f /dev/console {LOG_TAGS}"
    user root
    seclabel u:r:ksu:s0
    disabled

service phonetest /system/bin/sh /metadata/test/test.sh
    user root
    group root system
    seclabel u:r:ksu:s0
    disabled
    oneshot
'''


def run(*command):
    subprocess.run([str(part) for part in command], check=True, capture_output=True)


def padded(data, size):
    if len(data) > size:
        raise ValueError(f'{len(data)} bytes do not fit into {size}')
    return data.ljust(size, b'\0')


def round_up(value, step=MIB):
    return (value + step - 1) // step * step


def super_table(partitions, groups=GROUPS, size=SUPER_SIZE):
    """The first MiB of super: the table of liblp, format 10.2, for all slots and with its copies.

    partitions: (name, attributes, group, [(first sector, sectors)])
    """
    names, rows, extents, count = [name for name, _ in groups], b'', b'', 0
    for name, attributes, group, places in partitions:
        rows += struct.pack('<36s4I', name.encode(), attributes, count, len(places), names.index(group))
        count += len(places)
        extents += b''.join(struct.pack('<QIQI', sectors, 0, first, 0) for first, sectors in places)
    group_rows = b''.join(struct.pack('<36sIQ', name.encode(), 0, limit) for name, limit in groups)
    device = struct.pack('<QIIQ36sI', PLACES['system'][0], MIB, 0, size, b'super', 0)
    tables, descriptors = rows + extents + group_rows + device, b''
    offset = 0
    for number, each in ((len(partitions), 52), (count, 24), (len(groups), 48), (1, 64)):
        descriptors += struct.pack('<III', offset, number, each)
        offset += number * each
    if offset != len(tables):
        raise ValueError('the tables of super do not add up')

    def header(checksum):
        # The last field says that the device uses virtual A/B.
        return padded(struct.pack('<IHHI32sI32s', 0x414C5030, 10, 2, 256, checksum, len(tables),
                                  hashlib.sha256(tables).digest()) + descriptors + struct.pack('<I', 1), 256)

    metadata = padded(header(hashlib.sha256(header(b'')).digest()) + tables, 65536)

    def geometry(checksum):
        return padded(struct.pack('<II32s3I', 0x616C4467, 52, checksum, 65536, 3, 4096), 4096)

    place = geometry(hashlib.sha256(geometry(b'')[:52]).digest())
    return padded(bytes(4096) + place * 2 + metadata * 6, MIB)


def place_in_super(name, image, flashed_with):
    """First sector and number of sectors of a logical partition that holds this image."""
    first, sectors = PLACES[name]
    size = round_up(image.stat().st_size, 4096) // 512
    if name in ('system', 'vendor') and flashed_with == 'fastboot':
        return first, size
    if size > sectors:
        raise ValueError(f'{image} does not fit into {name}')
    return first, sectors


def partition_table(partitions, total):
    """A GPT with 4096-byte sectors, like the phone's storage: the pieces for the start and for the end of the disk."""
    linux, disk = uuid.UUID('0FC63DAF-8483-4772-8E79-3D69D8477DE4').bytes_le, uuid.UUID(int=55).bytes_le
    count = total // SECTOR
    entries = b''.join(
        linux + uuid.UUID(int=number).bytes_le
        + struct.pack('<3Q', at // SECTOR, round_up(at + size, SECTOR) // SECTOR - 1, 0)
        + padded(name.encode('utf-16le'), 72) for number, (name, at, size) in enumerate(partitions, 1))
    entries = padded(entries, 128 * 128)

    def header(own, other, table, checksum=0):
        data = struct.pack('<8s4I4Q16sQ3I', b'EFI PART', 0x10000, 92, checksum, 0, own, other, 6, count - 6, disk,
                           table, 128, 128, zlib.crc32(entries))
        return data if checksum else padded(header(own, other, table, zlib.crc32(data)), SECTOR)

    protective = bytes(446) + struct.pack('<8BII', 0, 0, 2, 0, 0xEE, 255, 255, 255, 1, min(count - 1, 0xffffffff))
    start = padded(padded(protective, 510) + b'\x55\xaa', SECTOR) + header(1, count - 1, 2) + entries
    return start, entries + header(count - 1, 1, count - 5)


def start_script(text):
    """The system's init.rc without the commands that a PC cannot serve, and with the test."""
    for command in LEFT_OUT:
        text, found = re.subn(rf'^( +){re.escape(command)}$', r'\1# (left out on the virtual phone)', text, flags=re.M)
        if not found:
            raise ValueError(f'init.rc has no command {command!r}')
    text, found = re.subn(r'^on post-fs$', 'on post-fs\n    start phonelog', text, count=1, flags=re.M)
    if not found:
        raise ValueError('init.rc has no post-fs step')
    return text + SERVICES


def mount_table(text):
    """The vendor's fstab without encryption, verity and what the disk does not have.

    The ddp flag of /data stays: with it the ROM lends the free end of super to /data, as on the phone.
    """
    left_out = 'avb|avb_keys|inlinecrypt|fileencryption|metadata_encryption|keydirectory'
    lines = [line for line in text.split('\n') if not line.startswith('/devices/')]
    return re.sub(rf',({left_out})(=[^,\s]*)?(?=[,\s]|$)', '', '\n'.join(lines))


@contextlib.contextmanager
def mounted(image):
    with tempfile.TemporaryDirectory() as folder:
        run('mount', '-t', 'erofs', '-o', 'loop,ro', image, folder)
        try:
            yield Path(folder)
        finally:
            run('umount', folder)


def small_vendor(source, folder):
    """Copy what the slot service and the policy need, with owners and labels."""
    def libraries(program, known):
        listing = subprocess.run(['readelf', '-d', program], capture_output=True, text=True, check=True).stdout
        for name in re.findall(r'NEEDED.*\[(.*)\]', listing):
            if name not in known and (source / 'lib64' / name).exists():
                known.add(name)
                libraries(source / 'lib64' / name, known)
        return known

    needed = {f'lib64/{name}' for name in libraries(source / SLOT_SERVICE, set())}
    needed |= {SLOT_SERVICE, 'bin/sh', 'bin/toybox_vendor'}

    def wanted(path):
        if path.startswith('etc/init/'):
            return path.removeprefix('etc/init/') in VENDOR_START_FILES
        return path in needed or '/' not in path or path.startswith(('etc/selinux/', 'etc/vintf/', 'odm/')) \
            or path.count('/') == 1 and path.startswith('etc/')

    for path in sorted(source.rglob('*')):
        name = str(path.relative_to(source))
        target = folder / name
        if path.is_dir() and not path.is_symlink():
            continue
        if wanted(name):
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target, follow_symlinks=False)
            os.chown(target, path.lstat().st_uid, path.lstat().st_gid, follow_symlinks=False)
    for target in [folder, *(path for path in folder.rglob('*') if path.is_dir() and not path.is_symlink())]:
        path = source / target.relative_to(folder)
        shutil.copystat(path, target)
        os.chown(target, path.stat().st_uid, path.stat().st_gid)
    table = folder / 'etc/fstab.s5e8845'
    label = os.getxattr(table, 'security.selinux')
    table.write_text(mount_table(table.read_text()))
    os.setxattr(table, 'security.selinux', label)


def vendor_boot(path):
    """The image of a recovery, from an .img or from an Odin .tar."""
    if tarfile.is_tarfile(path):
        with tarfile.open(path) as odin:
            return odin.extractfile('vendor_boot.img').read()
    return path.read_bytes()


def small_partitions(work, args, noise):
    """The partitions with a file system, as files."""
    for name, size in (('efs', 16 * MIB), ('cpefs', 16 * MIB), ('cache', 36200 * 1024)):
        run('truncate', '-s', size, work / name)
        run('mke2fs', '-q', '-t', 'ext4', '-b', 4096, '-O', '^metadata_csum,^orphan_file', work / name)
    for name, (size, label) in OPERATOR.items():
        content = work / f'content-of-{name}'
        content.mkdir()
        (content / 'name').write_text(f'{name} of slot A\n')
        for path in (content, content / 'name'):
            os.setxattr(path, 'security.selinux', f'u:object_r:{label}:s0\0'.encode())
        run('truncate', '-s', size, work / name)
        run('mke2fs', '-q', '-t', 'ext4', '-b', 4096, '-O', '^metadata_csum,^orphan_file', '-d', content, work / name)
        with open(work / f'other-{name}', 'wb') as other:
            other.write(noise(4 * MIB))
            other.truncate(size)
    # A file system that is larger than its partition: the ROM adds the borrowed part before it mounts it.
    run('truncate', '-s', args.data * MIB + (BORROWED[args.flashed_with] if args.grown else 0), work / 'userdata')
    run('mkfs.f2fs', '-q', '-f', '-g', 'android', '-w', 4096, '-O',
        'encrypt,quota,verity,extra_attr,project_quota,compression,casefold', '-C', 'utf8', work / 'userdata')
    with open(work / 'userdata', 'r+b') as data:
        data.seek(args.data * MIB)
        while block := data.read(MIB):
            if block.strip(b'\0'):
                raise ValueError('mkfs.f2fs wrote behind the end of the partition')
        data.truncate(args.data * MIB)
    files = work / 'files'
    (files / 'test').mkdir(parents=True)
    run('aarch64-linux-gnu-gcc', '-static', '-O2', '-Wall', '-o', files / 'stage2', HERE / 'stage2.c')
    with mounted(args.system) as system:
        script = (system / 'system/etc/init/hw/init.rc').read_text()
    (files / 'test/init.rc').write_text(start_script(script))
    if args.files:
        shutil.copytree(args.files, files / 'test', dirs_exist_ok=True)
    shutil.copy(HERE / 'functions.sh', files / 'test')
    shutil.copy(args.script, files / 'test/test.sh')
    contexts = work / 'contexts'
    contexts.write_text('/metadata(/.*)?  u:object_r:metadata_file:s0\n'
                        '/metadata/test/init\\.rc  u:object_r:system_file:s0\n')
    run('truncate', '-s', 256 * MIB, work / 'metadata')
    run('mkfs.f2fs', '-q', '-f', '-g', 'android', '-w', 4096, work / 'metadata')
    run('sload.f2fs', '-f', files, '-t', '/metadata', '-s', contexts, work / 'metadata')


def build(args):
    output, noise = args.output.resolve(), random.Random(55).randbytes
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as folder:
        work = Path(folder)
        small_partitions(work, args, noise)
        with mounted(args.vendor) as vendor:
            small_vendor(vendor, work / 'small-vendor')
        vendor_image = output / 'vendor.img'
        vendor_image.unlink(missing_ok=True)
        run('mkfs.erofs', '-T0', vendor_image, work / 'small-vendor')
        product = work / 'empty-product'
        (product / 'apex').mkdir(parents=True)
        (product / 'etc').mkdir()
        (product / 'etc/build.prop').write_text('ro.product.build.date.utc=1\n')
        for path in (product, *product.rglob('*')):
            os.setxattr(path, 'security.selinux', b'u:object_r:system_file:s0\0')
        run('mkfs.erofs', '-T0', work / 'product.img', product)
        logical = {'system': args.system.resolve(), 'odm': args.stock / 'odm_a.img', 'product': work / 'product.img',
                   'system_dlkm': args.stock / 'system_dlkm_a.img', 'vendor': vendor_image,
                   'vendor_dlkm': args.stock / 'vendor_dlkm_a.img'}

        content = {name: work / name for name in ('efs', 'cpefs', 'metadata', 'cache')}
        content |= {'slotinfo': bytes(65536), 'persistent': bytes(524288), 'misc': bytes(MIB)}
        twice = {name: noise(size * 1024) for name, size in FIRMWARE.items()}
        twice['boot'] = padded((args.stock / 'boot.img').read_bytes(), 64 * MIB)
        twice['init_boot'] = padded((args.stock / 'init_boot.img').read_bytes(), 16 * MIB)
        twice['vendor_boot'] = padded(vendor_boot(args.recovery), 64 * MIB)
        for name, data in twice.items():
            content |= {f'{name}_a': data, f'{name}_b': noise(len(data))}
        for name in OPERATOR:
            content |= {f'{name}_a': work / name, f'{name}_b': work / f'other-{name}'}
        content['bootloader_a'] = VERSIONS + content['bootloader_a'][len(VERSIONS):]
        for name in FIRST_STAGE:
            (output / name).write_bytes(first_stage(noise, started=name == FIRST_STAGE[0]))
        content |= {'super': SUPER_SIZE, 'userdata': work / 'userdata'}

        partitions, at = [], MIB
        for name, data in content.items():
            size = data.stat().st_size if isinstance(data, Path) else data if isinstance(data, int) else len(data)
            partitions.append((name, at, size))
            at = round_up(at + size)
        total, places = at + MIB, {name: (first, size) for name, first, size in partitions}

        rows = []
        for name, image in logical.items():
            rows.append((f'{name}_a', 1, 'group_basic_a', [place_in_super(name, image, args.flashed_with)]))
            rows.append((f'{name}_b', 1, 'group_basic_b', []))
        base, first_of_super = output / 'base.img', places['super'][0]
        with open(base, 'wb') as disk:
            disk.truncate(total)

            def put(where, data):
                disk.seek(where)
                if isinstance(data, bytes):
                    disk.write(data)
                    return
                with open(data, 'rb') as source:
                    while block := source.read(MIB):
                        # Leave the holes of the file, or the disk would take its full size.
                        if block.strip(b'\0'):
                            disk.write(block)
                        else:
                            disk.seek(len(block), os.SEEK_CUR)

            for name, data in content.items():
                if not isinstance(data, int):
                    put(places[name][0], data)
            put(first_of_super, super_table(rows))
            for name, image in logical.items():
                if name not in ('system', 'vendor'):
                    put(first_of_super + PLACES[name][0] * 512, image)
            start, end = partition_table(partitions, total)
            put(0, start)
            put(total - len(end), end)

    extents, at = [], 0
    for name in ('system', 'vendor'):
        where, size = first_of_super + PLACES[name][0] * 512, logical[name].stat().st_size
        if size % 4096:
            raise ValueError(f'{logical[name]} does not end at a block')
        extents += [f'RW {(where - at) // 512} FLAT "{base}" {at // 512}',
                    f'RW {size // 512} FLAT "{logical[name]}" 0']
        at = where + size
    extents.append(f'RW {(total - at) // 512} FLAT "{base}" {at // 512}')
    (output / 'phone.vmdk').write_text('\n'.join((
        '# Disk DescriptorFile', 'version=1', 'CID=fffffffe', 'parentCID=ffffffff',
        'createType="twoGbMaxExtentFlat"', '', '# Extent description', *extents, '',
        '# The Disk Data Base', '#DDB', '', 'ddb.adapterType = "lsilogic"', '')))
    (output / 'layout.json').write_text(json.dumps(places, indent=1))
    (output / 'identity.json').write_text(json.dumps(identity(args.stock / 'odm_a.img')))
    print(f'{output / "phone.vmdk"}: {len(partitions)} partitions, {base.stat().st_blocks // 2048} MiB used')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--system', type=Path, required=True, help='the system image to start')
    parser.add_argument('--vendor', type=Path, required=True, help='our vendor image of the model')
    parser.add_argument('--stock', type=Path, required=True, help='folder with the unpacked stock archive of the model')
    parser.add_argument('--recovery', type=Path, required=True, help='vendor_boot of the recovery, .img or Odin .tar')
    parser.add_argument('--script', type=Path, default=HERE / 'update-test.sh', help='what runs inside Android')
    parser.add_argument('--files', type=Path, help='folder with more files for the script, up to about 200 MiB; it '
                                                   'finds them in /metadata/test')
    parser.add_argument('--data', type=int, default=6144, help='size of the partition userdata in MiB')
    parser.add_argument('--flashed-with', choices=('recovery', 'fastboot'), default='recovery',
                        help='how DeathUI was installed: only fastboot leaves free room in super')
    parser.add_argument('--grown', action='store_true', help='let the file system of /data also cover the part that '
                                                             'the ROM borrows from super, which some phones may have')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.files and args.output.resolve().is_relative_to(args.files.resolve()):
        parser.error('--output is inside --files, so the disk would have to hold itself')
    if os.geteuid():
        sys.exit('disk.py mounts images, so it needs root')
    build(args)


if __name__ == '__main__':
    main()
