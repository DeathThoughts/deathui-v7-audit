"""Read-only A556B BYI1 incident triage. No boot verdict or installation approval."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

import eb_release as eb
from eb_runtime import adb

MODEL = "SM-A556B"
PARTS = ("vendor", "system", "product", "vendor_dlkm", "system_dlkm", "odm")
# Same expressions for Python and recovery sed. Keep these ASCII POSIX EREs.
# Match events, never echo incoming lines, device names, filenames or credentials.
RULES = {
    "recovery_session": r"Starting OrangeFox Recovery|First stage mount skipped \(recovery mode\)|comm=\"recovery\".*scontext=u:r:recovery:",
    "byi1_bootloader": r"ro[.]boot[.]bootloader=A556BXXSABYI1$",
    "byi1_recovery_tee": r"stock_tee: using TEE from /vendor/tee_compat/A556BXXSABYI1 ",
    "keymint_initialized": r"SKeymint initialization is completed",
    "metadata_opened": r"Successfully decrypted metadata encrypted data partition",
    "data_mounted": r"target=/data,type=f2fs\)=0: Success",
    "de_installed": r"Installed de key for user 0([^0-9]|$)",
    "ce_unavailable": r"Failed to find working ce key for user 0([^0-9]|$)",
    "secdis_unavailable": r"Failed to get secdis data",
    "user_unlock_failed": r"Failed to decrypt user 0([^0-9]|$)",
    "block_open_error": r"/dev/block/dm-[0-9]+: Can.t open blockdev",
    "zygote_started": r"init: starting service .zygote(64|_secondary)?.[.][.][.]",
    "boot_completed_marker": r"sys[.]boot_completed=1([^0-9]|$)|boot_progress_enable_screen:",
    "kernel_panic": r"Kernel panic - not syncing",
    "kernel_oops": r"Internal error: Oops|Unable to handle kernel (paging request|NULL pointer)",
    "watchdog_reset": r"watchdog: BUG: (hard|soft) lockup|WATCHDOG KILLING SYSTEM PROCESS|[Ww]atchdog bite",
    "init_fatal": r"init: (InitFatalReboot|[Cc]ritical process|[Rr]ebooting into|Received signal [0-9]+)",
    "service_restart_limit": r"init: .*exited [0-9]+ times (in|before)",
    "first_stage_failure": r"Failed to mount required partitions|Failed to (mount|create) logical partition|Failed to do first stage mount",
    "data_mount_failure": r"([Ff]ailed to mount|[Uu]nable to mount|mount failed).{0,64}/(data|metadata)([^a-zA-Z0-9_]|$)",
    "vold_failure": r"vold *: .*([Ff]ailed to|[Cc]annot|[Ee]rror).*(fscrypt|/data|metadata|user 0)",
    "vintf_incompatible": r"VINTF.*[Ii]ncompatible|incompatible VINTF|VintfObject.*INCOMPATIBLE",
    "system_server_fatal": r"FATAL EXCEPTION IN SYSTEM PROCESS|FATAL EXCEPTION.*system_server",
    "native_fatal": r"Fatal signal (6|7|11) |Abort message:",
    "linker_failure": r"CANNOT LINK EXECUTABLE|dlopen failed: cannot locate symbol",
    "erofs_error": r"EROFS-fs error|erofs: .*([Cc]orrupt|invalid magic|failed to read)",
    "display_error": r"(decon|exynos-drm|drm|dpu|panel-drv).*(timed out|[Tt]imeout|[Uu]nderrun|[Ff]ailed to enable)",
    "reboot_request": r"reboot: Restarting system|init: .*sys[.]powerctl=|reboot: Power down",
}
EVENT = re.compile("|".join(f"(?P<{key}>{expr})" for key, expr in RULES.items()))
SAVED = re.compile(r"(console|dmesg|pmsg)-ramoops(-[0-9]+)?|last_kmsg|last_kmsg[.]txt")
CURRENT = re.compile(r"(recovery|logcat|dmesg)( \([0-9]+\))?[.](?:log|txt)")
LIMIT = 32 * 1024 * 1024


def scan_logs(folder):
    """Keep only first marker positions and coarse source types. No raw text."""
    reports = []
    for path in sorted(folder.iterdir()):
        saved = SAVED.fullmatch(path.name)
        current = CURRENT.fullmatch(path.name)
        if not (saved or current) or path.is_symlink() or not path.is_file():
            continue
        source = (saved[1] or "last_kmsg") if saved else current[1]
        item = {"source": source, "archive_candidate": bool(saved), "first_line": {}}
        reports.append(item)
        try:
            if not 0 < path.stat().st_size <= LIMIT:
                item["status"] = "empty_or_oversize"
                continue
            with path.open("rb") as stream:
                for n, line in enumerate(stream, 1):
                    for hit in EVENT.finditer(line[:16384].decode("ascii", "replace").rstrip("\r\n")):
                        item["first_line"].setdefault(hit.lastgroup, n)
                    if len(line) > 16384:
                        item["partial"] = True
            item["status"] = "markers_only" if item["first_line"] else "no_markers"
        except OSError:
            item["status"] = "read_error"
    return reports


# Verify recovery and bootloader on each shell call. Do not act on a device swap.
GUARD = ('[ "$(getprop ro.orangefox.boot)" = 1 ] && '
         '[ "$(getprop ro.twrp.fastbootd)" = 0 ] && '
         '[ "$(getprop ro.boot.bootloader)" = A556BXXSABYI1 ] || exit 41; ')


def previous_command():
    # Only constant labels cross ADB, including for legacy last_kmsg.
    rules = " ".join("-e '/" + expr.replace("/", r"\/") + "/s/.*/" + key + "/p'"
                     for key, expr in RULES.items())
    return (GUARD + 'for f in /sys/fs/pstore/console-ramoops* /sys/fs/pstore/dmesg-ramoops* '
            '/sys/fs/pstore/pmsg-ramoops* /proc/last_kmsg; do '
            '[ -f "$f" ] && [ -r "$f" ] || continue; '
            'case "$f" in *.enc.z|*.gz) echo compressed; continue;; '
            '*console-*) echo start_console;; *dmesg-*) echo start_dmesg;; '
            '*pmsg-*) echo start_pmsg;; *) echo start_last_kmsg;; esac; '
            'LC_ALL=C sed -n -E ' + rules + ' "$f" || exit 42; done; exit 0')


def previous():
    rc, raw = adb("shell", previous_command())
    records = []
    for token in raw.decode("ascii", "replace").splitlines():
        if token in ("start_console", "start_dmesg", "start_pmsg", "start_last_kmsg", "compressed"):
            records.append({"source": token.removeprefix("start_"), "markers": []})
        elif token in RULES and records and records[-1]["source"] != "compressed":
            if token not in records[-1]["markers"]:
                records[-1]["markers"].append(token)
        else:
            return {"status": "unexpected_output"}
    if rc:
        status = "partial_or_failed"
    elif not records:
        status = "unavailable"
    elif all(row["markers"] for row in records):
        status = "markers_only"
    else:
        status = "incomplete_or_no_markers"
    return {"status": status, "exit_code": rc, "records": records}


def mapped_block(part):
    """Resolve a named, active logical device only. Never assume a dm number."""
    eb.require(part in PARTS, "Unknown partition")
    return (GUARD + 'slot=$(getprop ro.boot.slot_suffix); '
            'case "$slot" in _a|_b) ;; *) exit 43;; esac; '
            f'dev=$(readlink -f /dev/block/by-name/{part}) || exit 44; '
            'case "$dev" in /dev/block/dm-[0-9]*) ;; *) exit 44;; esac; '
            'id=${dev#/dev/block/dm-}; case "$id" in *[!0-9]*) exit 44;; esac; '
            '[ -b "$dev" ] || exit 44; '
            'name=$(cat "/sys/class/block/dm-$id/dm/name") || exit 44; '
            f'case "$name" in {part}|{part}"$slot") ;; *) exit 45;; esac; '
            'size=$(blockdev --getsize64 "$dev") || exit 46; echo "$size"; ')


def block_command(part, pins):
    # Exact length only. A larger allocation can include padding. Never infer
    # corruption or hash an arbitrary length just because a symlink exists.
    sizes = "|".join(str(pin["bytes"]) for pin in pins.values())
    return (mapped_block(part) +
            f'case "$size" in {sizes}) sha256sum < "$dev" || exit 47;; esac')


def inspect_block(part, manifest):
    pins = {}
    for model, profile in manifest["profiles"].items():
        if part == "system":
            pins["shared_candidate"] = manifest["system"]
        elif part == "vendor":
            pins[model + "_candidate"] = profile["vendor"]
        else:
            pins[model + "_stock"] = profile["stock"][part]
    rc, data = adb("shell", block_command(part, pins), timeout=180)
    if rc:
        return {"status": "unavailable", "exit_code": rc}
    lines = data.decode("ascii", "replace").splitlines()
    if not lines or not re.fullmatch(r"[1-9][0-9]{0,10}", lines[0]):
        return {"status": "unexpected_output"}
    size = int(lines[0])
    expected = {key: pin["sha256"] for key, pin in pins.items() if pin["bytes"] == size}
    if not expected and len(lines) == 1:
        return {"status": "different_length_unverified", "bytes": size}
    if len(lines) != 2 or not re.fullmatch(r"[0-9a-f]{64}(?: +[*]?-)?", lines[1]):
        return {"status": "unexpected_output"}
    hashes = [key for key, digest in expected.items() if lines[1][:64] == digest]
    if not hashes:
        return {"status": "unknown_content", "bytes": size}
    return {"status": "digest_match", "matches": hashes, "sha256": lines[1][:64], "bytes": size}


def inspect_recovery(manifest):
    rc, state = adb("get-state")
    if rc or state.strip() not in (b"device", b"recovery"):
        return {"status": "no_single_authorized_device", "exit_code": rc}
    rc, output = adb("shell", GUARD + "echo ready")
    if rc or output.strip() != b"ready":
        return {"status": "recovery_or_firmware_unconfirmed", "exit_code": rc}
    result = {"status": "orangefox_byi1", "previous_candidates": previous(), "logical": {}}
    if result["previous_candidates"].get("exit_code") in (41, 124, 126, 127):
        return result
    for part in PARTS:
        row = inspect_block(part, manifest)
        result["logical"][part] = row
        if row.get("exit_code") in (41, 124, 126, 127):
            break
    return result


def original_files(folder, manifest):
    result = {}
    for key, pin in (("system", manifest["system"]), ("vendor", manifest["profiles"][MODEL]["vendor"])):
        try:
            eb.check_file(folder / pin["file"], pin, erofs=True)
            result[key] = {"status": "digest_match", "sha256": pin["sha256"]}
        except (ValueError, OSError):
            result[key] = {"status": "missing_or_different"}
    return result


def recovery_incomplete(session):
    previous_data = session.get("previous_candidates", {})
    if previous_data.get("status") != "markers_only":
        return True
    logical = session.get("logical", {})
    return any(part not in logical or logical[part]["status"] != "digest_match" or
               not any(key.startswith((MODEL, "shared_")) for key in logical[part]["matches"])
               for part in PARTS)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adb", action="store_true", help="One authorized A556B already in OrangeFox on BYI1")
    parser.add_argument("--logs", type=Path, help="Private folder with saved pstore files or recovery logs")
    parser.add_argument("--images", type=Path, help="Original extracted system and B vendor on this PC")
    args = parser.parse_args(argv)
    if not (args.adb or args.logs or args.images):
        parser.error("Specify --adb, --logs DIR or --images DIR")
    manifest = eb.load()
    now = datetime.now(timezone.utc)
    result = {"reference": manifest["commit"], "scope": MODEL, "collected_utc": now.isoformat(),
              "boot": "NOT TESTED", "flash_approved": False}
    if args.adb:
        print("Checking existing OrangeFox session. Reading hashes can take several minutes.", flush=True)
        result["recovery"] = inspect_recovery(manifest)
    if args.logs:
        try:
            result["local_logs"] = scan_logs(args.logs)
        except OSError:
            result["local_logs"] = []
    if args.images:
        result["host_files"] = original_files(args.images, manifest)
    incomplete = args.adb and recovery_incomplete(result["recovery"])
    if args.logs:
        incomplete |= not result["local_logs"] or any(
            row["status"] != "markers_only" or row.get("partial") for row in result["local_logs"])
    if args.images:
        incomplete |= any(row["status"] != "digest_match" for row in result["host_files"].values())
    if args.adb:
        print("Recovery", result["recovery"]["status"])
        print("Previous records", result["recovery"].get("previous_candidates", {}).get("status", "unavailable"))
        for part, row in result["recovery"].get("logical", {}).items():
            print(part, row["status"], *row.get("matches", ()))
    result["exit_code"] = 2 if incomplete else 0
    # Multiple launches can share a Windows clock tick. Create each private file exclusively.
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=".", delete=False,
                            prefix=now.strftime("BootCheck-%Y%m%d-%H%M%S-"), suffix=".json") as stream:
        dest = Path(stream.name).name
        json.dump(result, stream, indent=2)
        stream.write("\n")
    print("Partial or unexpected evidence." if incomplete else "Evidence collected.",
          "No boot verdict. Review privately before sharing", dest)
    return result["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
