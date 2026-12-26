#!/usr/bin/env python3
"""Change the frozen system image in place: two corrections, the build number, and no updater.

docs/DEATHUI9-PACK.md says why. In the EROFS image each of the two files is a compressed piece of its own. The new
contents have the same length and fit in the same blocks, so no other byte of the image changes, and the result has
to be the image that pack.json pins. That hash depends on liblz4, and Ubuntu 24.04 has the right one.
"""
import argparse
import ctypes
import hashlib
import json
import struct
from pathlib import Path
from typing import Callable, NamedTuple

# Settings shows this under About phone > Software information. DeathUI 8 had
# "DeathUI-ELITE [A55X] [S731BXXS5AZBB] [STABLE - BUILD 7]", with the firmware the ROM was ported from.
BUILD_NUMBER = b'DeathUI-REVIVED [A55X] [S741BXXS3AZK1] [BETA - BUILD 1]'

SWAP_LIMIT = b'''\
# DeathUI: swap limits of the phone this system comes from. Its own vendor
# sets them; the A55 vendor does not.
ro.slmk.swap_free_low_percentage=15
ro.slmk.override.ro.product.first_api_level=36
'''


def build_prop(old):
    """Set the build number, and give lmkd the swap limit of the donor phone. A comment makes room for both."""
    key = b'\nro.build.display.id='
    start = old.index(key) + len(key)
    new = old[:start] + BUILD_NUMBER + old[old.index(b'\n', start):]
    start, end = new.index(b'# The following backported fixes'), new.index(b'ro.build.backported_fixes.alias_bitset')
    filler = len(old) - len(new) + end - start - len(SWAP_LIMIT) - 1
    if filler < 1:
        raise ValueError('the comment is too short for the new lines')
    return new[:start] + SWAP_LIMIT + b'#' * filler + b'\n' + new[end:]


def game_queue(old):
    """Leave the packets of games in queue 0 of the modem: the instruction `r1 = 1` becomes `r1 = 0`."""
    before, after = bytes.fromhex('b701000001000000'), bytes.fromhex('b701000000000000')
    if old[0x6d0:0x6d8] != before:
        raise ValueError('the instruction is not where it should be')
    return old[:0x6d0] + after + old[0x6d8:]


def no_updater(old):
    """Take the updater out: Android passes over an app folder without an .apk.

    These bytes are the inode of the folder and its list of files. After an install without a format, Android would
    still take the app from its cache, unless the folder is newer than the cache. So it gets the date 1 January 2035.
    """
    name = old.index(b'FotaAgent.apk')
    return old[:32] + struct.pack('<Q', 2051222400) + old[40:name] + b'FotaAgent.off' + old[name + 13:]


class Change(NamedTuple):
    name: str
    offset: int  # of its blocks in the image
    room: int  # bytes in these blocks
    size: int  # bytes in the file. The same number as in room means that it is not compressed.
    before: str
    after: str
    edit: Callable


CHANGES = (
    Change('/system/build.prop', 36864, 4096, 8609,
           'a310d120c60f898f8561ed87f36661102b246ab30bf68f5ce1af1b6df18ab9f3',
           'd54af59dfca73736d4ea1d3eee4840753fe9314f8105710e94966571b881a8b2', build_prop),
    Change('/system/etc/bpf/tosMarker.bpf', 1964552192, 8192, 13264,
           'abb48e3e2837f0fdba0b6ce49660df0b3dc922a22139adbe66af2f057fae97d6',
           'af2fbdb3b064a7b4dd6f5d7c6807c72fd84d249fbafa8fc6714466945989ccd1', game_queue),
    Change('/system/priv-app/FotaAgent', 3909778304, 164, 164,
           'a5bbf4283d6ae23e8ef1c63e828d6fc3763554bdac0a244880e7b5739f3aff27',
           '9e02509d2beb2b22a331c7b549740e6129586c426b562a0fc67d04f1ba689cec', no_updater),
)


def unpack(lz4, blocks, size):
    """EROFS puts the compressed data at the end of its blocks, behind zeros. LZ4 data never begins with one."""
    if len(blocks) == size:
        return blocks
    data = blocks.lstrip(b'\0')
    output = ctypes.create_string_buffer(size)
    if lz4.LZ4_decompress_safe(data, output, len(data), size) != size:
        raise ValueError('the blocks do not hold the file')
    return output.raw


def pack(lz4, data, room):
    if len(data) == room:
        return data
    output = ctypes.create_string_buffer(room)
    length = lz4.LZ4_compress_HC(data, output, len(data), room, 12)
    if length <= 0:
        raise ValueError('the new contents do not fit in the blocks')
    return output.raw[:length].rjust(room, b'\0')


def patch(image, changes=CHANGES):
    """Write the changes into an open image, or none of them if something is not as expected."""
    lz4 = ctypes.CDLL('liblz4.so.1')
    writes = []
    for change in changes:
        image.seek(change.offset)
        old = unpack(lz4, image.read(change.room), change.size)
        if hashlib.sha256(old).hexdigest() != change.before:
            raise ValueError(f'{change.name} is not the one of the frozen image')
        new = change.edit(old)
        blocks = pack(lz4, new, change.room)
        if hashlib.sha256(new).hexdigest() != change.after or unpack(lz4, blocks, change.size) != new:
            raise ValueError(f'{change.name} did not become the corrected one')
        writes.append((change.offset, blocks))
    for offset, blocks in writes:
        image.seek(offset)
        image.write(blocks)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('image', type=Path, help='a copy of the frozen system image, which is changed')
    args = parser.parse_args()
    pinned = json.loads((Path(__file__).resolve().parent / 'pack.json').read_text())['corrected_system']
    with args.image.open('r+b') as image:
        patch(image)
        image.seek(0)
        sha256 = hashlib.file_digest(image, 'sha256').hexdigest()
    if (args.image.stat().st_size, sha256) != (pinned['bytes'], pinned['sha256']):
        raise SystemExit(f'{args.image} is not the corrected image of pack.json: {sha256}')
    print(f'{sha256}  {args.image}')


if __name__ == '__main__':
    main()
