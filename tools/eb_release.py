"""Read-only Beta 1 evidence checks. No networking, mounts, or device operations."""
import argparse
import hashlib
import json
import re
from pathlib import Path
from zipfile import BadZipFile, ZipFile

LOCK = Path(__file__).resolve().parents[1] / "references/eb-beta1.json"
LOCK_SHA256 = "d8593c6c1689bd68e88074c65da1290f5ae7fd644af5430afd180db70a5245a3"
MODELS = {"SM-A556E": "A556EXXSABYI4", "SM-A556B": "A556BXXSABYI1"}
# Hash of sorted "digest  ./name" lines from the two pinned vendor snapshots.
# Keep this independent of immutable v1 build identity and live checker verdict.
VENDOR_VINTF = {
    "SM-A556E": (54, "49b1d4e787be5ca6dbf4f0f4d76ca99d452eecb31ee06f1edb7e054f749e8740"),
    "SM-A556B": (55, "a65af8c2ab13a7620a3818b00134e3f8527099806716491086f7ca5c7510e7d3"),
}
PARTITIONS = {"vendor", "odm", "vendor_boot", "vendor_dlkm", "system_dlkm", "system", "product"}
STATUS = "EXPERIMENTAL_OFFLINE_NOT_FLASH_APPROVED"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def unique(items):
    result = {}
    for key, value in items:
        require(key not in result, "Duplicate JSON key")
        result[key] = value
    return result


def decode(data):
    return json.loads(data, object_pairs_hook=unique)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check_pin(pin, empty=False):
    require(re.fullmatch("[0-9a-f]{64}", pin["sha256"]), "Invalid SHA-256")
    require(type(pin["bytes"]) is int and pin["bytes"] >= (0 if empty else 1), "Invalid bytes")


def validate(m):
    """Semantic schema v1. The whole file is additionally pinned by load()."""
    require(type(m["schema"]) is int and m["schema"] == 1, "Unknown schema")
    require(m["status"] == STATUS and m["runtime_validated"] is False and
            m["flash_approved"] is False, "Release state changed")
    require(m["source_version"] == "1.0.5" and re.fullmatch("[a-f0-9]{40}", m["commit"]),
            "Unexpected source")
    require(m["profiles"].keys() == MODELS.keys(), "Invalid variant set")
    require(len(set(m["vintf_unresolved"])) == len(m["vintf_unresolved"]) == 8,
            "Reconcile VINTF blockers")
    for pin in (m["package"], m["system"], m["base"], *m["evidence"].values()):
        check_pin(pin)
    require(m["system"]["file"] == "system-OFFLINE.img", "System filename")
    for name, firmware in MODELS.items():
        profile = m["profiles"][name]
        require(profile["firmware"] == firmware and profile["hardware"] == "NOT TESTED",
                "Wrong firmware or test claim")
        vendor, stock = profile["vendor"], profile["stock"]
        require(stock.keys() == PARTITIONS, "Incomplete stock profile")
        for pin in (vendor, *stock.values()):
            check_pin(pin)
        require(vendor["file"] == name + "-vendor-OFFLINE.erofs", "Vendor filename")
        for part, pin in (("system", m["system"]), ("vendor", vendor)):
            require(pin["bytes"] <= stock[part]["bytes"] and pin["bytes"] % 4096 == 0,
                    "Size exceeds stock reference or is unaligned")
    require(len({p["vendor"]["sha256"] for p in m["profiles"].values()}) == 2,
            "Unexpected shared vendor")
    camera = m["camera"]
    require(len(camera["files"]) == 25 and camera["build_prop"]["path"] == "system/build.prop"
            and camera["property"] == "debug.stagefright.c2inputsurface=-1", "Camera scope")
    for path, pin in camera["files"].items():
        check_pin(pin, empty=path.endswith("-timestamp"))
        require(re.fullmatch(r"system/(?:lib64/[\w.]+\.so|etc/init/hdeath_vendor_overlay\.rc|"
                             r"etc/hdeath/vendor_overlay/etc/(?:aip/config|petdetector/studio_pd)/[\w.-]+)",
                             path) and ".." not in path and "smart_cropping" not in path,
                "Unexpected camera path")


def load(path=LOCK):
    archive = getattr(globals().get("__loader__"), "archive", None)
    if archive and path == LOCK:
        with ZipFile(archive) as kit:
            data = kit.read(LOCK.name)
    else:
        data = path.read_bytes()
    data = data.replace(b"\r\n", b"\n")
    require(digest(data) == LOCK_SHA256, "Frozen reference changed")
    m = decode(data)
    validate(m)
    return m


def check_file(path, pin, erofs=False):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size == pin["bytes"],
            "Missing or wrong size: " + path.name)
    if erofs:
        with path.open("rb") as stream:
            stream.seek(1024)
            require(stream.read(4) == b"\xe2\xe1\xf5\xe0", "Missing EROFS magic")
    require(file_hash(path) == pin["sha256"], "Wrong digest: " + path.name)


def expected_changes(m):
    camera = m["camera"]
    return [camera["build_prop"]] + [
        {"path": path, "old_sha256": None, "new_sha256": pin["sha256"]}
        for path, pin in sorted(camera["files"].items())
    ]


def check_build(m, report):
    actual = decode(report)
    expected = dict(status=STATUS, runtime_validated=False, system_sha256=m["system"]["sha256"],
                    system_bytes=m["system"]["bytes"], matrix_sha256=m["matrix_sha256"],
                    verified_entries=m["system"]["verified_entries"], base_sha256=m["base"]["sha256"],
                    payload_sha256=m["camera"]["payload_sha256"], changes=expected_changes(m),
                    vendor_sha256={k[-1]: v["vendor"]["sha256"] for k, v in m["profiles"].items()})
    for key, value in expected.items():
        require(actual[key] == value, "Build manifest mismatch: " + key)
    require(digest(report) == m["manifest_sha256"], "Wrong frozen build manifest")


def check_images(m, root):
    pins = [m["system"], *(p["vendor"] for p in m["profiles"].values())]
    companions = m["package"]["companion_sha256"]
    hashes = {pin["file"]: pin["sha256"] for pin in pins}
    hashes.update(companions)
    hashes["build-manifest.json"] = m["manifest_sha256"]
    entries = list(root.iterdir())
    require({p.name for p in entries} == hashes.keys() | {"SHA256SUMS"} and
            all(p.is_file() and not p.is_symlink() for p in entries), "Unexpected frozen package layout")
    records = {}
    for line in (root / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        match = re.fullmatch(r"([a-f0-9]{64})  [.]/([A-Za-z0-9._-]+)", line)
        require(match and match[2] not in records, "Invalid or duplicate checksum record")
        records[match[2]] = match[1]
    require(records == hashes, "Frozen inventory mismatch")
    for name, expected in companions.items():
        require(file_hash(root / name) == expected, "Unexpected frozen companion: " + name)
    check_build(m, (root / "build-manifest.json").read_bytes())
    for pin in pins:
        check_file(root / pin["file"], pin, erofs=True)


# Read-only file references from the BYI4/BYI1 vendor inventories before the SGPU-only edit.
LAYOUT_SHA256 = "14421b8b47e9407b7d19851544f3aa8999bb2b2c7d314aab096ad79ae8596c36"
PROVIDER_REPORT_SHA256 = "94cf6e7e69265baecb953c2350e50c8565e182fd181da755826942c23fa1427d"
TUNING_REPORT_SHA256 = "b741c36e118a738eaabee87eb3d8763fee9eb6a7fe731fb074b2fcee7ea2d1a5"
LOCALTM_FILES = {
    "system/saiv/localtm/pcc_tunefile_map.txt": {
        "bytes": 1133, "sha256": "f7962d15b5335cc23102392dd7687c7d713010fb27355756bc94447620fa61ec"
    }
}
SYSTEM_PROVIDERS = {
    "system/lib64/libmpbase.so": {
        "sha256": "8c45036a7845252890fa4c405527fa763a434464802a6cc359186089e56c7643"
    },
    "system/lib64/libsnap_aidl.snap.samsung.so": {
        "sha256": "1e07f5be373b7e85e0313e8b4e49adccd3f3e56f95344d7e8c05fadc961401ad"
    },
    "system/lib64/vendor.samsung.hardware.snap-V3-ndk.so": {
        "sha256": "909dac25069fb2a2895990382db370c093f25fa676124ee8c63ddaa6a3ce02f4"
    }
}
CAMERA_HAL = {
    "SM-A556E": "1769a295b0a766c6720c5d89038d5e79158432a16755fd63796c265fae327dd3",
    "SM-A556B": "0e3a73420b668961869fbdf8a73b4089a33c7daa9eac6c59cae8cf4dd5269fec"
}
COMMON_PROVIDERS = {
    "vendor/apex/com.samsung.android.camera.unihal.signed.apex":
        "e9723af66a84596db6e86c1dd1ddff10d2514bed31aac4837b7bc63fa2b85233",
    "vendor/bin/hw/vendor.samsung.hardware.snap-service":
        "cc53c8dcb6decba41674f024e21978ab706630d7a79e781f400f343948a831f6",
    "vendor/lib64/vendor.samsung.hardware.snap-V2-ndk.so":
        "1c8b521c96c271b72942ee45a12525d0973461c7d323b693707e9256f4c3e0ff",
    "vendor/lib64/vendor.samsung.hardware.gnss-V3-ndk.so":
        "de3e2abe7adc1aa4399fc195f4ee2e218c120d1de20a8dbd848f0676628de31d",
    "vendor/lib64/vendor.samsung.hardware.bluetooth.audio-impl.so":
        "5d7b1eb6a9afed49d9fa80217815c472d90a479113558af85488ce6060570272",
    "vendor/lib64/vendor.samsung.hardware.bluetooth.audio-V2-ndk.so":
        "e347103d4acb76a62ef341cc545a57dec1baaa5ddf975f1e7cb846a4d14797c1",
    "vendor/lib64/hw/vendor.samsung.hardware.audio@1.0-impl.so":
        "f8744eb7c217960e9a90d1fd0fdaca32a3b1a1e4a51cbc0a26bad14b52ff30ba",
    "vendor/etc/audio_policy_configuration.xml":
        "0212df2d13155d2204e20f11e671e92d7de5f580f5642c2d44cd2d8f376c039f",
    "vendor/etc/bluetooth_audio_policy_configuration.xml":
        "36323790ae83b242af581d7d87fcb3f81e34acab5692df8fe9949727573f4b03",
}


def provider_files(model):
    files = dict(COMMON_PROVIDERS)
    files["vendor/lib64/hw/camera.s5e8845.so"] = CAMERA_HAL[model]
    return {name: {"sha256": checksum} for name, checksum in files.items()}


SWISP_MODELS = {
    "vendor/etc/saiv/swisp_1.0/db/denoise_model_e3000_832X1088X4_v10.0.nnc":
        {"sha256": "8e1e162eda16d21109cbd062738f74cf868829f13a26d3eb5590d462ca2fa7f3"},
    "vendor/etc/saiv/swisp_1.0/db/denoise_model_e3000_832X1088X4_v9.4.nnc":
        {"sha256": "adbac5256364b2a298d44b9b3e13d2023f457c7f79898ebd4d3c545d9cdd0834"},
    "vendor/etc/saiv/swisp_1.0/db/denoise_model_e3100_832X1088X4_v9.5.nnc":
        {"sha256": "64cdbf9761833a9f9eeb2acc327411f4c5ace443180609d5de066793a72a1340"},
}


AUDIO_FILES = {
    "vendor/etc/audio_policy_configuration_base.xml":
        {"sha256": "77f3fe5aff5a40e29f358492c4ddf3107c79ce94653cebefa01e300d35bbd30f"},
    "vendor/lib64/hw/audio.bluetooth.default.so":
        {"sha256": "921de6d03a32d731e49bb647a01af3fdc93180098a8966fe6888074bb0842e59"},
    "vendor/lib64/libaudioproxy2.so":
        {"sha256": "5f6c623688524b2f0099d87a3b295f5fe0d7884a8bff8d3ea51a60e70341906b"},
    "vendor/lib64/libsehbluetooth_audio_session_aidl.so":
        {"sha256": "172c8546d208c045effda8497bc36b1c2daf682a141b3d1ef7f8b340f1cf52d6"},
}


# These are stock and frozen per-model identities, verified against the vendor layout report.
REGIONAL_FILES = {
    "vendor/firmware/wifi/mx140.bin": {
        "SM-A556E": "74833ec763d761f0fb68a0268aa9cde526a6170fa7c08b24e0cf8ab566286d5f",
        "SM-A556B": "78de3a5feef39408f465648c66065405cc76aa42e24951f230bccb5faa545dec",
    },
    "vendor/firmware/wifi/slsi_reg_database.bin": {
        "SM-A556E": "612874224cd68d966bec0bc84a908b73fc66b2a6dfa6b596f946b2f8dc501e3e",
        "SM-A556B": "515af848b5c38a3858d5ac790600a5277cf82a083e3241643afef06fada918c8",
    },
    "vendor/bin/secril_config_svc": {
        "SM-A556E": "d19061ae653692d9d48629c058be35003f0463dfea70bef00e5795425f7e66e8",
        "SM-A556B": "6b471dbdde96e2e9dd67550fbbe19a9690a8f76c078cb7ad0ac683c6a50007d6",
    },
    "vendor/lib64/libsec-ril.so": {
        "SM-A556E": "22085e8e4b45dfcb2b1d9550697cb64a10d4a9fdbc4e5c4c85ee65349385eba8",
        "SM-A556B": "3da79d4dbc9428095863d5c39bc61d2414edf426887423780128c94e2a696a71",
    },
    "vendor/lib64/nfc_nci_sec.so": {
        "SM-A556E": "0f583350275578a3cb622fa995cb474130d81ed823bf7892af43b28c01c31e72",
        "SM-A556B": "6701b893f0d4a993cc51b72ef9184c93fc7dde2d22b9421a206ea247e9d2ecf6",
    },
}


def regional_files(model):
    return {name: {"sha256": variants[model]} for name, variants in REGIONAL_FILES.items()}


def check_vendor_layout(path):
    require(file_hash(path) == LAYOUT_SHA256, "Unexpected stock layout report")
    with ZipFile(path) as z:
        for model in MODELS:
            layout = decode(z.read(model[-1] + "-build-layout.json"))
            for name, pin in (provider_files(model) | SWISP_MODELS | regional_files(model) | AUDIO_FILES).items():
                require(layout[name]["sha256"] == pin["sha256"], "Vendor source differs for " + name)


def verify_vendor_xml(z, model):
    prefix = "xml/vendor/vendor/etc/vintf/"
    rows = []
    for name in z.namelist():
        if name.startswith(prefix) and name.endswith(".xml"):
            rel = name[len(prefix):]
            require(re.fullmatch(r"(?:manifest/)?[a-zA-Z0-9_@.-]+[.]xml", rel), "Untracked VINTF path")
            rows.append(f"{digest(z.read(name))}  ./{rel}\n")
    inventory = len(rows), digest("".join(sorted(rows)).encode("ascii"))
    require(inventory == VENDOR_VINTF[model], "Vendor VINTF snapshot changed for " + model)


def check_report(m, kind, path):
    check_file(path, m["evidence"][kind])
    with ZipFile(path) as z:
        names = z.namelist()
        require(len(names) == len(set(names)), "Duplicate ZIP records")
        if kind == "validation":
            require(set(names) == {"build-manifest.json", "planned-file-changes.json",
                                   "filesystem-diff.json"}, "Unexpected validation files")
            check_build(m, z.read("build-manifest.json"))
            require(decode(z.read("planned-file-changes.json")) == expected_changes(m), "Plan")
            require(decode(z.read("filesystem-diff.json")) ==
                    dict(missing=[], extra=[], different=[]), "Filesystem changed")
        if kind == "base":
            base = decode(z.read("build-manifest.json"))
            require(digest(z.read("matrix-readback.xml")) == m["matrix_sha256"], "Matrix drift")
            for key, value in m["base"].items():
                require(base["system"][key] == value, "Base mismatch: " + key)
            require(base["vendors"] == {k[-1]: v["vendor"] for k, v in m["profiles"].items()},
                    "Vendor handoff mismatch")
        if kind == "stock":
            for model, profile in m["profiles"].items():
                plan = decode(z.read("model-plans/" + model + ".json"))
                require(plan["model"] == model and plan["build"] == profile["firmware"] and
                        plan["archive_sha256"] == profile["stock_archive_sha256"], "Stock identity")
                images = decode(z.read(model[-1] + "-images.json"))["images"]
                for part in PARTITIONS - {"system", "product"}:
                    require(profile["stock"][part] == dict(bytes=images[part]["size"],
                            sha256=images[part]["sha256"]), "Stock mismatch: " + part)
        if kind == "vintf":
            snapshot = decode(z.read("experiment.json"))
            require(snapshot["experimental_matrix_sha256"] == m["matrix_sha256"], "Snapshot matrix")
            for model in MODELS:
                result = snapshot["results"][model[-1]]
                require(result["experimental_rc"] == 65 and
                        result["remaining"] == m["vintf_unresolved"], "Reclassify HALs")
        if kind in ("stock_E", "stock_B"):
            variant = kind[-1]
            verify_vendor_xml(z, "SM-A556" + variant)
            for suffix in ("-stock-control", ""):
                require(z.read(variant + suffix + "-exit-code.txt").strip() == b"65",
                        "Stock/ROM control changed")


def check_dropin(m, root):
    """Private extracted missing-fixes directory. Read data only."""
    files = m["camera"]["files"]
    rows = {}
    for line in (root / "DROP-IN-SHA256SUMS.txt").read_text(encoding="utf-8").splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  (.+)  \(([0-9]+) bytes\)", line)
        require(match and match[2] in files and match[2] not in rows, "Invalid drop-in row")
        rows[match[2]] = dict(sha256=match[1], bytes=int(match[3]))
    base = root / "drop-in"
    require(not base.is_symlink(), "Unexpected drop-in link")
    actual = set()
    for path in base.rglob("*"):
        require(not path.is_symlink(), "Link inside drop-in")
        if not path.is_dir():
            actual.add(path.relative_to(base).as_posix())
    require(rows.keys() == actual == files.keys(), "Drop-in inventory mismatch")
    for path, pin in files.items():
        require(rows[path] == dict(sha256=pin["sha256"], bytes=pin["bytes"]), "Drop-in manifest")
        check_file(base / path, pin)
    require((root / "build.prop.line.txt").read_bytes().strip() == m["camera"]["property"].encode(),
            "Recording property")


def main():
    m = load()
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("images", "package", "dropin", "layout", *m["evidence"]):
        parser.add_argument("--" + name.replace("_", "-"), type=Path)
    args = vars(parser.parse_args())
    checked = ["reference"]
    for kind, path in args.items():
        if path is None:
            continue
        if kind == "images":
            check_images(m, path)
        elif kind == "layout":
            check_vendor_layout(path)
        elif kind == "package":
            check_file(path, m["package"])
        elif kind == "dropin":
            check_dropin(m, path)
        else:
            check_report(m, kind, path)
        checked.append(kind)
    print("Verified", ", ".join(checked))
    print("Not supplied:", ", ".join(sorted(set(args) - set(checked))) or "none")
    print(f"Offline integrity only. {len(m['vintf_unresolved'])} VINTF findings per model. "
          "Device observations tracked separately. No flash approval.")


if __name__ == "__main__":
    try:
        main()
    except (KeyError, ValueError, OSError, BadZipFile) as exc:
        raise SystemExit(f"Validation failed: {exc}") from None
