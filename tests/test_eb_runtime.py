import contextlib
import csv
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import eb_release
import eb_runtime as runtime

LOCK = eb_release.load()
PRIVATE = "personal-info@example.invalid 12:34:56:78:90:AB"


def options(path, model="SM-A556E", mode="auto"):
    profile = LOCK["profiles"][model]
    return [str(path), mode, "--model", model, "--region", "XID" if model.endswith("E") else "EUX",
            "--firmware", profile["firmware"], "--tester", "Synthetic",
            "--system-sha256", LOCK["system"]["sha256"], "--vendor-sha256", profile["vendor"]["sha256"]]


def responses(model="SM-A556E"):
    values = {
        "date +%s.%N": "1797379012.123456789",
        "get-state": "device", "getprop ro.product.vendor.model": model,
        "getprop ro.vendor.build.version.incremental": LOCK["profiles"][model]["firmware"],
        "getenforce": "Enforcing", "getprop debug.stagefright.c2inputsurface": "-1",
        "command -v checkvintf": "COMPATIBLE",
        "cd /vendor/etc/vintf": eb_release.VENDOR_VINTF[model][1],
        "getprop ro.product.first_api_level": "34", "getprop ro.board.first_api_level": "34",
        "getprop ro.board.api_level": "202404", "getprop ro.vendor.api_level": "34",
        "v=$(getprop ro.boot.product.hardware.sku)": "default",
        "v=$(getprop ro.boot.product.vendor.sku)": "default",
        "uname -r": "6.1.177", "grep 'isActive=": 'moduleName="com.samsung.android.camera.unihal"',
        "sha256sum /system/etc/vintf": LOCK["matrix_sha256"] + "  /system/etc/vintf/compatibility_matrix.device.xml",
        "sha256sum /system/lib64/": "\n".join(v["sha256"] + "  /" + n
                                             for n, v in eb_release.SYSTEM_PROVIDERS.items()),
        "sha256sum /vendor/firmware/wifi/": "\n".join(v["sha256"] + "  /" + n
                                                   for n, v in eb_release.regional_files(model).items()),
        "sha256sum /vendor/apex/": "\n".join(v["sha256"] + "  /" + n
                                            for n, v in eb_release.provider_files(model).items()),
        "sha256sum /vendor/lib64": LOCK["sgpu_sha256"] + "  /vendor/lib64/libSGPUOpenCL.so",
        "sha256sum /system/cameradata": LOCK["camera"]["feature_sha256"] + "  /system/cameradata/camera-feature.xml",
        "sha256sum /system/etc/hdeath": "\n".join(v["sha256"] + "  /" + n for n, v in LOCK["camera"]["files"].items()),
        "sha256sum /vendor/etc/audio_policy_configuration_base.xml":
            "\n".join(v["sha256"] + "  /" + n for n, v in eb_release.AUDIO_FILES.items()),
        "sha256sum /vendor/etc/": "\n".join(v["sha256"] + "  /vendor/" + n.split("/vendor_overlay/")[1]
                                        for n, v in LOCK["camera"]["files"].items() if "/vendor_overlay/" in n),
        "cat /proc/meminfo": "MemAvailable: 123456 kB", "cat /proc/vmstat": "pswpin 23",
        "cat /proc/loadavg": "2.31 2.10 1.02", "cat /proc/pressure": "some avg10=0.00 avg60=0.00 avg300=0.00 total=42",
        "cat /proc/stat": "cpu  123 212 142 1", "cat /proc/uptime": "310.45",
        "dumpsys thermal": "mValue=37.0, mType=3, mName=SKIN", "dumpsys battery": "temperature: 374",
        "dumpsys activity": "reason=1", "dumpsys gfxinfo": "Janky frames: 7",
        "cmd wifi": "Frequency: 2417", "dumpsys tethering": "AvailableState",
        "getprop gsm": "LTE", "dumpsys media.camera": "Camera ID: 0",
        "service list": "ISehGnss", "pm list": "package:com.android.bt",
        "dumpsys media.audio_policy": "vendor_base\noutputs_begin\nAUDIO_DEVICE_OUT_SPEAKER\noutputs_end",
        "dumpsys media.audio_flinger": "Standby: no", "dumpsys bluetooth": "codecName:AAC",
        "logcat": "CameraService", "getprop ro.bluetooth": "true", "getprop persist.bluetooth": "false",
    }
    return {key: (0, (v + "\r\n").encode()) for key, v in values.items()}


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="EB test ")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.saved_umask = os.umask(0o077)
        self.addCleanup(os.umask, self.saved_umask)
        self.commands = []

    def run_session(self, changes=None, model="SM-A556E", mode="auto", answers=(), extra=()):
        out = self.root / ("evidence with spaces " + str(len(list(self.root.iterdir()))))
        replies = responses(model)
        replies.update(changes or {})

        def fake(*args):
            cmd = args[-1].removeprefix("set -o pipefail; ")
            self.commands.append(cmd)
            for key, reply in replies.items():
                if cmd.startswith(key):
                    return reply
            self.fail("Unexpected adb invocation " + cmd)

        with patch.object(runtime, "adb", side_effect=fake), patch("sys.stdin.isatty", return_value=True), \
                patch("builtins.input", side_effect=answers), contextlib.redirect_stdout(io.StringIO()):
            code = runtime.main(options(out, model, mode) + list(extra))
        report = json.loads((out / "summary.json").read_text())
        self.assertEqual(code, report["exit_code"])
        self.assertFalse(report["flash_approved"])
        with (out / "results.tsv").open(newline="") as f:
            self.assertEqual(list(csv.DictReader(f, delimiter="\t")), report["results"])
        md = (out / "SUMMARY.md").read_text()
        for row in report["results"]:
            self.assertIn("| " + " | ".join(row.values()) + " |", md)
        for path in out.rglob("*"):
            if path.is_file():
                self.assertNotIn(PRIVATE, path.read_text())
        self.assertEqual(sum(report["counts"].values()), len(report["results"]))
        self.assertEqual(len({row["test"] for row in report["results"]}), len(report["results"]))
        self.rows = {row["test"]: row for row in report["results"]}
        self.out = out
        return report

    def test_auto_both_profiles_and_read_only_commands(self):
        for model in eb_release.MODELS:
            result = self.run_session(model=model)
            self.assertEqual(result["model"], model)
            self.assertEqual(result["exit_code"], 0)
            self.assertEqual(result["counts"]["NOT TESTED"], len(runtime.MANUAL))
            self.assertEqual(self.rows["camera_assets"]["status"], "PASS")
            self.assertTrue(all(self.rows[k]["status"] == "NOT TESTED" for k in runtime.MANUAL))
        for command in self.commands:
            self.assertNotRegex(command, r"\b(su|setprop|reboot|remount|push|pull|settings|install|disable|rm|dd)\b|logcat -c")

    def test_unavailable_partial_timeout_and_redaction(self):
        r = self.run_session({"command -v checkvintf": (127, b""), "pm list": (1, b""),
                              "logcat": (124, ("CameraService\n" + PRIVATE).encode()),
                              "cmd wifi": (0, ("Frequency: 2417\n" + PRIVATE).encode())})
        self.assertEqual(r["exit_code"], 3)
        for key in ("vintf", "apex_list_capture", "events_capture", "wifi_capture"):
            self.assertEqual(self.rows[key]["status"], "WARNING")
        self.assertEqual((self.out / "evidence/events.txt").read_text(), "CameraService\n")
        self.assertIn("events\t124\t1\tTrue", (self.out / "capture-status.tsv").read_text())

    def test_live_vintf_inputs_are_independent_of_checker(self):
        for model, other in (("SM-A556E", "SM-A556B"), ("SM-A556B", "SM-A556E")):
            self.run_session({"cd /vendor/etc/vintf": (0, eb_release.VENDOR_VINTF[other][1].encode()),
                              "v=$(getprop ro.boot.product.hardware.sku)": (0, b"selected"),
                              "getprop ro.board.first_api_level": (0, b"35")}, model=model)
            self.assertEqual(self.rows["vintf"]["status"], "PASS")
            self.assertEqual(self.rows["vendor_vintf_inventory"]["status"], "FAIL")
            self.assertEqual(self.rows["board_first_api"]["status"], "FAIL")
            self.assertEqual(self.rows["hardware_sku"]["status"], "WARNING")
            self.assertEqual(self.rows["night"]["status"], "NOT TESTED")

    def test_incomplete_vintf_inputs_do_not_pass(self):
        self.run_session({"cd /vendor/etc/vintf": (1, eb_release.VENDOR_VINTF["SM-A556E"][1].encode()),
                          "v=$(getprop ro.boot.product.vendor.sku)": (0, PRIVATE.encode()),
                          "grep 'isActive=": (1, PRIVATE.encode()),
                          "uname -r": (0, ("6.1.177-" + PRIVATE).encode()),
                          "getprop ro.vendor.api_level": (0, b"")})
        for key in ("vendor_vintf_inventory", "vendor_sku", "vendor_apex_capture",
                    "kernel_series_capture", "vendor_api_capture"):
            self.assertEqual(self.rows[key]["status"], "WARNING")

    def test_exit_zero_alone_is_not_vintf(self):
        for rc, text in [(0, b""), (1, b"COMPATIBLE"), (0, b"permission denied")]:
            self.run_session({"command -v checkvintf": (rc, text)})
            self.assertEqual(self.rows["vintf"]["status"], "WARNING")
        for rc in (0, 65):
            r = self.run_session({"command -v checkvintf": (rc, b"INCOMPATIBLE")})
            self.assertEqual(r["exit_code"], 1)
            self.assertEqual(self.rows["vintf"]["status"], "FAIL")

    def test_failures_disconnect_and_wrong_variant(self):
        for change in ({"get-state": (1, PRIVATE.encode())}, {"get-state": (127, b"")},
                       {"get-state": (124, b"device")}, {"getenforce": (0, b"Permissive")},
                       {"getprop ro.product.vendor.model": (0, b"SM-A556B")},
                       {"getprop ro.vendor.build.version.incremental": (0, b"A556BXXSABYI1")}):
            r = self.run_session(change)
            self.assertEqual(r["exit_code"], 2)
            self.assertEqual(r["counts"]["NOT TESTED"], len(runtime.MANUAL))
            self.assertNotIn("vintf", self.rows)

    def test_error_markers_and_wrong_hash(self):
        r = self.run_session({"logcat": (0, b"FATAL EXCEPTION\n2710200\n"),
                              "sha256sum /vendor/lib64": (0, b"0"*64 + b"  /vendor/lib64/libSGPUOpenCL.so")})
        self.assertEqual(r["exit_code"], 1)
        self.assertEqual(self.rows["events_capture"]["status"], "WARNING")
        self.assertEqual(self.rows["sgpu"]["status"], "FAIL")
        self.assertEqual(self.rows["night"]["status"], "NOT TESTED")

    def test_equal_size_regional_hal_cannot_be_substituted(self):
        key = "sha256sum /vendor/apex/"
        e = responses("SM-A556E")[key]
        b = responses("SM-A556B")[key]
        self.assertNotEqual(e, b)
        self.run_session({key: b}, model="SM-A556E")
        self.assertEqual(self.rows["vendor_providers"]["status"], "FAIL")
        self.assertEqual(self.rows["vendor_vintf_inventory"]["status"], "PASS")
        self.run_session({key: (1, b"")})
        self.assertEqual(self.rows["vendor_providers"]["status"], "WARNING")

    def test_each_crossed_regional_file_fails_despite_correct_model_and_vintf(self):
        key = "sha256sum /vendor/firmware/wifi/"
        for model, other in (("SM-A556E", "SM-A556B"), ("SM-A556B", "SM-A556E")):
            correct = responses(model)[key][1]
            for name, hashes in eb_release.REGIONAL_FILES.items():
                with self.subTest(model=model, file=name):
                    self.assertNotEqual(hashes[model], hashes[other])
                    mixed = correct.replace(hashes[model].encode(), hashes[other].encode())
                    result = self.run_session({key: (0, mixed)}, model=model)
                    self.assertEqual(result["exit_code"], 1)
                    self.assertEqual(self.rows["vendor_model_property"]["status"], "PASS")
                    self.assertEqual(self.rows["vendor_vintf_inventory"]["status"], "PASS")
                    self.assertEqual(self.rows["regional_vendor"]["status"], "FAIL")
                    self.assertEqual(self.rows["hotspot_5"]["status"], "NOT TESTED")

    def test_regional_check_handles_missing_and_skips_independent_baselines(self):
        key = "sha256sum /vendor/firmware/wifi/"
        self.run_session({key: (1, b"")})
        self.assertEqual(self.rows["regional_vendor"]["status"], "WARNING")
        self.run_session(extra=("--baseline",))
        self.assertNotIn("regional_vendor", self.rows)

    def test_audio_declared_is_not_available_and_availability_is_not_audibility(self):
        key = "dumpsys media.audio_policy"
        before = "vendor_base\noutputs_begin\nAUDIO_DEVICE_OUT_SPEAKER\noutputs_end\na2dp_declared\n"
        answers = ["p" if k in ("a2dp", "bt_reconnect") else "" for k in runtime.MANUAL]
        result = self.run_session({key: (0, before.encode())}, mode="guided", answers=answers)
        self.assertEqual(result["exit_code"], 3)
        self.assertEqual(self.rows["output_devices_before_capture"]["status"], "PASS")
        for phase in ("playback", "reconnect"):
            row = self.rows["output_devices_" + phase + "_capture"]
            self.assertEqual(row["status"], "WARNING")
            self.assertIn("A2DP mix port seen, available A2DP not listed", row["evidence"])
        self.assertEqual(self.rows["a2dp"]["status"], "PASS")
        connected = before.replace("SPEAKER", "BLUETOOTH_A2DP_HEADPHONES")
        self.run_session({key: (0, connected.encode())}, mode="guided", answers=["", "", "f", "n"] + [""] * len(runtime.MANUAL))
        self.assertEqual(self.rows["output_devices_playback_capture"]["status"], "PASS")
        self.assertEqual(self.rows["a2dp"]["status"], "FAIL")
        self.assertNotIn("output_devices_reconnect_capture", self.rows)

    def test_incomplete_route_never_counts_as_available(self):
        for lines, rc in [(["vendor_base", "outputs_begin", "AUDIO_DEVICE_OUT_BLUETOOTH_A2DP"], 0),
                          (["vendor_main", "outputs_begin", "outputs_end", "AUDIO_DEVICE_OUT_BLUETOOTH_A2DP"], 0),
                          (["vendor_base", "outputs_begin", "AUDIO_DEVICE_OUT_BLUETOOTH_A2DP", "outputs_end"], 124)]:
            self.run_session({"dumpsys media.audio_policy": (rc, "\n".join(lines).encode())})
            row = self.rows["output_devices_before_capture"]
            self.assertEqual(row["status"], "WARNING")
            self.assertIn("available A2DP unknown", row["evidence"])

    def test_policy_filter_only_retains_scoped_markers(self):
        bash = str(Path(os.environ["ProgramFiles"]) / "Git/bin/bash.exe") if os.name == "nt" else "bash"
        sample = (" Config source: /vendor/etc/audio_policy_configuration_base.xml\n"
                  " Available output devices (1):\n     AUDIO_DEVICE_OUT_SPEAKER\n"
                  " Available input devices (1):\n     AUDIO_DEVICE_IN_BLUETOOTH_A2DP\n"
                  '  Sources: "a2dp output"\n     AUDIO_DEVICE_OUT_BLUETOOTH_A2DP_HEADPHONES\n'
                  + PRIVATE + "\n")
        for config, label in [("audio_policy_configuration_base.xml", "vendor_base"),
                              ("audio_policy_configuration.xml", "vendor_main"), ("custom.xml", "unrecognized_source")]:
            text = sample.replace("audio_policy_configuration_base.xml", config)
            for paired in (False, True):
                data = text.replace("OUT_SPEAKER", "OUT_BLUETOOTH_A2DP_SPEAKER") if paired else text
                proc = subprocess.run([bash, "-c", runtime.POLICY_FILTER], input=data.encode(),
                                      capture_output=True, check=True, timeout=15)
                expected = "AUDIO_DEVICE_OUT_" + ("BLUETOOTH_A2DP_SPEAKER" if paired else "SPEAKER")
                rows = proc.stdout.decode().splitlines()
                self.assertEqual(rows, [label, "outputs_begin", expected, "outputs_end", "a2dp_declared"])
                self.assertEqual(runtime.policy_state(rows), (label, paired))

    def test_active_audio_base_file_is_checked_separately(self):
        key = "sha256sum /vendor/etc/audio_policy_configuration_base.xml"
        baseline = responses()[key][1]
        wrong = b"0" * 64 + baseline[64:]
        self.run_session({key: (0, wrong)})
        self.assertEqual(self.rows["audio_route_files"]["status"], "FAIL")
        self.assertEqual(self.rows["vendor_providers"]["status"], "PASS")
        self.assertEqual(self.rows["a2dp"]["status"], "NOT TESTED")

    def test_overlay_visibility_does_not_imply_gallery_works(self):
        self.run_session({"sha256sum /vendor/etc/": (1, b"")})
        self.assertEqual(self.rows["overlay_visible"]["status"], "WARNING")
        self.assertEqual(self.rows["camera_assets"]["status"], "PASS")
        self.assertEqual(self.rows["gallery"]["status"], "NOT TESTED")

    def test_control_keeps_identity_and_rejects_crossed_vendor(self):
        args = options(self.root / "control") + ["--baseline"]
        args[args.index("--vendor-sha256")+1] = LOCK["profiles"]["SM-A556B"]["vendor"]["sha256"]
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            runtime.parse(args)
        result = self.run_session(extra=["--baseline", "--phase", "idle15"])
        self.assertEqual(result["phase"], "idle15")
        self.assertTrue(result["baseline"])
        self.assertNotIn("camera_assets", self.rows)
        self.assertNotIn("vendor_vintf_inventory", self.rows)
        self.assertNotIn("vendor_providers", self.rows)
        self.assertNotIn("system_providers", self.rows)

    def test_guided_and_eof(self):
        answers = ["p", "bad", "s", "f", "y", "w", "n"] + [EOFError] * len(runtime.MANUAL)
        r = self.run_session(mode="guided", answers=answers)
        self.assertEqual(r["exit_code"], 1)
        self.assertEqual(self.rows["boot"]["status"], "PASS")
        self.assertEqual(self.rows["reboot"]["status"], "NOT TESTED")
        self.assertEqual(self.rows["a2dp"]["regression"], "yes")
        self.assertEqual(self.rows["bt_reconnect"]["status"], "WARNING")
        self.assertEqual(self.rows["night"]["status"], "NOT TESTED")
        self.assertIn("mixer_playback_capture", self.rows)

    def test_guided_event_windows_exclude_skips_and_old_buffer(self):
        answers = ["p" if k in {"night", "bt_reconnect"} else "s" for k in runtime.MANUAL]
        self.run_session({"logcat": (0, b"2710200\n")}, mode="guided", answers=answers)
        windows = [c for c in self.commands if " -T " in c]
        self.assertEqual(len(windows), 2)
        self.assertTrue(all(" -T 1797379012.123456789 | tail -n 600" in c for c in windows))
        self.assertNotIn("low_light_events_capture", self.rows)
        self.assertNotIn("mixer_playback_capture", self.rows)
        self.assertIn("mixer_reconnect_capture", self.rows)
        self.assertEqual(self.rows["night_events_capture"]["status"], "WARNING")
        self.assertEqual(self.rows["night"]["status"], "PASS")

    def test_bad_device_clock_never_reaches_shell_or_falls_back(self):
        answers = ["p" if k == "super_night" else "s" for k in runtime.MANUAL]
        for reply in ((124, b"1797379012.0"), (0, b"1797379012.123; other"), (0, PRIVATE.encode())):
            self.run_session({"date +%s.%N": reply}, mode="guided", answers=answers)
            self.assertEqual(self.rows["super_night_events_capture"]["status"], "WARNING")
        self.assertFalse(any(" -T " in c or "other" in c or PRIVATE in c for c in self.commands))
        self.assertEqual(sum(c.startswith("logcat") for c in self.commands), 3)

    def test_reject_invalid_provenance_and_existing_directory(self):
        args = options(self.root / "new")
        with patch.object(runtime, "adb") as call, contextlib.redirect_stderr(io.StringIO()):
            for key, val in [("--model", "SM-A5560"), ("--firmware", "A556BXXSABYI1"),
                             ("--region", "x|bad"), ("--tester", PRIVATE),
                             ("--vendor-sha256", "1"*64), ("--system-sha256", "a77e")]:
                modified = args.copy()
                modified[args.index(key)+1] = val
                with self.assertRaises(SystemExit):
                    runtime.main(modified)
            sentinel = self.root / "evidence"
            sentinel.write_text("keep")
            self.assertEqual(runtime.main(options(self.root)), 2)
            self.assertEqual(sentinel.read_text(), "keep")
            call.assert_not_called()

    def test_os_errors_and_timeout(self):
        for exc, expected in [(FileNotFoundError(), 127), (PermissionError(), 126),
                              (subprocess.TimeoutExpired("adb", 20, output=b"partial"), 124)]:
            with patch("subprocess.run", side_effect=exc):
                rc, data = runtime.adb("get-state")
                self.assertEqual(rc, expected)
                if rc == 124:
                    self.assertEqual(data, b"partial")

    def test_shell_from_packaged_directory(self):
        # Use native Python and Git Bash on Windows. Never invoke a real adb.
        windows = os.name == "nt"
        bash = str(Path(os.environ["ProgramFiles"]) / "Git/bin/bash.exe") if windows else "bash"
        for name in ("validate-eb-runtime.sh", "eb_release.py"):
            shutil.copy(ROOT / "tools" / name, self.root)
        shutil.copy(eb_release.LOCK, self.root)
        shutil.copy(ROOT / "tools/eb_runtime.py", self.root / "implementation.py")
        (self.root / "eb_runtime.py").write_text(
            "import implementation as r\nr.adb=lambda *args:(127,b'')\nraise SystemExit(r.main())\n")
        paths = [("relative", "relative with spaces")]
        if windows:
            native = self.root / "drive path"
            paths.extend([("native", str(native)), ("msys", "/" + native.drive[0].lower() +
                          native.as_posix()[2:] + " msys")])
        for name, path in paths:
            with self.subTest(style=name):
                p = subprocess.run([bash, "validate-eb-runtime.sh", *options(path)],
                                   cwd=self.root, capture_output=True, text=True, timeout=30)
                self.assertEqual(p.returncode, 2, p.stderr)
                actual = self.root / ("drive path msys" if name == "msys" else path)
                self.assertTrue((actual / "SUMMARY.md").is_file(), p.stderr)
                self.assertTrue((actual / "results.tsv").is_file())

    def test_sample_comparison(self):
        from compare_eb_samples import compare, STAGES
        dirs = []
        for n, phase in enumerate(STAGES):
            self.run_session({"cat /proc/uptime": (0, f"{100 + n*200}.00".encode()),
                              "cat /proc/stat": (0, f"cpu  {10*n} 0 0 {30*n} 0 0 0 0".encode()),
                              "cat /proc/vmstat": (0, f"pswpin {2*n}\npswpout {4*n}\noom_kill 0".encode())},
                             extra=["--phase", phase])
            dirs.append(self.out)
        result = compare(dirs)
        last = result["observations"][-1]
        self.assertEqual(last["skin_c"], [37.0])
        self.assertEqual(last["battery_c"], 37.4)
        self.assertEqual(last["since_previous"]["cpu_busy_percent"], 25)
        self.assertEqual(last["since_previous"]["swap_in_pages"], 2)
        self.assertIsNone(last["since_previous"]["systemui_frames"])
        with self.assertRaises(ValueError):
            compare(list(reversed(dirs)))
        self.run_session(model="SM-A556B", extra=["--phase", "switch"])
        with self.assertRaisesRegex(ValueError, "Mixed devices"):
            compare(dirs[:3]+[self.out])
