"""Package the PC-only A556B product-only test. Give it out only with the maintainer's approval."""
import argparse
from pathlib import Path

from eb_kit import write_kit

README = """DeathUI 9 / SM-A556B BYI1 / product-only test v2
PC only, Python 3.11+, ADB on PATH. Keep the ZIP intact. Run it in a writable
folder with at least 5 GB free. Use only one authorized SM-A556B already in
OrangeFox on BYI1. Never on an SM-A556E: the tool refuses any other bootloader.

Run this only when the maintainer has approved the product-only test for this
phone. It writes nothing until you type the phrase it shows. It never writes
another partition, reboots, wipes, formats or mounts data.

1. Read-only check. In OrangeFox, Mount, tick Product so its build.prop can be
   read. Then run (allow several minutes)
       python DeathUI9-A556B-ProductRestore.zip check
   Go on only if it ends with ready_for_product_restore. It also reads the
   top-level vbmeta. If it ends with boot_chain_not_as_failed_boot, the phone's
   vbmeta has verification enabled, unlike the failed boot's. On 20 December a
   boot like that stopped before product was read. Stop there. Do not change
   vbmeta for this test.

2. Back up the product now on the phone to a new file on this PC:
       python DeathUI9-A556B-ProductRestore.zip backup --out product-before.img
   Keep product-before.img and product-before.img.json together and private.

3. In OrangeFox, Mount, untick Product. Then write the stock BYI1 product, the
   exact image the maintainer gave you and never another file:
       python DeathUI9-A556B-ProductRestore.zip write --image A556BXXSABYI1-product.img --backup product-before.img
   It checks the image's SHA-256 and the phone's product against the backup,
   stages and verifies the image on the phone, then asks for the phrase.

4. Do not reboot. Send the ProductRestore-*.json reports privately and wait for
   the maintainer to authorize the single boot test.

Rollback, at any time before that boot, with Product unticked:
       python DeathUI9-A556B-ProductRestore.zip rollback --backup product-before.img
It writes the backup back and checks every byte.

Exit 0: done. Exit 2: refused or not ready, nothing written. Exit 3: product
may have changed, run rollback next without rebooting. Never send the image
files, raw logs or device identifiers. No boot verdict.
"""


def pack(path):
    return write_kit(path, "eb_product_restore", README)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(pack(args.output), args.output)
