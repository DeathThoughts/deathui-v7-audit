#!/usr/bin/env python3
"""Apply BYI4 camera and VINTF corrections to a verified stability build."""
import argparse
import hashlib
from pathlib import Path
import runpy
import subprocess
import tarfile
import xml.etree.ElementTree as ET

CAMERA = "/system/cameradata/camera-feature.xml"
FRAMEWORK_MANIFEST = "/system/etc/vintf/manifest.xml"
VNDK_APEX = "/system/system_ext/apex/com.android.vndk.v34.apex"
VNDK_APEX_SHA256 = "a918c3bac8584b71062712ea0c6cfc55a744ca579a8f46baf48cb73b4fab8b37"
PRESERVE = (
    "/system/framework/framework.jar",
    "/system/etc/floating_feature.xml",
    "/system/etc/sysconfig/framework-sysconfig.xml",
    "/system/system_ext/etc/selinux/mapping/34.0.cil",
)
SYSTEM_CAPACITY = 6_937_096_192
SOURCE_CAMERA_SHA256 = "b1cf9ebe1573fb8e95d8ec7218de5dcfe92d91ed99007412622ece0820c490cb"


def declare_vndk34(xml):
    manifest = ET.fromstring(xml)
    if manifest.tag != "manifest" or manifest.get("type") != "framework":
        raise ValueError("expected a framework manifest")
    if any(ndk.findtext("version") == "34" for ndk in manifest.findall("vendor-ndk")):
        return xml

    position = xml.rfind(b"</manifest>")
    if position == -1:
        raise ValueError("missing framework manifest closing tag")
    # BYI4 requires version 34 without an explicit library list.
    entry = b"    <vendor-ndk>\n        <version>34</version>\n    </vendor-ndk>\n"
    return xml[:position] + entry + xml[position:]


def verify_byi4_vndk(image):
    digest = hashlib.sha256(image.read("--cat", f"--path={VNDK_APEX}")).hexdigest()
    if digest != VNDK_APEX_SHA256:
        raise ValueError("VNDK declaration requires the verified stock BYI4 APEX")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("system", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--source-camera-sha256", default=SOURCE_CAMERA_SHA256)
    parser.add_argument("--declare-byi4-vndk", action="store_true",
                        help="Declare the verified BYI4 VNDK 34 in the framework manifest")
    args = parser.parse_args()
    partial = args.output.with_suffix(".partial")
    if args.output.exists() or partial.exists():
        parser.error("output already exists")

    scripts = Path(__file__).resolve().parent
    erofs = runpy.run_path(str(scripts / "merge-system-ext.py"))["Erofs"]
    metadata = runpy.run_path(str(scripts / "repack-byi4-stability.py"))["file_metadata"]
    patch_config = runpy.run_path(str(scripts / "patch-byi4-camera.py"))["patch_config"]
    dump = args.tools / "dump.erofs"
    source = erofs(dump, args.system)

    camera_xml = source.read("--cat", f"--path={CAMERA}")
    if hashlib.sha256(camera_xml).hexdigest() != args.source_camera_sha256:
        raise ValueError("unexpected camera XML in the stability image")
    source.file_overrides[CAMERA] = patch_config(camera_xml)
    if args.declare_byi4_vndk:
        verify_byi4_vndk(source)
        manifest = source.read("--cat", f"--path={FRAMEWORK_MANIFEST}")
        source.file_overrides[FRAMEWORK_MANIFEST] = declare_vndk34(manifest)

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
        size = partial.stat().st_size
        if size > SYSTEM_CAPACITY:
            raise ValueError(f"system image is {size} bytes, exceeding BYI4 stock capacity {SYSTEM_CAPACITY}")
        result = erofs(dump, partial)
        for path, expected in source.file_overrides.items():
            if result.read("--cat", f"--path={path}") != expected:
                raise ValueError(f"repacked contents differ from patch: {path}")
        if args.declare_byi4_vndk:
            verify_byi4_vndk(result)
        for path in PRESERVE:
            if result.read("--cat", f"--path={path}") != source.read("--cat", f"--path={path}"):
                raise ValueError(f"stability build file changed: {path}")
        for path in (*source.file_overrides, *PRESERVE):
            if metadata(result, path) != metadata(source, path):
                raise ValueError(f"file metadata changed: {path}")
        subprocess.run([args.tools / "fsck.erofs", "--extract", partial], check=True)
        print(f"Verified EROFS system image: {size} of {SYSTEM_CAPACITY} BYI4 stock bytes")
        partial.rename(args.output)
    finally:
        partial.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
