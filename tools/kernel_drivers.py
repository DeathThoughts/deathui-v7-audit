#!/usr/bin/env python3
"""Put our own drivers in place of the stock vendor_boot modules, except those that the phone needs from stock.

usage: kernel_drivers.py BUILD STOCK OUT

BUILD is the build folder after `make modules`, STOCK a folder with the stock modules of one model. `drivers` in
kernel/pins.json names the source folders whose modules stay stock, each with its reason. OUT gets:
  ours/           the modules of our build, which may be published
  set/            what the phone would load: ours, and the stock ones that stay (stock files, never publish)
  from-stock.txt  the modules that stay stock, and why
"""
import argparse
import json
from pathlib import Path, PurePosixPath
import shutil

PINS = Path(__file__).resolve().parent.parent / 'kernel' / 'pins.json'


class Stop(SystemExit):
    pass


def choose(built, stock, keep, suffix):
    """({our file name: path in the build}, {stock file name: reason}) for the stock module names."""
    ours, left, used = {}, {}, set()
    for name in sorted(stock):
        # The newer source names the power chip modules without the chip suffix that stock has.
        own = name if name in built else name.replace(suffix, '')
        if own not in built:
            raise Stop(f'{name}: our build has no such driver')
        path = PurePosixPath(built[own])
        folder = next((f for f in keep if PurePosixPath(f) in path.parents), None)
        if folder:
            used.add(folder)
            left[name] = keep[folder]
        else:
            ours[own] = built[own]
    if set(keep) - used:
        raise Stop(f'no stock module comes from {" ".join(sorted(set(keep) - used))}')
    return ours, left


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('build', type=Path)
    parser.add_argument('stock', type=Path)
    parser.add_argument('out', type=Path, help='a folder that does not exist yet')
    args = parser.parse_args(argv)
    pins = json.loads(PINS.read_text())['drivers']
    built = {}
    for path in args.build.rglob('*.ko'):
        if path.name in built:
            raise Stop(f'two drivers are named {path.name}')
        built[path.name] = path.relative_to(args.build).as_posix()
    stock = {path.name: path for path in args.stock.rglob('*.ko')}
    ours, left = choose(built, stock, pins['stay_stock'], pins['stock_suffix'])

    for folder in ('ours', 'set'):
        (args.out / folder).mkdir(parents=True)
    for name, path in ours.items():
        for folder in ('ours', 'set'):
            shutil.copyfile(args.build / path, args.out / folder / name)
    for name in left:
        shutil.copyfile(stock[name], args.out / 'set' / name)
    (args.out / 'from-stock.txt').write_text(''.join(f'{name}\t{why}\n' for name, why in left.items()))
    print(f'{len(ours)} drivers of our own, {len(left)} stay stock')


if __name__ == '__main__':
    main()
