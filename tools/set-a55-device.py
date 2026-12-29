#!/usr/bin/env python3
"""Set the DeathUI 9 device identity on S741BXXS3AZK1 images."""
import argparse
import re
import subprocess
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("images", type=Path)
parser.add_argument("--dump-erofs", default="dump.erofs")
args = parser.parse_args()

EXTENT = re.compile(r"^\s*\d+:\s+(\d+)\.\.\s*(\d+)\s*\|\s*\d+\s*:\s*(\d+)\.\.\s*(\d+)", re.M)
FINGERPRINT = b"samsung/r14sxxx/a55x:17/CP2A.260605.016/S741BXXS3AZK1:user/release-keys"
BUILD = b"S741BXXS3AZK1"
changes = []
checks = []

for partition in ("system", "system_ext", "product"):
    image = args.images / f"{partition}.img"
    path = "/system/build.prop" if partition == "system" else "/etc/build.prop"
    command = [args.dump_erofs, "--path=" + path, image]
    contents = subprocess.check_output([*command, "--cat"])
    extents = [tuple(map(int, match)) for match in
               EXTENT.findall(subprocess.check_output([*command, "-e"], text=True))]
    if BUILD not in contents:
        raise ValueError(f"unexpected firmware in {image}")

    device_key = f"ro.product.{partition}.device".encode()
    replacements = {device_key: (b"essi", b"a55x")}
    for key, value in re.findall(rb"^(ro\.[^=\n]*build\.fingerprint)=([^\r\n]+)$", contents, re.M):
        if BUILD in value and b"/essi:" in value:
            replacements[key] = (value, value.replace(b"/essi:", b"/a55x:", 1))
    if partition == "system":
        if replacements.get(b"ro.system.build.fingerprint", (None, None))[1] != FINGERPRINT:
            raise ValueError(f"unexpected system fingerprint in {image}")
        display = re.search(rb"^ro.build.display.id=([^\r\n]+)$", contents, re.M)
        if display:
            old_display = display[1]
            brand = next((value for value in (b"DeathUI 9 [A55X]", b"DeathUI 9")
                          if len(value) <= len(old_display)), None)
            if brand:
                replacements[b"ro.build.display.id"] = (old_display, brand.ljust(len(old_display)))

    with image.open("rb") as handle:
        for key, (old, new) in replacements.items():
            match = re.search(rb"^" + re.escape(key + b"=" + old) + rb"$", contents, re.M)
            if match is None or len(old) != len(new):
                raise ValueError(f"unexpected {key!r} in {image}")
            offset = match.end() - len(old)
            for start, end, physical, physical_end in extents:
                if start <= offset and offset + len(old) <= end and end - start == physical_end - physical:
                    where = physical + offset - start
                    handle.seek(where)
                    if handle.read(len(old)) == old:
                        changes.append((image, where, new))
                        break
            else:
                raise ValueError(f"no matching raw extent for {key!r} in {image}")
            checks.append((command, key + b"=" + new))

for image, offset, value in changes:
    with image.open("r+b") as handle:
        handle.seek(offset)
        handle.write(value)
for command, expected in checks:
    readback = subprocess.check_output([*command, "--cat"])
    if expected not in readback.splitlines():
        raise ValueError(f"property readback failed: {expected!r}")
    print(expected.decode().rstrip())
