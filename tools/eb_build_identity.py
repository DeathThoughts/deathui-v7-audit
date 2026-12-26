"""Find the partition that replaces the shared system's Android build identity.

Offline and read-only. Simulates the AOSP init property load order, attributes
init's override records in a saved kernel log and checks the versioned A556B
partition plan against existing BootCheck or PanicCheck reports. No device
access, mounts, network or flashing.
"""
import argparse
import functools
import json
from pathlib import Path
import re
from zipfile import ZipFile

import eb_boot_check as boot
import eb_release as eb

PLAN = Path(__file__).resolve().parents[1] / "references/eb-a556b-plan-v1.json"
LIMIT = 32 * 1024 * 1024
# AOSP init PropertyLoadBootDefaults (system/core/init/property_service.cpp).
# Files below /vendor, /odm, /vendor_dlkm and /odm_dlkm are checked as
# vendor_init, which may not set build_prop (ro.build.*). The others load as
# init and replace any earlier value. Product is read last, after ODM.
ORDER = (
    ("system", ("/system/build.prop",), "init"),
    ("system_ext", ("/system_ext/etc/build.prop", "/system_ext/default.prop", "/system_ext/build.prop"), "init"),
    ("system_dlkm", ("/system_dlkm/etc/build.prop",), "init"),
    ("vendor_default", ("/vendor/default.prop",), "vendor_init"),
    ("vendor", ("/vendor/build.prop",), "vendor_init"),
    ("vendor_dlkm", ("/vendor_dlkm/etc/build.prop",), "vendor_init"),
    ("odm_dlkm", ("/odm_dlkm/etc/build.prop",), "vendor_init"),
    ("odm", ("/odm/etc/build.prop", "/odm/default.prop", "/odm/build.prop"), "vendor_init"),
    ("product", ("/product/etc/build.prop", "/product/build.prop"), "init"),
    ("debug_ramdisk", ("/debug_ramdisk/adb_debug.prop",), "init"),
)
LABELS = tuple(label for label, _, _ in ORDER)
CONTEXT = {label: context for label, _, context in ORDER}
# On the A55 both are inside the shared DeathUI system image.
OWN = ("system", "system_ext")
# PackageManager and the framework compare these with every platform APK.
CRITICAL = (
    "ro.build.version.sdk", "ro.build.version.sdk_full", "ro.build.version.release",
    "ro.build.version.release_or_codename", "ro.build.version.codename",
    "ro.build.version.all_codenames", "ro.build.version.known_codenames",
    "ro.build.id", "ro.build.version.incremental",
)
KEYS = CRITICAL + (
    "ro.build.PDA", "ro.build.display.id", "ro.build.version.release_or_preview_display",
    "ro.build.version.security_patch", "ro.build.version.base_os", "ro.build.date",
    "ro.build.date.utc", "ro.build.host", "ro.build.flavor", "ro.build.description",
    "ro.build.fingerprint", "ro.build.tags", "ro.build.type", "ro.build.user",
)
SUMMARY = ("ro.build.version.sdk", "ro.build.version.release", "ro.build.id", "ro.build.version.incremental")
# Only these known values leave the tool. Anything else is reported as "other".
TOKENS = {
    "ro.build.version.sdk": ("34", "35", "36", "37"),
    "ro.build.version.release": ("14", "15", "16", "17"),
    "ro.build.version.incremental": ("S741BXXS3AZK1", "A556BXXSIDZI3", "A556BXXSABYI1", "A556EXXSABYI4"),
    "ro.build.id": ("CP2A.260605.016", "BP4A.251205.006"),
}
OVERRIDE = "overriding previous property"
NEW_VALUE = "' with new value '"
DENIED = "do not have permissions to set"
MISSING = "couldn't load property file"
DERIVED = "setting product property"
DEBUG = "loading /debug_ramdisk/adb_debug.prop"
BOOT = "booting linux on physical cpu"
# The opening bracket itself can be damaged. Read only the record prefix.
UPTIME = re.compile(r"^.{0,12}?([0-9]{1,5})[.,]([0-9]{6})\]")


def parse(text):
    """Key and value pairs in file order, trimmed like init. Imports are not followed."""
    pairs = []
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            pairs.append((key.strip(), value.strip()))
    return pairs


def simulate(files):
    """Apply property files in init order. Return the effective values and each change."""
    eb.require(set(files) <= set(LABELS), "Unknown partition label")
    values, source, changes, denied = {}, {}, [], []
    for label in LABELS:
        for key, value in parse(files.get(label, "")):
            if CONTEXT[label] == "vendor_init" and key.startswith("ro.build."):
                denied.append({"partition": label, "key": key})
                continue
            if key in values and values[key] != value:
                changes.append({"partition": label, "key": key, "replaces": source[key]})
            values[key], source[key] = value, label
    return values, source, changes, denied


def identity(files, own=OWN):
    """Compare the effective global build identity with the system's own files."""
    eb.require("system" in files, "System property file required")
    values, _, changes, denied = simulate(files)
    expected = {}
    for label in own:
        expected.update((k, v) for k, v in parse(files.get(label, "")) if k.startswith("ro.build."))
    foreign = [c for c in changes if c["key"].startswith("ro.build.") and c["partition"] not in own]
    replaced = sorted({c["key"] for c in foreign if c["key"] in CRITICAL})
    defined = {}
    for label, text in files.items():
        keys = sorted({k for k, _ in parse(text) if k.startswith("ro.build.")})
        if label not in own and CONTEXT[label] == "init" and keys:
            defined[label] = keys
    return {
        "status": "identity_replaced" if replaced else "foreign_build_props" if foreign else "coherent",
        "replaced": replaced,
        "replaced_by": sorted({c["partition"] for c in foreign}),
        "global_build_keys": defined,
        "system": {k: expected.get(k) for k in SUMMARY},
        "effective": {k: values.get(k) for k in SUMMARY},
        "vendor_init_denied": len(denied),
    }


def similar(text, target):
    return sum(a == b for a, b in zip(text, target)) / len(target)


@functools.cache
def grams(target):
    return tuple(target[i:i + 5] for i in range(0, len(target) - 4, 2))


def near(text, target, minimum=0.75):
    """Best start of target in text. Damaged bytes are substituted, never removed."""
    # A damaged ring buffer flips scattered bits. Some short piece survives.
    if not any(g in text for g in grams(target)):
        return -1
    best, where = 0.0, -1
    for i in range(len(text) - len(target) + 1):
        score = similar(text[i:i + len(target)], target)
        if score > best:
            best, where = score, i
    return where if best >= minimum else -1


def token(key, raw):
    """Map a possibly damaged value to a known token. Never return free text."""
    choices = TOKENS.get(key)
    if not choices:
        return None
    raw = raw.strip().strip("'").upper()
    if raw in choices:
        return {"value": raw, "corrected": False}
    scores = sorted(((similar(raw, c.upper()), c) for c in choices if len(raw) == len(c)), reverse=True)
    if scores and scores[0][0] >= 0.5 and (len(scores) == 1 or scores[1][0] < scores[0][0]):
        return {"value": scores[0][1], "corrected": True}
    return {"value": "other", "corrected": False}


def override(line):
    """Read one init override record into a known key and tokenized values."""
    low = line.lower()
    start = near(low, OVERRIDE)
    if start < 0:
        return None
    rest = low[start + len(OVERRIDE):]
    best = None
    for key in KEYS:
        k = key.lower()
        if len(rest) < 5 + len(k):
            continue
        # The separator check keeps "release" from matching "release_or_codename".
        score, sep = similar(rest[2:2 + len(k)], k), similar(rest[2 + len(k):5 + len(k)], "':'")
        if score >= 0.8 and sep >= 2 / 3 and (best is None or (score, len(k)) > best[:2]):
            best = (score, len(k), key)
    if best is None:
        return {"key": None}
    key = best[2]
    row = {"key": key}
    tail = rest[5 + len(key):]
    cut = near(tail, NEW_VALUE, 0.7)
    if key in TOKENS and cut >= 0:
        row["from"] = token(key, tail[:cut])
        row["to"] = token(key, tail[cut + len(NEW_VALUE):].split("'")[0])
    return row


def anchor(line):
    """Return a property file stage marker printed by init, if any."""
    low = line.lower()
    if near(low, BOOT, 0.8) >= 0:
        return ("boot", None)
    if near(low, DERIVED, 0.8) >= 0:
        return ("derived", None)
    if near(low, DEBUG, 0.8) >= 0:
        return ("loaded", "debug_ramdisk")
    kind = "denied" if near(low, DENIED, 0.8) >= 0 else "missing" if near(low, MISSING, 0.8) >= 0 else None
    if kind is None:
        return None
    best = None
    for label, paths, _ in ORDER:
        for path in paths:
            at = near(low, path, 0.8)
            if at >= 0:
                score = similar(low[at:at + len(path)], path)
                if best is None or (score, len(path)) > best[:2]:
                    best = (score, len(path), label)
    return (kind, best[2]) if best else None


def candidates(after, kind, missing):
    """Init-context files that can still be read after the anchored file.

    The debug ramdisk counts only after init printed that it loads it.
    """
    rows = []
    for label in LABELS[LABELS.index(after):]:
        if label == after and (kind == "missing" or CONTEXT[label] == "vendor_init"):
            continue
        if CONTEXT[label] != "init" or label in missing:
            continue
        if label == "debug_ramdisk" and after != label:
            continue
        rows.append(label)
    return rows


def kernel_log(path, plan=None):
    """Attribute init override bursts in a saved kernel log. Emits fixed labels only."""
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= LIMIT:
        return {"status": "missing_empty_or_oversize"}
    # Number lines like grep and sed. Damaged bytes must not become line breaks,
    # and a NUL is a substituted byte, so keep its position.
    lines = [raw.decode("latin-1") for raw in path.read_bytes().replace(b"\x00", b"?").split(b"\n")]
    marks, records = {}, []
    for n, line in enumerate(lines, 1):
        row = override(line)
        if row is not None:
            stamp = UPTIME.search(line)
            row["line"] = n
            row["uptime_ms"] = int(stamp[1]) * 1000 + int(stamp[2][:3]) if stamp else None
            records.append(row)
            continue
        mark = anchor(line)
        if mark:
            marks[n] = mark
    bursts = []
    for row in records:
        if bursts and row["line"] - bursts[-1][-1]["line"] <= 5:
            bursts[-1].append(row)
        else:
            bursts.append([row])
    expected = (plan or {}).get("identity", {})
    report = {"status": "no_override_records", "records": len(records), "bursts": []}
    for burst in bursts:
        first, last = burst[0]["line"], burst[-1]["line"]
        before = [n for n in marks if first - 300 <= n < first]
        after = [n for n in marks if last < n <= last + 300]
        boundary = max([n for n in before if marks[n][0] in ("boot", "derived")], default=0)
        before = [n for n in before if n > boundary]
        stop = min([n for n in after if marks[n][0] in ("boot", "derived")], default=None)
        files = [n for n in before if marks[n][0] in ("denied", "missing", "loaded")]
        missing = {marks[n][1] for n in before if marks[n][0] == "missing"}
        keys = sorted({r["key"] for r in burst if r["key"]})
        transitions = {r["key"]: [r["from"], r["to"]] for r in burst if "from" in r}
        item = {
            "line": first, "uptime_ms": burst[0]["uptime_ms"], "records": len(burst),
            "other_records": sum(r["key"] is None for r in burst),
            "identity_keys": keys, "critical": sorted(set(keys) & set(CRITICAL)),
            "transitions": transitions,
        }
        if expected:
            item["replaced_system_identity"] = any(
                pair[0]["value"] == expected.get(key) and pair[1]["value"] not in (expected.get(key), "other")
                for key, pair in transitions.items())
        if files:
            kind, label = marks[files[-1]]
            pool = candidates(label, kind, missing)
            item.update({"after": label, "after_line": files[-1], "candidates": pool,
                         "load_complete_line": stop if stop and marks[stop][0] == "derived" else None})
            # Only one init-context file can follow before init derives product properties.
            if len(pool) == 1 and item["load_complete_line"]:
                item["attributed"] = pool[0]
        report["bursts"].append(item)
    if any(b["critical"] for b in report["bursts"]):
        report["status"] = "identity_replaced"
    elif records:
        report["status"] = "override_records"
    return report


def validate_plan(plan, lock):
    """Semantic schema v1 of the versioned A556B partition plan."""
    require = eb.require
    require(type(plan["schema"]) is int and plan["schema"] == 1, "Unknown plan schema")
    require(plan["model"] == boot.MODEL and plan["firmware"] == eb.MODELS[boot.MODEL], "Wrong model or firmware")
    require(plan["release_lock_sha256"] == eb.LOCK_SHA256, "Plan is not bound to the frozen candidate")
    require(plan["status"] == eb.STATUS and plan["flash_approved"] is False and
            plan["hardware"] == "NOT TESTED", "Plan state changed")
    parts = plan["partitions"]
    require(set(parts) == set(boot.PARTS), "Incomplete partition plan")
    require(parts["system"] == parts["vendor"] == "candidate", "Candidate set changed")
    require(all(parts[p] == "stock" for p in parts if p not in ("system", "vendor")),
            "Only system and vendor come from the candidate")
    untouched = set(plan["never_written"])
    require(not untouched & set(parts), "A planned partition is also listed as untouched")
    require({"boot", "init_boot", "vendor_boot", "dtbo", "vbmeta"} <= untouched, "Boot chain must stay untouched")
    require(set(plan["product_acceptance"]) == {"whole_digest", "prefix_digest_within_filesystem"},
            "Unknown product acceptance")
    ident = plan["identity"]
    require(set(ident) == set(SUMMARY) and ident["ro.build.version.incremental"] == lock["donor"],
            "Identity must be the shared system's donor build")
    require(all(ident[k] in TOKENS[k] for k in SUMMARY), "Identity outside known values")
    for part in parts:
        pin = lock["profiles"][boot.MODEL]["vendor"] if part == "vendor" else (
            lock["system"] if part == "system" else lock["profiles"][boot.MODEL]["stock"][part])
        eb.check_pin(pin)
    return plan


def load_plan(path=PLAN):
    # Inside a diagnostic kit the plan sits next to the lock, as eb_release.load reads it.
    archive = getattr(globals().get("__loader__"), "archive", None)
    if archive and path == PLAN:
        with ZipFile(archive) as kit:
            data = kit.read(PLAN.name)
    else:
        data = path.read_bytes()
    return validate_plan(eb.decode(data.replace(b"\r\n", b"\n")), eb.load())


def evaluate(plan, lock, bootcheck=None, panic=None):
    """Decide whether the partitions on one B match the plan. Never a boot claim."""
    model = plan["model"]
    pin = lock["profiles"][model]["stock"]["product"]
    logical = ((bootcheck or {}).get("recovery") or {}).get("logical") or {}
    rows = {}
    for part, source in plan["partitions"].items():
        want = "shared_candidate" if part == "system" else f"{model}_{source}"
        row = logical.get(part)
        if not isinstance(row, dict):
            status = "not_checked"
        elif row.get("status") == "digest_match" and want in row.get("matches", ()):
            status = "verified"
        elif row.get("status") == "digest_match":
            status = "other_variant_or_build"
        elif row.get("status") in ("different_length_unverified", "unknown_content"):
            status = "not_reference"
        else:
            status = "unavailable"
        rows[part] = {"expected": source, "status": status}
        if part == "product" and isinstance(row, dict) and type(row.get("bytes")) is int:
            rows[part]["mapping_bytes"] = row["bytes"]
    product = (panic or {}).get("product") or {}
    row = rows["product"]
    if product.get("status") == "whole_matches":
        row["status"] = "verified"
    elif (product.get("status") == "prefix_only" and product.get("reference_prefix") == "matches"
          and product.get("filesystem_exceeds_reference") is False):
        # EROFS never reads past its superblock extent, so the mounted content is the reference.
        row["status"] = "verified_prefix"
    elif product.get("status") in ("whole_differs", "prefix_only") and row["status"] == "not_checked":
        row["status"] = "not_reference"
    if type(product.get("mapping_bytes")) is int:
        row["mapping_bytes"] = product["mapping_bytes"]
    props = product.get("properties") or {}
    if set(props.get("labels") or ()) & {"global_dzi3", "global_sdk35", "global_sdk36"}:
        # A strings scan cannot locate the file. Only a read property file decides.
        located = props.get("status") == "file_markers"
        row["identity"] = "foreign_global_identity" if located else "foreign_identity_hint"
        if located and row["status"] in ("not_checked", "unavailable"):
            row["status"] = "not_reference"
    if "mapping_bytes" in row:
        row["reference_fits_mapping"] = row["mapping_bytes"] >= pin["bytes"]
    blocked = sorted(p for p, r in rows.items() if r["status"] in ("not_reference", "other_variant_or_build"))
    missing = sorted(p for p, r in rows.items() if r["status"] in ("not_checked", "unavailable"))
    result = {"model": model, "plan_schema": plan["schema"], "flash_approved": False,
              "boot": "NOT TESTED", "partitions": rows}
    if blocked:
        result["status"] = "blocked"
        result["blockers"] = blocked
        if "product" in blocked:
            result["remedy"] = "restore_verified_byi1_product_with_maintainer_approval"
    elif missing:
        result["status"] = "incomplete"
        result["missing"] = missing
    else:
        result["status"] = "coherent_pending_boot_test"
    return result


def read_json(path):
    eb.require(not path.is_symlink() and path.is_file() and 0 < path.stat().st_size <= 1024 * 1024,
               "Report missing, linked or oversize")
    return eb.decode(path.read_bytes())


def read_props(spec):
    label, sep, name = spec.partition("=")
    eb.require(sep and label in LABELS, "Use LABEL=FILE with a known partition label")
    path = Path(name)
    eb.require(not path.is_symlink() and path.is_file() and path.stat().st_size <= 1024 * 1024,
               "Property file missing, linked or oversize")
    return label, path.read_bytes().decode("utf-8", "replace")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    log = sub.add_parser("kmsg", help="Attribute init override records in a private saved kernel log")
    log.add_argument("log", type=Path)
    props = sub.add_parser("props", help="Simulate init over extracted property files")
    props.add_argument("--file", action="append", required=True, metavar="LABEL=FILE",
                       help="Partition label and file, e.g. product=etc/build.prop. Repeat per file.")
    check = sub.add_parser("plan", help="Check BootCheck or PanicCheck reports against the A556B plan")
    check.add_argument("--bootcheck", type=Path)
    check.add_argument("--paniccheck", type=Path)
    args = parser.parse_args(argv)
    plan = load_plan()
    if args.mode == "kmsg":
        result = kernel_log(args.log, plan)
        code = {"identity_replaced": 3, "no_override_records": 0}.get(result["status"], 2)
    elif args.mode == "props":
        files = dict(read_props(spec) for spec in args.file)
        result = identity(files)
        code = 0 if result["status"] == "coherent" else 3
    else:
        if not (args.bootcheck or args.paniccheck):
            parser.error("Give --bootcheck and/or --paniccheck")
        result = evaluate(plan, eb.load(),
                          read_json(args.bootcheck) if args.bootcheck else None,
                          read_json(args.paniccheck) if args.paniccheck else None)
        code = {"coherent_pending_boot_test": 0, "blocked": 3}.get(result["status"], 2)
    result["exit_code"] = code
    print(json.dumps(result, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
