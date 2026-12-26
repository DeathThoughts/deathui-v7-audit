#!/usr/bin/env python3
"""Stream two EROFS trees into one Android system image, preserving file metadata."""
import argparse
import io
import os
import re
import stat
import struct
import subprocess
import tarfile
from pathlib import Path

class Erofs:
    def __init__(self, dump, image):
        self.dump = dump
        self.image = image
        self.handle = image.open("rb")
        header = self.read("-s").decode()
        block = int(re.search(r"Filesystem blocksize:\s*(\d+)", header)[1])
        self.meta = int(re.search(r"inode metadata start block:\s*(\d+)", header)[1]) * block
        self.shared = int(re.search(r"shared xattr metadata start block:\s*(\d+)", header)[1]) * block
        self.links = {}
        self.file_overrides = {}

    def read(self, *options):
        return subprocess.check_output([self.dump, *options, self.image])

    def at(self, offset, length):
        self.handle.seek(offset)
        data = self.handle.read(length)
        if len(data) != length:
            raise ValueError(f"short metadata read in {self.image}")
        return data

    def attributes(self, nid, name):
        base = self.meta + nid * 32
        inode = self.at(base, 64)
        fmt, count, mode = struct.unpack_from("<HHH", inode)
        extended = fmt & 1
        if extended:
            size = struct.unpack_from("<Q", inode, 8)[0]
            uid, gid, mtime = struct.unpack_from("<IIQ", inode, 24)
        else:
            size = struct.unpack_from("<I", inode, 8)[0]
            uid, gid = struct.unpack_from("<HH", inode, 24)
            mtime = 1641020400
        info = tarfile.TarInfo(name)
        info.mode, info.uid, info.gid, info.mtime = stat.S_IMODE(mode), uid, gid, mtime
        attrs = {}
        if count:
            body = self.at(base + (64 if extended else 32), 12 + 4 * (count - 1))
            shared_count = body[4]

            def entry(data, offset):
                length, index, value_size = struct.unpack_from("<BBH", data, offset)
                key_start = offset + 4
                value_start = key_start + length
                end = value_start + value_size
                prefix = {1: "user.", 4: "trusted.", 6: "security."}[index]
                key = prefix + data[key_start:value_start].decode()
                attrs["SCHILY.xattr." + key] = data[value_start:end].decode(
                    "utf-8", "surrogateescape")
                return (end + 3) & ~3

            cursor = 12 + 4 * shared_count
            while cursor < len(body):
                cursor = entry(body, cursor)
            for i in range(shared_count):
                index = struct.unpack_from("<I", body, 12 + 4 * i)[0]
                offset = self.shared + index * 4
                name_len, _, data_len = struct.unpack("<BBH", self.at(offset, 4))
                entry(self.at(offset, 4 + name_len + data_len), 0)
        info.pax_headers = attrs
        return info, mode, size

    def children(self, nid):
        data = self.read("--ls", f"--nid={nid}").decode()
        for line in data.splitlines():
            fields = line.split(maxsplit=2)
            if len(fields) == 3 and fields[0].isdigit() and fields[1].isdigit():
                if fields[2] not in (".", ".."):
                    yield int(fields[0]), fields[2]

    def root(self):
        return int(re.search(rb"NID:\s*(\d+)", self.read("--path=/"))[1])

    def emit(self, tar, nid, mounted_path, source_path="/", skip=()):
        if source_path in skip:
            return
        info, mode, size = self.attributes(nid, mounted_path)
        selector = f"--nid={nid}"
        if stat.S_ISDIR(mode):
            info.type = tarfile.DIRTYPE
            tar.addfile(info)
            for child, name in self.children(nid):
                self.emit(tar, child, mounted_path.rstrip("/") + "/" + name,
                          source_path.rstrip("/") + "/" + name, skip)
        elif stat.S_ISLNK(mode):
            info.type = tarfile.SYMTYPE
            info.linkname = self.read("--cat", selector).decode("utf-8", "surrogateescape")
            tar.addfile(info)
        elif stat.S_ISREG(mode):
            if nid in self.links:
                info.type, info.linkname = tarfile.LNKTYPE, self.links[nid]
                tar.addfile(info)
                return
            self.links[nid] = mounted_path
            if source_path in self.file_overrides:
                data = self.file_overrides[source_path]
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
                return
            info.size = size
            with subprocess.Popen([self.dump, "--cat", selector, self.image],
                                  stdout=subprocess.PIPE) as stream:
                tar.addfile(info, stream.stdout)
                if stream.wait() != 0:
                    raise RuntimeError(f"could not extract {source_path}")
        elif stat.S_ISCHR(mode) or stat.S_ISBLK(mode):
            rdev = struct.unpack("<I", self.at(self.meta + nid * 32 + 16, 4))[0]
            info.type = tarfile.CHRTYPE if stat.S_ISCHR(mode) else tarfile.BLKTYPE
            info.devmajor, info.devminor = os.major(rdev), os.minor(rdev)
            tar.addfile(info)
        else:
            raise ValueError(f"unsupported mode {mode:o} at {source_path}")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("system", type=Path)
    parser.add_argument("system_ext", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--system-ext-mapping", type=Path,
                        help="Replace the contents of the system_ext 34.0 CIL mapping")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("output already exists")
    dump = args.tools / "dump.erofs"
    system, extension = Erofs(dump, args.system), Erofs(dump, args.system_ext)
    if args.system_ext_mapping:
        mapping_path = "/etc/selinux/mapping/34.0.cil"
        extension.read("--path=" + mapping_path)
        extension.file_overrides[mapping_path] = args.system_ext_mapping.read_bytes()
    replaced = ("/system_ext", "/system/system_ext")
    for path in replaced:
        result = subprocess.run([dump, "--path=" + path, args.system], capture_output=True)
        if result.returncode:
            if b"not found" not in result.stderr:
                raise RuntimeError(result.stderr.decode())
            continue
        nid = int(re.search(rb"NID:\s*(\d+)", result.stdout)[1])
        _, mode, _ = system.attributes(nid, path)
        if stat.S_ISDIR(mode) and list(system.children(nid)):
            raise ValueError(f"refusing to replace nonempty {path}")
        if not (stat.S_ISDIR(mode) or stat.S_ISLNK(mode)):
            raise ValueError(f"unexpected filesystem entry at {path}")

    partial = args.output.with_suffix(".partial")
    try:
        with subprocess.Popen([args.tools / "mkfs.erofs", "-zlz4hc,level=12", "-C65536",
                               "--tar=f", partial], stdin=subprocess.PIPE) as mkfs:
            with tarfile.open(fileobj=mkfs.stdin, mode="w|", format=tarfile.PAX_FORMAT) as tar:
                system.emit(tar, system.root(), ".", skip=replaced)
                extension.emit(tar, extension.root(), "./system/system_ext")
                info, _, _ = extension.attributes(extension.root(), "./system_ext")
                info.type, info.mode, info.linkname = tarfile.SYMTYPE, 0o777, "/system/system_ext"
                tar.addfile(info)
            mkfs.stdin.close()
            if mkfs.wait() != 0:
                raise RuntimeError("EROFS rebuild failed")
        subprocess.run([args.tools / "fsck.erofs", "--extract", partial], check=True)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        partial.rename(args.output)
    finally:
        partial.unlink(missing_ok=True)

if __name__ == "__main__":
    main()
