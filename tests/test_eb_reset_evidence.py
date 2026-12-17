"""Regression checks for interrupted boots and system-only rescue diagnostics."""
import contextlib
import gzip
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from test_eb_runtime import PRIVATE
import eb_android_evidence as evidence
import eb_panic_check as check


class ResetTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="two attempts ")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def record(self, data):
        path = self.tmp / "saved"
        path.write_bytes(data.encode())
        return check.local_record(path)

    def test_corrupted_prefix_with_independent_callback_and_previous_rescue(self):
        result = self.record(
            "[   4.001] persist.sys.boot.reason : reboot,rescueparty_by_bootchecker R2\n"
            "[   9.501] old\x08[   9.725] drm: framestart timeout\n"
            "[  10.000] K?rnel p.nic - not syncing: Hard Reset Hook\n"
            "[  10.001] hard_reset_hook_callback+0x10/0x40\n"
            "[  10.150] wait until warm or manual reset is triggered\n"
            "[  35.000] Infinite reset happened\n"
            "[  35.020] init: Got shutdown_command 'reboot,rescueparty_by_bootchecker R2'\n"
            "[  40.100] sec_reboot (0, rescueparty_by_bootchecker R2)\n")
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["recovered_prefix_lines"], [3])
        events = result["reset_evidence"]
        self.assertEqual(events["bootchecker_request"], [{"line": 7, "uptime_ms": 35020}])
        self.assertEqual(events["bootchecker_history"][0]["line"], 1)
        self.assertEqual(events["bootchecker_reboot"][0]["line"], 8)
        incident, = result["incidents"]
        self.assertEqual(incident["reason_matches"], ["hard_reset_hook"])
        self.assertEqual(incident["before"][-1]["delta_ms"], -275)
        self.assertNotIn("bootchecker_request", str(incident["after"]))

    def test_isolated_reason_is_not_a_new_reset(self):
        for tail in ("", "Linux version 6.1\nhard_reset_hook_callback+0x1/0x10\n"):
            result = self.record("save_prev_offreason: rescueparty_by_bootchecker R2\n"
                                 "damaged - not syncing: Hard Reset Hook\n" + tail)
            self.assertNotIn("bootchecker_request", result["reset_evidence"])
            self.assertEqual(result["headlines"], 0)

    def test_unrelated_usb_reset_and_intact_panic(self):
        report = self.record("usbpd_snk_hard_reset\nKernel panic - not syncing: Hard Reset Hook\n")
        self.assertEqual(report["status"], "headlines")
        self.assertEqual(report["recovered_prefix_lines"], [])
        self.assertEqual(report["incidents"][0]["reason_matches"], ["hard_reset_hook"])

    def test_unknown_output_is_never_saved(self):
        for tag in (*evidence.TAGS, "rescue_history"):
            result = evidence.parse(tag, 0, ("begin\n" + PRIVATE + "\nend\n").encode())
            self.assertEqual(result["status"], "unexpected_output")
            self.assertNotIn(PRIVATE, str(result))
        with self.assertRaises(ValueError):
            evidence.command("unrecognized")
        self.assertEqual(evidence.parse("system_server_crash", 52, b"begin\nfatal_java\n")["status"], "incomplete")

    def test_authorization_guard_and_empty_reports(self):
        with patch.object(evidence, "adb", side_effect=[(0, b"recovery"), (41, PRIVATE.encode())]) as adb:
            self.assertEqual(evidence.inspect()["status"], "recovery_unconfirmed")
            self.assertEqual(adb.call_count, 2)
        with patch.object(evidence, "adb", side_effect=[(0, b"device\n"), (0, b"ready\n")] + [(0, b"")] * 4), \
                patch.object(check, "local_record") as local, patch.object(check, "adb") as extra, \
                contextlib.chdir(self.tmp), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(check.main(["--android-evidence"]), 2)
            local.assert_not_called()
            extra.assert_not_called()
        out, = self.tmp.glob("PanicCheck-*.json")
        data = json.loads(out.read_text())
        self.assertIn("absent_or_unreadable", str(data))
        self.assertFalse(data["flash_approved"])

    @unittest.skipUnless(shutil.which("sh") and shutil.which("sed") and shutil.which("gzip"), "requires shell tools")
    def test_device_filter_on_synthetic_private_records(self):
        db = self.tmp / "dropbox"
        db.mkdir()
        (db / "data_app_crash@1000.txt").write_text("ClassNotFoundException")
        (db / "system_server_crash@1001.txt").write_text(
            "FATAL EXCEPTION IN SYSTEM PROCESS\nCaused by: java.lang.NullPointerException " + PRIVATE)
        (db / "system_server_crash@1002.txt.gz").write_bytes(gzip.compress(
            ("Failed to start service " + PRIVATE + "\nPermission denial").encode()))
        (self.tmp / "uiderrors.txt").write_text("PackageWatchdog: RescueParty " + PRIVATE)
        for tag in (*evidence.TAGS, "rescue_history"):
            cmd = evidence.command(tag)
            self.assertLess(len(cmd), 3900)
            self.assertTrue(cmd.startswith(check.boot.GUARD))
            self.assertNotRegex(cmd, r"\b(mount|su|reboot|setprop|wipe|rm|flash|format|dd)\b|>")
            cmd = cmd.removeprefix(check.boot.GUARD).removeprefix("set -o pipefail; ")
            run = subprocess.run(["sh", "-c", cmd.replace("/data/system/", "./")], cwd=self.tmp,
                                 capture_output=True, timeout=12, check=True)
            self.assertNotIn(PRIVATE.encode(), run.stdout)
            row = evidence.parse(tag, 0, run.stdout)
            if tag == "system_server_crash":
                self.assertEqual(row["records"], [["fatal_java", "nested_cause", "null_pointer"], ["system_service_start", "policy_permissions"]])
            elif tag == "rescue_history":
                self.assertEqual(row["records"], [["rescue_event", "package_watchdog"]])
            else:
                self.assertEqual(row["status"], "absent_or_unreadable")
