"""Read-only panic triage with synthetic records, no device or real logs."""
import contextlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from test_eb_runtime import LOCK, PRIVATE
import eb_panic_check as check
import pack_eb_panic

PRODUCT = LOCK["profiles"][check.boot.MODEL]["stock"]["product"]
SAMPLE = f"""[    1.000599] decon: decon update timeout {PRIVATE}
[    1.379003] Kernel panic - not syncing: Attempted to kill init! {PRIVATE}
[    1.382550] Call trace:
[    1.400881]   do_exit+0xdead/0x3bc [private_module]
[    1.403451]   unknown_personal_name+0x1/0x3aa
[    1.408000] ---[ end Kernel panic - not syncing: Attempted to kill init! ]---
[    1.504899] reboot: Restarting system...
"""


def product_reply(size=check.OBSERVED_PRODUCT, extent=2010128384, digest="a" * 64):
    fields = (extent // 4096).to_bytes(4, "little").hex(" ")
    return 0, f"{size}\ne2 e1 f5 e0\n 0c\n {fields}\n{digest}  -\n".encode()


class PanicTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="Incident test ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = self.root / "last_kmsg.txt"

    def analyze(self, text):
        self.file.write_text(text, encoding="utf-8")
        report = check.local_record(self.file)
        self.assertNotIn(PRIVATE, str(report))
        self.assertNotIn("0xdead", str(report))
        self.assertNotIn("private_module", str(report))
        self.assertNotIn("personal_name", str(report))
        return report

    def test_preceding_display_message_is_separate_from_reason(self):
        report = self.analyze(SAMPLE)
        self.assertEqual((report["headlines"], report["end_banners"]), (1, 1))
        i, = report["incidents"]
        self.assertEqual(i["line"], 2)
        self.assertEqual(i["reason_matches"], ["init_exit"])
        self.assertEqual(i["before"][0]["delta_ms"], -379)
        self.assertIn("decon_update", i["before"][0]["markers"])
        self.assertEqual(i["after"][1]["markers"], ["frame_do_exit"])
        self.assertEqual(i["after"][-1]["markers"], ["restart_or_poweroff"])

    def test_named_frame_unknown_reason_and_separate_boot(self):
        r = self.analyze("decon: decon update timeout\nLinux version 6.1\n"
                         "Kernel panic - not syncing: " + PRIVATE + "\n"
                         "exynos_drm_report_dpu_fault+0x1a/0x2b\n"
                         "Kernel panic - not syncing: underrun\n")
        a, b = r["incidents"]
        self.assertFalse(a["before"])
        self.assertFalse(a["reason_matches"])
        self.assertIn("frame_exynos_drm_report_dpu_fault", a["after"][0]["markers"])
        self.assertEqual(b["reason_matches"], ["underrun"])

    def test_truncated_banner_alone_and_no_panic(self):
        r = self.analyze("---[ end Kernel panic - not syncing: watchdog ]---")
        self.assertEqual(r["footer_only"]["reason_matches"], ["watchdog"])
        self.assertEqual(r["headlines"], 0)
        self.assertEqual(r["status"], "no_headline")
        self.assertEqual(self.analyze("decon: timeout\n")["incidents"], [])
        self.assertEqual(self.analyze("")["status"], "missing_empty_or_oversize")

    def test_utf16_saved_record_and_multiple_launches(self):
        self.file.write_bytes(SAMPLE.encode("utf-16"))
        with patch.object(check, "adb") as adb, contextlib.chdir(self.root), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            for _ in range(2):
                self.assertEqual(check.main([]), 0)
            adb.assert_not_called()
            self.assertNotIn(PRIVATE, output.getvalue())
        self.assertEqual(len(list(self.root.glob("PanicCheck-*.json"))), 2)

    def test_product_length_and_prefix_are_independent(self):
        for size, extent, digest, status in (
            (check.OBSERVED_PRODUCT, 2010128384, "a"*64, "prefix_only"),
            (check.OBSERVED_PRODUCT, 1850003456, PRODUCT["sha256"], "prefix_only"),
            (PRODUCT["bytes"], 1850003456, PRODUCT["sha256"], "whole_matches"),
        ):
            with patch.object(check, "adb", return_value=product_reply(size, extent, digest)):
                report = check.product(PRODUCT)
            self.assertEqual(report["status"], status)
            self.assertEqual(report["filesystem_exceeds_reference"], extent > PRODUCT["bytes"])
            self.assertEqual(report["reference_prefix"], "matches" if digest == PRODUCT["sha256"] else "differs")
            self.assertNotIn(digest, str(report))

    def test_malformed_and_missing_device_data_are_not_matches(self):
        with patch.object(check, "adb", return_value=(0, PRIVATE.encode())):
            for r in [check.phone_record(), check.product(PRODUCT), check.modules()]:
                self.assertNotIn(PRIVATE, str(r))
                self.assertIn(r["status"], ("unavailable", "unavailable_or_partial", "unexpected_output"))
        with patch.object(check, "adb", return_value=(124, b"1\npanic_header\n")):
            self.assertEqual(check.phone_record()["status"], "unavailable_or_partial")
        with patch.object(check, "adb", side_effect=[(0, b"2\npanic_header\n"), (0, b"9\npanic_header\n")]):
            self.assertEqual(check.phone_record()["status"], "record_changed")

    def test_wrong_recovery_stops_reads(self):
        with patch.object(check, "adb", side_effect=[(0, b"device\n"), (41, PRIVATE.encode())]) as adb, \
                contextlib.chdir(self.root), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(check.main(["--adb"]), 2)
        self.assertEqual(adb.call_count, 2)
        out, = self.root.glob("PanicCheck-*.json")
        self.assertNotIn(PRIVATE, out.read_text())

    @unittest.skipUnless(shutil.which("sh") and shutil.which("sed"), "requires a POSIX shell and sed")
    def test_real_shell_filter_and_product_command(self):
        def fake(*args, **kwargs):
            cmd = args[-1]
            self.assertTrue(cmd.startswith(check.boot.GUARD))
            self.assertLess(len(cmd), 3900)
            if "blockdev" in cmd:
                self.assertIn("dm/name", cmd)
                self.assertIn("head -c " + str(PRODUCT["bytes"]), cmd)
                self.assertNotIn("of=", cmd)
                self.assertNotIn(">", cmd)
                subprocess.run(["sh", "-n", "-c", cmd], check=True)
                return product_reply()
            if "/lib/modules/" in cmd:
                subprocess.run(["sh", "-n", "-c", cmd], check=True)
                return 0, "".join(v + "  -\n" for v in check.MODULES.values()).encode()
            self.assertIn("/proc/last_kmsg", cmd)
            script = cmd[cmd.index("set -o pipefail; "):].replace(" < /proc/last_kmsg", "")
            run = subprocess.run(["sh", "-c", script.removeprefix("set -o pipefail; ")], input=SAMPLE.encode(), capture_output=True, timeout=15)
            self.assertEqual(run.returncode, 0)
            self.assertNotIn(PRIVATE.encode(), run.stdout)
            return 0, run.stdout

        with patch.object(check, "adb", side_effect=fake):
            self.assertEqual(check.product(PRODUCT)["status"], "prefix_only")
            self.assertEqual(set(check.modules()["files"].values()), {"matches"})
            report = check.phone_record()
        self.assertEqual(report["headlines"], 1)
        incident, = report["incidents"]
        self.assertEqual(incident["reason_matches"], ["init_exit"])
        self.assertEqual(incident["after"][1]["markers"], ["frame_do_exit"])
        self.assertEqual(report["end_banners"], 1)

    def test_standalone_kit(self):
        dest = self.root / "Panic check.zip"
        self.assertEqual(pack_eb_panic.pack(dest), pack_eb_panic.pack(self.root / "another.zip"))
        with ZipFile(dest) as archive:
            self.assertEqual(set(archive.namelist()), {"README.txt", "__main__.py", "eb-beta1.json",
                "eb_release.py", "eb_runtime.py", "eb_boot_check.py", "eb_panic_check.py", "eb_android_evidence.py"})
        self.file.write_text(SAMPLE)
        subprocess.run([sys.executable, "-I", str(dest)], cwd=self.root, check=True, timeout=15, capture_output=True)
        out, = self.root.glob("PanicCheck-*.json")
        text = out.read_text()
        self.assertNotIn(PRIVATE, text)
        result = json.loads(text)
        self.assertEqual(result["trace"]["headlines"], 1)
        self.assertFalse(result["flash_approved"])
