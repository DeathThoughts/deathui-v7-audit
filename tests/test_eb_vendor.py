"""Check the compact E/B vendor report and offline reader with synthetic files."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import audit_eb_vendor as audit
import eb_release as eb


class VendorTests(unittest.TestCase):
    def test_recorded_inventory_is_bound_to_each_profile(self):
        data = (ROOT / "references/eb-vendor-check.json").read_bytes().replace(b"\r\n", b"\n")
        self.assertEqual(eb.digest(data), "02ca6ed0f48117df3320887adbbeef009122f673a993402ffd80e951165b06a8")
        report = eb.decode(data)
        m = eb.load()
        self.assertEqual(report["candidate"], m["commit"])
        self.assertFalse(report["flash_approved"] or report["hardware_verified"])
        self.assertEqual(report["fsck_sha256"], audit.FSCK)
        self.assertEqual(report["layout_sha256"], eb.LAYOUT_SHA256)
        self.assertEqual(set(report["models"]), set(eb.MODELS))
        controls = audit.read_controls()["cases"]
        for model, row in report["models"].items():
            profile = m["profiles"][model]
            self.assertEqual(row["vendor_sha256"], profile["vendor"]["sha256"])
            self.assertEqual(row["firmware"], profile["firmware"])
            self.assertEqual(row["entries"]["file"], 1359 if model.endswith("E") else 1370)
            self.assertEqual(row["sole_content_difference"], audit.GPU)
            common = controls["control-7-" + model[-1]]["unmatched"]
            self.assertEqual(set(row["contracts"]), set(m["vintf_unresolved"]) - set(common))
            policy = row["audio_policy"]
            self.assertEqual(policy["audio_policy_configuration.xml"]["direct_a2dp_sinks"], [])
            base = policy["audio_policy_configuration_base.xml"]
            self.assertTrue(base["includes_bluetooth"])
            self.assertEqual(len(base["direct_a2dp_sinks"]), 3)
            self.assertEqual(base["direct_a2dp_sinks"], policy["bluetooth_audio_policy_configuration.xml"]["direct_a2dp_sinks"])

    def test_tree_accepts_only_the_reviewed_difference(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            gpu = root / audit.GPU
            gpu.parent.mkdir(parents=True)
            gpu.write_bytes(b"new")
            (root / "vendor/file").write_bytes(b"abc")
            stock = {"vendor/lib64": {"type": "directory"},
                     audit.GPU: {"type": "file", "size": 3, "sha256": eb.digest(b"old")},
                     "vendor/file": {"type": "file", "size": 3, "sha256": eb.digest(b"abc")}}
            expected = eb.digest(b"new")
            self.assertEqual(audit.verify_tree(root, stock, expected)["file"], 2)
            with self.assertRaises(ValueError):
                audit.verify_tree(root, stock, eb.digest(b"bad"))
            (root / "vendor/file").write_bytes(b"xyz")
            with self.assertRaises(ValueError):
                audit.verify_tree(root, stock, expected)
            (root / "vendor/file").unlink()
            with self.assertRaises(ValueError):
                audit.verify_tree(root, stock, expected)

    @unittest.skipIf(sys.platform == "win32", "EROFS symbolic link semantics are checked on Linux")
    def test_symlinks_are_compared_without_following(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            gpu = root / audit.GPU
            gpu.parent.mkdir(parents=True)
            gpu.write_bytes(b"new")
            symlink = root / "vendor/link"
            symlink.symlink_to("/vendor/unavailable")
            stock = {"vendor/lib64": {"type": "directory"},
                     audit.GPU: {"type": "file", "size": 3, "sha256": eb.digest(b"old")},
                     "vendor/link": {"type": "symlink", "target": "/vendor/unavailable"}}
            self.assertEqual(audit.verify_tree(root, stock, eb.digest(b"new"))["symlink"], 1)
            stock["vendor/link"]["target"] = "/vendor/wrong"
            with self.assertRaisesRegex(ValueError, "Link drift"):
                audit.verify_tree(root, stock, eb.digest(b"new"))

    def test_policy_requires_a_matching_mix_source_and_output(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "policy.xml"
            data = """<module><mixPort name="stream" role="source"/>
            <devicePort tagName="out" role="sink" type="AUDIO_DEVICE_OUT_BLUETOOTH_A2DP"/>
            <devicePort tagName="in" role="source" type="AUDIO_DEVICE_IN_BLUETOOTH_A2DP"/>
            <route sink="out" sources="stream"/><route sink="mic" sources="in"/></module>"""
            p.write_text(data)
            self.assertEqual(audit.policy_summary(p)["direct_a2dp_sinks"], ["out"])
            p.write_text(data.replace('sources="stream"', 'sources="unknown"'))
            with self.assertRaises(ValueError):
                audit.policy_summary(p)

    def test_dynamic_does_not_accept_a_same_count_dependency_swap(self):
        fake = " 0x01 (NEEDED) Shared library: [libX.so]\n 0x02 (SONAME) Library soname: [libY.so]\n"
        with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, fake)):
            self.assertEqual(audit.dynamic(Path("lib"), {"NEEDED": ["libX.so"], "SONAME": ["libY.so"]})["NEEDED"],
                             {"libX.so"})
            with self.assertRaisesRegex(ValueError, "ELF differs"):
                audit.dynamic(Path("lib"), {"NEEDED": ["libZ.so"], "SONAME": ["libY.so"]})

    def test_invalid_tool_never_runs(self):
        with tempfile.TemporaryDirectory() as d, patch.object(eb, "check_vendor_layout"), \
                patch.object(subprocess, "run") as call:
            path = Path(d) / "fsck"
            path.write_bytes(b"other")
            with self.assertRaisesRegex(ValueError, "Unrecognized fsck"):
                audit.audit(Path(d), Path(d) / "layout", path)
            call.assert_not_called()
