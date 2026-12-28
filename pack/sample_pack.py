#!/usr/bin/env python3
"""Build a pack with made-up images, and an update for it, for the tests: the names and the layout are the real ones.

An input that is already in the inputs directory, such as a real recovery, is used as it is.
"""
import argparse
import copy
import hashlib
import json
import random
from pathlib import Path

import build_pack
import make_update

MIB = 1 << 20
SYSTEM = 9 * MIB + 4096


def make_up(path, name, size, hole=0):
    """Write half random and half constant data, which deflates like an image, after an optional hole of zeros."""
    noise = random.Random(name)
    digest = hashlib.sha256()
    with path.open('xb') as file:
        for _ in range(hole // MIB):
            digest.update(bytes(MIB))
        file.seek(hole // MIB * MIB)
        for start in range(0, size, 8192):
            block = (noise.randbytes(4096) + bytes([start // 8192 % 251]) * 4096)[:size - start]
            digest.update(block)
            file.write(block)
    return {'bytes': path.stat().st_size, 'sha256': digest.hexdigest()}


def sample(pack, lock, inputs, stock, hole=0):
    """Return copies of the pack and the lock with the pins of made-up files, and write those files."""
    pack, lock = copy.deepcopy(pack), copy.deepcopy(lock)
    inputs.mkdir(parents=True, exist_ok=True)

    def add(name, size, hole=0):
        path = inputs / 'new'
        entry = make_up(path, name, size, hole)
        path.replace(inputs / entry['sha256'])
        return entry

    pack['corrected_system'] = add('system', SYSTEM, hole)
    for model, profile in lock['profiles'].items():
        profile['vendor'] |= add(f'vendor {model}', 2 * MIB + 4096 * len(model))
        (stock / model).mkdir(parents=True)
        for number, part in enumerate(build_pack.STOCK, 1):
            profile['stock'][part] |= make_up(stock / model / f'{part}.img', f'{part} {model}', number * 65536)
        # The two models' product partitions have different sizes, and the flash scripts look at that.
        path = stock / model / 'product.img'
        path.unlink()
        profile['stock']['product'] |= make_up(path, f'product {model}', 3 * MIB + 4096 * list(lock['profiles']).index(model))
    for members in (*pack['odin'].values(), pack['files']):
        for name, sha256 in members.items():
            if not (inputs / sha256).exists():
                members[name] = add(name, 65536)['sha256']
    return pack, lock


def sample_update(pack, lock, inputs, installer, output, hole=0):
    """Make up the next system image and the zip that updates to it. Return the pack with the pins of both."""
    path = inputs / 'next system'
    make_up(path, 'system', SYSTEM, hole)
    size = path.stat().st_size
    with path.open('r+b') as file:
        # The ends, and a MiB in the middle, where a recovery can have mapped the partition in two pieces.
        for start, length in ((0, 4096), (size // 2 // 4096 * 4096, MIB), (size - 4096, 4096)):
            file.seek(start)
            file.write(random.Random(start).randbytes(length))
        file.seek(0)
        system = {'bytes': size, 'sha256': hashlib.file_digest(file, 'sha256').hexdigest()}
    update = {'name': f'{pack["name"]} - Update', 'file': 'Update.zip', 'from': [{'name': 'BUILD 1', **pack['corrected_system']}]}
    pack = pack | {'corrected_system': system, 'update': update}
    make_update.build(pack, lock, [inputs / update['from'][0]['sha256']], path, installer, output / update['file'])
    return pack


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--inputs', type=Path, required=True)
    parser.add_argument('--installer', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True, help='directory for the pack, the made-up stock partitions and the update')
    parser.add_argument('--hole', type=int, default=0, help='zeros in front of the system image, in MiB')
    parser.add_argument('--pack', type=Path, default=build_pack.HERE / 'pack.json',
                        help='the edition manifest: pack.json (default) or afterlife.json')
    args = parser.parse_args()
    pack = json.loads(args.pack.read_text())
    pack, lock = sample(pack, build_pack.eb_release.load(), args.inputs, args.output / 'stock', args.hole * MIB)
    build_pack.build(pack, lock, args.inputs, args.installer, args.output / pack['file'])
    (args.output / 'update').mkdir()
    sample_update(pack, lock, args.inputs, args.installer, args.output / 'update', args.hole * MIB)


if __name__ == '__main__':
    main()
