"""Exercise the short field protocol without a connected device or proprietary files."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from test_eb_runtime import LOCK, PRIVATE, responses
import audit_eb_camera as camera
import eb_night as night
import eb_runtime as runtime
import pack_eb_night as packer


class NightTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="Night kit ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.addCleanup(os.umask, os.umask(0o077))
        self.commands = []

    def run_attempts(self, answers, changes=None, model="SM-A556E", records=True):
        models = "\n".join(pin["sha256"] + "  /" + key for key, pin in night.eb.SWISP_MODELS.items())
        local = "\n".join(pin["sha256"] + "  /" + key for key, pin in night.eb.LOCALTM_FILES.items())
        replies = {"sha256sum /vendor/etc/saiv/": (0, models.encode()),
                   "sha256sum /system/saiv/": (0, local.encode()), **responses(model)}
        replies["logcat"] = (0, b"camera_service_seen\r\n")
        replies.update(changes or {})

        def fake(*args):
            command = args[-1].removeprefix("set -o pipefail; ")
            self.commands.append(command)
            for prefix, value in replies.items():
                if command.startswith(prefix):
                    return value
            self.fail("Unexpected ADB call " + command)

        args = ["--model", model, "--tester", "Synthetic", "--region", "EUX" if model.endswith("B") else "XID"]
        if records:
            args.append("--records")
            answers = [LOCK["system"]["sha256"], LOCK["profiles"][model]["vendor"]["sha256"], *answers]
        with contextlib.chdir(self.root), patch.object(runtime, "adb", side_effect=fake), \
                patch("sys.stdin.isatty", return_value=True), patch("builtins.input", side_effect=answers), \
                contextlib.redirect_stdout(io.StringIO()):
            code = night.main(args)
        self.out, = self.root.glob("Night-*")
        report = json.loads((self.out / "summary.json").read_text())
        self.assertEqual(report["exit_code"], code)
        self.assertFalse(report["flash_approved"])
        self.assertEqual(report["protocol"], "night-v1")
        self.rows = {row["test"]: row for row in report["results"]}
        for file in self.out.rglob("*"):
            if file.is_file():
                self.assertNotIn(PRIVATE, file.read_text())
        for cmd in self.commands:
            self.assertNotRegex(cmd, r"\b(su|setprop|reboot|remount|push|pull|settings|install|disable|rm|dd)\b|logcat -c")
        return report

    def test_each_attempt_uses_its_own_clock_and_manual_stage(self):
        report = self.run_attempts(["p", "c", "r", "s"])
        self.assertEqual(report["exit_code"], 1)
        self.assertEqual(self.commands.count("date +%s.%N"), 4)
        self.assertEqual(sum("-T 1797379012.123456789 " in cmd for cmd in self.commands), 4)
        self.assertEqual(self.rows["daylight"]["status"], "PASS")
        self.assertIn("capture", self.rows["low_light"]["evidence"])
        self.assertIn("processing", self.rows["night"]["evidence"])
        self.assertIn("saved", self.rows["night_reopen"]["evidence"])
        self.assertEqual(self.rows["night_signals"]["status"], "PASS")
        self.assertEqual(report["live_file_checks"], "selected checks match")
        self.assertEqual(self.rows["swisp_models"]["status"], "PASS")

    def test_default_checks_both_original_host_images(self):
        with patch.object(night.eb, "check_file") as verify:
            result = self.run_attempts(["p"] * 4, model="SM-A556B", records=False)
        self.assertEqual(result["exit_code"], 0)
        self.assertIn("verified host images", result["provenance"])
        self.assertEqual(len(verify.call_args_list), 2)
        for call, pin in zip(verify.call_args_list, (LOCK["system"], LOCK["profiles"]["SM-A556B"]["vendor"])):
            self.assertEqual(call.args[0].name, pin["file"])
            self.assertEqual(call.args[1], pin)
            self.assertEqual(call.kwargs, {"erofs": True})

    def test_wrong_vendor_record_stops_before_adb(self):
        with patch("builtins.input", side_effect=[LOCK["system"]["sha256"],
                                                 LOCK["profiles"]["SM-A556B"]["vendor"]["sha256"]]), \
                patch.object(runtime, "adb") as adb, patch("sys.stdin.isatty", return_value=True), \
                contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(night.main(["--region", "XID", "--model", "SM-A556E",
                                         "--tester", "Synthetic", "--records"]), 2)
            adb.assert_not_called()

    def test_wrong_live_firmware_stops_before_shots(self):
        report = self.run_attempts([], {"getprop ro.vendor.build.version.incremental": (0, b"A556BXXSABYI1")})
        self.assertEqual(report["exit_code"], 2)
        self.assertEqual(report["counts"]["NOT TESTED"], 4)
        self.assertNotIn("date +%s.%N", self.commands)

    def test_skip_all_has_no_log_fallback(self):
        report = self.run_attempts([""] * 4)
        self.assertEqual(report["exit_code"], 3)
        self.assertEqual(report["counts"]["NOT TESTED"], 4)
        self.assertFalse(any("logcat" in cmd for cmd in self.commands))

    def test_bad_clock_cannot_be_used_in_shell(self):
        report = self.run_attempts(["p"] * 4, {"date +%s.%N": (0, b"1797379012.12; echo unexpected")})
        self.assertEqual(report["exit_code"], 3)
        self.assertFalse(any("logcat" in cmd or "echo unexpected" in cmd for cmd in self.commands))

    def test_independent_localtm_map_drift_is_not_an_overlay_failure(self):
        name = next(iter(night.eb.LOCALTM_FILES))
        drift = ("0" * 64 + "  /" + name).encode()
        report = self.run_attempts(["p"] * 4, {"sha256sum /system/saiv/": (0, drift)})
        self.assertEqual(report["exit_code"], 1)
        self.assertEqual(self.rows["localtm_map"]["status"], "FAIL")
        self.assertEqual(self.rows["overlay_visible"]["status"], "PASS")
        self.assertEqual(report["live_file_checks"], "incomplete or changed")

    def test_incomplete_or_personal_data_do_not_pass(self):
        data = ("night_composer_seen\n" + PRIVATE + "\n").encode()
        report = self.run_attempts(["p"] * 4, {"logcat": (124, data), "sha256sum /vendor/etc/": (1, b"")})
        self.assertEqual(report["live_file_checks"], "incomplete or changed")
        self.assertEqual(report["exit_code"], 3)
        self.assertEqual(self.rows["night_signals"]["status"], "WARNING")
        self.assertEqual((self.out / "evidence/night_signals.txt").read_text(), "night_composer_seen\n")

    def test_marker_does_not_overrule_observation(self):
        report = self.run_attempts(["p"] * 4, {"logcat": (0, b"snap_open_error\n")})
        self.assertEqual(report["exit_code"], 3)
        self.assertEqual(self.rows["night"]["status"], "PASS")
        self.assertEqual(self.rows["night_signals"]["status"], "WARNING")

    def test_real_sed_emits_only_matching_labels(self):
        shell = "bash" if os.name != "nt" else str(Path(os.environ["ProgramFiles"]) / "Git/bin/bash.exe")
        lines = ["dlopen failed", "libAIQSolution_MPI", PRIVATE,
                 "fail to load library(libMultiFrameProcessing30.camera.samsung.so)",
                 "CameraService dlopen failed libAIQSolution_MPI and libLocalTM_pcc",
                 "snap open failed(-1)", "SuperNightNodeChainComposer error 2710200",
                 "pcc_wide_night.json not found", "FATAL EXCEPTION: PostProcessThread",
                 "failed to read map file. use global tone map file.", "tune file is invalid. scene is 1",
                 "failed to open /system/saiv/localtm/pcctune.dat",
                 "Dynamic loading of PCC Failed", "fail to load library(libObjectDetector_v1.camera.samsung.so)",
                 "ISehSnap UNKNOWN_TRANSACTION", "libSwIsp_wrapper_v1 loaded successfully"]
        output = subprocess.run([shell, "-c", night.filters()], input="\n".join(lines) + "\n", text=True,
                                capture_output=True, check=True, timeout=15)
        self.assertCountEqual(output.stdout.splitlines(),
                              ["multiframe_load_error", "camera_service_seen", "aiq_load_error",
                               "localtm_load_error", "snap_open_error", "night_composer_seen",
                               "node_2710200_error", "tuning_read_error", "postprocess_exception_seen",
                               "snap_transaction_error", "localtm_fallback", "localtm_invalid",
                               "pcc_load_error", "object_detector_load_error", "localtm_default_read_error"])

    def test_executable_zip_is_self_contained_and_repeatable(self):
        dest = self.root / "Night test.zip"
        self.assertEqual(packer.pack(dest), packer.pack(self.root / "other.zip"))
        with self.assertRaises(FileExistsError):
            packer.pack(dest)
        with ZipFile(dest) as kit:
            self.assertEqual(set(kit.namelist()), {"eb_night.py", "eb_runtime.py", "eb_release.py",
                                                   "__main__.py", "eb-beta1.json", "README.txt"})
        cli = subprocess.run([sys.executable, "-I", str(dest), "--help"], cwd=self.root, check=True,
                             capture_output=True, text=True, timeout=15)
        self.assertIn("--records", cli.stdout)
        probe = "import sys; sys.path.insert(0,sys.argv[1]); import eb_night; print(eb_night.load_reference()['commit'])"
        result = subprocess.run([sys.executable, "-I", "-c", probe, str(dest)], cwd=self.root,
                                check=True, capture_output=True, text=True, timeout=15)
        self.assertEqual(result.stdout.strip(), LOCK["commit"])


class TuningTests(unittest.TestCase):
    def test_literal_outside_overlay_is_not_a_map_dependency(self):
        report = camera.inspect_tuning(b"pcc_wide.json\0pcc_tele2.json\0pcc_wide.json", b"1_0_A  pcc_wide.json\n",
                                       {camera.CONFIG + "pcc_wide.json"})
        self.assertEqual(report["keys"], 1)
        self.assertEqual(report["aiq_literal_count"], 2)
        self.assertEqual(report["literals_outside_payload"], ["pcc_tele2.json"])
        self.assertFalse(report["runtime_selection_verified"])

    def test_reject_missing_target_duplicate_key_empty_or_relative_path(self):
        row = b"1_0_A pcc_wide.json\n"
        for data in (b"", row * 2, b"1_0_A ../pcc_wide.json", b"1_0_A pcc_missing.json"):
            with self.subTest(row=data), self.assertRaises(ValueError):
                camera.inspect_tuning(b"", data, {camera.CONFIG + "pcc_wide.json"})
