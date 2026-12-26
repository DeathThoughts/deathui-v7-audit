"""Compare a tester's boot, idle and switching samples without exporting raw records."""
import argparse
import json
from pathlib import Path
import re

from eb_release import decode, require
from eb_runtime import PHASES, SAMPLES

IDENTITY = ("model", "firmware", "region", "tester", "system_sha256", "vendor_sha256", "baseline")
STAGES = PHASES[:4]


def measurements(root, report):
    records = {c["capture"]: c for c in report["captures"]}

    def sample(key):
        meta = records.get(key)
        if not meta or meta["incomplete"] or meta["exit_code"] != 0:
            return []
        lines = (root / "evidence" / (key + ".txt")).read_text(encoding="utf-8").splitlines()
        require(len(lines) == meta["retained"] and all(re.fullmatch(SAMPLES[key][1], s) for s in lines),
                "Unexpected evidence in " + key)
        return lines

    def scalar(key, prefix, index=-1):
        rows = [s for s in sample(key) if s.startswith(prefix)]
        if len(rows) != 1:
            return None
        return int(rows[0].split()[index])

    def temperatures(sensor):
        return [float(line.split(",")[0].split("=")[1]) for line in sample("thermal")
                if line.upper().endswith("=" + sensor)]

    events, exits = sample("events"), sample("sdhms")
    uptime = sample("uptime")
    require(len(uptime) == 1, "A valid uptime sample is required to compare phases")
    cpu, load = sample("cpu"), sample("load")
    swap_total = scalar("memory", "SwapTotal:", 1)
    swap_free = scalar("memory", "SwapFree:", 1)
    battery = scalar("battery", "temperature:")
    return dict(phase=report["phase"], uptime_seconds=float(uptime[0]),
                mem_available_kib=scalar("memory", "MemAvailable:", 1),
                swap_used_kib=swap_total - swap_free if None not in (swap_total, swap_free) else None,
                swap_in_pages=scalar("swap", "pswpin "), swap_out_pages=scalar("swap", "pswpout "),
                kernel_oom_kills=scalar("swap", "oom_kill "),
                pressure_some_avg10=next((float(line.split()[1].split("=")[1]) for line in sample("pressure")
                                          if line.startswith("some ")), None),
                load=[float(x) for x in load[0].split()] if load else None,
                systemui_frames=scalar("frames", "Total frames rendered:"),
                systemui_janky=scalar("frames", "Janky frames:"),
                systemui_p95_ms=next((int(line.split()[-1][:-2]) for line in sample("frames")
                                      if line.startswith("95th percentile:")), None),
                skin_c=temperatures("SKIN") or None, battery_c=battery/10 if battery is not None else None,
                sdhms_exit_records=sum(s.startswith("reason=") for s in exits) if exits else None,
                lmk_log_mentions=sum(s in ("lmkd", "lowmemorykiller") for s in events) if events else None,
                cpu_ticks=[int(v) for v in cpu[0].split()[1:9]] if cpu else [])


def compare(roots):
    reports = [decode((root / "summary.json").read_bytes()) for root in roots]
    require([x["phase"] for x in reports] == list(STAGES), "Expected boot, idle5, idle15, switch")
    require(all(x["mode"] == "auto" and x["exit_code"] != 2 for x in reports), "Incomplete session")
    require(all(x[key] == reports[0][key] for key in IDENTITY for x in reports), "Mixed devices or images")
    rows = [measurements(root, r) for root, r in zip(roots, reports)]
    for before, after in zip(rows, rows[1:]):
        seconds = after["uptime_seconds"] - before["uptime_seconds"]
        require(seconds > 0, "Uptime reset or samples out of order")
        interval = {"seconds": round(seconds, 2), "cpu_busy_percent": None}
        for k in ("swap_in_pages", "swap_out_pages", "kernel_oom_kills", "systemui_frames", "systemui_janky"):
            interval[k] = after[k] - before[k] if (None not in (before[k], after[k]) and after[k] >= before[k]) else None
        a, b = before["cpu_ticks"], after["cpu_ticks"]
        if len(a) == len(b) == 8:
            diff = [y - x for x, y in zip(a, b)]
            total = sum(diff)
            if min(diff) >= 0 and total:
                interval["cpu_busy_percent"] = round(100 * (total - diff[3] - diff[4]) / total, 1)
        after["since_previous"] = interval
    for row in rows:
        del row["cpu_ticks"]
    return {"observations": rows, "flash_approved": False,
            "limits": "Check recorded uptime and workload. Null means unavailable or counter reset. "
                      "Log mentions are not kill counts. Frame percentiles are cumulative."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sessions", type=Path, nargs=4, metavar="SESSION",
                        help="Report directories in boot, idle5, idle15, switch order")
    try:
        print(json.dumps(compare(parser.parse_args().sessions), indent=2, allow_nan=False))
    except (ValueError, KeyError, OSError) as exc:
        raise SystemExit("Cannot compare samples: " + str(exc)) from None
