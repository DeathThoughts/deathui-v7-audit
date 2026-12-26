#!/usr/bin/env python3
"""Repack the BYI4 test system with its Samsung health service and display settings."""
import argparse
from pathlib import Path
import runpy
import subprocess
import tarfile
from zipfile import ZipFile

TOOLS_DIR = Path(__file__).resolve().parent
FLOATING = "/system/etc/floating_feature.xml"
SDHMS = "/system/priv-app/SamsungDeviceHealthManagerService"
SIOP_KEY = "SEC_FLOATING_FEATURE_SYSTEM_CONFIG_SIOP_POLICY_FILENAME"


def update_siop_profile(xml):
    donor = f"<{SIOP_KEY}>siop_r14s_s5e9955</{SIOP_KEY}>".encode()
    target = f"<{SIOP_KEY}>siop_a55x_s5e8845</{SIOP_KEY}>".encode()
    if xml.count(donor) != 1:
        raise ValueError("Expected the S26 FE SIOP profile exactly once")
    return xml.replace(donor, target, 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("system", type=Path)
    parser.add_argument("apk", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--tools", required=True, type=Path)
    args = parser.parse_args()
    partial = args.output.with_suffix(".partial")
    if args.output.exists() or partial.exists():
        parser.error("output already exists")
    with ZipFile(args.apk) as apk:
        if not {"classes.dex", "AndroidManifest.xml"}.issubset(apk.namelist()):
            parser.error("input APK is missing its manifest or DEX")

    erofs = runpy.run_path(str(TOOLS_DIR / "merge-system-ext.py"))["Erofs"]
    patch_features = runpy.run_path(str(TOOLS_DIR / "fix-byi4-local-hbm.py"))["patch_features"]
    source = erofs(args.tools / "dump.erofs", args.system)
    apk_path = f"{SDHMS}/SamsungDeviceHealthManagerService.apk"
    original_apk = source.read("--cat", f"--path={apk_path}")
    if not original_apk.startswith(b"PK"):
        parser.error("donor health service missing in source image")
    original_xml = source.read("--cat", f"--path={FLOATING}")
    source.file_overrides.update({
        apk_path: args.apk.read_bytes(),
        FLOATING: update_siop_profile(patch_features(original_xml)),
    })

    try:
        with subprocess.Popen(
            [args.tools / "mkfs.erofs", "-zlz4hc,level=12", "-C65536", "--tar=f", partial],
            stdin=subprocess.PIPE,
        ) as mkfs:
            with tarfile.open(fileobj=mkfs.stdin, mode="w|", format=tarfile.PAX_FORMAT) as tar:
                source.emit(tar, source.root(), ".", skip=(f"{SDHMS}/oat",))
            mkfs.stdin.close()
            if mkfs.wait():
                raise RuntimeError("EROFS rebuild failed")
        output = erofs(args.tools / "dump.erofs", partial)
        for path, content in source.file_overrides.items():
            if output.read("--cat", f"--path={path}") != content:
                raise RuntimeError(f"repacked contents differ at {path}")
        subprocess.run([args.tools / "fsck.erofs", "--extract", partial], check=True)
        partial.rename(args.output)
    finally:
        partial.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
