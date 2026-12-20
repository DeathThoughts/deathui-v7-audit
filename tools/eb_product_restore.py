"""Write only the verified stock BYI1 product to one SM-A556B in OrangeFox, after a backup.

The product-only test for the A556B build identity override. Run it only with
the maintainer's approval (docs/A556B-PRODUCT-ONLY-TEST.md). A write needs the
exact stock image, a verified backup of the product now on the phone and a typed
confirmation. Nothing else is written: no other partition, no reboot, no data
mount and no security change. It also reads the top-level vbmeta and stops when
the boot chain is not the one the failed boot used. No boot verdict: only the
authorized boot test that follows can show whether B boots.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import NamedTemporaryFile

import eb_boot_check as boot
import eb_build_identity as identity
import eb_panic_check as panic
import eb_release as eb
from eb_runtime import adb

PART = "product"
# Each image is staged in OrangeFox's RAM-backed /tmp and verified there first.
STAGED = {"image": "/tmp/deathui-a556b-byi1-product.img",
          "backup": "/tmp/deathui-a556b-product-backup.img"}
MARGIN = 256 * 1024 * 1024
BATTERY = 50
TRANSFER = 1800
HASHING = 600
KIND = "deathui-a556b-product-backup"
READY = "ready_for_product_restore"
FOREIGN = "foreign_global_identity"
CHAIN = "boot_chain_not_as_failed_boot"
LOST = ("recovery_or_firmware_unconfirmed", "recovery_or_device_lost")
# The test changes only product against attempt P, the failed boot of 17 December. P's
# bootloader found the top-level vbmeta's VERIFICATION_DISABLED bit set, and P's first-stage
# init mounted system with no dm-verity (private last_kmsg, lines 13577, 2437 and 2516). The
# frozen system image has no AVB footer and no hash tree. On 20 December the vbmeta had
# verification enabled: first-stage init set up verity for /system from it and stopped there,
# before any property file was read (second private last_kmsg, lines 8211-8232). A boot on
# another chain is not the boot this test repeats. Only this flag is read: init_boot,
# vendor_boot and the first-stage fstab are not.
VBMETA_HEADER = 124  # AvbVBMetaImageHeader bytes up to and including its flags
VERIFICATION_DISABLED = 2  # AVB_VBMETA_IMAGE_FLAGS_VERIFICATION_DISABLED
# The shell exits with these before dd starts. Any other result may have changed product.
REFUSED = {41: "recovery or bootloader changed", 43: "no active slot", 44: "product mapping not found",
           45: "unexpected mapping name", 46: "mapping size unreadable", 48: "mapping size changed",
           53: "mapping device unreadable", 60: "staged file missing", 61: "staged file length changed",
           62: "staged file digest changed", 63: "product is read-only", 66: "product is mounted",
           67: "product is held by another device", 68: "dd rejected its options"}
DIGEST = re.compile(r"[0-9a-f]{64}(?: +[*]?-)?")
UNTICK = "In OrangeFox, Mount, untick Product, then run it again."


def stock_pin(manifest):
    return manifest["profiles"][boot.MODEL]["stock"][PART]


def lines(raw):
    return raw.decode("ascii", "replace").splitlines()


# PC side --------------------------------------------------------------------

def check_image(path, pin):
    """The exact stock image: length, EROFS magic and digest, and a filesystem inside it."""
    eb.check_file(path, pin, erofs=True)
    with path.open("rb") as stream:
        stream.seek(1036)
        bits = stream.read(1)
        stream.seek(1060)
        blocks = stream.read(4)
    eb.require(len(bits) == 1 and len(blocks) == 4 and 9 <= bits[0] <= 16, "Unreadable EROFS superblock")
    extent = int.from_bytes(blocks, "little") << bits[0]
    eb.require(1024 < extent <= pin["bytes"], "The filesystem extends past the image")
    return {"sha256": pin["sha256"], "bytes": pin["bytes"], "erofs_bytes": extent}


def record_path(path):
    return path.with_name(path.name + ".json")


def local_digest(path):
    return path.stat().st_size, eb.file_hash(path)


def check_backup(path):
    """A backup made by this tool and unchanged since: the file still matches its record."""
    side = record_path(path)
    eb.require(path.is_file() and not path.is_symlink() and side.is_file() and not side.is_symlink(),
               "Backup or its .json record missing")
    eb.require(side.stat().st_size <= 64 * 1024, "Backup record oversize")
    record = eb.decode(side.read_bytes())
    eb.require(isinstance(record, dict) and record.get("kind") == KIND and record.get("schema") == 1 and
               type(record.get("bytes")) is int and record["bytes"] > 0 and
               re.fullmatch("[0-9a-f]{64}", str(record.get("sha256"))) is not None, "Not a product backup record")
    eb.require(local_digest(path) == (record["bytes"], record["sha256"]), "Backup differs from its record")
    return record


def summary(record):
    return {k: record.get(k) for k in ("sha256", "bytes", "state", "product_identity", "labels")}


# Phone side. Each command starts with BootCheck's guard and resolves product by name.

def unused(mapping):
    """Same mapping size, not mounted, not held by another device, writable, and dd usable."""
    return (f'[ "$size" = {int(mapping)} ] || exit 48; '
            'number=$(cat "/sys/class/block/dm-$id/dev") || exit 53; '
            'case "$number" in *[!0-9:]*|"") exit 53;; esac; '
            'grep -qE "^[0-9]+ [0-9]+ $number " /proc/self/mountinfo; '
            'case $? in 0) exit 66;; 1) ;; *) exit 53;; esac; '
            'for h in "/sys/class/block/dm-$id/holders/"*; do [ -e "$h" ] && exit 67; done; '
            '[ "$(blockdev --getro "$dev")" = 0 ] || exit 63; '
            'dd if=/dev/zero of=/dev/null bs=4194304 count=1 conv=notrunc 2>/dev/null || exit 68; ')


def access_command(mapping):
    return boot.mapped_block(PART) + unused(mapping) + "echo unused"


def hash_command():
    return boot.mapped_block(PART) + 'sha256sum < "$dev" || exit 47'


def stream_command(size):
    # exec-out mixes stderr into the stream and returns no exit status. Print only
    # the mapping. The PC checks the length and digest of what arrives.
    return ("exec 2>/dev/null; { " + boot.mapped_block(PART) + "} > /dev/null; "
            f'[ "$size" = {int(size)} ] || exit 48; cat "$dev"')


def room_command():
    return boot.GUARD + ('set -o pipefail; df -k /tmp | tail -n 1 || exit 55; '
                         'cat /sys/class/power_supply/battery/capacity || exit 56')


def staged_check(name, size):
    return (f'f={STAGED[name]}; [ -f "$f" ] && [ ! -L "$f" ] || exit 60; '
            f'n=$(wc -c < "$f") || exit 61; [ "$(echo $n)" = {int(size)} ] || exit 61; '
            'set -o pipefail; ')


def staged_command(name, size):
    return boot.GUARD + staged_check(name, size) + 'sha256sum < "$f" || exit 62'


def unstage_command():
    return boot.GUARD + "rm -f " + " ".join(STAGED.values())


def vbmeta_command():
    """The top-level vbmeta header as hex bytes. Read-only."""
    return boot.GUARD + ('dev=/dev/block/by-name/vbmeta; [ -b "$dev" ] || exit 57; '
                         f'od -An -tx1 -v -N{VBMETA_HEADER} "$dev" || exit 58')


def write_command(name, mapping, size, digest):
    """One call: the same named, unused mapping and the verified staged file, then dd."""
    eb.require(re.fullmatch("[0-9a-f]{64}", digest) is not None, "Invalid digest")
    return (boot.mapped_block(PART) + unused(mapping) + staged_check(name, size) +
            f'[ "$(sha256sum < "$f" | cut -c1-64)" = {digest} ] || exit 62; '
            'dd if="$f" of="$dev" bs=4194304 conv=notrunc 2>/dev/null || exit 64; '
            'sync; blockdev --flushbufs "$dev" || exit 65; echo written')


def pin_device():
    """Exactly one authorized device, pinned for every later call. The serial stays in memory."""
    rc, raw = adb("get-serialno")
    serial = raw.decode("ascii", "replace").strip()
    if rc or serial == "unknown" or not re.fullmatch(r"[\x21-\x7e]{1,64}", serial):
        return False
    os.environ["ANDROID_SERIAL"] = serial
    rc, state = adb("get-state")
    return not rc and state.strip() in (b"device", b"recovery")


def parse_vbmeta(rc, raw):
    tokens = raw.decode("ascii", "replace").split()
    if rc or len(tokens) != VBMETA_HEADER or not all(re.fullmatch("[0-9a-f]{2}", t) for t in tokens):
        return {"status": "unreadable", "exit_code": rc}
    header = bytes.fromhex("".join(tokens))
    if header[:4] != b"AVB0":
        return {"status": "not_avb"}
    flags = int.from_bytes(header[120:VBMETA_HEADER], "big")
    return {"status": "as_failed_boot" if flags & VERIFICATION_DISABLED else "verification_enabled",
            "flags": flags}


def boot_chain():
    """The top-level vbmeta flags the next boot would use, against attempt P's."""
    return parse_vbmeta(*adb("shell", vbmeta_command(), timeout=60))


def inspect(manifest, plan):
    """The boot chain, BootCheck's digests, PanicCheck's product reading and the A556B plan. Read-only."""
    rc, ready = adb("shell", boot.GUARD + "echo ready")
    if rc or ready.strip() != b"ready":
        return {"status": "recovery_or_firmware_unconfirmed", "exit_code": rc}
    chain = boot_chain()
    if chain.get("exit_code") in (41, 124, 126, 127):
        return {"status": "recovery_or_device_lost", "boot_chain": chain}
    logical = {}
    for part in boot.PARTS:
        logical[part] = boot.inspect_block(part, manifest)
        if logical[part].get("exit_code") in (41, 124, 126, 127):
            return {"status": "recovery_or_device_lost", "boot_chain": chain, "logical": logical}
    product = panic.product_identity(stock_pin(manifest))
    verdict = identity.evaluate(plan, manifest, {"recovery": {"logical": logical}}, {"product": product})
    row = verdict["partitions"][PART]
    others = all(r["status"] == "verified" for p, r in verdict["partitions"].items() if p != PART)
    props = product.get("properties") or {}
    read = props.get("source") in ("mounted_file", "erofs_file") and props.get("status") in (
        "file_markers", "no_markers")
    if verdict["status"] == "coherent_pending_boot_test":
        status = "product_already_reference"
    elif (verdict["status"] == "blocked" and verdict.get("blockers") == [PART] and others and
          row.get("reference_fits_mapping") is True):
        if row.get("identity") == FOREIGN:
            status = READY
        elif read:
            # Its file was read and holds no global Android 16 identity. The cause is elsewhere.
            status = "no_foreign_identity_in_product"
        else:
            status = "foreign_identity_unconfirmed"
    else:
        status = "not_ready"
    return {"status": status, "boot_chain": chain, "plan": verdict, "logical": logical, "product": product}


def overall(state):
    """The partitions' status, unless the boot chain is not the failed boot's."""
    chain = (state.get("boot_chain") or {}).get("status")
    if state["status"] in LOST or chain == "as_failed_boot":
        return state["status"]
    return CHAIN if chain == "verification_enabled" else "boot_chain_unreadable"


def access(mapping):
    rc, raw = adb("shell", access_command(mapping), timeout=60)
    if not rc and lines(raw) == [str(mapping), "unused"]:
        return "unused"
    return REFUSED.get(rc, "unavailable")


def room():
    rc, raw = adb("shell", room_command())
    rows = lines(raw)
    if rc or len(rows) != 2:
        return None
    fields, battery = rows[0].split(), rows[1].strip()
    if len(fields) < 4 or not re.fullmatch("[0-9]+", fields[-3]) or not re.fullmatch("[0-9]{1,3}", battery):
        return None
    return {"tmp_free_bytes": int(fields[-3]) * 1024, "battery_percent": int(battery)}


def mapping_digest():
    rc, raw = adb("shell", hash_command(), timeout=HASHING)
    rows = lines(raw)
    if rc or len(rows) != 2 or not re.fullmatch(r"[1-9][0-9]{0,11}", rows[0]) or not DIGEST.fullmatch(rows[1]):
        return None
    return int(rows[0]), rows[1][:64]


def pull(stream, size):
    """Copy the named mapping into an open new file."""
    try:
        proc = subprocess.run(["adb", "exec-out", stream_command(size)], stdin=subprocess.DEVNULL,
                              stdout=stream, stderr=subprocess.DEVNULL, timeout=TRANSFER, check=False)
        return proc.returncode
    except subprocess.TimeoutExpired:
        return 124
    except FileNotFoundError:
        return 127
    except OSError:
        return 126


def stage(name, local, size, digest):
    rc, _ = adb("push", str(local), STAGED[name], timeout=TRANSFER)
    if rc:
        return False
    rc, raw = adb("shell", staged_command(name, size), timeout=HASHING)
    rows = lines(raw)
    return not rc and len(rows) == 1 and DIGEST.fullmatch(rows[0]) is not None and rows[0][:64] == digest


def copy(name, mapping, size, digest):
    """Return (written, maybe_changed). Only a listed refusal proves product untouched."""
    rc, raw = adb("shell", write_command(name, mapping, size, digest), timeout=TRANSFER)
    if not rc and lines(raw) == [str(mapping), "written"]:
        return True, True
    return False, rc not in REFUSED


def room_ok(result, need):
    # A copy left staged by an interrupted run would hold RAM a rollback needs.
    adb("shell", unstage_command())
    result["room"] = space = room()
    if space and space["tmp_free_bytes"] >= need and space["battery_percent"] >= BATTERY:
        return True
    print(f"Needs {need} bytes free in OrangeFox /tmp and {BATTERY}% battery.")
    return False


def confirm(phrase, what):
    print(what)
    try:
        return input(f"Type {phrase} to continue, anything else to stop: ").strip() == phrase
    except EOFError:
        return False


# Modes ----------------------------------------------------------------------

ADVICE = {
    READY: "Ready for the product-only test. Next: backup.",
    "product_already_reference": "Product already reads as the stock BYI1 reference. Nothing to write.",
    "foreign_identity_unconfirmed": "Product's build.prop was not read. In OrangeFox, Mount, tick Product, "
                                    "then run check again.",
    "no_foreign_identity_in_product": "Product's build.prop holds no global Android 16 identity. "
                                      "Do not write it. Send the report to the maintainer.",
    "not_ready": "Another partition or reading is not as planned. Do not write. Send the report.",
    CHAIN: "The boot chain is not the one the failed boot used: the top-level vbmeta has verification "
           "enabled, and the failed boot's had it disabled. On 20 December a boot like this stopped on "
           "/system before product was read, because the candidate's system has no AVB footer. This "
           "test would then show nothing about product. Do not write, and do not change vbmeta for "
           "this test. Send the report to the maintainer.",
    "boot_chain_unreadable": "The top-level vbmeta could not be read. Do not write. Send the report.",
}


def show(state):
    for part, row in (state.get("plan") or {}).get("partitions", {}).items():
        note = ""
        if row["status"] not in ("verified", "verified_prefix"):
            labels = (state.get("product") or {}).get("properties", {}).get("labels") if part == PART else None
            note = " ".join((row.get("identity", ""), *(labels or ())))
        print(f"  {part:12} {row['expected']:9} {row['status']} {note}".rstrip())
    chain = state.get("boot_chain")
    if chain:
        flags = "" if chain.get("flags") is None else f" flags {chain['flags']:#x}"
        print(f"  {'vbmeta':12} {'attempt_P':9} {chain['status']}{flags}")
    print("State", overall(state))


def mode_check(manifest, plan, result):
    if not pin_device():
        return "no_single_device", 2
    print("Reading the partitions. This takes several minutes.", flush=True)
    result["state"] = state = inspect(manifest, plan)
    show(state)
    mapping = ((state.get("plan") or {}).get("partitions", {}).get(PART) or {}).get("mapping_bytes")
    if type(mapping) is int:
        result["write_access"] = reason = access(mapping)
        print("  product write access:", reason, "(untick Product before write)" if reason == REFUSED[66] else "")
    result["room"] = room()
    if result["room"]:
        print(f"  /tmp free {result['room']['tmp_free_bytes']} bytes, battery {result['room']['battery_percent']}%")
    status = overall(state)
    print(ADVICE.get(status, "Do not write. Send the report."))
    return status, 0 if status in (READY, "product_already_reference") else 2


def mode_backup(manifest, plan, result, out):
    if out.exists() or record_path(out).exists():
        return "backup_file_exists", 2
    folder = out.resolve().parent
    if not folder.is_dir():
        return "output_folder_missing", 2
    if not pin_device():
        return "no_single_device", 2
    print("Reading the partitions. This takes several minutes.", flush=True)
    result["state"] = state = inspect(manifest, plan)
    show(state)
    if state["status"] in LOST:
        return state["status"], 2
    current = mapping_digest()
    if not current:
        return "product_digest_unavailable", 2
    size, digest = current
    if shutil.disk_usage(folder).free < size + MARGIN:
        return "not_enough_space_on_this_pc", 2
    print(f"Copying {size} bytes of product to this PC. Do not disconnect.", flush=True)
    created = kept = False
    try:
        with out.open("xb") as stream:
            created = True
            rc = pull(stream, size)
        # The copy and the product must both still match, or the copy proves nothing.
        kept = local_digest(out) == current and mapping_digest() == current
    finally:
        if created and not kept:
            out.unlink()
    if not kept:
        return "backup_failed_nothing_kept", 2
    row = (state.get("plan") or {}).get("partitions", {}).get(PART, {})
    record = {"kind": KIND, "schema": 1, "reference": manifest["commit"], "scope": boot.MODEL,
              "collected_utc": result["collected_utc"], "bytes": size, "sha256": digest,
              "state": state["status"], "product_identity": row.get("identity"),
              "labels": (state.get("product") or {}).get("properties", {}).get("labels"),
              "transfer_exit_code": rc}
    with record_path(out).open("x", encoding="utf-8") as stream:
        json.dump(record, stream, indent=2)
        stream.write("\n")
    result["backup"] = summary(record)
    print("Backup verified:", out.name, digest)
    return "backup_verified", 0


def mode_write(manifest, plan, result, image, backup):
    pin = stock_pin(manifest)
    try:
        print("Verifying the image and the backup on this PC.", flush=True)
        result["image"] = check_image(image, pin)
        record = check_backup(backup)
    except (ValueError, OSError) as exc:
        print("Input rejected:", exc)
        return "inputs_rejected", 2
    result["backup"] = summary(record)
    if pin["bytes"] > record["bytes"]:
        return "image_larger_than_product", 2
    if not pin_device():
        return "no_single_device", 2
    print("Reading the partitions. This takes several minutes.", flush=True)
    result["before"] = before = inspect(manifest, plan)
    show(before)
    if overall(before) in (CHAIN, "boot_chain_unreadable"):
        print(ADVICE[overall(before)])
        return overall(before), 2
    if before["status"] == "product_already_reference":
        print(ADVICE["product_already_reference"])
        return "product_already_reference", 0
    # Product is unmounted for the write, so its file may be unreadable now. Then the
    # backup, taken from the same bytes while the file was read, carries the evidence.
    recorded = record.get("state") == READY and record.get("product_identity") == FOREIGN
    if not (before["status"] == READY or (before["status"] == "foreign_identity_unconfirmed" and recorded)):
        if before["status"] == "foreign_identity_unconfirmed":
            print("This backup was made while product's build.prop could not be read. Tick Product in "
                  "OrangeFox, run backup again to a new file, untick Product, then write with that backup.")
        else:
            print(ADVICE.get(before["status"], "Do not write. Send the report."))
        return "not_ready", 2
    if mapping_digest() != (record["bytes"], record["sha256"]):
        print("The product on this phone is not the one in the backup. Nothing was written.")
        return "backup_is_not_the_current_product", 2
    result["write_access"] = reason = access(record["bytes"])
    if reason != "unused":
        print(f"Product cannot be written now: {reason}. Nothing was written.",
              UNTICK if reason == REFUSED[66] else "Stop and send the report.")
        return "product_not_writable", 2
    # Leave room to stage the backup too, so a rollback can follow without rebooting.
    if not room_ok(result, max(pin["bytes"], record["bytes"]) + MARGIN):
        return "not_enough_room_or_battery", 2
    phrase = "WRITE PRODUCT " + pin["sha256"][:8]
    if not confirm(phrase, f"This writes the {pin['bytes']} byte stock BYI1 image over the start of product only."):
        return "not_confirmed", 2
    print("Staging and verifying the image in OrangeFox /tmp. Do not disconnect.", flush=True)
    if not stage("image", image, pin["bytes"], pin["sha256"]):
        adb("shell", unstage_command())
        return "staging_failed_nothing_written", 2
    print("Writing product. Do not disconnect or interrupt.", flush=True)
    written, changed = copy("image", record["bytes"], pin["bytes"], pin["sha256"])
    adb("shell", unstage_command())
    if not written:
        if changed:
            print("Product may be partly written. Run rollback with this backup next. Do not reboot.")
            return "write_failed_rollback_needed", 3
        print("Nothing was written to product.")
        return "write_refused_nothing_written", 2
    print("Reading the partitions back. This takes several minutes.", flush=True)
    result["after"] = after = inspect(manifest, plan)
    show(after)
    if after["status"] != "product_already_reference":
        print("Product was written but did not verify. Run check. Unless it reads "
              "product_already_reference, run rollback. Do not reboot.")
        return "written_unverified", 3
    print("Product written and verified. Do not reboot until the maintainer authorizes the B boot test.")
    return "product_written_and_verified", 0


def mode_rollback(manifest, plan, result, backup):
    try:
        print("Verifying the backup on this PC.", flush=True)
        record = check_backup(backup)
    except (ValueError, OSError) as exc:
        print("Backup rejected:", exc)
        return "backup_rejected", 2
    result["backup"] = summary(record)
    if not pin_device():
        return "no_single_device", 2
    current = mapping_digest()
    if not current:
        return "product_digest_unavailable", 2
    if current[0] != record["bytes"]:
        return "mapping_differs_from_backup", 2
    if current[1] == record["sha256"]:
        print("Product already matches the backup. Nothing to write.")
        return "product_matches_backup", 0
    result["write_access"] = reason = access(record["bytes"])
    if reason != "unused":
        print(f"Product cannot be written now: {reason}. Nothing was written.",
              UNTICK if reason == REFUSED[66] else "Stop and send the report.")
        return "product_not_writable", 2
    if not room_ok(result, record["bytes"] + MARGIN):
        return "not_enough_room_or_battery", 2
    phrase = "RESTORE PRODUCT " + record["sha256"][:8]
    if not confirm(phrase, f"This writes the {record['bytes']} byte backup back over product only."):
        return "not_confirmed", 2
    print("Staging and verifying the backup in OrangeFox /tmp. Do not disconnect.", flush=True)
    if not stage("backup", backup, record["bytes"], record["sha256"]):
        adb("shell", unstage_command())
        return "staging_failed_nothing_written", 2
    print("Restoring product. Do not disconnect or interrupt.", flush=True)
    written, changed = copy("backup", record["bytes"], record["bytes"], record["sha256"])
    adb("shell", unstage_command())
    if written and mapping_digest() == (record["bytes"], record["sha256"]):
        print("Backup restored. Product is byte for byte what it was before the write.")
        return "backup_restored", 0
    if written or changed:
        print("Restore incomplete. Run rollback again with the same backup. Do not reboot.")
        return "restore_incomplete_retry_rollback", 3
    print("Nothing was written to product.")
    return "restore_refused_nothing_written", 2


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    sub.add_parser("check", help="Read-only: is this phone ready for the product-only test?")
    backup = sub.add_parser("backup", help="Copy the product now on the phone to a new file on this PC")
    backup.add_argument("--out", type=Path, required=True)
    write = sub.add_parser("write", help="Write the stock BYI1 product after a typed confirmation")
    write.add_argument("--image", type=Path, required=True, help="The stock A556BXXSABYI1 product image")
    write.add_argument("--backup", type=Path, required=True, help="The backup this tool made of this phone")
    rollback = sub.add_parser("rollback", help="Write the backup back after a typed confirmation")
    rollback.add_argument("--backup", type=Path, required=True)
    args = parser.parse_args(argv)
    manifest = eb.load()
    plan = identity.load_plan()
    eb.require(plan["partitions"][PART] == "stock" and PART not in plan["never_written"],
               "The plan does not restore the stock product")
    now = datetime.now(timezone.utc)
    result = {"reference": manifest["commit"], "scope": boot.MODEL, "mode": args.mode,
              "collected_utc": now.isoformat(), "boot": "NOT TESTED", "flash_approved": False}
    if args.mode == "check":
        status, code = mode_check(manifest, plan, result)
    elif args.mode == "backup":
        status, code = mode_backup(manifest, plan, result, args.out)
    elif args.mode == "write":
        status, code = mode_write(manifest, plan, result, args.image, args.backup)
    else:
        status, code = mode_rollback(manifest, plan, result, args.backup)
    result["status"], result["exit_code"] = status, code
    # Several runs can share a Windows clock tick. Create each report exclusively.
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=".", delete=False, suffix=".json",
                            prefix=now.strftime(f"ProductRestore-{args.mode}-%Y%m%d-%H%M%S-")) as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")
    print(status, "- report", Path(stream.name).name, "(review privately before sharing)")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
