"""Separate the panic headline, trace and earlier display events on an A556B."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
import shlex
from tempfile import NamedTemporaryFile

import eb_android_evidence
import eb_boot_check as boot
import eb_release as eb
from eb_runtime import adb

# Shared by the pinned B and E stock vendor_boot DLKM ramdisk inventories.
# A file visible in OrangeFox does not establish which driver Android loaded.
MODULES = {
    "exynos-drm": "06f7059d829ccfc561838ff86390f283989e98a2edf2d61cb2cff9ec265b7d74",
    "mcd-panel": "3bb849308ac075cb4f008d9e0ebb01b19636317ed08c899a211b04eeb9aa4247",
    "mcd-panel-ana6710_a55x": "11f8aa58d14592e2f9c372c9d41c18efc9b883c22c405d2bf8b5ef202dcc217c",
    "mcd-panel-s6e3fc5_a55x": "6f365ed46e288138fab243fb0a07fb5493064bd0e96fba3bc98e39cd89d0f395",
    "sgpu": "0810532f3a202ec643baf6ea871a6d86ab3c7927718c892c6aa10555892d54cc",
}
OBSERVED_PRODUCT = 2043125760
# These patterns run on lowercase text in Python or POSIX sed. Only fixed
# labels and line positions leave the device. No addresses or free text.
PANIC = "kernel panic - not syncing"
REASONS = {
    "hard_reset_hook": "hard reset hook",
    "underrun": "underrun",
    "display": "decon|dpu|exynos.drm|dsim|mipi|panel|vblank",
    "gpu": "sgpu|amdgpu|gpu hang",
    "memory_fault": "sysmmu|iommu|smmu|translation fault",
    "watchdog": "watchdog|lockup|lock up|wdt expired|hung.task|softlockup",
    "power": "thermal shutdown|over.temperature|brownout|uvlo",
    "secure_world": "teegris|trustzone|tz panic|secure world",
    "integrity": "verity|kdp violation|rkp violation",
    "init_exit": "attempted to kill init|no working init|requested init",
    "manual_or_debug": "crash key|crashkey|sysrq|user fault|user crash|forced upload",
    "interrupt": "fatal exception in interrupt|fatal interrupt",
    "exception": "fatal exception|kernel bug|oops|null pointer|kernel paging request",
    "warning": "panic_on_warn|panic on warn",
    "storage": "vfs:|unable to mount root|dm-verity|erofs|f2fs|ufs error",
    "out_of_memory": "out of memory|oom-killer",
    "userspace": "userspace|user space|system.server",
    "subsystem": "subsystem restart|modem crash|cp crash|itmon",
}
FRAMES = (
    "decon_atomic_begin", "decon_wait_framestart", "decon_set_trigger", "decon_irq_handler",
    "decon_trigger_recovery", "decon_reg_wait_update_done_timeout", "dpu_sysmmu_fault_handler",
    "exynos_drm_report_dpu_fault", "exynos_atomic_wait_for_vblanks", "dsim_irq_handler",
    "dsim_print_underrun_info", "dsim_debug_continuous_underrun", "dsim_wait_for_cmd_fifo_empty",
    "panel_sleep_out", "panel_probe", "panel_reprobe", "panel_bl_set_brightness",
    "disp_det_handler", "err_fg_handler", "dbg_snapshot_expire_watchdog", "panic", "die",
    "do_exit", "kernel_restart", "watchdog_timer_fn", "sysrq_handle_crash",
)
RESET_SIGNALS = {
    "hard_reset_tail": "- not syncing: hard reset hook",
    "reset_callback": "hard_reset.hook_callback[+]0x|sec_hard_reset_hook[]]",
    "reset_delay": "wait until warm or manual reset is triggered",
    "bootchecker_loop": "infinite reset happened",
    "bootchecker_request": "got shutdown_command .*reboot,rescueparty_by_bootchecker r2",
    "bootchecker_reboot": "sec_reboot .*rescueparty_by_bootchecker r2",
    "bootchecker_history": "(save_prev_offreason|persist[.]sys[.]boot[.]).*rescueparty_by_bootchecker r2",
}
IDENTITY_SIGNALS = {
    # Do not classify an old fingerprint, bootloader line or standalone SDK as an override.
    "donor_to_dzi3": "s741bxxs3azk1' with new value 'a556bxxsidzi3'",
    "sdk_37_to_36": "sdk.{0,6}'37'.{0,12}new value '36'",
}
EVENTS = {
    **RESET_SIGNALS,
    **IDENTITY_SIGNALS,
    "boot_boundary": r"booting linux on physical cpu|linux version [0-9]+[.]",
    "recovery": "first stage mount skipped .recovery mode.|starting orangefox recovery",
    "android": "init: starting service .zygote|boot_progress_start:",
    "trace": "call trace:|call stack:",
    "oops": "kernel bug at|internal error: oops|unable to handle kernel|fatal exception in interrupt",
    "init_failure": "init: .*critical process|init: .*fatalreboot|attempted to kill init",
    "watchdog": "watchdog: bug|watchdog bite|hard lockup|soft lockup",
    "storage_error": "unable to mount root|erofs: .*corrupt|dm-verity.*corrupt|ufshcd.*fatal",
    "memory_fault": "(sysmmu|iommu|smmu|itmon).*(fault|error|timeout)",
    "gpu_error": "(sgpu|amdgpu).*(fault|timeout|timed out|reset|hang)",
    "display_timeout": "(decon|exynos-drm|drm|dpu|panel-drv|dsim|crtc).*(timeout|timed out)",
    "display_enable_failed": "(drm|dpu|panel-drv|decon|dsim).*failed to enable",
    "decon_update": "decon update timeout|decon_timeout",
    "frame_start": "framestart timeout|framestart_timeout",
    "vblank": "vblank wait timed out|vblank_timeout",
    "fence": "fence waiting timeout|timeout_plane_in_fence",
    "underrun": "(decon|drm|dpu|dsim).*underrun",
    "panel_recovery_failed": "(panel|disp_det|err_fg).*recovery failed",
    "panel_ana6710": "ana6710",
    "panel_s6e3fc5": "s6e3fc5",
    "restart_or_poweroff": "reboot: restarting system|init: .*sys[.]powerctl=|reboot: power down",
}
PATTERNS = {**EVENTS, "panic_header": PANIC}
PATTERNS.update({"reason_" + name: PANIC + ":.*(" + expr + ")" for name, expr in REASONS.items()})
PATTERNS.update({"frame_" + name: "(^|[^a-z0-9_])" + name + "([.][a-z0-9_.]+)?[+]0x"
                 for name in FRAMES})
COMPILED = {k: re.compile(v) for k, v in PATTERNS.items()}
UPTIME = re.compile(r"\[ *([0-9]{1,6})[.]([0-9]{3,9})\]")


def summarize(events, times, partial=False):
    """Retain bounded windows per headline. An end banner is not another panic."""
    keys = sorted(events)
    ends = [n for n in keys if "panic_end" in events[n]]
    for n in ends:
        events[n].discard("panic_header")
    # A retained buffer may contain multiple boots and damaged printk prefixes.
    # Accept a torn reset headline only alongside the matching callback.
    recovered = []
    for n in keys:
        if "hard_reset_tail" not in events[n] or {"panic_header", "panic_end"} & events[n]:
            continue
        for i in range(n + 1, n + 33):
            future = events.get(i, ())
            if {"boot_boundary", "panic_header", "panic_end", "hard_reset_tail"} & set(future):
                break
            if "reset_callback" in future:
                events[n].update(("panic_header", "reason_hard_reset_hook"))
                recovered.append(n)
                break
    heads = [n for n in keys if "panic_header" in events[n]]

    def reasons(n):
        return sorted(k[7:] for k in events[n] if k.startswith("reason_"))

    report = {"status": "partial" if partial else "headlines" if heads else "no_headline",
              "headlines": len(heads), "end_banners": len(ends),
              "incidents": []}
    report["recovered_prefix_lines"] = recovered[-3:]
    if recovered:
        report["status"] = "partial"
    # Preserve direct requests and prior-reason strings separately. A line in
    # a ring buffer is a file position, never a global chronology across boots.
    report["reset_evidence"] = {
        label: [{"line": n, "uptime_ms": times.get(n)} for n in keys if label in events[n]][-8:]
        for label in RESET_SIGNALS if any(label in events[n] for n in keys)
    }
    report["identity_evidence"] = {
        label: [n for n in keys if label in events[n]][-8:]
        for label in IDENTITY_SIGNALS if any(label in events[n] for n in keys)
    }
    if not heads and ends:
        report["footer_only"] = {"line": ends[-1], "reason_matches": reasons(ends[-1])}
    for n in heads[-3:]:
        left = max([n - 2000] + [i for i in keys if i < n and
                   {"boot_boundary", "panic_header", "panic_end", "reset_delay", "bootchecker_request"} & events[i]])
        right = min([n + 401] + [i for i in keys if i > n and
                    {"boot_boundary", "panic_header", "reset_delay", "bootchecker_request"} & events[i]])
        before = [i for i in keys if left < i < n]
        after = [i for i in keys if n < i < right]
        def row(i):
            data = {"line": i, "markers": sorted(events[i])}
            if i in times and n in times:
                data["delta_ms"] = times[i] - times[n]
            return data
        report["incidents"].append({
            "line": n, "uptime_ms": times.get(n),
            "reason_matches": reasons(n),
            "before": [row(i) for i in before[-50:]], "after": [row(i) for i in after[:60]],
            "window_clipped": len(before) > 50 or len(after) > 60,
        })
    return report


def local_record(path):
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= boot.LIMIT:
        return {"status": "missing_empty_or_oversize"}
    events, times, partial = defaultdict(set), {}, False
    with path.open("rb") as stream:
        for n, raw in enumerate(stream, 1):
            if len(events) >= 20000:
                partial = True
                break
            if len(raw) > 16384:
                partial = True
            # Also handle redirected text created by Windows PowerShell.
            line = raw[:16384].replace(b"\x00", b"").decode("ascii", "replace").lower()
            if "end " + PANIC in line:
                events[n].add("panic_end")
            for label, pattern in COMPILED.items():
                if pattern.search(line):
                    events[n].add(label)
            # A damaged newline can join timestamped records. Never attach
            # a later timestamp to a marker from an earlier record.
            if n in events:
                first = min((m.start() for k in events[n] if k in COMPILED
                             and (m := COMPILED[k].search(line))), default=len(line))
                stamps = UPTIME.findall(line[:first])
                if stamps:
                    seconds, fraction = stamps[-1]
                    times[n] = int(seconds) * 1000 + int(fraction[:3])
    return summarize(events, times, partial)


def filter_command(keys):
    # Numbered, fixed tokens only. Keep separate evidence for an end banner in a truncated log.
    rules = ["-e '/end " + PANIC + "/{=;h;s/.*/panic_end/p;g;}'"]
    for label in keys:
        rules.append("-e " + shlex.quote("/" + PATTERNS[label] + "/{=;h;s/.*/" + label + "/p;g;}"))
    return (boot.GUARD + 'test -r /proc/last_kmsg || exit 42; set -o pipefail; '
            "LC_ALL=C tr 'A-Z' 'a-z' < /proc/last_kmsg | LC_ALL=C sed -n -E " + " ".join(rules))


def phone_record():
    # Stay below older recovery shell command limits and check for changed headlines.
    events = defaultdict(set)
    baseline = None
    groups = list(PATTERNS)
    for start in range(0, len(groups), 18):
        keys = set(groups[start:start+18]) | {"panic_header", "hard_reset_tail", "bootchecker_request"}
        rc, raw = adb("shell", filter_command(sorted(keys)), timeout=45)
        lines = raw.decode("ascii", "replace").splitlines()
        if rc or len(lines) % 2 or len(lines) > 40000:
            return {"status": "unavailable_or_partial", "exit_code": rc}
        heads = set()
        for number, label in zip(lines[::2], lines[1::2]):
            if not re.fullmatch("[1-9][0-9]{0,7}", number) or label not in keys | {"panic_end"}:
                return {"status": "unexpected_output"}
            if label in ("panic_header", "panic_end", "hard_reset_tail", "bootchecker_request"):
                heads.add((number, label))
            events[int(number)].add(label)
        if baseline is not None and baseline != heads:
            return {"status": "record_changed"}
        baseline = heads
    return summarize(events, {})


def product_command(pin):
    length = pin["bytes"]
    # Read three EROFS superblock fields and hash only the reference-sized prefix.
    return (boot.mapped_block("product") +
            f'case "$size" in {length}|{OBSERVED_PRODUCT}) ;; *) exit 48;; esac; '
            'set -o pipefail; '
            'od -An -tx1 -j1024 -N4 "$dev" || exit 49; '
            'od -An -tx1 -j1036 -N1 "$dev" || exit 49; '
            'od -An -tx1 -j1060 -N4 "$dev" || exit 49; '
            f'head -c {length} "$dev" | sha256sum || exit 50')


def product(pin):
    rc, raw = adb("shell", product_command(pin), timeout=180)
    if rc:
        return {"status": "unavailable", "exit_code": rc}
    fields = raw.decode("ascii", "replace").split()
    if len(fields) == 12 and fields[-1] in ("-", "*-"):
        fields.pop()
    if (len(fields) != 11 or fields[0] not in (str(pin["bytes"]), str(OBSERVED_PRODUCT))
            or any(not re.fullmatch("[0-9a-f]{2}", x) for x in fields[1:10])
            or not re.fullmatch("[0-9a-f]{64}", fields[10])):
        return {"status": "unexpected_output"}
    size = int(fields[0])
    data = bytes.fromhex("".join(fields[1:10]))
    prefix = "matches" if fields[10] == pin["sha256"] else "differs"
    report = {"mapping_bytes": size, "checked_bytes": pin["bytes"], "reference_prefix": prefix,
              "status": "prefix_only" if size > pin["bytes"] else "whole_" + prefix}
    if data[:4] == b"\xe2\xe1\xf5\xe0" and 9 <= data[4] <= 16:
        extent = int.from_bytes(data[5:], "little") << data[4]
        if 1024 < extent <= size:
            report["erofs_bytes"] = extent
            report["filesystem_exceeds_reference"] = extent > pin["bytes"]
    return report


# ro.product.build.* is scoped. Only the distinct ro.build.* entries could
# directly replace the system-wide values seen in the retained init records.
PROP_LABELS = {
    f"{scope}_{label}": f"^ro[.]{part}build[.]version[.]{prop}={value}$"
    for scope, part in (("global", ""), ("product", "product[.]"))
    for prop, label, value in (
        ("incremental", "dzi3", "A556BXXSIDZI3"), ("incremental", "byi1", "A556BXXSABYI1"),
        ("incremental", "donor", "S741BXXS3AZK1"), ("sdk", "sdk35", "35"),
        ("sdk", "sdk36", "36"), ("sdk", "sdk37", "37"))
}


def property_command(size):
    """Filter on the device. Accept a mounted file only on the selected EROFS device."""
    if type(size) is not int or size <= 0:
        raise ValueError("Invalid device size")
    filters = " ".join(f"-e '/{pattern}/s/.*/{label}/p'" for label, pattern in PROP_LABELS.items())
    return (boot.mapped_block("product") +
            f'[ "$size" = {size} ] || exit 48; set -o pipefail; '
            'number=$(cat "/sys/class/block/dm-$id/dev") || exit 53; '
            'mounted=0; while read -r mid parent num root point flags tail; do '
            'if [ "$point" = /product ]; then mounted=0; '
            'case "$num $root $flags $tail" in "$number / ro,"*" - erofs "*) mounted=1;; esac; fi; '
            'done < /proc/self/mountinfo; '
            'f=/product/etc/build.prop; '
            'if [ "$mounted" = 1 ] && [ -f "$f" ] && [ -r "$f" ] && [ "$(readlink -f "$f")" = "$f" ]; then '
            'echo mounted_file; cat "$f"; '
            'elif [ -n "$(command -v dump.erofs)" ]; then echo erofs_file; '
            'dump.erofs --cat --path=/etc/build.prop "$dev"; '
            'else echo unlocated_strings; LC_ALL=C strings "$dev"; fi | '
            "LC_ALL=C sed -n -E -e '1{/^(mounted_file|erofs_file|unlocated_strings)$/p;d;}' "
            + filters + " || exit 54")


def product_identity(pin):
    report = product(pin)
    if "erofs_bytes" not in report:
        report["properties"] = {"status": "unconfirmed_erofs"}
        return report
    size = report["mapping_bytes"]
    rc, raw = adb("shell", property_command(size), timeout=240)
    tokens = raw.decode("ascii", "replace").splitlines()
    if rc:
        fields = {"status": "unavailable", "exit_code": rc}
    elif (len(tokens) < 2 or tokens[0] != str(size) or
          tokens[1] not in ("mounted_file", "erofs_file", "unlocated_strings") or
          any(k not in PROP_LABELS for k in tokens[2:])):
        fields = {"status": "unexpected_output"}
    else:
        fields = {"source": tokens[1], "labels": sorted(set(tokens[2:])),
                  "status": "no_markers" if len(tokens) == 2 else
                  "hints_only" if tokens[1] == "unlocated_strings" else "file_markers"}
    report["properties"] = fields
    return report


def modules():
    command = (boot.GUARD + 'for m in ' + " ".join(MODULES) + '; do '
               'f="/lib/modules/$m.ko"; if [ -f "$f" ] && [ ! -L "$f" ]; then '
               'sha256sum < "$f" || exit 51; else echo absent; fi; done')
    rc, raw = adb("shell", command)
    lines = raw.decode("ascii", "replace").splitlines()
    if rc or len(lines) != len(MODULES):
        return {"status": "unavailable", "exit_code": rc}
    rows = {}
    for name, line in zip(MODULES, lines):
        if line == "absent":
            rows[name] = "unavailable"
        elif re.fullmatch(r"[0-9a-f]{64}(?: +[*]?-)?", line):
            rows[name] = "matches" if line[:64] == MODULES[name] else "differs"
        else:
            return {"status": "unexpected_output"}
    return {"status": "recovery_files_only", "files": rows}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", type=Path, help="Existing private last_kmsg file (default last_kmsg.txt)")
    parser.add_argument("--adb", action="store_true", help="Also check one authorized BYI1 phone already in OrangeFox")
    parser.add_argument("--android-evidence", action="store_true",
                        help="Filter existing system_server reports and rescue history on authorized BYI1 OrangeFox")
    parser.add_argument("--product", action="store_true",
                        help="Check the BYI1 product prefix and selected build markers in authorized OrangeFox")
    args = parser.parse_args(argv)
    if (args.android_evidence or args.product) and (args.log or args.adb):
        parser.error("Product and Android evidence checks run separately from panic analysis")
    manifest = eb.load()
    result = {"reference": manifest["commit"], "scope": boot.MODEL, "flash_approved": False}
    incomplete = False
    if args.product:
        result["source"] = "product_and_android" if args.android_evidence else "product"
        rc, state = adb("get-state")
        if rc or state.strip() not in (b"device", b"recovery"):
            result["product"] = {"status": "no_single_device"}
        else:
            result["product"] = product_identity(manifest["profiles"][boot.MODEL]["stock"]["product"])
        p = result["product"]
        print("Product", p["status"], p.get("properties", {}).get("status", "unavailable"))
        incomplete = p["status"] != "whole_matches" or p["properties"]["status"] != "file_markers"
    if args.android_evidence:
        result.setdefault("source", "android_evidence")
        result["android"] = eb_android_evidence.inspect()
        rows = result["android"].get("sources", {})
        incomplete |= (not any(row["status"] == "markers_only" for row in rows.values()) or
                      any(row["status"] in ("incomplete", "unexpected_output") for row in rows.values()))
        print("Android evidence", result["android"]["status"])
    if args.android_evidence or args.product:
        return save_report(result, incomplete)
    path = args.log or Path("last_kmsg.txt")
    try:
        trace = local_record(path)
    except OSError:
        trace = {"status": "read_error"}
    result["source"] = "local"
    if args.adb:
        rc, state = adb("get-state")
        if rc or state.strip() not in (b"device", b"recovery"):
            result["adb"] = "no_single_device"
        else:
            rc, ready = adb("shell", boot.GUARD + "echo ready")
            if rc or ready.strip() != b"ready":
                result["adb"] = "recovery_unconfirmed"
            else:
                result["adb"] = "orangefox_byi1"
                if not args.log and trace["status"] == "missing_empty_or_oversize":
                    trace = phone_record()
                    result["source"] = "filtered_last_kmsg"
                result["recovery_modules"] = modules()
                result["product"] = product(manifest["profiles"][boot.MODEL]["stock"]["product"])
    result["trace"] = trace
    incomplete = trace["status"] != "headlines"
    if args.adb:
        module_rows = result.get("recovery_modules", {}).get("files", {})
        incomplete |= (len(module_rows) != len(MODULES) or set(module_rows.values()) != {"matches"}
                       or result.get("product", {}).get("status") != "whole_matches")
    print("Trace", trace["status"], "Headlines", trace.get("headlines", 0))
    return save_report(result, incomplete)


def save_report(result, incomplete):
    result["exit_code"] = 2 if incomplete else 0
    with NamedTemporaryFile(mode="w", dir=".", prefix="PanicCheck-", suffix=".json",
                            encoding="utf-8", delete=False) as dest:
        json.dump(result, dest, indent=2)
        dest.write("\n")
    print("Review privately before sharing", Path(dest.name).name)
    if incomplete:
        print("Some checks remain incomplete. The report is still useful.")
    return result["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
