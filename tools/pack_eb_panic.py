"""Package a PC-only diagnostic for the A556B boot incident."""
import argparse
from pathlib import Path
from zipfile import ZipFile

from eb_kit import write_kit
import eb_release as eb
from eb_panic_check import MODULES

README = """DeathUI 9 / SM-A556B BYI1 / product and boot evidence v2
PC only, Python 3.11+. Keep the ZIP intact. Run in a writable folder.
Do not boot, reflash, format, mount or change anything to run this check.

Use only one authorized SM-A556B already in OrangeFox on BYI1 with ADB on PATH.
For the product investigation, run this command. Allow a few minutes.

python DeathUI9-PanicCheck-v2.zip --product

This checks the selected product mapping, BYI1 prefix and EROFS size. The
phone filters exact build tags and SDK markers from /product/etc/build.prop
on a matching mount or through dump.erofs. Without those, strings found
elsewhere in the image can supply hints only. Absence proves nothing.
Exit 2 is expected on larger mappings. Share only the JSON privately.

For the separate system crash and rescue history check, run

python DeathUI9-PanicCheck-v2.zip --android-evidence

To collect both in one JSON, run

python DeathUI9-PanicCheck-v2.zip --product --android-evidence

It filters already readable system_server records and Android rescue history
on the phone. Only fixed labels are retained. It never mounts or unlocks data.
Reports may be missing or belong to older boots. No file names, credentials,
personal identifiers or log text are returned. Review only PanicCheck-*.json.

If you saved last_kmsg.txt locally, put the ZIP in that folder. This improves
timing information. Keep the text file private.

One phone already connected over authorized ADB in OrangeFox on BYI1
    python DeathUI9-PanicCheck-v2.zip --adb

This prefers the saved last_kmsg.txt. Without that file it requests only fixed
event labels and line numbers from /proc/last_kmsg. It also compares available
recovery module files, reads three product filesystem fields and hashes up to
the BYI1 reference length on the device. Missing files are allowed.

With only the local file available, use
    python DeathUI9-PanicCheck-v2.zip
or supply its location with --log FILE. All device switches are opt-in.

Review the new PanicCheck-*.json and return only that JSON privately. Exit 2
means some evidence needs review. A partial report can still be useful.
If reason_matches is empty the panic text may be unrecognized. Each incident
gives the line number to review locally. Never send raw logs, keys, PINs or
device identifiers. No network upload. No installation or boot verdict.
"""


def check_stock(path):
    manifest = eb.load()
    eb.check_report(manifest, "stock", path)
    with ZipFile(path) as archive:
        for model, profile in manifest["profiles"].items():
            image = eb.decode(archive.read(model[-1] + "-vendor-boot.json"))
            eb.require(image["sha256"] == profile["stock"]["vendor_boot"]["sha256"], "vendor_boot changed")
            fragment, = [f for f in image["fragments"] if f["name"] == "dlkm" and f["type"] == 3]
            for name, digest in MODULES.items():
                entry = fragment["entries"]["lib/modules/" + name + ".ko"]
                eb.require(entry["sha256"] == digest, "Module differs for " + name)


def pack(path):
    return write_kit(path, "eb_panic_check", README)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--stock", type=Path, help="Verify the pinned private stock audit before packaging")
    args = parser.parse_args()
    if args.stock:
        check_stock(args.stock)
    print(pack(args.output), args.output)
