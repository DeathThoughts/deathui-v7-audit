#!/usr/bin/env python3
"""Add the stock A556E VNDK 34 APEX to a copy of a donor system_ext image."""
import argparse
import hashlib
import re
import struct
import stat
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path

PACKAGE = 'com.android.vndk.v34.apex'
PACKAGE_SHA256 = 'a918c3bac8584b71062712ea0c6cfc55a744ca579a8f46baf48cb73b4fab8b37'

def run(*command):
    return subprocess.check_output(command)

def metadata(dump, image, path):
    header = run(dump, '-s', image).decode()
    info = run(dump, '--path=' + path, image).decode()
    def number(pattern, source):
        return int(re.search(pattern, source).group(1))
    block = number(r'Filesystem blocksize:\s*(\d+)', header)
    meta = number(r'inode metadata start block:\s*(\d+)', header)
    shared = number(r'shared xattr metadata start block:\s*(\d+)', header)
    nid = number(r'NID:\s*(\d+)', info)
    with image.open('rb') as stream:
        inode = meta * block + nid * 32
        stream.seek(inode)
        fmt, count, mode = struct.unpack('<HHH', stream.read(6))
        attrs = {}
        if count:
            stream.seek(inode + (64 if fmt & 1 else 32))
            body = stream.read(12 + (count - 1) * 4)
            shared_count = body[4]
            def entry(data, pos):
                length, index, size = struct.unpack_from('<BBH', data, pos)
                start = pos + 4
                key = {1: 'user.', 4: 'trusted.', 6: 'security.'}[index]
                key += data[start:start + length].decode()
                attrs[key] = data[start + length:start + length + size].decode()
                return (start + length + size + 3) & ~3
            cursor = 12 + 4 * shared_count
            while cursor < len(body):
                cursor = entry(body, cursor)
            for i in range(shared_count):
                offset = struct.unpack_from('<I', body, 12 + 4 * i)[0]
                stream.seek(shared * block + offset * 4)
                entry(stream.read(4096), 0)
    uid = number(r'Uid:\s*(\d+)', info)
    gid = number(r'Gid:\s*(\d+)', info)
    return uid, gid, mode & 0o7777, attrs

def tar_header(name, values):
    uid, gid, mode, attrs = values
    entry = tarfile.TarInfo(name)
    entry.uid, entry.gid, entry.mode = uid, gid, mode
    entry.pax_headers = {'SCHILY.xattr.' + key: value for key, value in attrs.items()}
    return entry

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', type=Path)
    parser.add_argument('apex', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--tools', type=Path, default=Path('/usr/bin'))
    args = parser.parse_args()
    if args.output.exists():
        parser.error('output already exists')
    if hashlib.sha256(args.apex.read_bytes()).hexdigest() != PACKAGE_SHA256:
        parser.error('APEX differs from the verified BYI4 package')
    with zipfile.ZipFile(args.apex) as archive:
        if archive.testzip() is not None:
            parser.error('invalid APEX ZIP')

    dump = args.tools / 'dump.erofs'
    listing = run(dump, '--ls', '--path=/apex', args.image).decode()
    sibling = next(line.split()[-1] for line in listing.splitlines()
                   if line.strip().endswith('.apex'))
    label = metadata(dump, args.image, '/apex/' + sibling)[3]['security.selinux']
    with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
        tmp = Path(tmp)
        overlay = tmp / 'tree.tar'
        candidate = tmp / 'system_ext.img'
        source = tmp / 'source'
        subprocess.run([args.tools / 'fsck.erofs', '--extract=' + str(source),
                        args.image], check=True)
        originals = {}
        with tarfile.open(overlay, 'w', format=tarfile.PAX_FORMAT) as tar:
            for file in [source, *sorted(source.rglob('*'))]:
                rel = file.relative_to(source)
                path = '/' if rel == Path('.') else '/' + str(rel)
                values = metadata(dump, args.image, path)
                originals[path] = values
                header = tar_header('.' + path, values)
                mode = file.lstat().st_mode
                if stat.S_ISLNK(mode):
                    header.type = tarfile.SYMTYPE
                    header.linkname = file.readlink().as_posix()
                    tar.addfile(header)
                elif stat.S_ISDIR(mode):
                    header.type = tarfile.DIRTYPE
                    tar.addfile(header)
                elif stat.S_ISREG(mode):
                    header.size = file.stat().st_size
                    with file.open('rb') as contents:
                        tar.addfile(header, contents)
                else:
                    raise RuntimeError(f'unexpected file type: {path}')
            header = tar_header('apex/' + PACKAGE, (0, 0, 0o644, {'security.selinux': label}))
            header.size = args.apex.stat().st_size
            with args.apex.open('rb') as payload:
                tar.addfile(header, payload)
        subprocess.run([args.tools / 'mkfs.erofs', '-zlz4hc', '--tar=f',
                        candidate, overlay], check=True)
        subprocess.run([args.tools / 'fsck.erofs', '--extract', candidate], check=True)
        for path, values in originals.items():
            if metadata(dump, candidate, path) != values:
                raise RuntimeError(f'EROFS metadata changed: {path}')
        path = '/apex/' + PACKAGE
        if metadata(dump, candidate, path) != (0, 0, 0o644, {'security.selinux': label}):
            raise RuntimeError('APEX metadata differs from expected metadata')
        if hashlib.sha256(run(dump, '--cat', '--path=' + path, candidate)).hexdigest() != PACKAGE_SHA256:
            raise RuntimeError('APEX bytes changed during insertion')
        candidate.rename(args.output)

if __name__ == '__main__':
    main()
