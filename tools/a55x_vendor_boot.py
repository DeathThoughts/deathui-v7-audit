#!/usr/bin/env python3
"""Read and verify existing Samsung A55 vendor_boot images."""

import argparse
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import struct
import subprocess
import tempfile
import time


HEADER_SIZE = 2128
FRAGMENT = struct.Struct('<III32s16I')
AVB_FOOTER = struct.Struct('>4sIIQQQ28x')
AVB_HEADER = struct.Struct('>4sIIQQI11QII47sx80x')
AVB_HASH = struct.Struct('>QQQ32s4I60x')
LZ4_LEGACY = b'\x02\x21\x4c\x18'
ZSTD = b'\x28\xb5\x2f\xfd'
NEWC = (b'070701', b'070702')
ARCHIVE_LIMIT = 256 * 1024 * 1024
ZERO_PADDING = re.compile(rb'\0*')
HEX_FIELDS = re.compile(rb'[0-9A-Fa-f]{104}')


@dataclass(frozen=True)
class Fragment:
    name: str
    kind: int
    board_id: tuple[int, ...]
    data: bytes
    offset: int


@dataclass(frozen=True)
class CpioEntry:
    mode: int
    data: bytes


@dataclass(frozen=True)
class VendorBoot:
    size: int
    sha256: str
    header: bytes
    version: int
    page_size: int
    board: str
    cmdline: str
    dtb: bytes
    bootconfig: bytes
    fragments: tuple[Fragment, ...]
    avb: dict | None
    signer_offset: int | None
    signer_version: str | None
    offsets: dict


def _align(length, alignment):
    return (length + alignment - 1) // alignment * alignment


def _text(data):
    return data.split(b'\0', 1)[0].decode('utf-8', errors='replace')


def _bounded(data, start, size, label):
    if start < 0 or size < 0 or start + size > len(data):
        raise ValueError(f'{label} is outside the image')
    return data[start:start + size]


def _hash_descriptors(vbmeta, image, offset, size):
    section = _bounded(vbmeta, offset, size, 'AVB descriptors')
    descriptors = []
    pos = 0
    while pos < len(section):
        tag, following = struct.unpack('>QQ', _bounded(section, pos, 16, 'AVB descriptor header'))
        if following % 8:
            raise ValueError('AVB descriptor size must be an 8-byte multiple')
        descriptor = _bounded(section, pos, 16 + following, 'AVB descriptor')
        pos += len(descriptor)
        if tag != 2:
            continue
        fixed = _bounded(descriptor, 0, AVB_HASH.size, 'AVB hash descriptor')
        _, _, data_size, algorithm, name_size, salt_size, digest_size, flags = AVB_HASH.unpack(fixed)
        algorithm = _text(algorithm)
        name = _bounded(descriptor, AVB_HASH.size, name_size, 'AVB partition name')
        salt_offset = AVB_HASH.size + name_size
        salt = _bounded(descriptor, salt_offset, salt_size, 'AVB hash salt')
        digest = _bounded(descriptor, salt_offset + salt_size, digest_size, 'AVB stored digest')
        partition = _text(name)
        computed = None
        if partition == 'vendor_boot' and digest and algorithm in ('sha256', 'sha512'):
            hashed = _bounded(image, 0, data_size, 'AVB hashed partition data')
            hasher = hashlib.new(algorithm, salt)
            hasher.update(hashed)
            computed = hasher.digest()
        descriptors.append({
            'partition': partition,
            'image_size': data_size,
            'algorithm': algorithm,
            'flags': flags,
            'digest': digest.hex(),
            'computed_digest': computed.hex() if computed is not None else None,
            'digest_matches': computed == digest if computed is not None else None,
        })
    return descriptors


def _avb(data, footer_offset, content_end):
    footer = _bounded(data, footer_offset, AVB_FOOTER.size, 'AVB footer')
    _, major, minor, original_size, vbmeta_offset, vbmeta_size = AVB_FOOTER.unpack(footer)
    if not (content_end <= original_size <= vbmeta_offset <= footer_offset
            and vbmeta_offset + vbmeta_size <= footer_offset):
        raise ValueError('invalid AVB footer offsets')
    vbmeta = _bounded(data, vbmeta_offset, vbmeta_size, 'AVB vbmeta')
    header = AVB_HEADER.unpack(_bounded(vbmeta, 0, AVB_HEADER.size, 'AVB vbmeta header'))
    (magic, required_major, required_minor, auth_size, aux_size, algorithm,
     _, _, _, _, _, _, _, _, descriptors_offset, descriptors_size,
     rollback, flags, rollback_location, release) = header
    if magic != b'AVB0':
        raise ValueError('invalid AVB vbmeta magic')
    aux_offset = AVB_HEADER.size + auth_size
    auxiliary = _bounded(vbmeta, aux_offset, aux_size, 'AVB auxiliary block')
    return {
        'footer_offset': footer_offset,
        'footer_version': f'{major}.{minor}',
        'original_image_size': original_size,
        'vbmeta_offset': vbmeta_offset,
        'vbmeta_size': vbmeta_size,
        'required_libavb_version': f'{required_major}.{required_minor}',
        'algorithm': algorithm,
        'rollback_index': rollback,
        'rollback_index_location': rollback_location,
        'flags': flags,
        'release': _text(release),
        'hash_descriptors': _hash_descriptors(auxiliary, memoryview(data)[:original_size],
                                             descriptors_offset, descriptors_size),
    }


def parse_image(data):
    """Parse a vendor_boot v4 image and recompute any vendor_boot hash descriptor."""
    header = _bounded(data, 0, HEADER_SIZE, 'vendor_boot header')
    magic, version, page_size, _, _, ramdisk_size = struct.unpack_from('<8s5I', header)
    if magic != b'VNDRBOOT' or version != 4:
        raise ValueError('expected a vendor_boot v4 header')
    if not 512 <= page_size <= 65536 or page_size & (page_size - 1):
        raise ValueError('invalid vendor_boot page size')
    (header_size, dtb_size, _, table_size, count, entry_size,
     bootconfig_size) = struct.unpack_from('<IIQ4I', header, 2096)
    if header_size != HEADER_SIZE or entry_size != FRAGMENT.size or count * entry_size != table_size:
        raise ValueError('invalid vendor_boot v4 header or fragment table size')
    offsets = {'header': 0, 'ramdisk': _align(header_size, page_size)}
    offsets['dtb'] = offsets['ramdisk'] + _align(ramdisk_size, page_size)
    offsets['table'] = offsets['dtb'] + _align(dtb_size, page_size)
    offsets['bootconfig'] = offsets['table'] + _align(table_size, page_size)
    bootconfig = _bounded(data, offsets['bootconfig'], bootconfig_size, 'bootconfig')
    dtb = _bounded(data, offsets['dtb'], dtb_size, 'DTB')
    table = _bounded(data, offsets['table'], table_size, 'fragment table')
    _bounded(memoryview(data), offsets['ramdisk'], ramdisk_size, 'vendor ramdisk')
    fragments = []
    names = set()
    entries = list(FRAGMENT.iter_unpack(table))
    position = 0
    for size, offset, *_ in sorted(entries, key=lambda entry: entry[1]):
        if offset != position or offset + size > ramdisk_size:
            raise ValueError('fragment entries must cover the vendor ramdisk without gaps or overlaps')
        position += size
    if position != ramdisk_size:
        raise ValueError('fragment entries do not cover the vendor ramdisk')
    for size, offset, kind, raw_name, *board_ids in entries:
        name = _text(raw_name)
        if name in names:
            raise ValueError(f'duplicate vendor ramdisk name: {name!r}')
        names.add(name)
        start = offsets['ramdisk'] + offset
        fragments.append(Fragment(name, kind, tuple(board_ids), data[start:start + size], offset))
    content_end = offsets['bootconfig'] + bootconfig_size
    # Samsung's trailer is outside the Android vendor_boot sections.
    signer = data.find(b'SignerVer', content_end, _align(content_end, page_size) + page_size)
    signer_version = None
    if signer >= 0:
        version_match = re.match(rb'SignerVer[0-9]{2}', data[signer:signer + 11])
        if version_match:
            signer_version = _text(version_match[0])
        else:
            signer = -1
    footer = len(data) - AVB_FOOTER.size
    avb = None
    if data[footer:footer + 4] != b'AVBf' and signer >= 0:
        # Accept the AVB footer preceding an OEM trailer as well as the normal EOF footer.
        footer = data.rfind(b'AVBf', content_end, signer)
    if footer >= content_end and data[footer:footer + 4] == b'AVBf':
        avb = _avb(data, footer, content_end)
    return VendorBoot(len(data), hashlib.sha256(data).hexdigest(), header, version, page_size,
                      _text(header[2080:2096]), _text(header[28:2076]), dtb, bootconfig,
                      tuple(fragments), avb, signer if signer >= 0 else None, signer_version, offsets)


def compression(data):
    if data[:4] == LZ4_LEGACY:
        return 'lz4-legacy'
    if data[:4] == ZSTD:
        return 'zstd'
    if data[:6] in NEWC:
        return 'cpio'
    return 'unknown'


def _decompress(command, data):
    # Give the decoder a separate input file so reading the bounded pipe cannot
    # deadlock against writing compressed data to its standard input.
    try:
        with tempfile.TemporaryFile() as source:
            source.write(data)
            source.seek(0)
            with subprocess.Popen([command, '-qdc'], stdin=source, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL) as process:
                deadline = time.monotonic() + 30
                output = bytearray()
                try:
                    with selectors.DefaultSelector() as ready:
                        ready.register(process.stdout, selectors.EVENT_READ)
                        while ready.select(max(0, deadline - time.monotonic())):
                            chunk = os.read(process.stdout.fileno(), 1024 * 1024)
                            if not chunk:
                                break
                            if len(output) + len(chunk) > ARCHIVE_LIMIT:
                                raise ValueError('decompressed ramdisk exceeds the inspection limit')
                            output.extend(chunk)
                            if time.monotonic() >= deadline:
                                raise TimeoutError
                        else:
                            raise TimeoutError
                    if process.wait(timeout=max(0, deadline - time.monotonic())):
                        raise ValueError(f'{command} rejected the compressed ramdisk')
                    return output
                except (TimeoutError, subprocess.TimeoutExpired) as exc:
                    raise ValueError(f'{command} ramdisk decompression timed out') from exc
                finally:
                    if process.poll() is None:
                        process.kill()
    except FileNotFoundError as exc:
        raise ValueError(f'{command} executable is required to inspect this ramdisk') from exc


def parse_cpio(data):
    """Inventory newc or crc archives in memory without following their symlinks."""
    result = {}
    start = cursor = 0
    while cursor < len(data):
        header = _bounded(data, cursor, 110, 'CPIO header')
        if header[:6] not in NEWC or not HEX_FIELDS.fullmatch(header[6:]):
            raise ValueError('invalid newc CPIO header')
        mode = int(header[14:22], 16)
        size = int(header[54:62], 16)
        name_size = int(header[94:102], 16)
        name = _bounded(data, cursor + 110, name_size, 'CPIO path')
        if not name.endswith(b'\0') or b'\0' in name[:-1]:
            raise ValueError('invalid CPIO path terminator')
        body = start + _align(cursor + 110 + name_size - start, 4)
        payload = _bounded(memoryview(data), body, size, 'CPIO entry data')
        cursor = start + _align(body + size - start, 4)
        if name == b'TRAILER!!!\0':
            if size:
                raise ValueError('CPIO trailer contains data')
            cursor = start = ZERO_PADDING.match(data, cursor).end()
            if cursor == len(data):
                return result
            continue
        path = name[:-1].decode('utf-8')
        if path.startswith('./'):
            path = path[2:]
        if path != '.' and any(part in ('', '.', '..') for part in path.split('/')):
            raise ValueError(f'unsafe CPIO path: {path!r}')
        result[path] = CpioEntry(mode, bytes(payload))
    raise ValueError('CPIO archive is missing its trailer')


def fragment_archive(fragment):
    """Return the CPIO archive of a supported vendor ramdisk fragment."""
    encoding = compression(fragment.data)
    if encoding == 'cpio':
        return fragment.data
    if encoding in ('lz4-legacy', 'zstd'):
        return _decompress('lz4' if encoding == 'lz4-legacy' else 'zstd', fragment.data)
    raise ValueError(f'unrecognized compression for fragment {fragment.name!r}')


def fragment_files(fragment):
    """Read a supported vendor ramdisk fragment's CPIO inventory."""
    return parse_cpio(fragment_archive(fragment))


def _summary(data):
    return {'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()}


def metadata(image):
    """Return JSON-compatible inspection data without raw image bytes."""
    kernel_address, ramdisk_address, ramdisk_size = struct.unpack_from('<III', image.header, 16)
    tags_address, = struct.unpack_from('<I', image.header, 2076)
    dtb_address, = struct.unpack_from('<Q', image.header, 2104)
    return {
        'size': image.size,
        'sha256': image.sha256,
        'header': {
            **_summary(image.header), 'version': image.version, 'page_size': image.page_size,
            'board': image.board, 'cmdline': image.cmdline, 'kernel_address': kernel_address,
            'ramdisk_address': ramdisk_address, 'ramdisk_size': ramdisk_size,
            'tags_address': tags_address, 'dtb_address': dtb_address,
        },
        'dtb': _summary(image.dtb),
        'bootconfig': _summary(image.bootconfig),
        'offsets': image.offsets,
        'avb': image.avb,
        'signer_offset': image.signer_offset,
        'signer_version': image.signer_version,
        'fragments': [
            {**_summary(fragment.data), 'kind': fragment.kind, 'name': fragment.name,
             'board_id': list(fragment.board_id), 'offset': fragment.offset,
             'compression': compression(fragment.data)}
            for fragment in image.fragments
        ],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['inspect'])
    parser.add_argument('image', type=Path)
    args = parser.parse_args(argv)
    try:
        print(json.dumps(metadata(parse_image(args.image.read_bytes())), indent=2))
    except (OSError, ValueError) as exc:
        parser.exit(1, f'{parser.prog}: {exc}\n')


if __name__ == '__main__':
    main()
