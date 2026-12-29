#!/usr/bin/env python3
"""Make what an update channel needs for a new build: a package for every phone that can go there, and the list that the
Updates page of the ROM reads. docs/OTA.md has the whole story.

    make_channel.py --new BUILD-5.img --old BUILD-4.img BUILD-3.img --start-image SM-A556B=FILE SM-A556E=FILE \\
        --key KEY --certificate CERTIFICATE --notes NOTES --page ADDRESS --packages ADDRESS --output FOLDER

Each image says by itself which build it is and which channel it belongs to. A package turns one build into the new one on
one model. It has the blocks that differ, and the start image with the newer snapuserd (phone/start_image.py). NOTES has a
line for each thing that is new, which begins with its language: "en Something works again".

Everything that could make a phone refuse the update is checked here first.
"""
import argparse
import hashlib
import io
import re
import sys
import zipfile
from pathlib import Path

import make_update

HERE = Path(__file__).resolve().parent
for folder in ('afterlife', 'phone'):
    sys.path.insert(0, str(HERE.parent / folder))
import erofs  # noqa: E402
import graft  # noqa: E402
import update  # noqa: E402

FIRST_LINE = 'deathui-updates 1'
NAME = re.compile(r'\[(STABLE|EXPERIMENTAL) - BUILD (\d+)\]$')


class Build:
    """What a system image says about itself."""

    def __init__(self, path):
        self.path, image = path, erofs.Image(path)
        props = dict(line.split('=', 1) for line in image.read('/system/build.prop').decode().splitlines() if '=' in line)
        name = NAME.search(props['ro.build.display.id'])
        if not name:
            raise ValueError(f'{path} is no build of DeathUI 9: {props["ro.build.display.id"]}')
        self.channel, self.number = name[1].lower(), int(name[2])
        self.date, self.patch_level = int(props['ro.build.date.utc']), props['ro.build.version.security_patch']
        self.version = props['ro.build.version.incremental']
        self.size = path.stat().st_size
        self.trusted = self.step = b''
        try:
            with zipfile.ZipFile(io.BytesIO(image.read(graft.CERTIFICATES_PATH))) as trusted:
                self.trusted = [trusted.read(entry) for entry in trusted.namelist()]
            self.step = image.read(next(iter(graft.UPDATE_FILES)))
        except FileNotFoundError:
            pass  # a build from before the Updates page


def check(old, new, certificate, start_images):
    """Everything here would otherwise fail on the phones, some of it only at the next update."""
    if certificate not in old.trusted:
        raise ValueError(f'BUILD {old.number} does not trust this certificate')
    if old.number == new.number:
        raise ValueError(f'BUILD {old.number} twice')
    if old.version == new.version:
        raise ValueError(f'both builds are {old.version}, so Android would not see an update')
    if new.size != old.size:
        # The ROM lends the end of super to /data, and another size of system would move that place.
        raise ValueError(f'the images have {old.size} and {new.size} bytes')
    if new.date < old.date:
        raise ValueError('the update engine refuses a system with an older date')
    for model, file in start_images.items():
        if hashlib.sha256(file.read_bytes()).hexdigest().encode() not in new.step:
            raise ValueError(f'the new build would take the start image of the {model} for one with root in it')


def write_list(build, page, notes, packages):
    """packages: {(from, model, firmware): (address, size, the lines of update.headers())}"""
    lines = [FIRST_LINE, f'build {build}', f'page {page}', *(f'note {note}' for note in notes)]
    for (start, model, firmware), (address, size, headers) in sorted(packages.items()):
        lines.append(' '.join([f'package from={start} model={model} firmware={firmware} size={size} url={address}',
                               *headers.split()]))
    return '\n'.join(lines) + '\n'


def read_notes(text):
    notes = [line.strip() for line in text.splitlines() if line.strip()]
    for note in notes:
        if not re.match(r'[a-z]{2,3} \S', note):
            raise ValueError(f'this note does not begin with its language: {note}')
    if not any(note.startswith('en ') for note in notes):
        raise ValueError('people with another language get the English notes, and there are none')
    return notes


def make(new, olds, start_images, firmware, key, certificate, address, output):
    packages = {}
    for old in olds:
        check(old, new, certificate, start_images)
        pins, pieces, blocks = make_update.compare([old.path], new.path)
        changes, at = {}, 0
        for place, length in pieces:
            changes[place] = blocks[at:at + length]
            at += length
        for model, start_image in start_images.items():
            data, system, head = update.package(old.path, changes, key, 'lz4', new.date, new.patch_level,
                                                {'init_boot': start_image})
            if system.hex() != pins[-1]['sha256']:
                raise ValueError('the package does not make the new build')
            name = f'DeathUI-9-BUILD-{old.number}-to-{new.number}-{model}.bin'
            (output / name).write_bytes(data)
            packages[old.number, model, firmware[model]] = f'{address}/{name}', len(data), update.headers(data, head)
    return packages


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--new', type=Path, required=True, help='the system image of the new build')
    parser.add_argument('--old', type=Path, required=True, nargs='+', help='the system images that phones have now')
    parser.add_argument('--start-image', required=True, nargs='+', metavar='MODEL=FILE',
                        type=lambda text: (text.split('=', 1)[0], Path(text.split('=', 1)[1])))
    parser.add_argument('--key', type=Path, required=True, help='the private key of the packages')
    parser.add_argument('--certificate', type=Path, required=True, help='its certificate, as it is in the image')
    parser.add_argument('--notes', type=Path, required=True)
    parser.add_argument('--page', required=True, help='where people read about the build and find the zip')
    parser.add_argument('--packages', required=True, metavar='ADDRESS', help='the address of the folder with the packages')
    parser.add_argument('--output', type=Path, required=True, help='new folder for the packages and the list')
    args = parser.parse_args()
    profiles = make_update.build_pack.eb_release.load()['profiles']
    start_images = dict(args.start_image)
    if set(start_images) != set(profiles):
        parser.error(f'one start image for each of {", ".join(profiles)}')
    notes, new = read_notes(args.notes.read_text()), Build(args.new)
    args.output.mkdir(parents=True)
    packages = make(new, [Build(path) for path in args.old], start_images,
                    {model: profile['firmware'] for model, profile in profiles.items()}, args.key,
                    args.certificate.read_bytes(), args.packages.rstrip('/'), args.output)
    (args.output / f'{new.channel}.txt').write_text(write_list(new.number, args.page, notes, packages))
    for (start, model, _), (_, size, _) in sorted(packages.items()):
        print(f'BUILD {start} to {new.number} on the {model}: {size} bytes')
    print(f'the list of the channel is {args.output / new.channel}.txt')


if __name__ == '__main__':
    main()
