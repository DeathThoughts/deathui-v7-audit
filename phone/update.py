#!/usr/bin/env python3
"""Make an update package for Android's update_engine from an image of the system partition and what changes in it.

The changes come from a small update zip of pack/make_update.py (--zip), or are made up for a test (--trial): one line
of /system/etc/hosts, and 20 MiB inside a big app that the test does not start. The package holds the changed blocks and
tells the engine to take all others from the installed system, whose hash it checks first. Other partitions can go in
as a whole (--whole init_boot=FILE), and the first package needs the start image of start_image.py. The update is a
partial one: the engine copies every partition that the package does not name from the running slot to the other one.

The compression (--compression) only says how the engine stores the changes until they are merged. The engine of
DeathUI 9 refuses "none", which would need no snapuserd at the start.

Without --key it makes a throwaway key. Nothing signed with that key belongs on a phone. The format is described in
system/update_engine/update_metadata.proto of AOSP.
"""
import argparse
import base64
import bz2
import hashlib
import json
import random
import re
import struct
import subprocess
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BLOCK, PIECE, COPY = 4096, 2 << 20, 512 << 20
REPLACE, REPLACE_BZ, SOURCE_COPY = 0, 1, 4
GROUP, GROUP_SIZE = b'group_basic', 13417578496
# Of the system that DeathUI 9 comes from. The engine refuses an older one.
DATE, PATCH_LEVEL = 1793750174, '2026-11-05'
TRIAL_FILE, TRIAL_APP = '/system/etc/hosts', '/system/priv-app/SamsungSmartSuggestions/SamsungSmartSuggestions.apk'
OLD_LINE, NEW_LINE = b'ip6-localhost', b'deathui-build'


def varint(value):
    data = b''
    while value > 127:
        data += bytes([value & 127 | 128])
        value >>= 7
    return data + bytes([value])


def number(field, value):
    return varint(field << 3) + varint(value)


def message(field, data):
    return varint(field << 3 | 2) + varint(len(data)) + data


def extent(at, size):
    return number(1, at // BLOCK) + number(2, size // BLOCK)


def zip_changes(path):
    """The changed places of a small update zip: {offset: new content}."""
    with zipfile.ZipFile(path) as update:
        image, = json.loads(update.read('META-INF/com/deathui/install.json'))['images']
        with update.open(image['file']) as content:
            changes = {at: content.read(size) for at, size in image['pieces']}
    return changes, image['sha256']


def trial_changes(image):
    def first_place(name):
        listing = subprocess.run(['dump.erofs', '-e', f'--path={name}', image], capture_output=True, text=True).stdout
        return int(re.search(r'^ +0: .*\| +\d+ : +(\d+)\.\.', listing, re.M)[1])

    with open(image, 'rb') as file:
        at = first_place(TRIAL_FILE)
        file.seek(at // BLOCK * BLOCK)
        block = file.read(BLOCK)
    start = block.index(OLD_LINE, at % BLOCK)
    noise = random.Random(9).randbytes(20 << 20)
    return {at // BLOCK * BLOCK: block[:start] + NEW_LINE + block[start + len(NEW_LINE):],
            first_place(TRIAL_APP) + (50 << 20): noise}


def cut(changes):
    """No piece larger than the engine likes to unpack at once."""
    return {at + start: data[start:start + PIECE] for at, data in sorted(changes.items())
            for start in range(0, len(data), PIECE)}


def hash_of(image, at, size, changes=None):
    """SHA-256 of a part of the image, with the changes laid over it."""
    digest, end = hashlib.sha256(), at + size
    with open(image, 'rb') as file:
        for place in sorted(changes or {}) + [end]:
            file.seek(at)
            while at < place:
                data = file.read(min(8 << 20, place - at))
                digest.update(data)
                at += len(data)
            if place < end:
                digest.update(changes[place])
                at += len(changes[place])
    return digest.digest()


def operations(image, size, changes, start=0):
    """The installation steps in the order of their blocks, and the data that they need, which begins at `start`."""
    steps, copies, blobs, at = [], [], b'', 0
    for place in sorted(changes) + [size]:
        while at < place:
            part = min(COPY, place - at)
            copies.append((len(steps), at, part))
            steps.append(None)
            at += part
        if place < size:
            new = changes[place]
            packed = bz2.compress(new)
            kind, data = (REPLACE_BZ, packed) if len(packed) < len(new) else (REPLACE, new)
            steps.append(number(1, kind) + number(2, start + len(blobs)) + number(3, len(data))
                         + message(6, extent(place, len(new))) + message(8, hashlib.sha256(data).digest()))
            blobs += data
            at += len(new)
    with ThreadPoolExecutor(4) as pool:
        hashes = pool.map(lambda copy: hash_of(image, *copy[1:]), copies)
    for (index, place, part), digest in zip(copies, hashes):
        steps[index] = (number(1, SOURCE_COPY) + message(4, extent(place, part)) + message(6, extent(place, part))
                        + message(9, digest))
    return steps, blobs


def signature(data, key):
    signed = subprocess.run(['openssl', 'dgst', '-sha256', '-sign', key], input=data, check=True,
                            capture_output=True).stdout
    return message(1, message(2, signed) + varint(3 << 3 | 5) + struct.pack('<I', len(signed)))


def partition(name, image, changes, start, date, whole=False, break_base=False):
    """The part of the manifest about one partition, the data that it needs, and the hash of the new content."""
    size, changes = image.stat().st_size, cut(changes)
    if size % BLOCK or any(at % BLOCK or len(data) % BLOCK for at, data in changes.items()):
        raise ValueError('the image and every change have to be whole blocks')
    with ThreadPoolExecutor(2) as pool:
        old, new = pool.map(lambda laid_over: hash_of(image, 0, size, laid_over), (None, changes))
    steps, blobs = operations(image, size, changes, start)
    if break_base:
        steps = [step.replace(message(9, step[-32:]), message(9, bytes(32))) for step in steps]
    entry = message(1, name.encode()) + number(2, 0)
    if not whole:
        entry += message(6, number(1, size) + message(2, old))
    entry += (message(7, number(1, size) + message(2, new)) + b''.join(message(8, step) for step in steps)
              + message(17, str(date).encode()))
    return entry, blobs, new


def throwaway_key(stem):
    """A key and its certificate for one test."""
    key, certificate = (Path(f'{stem}.throwaway.{kind}') for kind in ('key', 'crt'))
    subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-sha256', '-days', '365', '-subj',
                    '/CN=Throwaway test key', '-keyout', key, '-out', certificate], check=True, capture_output=True)
    return key, certificate


def write_certificates(file, certificate):
    """The file in which the engine looks for the keys that it trusts."""
    with zipfile.ZipFile(file, 'w') as trusted:
        trusted.write(certificate, 'update.x509.pem')


def headers(data, head):
    """What the engine wants to know about a package before it reads it."""
    def text(content):
        return base64.b64encode(hashlib.sha256(content).digest()).decode()

    return (f'FILE_HASH={text(data)}\nFILE_SIZE={len(data)}\n'
            f'METADATA_HASH={text(data[:head])}\nMETADATA_SIZE={head}\n')


def package(image, changes, key, compression, date, patch_level, whole=None, break_base=False):
    """The whole package, the hash of the new system and the size of the manifest with its header."""
    system, blobs, new = partition('system', image, changes, 0, date, break_base=break_base)
    dynamic = message(1, message(1, GROUP) + number(2, GROUP_SIZE) + message(3, b'system')) + number(2, 1)
    if compression != 'none':
        # The room that the engine reserves for the changes, and the format that the snapuserd of Android 14 reads.
        system += number(19, sum(map(len, changes.values())) + (48 << 20)) + number(20, 1 << 16)
        dynamic += number(3, 1) + message(4, compression.encode()) + number(5, 2)
    entries = [system]
    for name, file in (whole or {}).items():
        entry, more, _ = partition(name, file, {0: file.read_bytes()}, len(blobs), date, whole=True)
        entries.append(entry)
        blobs += more
    signed_size = len(signature(b'', key))
    manifest = (number(3, BLOCK) + number(4, len(blobs)) + number(5, signed_size) + number(12, 8)
                + b''.join(message(13, entry) for entry in entries) + number(14, date) + message(15, dynamic)
                + number(16, 1) + message(18, patch_level.encode()))
    head = b'CrAU' + struct.pack('>QQI', 2, len(manifest), signed_size) + manifest
    return head + signature(head, key) + blobs + signature(head + blobs, key), new, len(head)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('image', type=Path, help='the system image that is installed')
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--zip', type=Path, help='a small update zip of pack/make_update.py that fits the image')
    source.add_argument('--trial', action='store_true')
    parser.add_argument('--whole', action='append', default=[], metavar='PARTITION=FILE',
                        type=lambda text: (text.split('=', 1)[0], Path(text.split('=', 1)[1])),
                        help='another partition, replaced as a whole')
    parser.add_argument('--compression', default='lz4', choices=('lz4', 'gz', 'none'))
    parser.add_argument('--date', type=int, default=DATE, help='build date of the new system in seconds')
    parser.add_argument('--patch-level', default=PATCH_LEVEL)
    parser.add_argument('--key', type=Path, help='RSA key in PEM format')
    parser.add_argument('--certificate', type=Path, help='its certificate')
    parser.add_argument('--wrong-base', action='store_true', help='make a package for another installed system')
    parser.add_argument('--output', type=Path, required=True, help='folder of this package')
    args = parser.parse_args()
    if bool(args.key) != bool(args.certificate):
        parser.error('--key and --certificate belong together')
    args.output.mkdir(parents=True, exist_ok=True)
    changes, wanted = zip_changes(args.zip) if args.zip else (trial_changes(args.image), None)
    key, certificate = args.key, args.certificate
    if not key:
        # Beside the package, not in it: the package's folder goes onto the disk.
        key, certificate = throwaway_key(args.output.parent / args.output.name)
    data, new, head = package(args.image, changes, key, args.compression, args.date, args.patch_level,
                              dict(args.whole), args.wrong_base)
    if wanted and new.hex() != wanted:
        raise SystemExit(f'the changes do not turn {args.image} into the image of the zip')

    (args.output / 'payload.bin').write_bytes(data)
    (args.output / 'headers').write_text(headers(data, head))
    write_certificates(args.output / 'otacerts.zip', certificate)
    print(f'{args.output}: {len(data)} bytes, the new image is {new.hex()}')


if __name__ == '__main__':
    main()
