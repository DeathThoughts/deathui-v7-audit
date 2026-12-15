"""Inspect a verified drop-in without loading or executing any supplied code."""
import argparse
from pathlib import Path
import json
import re
import struct
import subprocess
import xml.etree.ElementTree as ET

from eb_release import check_dropin, digest, load, require, file_hash

ENGINES = ("libLocalTM_pcc", "libMultiFrameProcessing30", "libSwIsp_wrapper_v1")
DONOR = "9fdd70377d3995c295b8285a4ebe752605d54090bb2dc383fca0c38128d12599"


def check_features(path, expected):
    require(file_hash(path) == expected, "Unexpected camera-feature.xml")
    entries = ET.parse(path).findall(".//local[@name='BACK_MACRO_CAMERA_ID']")
    require([e.get("value") for e in entries] == ["60"], "Missing or duplicate macro ID 60")


def inspect_elf(path, pin):
    data = path.read_bytes()
    require(data[:6] == b"\x7fELF\x02\x01" and struct.unpack_from("<HH", data, 16) == (3, 183),
            "Expected an AArch64 shared object")
    # The first 32-bit word of the Android identification descriptor is its API.
    note = re.search(b"\x08\x00\x00\x00....\x01\x00\x00\x00Android\x00(....)", data, re.S)
    require(note and int.from_bytes(note[1], "little") == pin["android_ident"], "Android note mismatch")
    output = subprocess.run(["readelf", "-dW", "--dyn-syms", str(path)], check=True, timeout=20,
                            capture_output=True, text=True, errors="replace").stdout
    require(re.findall(r"SONAME.*?\[(.*?)\]", output) == [path.name], "Unexpected SONAME")
    require(re.findall(r"NEEDED.*?\[(.*?)\]", output) == pin["needed"], "Unexpected dependencies")
    imports, exports = set(), set()
    for line in output.splitlines():
        fields = line.split()
        if len(fields) < 8 or not fields[0].endswith(":"):
            continue
        if fields[6] == "UND" and fields[4] == "GLOBAL":
            imports.add(fields[7].split("@")[0])
        elif fields[6] != "UND" and fields[4] in ("WEAK", "GLOBAL") and fields[5] in ("DEFAULT", "PROTECTED"):
            exports.add(fields[7].split("@")[0])
    return imports, exports


def inspect(root, feature=None):
    m = load()
    check_dropin(m, root)
    if feature:
        check_features(feature, m["camera"]["feature_sha256"])
    files = m["camera"]["files"]
    libs = {Path(k).name: v for k, v in files.items() if k.endswith(".so")}
    directory = root / "drop-in/system/lib64"
    # Compare an in-memory reconstruction to the tester's donor-input digest.
    # Never write a modified library or execute the tester's patch script.
    data = (directory / "libAIQSolution_MPI.camera.samsung.so").read_bytes()
    for engine in ENGINES:
        name = engine + ".camera.samsung.so"
        target = ("/system/lib64/" + name).encode()
        require(name in libs and data.count(target) == 1, "Unexpected engine target")
        data = data.replace(target, target.replace(b"/system/", b"/vendor/"))
    require(digest(data) == DONOR, "AIQ origin does not match tester donor reference")
    tables = {k: inspect_elf(directory / k, pin) for k, pin in libs.items()}
    dependencies = {}
    for name, pin in libs.items():
        needs = set(pin["needed"])
        dependencies[name] = {
            "internal_import_names_in_provider": {
                k: len(tables[name][0] & tables[k][1]) for k in sorted(needs & libs.keys())},
            "external_providers_to_check": sorted(needs - libs.keys()),
        }
    return dict(files=len(files), bytes=sum(p["bytes"] for p in files.values()),
                verified_macro_id=60 if feature else None, dependencies=dependencies,
                runtime_validated=False, namespace_verified=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dropin", type=Path, help="Private missing-fixes directory")
    parser.add_argument("--feature", type=Path, help="Optional exact port camera-feature.xml")
    args = parser.parse_args()
    print(json.dumps(inspect(args.dropin, args.feature), indent=2))
