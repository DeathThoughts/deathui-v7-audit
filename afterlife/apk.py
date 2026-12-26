#!/usr/bin/env python3
"""Reassemble an APK or JAR after some of its dex files changed, keeping the original APK Signing Block byte for byte.

The page patches Samsung's SecSettings.apk by swapping and adding classesN.dex. SecSettings is platform-signed, and the
system trusts its certificate without re-verifying the signature, so the APK has to keep Samsung's own signing block
rather than be re-signed: a fresh signature would carry a different certificate and the system would refuse the swap. We
only need the original signing-block bytes to survive the repack intact -- their hashes no longer match the changed
contents, and nothing reads them. framework.jar, services.jar and knoxsdk.jar are plain jars with no signing block and
are assembled the same way (is_apk=False).

zipfile is deliberately not used to WRITE: it emits a normal end-of-archive (dropping any signing block) and may
recompress stored entries, which would move a dex off its 4-byte boundary. The output is laid out by hand instead --
original entries keep their compression method and their already-compressed bytes verbatim, replaced and added entries
are stored uncompressed, and every stored entry is padded so its data starts 4-byte aligned (a .so on a page), which is
what lets the loader mmap it (zipalign). zipfile IS used to READ the source: most of SecSettings' ~10k entries carry
a data descriptor (their sizes live in the central directory, the local header holds zeros), so the central directory
is the one authoritative inventory of the archive, and that is exactly what ZipInfo exposes.
"""
import argparse
import hashlib
import struct
import zlib
import zipfile
from collections import namedtuple

LOCAL_SIG = b'PK\x03\x04'
CENTRAL_SIG = b'PK\x01\x02'
EOCD_SIG = b'PK\x05\x06'
SIG_BLOCK_MAGIC = b'APK Sig Block 42'   # the 16 bytes that sit immediately before the central directory
V2_BLOCK_ID = 0x7109871a                # APK Signature Scheme v2 id-value pair; carries the platform certificate
V3_BLOCK_ID = 0x1b93ad61                # v3 fallback; its signed-data opens with the same digests + certificates
ALIGN = 4                               # a stored entry starts on a 4-byte boundary; a dex and resources.arsc must
PAGE_ALIGN = 4096                        # a stored .so must stay page-aligned, or an extractNativeLibs=false app won't load it
DOS_DATE, DOS_TIME = 0x0021, 0x0000     # 1980-01-01 00:00: a valid DOS timestamp for entries we create fresh
DATA_DESCRIPTOR = 0x0008                # local-header flag: real sizes follow the data, not in the header

# One archive member, in central-directory order, with the payload bytes exactly as they will sit on disk (compressed
# for copied entries, raw for stored ones). It is a namedtuple so a replacement is a clean _replace() of one entry.
Entry = namedtuple('Entry', 'name raw_name method crc csize usize flag mod_time mod_date '
                            'made_by need internal external comment data')


def _u32(data, off):
    return struct.unpack_from('<I', data, off)[0]


def _u64(data, off):
    return struct.unpack_from('<Q', data, off)[0]


def find_eocd(data):
    """Return (offset, entry count, central-directory size, central-directory offset) of the end-of-central-directory.

    The record can be up to 64 KiB from the end because of a trailing comment, so scan backwards and accept only the
    record whose stated comment length reaches exactly the file's end -- that rules out an EOCD signature that merely
    happens to appear inside some entry's data.
    """
    lo = max(0, len(data) - (22 + 0xffff))
    at = data.rfind(EOCD_SIG, lo)
    while at != -1:
        comment = struct.unpack_from('<H', data, at + 20)[0]
        if at + 22 + comment == len(data):
            count, cd_size, cd_off = struct.unpack_from('<HII', data, at + 10)
            return at, count, cd_size, cd_off
        at = data.rfind(EOCD_SIG, lo, at)
    raise ValueError('no end-of-central-directory record')


def find_sig_block(data, cd_off):
    """Return (start, end) of the APK Signing Block, or None. end is the central-directory offset.

    The block is found from the central directory backwards, independent of where the entries end: the 16-byte magic
    sits just before the central directory, an 8-byte size footer just before the magic, and an identical size header
    at the block's start. That is why the block can be copied verbatim to a new position -- nothing in it is absolute.
    """
    if cd_off < 24 + len(SIG_BLOCK_MAGIC) or data[cd_off - 16:cd_off] != SIG_BLOCK_MAGIC:
        return None
    footer = _u64(data, cd_off - 24)
    start = cd_off - 8 - footer
    if start < 0 or _u64(data, start) != footer:
        return None
    return start, cd_off


def _length_prefixed(data, off):
    """A uint32-length-prefixed chunk and the offset just past it; the v2/v3 blocks nest these all the way down."""
    size = _u32(data, off)
    return data[off + 4:off + 4 + size], off + 4 + size


def signer_certificate(block):
    """The first signer's leaf X.509 certificate (DER) from a signing block's bytes, verifying nothing.

    Reading that certificate is all the system does to decide a platform app is Samsung's, so this mirrors it exactly:
    walk the id-value pairs to the v2 (or v3) pair, then its first signer -> signed data -> first certificate. The
    signed data opens with a digests sequence and then a certificates sequence in both schemes, so the same walk serves
    both. Returns None when no v2/v3 pair is present.
    """
    pairs_end = len(block) - 24   # stop before the 8-byte size footer and the 16-byte magic
    value = None
    for wanted in (V2_BLOCK_ID, V3_BLOCK_ID):
        at = 8
        while at < pairs_end:
            pair_len = _u64(block, at)
            if _u32(block, at + 8) == wanted:
                value = block[at + 12:at + 8 + pair_len]
            at += 8 + pair_len
        if value is not None:
            break
    if value is None:
        return None
    signers, _ = _length_prefixed(value, 0)
    signer, _ = _length_prefixed(signers, 0)            # first signer
    signed_data, _ = _length_prefixed(signer, 0)
    _, after_digests = _length_prefixed(signed_data, 0)  # skip the digests sequence
    certificates, _ = _length_prefixed(signed_data, after_digests)
    certificate, _ = _length_prefixed(certificates, 0)   # first certificate, X.509 DER
    return certificate


def read_entries(data, infos):
    """Every member in central-directory order, each paired with the exact payload bytes already on disk.

    The local header's own name and extra lengths locate the payload; its size fields are ignored because a data
    descriptor leaves them zero. The authoritative size is ZipInfo.compress_size from the central directory. The
    data-descriptor flag is cleared here: we write the real sizes into the header, so no trailing descriptor is kept.
    """
    view = memoryview(data)   # slice payloads without copying; the file is large
    entries = []
    for zi in infos:
        off = zi.header_offset
        if data[off:off + 4] != LOCAL_SIG:
            raise ValueError(f'{zi.filename}: no local header at offset {off}')
        mod_time, mod_date = struct.unpack_from('<HH', data, off + 10)
        name_len, extra_len = struct.unpack_from('<HH', data, off + 26)
        raw_name = data[off + 30:off + 30 + name_len]
        start = off + 30 + name_len + extra_len
        entries.append(Entry(
            name=zi.filename, raw_name=raw_name, method=zi.compress_type,
            crc=zi.CRC, csize=zi.compress_size, usize=zi.file_size,
            flag=zi.flag_bits & ~DATA_DESCRIPTOR,
            mod_time=mod_time, mod_date=mod_date,
            made_by=(zi.create_system << 8) | zi.create_version, need=zi.extract_version,
            internal=zi.internal_attr, external=zi.external_attr, comment=zi.comment,
            data=view[start:start + zi.compress_size]))
    return entries


def _stored(entry, data):
    """The same entry carrying new bytes, stored uncompressed (what a replaced dex becomes)."""
    return entry._replace(method=0, data=data, crc=zlib.crc32(data) & 0xffffffff,
                          csize=len(data), usize=len(data), flag=entry.flag & ~DATA_DESCRIPTOR)


def _added(name, data):
    """A brand-new stored entry (what an appended classesN.dex becomes)."""
    raw_name = name.encode('utf-8')
    return Entry(name=name, raw_name=raw_name, method=0, crc=zlib.crc32(data) & 0xffffffff,
                 csize=len(data), usize=len(data),
                 flag=0x0800 if any(b & 0x80 for b in raw_name) else 0,   # 0x0800: the name is UTF-8
                 mod_time=DOS_TIME, mod_date=DOS_DATE, made_by=20, need=20,
                 internal=0, external=0, comment=b'', data=data)


def _alignment(entry):
    """The boundary a stored entry's data must start on so the loader can mmap it, or 0 when it need not be aligned.

    A native library has to keep its page alignment (the app that carries one has extractNativeLibs=false, so the loader
    maps the .so straight out of the APK). Everything else gets 4 bytes, as Samsung's own apps have it: a dex and the
    resource table need them, and Android copies a picture that is not aligned into memory. This matches `zipalign -p`.
    """
    if entry.method != 0:
        return 0
    return PAGE_ALIGN if entry.name.endswith('.so') else ALIGN


def _write(out_path, entries, block):
    """Lay out local headers + data, then the verbatim signing block, then a fresh central directory and EOCD."""
    directory = []   # (entry, local-header offset) for the central directory we build afterwards
    with open(out_path, 'wb') as out:
        pos = 0
        for e in entries:
            extra = b''
            align = _alignment(e)
            if align:
                # Pad the local header's extra field so the payload that follows lands on the boundary. The pad is raw
                # filler, as zipalign writes it: a reader skips the extra field by its length and never parses it.
                extra = b'\x00' * ((align - (pos + 30 + len(e.raw_name)) % align) % align)
            out.write(struct.pack('<4sHHHHHIIIHH', LOCAL_SIG, e.need, e.flag, e.method, e.mod_time, e.mod_date,
                                  e.crc, e.csize, e.usize, len(e.raw_name), len(extra)))
            out.write(e.raw_name)
            out.write(extra)
            directory.append((e, pos))
            pos += 30 + len(e.raw_name) + len(extra)
            if align and pos % align:
                raise AssertionError(f'{e.name}: payload lands unaligned at {pos}')
            out.write(e.data)
            pos += len(e.data)

        if block is not None:
            out.write(block)   # verbatim, immediately after the last payload; its bytes are never recomputed
            pos += len(block)

        cd_start = pos
        for e, local_off in directory:
            out.write(struct.pack('<4sHHHHHHIIIHHHHHII', CENTRAL_SIG, e.made_by, e.need, e.flag, e.method,
                                  e.mod_time, e.mod_date, e.crc, e.csize, e.usize, len(e.raw_name),
                                  0, len(e.comment), 0, e.internal, e.external, local_off))
            out.write(e.raw_name)
            out.write(e.comment)
            pos += 46 + len(e.raw_name) + len(e.comment)
        cd_size = pos - cd_start

        count = len(directory)
        if count > 0xffff or cd_size > 0xffffffff or cd_start > 0xffffffff:
            raise ValueError('archive too large for a non-zip64 end record')
        out.write(struct.pack('<4sHHHHIIH', EOCD_SIG, 0, 0, count, count, cd_size, cd_start, 0))


def repack(src_path, out_path, replace=None, add=None, is_apk=True):
    """Rebuild src into out with some entries swapped (replace: {name: bytes}) or appended (add: [(name, bytes)]).

    Copied entries keep their method and compressed bytes; replaced/added entries are stored. When is_apk and the source
    has an APK Signing Block, its bytes are preserved verbatim so the platform certificate still reads back unchanged.
    """
    replace = dict(replace or {})
    add = list(add or [])
    with open(src_path, 'rb') as f:
        data = f.read()
    _, _, _, cd_off = find_eocd(data)
    block = None
    if is_apk:
        found = find_sig_block(data, cd_off)
        if found:
            block = data[found[0]:found[1]]
    with zipfile.ZipFile(src_path) as z:
        infos = z.infolist()
    entries = read_entries(data, infos)

    names = {e.name for e in entries}
    missing = set(replace) - names
    if missing:
        raise KeyError(f'replace names not found in archive: {sorted(missing)}')
    entries = [_stored(e, replace[e.name]) if e.name in replace else e for e in entries]
    for name, blob in add:
        if name in names:
            raise KeyError(f'add name already in archive: {name}')
        entries.append(_added(name, blob))

    _write(out_path, entries, block)


def _parse_kv(items):
    out = []
    for item in items or []:
        name, sep, path = item.partition('=')
        if not sep or not name:
            raise SystemExit(f'expected NAME=PATH, got {item!r}')
        with open(path, 'rb') as f:
            out.append((name, f.read()))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='cmd', required=True)
    rp = sub.add_parser('repack', help='rebuild an archive with some entries swapped or appended')
    rp.add_argument('src')
    rp.add_argument('out')
    rp.add_argument('--replace', action='append', metavar='NAME=FILE', help='replace NAME with FILE (stored)')
    rp.add_argument('--add', action='append', metavar='NAME=FILE', help='append NAME from FILE (stored, 4-aligned)')
    rp.add_argument('--jar', action='store_true', help='treat as a plain jar (no APK Signing Block)')
    cp = sub.add_parser('cert', help='print the sha256 of the platform certificate, without verifying it')
    cp.add_argument('src')
    args = parser.parse_args()

    if args.cmd == 'repack':
        repack(args.src, args.out, replace=dict(_parse_kv(args.replace)),
               add=_parse_kv(args.add), is_apk=not args.jar)
        print(f'wrote {args.out}')
    elif args.cmd == 'cert':
        with open(args.src, 'rb') as f:
            data = f.read()
        _, _, _, cd_off = find_eocd(data)
        found = find_sig_block(data, cd_off)
        if not found:
            raise SystemExit('no APK Signing Block in this archive')
        der = signer_certificate(data[found[0]:found[1]])
        print(hashlib.sha256(der).hexdigest() if der else 'no certificate found')


if __name__ == '__main__':
    main()
