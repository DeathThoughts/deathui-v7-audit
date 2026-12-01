#!/usr/bin/env python3
"""Change only the per-partition device name on S741BXXS3AZK1 images."""
import argparse
import re
import subprocess
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('images', type=Path)
parser.add_argument('--dump-erofs', default='dump.erofs')
args = parser.parse_args()
extent = re.compile(r'^\s*\d+:\s+(\d+)\.\.\s*(\d+)\s*\|\s*\d+\s*:\s*(\d+)\.\.\s*(\d+)', re.M)
changes = []
for partition in ('system', 'system_ext', 'product'):
    image = args.images / f'{partition}.img'
    path = '/system/build.prop' if partition == 'system' else '/etc/build.prop'
    command = [args.dump_erofs, '--path=' + path, image]
    contents = subprocess.check_output([*command, '--cat'])
    prefix = f'ro.product.{partition}.device='.encode()
    match = re.search(rb'^' + re.escape(prefix + b'essi') + rb'$', contents, re.M)
    if not match or b'S741BXXS3AZK1' not in contents:
        raise ValueError(f'unexpected build or device name in {image}')
    offset = match.end() - 4
    for values in extent.findall(subprocess.check_output([*command, '-e'], text=True)):
        start, end, physical, physical_end = map(int, values)
        if start <= offset and offset + 4 <= end and end - start == physical_end - physical:
            where = physical + offset - start
            with image.open('rb') as handle:
                handle.seek(where)
                if handle.read(4) != b'essi':
                    raise ValueError(f'raw extent does not match {image}')
            changes.append((image, where, command, prefix))
            break
    else:
        raise ValueError(f'no raw extent for {image}')

for image, offset, command, prefix in changes:
    with image.open('r+b') as handle:
        handle.seek(offset)
        handle.write(b'a55x')
    if prefix + b'a55x' not in subprocess.check_output([*command, '--cat']):
        raise ValueError(f'property readback failed for {image}')
