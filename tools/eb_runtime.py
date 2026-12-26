"""Collect narrowly scoped, read-only evidence with an authorized ADB connection."""
import argparse
import collections
import csv
import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import eb_release

STATUSES = ("PASS", "FAIL", "WARNING", "NOT TESTED")
PHASES = ("boot", "idle5", "idle15", "switch", "functional")
MANUAL = {
    "boot": "Confirm a complete boot to usable UI. Stop for loops or data loss.",
    "reboot": "Confirm a routine authorized reboot returned to usable UI.",
    "a2dp": "Play a non-private local track on a paired headset. Verify audible playback, volume and resume.",
    "bt_reconnect": "Reconnect the headset and confirm audible media resumes.",
    "bt_fallback": "Check audible playback on a second supported codec if naturally available.",
    "bt_call": "Check headset call audio both ways with a consenting contact if permitted.",
    "speaker_mic": "Play back a short non-private microphone recording through the speaker.",
    "touchscreen": "Check display, multi-touch, typing and gestures.",
    "rear": "Rear daylight photo. Confirm saved image opens.",
    "front": "Front photo. Confirm saved image opens.",
    "ultrawide": "Ultrawide photo if supported.",
    "macro": "Macro photo if supported. Check actual focus.",
    "low_light": "Auto photo in dim light. Check completion and saved file.",
    "night": "Night mode in the same scene. Check save and quality.",
    "super_night": "Check Super Night processing if triggered. Skip if uncertain.",
    "portrait": "Portrait photo and background separation.",
    "hdr": "HDR processing and saved result if supported.",
    "rear_1080": "Record and play back rear 1080p with audio at a supported frame rate.",
    "front_1080": "Record and play back front 1080p with audio at a supported frame rate.",
    "rear_4k": "Record and play supported rear 4K with audio, otherwise skip.",
    "front_4k": "Record and play supported front 4K with audio, otherwise skip.",
    "gallery": "Edit a non-private test image, save a copy and reopen it.",
    "pet_detector": "Check Gallery pet detection on a non-private test image.",
    "whatsapp": "Preview, record and play front and rear WhatsApp clips without sending.",
    "telegram": "Preview, record and play front and rear Telegram clips without sending.",
    "screen_recording": "Check playback of a short screen recording with no private content.",
    "wifi_24": "Check 2.4 GHz client traffic on a permitted network.",
    "wifi_5": "Check 5 GHz client traffic on a permitted network.",
    "wifi_reconnect": "Check Wi-Fi reconnect and resumed traffic.",
    "hotspot_24": "If permitted, check 2.4 GHz hotspot association and traffic on a trusted client.",
    "hotspot_5": "If locally supported and permitted, check 5 GHz hotspot association and traffic.",
    "wifi_sharing": "If permitted, confirm a trusted client can use shared Wi-Fi and reconnect.",
    "mobile_data": "Check cellular data during ordinary use if permitted by your plan.",
    "handover": "Check Wi-Fi to cellular handover and recovery if permitted.",
    "call": "Check ordinary calls both ways with a consenting contact. Never call emergency numbers.",
    "sms": "Check SMS with a consenting contact if permitted. Do not share messages.",
    "nfc": "Read a harmless NFC tag. No payment or access credentials.",
    "gnss": "Confirm an outdoor fix without sharing coordinates.",
    "fingerprint": "Unlock with an already enrolled fingerprint.",
    "sensors": "Check proximity, auto-brightness and rotation.",
    "aod_lock": "Lock and unlock repeatedly. Check AOD if enabled.",
    "gpu_ui": "Check scrolling and ordinary app switching for stutter or corruption.",
    "thermal_behavior": "Check normal temperatures. Stop for unusual heat.",
    "stability": "Check for crashes, restarts or frozen UI during ordinary use.",
}

# No caller input enters a remote shell. Filter on the phone, then validate again
# before writing. Retain the original allowed measurements, never a full dump.
MARKERS = (
    "CameraService", "SuperNightNodeChainComposer", "2710200", "MediaRecorder",
    "A2DP", "AudioFlinger", "AudioPolicyManager", "UNKNOWN_TRANSACTION",
    "BadParcelableException", "cannot locate symbol", "dlopen failed", "FATAL EXCEPTION",
    "ch_zygote", "SIGABRT", "avc: denied", "SDHMS", "SoftAp", "hostapd", "RILJ",
    "lmkd", "lowmemorykiller", "route not ready", "stream not started",
    "libAIQSolution_MPI", "libMultiFrameProcessing30", "libSwIsp", "libLocalTM",
    "ISehSnap", "ISehSem", "ISehSysInputDev", "libScalable_Encoder", "NOT_SUPPORTED",
)
EVENT_TESTS = {"low_light", "night", "super_night", "whatsapp", "telegram", "a2dp", "bt_reconnect"}
SEVERE = {
    "2710200", "UNKNOWN_TRANSACTION", "BadParcelableException", "cannot locate symbol",
    "dlopen failed", "FATAL EXCEPTION", "SIGABRT", "avc: denied", "route not ready",
    "stream not started", "NOT_SUPPORTED",
}
OUTPUT_TYPE = r"AUDIO_DEVICE_OUT_(BLUETOOTH_A2DP(_HEADPHONES|_SPEAKER)?|SPEAKER|EARPIECE|TELEPHONY_TX)"
# Keep the configured file, declared ports and *currently available* devices separate.
# A truncated dump must never make a later list of supported ports look available.
POLICY_FILTER = (
    "sed -n -E "
    r"-e 's#^ *Config source: +/vendor/etc/audio_policy_configuration_base[.]xml *$#vendor_base#p' "
    r"-e 's#^ *Config source: +/vendor/etc/audio_policy_configuration[.]xml *$#vendor_main#p' "
    r"-e 's#^ *Config source:.*#unrecognized_source#p' "
    r"""-e 's/.*"a2dp output".*/a2dp_declared/p' """
    r"-e '/^ *Available output devices( [(][0-9]+[)])?: *$/,/^ *Available input devices( [(][0-9]+[)])?: *$/{ "
    r"s/^ *Available output devices.*/outputs_begin/p; "
    r"s/^ *Available input devices.*/outputs_end/p; "
    r"s/.*(" + OUTPUT_TYPE + r")([^A-Z0-9_].*|$)/\1/p; }'"
)
POLICY_LABELS = "vendor_base|vendor_main|unrecognized_source|a2dp_declared|outputs_begin|outputs_end|" + OUTPUT_TYPE


def policy_state(labels):
    sources = [s for s in labels if s in ("vendor_base", "vendor_main", "unrecognized_source")]
    source = sources[0] if len(sources) == 1 else "unknown"
    valid = labels.count("outputs_begin") == labels.count("outputs_end") == 1
    if valid:
        start, end = labels.index("outputs_begin"), labels.index("outputs_end")
        valid = start < end and all(start < i < end for i, s in enumerate(labels)
                                    if s.startswith("AUDIO_DEVICE_OUT_"))
    available = any(s.startswith("AUDIO_DEVICE_OUT_BLUETOOTH_A2DP") for s in labels) if valid else None
    return source, available


AUDIO = {
    "mixer": ("dumpsys media.audio_flinger", "Standby: (yes|no)|AUDIO_DEVICE_OUT_(SPEAKER|BLUETOOTH_A2DP)"),
    "bluetooth": ("dumpsys bluetooth_manager", "STATE_(DIS)?CONNECTED|A2dpOffloadEnabled: (true|false)|is_started:(true|false)|codecName:(SBC|AAC|SSC|LDAC|aptX)|A2DP"),
}
SAMPLES = {
    "offload_supported": ("getprop ro.bluetooth.a2dp_offload.supported", "^(true|false|0|1)$"),
    "offload_disabled": ("getprop persist.bluetooth.a2dp_offload.disabled", "^(true|false|0|1)$"),
    "memory": ("cat /proc/meminfo", "^(MemTotal|MemAvailable|SwapTotal|SwapFree): +[0-9]+ kB$"),
    "swap": ("cat /proc/vmstat", "^(pswpin|pswpout|oom_kill) [0-9]+$"),
    "pressure": ("cat /proc/pressure/memory", "^(some|full) avg10=[0-9.]+ avg60=[0-9.]+ avg300=[0-9.]+ total=[0-9]+$"),
    "load": ("cat /proc/loadavg", "^[0-9.]+ [0-9.]+ [0-9.]+"),
    "cpu": ("cat /proc/stat", "^cpu +[0-9 ]+$"),
    "uptime": ("cat /proc/uptime", "^[0-9]+[.][0-9]+"),
    "thermal": ("dumpsys thermalservice", "mValue=-?[0-9.]+, mType=[0-9]+, mName=(SKIN|BATTERY|CPU|GPU|skin|battery)"),
    "battery": ("dumpsys battery", "temperature: -?[0-9]+"),
    "frames": ("dumpsys gfxinfo com.android.systemui", "([0-9]+th percentile: [0-9]+ms|Janky frames: [0-9]+|Total frames rendered: [0-9]+)"),
    "sdhms": ("dumpsys activity exit-info com.sec.android.sdhms", "reason=[0-9]+|No historical process exit"),
    "wifi": ("cmd wifi status", "Wifi is (enabled|disabled|connected|disconnected)|Frequency: [0-9]{4}"),
    "hotspot": ("dumpsys tethering", "InitialState|TetheredState|LocalOnlyState|AvailableState|lastError = [0-9]+|mCurrentConnectionCount=[0-9]+"),
    "radio": ("getprop gsm.network.type", "LTE|NR|HSPA|UMTS|EDGE|GPRS|Unknown"),
    "camera": ("dumpsys media.camera", "Number of (normal )?camera devices: [0-9]+|Camera ID: [0-9]+|Device [0-9]+|PRESENT|NOT_AVAILABLE"),
    "hal_list": ("service list", "ISehBluetoothAudioProviderFactory|ISehSysInputDev|ISehGnss|ISecAudioHal|ISehSnap"),
    "vendor_apex": ("grep 'isActive=\"true\"' /apex/apex-info-list.xml",
                    "moduleName=[\"]com[.]samsung[.]android[.](camera[.]unihal|gnss[.]lsi[.]rose)[\"]"),
    "kernel_series": ("uname -r", "^[0-9]+[.][0-9]+[.][0-9]+"),
    "board_api": ("getprop ro.board.api_level", "^[0-9]{2,6}$"),
    "vendor_api": ("getprop ro.vendor.api_level", "^[0-9]{2,6}$"),
    "apex_list": ("pm list packages --apex-only", "^package:com[.]android[.]bt(services)?$"),
    "events": ("logcat -b main -b system -b crash -d -t 600", "|".join(MARKERS)),
}


def adb(*args, timeout=20):
    try:
        proc = subprocess.run(["adb", *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=timeout, check=False)
        return proc.returncode, proc.stdout
    except subprocess.TimeoutExpired as exc:
        return 124, exc.stdout or b""
    except FileNotFoundError:
        return 127, b""
    except OSError:
        return 126, b""


def parse(argv):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("mode", nargs="?", default="auto", choices=("auto", "guided"))
    p.add_argument("--model", required=True, choices=eb_release.MODELS)
    p.add_argument("--firmware", required=True)
    p.add_argument("--region", required=True, help="CSC/region code, no device identifiers")
    p.add_argument("--tester", required=True, help="Short alias only")
    p.add_argument("--system-sha256", required=True)
    p.add_argument("--vendor-sha256", required=True)
    p.add_argument("--phase", choices=PHASES, default="functional")
    p.add_argument("--baseline", action="store_true", help="Explicitly record another image pair")
    a = p.parse_args(argv)
    if not re.fullmatch("[A-Z][A-Z0-9]{1,4}", a.region) or not re.fullmatch("[a-zA-Z][a-zA-Z0-9_-]{0,19}", a.tester):
        p.error("Use a region code and a short tester alias")
    if a.firmware != eb_release.MODELS[a.model]:
        p.error("Firmware does not match model")
    if not all(re.fullmatch("[a-f0-9]{64}", h) for h in (a.system_sha256, a.vendor_sha256)):
        p.error("Use complete lowercase SHA-256 values")
    if a.mode == "guided" and not sys.stdin.isatty():
        p.error("Guided mode requires a terminal")
    lock = Path(__file__).resolve().with_name("eb-beta1.json")
    m = eb_release.load(lock if lock.is_file() else eb_release.LOCK)
    exact = (a.system_sha256 == m["system"]["sha256"] and
             a.vendor_sha256 == m["profiles"][a.model]["vendor"]["sha256"])
    if any(p["vendor"]["sha256"] == a.vendor_sha256 and name != a.model
           for name, p in m["profiles"].items()):
        p.error("Known vendor belongs to the other physical model")
    if not a.baseline and not exact:
        p.error("Image pair differs from frozen reference. Use --baseline for an independent control.")
    return a, m


class Session:
    manual = MANUAL

    def __init__(self, args, manifest):
        self.args, self.m = args, manifest
        self.results, self.captures = [], []
        self.meta = {k: v for k, v in vars(args).items() if k != "out"}
        self.meta.update(started_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                         reference_commit=manifest["commit"], provenance="tester supplied, device hashes not read",
                         flash_approved=False)
        self.raw = args.out / "evidence"
        args.out.mkdir(parents=True, mode=0o700, exist_ok=False)
        self.raw.mkdir(mode=0o700)

    def result(self, name, status, evidence, source="diagnostic", regression="unknown"):
        self.results.append(dict(test=name, status=status, evidence=evidence,
                                 source=source, regression=regression))

    def capture(self, name, command, allowed):
        rc, data = adb("shell", command) if command else adb("get-state")
        lines = [line for line in data.decode("utf-8", "replace").splitlines() if line]
        kept = [line for line in lines if re.fullmatch(allowed, line)]
        clipped = len(kept) > 2000
        incomplete = clipped or len(lines) != len(kept) or not kept or rc != 0
        kept = kept[:2000]
        (self.raw / (name + ".txt")).write_text("".join(s + "\n" for s in kept), encoding="utf-8")
        self.captures.append(dict(capture=name, exit_code=rc, retained=len(kept),
                                  incomplete=incomplete))
        return rc, kept, incomplete

    def exact(self, name, command, pattern, expected, fatal=False):
        rc, values, incomplete = self.capture(name, command, pattern)
        ok = not incomplete and values == [expected]
        if ok:
            status, reason = "PASS", "Matches expected value only"
        elif incomplete:
            status = "FAIL" if fatal else "WARNING"
            reason = "Missing, incomplete or unavailable"
        else:
            status, reason = "FAIL", "Unexpected value"
        self.result(name, status, f"{reason} (exit {rc}, evidence/{name}.txt)")
        return ok

    def sample(self, name, spec):
        command, pattern = spec
        rc, kept, incomplete = self.capture(name, f"set -o pipefail; {command} | grep -Eo '{pattern}'", pattern)
        warning = incomplete or (name.endswith("events") and not SEVERE.isdisjoint(kept))
        reason = ("Incomplete or unavailable" if incomplete else
                  "Review possible errors" if warning else "Filtered sample captured")
        self.result(name + "_capture", "WARNING" if warning else "PASS",
                    f"{reason} (exit {rc}, {len(kept)} lines, evidence/{name}.txt)")

    def audio(self, phase):
        name = "output_devices_" + phase
        cmd = "set -o pipefail; dumpsys media.audio_policy | " + POLICY_FILTER
        rc, labels, incomplete = self.capture(name, cmd, POLICY_LABELS)
        source, available = policy_state(labels)
        if incomplete:
            available = None
        active_test = phase in ("playback", "reconnect")
        warning = source not in ("vendor_base", "vendor_main") or available is None or (
            active_test and not available)
        observed = {True: "listed", False: "not listed", None: "unknown"}[available]
        declared = "seen" if "a2dp_declared" in labels else "unconfirmed"
        self.result(name + "_capture", "WARNING" if warning else "PASS",
                    f"Policy {source}, A2DP mix port {declared}, available A2DP {observed} (exit {rc})")
        for key, spec in AUDIO.items():
            self.sample(key + "_" + phase, spec)

    def vintf_inputs(self):
        # Hash only the defined vendor XML scope. No filenames or XML leave the phone.
        if not self.args.baseline:
            _, expected = eb_release.VENDOR_VINTF[self.args.model]
            command = ("set -o pipefail; cd /vendor/etc/vintf && "
                       "sha256sum ./*.xml ./manifest/*.xml | sed -E 's/[[:space:]]+/  /' | "
                       "LC_ALL=C sort | sha256sum | cut -c1-64")
            self.exact("vendor_vintf_inventory", command, "[0-9a-f]{64}", expected)
        for source in ("product", "board"):
            self.exact(source + "_first_api", "getprop ro." + source + ".first_api_level",
                       "[0-9]{2,6}", "34")
        # The saved controls use default SKU resolution. Never capture a literal SKU.
        for key in ("hardware", "vendor"):
            cmd = ('v=$(getprop ro.boot.product.' + key + '.sku) || exit 1; '
                   'if [ -n "$v" ]; then echo selected; else echo default; fi')
            rc, lines, incomplete = self.capture(key + "_sku", cmd, "default|selected")
            default = not incomplete and lines == ["default"]
            self.result(key + "_sku", "PASS" if default else "WARNING",
                        f"Default selection seen (exit {rc})" if default else
                        f"SKU selection unavailable or differs from snapshot (exit {rc})")

    def vintf(self):
        cmd = ("command -v checkvintf >/dev/null || exit 127; set -o pipefail; "
               "checkvintf --check-compat 2>&1 | grep -E '^(IN)?COMPATIBLE$'")
        rc, lines, incomplete = self.capture("vintf", cmd, "(IN)?COMPATIBLE")
        if "INCOMPATIBLE" in lines:
            status = "FAIL"
        elif not incomplete and lines == ["COMPATIBLE"]:
            status = "PASS"
        else:
            status = "WARNING"
        self.result("vintf", status, f"Explicit checker verdict required (exit {rc}, evidence/vintf.txt)")

    def check_assets(self, key, paths):
        expected = [pin["sha256"] + "  /" + name for name, pin in paths.items()]
        command = "sha256sum " + " ".join("/" + name for name in paths)
        pattern = "[0-9a-f]{64}  /(?:" + "|".join(map(re.escape, paths)) + ")"
        rc, lines, incomplete = self.capture(key, command, pattern)
        status = "WARNING" if incomplete or len(lines) != len(paths) else "PASS"
        if any(line not in expected for line in lines) or len(set(lines)) != len(lines):
            status = "FAIL"
        self.result(key, status, f"{len(lines)}/{len(paths)} file hashes read (exit {rc}, evidence/{key}.txt)")

    def scoped_events(self, key, started):
        name = key + "_events"
        rc, stamp = started
        # Only the numeric device clock may enter this query. Never use tester input.
        if rc or not re.fullmatch(rb"[0-9]{10}\.[0-9]{1,9}", stamp.strip()):
            self.result(name + "_capture", "WARNING",
                        f"Clock unavailable (exit {rc}). No per-test log window.")
            return
        start = stamp.strip().decode("ascii")
        cmd = f"logcat -b main -b system -b crash -d -T {start} | tail -n 600"
        self.sample(name, (cmd, SAMPLES["events"][1]))

    def observe(self, key, prompt):
        answers = {"p": "PASS", "f": "FAIL", "w": "WARNING", "s": "NOT TESTED", "": "NOT TESTED"}
        answer, regression = "", "unknown"
        if self.args.mode == "guided":
            print("\n" + prompt)
            try:
                while True:
                    answer = input("p pass / f fail / w partial / s skip > ").strip().lower()
                    if answer in answers:
                        break
                if answer in ("f", "w"):
                    value = input("Known regression vs matched baseline? y / n / unknown > ").strip().lower()
                    regression = {"y": "yes", "n": "no"}.get(value, "unknown")
            except EOFError:
                if answer not in answers:
                    answer = ""
        status = answers[answer]
        self.result(key, status, "Observation required" if status == "NOT TESTED" else
                    "Tester observation: " + prompt, "manual", regression)
        return status

    def preflight(self):
        a = self.args
        if not self.exact("device", None, "device", "device", fatal=True):
            return False
        if not self.exact("vendor_model_property", "getprop ro.product.vendor.model",
                          "SM-A556[EB]", a.model, fatal=True):
            return False
        if not self.exact("vendor_firmware", "getprop ro.vendor.build.version.incremental",
                          "A556[EB]XXSABYI[14]", a.firmware, fatal=True):
            return False
        if not self.exact("selinux", "getenforce", "Enforcing|Permissive|Disabled", "Enforcing", fatal=True):
            return False
        if not a.baseline:
            for name, path, pin in (
                ("matrix", "/system/etc/vintf/compatibility_matrix.device.xml", self.m["matrix_sha256"]),
                ("sgpu", "/vendor/lib64/libSGPUOpenCL.so", self.m["sgpu_sha256"]),
                ("camera_config", "/system/cameradata/camera-feature.xml", self.m["camera"]["feature_sha256"]),
            ):
                self.exact(name, "sha256sum " + path, "[a-f0-9]{64}  " + re.escape(path), pin + "  " + path)
            self.exact("recording_property", "getprop debug.stagefright.c2inputsurface", "-?[0-9]+", "-1")
            # Paths are read from the pinned inventory, never supplied by a tester.
            files = self.m["camera"]["files"]
            self.check_assets("system_providers", eb_release.SYSTEM_PROVIDERS)
            self.check_assets("vendor_providers", eb_release.provider_files(a.model))
            self.check_assets("camera_assets", files)
            prefix = "system/etc/hdeath/vendor_overlay/"
            overlay = {"vendor/" + k[len(prefix):]: v for k, v in files.items() if k.startswith(prefix)}
            self.check_assets("overlay_visible", overlay)
        return True

    def collect(self):
        a = self.args
        if not self.preflight():
            return False
        if not a.baseline:
            self.check_assets("regional_vendor", eb_release.regional_files(a.model))
            self.check_assets("audio_route_files", eb_release.AUDIO_FILES)
        self.vintf_inputs()
        self.vintf()
        for key, spec in SAMPLES.items():
            if key != "events":
                self.sample(key, spec)
        self.audio("before")
        for key, prompt in MANUAL.items():
            start = adb("shell", "date +%s.%N") if a.mode == "guided" and key in EVENT_TESTS else None
            outcome = self.observe(key, prompt)
            if outcome == "NOT TESTED":
                continue
            if key in ("a2dp", "bt_reconnect"):
                self.audio("playback" if key == "a2dp" else "reconnect")
            if start is not None:
                self.scoped_events(key, start)
            if a.mode == "guided":
                if key in ("hotspot_24", "hotspot_5", "wifi_sharing"):
                    self.sample(key + "_client", SAMPLES["hotspot"])
                if key in ("wifi_24", "wifi_5"):
                    self.sample(key + "_link", SAMPLES["wifi"])
        if a.mode == "guided":
            for key in ("memory", "swap", "thermal", "sdhms", "frames", "wifi", "hotspot", "radio"):
                self.sample(key + "_after", SAMPLES[key])
        self.sample("events", SAMPLES["events"])
        return self.exact("end_device", None, "device", "device", fatal=True)

    def finish(self, complete):
        if not complete:
            recorded = {r["test"] for r in self.results}
            for key in self.manual:
                if key not in recorded:
                    self.result(key, "NOT TESTED", "Preflight stopped", "manual")
        counts = collections.Counter(r["status"] for r in self.results)
        code = 2 if not complete else 1 if counts["FAIL"] else 3 if counts["WARNING"] else 0
        data = dict(self.meta, results=self.results, captures=self.captures, exit_code=code,
                    counts={s: counts[s] for s in STATUSES})
        for filename, rows in (("capture-status.tsv", self.captures), ("results.tsv", self.results)):
            with (self.args.out / filename).open("x", encoding="utf-8", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=rows[0].keys(), delimiter="\t", lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
        (self.args.out / "summary.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        lines = ["# DeathUI 9 runtime evidence", "", "Hardware approval remains pending. "
                 "Capture PASS only confirms collection. Manual results require observation.", ""]
        lines += [f"- {k} `{v}`" for k, v in self.meta.items()]
        lines += ["", f"Exit {code}. " + ", ".join(f"{k} {v}" for k, v in data["counts"].items()), "",
                  "| Test | Status | Evidence | Source | Regression |", "|---|---|---|---|---|"]
        lines += ["| " + " | ".join(row.values()) + " |" for row in self.results]
        (self.args.out / "SUMMARY.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(json.dumps(data["counts"]), "Exit", code, "Review SUMMARY.md before sharing.")
        return code


def main(argv=None):
    os.umask(0o077)
    try:
        session = Session(*parse(argv))
        return session.finish(session.collect())
    except (OSError, ValueError) as exc:
        print("Unable to initialize or write report. Check reference, permissions and new output directory.",
              type(exc).__name__, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
