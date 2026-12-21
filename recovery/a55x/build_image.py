#!/usr/bin/env python3
"""Assemble a recovery vendor_boot for offline AVB verification."""
import dataclasses
import hashlib
import json
from pathlib import Path
import posixpath
import shutil
import stat
import struct
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from a55x_vendor_boot import FRAGMENT, fragment_archive, fragment_files, parse_cpio, parse_image  # noqa: E402

AERA_LEFT_OUT = Path(__file__).with_name("aera_left_out.txt")


def unpack_stock(archive, profile, destination, partitions):
    if digest(archive) != profile["stock_archive_sha256"]:
        raise ValueError("stock archive SHA-256 differs from the pin")
    destination.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as source:
        for partition in partitions:
            name = partition + ".img"
            # The stock archives name slotted partitions after slot a (vendor_a.img, vendor_dlkm_a.img).
            names = (name, partition + "_a.img")
            matches = [entry for entry in source.infolist() if Path(entry.filename).name in names]
            if len(matches) != 1:
                raise ValueError(f"expected one {name} in the stock archive")
            pin = profile["stock"][partition]
            if matches[0].file_size != pin["bytes"]:
                raise ValueError(f"unexpected size for {name}")
            output = destination / name
            with source.open(matches[0]) as payload, output.open("wb") as target:
                shutil.copyfileobj(payload, target)
            if digest(output) != pin["sha256"]:
                raise ValueError(f"{name} SHA-256 differs from the pin")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def recovery_fragment(image):
    fragment, = [item for item in image.fragments if item.kind == 2 and item.name == "recovery"]
    return fragment


def stock_module(stock):
    matches = {
        entry.data
        for fragment in stock.fragments if fragment.kind != 2
        for path, entry in fragment_files(fragment).items()
        if Path(path).name == "scsc_mx.ko"
    }
    module, = matches
    return module


def stage_aera(stock, vendor, device):
    output = vendor.parent / "vendor-files"
    subprocess.run(["fsck.erofs", f"--extract={output}", str(vendor)], check=True)
    recovery = fragment_files(recovery_fragment(stock))
    staged = []
    for line in (device / "proprietary-files.txt").read_text().splitlines():
        if not line or line.startswith("#") or line.endswith("/nuker.sh"):
            continue
        staged.append(line)
        target = device / line
        target.parent.mkdir(parents=True, exist_ok=True)
        if line == "prebuilt/dtb.img":
            target.write_bytes(stock.dtb)
        elif line.startswith("recovery/root/vendor/"):
            relative = line.removeprefix("recovery/root/vendor/")
            source = output / relative
            if not source.is_file():
                source = output / "vendor" / relative
            shutil.copy2(source, target)
        else:
            name = line.removeprefix("recovery/root/")
            entry = recovery[name]
            target.write_bytes(entry.data)
            target.chmod(entry.mode & 0o777)
    return staged


def replaced_files(stock, built):
    """List what the tree's own platform and DLKM fragments held that the stock fragments replace."""
    originals = {}
    for fragment in stock.fragments:
        if fragment.kind != 2:
            originals.update(fragment_files(fragment))
    lines = []
    for fragment in built.fragments:
        if fragment.kind == 2:
            continue
        label = fragment.name or "platform"
        try:
            entries = fragment_files(fragment)
        except ValueError as exc:
            # The list is only information: it must not fail a build that compiled.
            lines.append(f"not listed  {label}: {exc}")
            continue
        for path, entry in sorted(entries.items()):
            if originals.get(path) != entry:
                state = "differs from stock" if path in originals else "not in stock"
                lines.append(f"{state}  {label}:{path}")
    return lines


def left_out_paths(path):
    lines = path.read_text().splitlines()
    return [line for line in lines if line and not line.startswith("#")]


def trim(archive, left_out):
    """Copy a newc archive without the given files, record by record, so that nothing else changes.

    The recovery packs itself from the two lists it carries (ramdisk-files.txt and its checksums) when
    the user reflashes it from its own menu, so the files leave those lists too.
    """
    left_out = set(left_out)
    entries = parse_cpio(archive)  # it also checks every header read below
    absent = sorted(left_out - entries.keys())
    if absent:
        raise ValueError(f"not in the recovery ramdisk: {absent}")
    directories = sorted(path for path in left_out if stat.S_ISDIR(entries[path].mode))
    if directories:
        raise ValueError(f"only files and links can be left out: {directories}")
    dangling = sorted(
        path for path, entry in entries.items() if path not in left_out and stat.S_ISLNK(entry.mode) and
        posixpath.normpath(posixpath.join("/", posixpath.dirname(path), entry.data.decode())).lstrip("/") in left_out)
    if dangling:
        raise ValueError(f"links to files that are left out: {dangling}")
    replaced = {}
    if "ramdisk-files.txt" in entries:
        lines = entries["ramdisk-files.txt"].data.decode().splitlines(keepends=True)
        names = "".join(line for line in lines if line.rstrip("\n").removeprefix("./") not in left_out).encode()
        replaced["ramdisk-files.txt"] = names
    if "ramdisk-files.sha256sum" in entries:
        sums = []
        for line in entries["ramdisk-files.sha256sum"].data.decode().splitlines(keepends=True):
            name = line.rstrip("\n").partition("  ")[2].removeprefix("./")
            if name in replaced:
                line = hashlib.sha256(replaced[name]).hexdigest() + line[64:]
            if name not in left_out:
                sums.append(line)
        replaced["ramdisk-files.sha256sum"] = "".join(sums).encode()

    def aligned(offset):
        return offset + -offset % 4

    output, cursor, name = bytearray(), 0, ""
    while name != "TRAILER!!!":
        size, name_size = (int(archive[cursor + field:cursor + field + 8], 16) for field in (54, 94))
        name = bytes(archive[cursor + 110:cursor + 109 + name_size]).decode().removeprefix("./")
        body = aligned(cursor + 110 + name_size)
        end = aligned(body + size)
        if name in replaced:
            if archive[cursor:cursor + 6] != b"070701":
                raise ValueError("the ramdisk's own file list has a checksum in its CPIO header")
            output += archive[cursor:cursor + 54] + b"%08x" % len(replaced[name]) + archive[cursor + 62:body]
            output += replaced[name] + bytes(-len(replaced[name]) % 4)
        elif name not in left_out:
            output += archive[cursor:end]
        cursor = end
    if any(archive[cursor:]):
        raise ValueError("the recovery ramdisk holds more than one CPIO archive")
    return bytes(output) + bytes(-len(output) % 256)  # mkbootfs pads its archives to 256 bytes


def lz4_legacy(data):
    # AOSP adds --favor-decSpeed here, which makes the ramdisk larger.
    return subprocess.run(["lz4", "-l", "-12", "-q", "-c"], input=data, stdout=subprocess.PIPE, check=True).stdout


def assemble(stock, new_recovery):
    def padded(data):
        return data + bytes(-len(data) % stock.page_size)

    fragments = sorted(stock.fragments, key=lambda item: item.offset)
    if not new_recovery.data.startswith(b"\x02\x21\x4c\x18"):
        raise ValueError("expected LZ4 legacy recovery ramdisk")
    header, table, ramdisk = bytearray(stock.header), bytearray(), bytearray()
    for entry in fragments:
        data = new_recovery.data if entry.kind == 2 else entry.data
        table.extend(FRAGMENT.pack(len(data), len(ramdisk), entry.kind,
                                   entry.name.encode(), *entry.board_id))
        ramdisk.extend(data)
    struct.pack_into("<I", header, 24, len(ramdisk))
    struct.pack_into("<I", header, 2112, len(table))
    return b"".join(padded(data) for data in (header, ramdisk, stock.dtb, table, stock.bootconfig))


def main():
    command, model, flavor, stock_dir, device_dir, image = sys.argv[1:]
    stock_dir, device, image = map(Path, (stock_dir, device_dir, image))
    profile = json.loads((ROOT / "references/eb-beta1.json").read_text())["profiles"][model]
    if command == "unpack":
        partitions = ["vendor_boot"]
        if flavor == "aera":
            partitions.append("vendor")
        elif flavor == "compare":
            # The comparison reads the stock scsc_wlan.ko, which lives in vendor_dlkm.
            partitions.append("vendor_dlkm")
        unpack_stock(image, profile, stock_dir, partitions)
        return
    stock = parse_image((stock_dir / "vendor_boot.img").read_bytes())
    if command == "prepare":
        staged = []
        if flavor == "aera":
            staged = stage_aera(stock, stock_dir / "vendor.img", device)
        elif flavor in ("orangefox", "twrp"):
            target = device / "prebuilt/module-sets/6.1.93-android14-11/lib/modules/scsc_mx.ko"
            if not target.is_file():
                raise FileNotFoundError(target)
            target.write_bytes(stock_module(stock))
            staged = [str(target.relative_to(device))]
        # The list shows which stock file each build took, so the B and E builds can be compared.
        for name in staged:
            print(f"{digest(device / name)}  {name}")
        return
    if command != "repack" or flavor not in ("aera", "hdeath"):
        raise ValueError("unknown operation")
    recovery_fragment(stock)
    built = parse_image(image.read_bytes())
    replacement = recovery_fragment(built)
    entries = fragment_files(replacement)
    # build_ci.sh removes nuker.sh and its callers; this catches a tree change that brings one back.
    if "system/bin/recovery" not in entries or any(
            Path(path).name == "nuker.sh" or b"nuker.sh" in entry.data for path, entry in entries.items()):
        raise ValueError("unexpected recovery ramdisk contents")
    if flavor == "aera":
        paths = left_out_paths(AERA_LEFT_OUT)
        replacement = dataclasses.replace(replacement, data=lz4_legacy(trim(fragment_archive(replacement), paths)))
        for path in paths:
            print(f"left out  recovery:{path} ({len(entries[path].data)} bytes)")
    data = assemble(stock, replacement)
    result = parse_image(data)
    expected_stock = {f.name: f.data for f in stock.fragments if f.kind != 2}
    actual_stock = {f.name: f.data for f in result.fragments if f.kind != 2}
    if (actual_stock, result.dtb, result.bootconfig) != (expected_stock, stock.dtb, stock.bootconfig):
        raise ValueError("repacking altered stock components")
    for line in replaced_files(stock, built):
        print(line)
    image.write_bytes(data)


if __name__ == "__main__":
    main()
