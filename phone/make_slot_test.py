#!/usr/bin/env python3
"""Make the file for a tester: slot-test.sh with a native update to BUILD 3 behind it, for both models.

  make_slot_test.py BUILD-1.img DeathUI-9-Revived-Update-to-BUILD-3.zip work/lineage-init_boot.img \\
      --stock SM-A556B=work/stock --stock SM-A556E=work-e/stock --output DeathUI-9-Slot-Test.sh

A package fits BUILD 1, 2 and 3: the zip has every block in which they differ, and the package takes from the phone only
blocks that are the same in all three. It brings the start image of start_image.py, one for each model.

The packages are signed with a key that is made for this file and not kept. The file holds changed blocks of Samsung's
files, so it goes to testers and not into this repository or an Actions artifact.
"""
import argparse
import hashlib
import json
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import start_image
import update

HERE = Path(__file__).resolve().parent
BLOCK, SCRIPT_BLOCKS = 4096, 5


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def fill(script, system, size, models):
    """The script with the hash of the new system, its size in KiB and one case for each model."""
    lines = []
    for model, values in models.items():
        lines += [f'{model})', *(f"    {name}='{value}'" for name, value in values.items()), '    ;;']
    for place, text in (('@SYSTEM@', system), ('@SIZE@', str(size)), ('# @MODELS@', '\n'.join(lines))):
        if script.count(place) != 1:
            raise ValueError(f'the script has no single {place}')
        script = script.replace(place, text)
    return script


def join(script, parts):
    """The script and what comes behind it. Every part begins at a block."""
    if len(script) > SCRIPT_BLOCKS * BLOCK:
        raise ValueError('the script does not fit into its blocks')
    data = script.ljust(SCRIPT_BLOCKS * BLOCK, b'\n')
    for part in parts:
        data += part + bytes(-len(part) % BLOCK)
    return data


def build(image, zip_file, donor, stocks, script, folder, firmware):
    changes, wanted = update.zip_changes(zip_file)
    key, certificate = update.throwaway_key(folder / 'slot-test')
    update.write_certificates(folder / 'otacerts.zip', certificate)

    def package(stock):
        model, place = stock
        original = (place / 'init_boot.img').read_bytes()
        repaired = folder / f'{model}.img'
        repaired.write_bytes(start_image.repair(original, donor.read_bytes()))
        data, new, head = update.package(image, changes, key, 'lz4', update.DATE, update.PATCH_LEVEL,
                                         {'init_boot': repaired})
        if new.hex() != wanted:
            raise ValueError(f'the changes do not turn {image} into the image of the zip')
        return model, sha256(original), data, update.headers(data, head).strip()

    with ThreadPoolExecutor(len(stocks)) as pool:
        packages = list(pool.map(package, stocks))
    parts, models = [(folder / 'otacerts.zip').read_bytes()], {}
    at = SCRIPT_BLOCKS + 1
    if len(parts[0]) > BLOCK:
        raise ValueError('the certificate does not fit into its block')
    for model, original, data, headers in packages:
        models[model] = {
            'firmware_wanted': firmware[model], 'start_image': original, 'certificate_at': SCRIPT_BLOCKS,
            'certificate_size': len(parts[0]), 'package_at': at, 'package_size': len(data),
            'package_sha256': sha256(data), 'package_headers': headers}
        parts.append(data)
        at += -(-len(data) // BLOCK)
    return join(fill(script, wanted, image.stat().st_size // 1024, models).encode(), parts)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('image', type=Path, help='the system image of BUILD 1')
    parser.add_argument('zip', type=Path, help='the small update zip from BUILD 1 and 2 to BUILD 3')
    parser.add_argument('donor', type=Path, help='the init_boot of a LineageOS 24 build')
    parser.add_argument('--stock', action='append', required=True, metavar='MODEL=FOLDER',
                        type=lambda text: (text.split('=', 1)[0], Path(text.split('=', 1)[1])))
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    profiles = json.loads((HERE.parent / 'references/eb-beta1.json').read_text())['profiles']
    firmware = {model: profile['firmware'] for model, profile in profiles.items()}
    with tempfile.TemporaryDirectory(dir=args.output.resolve().parent) as folder:
        data = build(args.image, args.zip, args.donor, args.stock, (HERE / 'slot-test.sh').read_text(), Path(folder),
                     firmware)
    args.output.write_bytes(data)
    print(f'{args.output}: {len(data)} bytes, {sha256(data)}')


if __name__ == '__main__':
    main()
