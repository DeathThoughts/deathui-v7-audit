#!/usr/bin/env python3
"""Give the phone's start image (init_boot) a newer snapuserd.

After an update of Android's own kind, snapuserd serves the changed blocks until they are merged. The one of the A55's
firmware does not know an option that the init of Android 17 gives it, and OrangeFox and TWRP bring an even older one in
the same place, where the phone takes it first. The files of init_boot win over the ones of the recovery, so a newer
snapuserd at that place in init_boot serves everybody. docs/OTA.md has the story.

The new one comes from the init_boot of a LineageOS 24 build for the A55, which is Android 17 too and built from open
source. Samsung's signature and the AVB footer behind the ramdisk are left out, because they would not fit any more. An
unlocked phone starts without them: the init_boot of LineageOS has no signature of Samsung either.
"""
import argparse
import struct
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import a55x_vendor_boot as images  # noqa: E402
import kernel_boot  # noqa: E402

PAGE = 4096
SOURCE, PLACE = 'system/bin/snapuserd_ramdisk', 'first_stage_ramdisk/system/bin/snapuserd'


def read(image):
    """The files in the ramdisk of an init_boot."""
    size, = struct.unpack('<I', image[12:16])
    if image[:8] != b'ANDROID!' or struct.unpack('<I', image[8:12]) != (0,):
        raise ValueError('this is no init_boot image')
    return images.fragment_files(images.Fragment('', 0, (), image[PAGE:PAGE + size], 0))


def write(image, files):
    """The same image with other files."""
    archive = kernel_boot.archive([(name, entry.mode, entry.data, (0, 0)) for name, entry in sorted(files.items())])
    ramdisk = subprocess.run(['lz4', '-l', '-12', '-c'], input=archive, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, check=True).stdout
    new = image[:12] + struct.pack('<I', len(ramdisk)) + image[16:PAGE] + ramdisk
    if len(new) > len(image):
        raise ValueError('the new files do not fit')
    return new.ljust(len(image), b'\0')


def repair(image, donor):
    files = read(image)
    program = read(donor)[SOURCE]
    # The option is the "no" form of the flag ublk.
    if b'\0ublk\0' not in program.data:
        raise ValueError('the snapuserd of the donor does not know the option either')
    for folder in ('first_stage_ramdisk/system', 'first_stage_ramdisk/system/bin'):
        files.setdefault(folder, images.CpioEntry(0o040755, b''))
    return write(image, files | {PLACE: images.CpioEntry(0o100755, program.data)})


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('image', type=Path, help='the stock init_boot of the model')
    parser.add_argument('donor', type=Path, help='the init_boot of a LineageOS 24 build')
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    args.output.write_bytes(repair(args.image.read_bytes(), args.donor.read_bytes()))


if __name__ == '__main__':
    main()
