#!/usr/bin/env python3
"""Install a pack for real, in a chroot of the recoveries that it brings.

This needs root on an arm64 Linux machine with the device mapper, such as a GitHub runner. The partitions are
mapped as the recovery maps them on the phone, over files with guard areas between them. It is no phone: a
stand-in for getprop gives the model, the firmware and the slot, and the recovery itself does not run, only its
unzip, its shell and the pack's installer.
"""
import argparse
import hashlib
import json
import os
import stat
import subprocess
import sys
import tarfile
import time
import zipfile
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import a55x_vendor_boot as vendor_boot

GUARD = 1 << 20
PATTERN = b'\xa5' * GUARD
MANIFEST = 'META-INF/com/deathui/install.json'
GETPROP = '''#!/system/bin/sh
case $1 in
ro.boot.em.model) echo '{model}' ;;
ro.boot.bootloader) echo '{firmware}' ;;
ro.boot.slot_suffix) echo '{slot}' ;;
esac
'''


def run(*command, **options):
    return subprocess.run([str(part) for part in command], check=True, text=True, capture_output=True, **options).stdout.strip()


def sha256(path, size=None):
    digest = hashlib.sha256()
    left = size if size is not None else 1 << 62
    with open(path, 'rb') as file:
        while left and (block := file.read(min(4 << 20, left))):
            digest.update(block)
            left -= len(block)
    return digest.hexdigest()


def unpack_recovery(tar, root):
    """Unpack the recovery fragment of an Odin file's vendor_boot, as the kernel does it on the phone."""
    with tarfile.open(fileobj=tar) as odin:
        image = vendor_boot.parse_image(odin.extractfile('vendor_boot.img').read())
    recovery, = (f for f in image.fragments if f.kind == 2 and f.name == 'recovery')
    for name, entry in sorted(vendor_boot.fragment_files(recovery).items()):
        path = root / name
        kind = stat.S_IFMT(entry.mode)
        if kind == stat.S_IFDIR:
            path.mkdir(parents=True, exist_ok=True)
        elif kind == stat.S_IFLNK:
            path.symlink_to(entry.data.decode())
        elif kind == stat.S_IFREG:
            path.write_bytes(entry.data)
            path.chmod(stat.S_IMODE(entry.mode))
    # OrangeFox does this when it starts.
    for tool in (root / 'sbin').iterdir() if (root / 'sbin').is_dir() else ():
        if tool.is_file() and not tool.is_symlink():
            tool.chmod(0o755)


class Partitions:
    """Mapped partitions that remember what they held."""

    def __init__(self, work):
        self.work, self.loops, self.names, self.files, self.guards = work, [], [], [], {}

    def loop(self, path, *options):
        device = run('losetup', '--find', '--show', *options, path)
        self.loops.append(device)
        return device

    def map(self, name, table, *options):
        run('dmsetup', 'create', name, *options, input=table)
        self.names.append(name)

    def stock(self, name, image):
        """A partition that is one piece of the storage and only read."""
        device = self.loop(image, '--read-only')
        self.map(name, f'0 {image.stat().st_size // 512} linear {device} 0', '--readonly')

    def split(self, name, size, locks=(), kind='linear'):
        """A partition in two pieces, as lpmake can place one, with guard areas around them."""
        first = size // 2 // 4096 * 4096
        path = self.work / f'{name}.img'
        with path.open('wb') as file:
            for start in (0, GUARD + first, 2 * GUARD + size):
                file.seek(start)
                file.write(PATTERN)
        self.files.append(path)
        self.guards[name] = (path, (0, GUARD + first, 2 * GUARD + size))
        device = self.loop(path)
        sectors = lambda n: n // 512
        if kind == 'linear':
            table = (f'0 {sectors(first)} linear {device} {sectors(GUARD)}\n'
                     f'{sectors(first)} {sectors(size - first)} linear {device} {sectors(2 * GUARD + first)}\n')
        else:
            table = f'0 {sectors(size)} striped 1 8 {device} {sectors(GUARD)}\n'
        self.map(name, table)
        mapped = f'/dev/mapper/{name}'
        # An older system, which the recovery could have mounted.
        run('mkfs.ext4', '-q', '-F', '-E', 'nodiscard,lazy_itable_init=1,lazy_journal_init=1', '-O', '^has_journal', mapped)
        os.sync()
        # The phone's super can mark it read-only, and then its table is. Android's tools also set the device's own
        # flag when they mount something read-only.
        if 'table' in locks:
            run('dmsetup', 'reload', name, '--readonly', input=table)
            run('dmsetup', 'resume', name)
        if 'device' in locks:
            run('blockdev', '--setro', mapped)
        assert run('blockdev', '--getro', mapped) == str(int(bool(locks)))

    def guards_hold(self):
        for path, starts in self.guards.values():
            with path.open('rb') as file:
                for start in starts:
                    file.seek(start)
                    if file.read(GUARD) != PATTERN:
                        return False
        return True

    def close(self):
        for name in reversed(self.names):
            run('dmsetup', 'remove', '--retry', name)
        for device in self.loops:
            run('losetup', '--detach', device)
        for path in self.files:
            path.unlink()


@contextmanager
def recovery(root, partitions, pack, properties):
    """The parts of a running recovery that the installer sees."""
    mounts = []

    def mount(target, *options):
        run('mount', *options, target)
        mounts.append(target)
    try:
        for name in ('dev', 'proc', 'tmp'):
            (root / name).mkdir(exist_ok=True)
        mount(root / 'dev', '-t', 'tmpfs', '-o', 'mode=755', 'tmpfs')
        mount(root / 'tmp', '-t', 'tmpfs', 'tmpfs')
        mount(root / 'proc', '-t', 'proc', 'proc')
        for name, minor in (('null', 3), ('zero', 5), ('random', 8), ('urandom', 9)):
            os.mknod(root / 'dev' / name, stat.S_IFCHR | 0o666, os.makedev(1, minor))
        major, minor = Path('/sys/class/misc/device-mapper/dev').read_text().split(':')
        os.mknod(root / 'dev/device-mapper', stat.S_IFCHR | 0o600, os.makedev(int(major), int(minor)))
        (root / 'dev/block/mapper').mkdir(parents=True)
        for name in partitions.names:
            number = os.stat(f'/dev/mapper/{name}').st_rdev
            node = f'dev/block/dm-{os.minor(number)}'
            os.mknod(root / node, stat.S_IFBLK | 0o600, number)
            (root / 'dev/block/mapper' / name).symlink_to(f'/{node}')
        getprop = root / 'system/bin/getprop'
        getprop.unlink(missing_ok=True)
        getprop.write_text(GETPROP.format(**properties))
        getprop.chmod(0o755)
        (root / 'tmp/pack.zip').touch()
        mount(root / 'tmp/pack.zip', '--bind', pack)
        yield mount
    finally:
        for target in reversed(mounts):
            subprocess.run(['umount', target], check=False)


def install(root, file='pack.zip'):
    """Unzip the installer with the recovery's own unzip and start it as the recovery does."""
    chroot = ('chroot', root)
    unzip = subprocess.run([*chroot, '/system/bin/sh', '-c', f'cd /tmp && /system/bin/unzip -o {file} META-INF/com/google/android/update-binary'],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True)
    installer = root / 'tmp/META-INF/com/google/android/update-binary'
    if unzip.returncode or not installer.is_file():
        raise RuntimeError(f"the recovery's unzip failed:\n{unzip.stdout}{unzip.stderr}")
    installer.chmod(0o755)
    read, write = os.pipe()
    started = time.monotonic()
    with subprocess.Popen([*chroot, '/tmp/META-INF/com/google/android/update-binary', '3', str(write), f'/tmp/{file}'],
                          pass_fds=[write], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as process:
        os.close(write)
        with os.fdopen(read) as pipe:
            screen = [line.rstrip('\n') for line in pipe]
        log = process.stdout.read()
    text = [line.removeprefix('ui_print ') for line in screen if line.startswith('ui_print ')]
    print('\n'.join(f'    | {line}' for line in text), flush=True)
    for line in log.splitlines():
        if not any(line == f'deathui: {shown}' for shown in text):
            print(f'    log: {line}', flush=True)
    print(f'    exit {process.returncode} after {time.monotonic() - started:.0f} s', flush=True)
    return process.returncode, '\n'.join(text)


class Trial:
    def __init__(self, args):
        self.args = args
        with zipfile.ZipFile(args.pack) as pack:
            self.failed = []
            self.manifest = json.loads(pack.read(MANIFEST))
            self.roots = {}
            for info in pack.infolist():
                if info.filename.endswith('.tar'):
                    root = args.work / Path(info.filename).stem.split()[0]
                    root.mkdir()
                    with pack.open(info) as tar:
                        unpack_recovery(tar, root)
                    self.roots[root.name] = root

    def images(self, model):
        return {i['partition']: i for i in self.manifest['images'] if model in i['models']}

    @contextmanager
    def case(self, *title):
        """One phone that must end as the case says. A failure is kept, and the other cases still run."""
        print(', '.join(title), flush=True)
        try:
            yield
        except (AssertionError, RuntimeError, subprocess.CalledProcessError) as error:
            print(f'    FAILED: {error} {getattr(error, "stderr", None) or ""}', flush=True)
            self.failed.append(', '.join(title))

    @contextmanager
    def phone(self, recovery_name, model, slot, *, locks=('table', 'device'), kind='linear', spare=1 << 20, stock=None, says=None):
        """A phone with old images in both slots. Only the slot in use has the stock partitions."""
        partitions = Partitions(self.args.work)
        try:
            for name, image in self.images(model).items():
                partitions.split(name + slot, image['size'] + spare, locks, kind if name == 'vendor' else 'linear')
            other = '_b' if slot == '_a' else '_a'
            partitions.split('vendor' + other, 8 << 20)
            for part in self.manifest['models'][model]['stock']:
                partitions.stock(part + slot, (stock or {}).get(part, self.args.stock / model / f'{part}.img'))
            known = {'model': model, 'firmware': self.manifest['models'][model]['firmware'], 'slot': slot}
            with recovery(self.roots[recovery_name], partitions, self.args.pack, known | (says or {})) as mount:
                yield partitions, mount, other
        finally:
            partitions.close()

    def installs(self, title, recovery_name, model, slot, prepare=None, **options):
        with (self.case(title, recovery_name, model, f'slot {slot}'),
              self.phone(recovery_name, model, slot, **options) as (partitions, mount, other)):
            before = sha256(f'/dev/mapper/vendor{other}')
            if prepare:
                prepare(self.roots[recovery_name], mount, slot)
            code, text = install(self.roots[recovery_name])
            assert code == 0 and 'DeathUI is installed.' in text, 'the install failed'
            os.sync()
            Path('/proc/sys/vm/drop_caches').write_text('3')
            for name, image in self.images(model).items():
                assert sha256(f'/dev/mapper/{name}{slot}', image['size']) == image['sha256'], f'{name} does not hold the image'
            assert sha256(f'/dev/mapper/vendor{other}') == before, 'the other slot changed'
            assert partitions.guards_hold(), 'the installer wrote outside the partitions'

    def updates(self, title, recovery_name, model, slot):
        """The small zip of make_update.py: nothing happens to an old system, and then it follows the pack."""
        with zipfile.ZipFile(self.args.update) as update:
            system, = json.loads(update.read(MANIFEST))['images']
        root = self.roots[recovery_name]
        with (self.case(title, recovery_name, model, f'slot {slot}'),
              self.phone(recovery_name, model, slot) as (partitions, mount, other)):
            before = sha256(f'/dev/mapper/system{slot}')
            # Next to the pack and not over it: where mounts are shared, the pack's own file would become the update too.
            (root / 'tmp/update.zip').touch()
            mount(root / 'tmp/update.zip', '--bind', self.args.update)
            code, text = install(root, 'update.zip')
            assert code == 1 and 'this phone does not have' in text and 'Nothing on the phone was changed.' in text, 'wrong answer'
            assert sha256(f'/dev/mapper/system{slot}') == before, 'the old system changed'
            code, text = install(root)
            assert code == 0 and 'DeathUI is installed.' in text, 'the install failed'
            code, text = install(root, 'update.zip')
            assert code == 0 and 'DeathUI is updated.' in text, 'the update failed'
            os.sync()
            Path('/proc/sys/vm/drop_caches').write_text('3')
            for name, image in (self.images(model) | {'system': system}).items():
                assert sha256(f'/dev/mapper/{name}{slot}', image['size']) == image['sha256'], f'{name} does not hold the image'
            assert partitions.guards_hold(), 'the installer wrote outside the partitions'

    def refuses(self, title, reason, recovery_name, model, slot, around=None, **options):
        with (self.case(title, recovery_name, model, f'slot {slot}'),
              self.phone(recovery_name, model, slot, **options) as (partitions, mount, other)):
            # The images can be large, and a write would begin at the start.
            held = lambda: [sha256(f'/dev/mapper/{name}', 64 << 20) for name in partitions.guards]
            before = held()
            if around:
                with around(slot):
                    code, text = install(self.roots[recovery_name])
            else:
                code, text = install(self.roots[recovery_name])
            assert code == 1 and reason in text and 'Nothing on the phone was changed.' in text, 'wrong answer'
            assert held() == before and partitions.guards_hold(), 'a partition changed'


def mounted_in_sight(root, mount, slot):
    """As when the recovery left the old vendor mounted."""
    (root / 'mnt/old vendor').mkdir(parents=True, exist_ok=True)
    mount(root / 'mnt/old vendor', '-o', 'ro', f'/dev/mapper/vendor{slot}')


@contextmanager
def mounted_out_of_sight(slot):
    """As in H-Death, whose services keep the vendor mounted in their own namespace."""
    with subprocess.Popen(['unshare', '--mount', 'sh', '-c', f'mount -o ro /dev/mapper/vendor{slot} /mnt && echo ready && exec cat'],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as holder:
        assert holder.stdout.readline() == 'ready\n'
        yield
        holder.stdin.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--pack', type=Path, required=True)
    parser.add_argument('--stock', type=Path, required=True, help='directory with MODEL/PARTITION.img of the stock partitions')
    parser.add_argument('--work', type=Path, required=True, help='a new directory with room for system and vendor')
    parser.add_argument('--update', type=Path, help='a zip of make_update.py for the system of the pack, to try after it')
    parser.add_argument('--only-install', action='store_true', help='one install per recovery and model, without the refusals')
    args = parser.parse_args()
    args.work.mkdir()
    trial = Trial(args)
    models = [model for model in trial.manifest['models'] if (args.stock / model).is_dir()]
    assert models and sorted(trial.roots) == ['OrangeFox', 'TWRP']

    for name, locks in zip(sorted(trial.roots), (('table', 'device'), ('device',))):
        for model in models:
            trial.installs('installs', name, model, '_a' if model == models[0] else '_b', locks=locks)
    if args.update:
        for name, model, slot in zip(sorted(trial.roots), models, ('_a', '_b')):
            trial.updates('updates', name, model, slot)
    if not args.only_install:
        details(trial, args.stock)
    if trial.failed:
        sys.exit('\n'.join(['failed:', *trial.failed]))


def details(trial, stock):
    b, e = 'SM-A556B', 'SM-A556E'
    trial.installs('installs when each image just fits', 'TWRP', b, '_a', spare=0, locks=())
    trial.installs('installs with the old vendor mounted', 'OrangeFox', e, '_a', prepare=mounted_in_sight)
    trial.refuses('refuses while a service uses the vendor', 'this recovery is using vendor_b, install from the OrangeFox or TWRP of the pack',
                  'TWRP', b, '_b', around=mounted_out_of_sight)
    trial.refuses('refuses an unfinished update', 'Android has not finished an update of vendor_a', 'OrangeFox', b, '_a', kind='striped')
    trial.refuses('refuses the product of the other model', 'product is not the one of A556BXXSABYI1', 'OrangeFox', b, '_a',
                  stock={'product': stock / e / 'product.img'})
    trial.refuses('refuses another firmware', 'the SM-A556E needs the firmware A556EXXSABYI4 and this one has A556EXXUCBZA1', 'TWRP', e, '_a',
                  says={'firmware': 'A556EXXUCBZA1'})
    trial.refuses('refuses another phone', 'this phone is SM-A5560', 'TWRP', b, '_a', says={'model': 'SM-A5560'})
    trial.refuses('refuses partitions that are too small', 'install A556BXXSABYI1 with Odin first', 'OrangeFox', b, '_a', spare=-4096)


if __name__ == '__main__':
    main()
