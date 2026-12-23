#!/usr/bin/env python3
"""Build the DeathUI pack: one zip that a recovery installs, with the folders of the DeathUI 8 pack for everyone
who extracts it on a PC and uses fastboot or Odin.

pack.json names the files and pins their contents. The vendor images and the stock partitions keep the pins of the
frozen lock, references/eb-beta1.json. The system image is the frozen one after patch_system.py, so pack.json pins it.
Every input is a file named after its own SHA-256.

experimental.json is another edition, with its own system image. Its key "texts" names the folder with its ReadME,
changelog and credits. Without that key the folder is texts, and the flash scripts always come from there.
"""
import argparse
import hashlib
import io
import json
import re
import stat
import sys
import tarfile
import zipfile
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'tools'))
import eb_release

INSTALLER = 'META-INF/com/google/android/update-binary'
MANIFEST = 'META-INF/com/deathui/install.json'
FASTBOOT = 'Fastboot Flashable Files'
# DeathUI keeps these partitions of the stock firmware, and another ROM can have replaced them.
STOCK = ('odm', 'product', 'system_dlkm', 'vendor_dlkm')
# Characters that Windows, the flash scripts and the recoveries all take in a file name.
NAME = re.compile(r'[A-Za-z0-9 ._+()\[\]-]*[A-Za-z0-9_+)\]]')


def pin(entry):
    return {'size': entry['bytes'], 'sha256': entry['sha256']}


def install_manifest(pack, lock):
    """What the recovery installer reads."""
    profiles = lock['profiles']
    images = [{'partition': 'vendor', 'models': [model], 'file': f'{pack["folder"]}/{file}', **pin(profiles[model]['vendor'])}
              for model, file in pack['images']['vendor'].items()]
    images.append({'partition': 'system', 'models': list(profiles),
                   'file': f'{pack["folder"]}/{pack["images"]["system"]}', **pin(pack['corrected_system'])})
    return {
        'name': pack['name'],
        'models': {model: {'firmware': p['firmware'], 'stock': {part: pin(p['stock'][part]) for part in STOCK}}
                   for model, p in profiles.items()},
        'images': images,
    }


def flash_script(name, pack, lock):
    """One of the flash scripts, with the pins of the images."""
    windows = name.endswith('.bat')
    line = ('if "%firmware%"=="{firmware}" set "model={model}" & set "vendor={vendor}" & set "vendorsum={sum}"'
            ' & set "stockproduct={product:#x}"' if windows else
            "    {firmware}) model={model} vendor='{vendor}' vendor_sum={sum} stock_product={product:#x} ;;")
    models = []
    for model, file in pack['images']['vendor'].items():
        profile = lock['profiles'][model]
        vendor = file.removeprefix(FASTBOOT + '/')
        models.append(line.format(firmware=profile['firmware'], model=model, sum=profile['vendor']['sha256'],
                                  product=profile['stock']['product']['bytes'],
                                  vendor=vendor.replace('/', '\\') if windows else vendor))
    text = (HERE / 'texts' / name).read_text()
    for mark, value in {'@NAME@': pack['name'], '@MODELS@': '\n'.join(models),
                        '@FIRMWARE@': ' or '.join(profile['firmware'] for profile in lock['profiles'].values()),
                        '@SYSTEM@': pack['images']['system'].removeprefix(FASTBOOT + '/'),
                        '@SYSTEM_SHA256@': pack['corrected_system']['sha256']}.items():
        text = text.replace(mark, value)
    return text


def odin_tar(members, inputs):
    """Odin writes each file of a tar to the partition that it is named after."""
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode='w', format=tarfile.USTAR_FORMAT) as tar:
        for name, sha256 in members.items():
            data = (inputs / sha256).read_bytes()
            if hashlib.sha256(data).hexdigest() != sha256:
                raise ValueError(f'{name} is not the pinned one')
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return output.getvalue()


def check_names(names):
    for name in names:
        for part in PurePosixPath(name).parts:
            if not NAME.fullmatch(part):
                raise ValueError(f'use only letters, digits, spaces and ._+()[]- in a name, and no dot or space at its end: {part!r}')
    if len({name.lower() for name in names}) != len(names):
        raise ValueError('two files of the pack have the same name')


def build(pack, lock, inputs, installer, output):
    folder = pack['folder']
    date = (*map(int, pack['date'].split('-')), 12, 0, 0)
    vendors = pack['images']['vendor']
    if vendors.keys() != lock['profiles'].keys():
        raise ValueError('the pack and the frozen lock have different models')
    own = HERE / pack.get('texts', 'texts')
    texts = {name: (own / name).read_text() for name in ('ReadME.txt', 'Changelog.txt', 'Credits and Sources.txt')}
    texts |= {f'{FASTBOOT}/{name}': flash_script(name, pack, lock) for name in ('Flash on Windows.bat', 'Flash on Linux.sh')}
    texts |= {name: text + '\n' for name, text in pack['notes'].items()}
    pinned = {pack['images']['system']: pack['corrected_system']['sha256'],
              **{file: lock['profiles'][model]['vendor']['sha256'] for model, file in vendors.items()}, **pack['files']}
    names = [*texts, *pinned, *pack['odin'], 'SHA256SUMS.txt']
    check_names([folder, pack['file'], *pack['root'], *names])
    check_names([pack['name'].replace(':', '')])
    for name in (pack['images']['system'], *vendors.values()):
        if not name.startswith(FASTBOOT + '/'):
            raise ValueError(f'the flash scripts expect the images in {FASTBOOT!r}: {name!r}')

    sums = {}
    with zipfile.ZipFile(output, 'x') as archive:
        def add(name, source, sha256=None, mode=0o644):
            """Add bytes or an input file, and check its pin while it is read."""
            info = zipfile.ZipInfo(name, date)
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | mode) << 16
            info.compress_type = zipfile.ZIP_STORED if name.endswith(('.zip', '.apk')) else zipfile.ZIP_DEFLATED
            info.file_size = len(source) if isinstance(source, bytes) else source.stat().st_size
            digest = hashlib.sha256()
            with io.BytesIO(source) if isinstance(source, bytes) else source.open('rb') as data, archive.open(info, 'w') as entry:
                while block := data.read(4 << 20):
                    digest.update(block)
                    entry.write(block)
            if sha256 not in (None, digest.hexdigest()):
                raise ValueError(f'{name} is not the pinned file')
            if name.startswith(folder + '/'):
                sums[name.removeprefix(folder + '/')] = digest.hexdigest()

        # The recovery looks for these two. Without an updater-script OrangeFox does not take the zip for a ROM
        # to which it has to do more.
        add(INSTALLER, installer.read_bytes(), mode=0o755)
        add(MANIFEST, json.dumps(install_manifest(pack, lock), indent=1).encode())
        for name, text in pack['root'].items():
            add(name, f'{text}\r\n'.encode('ascii') if text else b'')
        for name, text in texts.items():
            shell = name.endswith('.sh')
            # cmd and older Windows editors need their own line ends.
            data = text if shell else text.replace('\n', '\r\n')
            add(f'{folder}/{name}', data.encode('ascii'), mode=0o755 if shell else 0o644)
        for name, sha256 in pinned.items():
            add(f'{folder}/{name}', inputs / sha256, sha256)
        for name, members in pack['odin'].items():
            add(f'{folder}/{name}', odin_tar(members, inputs))
        add(f'{folder}/SHA256SUMS.txt', ''.join(f'{sums[name]}  {name}\n' for name in sorted(sums)).encode())


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--inputs', type=Path, required=True, help='directory with every input, named after its SHA-256')
    parser.add_argument('--installer', type=Path, required=True, help='the compiled pack/installer')
    parser.add_argument('--output', type=Path, required=True, help='directory for the pack')
    parser.add_argument('--pack', type=Path, default=HERE / 'pack.json',
                        help='the edition manifest: pack.json (default) or experimental.json')
    args = parser.parse_args()
    pack = json.loads(args.pack.read_text())
    build(pack, eb_release.load(), args.inputs, args.installer, args.output / pack['file'])


if __name__ == '__main__':
    main()
