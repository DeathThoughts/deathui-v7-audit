"""Run the ART tools of the system image itself (dex2oat64, profman, dexdump) on a computer.

The phone compiles the changed framework on its first start. With the compiler and the class path of the same image,
the build finds out beforehand whether that will work. On an arm64 computer the tools run directly, elsewhere through
qemu-aarch64-static. Both need root, for the chroot.
"""
import io
import os
import platform
import re
import shutil
import struct
import subprocess
import tempfile
import zipfile
from pathlib import Path

ART = 'com.android.art'
LIBRARIES = ':'.join(('/apex/com.android.art/lib64', '/apex/com.android.runtime/lib64/bionic', '/apex/com.android.i18n/lib64',
                      '/apex/com.android.os.statsd/lib64', '/apex/com.android.adbd/lib64', '/system/lib64', '/apex/com.android.runtime/lib64'))
ENVIRONMENT = {'LD_LIBRARY_PATH': LIBRARIES, 'ANDROID_ROOT': '/system', 'ANDROID_DATA': '/data', 'ANDROID_ART_ROOT': '/apex/com.android.art',
               'ANDROID_I18N_ROOT': '/apex/com.android.i18n', 'ANDROID_TZDATA_ROOT': '/apex/com.android.tzdata'}
OPENED_LATER = ('libartpalette-system.so', 'libprocinfo.so', 'libbase.so', 'libc++.so', 'libunwindstack.so', 'liblzma.so')
BIONIC = ('libc.so', 'libdl.so', 'libm.so', 'libdl_android.so')


def oat_header(data):
    """The options that are stored in a compiled file (.odex or .oat)."""
    start, out = data.index(b'oat\n'), {}
    for key in ('bootclasspath', 'classpath', 'compiler-filter'):
        at = data.find(b'\0' + key.encode() + b'\0', start, start + 200000)
        if at >= 0:
            value = data[at + len(key) + 2:]
            out[key] = value[:value.index(b'\0')].decode()
    return out


def protobuf(data):
    """The fields of a protobuf message: (number, value)."""
    at = 0

    def number():
        nonlocal at
        value = shift = 0
        while True:
            byte = data[at]
            at += 1
            value |= (byte & 0x7f) << shift
            shift += 7
            if byte < 0x80:
                return value
    while at < len(data):
        key = number()
        if key & 7 == 2:
            size = number()
            yield key >> 3, data[at:at + size]
            at += size
        elif key & 7 == 0:
            yield key >> 3, number()
        else:
            raise ValueError('a field of an unexpected kind')


def needed(path):
    out = subprocess.run(['readelf', '-d', str(path)], capture_output=True, text=True).stdout
    return re.findall(r'\(NEEDED\).*\[(.+?)\]', out)


class Art:
    """A folder with what the tools need from the image."""

    def __init__(self, root):
        self.root = Path(root)

    # Filling the folder

    def prepare(self, image):
        """Take the tools, their libraries and the whole class path out of the image."""
        self.image = image
        for name in ('system/bin', 'system/lib64', 'system/framework', 'system/etc', 'apex', 'data', 'dev', 'linkerconfig', 'tmp', 'work'):
            (self.root / name).mkdir(parents=True, exist_ok=True)
        for name in ('null', 'zero', 'random', 'urandom'):
            if not (self.root / 'dev' / name).exists():
                subprocess.run(['cp', '-a', f'/dev/{name}', str(self.root / 'dev')], check=True)
        # Only the original compiled files say which jars belong to the class path, and in which order.
        header = oat_header(image.read('/system/framework/oat/arm64/services.odex'))
        self.boot = header['bootclasspath'].split(':')
        self.boot_image = oat_header(image.read('/system/framework/arm64/boot.oat'))['bootclasspath'].split(':')
        servers = list(protobuf(image.read('/system/etc/classpaths/systemserverclasspath.pb')))
        self.server = [dict(protobuf(jar))[1].decode() for _, jar in servers if dict(protobuf(jar)).get(2) == 2]
        lines = ['boot ' + ':'.join(self.boot), 'image ' + ':'.join(self.boot_image), 'server ' + ':'.join(self.server)]
        (self.root / 'classpaths').write_text('\n'.join(lines) + '\n')
        jars = self.boot + self.server
        apexes = {path.split('/')[2] for path in jars if path.startswith('/apex/')}
        self.unpack_apexes(apexes | {ART, 'com.android.runtime', 'com.android.i18n', 'com.android.os.statsd', 'com.android.adbd'})
        for path in jars:
            if path.startswith('/system'):
                self.copy(path)
        self.copy_libraries()
        if platform.machine() != 'aarch64':
            shutil.copy('/usr/bin/qemu-aarch64-static', self.root)
        return self

    def load(self):
        """Use a folder that prepare() has filled before."""
        parts = dict(line.split(' ', 1) for line in (self.root / 'classpaths').read_text().splitlines())
        self.boot, self.boot_image, self.server = (parts[key].split(':') for key in ('boot', 'image', 'server'))
        return self

    def copy(self, path, data=None):
        """Put a file of the image, or other contents, at the same path in the folder."""
        place = self.root / path.lstrip('/')
        place.parent.mkdir(parents=True, exist_ok=True)
        place.write_bytes(self.image.read(path) if data is None else data)
        return place

    def unpack_apexes(self, wanted):
        for file, (nid, _) in sorted(self.image.entries(self.image.lookup('/system/apex')).items()):
            if not file.endswith(('.apex', '.capex')):
                continue
            with zipfile.ZipFile(io.BytesIO(self.image.read(self.image.inode(nid)))) as apex:
                name = dict(protobuf(apex.read('apex_manifest.pb')))[1].decode()
                if name not in wanted:
                    continue
                if 'original_apex' in apex.namelist():
                    with zipfile.ZipFile(io.BytesIO(apex.read('original_apex'))) as inner:
                        payload = inner.read('apex_payload.img')
                else:
                    payload = apex.read('apex_payload.img')
            wanted = wanted - {name}
            place = self.root / 'apex' / name
            if place.exists():
                continue
            with tempfile.NamedTemporaryFile(dir=self.root) as file:
                file.write(payload)
                file.flush()
                if struct.unpack_from('<I', payload, 1024)[0] == 0xE0F5E1E2:
                    subprocess.run(['fsck.erofs', f'--extract={place}', file.name], check=True, stdout=subprocess.DEVNULL)
                else:
                    place.mkdir()
                    subprocess.run(['debugfs', '-R', f'rdump / {place}', file.name], check=True, capture_output=True)
        if wanted:
            raise FileNotFoundError(f'no APEX for {sorted(wanted)}')

    def copy_libraries(self):
        """The libraries of /system that the tools link with, and those that they open while they run."""
        lib = self.root / 'system/lib64'
        there = self.image.entries(self.image.lookup('/system/lib64'))
        have, todo = set(BIONIC), []
        for folder in LIBRARIES.split(':'):
            for file in (self.root / folder.lstrip('/')).glob('*.so'):
                if not file.is_symlink():  # links lead to /system
                    have.add(file.name)
                    todo.append(file)
        todo += [self.root / 'apex' / ART / 'bin' / tool for tool in ('dex2oat64', 'profman', 'dexdump')]
        names = list(OPENED_LATER)
        while names or todo:
            for name in names:
                if name in there and not (lib / name).exists():
                    todo.append(self.copy(f'/system/lib64/{name}'))
                have.add(name)
            names = [name for name in needed(todo.pop()) if name not in have] if todo else []
        for name in BIONIC:
            if not (lib / name).is_symlink():
                (lib / name).symlink_to(f'/apex/com.android.runtime/lib64/bionic/{name}')
        linker = self.root / 'system/bin/linker64'
        if not linker.is_symlink():
            linker.symlink_to('/apex/com.android.runtime/bin/linker64')

    # Running the tools

    def run(self, tool, *args, check=True, **options):
        program = [f'/apex/{ART}/bin/{tool}', *map(str, args)]
        environment = ENVIRONMENT
        if platform.machine() != 'aarch64':
            settings = [part for key, value in ENVIRONMENT.items() for part in ('-E', f'{key}={value}')]
            program, environment = ['/qemu-aarch64-static', *settings, *program], {}
        chroot = shutil.which('chroot') or '/usr/sbin/chroot'
        options = {'capture_output': True, 'text': True, 'errors': 'replace', **options}
        done = subprocess.run([chroot, str(self.root), *program], env=environment, **options)
        if check and done.returncode:
            raise RuntimeError(f'{tool} ended with {done.returncode}:\n{(done.stderr or "")[-4000:]}')
        return done

    def profile_text(self, profile, jars):
        """What a profile lists, by name instead of by number."""
        self.copy('/work/old.prof', profile)
        files = [part for jar in jars for part in (f'--apk={jar}', f'--dex-location={jar}')]
        return self.run('profman', '--dump-classes-and-methods', '--profile-file=/work/old.prof', *files).stdout

    def make_profile(self, text, jars, kind='app'):
        """The opposite: a profile for the jars that are in the folder now."""
        self.copy('/work/new.txt', text.encode())
        (self.root / 'work/new.prof').write_bytes(b'')
        files = [part for jar in jars for part in (f'--apk={jar}', f'--dex-location={jar}')]
        self.run('profman', '--create-profile-from=/work/new.txt', f'--output-profile-type={kind}', '--reference-profile-file=/work/new.prof', *files)
        return (self.root / 'work/new.prof').read_bytes()

    def compile(self, *args, boot=None, **options):
        """Call the compiler as the phone does, with the class path of the image."""
        boot = boot or self.boot
        os.makedirs(self.root / 'work/out', exist_ok=True)
        return self.run('dex2oat64', '--instruction-set=arm64', '--android-root=/system', '--force-determinism', '--abort-on-hard-verifier-error',
                        f'-j{os.cpu_count()}', '--runtime-arg', '-Xms64m', '--runtime-arg', '-Xmx512m',
                        '--runtime-arg', '-Xbootclasspath:' + ':'.join(boot), '--runtime-arg', '-Xbootclasspath-locations:' + ':'.join(boot), *args, **options)
