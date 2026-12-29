"""Verify the EZJ1 control experiment without importing firmware or changing any XML."""
import argparse
from pathlib import Path
from zipfile import ZipFile

from eb_release import (LOCALTM_FILES, PROVIDER_REPORT_SHA256, SYSTEM_PROVIDERS, TUNING_REPORT_SHA256,
                        decode, digest, file_hash, load, require)

REF = Path(__file__).resolve().parents[1] / "references/eb-stock9-control.json"
BUILD = "A556EXXUIEZJ1"
FW = "system/etc/vintf/compatibility_matrix.device.xml"
AIQ = "system/lib64/libAIQSolution_MPI.camera.samsung.so"
PREFIX = "vendor.samsung.hardware."
BLUETOOTH = PREFIX + "bluetooth.audio.ISehBluetoothAudioProviderFactory/default (@2)"
INPUT = PREFIX + "sysinput.ISehSysInputDev/default (@2)"
SEM = PREFIX + "security.sem.ISehSem/default (@1)"
CHECKER = "d20cce8bb1e640bc365be8054ac13019f4305dbf73a76803738434ad0d2953ce"
PINS = {
    "stock": "bee5385cb4f51d24993182786749304e0e3b460ceaab5ff22fd4be040de9f4e5",
    "comparison": "cadaeec792aee3772bce6bb3719d6e5de0dde76817d6f760720b982ef50d72cb",
}
ARGS = ["ro.product.first_api_level=34", "ro.board.first_api_level=34"]


def expected_sets(frozen):
    inherited = {s for s in frozen if s.startswith(tuple(PREFIX + n for n in ("audio@", "gnss.", "snap.")))}
    newer = inherited | {BLUETOOTH, INPUT}
    gaps = {s for s in frozen if s.startswith((PREFIX + "khdm.", PREFIX + "tlc.iccc@"))}
    require(len(inherited) == 3 and len(gaps) == 2, "Reclassify stock contracts")
    cases = {"matched-9-E": newer}
    for key in ("E", "B"):
        crossed = newer | gaps | ({SEM} if key == "B" else set())
        cases["control-7-" + key] = inherited
        cases["candidate-" + key] = set(frozen)
        cases["framework-9-" + key] = crossed
        cases["system-9-local-product-" + key] = crossed
    return cases


def verify(data, frozen):
    require(data["schema"] == 1 and data["build"] == BUILD and data["sdk"] == 37 and
            data["model"] == "SM-A556E" and data["reference_only"] is True and
            data["hardware_verified"] is False and data["flash_approved"] is False, "Unexpected control identity")
    require(data["checker"] == CHECKER and data["source_digests"] == PINS, "Control provenance drift")
    expected = expected_sets(frozen["vintf_unresolved"])
    require(data["cases"].keys() == expected.keys(), "Missing or unexpected control")
    for name, wanted in expected.items():
        case = data["cases"][name]
        require(case["rc"] == 65 and case["verdict"] == "INCOMPATIBLE" and
                case["unmatched"] == sorted(wanted) and case["properties"] == ARGS, "Reclassify " + name)
        matrix = (frozen["matrix_sha256"] if name.startswith("candidate-") else
                  data["matrices"][name] if name.startswith("control-7-") else data["matrices"]["EZJ1"])
        require(case["matrix_sha256"] == matrix, "Framework drift for " + name)
    files = frozen["camera"]["files"]
    libs = {p for p in files if p.endswith(".so")}
    require(len(libs) == 8 and data["camera_libraries"].keys() == libs, "Unexpected camera input scope")
    for path, record in data["camera_libraries"].items():
        equal = (record["sha256"] == files[path]["sha256"] and record["bytes"] == files[path]["bytes"])
        require(equal == (path != AIQ), "Reclassify " + path)
    require(data["macro_60"] is True, "Macro feature drift")
    return data


def read(path=REF):
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    require(digest(raw) == CONTROL_SHA256, "Control digest changed")
    return verify(decode(raw), load())


def check_providers(report, inventory, frozen):
    require(report["candidate"] == frozen["commit"] and report["camera_count"] == 25 and
            report["status"] == "OFFLINE_FILE_CHECKS_ONLY" and report["tested_on_device"] is False and
            report["namespace_verified"] is False, "Provider report identity")
    providers = report["providers"]
    for path, pin in SYSTEM_PROVIDERS.items():
        require(providers[path]["sha256"] == pin["sha256"], "Changed provider " + path)
    snap = providers["system/lib64/libsnap_aidl.snap.samsung.so"]
    calls = ["CreateSnapSession", "DestroySnapSession"]
    require(snap["session_exports"] == calls and "vendor.samsung.hardware.snap-V3-ndk.so" in snap["needed"],
            "SNAP client changed")
    for name in ("libMultiFrameProcessing30.snapwrapper.camera.samsung.so", "libSwIsp_core.camera.samsung.so"):
        require(report["consumers"][name]["session_imports"] == calls and snap["overlap"][name] == 2,
                "SNAP imports changed")
    for model in frozen["profiles"]:
        require(report["models"][model]["verified_provider_files_including_sgpu"] == 11, "Provider coverage")
        for partition, suffix in (("system", "snap-V3"), ("vendor", "snap-V2"), ("vendor", "gnss-V3"),
                                  ("vendor", "bluetooth.audio-V2"), ("vendor", "sysinput-V2")):
            rel = "/lib64/vendor.samsung.hardware." + suffix + "-ndk.so"
            root = model if partition == "vendor" else "system"
            require(providers[root + rel]["sha256"] == inventory["clients"][partition + rel]["sha256"],
                    "Interface library differs for " + model + " " + suffix)


def check_tuning(report, inventory):
    for path, expected in LOCALTM_FILES.items():
        observed = report["tuning"]["localtm"][path.removeprefix("system/")]
        require(observed == inventory["files"][path] == expected, "LocalTM map differs")
    require(report["tuning"]["localtm"]["saiv/localtm/pcctune.dat"] is None,
            "Changed LocalTM fallback inventory")
    overlay = report["tuning"]["overlay"]
    require(overlay["keys"] == 64 and len(set(overlay["mapped"])) == 5 and
            overlay["runtime_selection_verified"] is False, "Unexpected tuning coverage")
    for model in ("SM-A556E", "SM-A556B"):
        require(report["models"][model]["verified_swisp_models"] == 3, "Incomplete SwIsp evidence")


def check_archives(reference, stock, comparison, providers=None):
    """Optional private audit. No network access, extraction or device operations."""
    for name, path in (("stock", stock), ("comparison", comparison)):
        require(file_hash(path) == PINS[name], "Wrong evidence archive for " + name)
    with ZipFile(stock) as z:
        props = decode(z.read("properties.json"))
        require(props["system"]["ro.product.system.model"] == reference["model"] and
                props["system"]["ro.system.build.version.sdk"] == str(reference["sdk"]) and
                props["system"]["ro.build.version.oneui"] == "90000", "Unexpected firmware properties")
        for part in ("system", "product", "odm", "vendor"):
            require(props[part][f"ro.{part}.build.version.incremental"] == BUILD, "Mixed stock build")
        inv = decode(z.read("inventory.json"))
        require(inv["build"] == BUILD and not inv["hardware_verified"], "Not a reference")
        for name, checksum in inv["xml"].items():
            require(digest(z.read("xml/" + name)) == checksum, "Stock XML drift")
        require(inv["xml"][FW] == reference["matrices"]["EZJ1"], "Stock device matrix drift")
        require(inv["files"]["system/cameradata/camera-feature.xml"]["macro_60"] is True, "Macro ID")
        for path, expected in reference["camera_libraries"].items():
            item = inv["files"][path]
            require(item["readelf_rc"] == 0 and {k: item[k] for k in ("bytes", "sha256")} == expected,
                    "Stock ELF mismatch")
    if providers is not None:
        report_sha = file_hash(providers)
        require(report_sha in (PROVIDER_REPORT_SHA256, TUNING_REPORT_SHA256), "Wrong provider report")
        with ZipFile(providers) as z:
            report = decode(z.read("providers.json"))
            check_providers(report, inv, load())
            if report_sha == TUNING_REPORT_SHA256:
                check_tuning(report, inv)
                print("Verified shared LocalTM map and three SwIsp model hashes per vendor.")
    with ZipFile(comparison) as z:
        experiment = decode(z.read("comparison.json"))
        require(experiment["checker"] == CHECKER and experiment["reference"] == BUILD and
                experiment["status"] == "OFFLINE_DIAGNOSTIC_ONLY" and experiment["hardware_verified"] is False
                and experiment["flash_approved"] is False and experiment["cases"] == reference["cases"],
                "Comparison drift")


CONTROL_SHA256 = "43353e88f59187fe869d8c9fd8c6281e545e6f90e1972e030a7d454113ac24f6"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archives", nargs=2, metavar=("STOCK_REPORT", "COMPARISON_REPORT"), type=Path)
    parser.add_argument("--providers", type=Path, help="Optional frozen provider evidence ZIP")
    args = parser.parse_args()
    if args.providers and not args.archives:
        parser.error("--providers requires --archives")
    ref = read()
    if args.archives:
        check_archives(ref, *args.archives, args.providers)
    print("Verified EZJ1 control evidence. All nine recorded snapshots returned INCOMPATIBLE.")
    for name, case in sorted(ref["cases"].items()):
        print(name, len(case["unmatched"]), "unmatched")
    print("Reference only. Hardware sign-off pending on both models. No flash approval.")
