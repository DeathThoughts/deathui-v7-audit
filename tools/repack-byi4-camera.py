#!/usr/bin/env python3
"""Apply BYI4 camera and VINTF corrections to a verified stability build."""
import argparse
import hashlib
from pathlib import Path
import runpy
import subprocess
import tarfile
import tempfile
import xml.etree.ElementTree as ET

CAMERA = "/system/cameradata/camera-feature.xml"
FRAMEWORK_MANIFEST = "/system/etc/vintf/manifest.xml"
FRAMEWORK = "/system/framework/framework.jar"
FLOATING_FEATURES = "/system/etc/floating_feature.xml"
SDHMS = "/system/priv-app/SamsungDeviceHealthManagerService/SamsungDeviceHealthManagerService.apk"
VNDK_APEX = "/system/system_ext/apex/com.android.vndk.v34.apex"
VNDK_APEX_SHA256 = "a918c3bac8584b71062712ea0c6cfc55a744ca579a8f46baf48cb73b4fab8b37"
PRESERVE = (
    FRAMEWORK,
    FLOATING_FEATURES,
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


def apply_byi4_siop(source, scripts, stock_sdhms, smali_jar):
    siop = runpy.run_path(str(scripts / "patch-byi4-siop.py"))
    donor = source.read("--cat", f"--path={SDHMS}")
    if hashlib.sha256(donor).hexdigest() != siop["DONOR_SDHMS_SHA256"]:
        raise ValueError("the SIOP model requires the verified donor SDHMS APK")
    features = ET.fromstring(source.read("--cat", f"--path={FLOATING_FEATURES}"))
    model = features.findtext("SEC_FLOATING_FEATURE_SYSTEM_CONFIG_SIOP_POLICY_FILENAME")
    if model != siop["DONOR_PROFILE_NAME"]:
        raise ValueError("unexpected SDHMS model asset selector in the input image")

    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        framework, patched = work / "framework.jar", work / "patched-framework.jar"
        framework.write_bytes(source.read("--cat", f"--path={FRAMEWORK}"))
        siop["patch_framework"](framework, stock_sdhms, patched, smali_jar)
        source.file_overrides[FRAMEWORK] = patched.read_bytes()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("system", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--source-camera-sha256", default=SOURCE_CAMERA_SHA256)
    parser.add_argument("--declare-byi4-vndk", action="store_true",
                        help="Declare the verified BYI4 VNDK 34 in the framework manifest")
    parser.add_argument("--stock-byi4-sdhms", type=Path, help="Verified BYI4 APK or its extracted model XML")
    parser.add_argument("--smali-jar", type=Path)
    parser.add_argument("--stock-recording", action="store_true",
                        help="Match stock BYI4 recording capability limits")
    parser.add_argument("--v7-uhd60", action="store_true",
                        help="Enable the experimental V7 front and rear UHD60 profiles")
    parser.add_argument("--a55-camera-config", type=Path,
                        help="Use the verified stock A55 XML that restores macro")
    parser.add_argument("--a55-branding", action="store_true",
                        help="Use the A55 public name in Samsung settings")
    args = parser.parse_args()
    if (args.stock_byi4_sdhms is None) != (args.smali_jar is None):
        parser.error("--stock-byi4-sdhms and --smali-jar must be supplied together")
    if args.v7_uhd60 and not args.stock_recording:
        parser.error("--v7-uhd60 requires --stock-recording")
    if args.a55_camera_config and not args.stock_recording:
        parser.error("--a55-camera-config requires --stock-recording")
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
    source.file_overrides[CAMERA] = patch_config(
        camera_xml, stock_recording=args.stock_recording, v7_uhd60=args.v7_uhd60,
        a55_config=args.a55_camera_config.read_bytes() if args.a55_camera_config else None)
    if args.declare_byi4_vndk:
        verify_byi4_vndk(source)
        manifest = source.read("--cat", f"--path={FRAMEWORK_MANIFEST}")
        source.file_overrides[FRAMEWORK_MANIFEST] = declare_vndk34(manifest)

    if args.stock_byi4_sdhms:
        apply_byi4_siop(source, scripts, args.stock_byi4_sdhms, args.smali_jar)
    if args.a55_branding:
        patch_brand = runpy.run_path(str(scripts / "patch-a55-branding.py"))["patch_features"]
        source.file_overrides[FLOATING_FEATURES] = patch_brand(
            source.read("--cat", f"--path={FLOATING_FEATURES}"))
    preserved = tuple(path for path in PRESERVE if path not in source.file_overrides)
    if args.stock_byi4_sdhms:
        preserved += (SDHMS,)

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
        for path in preserved:
            if result.read("--cat", f"--path={path}") != source.read("--cat", f"--path={path}"):
                raise ValueError(f"stability build file changed: {path}")
        for path in (*source.file_overrides, *preserved):
            if metadata(result, path) != metadata(source, path):
                raise ValueError(f"file metadata changed: {path}")
        subprocess.run([args.tools / "fsck.erofs", "--extract", partial], check=True)
        print(f"Verified EROFS system image: {size} of {SYSTEM_CAPACITY} BYI4 stock bytes")
        partial.rename(args.output)
    finally:
        partial.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
