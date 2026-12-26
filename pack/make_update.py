#!/usr/bin/env python3
"""Make the small recovery zip that turns the last public system image into the new one.

It has the installer of the pack and only the blocks that differ, so nobody has to download 7 GB again for a change of a
few KB. The edition manifest pins both images: "update" names the one that the phone has now, and "corrected_system" is
the new one. Before it writes, the installer compares the whole partition, with the new blocks in it, with the new pin.
"""
import argparse
import hashlib
import json
import stat
import zipfile
from pathlib import Path

import build_pack

BLOCK = 4096
PIECES = 'system.pieces'


def compare(old, new):
    """Return the pins of two images, the places where the new one differs, as [start, length], and what it has there."""
    sums = hashlib.sha256(), hashlib.sha256()
    pieces, blocks, at = [], [], 0
    with old.open('rb') as old_file, new.open('rb') as new_file:
        while True:
            before, after = old_file.read(4 << 20), new_file.read(4 << 20)
            if len(before) != len(after):
                raise ValueError('the two images have different sizes')
            if not after:
                break
            sums[0].update(before)
            sums[1].update(after)
            for start in range(0, len(after), BLOCK) if before != after else ():
                block = after[start:start + BLOCK]
                if block == before[start:start + BLOCK]:
                    continue
                if pieces and sum(pieces[-1]) == at + start:
                    pieces[-1][1] += len(block)
                else:
                    pieces.append([at + start, len(block)])
                blocks.append(block)
            at += len(after)
    return *({'size': at, 'sha256': held.hexdigest()} for held in sums), pieces, b''.join(blocks)


def build(pack, lock, old, new, installer, output):
    update = pack['update']
    build_pack.check_names([update['file'], update['name'].replace(':', '')])
    before, after, pieces, blocks = compare(old, new)
    for path, held, want in ((old, before, update['from']), (new, after, pack['corrected_system'])):
        if held != build_pack.pin(want):
            raise ValueError(f'{path} is not the pinned image')
    manifest = {
        'name': update['name'],
        'from': update['from']['name'],
        # No stock partitions: the pack compared them when it was installed, and this leaves them alone.
        'models': {model: {'firmware': profile['firmware']} for model, profile in lock['profiles'].items()},
        'images': [{'partition': 'system', 'models': list(lock['profiles']), 'file': PIECES, **after, 'pieces': pieces}],
    }
    with zipfile.ZipFile(output, 'x') as archive:
        for name, data, mode in ((build_pack.INSTALLER, installer.read_bytes(), 0o755),
                                 (build_pack.MANIFEST, json.dumps(manifest, indent=1).encode(), 0o644), (PIECES, blocks, 0o644)):
            info = zipfile.ZipInfo(name, (*map(int, pack['date'].split('-')), 12, 0, 0))
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | mode) << 16
            archive.writestr(info, data, zipfile.ZIP_DEFLATED)
    return pieces


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--old', type=Path, required=True, help='the system image of the last public build')
    parser.add_argument('--new', type=Path, required=True, help='the system image of this build')
    parser.add_argument('--installer', type=Path, required=True, help='the compiled pack/installer')
    parser.add_argument('--output', type=Path, required=True, help='directory for the zip')
    parser.add_argument('--pack', type=Path, default=build_pack.HERE / 'afterlife.json', help='the edition manifest')
    args = parser.parse_args()
    pack = json.loads(args.pack.read_text())
    path = args.output / pack['update']['file']
    pieces = build(pack, build_pack.eb_release.load(), args.old, args.new, args.installer, path)
    print(f'{path}: {path.stat().st_size} bytes, {sum(length for _, length in pieces)} of them for {len(pieces)} places in the image')


if __name__ == '__main__':
    main()
