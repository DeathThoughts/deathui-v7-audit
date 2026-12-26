#!/usr/bin/env python3
"""Find one file by size and SHA-256 inside downloaded release assets.

Each asset is checked as it is, then opened as a zip or tar archive, or as an lz4, gzip,
xz or bzip2 stream, nested up to --depth levels (an Odin tar.md5 holding vendor_boot.img.lz4
is two levels). The first match is copied to OUTPUT and the chain that held it is printed.
Exit status 1 when nothing matches.

The assets are untrusted: run this with python3 -I. Members are written to numbered files
in a private work directory, never under their own names, so a member path cannot reach
outside it, and every member and the whole search have a decompressed size limit.
"""
import argparse
import bz2
import gzip
import hashlib
import lzma
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile

CHUNK = 1 << 20
LZ4_MAGIC = (b'\x04\x22\x4d\x18', b'\x02\x21\x4c\x18')
STREAMS = ((b'\x1f\x8b', gzip.open), (b'\xfd7zXZ\x00', lzma.open), (b'BZh', bz2.open))
ERRORS = (OSError, EOFError, ValueError, RuntimeError, zipfile.BadZipFile, tarfile.TarError,
          lzma.LZMAError, subprocess.SubprocessError)


class Search:
    def __init__(self, work, size, sha256, depth, limit, budget):
        self.work, self.size, self.sha256 = work, size, sha256
        self.depth, self.limit, self.budget = depth, limit, budget
        self.count = 0
        self.notes = []

    def target(self):
        self.count += 1
        return self.work / f'{self.count:06d}'

    def copy(self, source, target):
        """Copy a stream into a new work file within the member and search limits."""
        written = 0
        with target.open('wb') as output:
            while chunk := source.read(CHUNK):
                written += len(chunk)
                if written > self.limit:
                    raise ValueError(f'member is larger than {self.limit} bytes')
                if written > self.budget:
                    raise ValueError('the search went over its decompressed size limit')
                output.write(chunk)
        self.budget -= written
        return target

    def expand(self, path):
        """Yield (name, file) for each member or decompressed stream the file holds."""
        with path.open('rb') as handle:
            head = handle.read(8)
        if head[:4] in LZ4_MAGIC:
            if not shutil.which('lz4'):
                raise ValueError('lz4 stream, but the lz4 executable is unavailable')
            process = subprocess.Popen(['lz4', '-dc', '--', str(path)], stdout=subprocess.PIPE,
                                       stderr=subprocess.DEVNULL)
            try:
                target = self.copy(process.stdout, self.target())
            except BaseException:
                process.kill()
                raise
            finally:
                process.stdout.close()
                status = process.wait()
            if status:
                raise ValueError(f'lz4 failed with status {status}')
            yield '(lz4)', target
            return
        for magic, opener in STREAMS:
            if head.startswith(magic):
                with opener(path, 'rb') as stream:
                    yield f'({opener.__module__})', self.copy(stream, self.target())
                return
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as archive:
                for info in archive.infolist():
                    if info.is_dir():
                        continue
                    if info.file_size > self.limit:
                        self.notes.append(f'{path.name}: skipped {info.filename!r}, {info.file_size} bytes')
                        continue
                    with archive.open(info) as member:
                        yield info.filename, self.copy(member, self.target())
            return
        if tarfile.is_tarfile(path):
            # 'r:' reads plain tar only; compressed streams were handled above.
            with tarfile.open(path, 'r:') as archive:
                for member in archive:
                    if not member.isfile():
                        continue
                    if member.size > self.limit:
                        self.notes.append(f'{path.name}: skipped {member.name!r}, {member.size} bytes')
                        continue
                    yield member.name, self.copy(archive.extractfile(member), self.target())

    def find(self, path, chain, level=0):
        if path.stat().st_size == self.size and digest(path) == self.sha256:
            return path, chain
        if level == self.depth:
            return None
        try:
            for name, nested in self.expand(path):
                found = self.find(nested, chain + [name], level + 1)
                if found:
                    return found
                nested.unlink()
        except ERRORS as exc:
            self.notes.append(f'{" > ".join(chain)}: {exc}')
        return None


def digest(path):
    value = hashlib.sha256()
    with path.open('rb') as handle:
        while chunk := handle.read(CHUNK):
            value.update(chunk)
    return value.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--sha256', required=True)
    parser.add_argument('--size', type=int, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--depth', type=int, default=3)
    parser.add_argument('--limit', type=int, default=512 << 20, help='largest member, in bytes')
    parser.add_argument('--budget', type=int, default=4 << 30, help='decompressed bytes in all')
    parser.add_argument('assets', nargs='+', type=Path)
    args = parser.parse_args()
    sha256 = args.sha256.lower()
    if len(sha256) != 64 or any(c not in '0123456789abcdef' for c in sha256):
        parser.error('--sha256 takes 64 hex digits')
    with tempfile.TemporaryDirectory(prefix='a55x-find-') as work:
        search = Search(Path(work), args.size, sha256, args.depth, args.limit, args.budget)
        for asset in args.assets:
            found = search.find(asset, [asset.name])
            if found:
                path, chain = found
                args.output.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, args.output)
                print(' > '.join(chain))
                return 0
    for note in search.notes:
        print(note, file=sys.stderr)
    print(f'no file of {args.size} bytes with SHA-256 {sha256}', file=sys.stderr)
    return 1


if __name__ == '__main__':
    sys.exit(main())
