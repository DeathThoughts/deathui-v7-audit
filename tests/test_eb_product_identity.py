"""Keep A556B recovery diagnostics distinct from the effective Android build."""
import contextlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from test_eb_panic_check import check, product_reply, PRIVATE, PRODUCT


class ProductTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="product identity ")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def test_only_explicit_transitions_in_retained_records(self):
        data = self.tmp / "log"
        data.write_text("old A556BXXSIDZI3 release\nro.build.version.sdk=36\n"
                        "init: Overriding previous property 'ro.build.version.incremental':"
                        "'S741BXXS3AZK1' with new value 'A556BXXSIDZI3'\n"
                        "init: Overriding previous property 'ro.build.version.sdk':'37' with new value '36'\n"
                        "init: Overriding previous property 'other':'37' with new value '36'\n")
        result = check.local_record(data)
        self.assertEqual(result["identity_evidence"], {"donor_to_dzi3": [3], "sdk_37_to_36": [4]})
        self.assertFalse(result["incidents"])

    def test_validation_and_privacy(self):
        size = str(check.OBSERVED_PRODUCT)
        for source, content, status in (
            ("mounted_file", "global_dzi3\nproduct_sdk36", "file_markers"),
            ("erofs_file", "product_byi1", "file_markers"),
            ("unlocated_strings", "global_dzi3", "hints_only"),
            ("erofs_file", None, "no_markers"),
            ("mounted_file", PRIVATE, "unexpected_output"),
            ("other", "global_sdk37", "unexpected_output"),
        ):
            raw = (size + "\n" + source + "\n" + (content or "")).encode()
            with patch.object(check, "adb", side_effect=[product_reply(), (0, raw)]):
                result = check.product_identity(PRODUCT)
            self.assertEqual(result["properties"]["status"], status)
            self.assertNotIn(PRIVATE, str(result))
        with self.assertRaises(ValueError):
            check.property_command("1; unexpected")

    def test_missing_or_changed_device(self):
        for rc, raw in ((124, b""), (41, PRIVATE.encode()), (0, b"unknown")):
            with patch.object(check, "adb", return_value=(rc, raw)) as adb:
                result = check.product_identity(PRODUCT)
                self.assertEqual(adb.call_count, 1)
                self.assertEqual(result["properties"]["status"], "unconfirmed_erofs")
                self.assertNotIn(PRIVATE, str(result))
        for rc, raw in ((0, b"1\nmounted_file\nglobal_dzi3"), (54, b"partial"), (124, b"")):
            with patch.object(check, "adb", side_effect=[product_reply(), (rc, raw)]):
                result = check.product_identity(PRODUCT)
                self.assertNotIn("labels", result["properties"])

    def test_product_only_does_not_read_android_reports(self):
        with contextlib.chdir(self.tmp), contextlib.redirect_stdout(io.StringIO()), \
                patch.object(check, "adb", return_value=(0, b"offline")) as device, \
                patch.object(check.eb_android_evidence, "inspect") as android, \
                patch.object(check, "local_record") as local:
            self.assertEqual(check.main(["--product"]), 2)
            android.assert_not_called()
            local.assert_not_called()
            device.assert_called_once_with("get-state")

    def test_optional_combined_collection_retains_partial_evidence(self):
        raw = f"{check.OBSERVED_PRODUCT}\nerofs_file\nglobal_dzi3\nglobal_sdk36\n".encode()
        with contextlib.chdir(self.tmp), contextlib.redirect_stdout(io.StringIO()), \
                patch.object(check, "adb", side_effect=[(0, b"recovery"), product_reply(), (0, raw)]), \
                patch.object(check.eb_android_evidence, "inspect", return_value={"status": "recovery_unconfirmed"}):
            self.assertEqual(check.main(["--product", "--android-evidence"]), 2)
        out, = self.tmp.glob("PanicCheck-*.json")
        report = json.loads(out.read_text())
        self.assertFalse(report["flash_approved"])
        self.assertEqual(report["android"]["status"], "recovery_unconfirmed")
        self.assertEqual(report["product"]["properties"]["labels"], ["global_dzi3", "global_sdk36"])
        self.assertNotIn("trace", report)

    @unittest.skipUnless(shutil.which("sh") and shutil.which("sed"), "requires a POSIX shell and sed")
    def test_fixed_filter_and_matching_mount(self):
        cmd = check.property_command(check.OBSERVED_PRODUCT)
        self.assertLess(len(cmd), 3900)
        self.assertTrue(cmd.startswith(check.boot.mapped_block("product")))
        self.assertNotRegex(cmd, r"\b(mount|su|reboot|setprop|wipe|rm|flash|format|dd)\b|>")
        subprocess.run(["sh", "-n", "-c", cmd], check=True)
        script = cmd.split("set -o pipefail; ", 1)[1]
        script = script.replace("/proc/self/mountinfo", "mountinfo").replace("/product/etc/build.prop", "build.prop")
        script = script.replace('cat "/sys/class/block/dm-$id/dev"', "echo 253:7")
        script = script.replace("command -v dump.erofs", "echo helper").replace(
            'dump.erofs --cat --path=/etc/build.prop "$dev"', "echo ro.product.build.version.incremental=A556BXXSABYI1")
        script = 'readlink() { echo build.prop; }; ' + script
        (self.tmp / "build.prop").write_bytes(("ro.product.build.version.incremental=A556BXXSIDZI3\n"
            "ro.build.version.incremental=A556BXXSIDZI3\nro.build.version.sdk=36\n"
            "#ro.build.version.sdk=35\nro.build.version.sdk=37" + PRIVATE + "\n").encode())
        for num, fs, match in (("253:7", "erofs", True), ("253:8", "erofs", False), ("253:7", "tmpfs", False)):
            (self.tmp / "mountinfo").write_bytes(f"1 2 {num} / /product ro,relatime - {fs} source ro\n".encode())
            run = subprocess.run(["sh", "-c", script], cwd=self.tmp, capture_output=True, timeout=10, check=True)
            expected = [b"mounted_file", b"product_dzi3", b"global_dzi3", b"global_sdk36"] if match else [
                b"erofs_file", b"product_byi1"]
            self.assertEqual(run.stdout.splitlines(), expected)
