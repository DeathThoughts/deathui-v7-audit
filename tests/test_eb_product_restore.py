"""Product-only restore with fake ADB and small fake block files. No device and no real image."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from test_eb_runtime import LOCK
import eb_build_identity as identity
import eb_product_restore as restore
import pack_eb_product

PIN = LOCK["profiles"]["SM-A556B"]["stock"]["product"]
MAPPING = restore.panic.OBSERVED_PRODUCT
PLAN = identity.load_plan()
OLD = "b" * 64
FOREIGN_FILE = {"source": "mounted_file", "labels": ["global_dzi3", "global_sdk36"], "status": "file_markers"}
FOREIGN_HINT = {"source": "unlocated_strings", "labels": ["global_dzi3"], "status": "hints_only"}


def foreign(properties=FOREIGN_FILE):
    return {"mapping_bytes": MAPPING, "checked_bytes": PIN["bytes"], "reference_prefix": "differs",
            "status": "prefix_only", "erofs_bytes": 2010128384, "filesystem_exceeds_reference": True,
            "properties": properties}


def written():
    # After the write a strings scan can still find the old product's text in the unused tail.
    return {"mapping_bytes": MAPPING, "checked_bytes": PIN["bytes"], "reference_prefix": "matches",
            "status": "prefix_only", "erofs_bytes": PIN["bytes"] - 4096, "filesystem_exceeds_reference": False,
            "properties": FOREIGN_HINT}


def block(part, manifest, vendor="SM-A556B_candidate"):
    if part == "product":
        return {"status": "different_length_unverified", "bytes": MAPPING}
    matches = {"system": "shared_candidate", "vendor": vendor}.get(part, "SM-A556B_stock")
    return {"status": "digest_match", "matches": [matches], "sha256": "c" * 64, "bytes": 4096}


def record(**extra):
    return {"kind": restore.KIND, "schema": 1, "bytes": MAPPING, "sha256": OLD,
            "state": restore.READY, "product_identity": restore.FOREIGN, **extra}


def state(status, chain="as_failed_boot"):
    return {"status": status, "boot_chain": {"status": chain}}


def vbmeta(flags, magic=b"AVB0"):
    """A top-level vbmeta header up to its flags, printed as od prints it: 16 bytes a line."""
    data = magic + bytes(restore.VBMETA_HEADER - 8) + flags.to_bytes(4, "big")
    rows = (" " + " ".join(f"{b:02x}" for b in data[i:i + 16]) for i in range(0, len(data), 16))
    return (0, ("\n".join(rows) + "\n").encode())


class InspectTests(unittest.TestCase):
    def inspect(self, product, inspect_block=block, chain=vbmeta(3)):
        def device(*args, **kwargs):
            return chain if "by-name/vbmeta" in args[-1] else (0, b"ready\n")
        with patch.object(restore, "adb", side_effect=device), \
                patch.object(restore.boot, "inspect_block", side_effect=inspect_block), \
                patch.object(restore.panic, "product_identity", return_value=product):
            return restore.inspect(LOCK, PLAN)

    def test_boot_chain_must_be_the_failed_boots(self):
        ready = self.inspect(foreign())
        self.assertEqual(ready["boot_chain"], {"status": "as_failed_boot", "flags": 3})
        self.assertEqual(restore.overall(ready), restore.READY)
        for chain, status, expected in (
            (vbmeta(2), "as_failed_boot", restore.READY),
            (vbmeta(0), "verification_enabled", restore.CHAIN),
            # Hashtree off alone is not attempt P's chain: P's bootloader skipped verification.
            (vbmeta(1), "verification_enabled", restore.CHAIN),
            (vbmeta(3, b"AVBX"), "not_avb", "boot_chain_unreadable"),
            ((0, vbmeta(3)[1][:-40]), "unreadable", "boot_chain_unreadable"),
            ((57, b""), "unreadable", "boot_chain_unreadable"),
        ):
            with self.subTest(status=status, expected=expected):
                found = self.inspect(foreign(), chain=chain)
                self.assertEqual((found["status"], found["boot_chain"]["status"], restore.overall(found)),
                                 (restore.READY, status, expected))
        # A boot chain unlike P's stops even a product already like the reference.
        self.assertEqual(restore.overall(self.inspect(written(), chain=vbmeta(0))), restore.CHAIN)
        self.assertEqual(self.inspect(foreign(), chain=(41, b""))["status"], "recovery_or_device_lost")
        self.assertEqual(restore.overall(state("recovery_or_device_lost", "unreadable")), "recovery_or_device_lost")

    def test_states(self):
        self.assertEqual(self.inspect(foreign())["status"], restore.READY)
        self.assertEqual(self.inspect(foreign(FOREIGN_HINT))["status"], "foreign_identity_unconfirmed")
        read = {"source": "erofs_file", "labels": ["product_byi1"], "status": "file_markers"}
        self.assertEqual(self.inspect(foreign(read))["status"], "no_foreign_identity_in_product")
        self.assertEqual(self.inspect(written())["status"], "product_already_reference")
        e_vendor = lambda part, manifest: block(part, manifest, "SM-A556E_candidate")
        self.assertEqual(self.inspect(foreign(), e_vendor)["status"], "not_ready")
        lost = lambda part, manifest: {"status": "unavailable", "exit_code": 41}
        self.assertEqual(self.inspect(foreign(), lost)["status"], "recovery_or_device_lost")
        with patch.object(restore, "adb", return_value=(41, b"")):
            self.assertEqual(restore.inspect(LOCK, PLAN)["status"], "recovery_or_firmware_unconfirmed")


class ParseTests(unittest.TestCase):
    def test_copy_counts_only_listed_refusals_as_untouched(self):
        for reply, expected in (((0, f"{MAPPING}\nwritten\n".encode()), (True, True)),
                                ((66, b""), (False, False)), ((41, b""), (False, False)),
                                ((68, b""), (False, False)), ((64, b""), (False, True)),
                                ((124, b""), (False, True)), ((1, b""), (False, True)),
                                ((0, b"written\n"), (False, True))):
            with patch.object(restore, "adb", return_value=reply):
                self.assertEqual(restore.copy("image", MAPPING, PIN["bytes"], PIN["sha256"]), expected)
        self.assertNotIn(64, restore.REFUSED)
        self.assertNotIn(65, restore.REFUSED)

    def test_device_readings(self):
        with patch.object(restore, "adb", return_value=(0, f"{MAPPING}\n{OLD}  -\n".encode())):
            self.assertEqual(restore.mapping_digest(), (MAPPING, OLD))
        for reply in ((47, b""), (0, b"x\n" + OLD.encode()), (0, f"{MAPPING}\n".encode())):
            with patch.object(restore, "adb", return_value=reply):
                self.assertIsNone(restore.mapping_digest())
        for df in ("tmpfs 3878528 1234 3877294 1% /tmp", "   3878528 1234 3877294 1% /tmp"):
            with patch.object(restore, "adb", return_value=(0, f"{df}\n80\n".encode())):
                self.assertEqual(restore.room(), {"tmp_free_bytes": 3877294 * 1024, "battery_percent": 80})
        with patch.object(restore, "adb", return_value=(0, b"tmpfs - - - /tmp\n80\n")):
            self.assertIsNone(restore.room())
        with patch.object(restore, "adb", return_value=(0, f"{MAPPING}\nunused\n".encode())):
            self.assertEqual(restore.access(MAPPING), "unused")
        with patch.object(restore, "adb", return_value=(66, f"{MAPPING}\n".encode())):
            self.assertEqual(restore.access(MAPPING), "product is mounted")

    def test_stage_needs_the_digest_on_the_phone(self):
        with patch.object(restore, "adb", side_effect=[(0, b""), (0, f"{OLD}  -\n".encode())]):
            self.assertTrue(restore.stage("backup", Path("b.img"), MAPPING, OLD))
        with patch.object(restore, "adb", side_effect=[(0, b""), (0, f"{'d' * 64}  -\n".encode())]):
            self.assertFalse(restore.stage("backup", Path("b.img"), MAPPING, OLD))
        with patch.object(restore, "adb", return_value=(1, b"")) as fake:
            self.assertFalse(restore.stage("backup", Path("b.img"), MAPPING, OLD))
            self.assertEqual(fake.call_count, 1)

    def test_one_device_pinned_and_kept_private(self):
        with patch.dict(os.environ), patch.object(restore, "adb", side_effect=[(1, b"")]):
            self.assertFalse(restore.pin_device())
        with patch.dict(os.environ), patch.object(restore, "adb", side_effect=[(0, b"R5CX0SERIAL\n"), (0, b"recovery\n")]):
            self.assertTrue(restore.pin_device())
            self.assertEqual(os.environ["ANDROID_SERIAL"], "R5CX0SERIAL")


class FileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="product restore ")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def image(self, blocks):
        data = bytearray(8192)
        data[1024:1028] = b"\xe2\xe1\xf5\xe0"
        data[1036] = 12
        data[1060:1064] = blocks.to_bytes(4, "little")
        path = self.tmp / "product.img"
        path.write_bytes(data)
        return path, {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}

    def test_image_must_be_the_pinned_filesystem(self):
        path, pin = self.image(2)
        self.assertEqual(restore.check_image(path, pin)["erofs_bytes"], 8192)
        with self.assertRaises(ValueError):
            restore.check_image(path, {**pin, "sha256": OLD})
        path, pin = self.image(3)
        with self.assertRaises(ValueError):
            restore.check_image(path, pin)

    def test_backup_must_match_its_record(self):
        path = self.tmp / "before.img"
        path.write_bytes(b"product" * 100)
        with self.assertRaises(ValueError):
            restore.check_backup(path)
        side = restore.record_path(path)
        side.write_text(json.dumps(record(bytes=700, sha256=hashlib.sha256(path.read_bytes()).hexdigest())))
        self.assertEqual(restore.check_backup(path)["bytes"], 700)
        side.write_text(json.dumps(record(kind="other", bytes=700)))
        with self.assertRaises(ValueError):
            restore.check_backup(path)
        side.write_text(json.dumps(record(bytes=700, sha256=hashlib.sha256(path.read_bytes()).hexdigest())))
        path.write_bytes(b"changed" * 100)
        with self.assertRaises(ValueError):
            restore.check_backup(path)

    def backup(self, copied, current):
        out = self.tmp / "before.img"

        def pull(stream, size):
            stream.write(copied)
            return 0
        row = {"expected": "stock", "status": "not_reference", "identity": restore.FOREIGN}
        reading = {"status": restore.READY, "plan": {"partitions": {"product": row}}, "product": foreign()}
        result = {"collected_utc": "now"}
        with patch.multiple(restore, pin_device=Mock(return_value=True), inspect=Mock(return_value=reading),
                            mapping_digest=Mock(return_value=current), pull=pull), \
                contextlib.redirect_stdout(io.StringIO()):
            return restore.mode_backup(LOCK, PLAN, result, out), out

    def test_backup_keeps_only_a_verified_copy(self):
        data = b"foreign product" * 64
        current = (len(data), hashlib.sha256(data).hexdigest())
        (status, code), out = self.backup(data[:-1], current)
        self.assertEqual((status, code), ("backup_failed_nothing_kept", 2))
        self.assertFalse(out.exists())
        (status, code), out = self.backup(data, current)
        self.assertEqual((status, code), ("backup_verified", 0))
        kept = restore.check_backup(out)
        self.assertEqual((kept["state"], kept["product_identity"]), (restore.READY, restore.FOREIGN))
        self.assertEqual(self.backup(data, current)[0], ("backup_file_exists", 2))
        self.assertEqual(out.read_bytes(), data)


class ModeTests(unittest.TestCase):
    def run_mode(self, mode, *, before=state(restore.READY), after=state("product_already_reference"),
                 saved=None, current=(MAPPING, OLD), access="unused", space=None, typed=None,
                 staged=True, copied=(True, True), image=None):
        self.stage = Mock(return_value=staged)
        self.copy = Mock(return_value=copied)
        saved = saved or record()
        space = space or {"tmp_free_bytes": 3 * 1024 ** 3, "battery_percent": 80}
        digests = current if isinstance(current, list) else [current, current]
        phrase = typed if typed is not None else (
            "WRITE PRODUCT " + PIN["sha256"][:8] if mode == "write" else "RESTORE PRODUCT " + OLD[:8])
        with patch.multiple(restore, check_image=Mock(return_value=image or {}), check_backup=Mock(return_value=saved),
                            pin_device=Mock(return_value=True), inspect=Mock(side_effect=[before, after]),
                            mapping_digest=Mock(side_effect=digests), access=Mock(return_value=access),
                            room=Mock(return_value=space), stage=self.stage, copy=self.copy,
                            adb=Mock(return_value=(0, b""))), \
                patch("builtins.input", return_value=phrase), contextlib.redirect_stdout(io.StringIO()):
            if mode == "write":
                return restore.mode_write(LOCK, PLAN, {}, Path("i.img"), Path("b.img"))
            return restore.mode_rollback(LOCK, PLAN, {}, Path("b.img"))

    def assert_untouched(self, outcome, expected):
        self.assertEqual(outcome, expected)
        self.stage.assert_not_called()
        self.copy.assert_not_called()

    def test_write_after_every_gate(self):
        self.assertEqual(self.run_mode("write"), ("product_written_and_verified", 0))
        self.copy.assert_called_once_with("image", MAPPING, PIN["bytes"], PIN["sha256"])
        self.stage.assert_called_once_with("image", Path("i.img"), PIN["bytes"], PIN["sha256"])
        # Unmounted product: the backup taken while its file was read carries the evidence.
        unconfirmed = state("foreign_identity_unconfirmed")
        self.assertEqual(self.run_mode("write", before=unconfirmed)[1], 0)

    def test_write_refusals_touch_nothing(self):
        unconfirmed = state("foreign_identity_unconfirmed")
        for kwargs, expected in (
            ({"typed": "write product"}, ("not_confirmed", 2)),
            ({"current": (MAPPING, "d" * 64)}, ("backup_is_not_the_current_product", 2)),
            ({"current": None}, ("backup_is_not_the_current_product", 2)),
            ({"before": state("not_ready")}, ("not_ready", 2)),
            ({"before": state("no_foreign_identity_in_product")}, ("not_ready", 2)),
            ({"before": unconfirmed, "saved": record(product_identity="foreign_identity_hint")}, ("not_ready", 2)),
            ({"before": unconfirmed, "saved": record(state="not_ready")}, ("not_ready", 2)),
            ({"before": state("product_already_reference")}, ("product_already_reference", 0)),
            ({"before": state(restore.READY, "verification_enabled")}, (restore.CHAIN, 2)),
            ({"before": state("product_already_reference", "verification_enabled")}, (restore.CHAIN, 2)),
            ({"before": state(restore.READY, "unreadable")}, ("boot_chain_unreadable", 2)),
            ({"access": "product is mounted"}, ("product_not_writable", 2)),
            ({"space": {"tmp_free_bytes": MAPPING, "battery_percent": 80}}, ("not_enough_room_or_battery", 2)),
            ({"space": {"tmp_free_bytes": 3 * 1024 ** 3, "battery_percent": 49}}, ("not_enough_room_or_battery", 2)),
            ({"saved": record(bytes=PIN["bytes"] - 4096)}, ("image_larger_than_product", 2)),
        ):
            with self.subTest(kwargs=kwargs):
                self.assert_untouched(self.run_mode("write", **kwargs), expected)
        self.assertEqual(self.run_mode("write", staged=False), ("staging_failed_nothing_written", 2))
        self.copy.assert_not_called()

    def test_check_stops_on_another_boot_chain(self):
        for chain, expected in (("as_failed_boot", (restore.READY, 0)),
                                ("verification_enabled", (restore.CHAIN, 2)),
                                ("not_avb", ("boot_chain_unreadable", 2))):
            with self.subTest(chain=chain), patch.multiple(
                    restore, pin_device=Mock(return_value=True), room=Mock(return_value=None),
                    inspect=Mock(return_value=state(restore.READY, chain))), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(restore.mode_check(LOCK, PLAN, {}), expected)

    def test_write_failures_ask_for_rollback(self):
        self.assertEqual(self.run_mode("write", copied=(False, False)), ("write_refused_nothing_written", 2))
        self.assertEqual(self.run_mode("write", copied=(False, True)), ("write_failed_rollback_needed", 3))
        self.assertEqual(self.run_mode("write", after=state("not_ready")), ("written_unverified", 3))

    def test_rollback(self):
        changed = (MAPPING, "d" * 64)
        self.assertEqual(self.run_mode("rollback", current=[changed, (MAPPING, OLD)]), ("backup_restored", 0))
        self.copy.assert_called_once_with("backup", MAPPING, MAPPING, OLD)
        self.assert_untouched(self.run_mode("rollback", current=[(MAPPING, OLD)]), ("product_matches_backup", 0))
        self.assert_untouched(self.run_mode("rollback", current=[(MAPPING + 4096, OLD)]),
                              ("mapping_differs_from_backup", 2))
        self.assert_untouched(self.run_mode("rollback", current=[changed], typed=""), ("not_confirmed", 2))
        self.assertEqual(self.run_mode("rollback", current=[changed, changed]),
                         ("restore_incomplete_retry_rollback", 3))
        self.assertEqual(self.run_mode("rollback", current=[changed], copied=(False, False)),
                         ("restore_refused_nothing_written", 2))


@unittest.skipUnless(os.name == "posix" and all(shutil.which(t) for t in ("sh", "dd", "sha256sum", "grep", "od")),
                     "requires a POSIX shell and coreutils")
class ShellTests(unittest.TestCase):
    """Run the production commands on a fake mapping file, with only paths and hardware tools replaced."""
    FIXTURE = """
        getprop() {
            case "$1" in
                ro.orangefox.boot) echo 1 ;;
                ro.twrp.fastbootd) echo 0 ;;
                ro.boot.bootloader) echo "$FW" ;;
                ro.boot.slot_suffix) echo _a ;;
            esac
        }
        readlink() { echo "$T/block/dm-6"; }
        blockdev() {
            case "$1" in
                --getsize64) n=$(wc -c < "$2"); echo $n ;;
                --getro) echo "$RO" ;;
                --flushbufs) return 0 ;;
            esac
        }
    """

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="restore"))
        self.addCleanup(shutil.rmtree, self.root)
        (self.root / "block").mkdir()
        (self.root / "sys/dm-6/dm").mkdir(parents=True)
        (self.root / "sys/dm-6/holders").mkdir()
        (self.root / "sys/dm-6/dm/name").write_text("product_a\n")
        (self.root / "sys/dm-6/dev").write_text("253:6\n")
        (self.root / "mountinfo").write_text("25 1 253:2 / /system_root ro,relatime - erofs /dev/block/dm-2 ro\n")
        self.dev = self.root / "block/dm-6"
        self.old = bytes(range(256)) * 256
        self.dev.write_bytes(self.old)
        self.new = b"BYI1" * 10000
        self.staged = self.root / "staged.img"
        self.staged.write_bytes(self.new)
        self.digest = hashlib.sha256(self.new).hexdigest()

    def run_shell(self, command, fw="A556BXXSABYI1", ro="0", fixture=""):
        for old, new in (("/dev/block/", f"{self.root}/block/"), ("/sys/class/block/", f"{self.root}/sys/"),
                         ("/proc/self/mountinfo", f"{self.root}/mountinfo"), ('[ -b "$dev" ]', '[ -f "$dev" ]'),
                         (restore.STAGED["image"], str(self.staged)), ("set -o pipefail; ", "")):
            command = command.replace(old, new)
        env = {**os.environ, "T": str(self.root), "FW": fw, "RO": ro}
        return subprocess.run(["sh", "-c", self.FIXTURE + fixture + command], env=env, capture_output=True, timeout=30)

    def write(self, mapping=None, size=None, digest=None, **kwargs):
        command = restore.write_command("image", mapping or len(self.old), size or len(self.new), digest or self.digest)
        return self.run_shell(command, **kwargs)

    def test_commands_parse(self):
        for command in (restore.room_command(), restore.unstage_command(), restore.hash_command(),
                        restore.stream_command(5), restore.staged_command("image", 5), restore.access_command(5),
                        restore.write_command("image", 10, 5, OLD), restore.vbmeta_command()):
            subprocess.run(["sh", "-n", "-c", command], check=True)

    def test_write_replaces_only_the_image_length(self):
        run = self.write()
        self.assertEqual((run.returncode, run.stdout.decode().split()), (0, [str(len(self.old)), "written"]))
        self.assertEqual(self.dev.read_bytes(), self.new + self.old[len(self.new):])

    def test_write_refusals_leave_the_mapping_unchanged(self):
        for kwargs, setup, rc in (
            ({"fw": "A556EXXSABYI4"}, None, 41),
            ({"mapping": len(self.old) + 4096}, None, 48),
            ({"size": len(self.new) + 1}, None, 61),
            ({"digest": OLD}, None, 62),
            ({"ro": "1"}, None, 63),
            ({}, lambda: (self.root / "mountinfo").write_text(
                "36 25 253:6 / /product ro,relatime - erofs /dev/block/dm-6 ro\n"), 66),
            ({}, lambda: (self.root / "sys/dm-6/holders/dm-9").mkdir(), 67),
            ({"fixture": "dd() { return 1; }\n"}, None, 68),
            ({}, lambda: self.staged.unlink(), 60),
        ):
            with self.subTest(rc=rc):
                if setup:
                    setup()
                run = self.write(**kwargs)
                self.assertEqual(run.returncode, rc, run.stderr)
                self.assertIn(rc, restore.REFUSED)
                self.assertEqual(self.dev.read_bytes(), self.old)
                self.setUp()

    def test_reads(self):
        run = self.run_shell(restore.stream_command(len(self.old)))
        self.assertEqual((run.returncode, run.stdout), (0, self.old))
        run = self.run_shell(restore.stream_command(len(self.old) + 1))
        self.assertEqual((run.returncode, run.stdout), (48, b""))
        run = self.run_shell(restore.hash_command())
        size, digest = run.stdout.decode().splitlines()
        self.assertEqual((int(size), digest[:64]), (len(self.old), hashlib.sha256(self.old).hexdigest()))
        self.assertRegex(digest, restore.DIGEST)
        run = self.run_shell(restore.staged_command("image", len(self.new)))
        self.assertEqual(run.stdout.decode()[:64], self.digest)
        run = self.run_shell(restore.access_command(len(self.old)))
        self.assertEqual(run.stdout.decode().split(), [str(len(self.old)), "unused"])

    def test_vbmeta_read(self):
        (self.root / "block/by-name").mkdir()
        header = self.root / "block/by-name/vbmeta"
        for flags, expected in ((3, "as_failed_boot"), (0, "verification_enabled")):
            header.write_bytes(b"AVB0" + bytes(116) + flags.to_bytes(4, "big") + bytes(range(256)) * 16)
            run = self.run_shell(restore.vbmeta_command())
            self.assertEqual(restore.parse_vbmeta(run.returncode, run.stdout), {"status": expected, "flags": flags})
        self.assertEqual(self.run_shell(restore.vbmeta_command(), fw="A556EXXSABYI4").returncode, 41)
        header.unlink()
        run = self.run_shell(restore.vbmeta_command())
        self.assertEqual((run.returncode, restore.parse_vbmeta(run.returncode, run.stdout)["status"]),
                         (57, "unreadable"))


class KitTests(unittest.TestCase):
    def test_kit_is_reproducible_and_refuses_without_one_phone(self):
        with tempfile.TemporaryDirectory(prefix="Product kit ") as tmp:
            root = Path(tmp)
            kit = root / "DeathUI9-A556B-ProductRestore.zip"
            self.assertEqual(pack_eb_product.pack(kit), pack_eb_product.pack(root / "again.zip"))
            with ZipFile(kit) as archive:
                self.assertEqual(set(archive.namelist()), {
                    "README.txt", "__main__.py", "eb-beta1.json", "eb-a556b-plan-v1.json", "eb_release.py",
                    "eb_runtime.py", "eb_boot_check.py", "eb_panic_check.py", "eb_android_evidence.py",
                    "eb_build_identity.py", "eb_product_restore.py"})
            empty = root / "no adb"
            empty.mkdir()
            run = subprocess.run([sys.executable, "-I", str(kit), "check"], cwd=root, timeout=30,
                                 capture_output=True, env={**os.environ, "PATH": str(empty)})
            self.assertEqual(run.returncode, 2, run.stderr)
            report, = root.glob("ProductRestore-check-*.json")
            result = json.loads(report.read_text())
            self.assertEqual((result["status"], result["boot"], result["flash_approved"]),
                             ("no_single_device", "NOT TESTED", False))


if __name__ == "__main__":
    unittest.main()
