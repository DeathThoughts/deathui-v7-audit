from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import inspect_eb_providers as p


class ProviderTests(unittest.TestCase):
    def test_dynamic_visibility(self):
        output = """
0x0001 (NEEDED) Shared library: [vendor.samsung.hardware.snap-V2-ndk.so]
12: 0 0 FUNC GLOBAL DEFAULT UND CreateSnapSession
13: 0 0 FUNC LOCAL DEFAULT 12 CreateSnapSession
14: 0 0 FUNC GLOBAL HIDDEN 12 CreateSnapSession
15: 0 0 FUNC WEAK DEFAULT 12 DestroySnapSession@@LIB
"""
        with patch.object(p.subprocess, "run") as call:
            call.return_value.stdout = output
            exports, needed = p.elf(Path("fixture"))
        self.assertEqual(needed, ["vendor.samsung.hardware.snap-V2-ndk.so"])
        self.assertEqual(exports, {"DestroySnapSession"})

    def test_unavailable_or_wrong_inventory_stops(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertFalse(p.regular(root, "missing"))
            with self.assertRaises(ValueError):
                p.inventory(root, p.eb.load())

    def test_lookup_reports_only_requested_regular_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "tuning").write_bytes(b"tuning")
            (root / "another").write_bytes(b"unused")
            self.assertEqual(p.camera_paths(root, {"tuning", "unknown"}), {
                "tuning": {"bytes": 6, "sha256": p.eb.digest(b"tuning")}, "unknown": None})
