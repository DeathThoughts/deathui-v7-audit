#!/usr/bin/env python3
"""Repack the system with the BYI4 compatibility fixes, preserving file metadata."""
import argparse
from pathlib import Path
import re
import runpy
import stat
import subprocess
import tarfile
import xml.etree.ElementTree as ET
from zipfile import ZipFile

FRAMEWORK = "/system/framework/framework.jar"
FLOATING = "/system/etc/floating_feature.xml"
SYSCONFIG = "/system/etc/sysconfig/framework-sysconfig.xml"
CELL_BROADCAST = "com.google.android.cellbroadcastreceiver"


def cell_broadcast_config(xml):
    root = ET.fromstring(xml)
    if root.tag not in {"config", "permissions"}:
        raise ValueError("unexpected sysconfig root")
    if any(entry.get("package") == CELL_BROADCAST
           for entry in root.findall("allow-in-power-save")):
        return xml
    closing = f"</{root.tag}>".encode()
    pos = xml.rfind(closing)
    entry = f'    <allow-in-power-save package="{CELL_BROADCAST}" />\n'.encode()
    if pos == -1:
        raise ValueError("could not locate the sysconfig closing tag")
    updated = xml[:pos] + entry + xml[pos:]
    ET.fromstring(updated)
    return updated


def file_metadata(image, path):
    match = re.search(rb"NID:\s*(\d+)", image.read("--path=" + path))
    if not match:
        raise ValueError(f"image file does not exist: {path}")
    info, mode, _ = image.attributes(int(match[1]), path)
    if not stat.S_ISREG(mode):
        raise ValueError(f"expected regular file: {path}")
    return info.uid, info.gid, info.mode, info.pax_headers


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("system", type=Path)
    parser.add_argument("framework", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--tools", type=Path, required=True)
    args = parser.parse_args()
    partial = args.output.with_suffix(".partial")
    if args.output.exists() or partial.exists():
        parser.error("output already exists")
    with ZipFile(args.framework) as jar:
        if jar.testzip() or "classes6.dex" not in jar.namelist():
            parser.error("invalid patched framework JAR")

    scripts = Path(__file__).resolve().parent
    erofs = runpy.run_path(str(scripts / "merge-system-ext.py"))["Erofs"]
    fix_hbm = runpy.run_path(str(scripts / "fix-byi4-local-hbm.py"))["patch_features"]
    source = erofs(args.tools / "dump.erofs", args.system)
    source.file_overrides.update({
        FRAMEWORK: args.framework.read_bytes(),
        FLOATING: fix_hbm(source.read("--cat", f"--path={FLOATING}")),
        SYSCONFIG: cell_broadcast_config(source.read("--cat", f"--path={SYSCONFIG}")),
    })
    original = {path: file_metadata(source, path) for path in source.file_overrides}

    try:
        with subprocess.Popen(
            [args.tools / "mkfs.erofs", "-zlz4hc,level=12", "-C65536", "--tar=f", partial],
            stdin=subprocess.PIPE,
        ) as mkfs:
            with tarfile.open(fileobj=mkfs.stdin, mode="w|", format=tarfile.PAX_FORMAT) as tar:
                source.emit(tar, source.root(), ".")
            mkfs.stdin.close()
            if mkfs.wait():
                raise RuntimeError("EROFS rebuild failed")
        result = erofs(args.tools / "dump.erofs", partial)
        for path, data in source.file_overrides.items():
            if result.read("--cat", f"--path={path}") != data:
                raise RuntimeError(f"unexpected repacked contents: {path}")
            if file_metadata(result, path) != original[path]:
                raise RuntimeError(f"unexpected repacked metadata: {path}")
        subprocess.run([args.tools / "fsck.erofs", "--extract", partial], check=True)
        partial.rename(args.output)
    finally:
        partial.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
