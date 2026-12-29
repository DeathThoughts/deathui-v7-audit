"""Check profile-table validation against the selector's match rules."""
import importlib.util
from pathlib import Path
import unittest


OVERLAY = Path(__file__).resolve().parents[1] / "recovery/a55x/overlay/vendor_ramdisk"
SPEC = importlib.util.spec_from_file_location("order_module_ramdisk", OVERLAY / "order_module_ramdisk.py")
VALIDATOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VALIDATOR)


class ProfilesValidatorTests(unittest.TestCase):
    def test_distinct_keys_may_overlap_at_different_precedence(self):
        table = (
            b"6.1.177\t*\tbase-bank\n"
            b"6.1.177-vendor\t*\trelease-bank\n"
            b"6.1.177+vendor\t*\tplus-bank\n"
            b"6.1.177-vendor\t#1 SMP PREEMPT\tbuild-bank\n"
            b"*\t*\tfallback-bank\n"
        )
        self.assertEqual(
            VALIDATOR.profile_banks(table),
            {"base-bank", "release-bank", "plus-bank", "build-bank", "fallback-bank"},
        )

    def test_multiple_keys_can_reference_one_bank(self):
        table = b"6.1.93\t*\tstock\n6.1.177-vendor\t*\tstock\n*\t*\tstock\n"
        self.assertEqual(VALIDATOR.profile_banks(table), {"stock"})

    def test_duplicate_selector_keys_are_rejected(self):
        for key in (b"*\t*", b"6.1.177\t*", b"6.1.177-vendor\t*", b"6.1.177-vendor\t#1 SMP"):
            with self.subTest(key=key):
                table = key + b"\tbank-a\n" + key + b"\tbank-b\n"
                if key != b"*\t*":
                    table += b"*\t*\tbank-a\n"
                with self.assertRaisesRegex(ValueError, "duplicate kernel selector"):
                    VALIDATOR.profile_banks(table)

    def test_fallback_is_required(self):
        with self.assertRaisesRegex(ValueError, "missing fallback"):
            VALIDATOR.profile_banks(b"6.1.177-vendor\t*\tbank\n")

    def test_partial_fallback_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "fallback must use"):
            VALIDATOR.profile_banks(b"*\t#1 SMP\tbank\n*\t*\tbank\n")

    def test_malformed_selector_rows_are_rejected(self):
        for row in (b"6.1.177\t*", b"6.1.177\t\tbank", b"6.1.177\t*\tbank\textra"):
            with self.subTest(row=row):
                with self.assertRaisesRegex(ValueError, "expected three fields"):
                    VALIDATOR.profile_banks(row + b"\n*\t*\tbank\n")

    def test_long_selector_rows_are_rejected(self):
        row = b"6.1.177-" + b"x" * 510 + b"\t*\tbank\n"
        with self.assertRaisesRegex(ValueError, "invalid profile line"):
            VALIDATOR.profile_banks(row + b"*\t*\tbank\n")
