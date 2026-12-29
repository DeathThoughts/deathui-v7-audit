"""Synthetic A556B incident checks. No phone, private logs or proprietary images."""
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
import eb_boot_check as boot
import pack_eb_boot

B = LOCK["profiles"]["SM-A556B"]
E = LOCK["profiles"]["SM-A556E"]
LOG = """init: First stage mount skipped (recovery mode)
stock_tee: using TEE from /vendor/tee_compat/A556BXXSABYI1 via copy
SKeymint initialization is completed
recovery: __mount(source=/dev/block/dm-5,target=/data,type=f2fs)=0: Success
Installed de key for user 0
Failed to find working ce key for user 0
"""


def measured(pin):
    return 0, f"{pin['bytes']}\r\n{pin['sha256']}  -\r\n".encode()


class IncidentTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="A55 test ")
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.calls = []

    def collect(self, *args, changes=None):
        def fake(*command, timeout=20):
            self.calls.append(command)
            if command == ("get-state",):
                key, reply = "state", (0, b"recovery\r\n")
            else:
                self.assertEqual(command[0], "shell")
                code = command[1]
                self.assertTrue(code.startswith(boot.GUARD))
                # Ignore quoted sed patterns such as "Failed to mount". Inspect shell words.
                executable = code.split("LC_ALL=C sed", 1)[0]
                self.assertNotRegex(executable, r"\b(su|mount|reboot|wipe|rm|flash|setprop|dd|format)\b|>|\badb root\b")
                if code == boot.GUARD + "echo ready":
                    key, reply = "preflight", (0, b"ready\n")
                elif code == boot.previous_command():
                    key, reply = "history", (0, b"start_console\ninit_fatal\ninit_fatal\n")
                else:
                    self.assertEqual(timeout, 180)
                    key, = [p for p in boot.PARTS if f"/by-name/{p})" in code]
                    self.assertIn("dm/name", code)
                    self.assertIn("sha256sum <", code)
                    pin = {"system": LOCK["system"], "vendor": B["vendor"]}.get(key, B["stock"][key])
                    reply = measured(pin)
            return (changes or {}).get(key, reply)

        with contextlib.chdir(self.tmp), patch.object(boot, "adb", side_effect=fake), \
                contextlib.redirect_stdout(io.StringIO()) as stdout:
            before = set(self.tmp.glob("BootCheck-*.json"))
            code = boot.main(list(args))
            dest, = set(self.tmp.glob("BootCheck-*.json")) - before
            data = dest.read_text(encoding="utf-8")
        self.assertNotIn(PRIVATE, stdout.getvalue() + data)
        report = json.loads(data)
        self.assertEqual(code, report["exit_code"])
        self.assertFalse(report["flash_approved"])
        self.assertEqual(report["boot"], "NOT TESTED")
        return report

    def test_same_timestamp_preserves_prior_output(self):
        instant = boot.datetime(2026, 12, 17, tzinfo=boot.timezone.utc)
        with patch.object(boot, "datetime") as clock:
            clock.now.return_value = instant
            self.collect("--logs", ".")
            first, = self.tmp.glob("BootCheck-*.json")
            original = first.read_bytes()
            self.collect("--images", ".")
        self.assertEqual(len(list(self.tmp.glob("BootCheck-*.json"))), 2)
        self.assertEqual(first.read_bytes(), original)

    def test_recovery_context_and_stage_order(self):
        (self.tmp / "logcat.log").write_text(LOG + PRIVATE)
        (self.tmp / "recovery.log").write_text("Starting OrangeFox Recovery\nUnable to mount '/data'\n"
            "Successfully decrypted metadata encrypted data partition\nFailed to get secdis data\n"
            "Failed to decrypt user 0\n" + PRIVATE)
        (self.tmp / "dmesg (2).log").write_text('comm="recovery" scontext=u:r:recovery:s0\n')
        (self.tmp / "unrelated.log").write_text("Kernel panic - not syncing\n" + PRIVATE)
        report = self.collect("--logs", ".")
        self.assertFalse(self.calls)
        rows = {row["source"]: row["first_line"] for row in report["local_logs"]}
        self.assertEqual(set(rows), {"logcat", "dmesg", "recovery"})
        self.assertTrue(all("recovery_session" in row for row in rows.values()))
        self.assertEqual(rows["logcat"]["de_installed"], 5)
        self.assertEqual(rows["logcat"]["ce_unavailable"], 6)
        self.assertEqual(rows["recovery"]["user_unlock_failed"], 5)
        self.assertNotIn("kernel_panic", str(report))

    def test_private_previous_and_current_never_joined(self):
        (self.tmp / "console-ramoops-0").write_bytes(b"Kernel panic - not syncing: " + PRIVATE.encode())
        (self.tmp / "logcat.log").write_text(LOG)
        (self.tmp / "pmsg-ramoops-0").write_bytes(b"\xff\x00" + PRIVATE.encode())
        result = self.collect("--logs", str(self.tmp))
        self.assertEqual(result["exit_code"], 2)
        previous, current, binary = result["local_logs"]
        self.assertTrue(previous["archive_candidate"])
        self.assertEqual(previous["first_line"], {"kernel_panic": 1})
        self.assertFalse(current["archive_candidate"])
        self.assertEqual(binary["status"], "no_markers")

    def test_missing_and_truncated_local_files(self):
        self.assertEqual(self.collect("--logs", "absent")["exit_code"], 2)
        (self.tmp / "dmesg-ramoops-0").write_bytes(b"")
        (self.tmp / "last_kmsg").write_bytes(b"A" * 17000)
        rows = self.collect("--logs", ".")["local_logs"]
        self.assertEqual(rows[0]["status"], "empty_or_oversize")
        self.assertTrue(rows[1]["partial"])
        self.assertEqual(self.collect("--images", ".")["exit_code"], 2)

    def test_matching_six_partitions_do_not_prove_boot(self):
        result = self.collect("--adb", changes={"state": (0, b"device\n")})
        self.assertEqual(result["exit_code"], 0)
        session = result["recovery"]
        self.assertEqual(session["logical"]["system"]["sha256"], LOCK["system"]["sha256"])
        self.assertEqual(session["logical"]["vendor"]["matches"], ["SM-A556B_candidate"])
        self.assertEqual(session["previous_candidates"]["records"][0]["markers"], ["init_fatal"])
        self.assertEqual(len(self.calls), 9)

    def test_other_variant_vendor_warning_and_unverified_allocation(self):
        result = self.collect("--adb", changes={"vendor": measured(E["vendor"]), "product": (0, b"2010505216\n")})
        rows = result["recovery"]["logical"]
        self.assertEqual(rows["vendor"]["matches"], ["SM-A556E_candidate"])
        self.assertEqual(rows["product"]["status"], "different_length_unverified")
        self.assertEqual(result["exit_code"], 2)

    def test_no_raw_or_unverified_hash_output(self):
        result = self.collect("--adb", changes={
            "vendor": (0, f"{B['vendor']['bytes']}\n{'1'*64}  -\n".encode()),
            "product": (0, PRIVATE.encode()), "history": (0, b"start_console\n" + PRIVATE.encode()),
            "odm": (44, PRIVATE.encode())})
        self.assertNotIn("1" * 64, str(result))
        self.assertEqual(result["recovery"]["logical"]["vendor"]["status"], "unknown_content")
        self.assertEqual(result["recovery"]["previous_candidates"]["status"], "unexpected_output")
        self.assertEqual(result["exit_code"], 2)

    def test_adb_failure_or_wrong_recovery_stops_before_reads(self):
        for key, reply, count in [("state", (127, b""), 1), ("state", (0, b"sideload"), 1),
                                  ("preflight", (41, PRIVATE.encode()), 2), ("preflight", (0, b""), 2)]:
            self.calls.clear()
            result = self.collect("--adb", changes={key: reply})
            self.assertEqual(result["exit_code"], 2)
            self.assertEqual(len(self.calls), count)

    def test_missing_partial_and_timeout_are_visible(self):
        for reply in [(0, b""), (0, b"compressed\n"), (0, b"start_pmsg\n"),
                      (42, b"start_console\nnative_fatal\n")]:
            self.assertEqual(self.collect("--adb", changes={"history": reply})["exit_code"], 2)
        result = self.collect("--adb", changes={"system": (124, PRIVATE.encode())})
        self.assertEqual(set(result["recovery"]["logical"]), {"system", "vendor"})
        self.assertEqual(result["exit_code"], 2)
        self.assertNotIn("logical", self.collect("--adb", changes={"state": (1, b"offline")})["recovery"])

    @unittest.skipUnless(shutil.which("sh") and shutil.which("sed"), "requires a POSIX shell and sed")
    def test_real_filter_on_synthetic_log_and_shell_syntax(self):
        cmd = boot.previous_command()
        subprocess.run(["sh", "-n", "-c", cmd], check=True)
        stream_filter = cmd[cmd.index("LC_ALL=C "):cmd.index(' "$f" || exit 42')]
        result = subprocess.run(["sh", "-c", stream_filter], input=LOG + PRIVATE + "\n"
                                "Kernel panic - not syncing: " + PRIVATE + "\n",
                                check=True, capture_output=True, text=True, timeout=12)
        self.assertEqual(result.stdout.splitlines(), [
            "recovery_session", "byi1_recovery_tee", "keymint_initialized", "data_mounted",
            "de_installed", "ce_unavailable", "kernel_panic"])
        with self.assertRaises(ValueError):
            boot.block_command("userdata", {})
        for part in boot.PARTS:
            command = boot.block_command(part, {"fixture": B["vendor"]})
            subprocess.run(["sh", "-n", "-c", command], check=True)

    @unittest.skipUnless(shutil.which("sh"), "requires a POSIX shell")
    def test_production_shell_skips_unknown_name_slot_and_size(self):
        # Replace hardware utilities and the block predicate in memory. No device access.
        shell = boot.block_command("vendor", {"B": B["vendor"]})
        shell = shell.replace('[ -b "$dev" ]', "true").replace('sha256sum < "$dev"', "echo would_hash")
        fixture = """
            getprop() {
                case "$1" in
                    ro.orangefox.boot) echo 1 ;;
                    ro.twrp.fastbootd) echo 0 ;;
                    ro.boot.bootloader) echo "$fw" ;;
                    ro.boot.slot_suffix) echo _a ;;
                esac
            }
            readlink() { echo /dev/block/dm-6; }
            cat() { echo "$mapping"; }
            blockdev() { echo "$bytes"; }
            mapping=$1
            bytes=$2
            fw=$3
        """
        size = str(B["vendor"]["bytes"])
        for name, length, firmware, rc, read in (
            ("vendor_a", size, B["firmware"], 0, True),
            ("vendor", size, B["firmware"], 0, True),
            ("vendor_b", size, B["firmware"], 45, False),
            ("userdata", size, B["firmware"], 45, False),
            ("vendor", "2048", B["firmware"], 0, False),
            ("vendor", size, E["firmware"], 41, False),
        ):
            run = subprocess.run(["sh", "-c", fixture + shell, "_", name, length, firmware],
                                 capture_output=True, text=True, timeout=10)
            self.assertEqual(run.returncode, rc)
            self.assertEqual("would_hash" in run.stdout, read)

    def test_zip_offline_reproducible_and_private(self):
        package = self.tmp / "Check boot.zip"
        self.assertEqual(pack_eb_boot.pack(package), pack_eb_boot.pack(self.tmp / "second.zip"))
        with self.assertRaises(FileExistsError):
            pack_eb_boot.pack(package)
        with ZipFile(package) as kit:
            self.assertEqual(set(kit.namelist()), {"__main__.py", "README.txt", "eb_boot_check.py",
                                                   "eb_runtime.py", "eb_release.py", "eb-beta1.json"})
        (self.tmp / "console-ramoops").write_text("Kernel panic - not syncing: " + PRIVATE)
        run = subprocess.run([sys.executable, "-I", str(package), "--logs", "."], check=True,
                             cwd=self.tmp, timeout=15, capture_output=True, text=True)
        out, = self.tmp.glob("BootCheck-*.json")
        self.assertNotIn(PRIVATE, run.stdout + out.read_text())
        self.assertIn("kernel_panic", out.read_text())
