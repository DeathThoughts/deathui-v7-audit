#!/usr/bin/env python3
"""Make the small recovery zip that turns the system image of an earlier build into the new one.

It has the installer of the pack and only the blocks that differ, so nobody has to download 7 GB again for a change of a
few KB. The edition manifest pins the images: "update" names those that a phone can have now, and "corrected_system" is
the new one. Before it writes, the installer compares the whole partition, with the new blocks in it, with the new pin. So
one zip is enough for several builds: it has every block in which one of them differs from the new one.
"""
import argparse
import contextlib
import hashlib
import json
import stat
import zipfile
from pathlib import Path

import build_pack

BLOCK = 4096
PIECES = 'system.pieces'


def compare(olds, new):
    """Return the pins of the old images and of the new one, the places where the new one differs from any of the old
    ones, as [start, length], and what it has there."""
    sums = [hashlib.sha256() for _ in (*olds, new)]
    pieces, blocks, at = [], [], 0
    with contextlib.ExitStack() as stack:
        files = [stack.enter_context(path.open('rb')) for path in (*olds, new)]
        while True:
            *before, after = read = [file.read(4 << 20) for file in files]
            if any(len(data) != len(after) for data in before):
                raise ValueError('the images have different sizes')
            if not after:
                break
            for held, data in zip(sums, read):
                held.update(data)
            before = [data for data in before if data != after]
            for start in range(0, len(after), BLOCK) if before else ():
                block = after[start:start + BLOCK]
                if all(block == data[start:start + BLOCK] for data in before):
                    continue
                if pieces and sum(pieces[-1]) == at + start:
                    pieces[-1][1] += len(block)
                else:
                    pieces.append([at + start, len(block)])
                blocks.append(block)
            at += len(after)
    return [{'size': at, 'sha256': held.hexdigest()} for held in sums], pieces, b''.join(blocks)


def build(pack, lock, olds, new, installer, output):
    update = pack['update']
    build_pack.check_names([update['file'], update['name'].replace(':', '')])
    pins, pieces, blocks = compare(olds, new)
    for path, held, want in zip((*olds, new), pins, (*update['from'], pack['corrected_system']), strict=True):
        if held != build_pack.pin(want):
            raise ValueError(f'{path} is not the pinned image')
    manifest = {
        'name': update['name'],
        'from': f"{pack['name']}, {' or '.join(old['name'] for old in update['from'])}",
        # No stock partitions: the pack compared them when it was installed, and this leaves them alone.
        'models': {model: {'firmware': profile['firmware']} for model, profile in lock['profiles'].items()},
        'images': [{'partition': 'system', 'models': list(lock['profiles']), 'file': PIECES, **pins[-1], 'pieces': pieces}],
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
    parser.add_argument('--old', type=Path, required=True, nargs='+', help='the system images of the earlier builds, in the order of the manifest')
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
