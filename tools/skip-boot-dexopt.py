#!/usr/bin/env python3
"""Skip package dexopt during boot on the experimental DeathUI image set."""
import argparse
import re
import subprocess
from pathlib import Path

BOOT_REASONS = (b"first-boot", b"post-boot", b"boot-after-ota", b"boot-after-mainline-update")
PROPERTIES = {b"pm.dexopt." + reason for reason in BOOT_REASONS}
EXTENT = re.compile(r"^\s*\d+:\s+(\d+)\.\.\s*(\d+)\s*\|\s*\d+\s*:\s*(\d+)\.\.\s*(\d+)", re.M)

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("images", type=Path)
parser.add_argument("--dump-erofs", default="dump.erofs")
args = parser.parse_args()

changes = []
checks = []
seen = set()
for partition in ("system", "system_ext", "product"):
    image = args.images / f"{partition}.img"
    path = "/system/build.prop" if partition == "system" else "/etc/build.prop"
    command = [args.dump_erofs, "--path=" + path, image]
    original = subprocess.check_output([*command, "--cat"])
    target = bytearray(original)
    for match in re.finditer(rb"^(pm\.dexopt\.[^=\n]+)=([^\r\n]+)$", original, re.M):
        key, old = match.groups()
        print(f"{partition}: {key.decode()}={old.decode().strip()}")
        if key in PROPERTIES:
            seen.add(key)
            if len(old) < 4:
                raise ValueError(f"{key!r} value is too short")
            start, end = match.span(2)
            target[start:end] = b"skip".ljust(len(old))
    if target == original:
        continue
    extents = [tuple(map(int, row)) for row in
               EXTENT.findall(subprocess.check_output([*command, "-e"], text=True))]
    with image.open("rb") as source:
        for start, end, physical, physical_end in extents:
            if original[start:end] == target[start:end]:
                continue
            if end - start != physical_end - physical:
                raise ValueError(f"not a raw extent in {image}")
            source.seek(physical)
            if source.read(end - start) != original[start:end]:
                raise ValueError(f"raw build.prop extent differs in {image}")
            changes.append((image, physical, target[start:end]))
            original = original[:start] + target[start:end] + original[end:]
    if original != target:
        raise ValueError(f"unmapped property changes in {image}")
    checks.append((command, bytes(target)))

if b"pm.dexopt.first-boot" not in seen:
    raise ValueError("first-boot property missing from all three images")
for image, offset, data in changes:
    with image.open("r+b") as output:
        output.seek(offset)
        output.write(data)
for command, expected in checks:
    if subprocess.check_output([*command, "--cat"]) != expected:
        raise ValueError("build.prop readback differed")
print("Set to skip:", ", ".join(key.decode() for key in sorted(seen)))
