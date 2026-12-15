#!/usr/bin/env python3
"""Build an explicit E/B compatibility target for the unchanged A55x system.
No flash operation or security-policy modifications. A B target requires the
stock-system reference from the separately pinned BYI1 acquisition workflow.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re

TARGETS = {
    "SM-A556E": {
        "firmware": "A556EXXSABYI4",
        "vendor": "77808534a62c6a8cf743569bbc3b1bca697c0124c3264d8f7bee82246c16a96d",
        "odm": "68798146903a0cd6454223b43b17777551831ebe4c1fe9dfad655a19d548738a",
        "system_capacity": 6937096192,
    },
    "SM-A556B": {
        "firmware": "A556BXXSABYI1",
        "vendor": "e3fa56d3dab9f8c907ffea104eed3d48105ca8acfa20e44085ee10fdc514053b",
        "odm": "b1cfe01b0dac3976c1185f8f62bfb34ebecb1351cbf8836a29e149a6621be07e",
    },
}
REFERENCES = {
    "camera-feature.xml": "2d08a0534bb9b7ee87d6e431e560eeba67bf0689bd20b9784b55cc1f99ca044a",
    "siop_a55x_s5e8845.xml": "e893a47329c19518b55f2a1c6b01737c82acc0c6253b8c10461ae9dd51dd007c",
    "com.android.vndk.v34.apex": "a918c3bac8584b71062712ea0c6cfc55a744ca579a8f46baf48cb73b4fab8b37",
    "libsrib_CNNInterface.camera.samsung.so": "4361c1f7c81175784deba612cb822aa4553e6609cecef84610cde83b4784dae6",
    "libsrib_humanaware_engine.camera.samsung.so": "3a52699e789e8621cac05551b2ce929817dc6c38a07e8325e26a644f94b35268",
    "libOpenCv.camera.samsung.so": "a040f3c2d75958faf8118d535f991d7d28158a02b7846f15d0d02eae0b3acb49",
}

def target(model, reference=None):
    profile = TARGETS[model].copy()
    blockers = []
    if model == "SM-A556B":
        if reference is None:
            blockers.append("Missing stock BYI1 system reference")
        elif (reference.get("model"), reference.get("build"), reference.get("status")) != (
                model, profile["firmware"], "STOCK_REFERENCE_ONLY"):
            blockers.append("Incorrect stock reference identity")
        else:
            for name, expected in REFERENCES.items():
                actual = reference.get("components", {}).get(name, {}).get("sha256")
                if actual != expected:
                    blockers.append("Needs separate compatibility review: " + name)
            size = reference.get("partitions", {}).get("system", {}).get("bytes")
            if type(size) is int and size > 0:
                profile["system_capacity"] = size
            else:
                blockers.append("Stock B system size unavailable")
    return {"model": model, "device": "a55x", **profile,
            "status": "BLOCKED" if blockers else "OFFLINE_CANDIDATE_ONLY",
            "blockers": blockers, "keep_model_stock_vendor_odm": True,
            "runtime_validated": False, "shared_system_intent": True}

def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()

def self_test():
    assert not target("SM-A556E")["blockers"]
    assert target("SM-A556B")["blockers"]
    good = {"model": "SM-A556B", "build": "A556BXXSABYI1", "status": "STOCK_REFERENCE_ONLY",
            "components": {k: {"sha256": v} for k, v in REFERENCES.items()},
            "partitions": {"system": {"bytes": 6937096192}}}
    assert not target("SM-A556B", good)["blockers"]
    good["components"]["siop_a55x_s5e8845.xml"]["sha256"] = "0" * 64
    assert target("SM-A556B", good)["blockers"]
    print("E/B target selection and fail-closed checks passed")

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", choices=TARGETS)
    p.add_argument("--stock-reference", type=Path)
    p.add_argument("--system", type=Path)
    p.add_argument("--system-sha256")
    p.add_argument("--output", type=Path)
    p.add_argument("--self-test", action="store_true")
    a = p.parse_args()
    if a.self_test:
        self_test()
        return
    if not all((a.model, a.system, a.system_sha256, a.output)):
        p.error("model, pinned system, system SHA-256 and output required")
    if not re.fullmatch("[a-f0-9]{64}", a.system_sha256) or sha(a.system) != a.system_sha256:
        p.error("System SHA-256 mismatch")
    report = json.loads(a.stock_reference.read_text()) if a.stock_reference else None
    profile = target(a.model, report)
    if a.system.stat().st_size > profile.get("system_capacity", 0):
        profile["blockers"].append("Image exceeds known stock system size or size unavailable")
    profile["status"] = "BLOCKED" if profile["blockers"] else "OFFLINE_CANDIDATE_ONLY"
    profile.update(system_sha256=a.system_sha256, system_bytes=a.system.stat().st_size,
                   limitations=["Input stock references must come from verified acquisition.",
                                "Matching stock bytes does not establish system/vendor VINTF or runtime compatibility.",
                                "No image is modified, copied, published or approved for flash."])
    with a.output.open("x") as f:
        json.dump(profile, f, indent=2)
        f.write("\n")
    print(json.dumps(profile, indent=2))
    if profile["blockers"]:
        raise SystemExit(1)

if __name__ == "__main__":
    main()
