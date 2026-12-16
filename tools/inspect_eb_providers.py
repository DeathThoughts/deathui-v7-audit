"""Inspect frozen files on read-only mounts. No on-device execution or ELF loading."""
import argparse
import json
from pathlib import Path
import re
import subprocess

import eb_release as eb
from audit_eb_camera import inspect_elf

SNAP = "libsnap_aidl.snap.samsung.so"
MP = "libmpbase.so"
SESSION = {"CreateSnapSession", "DestroySnapSession"}


def regular(base, name):
    path = base / name
    return path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(base.resolve())


def elf(path):
    output = subprocess.run(["readelf", "-dW", "--dyn-syms", str(path)], check=True,
                            timeout=30, text=True, errors="replace", capture_output=True).stdout
    providers = set()
    for line in output.splitlines():
        bits = line.split()
        if len(bits) >= 8 and bits[0].endswith(":") and bits[4] in ("GLOBAL", "WEAK"):
            if bits[5] in ("DEFAULT", "PROTECTED") and bits[6] != "UND":
                providers.add(bits[7].split("@")[0])
    return providers, re.findall(r"NEEDED.*?\[([A-Za-z0-9_@.+-]+)\]", output)


def system_files(root, ref):
    system = root / "system"
    if (system / "system/build.prop").is_file():
        system = system / "system"
    files = ref["camera"]["files"]
    callers = {}
    for rel, pin in files.items():
        name = rel.removeprefix("system/")
        eb.require(regular(system, name), "Invalid camera file")
        path = system / name
        eb.check_file(path, pin)
        if name.endswith(".so"):
            imports, _ = inspect_elf(path, pin)
            if SNAP in pin["needed"] or MP in pin["needed"]:
                callers[path.name] = (set(pin["needed"]), imports)
    for name, expected in [("etc/vintf/compatibility_matrix.device.xml", ref["matrix_sha256"]),
                           ("cameradata/camera-feature.xml", ref["camera"]["feature_sha256"]),
                           ("build.prop", ref["camera"]["build_prop"]["new_sha256"])]:
        eb.require(regular(system, name) and eb.file_hash(system / name) == expected, "System file drift")
    return system, callers


def inventory(root, ref):
    system, callers = system_files(root, ref)
    result = {"status": "OFFLINE_FILE_CHECKS_ONLY", "tested_on_device": False,
              "namespace_verified": False, "candidate": ref["commit"], "camera_count": len(ref["camera"]["files"]),
              "consumers": {}, "providers": {}, "models": {}}
    for name, (needed, imports) in callers.items():
        result["consumers"][name] = {"session_imports": sorted(imports & SESSION), "needs": sorted(needed & {SNAP, MP})}
    roots = {"system": system, "system_ext": system / "system_ext"}
    for model in eb.MODELS:
        vendor = root / model
        pins = eb.provider_files(model)
        pins["vendor/lib64/libSGPUOpenCL.so"] = {"sha256": ref["sgpu_sha256"]}
        for rel, pin in pins.items():
            name = rel.removeprefix("vendor/")
            eb.require(regular(vendor, name) and eb.file_hash(vendor / name) == pin["sha256"],
                       "Vendor file drift in " + model + " at " + name)
        roots[model] = vendor
        result["models"][model] = {"verified_provider_files_including_sgpu": len(pins)}
    for part, base in roots.items():
        if base.is_symlink() or not base.is_dir():
            continue
        names = {SNAP, MP, "libScalable_Encoder.so"}
        for pattern in ("vendor.samsung.hardware.snap*-ndk.so", "vendor.samsung.hardware.gnss*-ndk.so",
                        "vendor.samsung.hardware.bluetooth.audio*-ndk.so", "vendor.samsung.hardware.sysinput*-ndk.so"):
            names.update(p.name for p in (base / "lib64").glob(pattern))
        for name in sorted(names):
            rel = "lib64/" + name
            if not regular(base, rel):
                continue
            path = base / rel
            exports, needed = elf(path)
            result["providers"][part + "/" + rel] = {
                "sha256": eb.file_hash(path), "needed": needed,
                "session_exports": sorted(SESSION & exports),
                "overlap": {caller: len(exports & imports) for caller, (deps, imports) in callers.items()
                            if name in deps},
            }
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    opts = parser.parse_args()
    print(json.dumps(inventory(opts.root, eb.load()), indent=2, sort_keys=True))
