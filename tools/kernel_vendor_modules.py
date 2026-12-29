#!/usr/bin/env python3
"""Take the kernel modules out of an A55 vendor_boot image, for tools/kernel_kmi.py.

Without --bank these are the modules that a stock image loads for Android. With --bank NAME they are one bank of our
recoveries (a55x-module-sets/NAME), which the selector puts in place of the stock ones at every start.
"""

import argparse
from pathlib import Path
import stat
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from a55x_vendor_boot import fragment_files, parse_image  # noqa: E402

RECOVERY = 2


def modules(data, bank=None):
    """Return {file name: content} of the modules of a vendor_boot image."""
    found = {}
    for fragment in parse_image(data).fragments:
        if bank is None and fragment.kind == RECOVERY:
            continue
        for path, entry in fragment_files(fragment).items():
            parts = path.split('/')
            if not path.endswith('.ko') or not stat.S_ISREG(entry.mode):
                continue
            if (parts[0] == 'a55x-module-sets') != (bank is not None) or (bank is not None and parts[1] != bank):
                continue
            if found.setdefault(parts[-1], entry.data) != entry.data:
                raise ValueError(f'two different files are named {parts[-1]}')
    if not found:
        raise ValueError('no module' + (f' in the bank {bank}' if bank else ''))
    return found


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n', 1)[0])
    parser.add_argument('image', type=Path)
    parser.add_argument('output', type=Path, help='a folder that does not exist yet')
    parser.add_argument('--bank')
    args = parser.parse_args(argv)
    try:
        found = modules(args.image.read_bytes(), args.bank)
        args.output.mkdir(parents=True)
        for name, content in found.items():
            (args.output / name).write_bytes(content)
    except (OSError, ValueError) as error:
        parser.exit(1, f'{parser.prog}: {error}\n')
    print(f'{len(found)} modules')


if __name__ == '__main__':
    main()
