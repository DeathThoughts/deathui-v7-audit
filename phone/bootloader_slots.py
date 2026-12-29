#!/usr/bin/env python3
"""Ask the A55's own bootloader what it does with the slots as a start of the virtual phone left them.

  bootloader_slots.py BL_A556BXXSABYI1_....tar.md5 work/phone --after install
  bootloader_slots.py BL_A556BXXSABYI1_....tar.md5 work/phone --after install --android fails

The BL file is in the firmware of the phone, and Samfw's zip around it works too. The slot record and the marks of both
boot areas come from the disks of the virtual phone. The slot code of the main bootloader then runs as a normal program,
one start of the phone after the other. bootloader-slots.c says which parts are pretended.

No file of Samsung belongs into this repository, so the bootloader has to come from the firmware each time.
"""
import argparse
import hashlib
import json
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
# The bootloaders that were read, by their sha256: the firmware, and where two functions lie that differ in place.
KNOWN = {
    '91f9dd39ae9ec4fd948b5c10c6d51462995622f8b346575be48e8b041393c00c': ('A556BXXSABYI1', '8d424', 'aa8a8'),
    '3e37d26dc9b9701d136c83d59c3a6509d394d1c1ac8b6664efc92c7fc6696c25': ('A556EXXSABYI4', '8d200', 'aa680')}
RECORD, MARKS = (2048, 32), (42 * 4096, 2 * 4096)


def main_bootloader(path):
    """sboot.bin out of the BL file, or out of the zip around it."""
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as outer:
            name = next(name for name in outer.namelist() if name.startswith('BL_') and '.tar' in name)
            with tempfile.TemporaryDirectory() as folder:
                return main_bootloader(Path(outer.extract(name, folder)))
    with tarfile.open(path) as archive:
        packed = archive.extractfile('sboot.bin.lz4').read()
    return subprocess.run(['lz4', '-dc'], input=packed, stdout=subprocess.PIPE, check=True).stdout


def read_disk(image, first, size):
    """A piece of a disk of the virtual phone. qemu-img copies whole sectors only."""
    with tempfile.NamedTemporaryFile() as out:
        subprocess.run(['qemu-img', 'dd', '-U', '-O', 'raw', 'bs=512', f'skip={first // 512}',
                        f'count={(first + size + 511) // 512}', f'if={image}', f'of={out.name}'], check=True)
        return Path(out.name).read_bytes()[first % 512:][:size]


def state(phone, after):
    """The slot record and the marks of both boot areas, as that start left them."""
    first = json.loads((phone / 'layout.json').read_text())['slotinfo'][0]
    return {'record': read_disk(phone / f'{after}.qcow2', first + RECORD[0], RECORD[1]),
            'marks_a': read_disk(phone / f'{after}.fld_a.qcow2', *MARKS),
            'marks_b': read_disk(phone / f'{after}.fld_b.qcow2', *MARKS)}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('bootloader', type=Path, help='the BL file of the firmware')
    parser.add_argument('phone', type=Path, help='the folder of the virtual phone')
    parser.add_argument('--after', required=True, metavar='START', help='the start that left the slots like this')
    parser.add_argument('--slot', choices='ab', default='a', help='the slot the phone runs from (default: a)')
    parser.add_argument('--android', choices=('works', 'fails'), default='works', help='in the other slot')
    parser.add_argument('--bootloader-of-the-other-slot', choices=('alive', 'dead'), default='alive', dest='other')
    args = parser.parse_args()
    code = main_bootloader(args.bootloader)
    digest = hashlib.sha256(code).hexdigest()
    if digest not in KNOWN:
        parser.error(f'nobody has read this bootloader yet, its functions can lie elsewhere: {digest}')
    firmware, *places = KNOWN[digest]
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        (folder / 'sboot.bin').write_bytes(code)
        for name, data in state(args.phone, args.after).items():
            (folder / name).write_bytes(data)
        subprocess.run(['aarch64-linux-gnu-gcc', '-static', '-O1', '-Wall', '-o', folder / 'slots',
                        HERE / 'bootloader-slots.c'], check=True)
        print(f'The main bootloader of {firmware}, after "{args.after}":', flush=True)
        subprocess.run(['qemu-aarch64-static', folder / 'slots',
                        *(folder / name for name in ('sboot.bin', 'record', 'marks_a', 'marks_b')),
                        '1' if args.slot == 'a' else '2', args.android, args.other, *places], check=True)


if __name__ == '__main__':
    main()
