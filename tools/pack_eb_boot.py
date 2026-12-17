"""Build a standalone Python ZIP for A556B BYI1 boot investigation."""
import argparse
from pathlib import Path

from eb_kit import write_kit

README = """DeathUI 9 / SM-A556B BYI1 / incident diagnostics only
Keep this ZIP intact. Use Python 3.11+ on a PC in a writable folder.
Do not reboot, reflash or wipe anything to run this check.

If the phone is already in OrangeFox with a single authorized ADB connection,
run this command with adb on PATH. It takes a few minutes.

python DeathUI9-BootCheck.zip --adb

If you already saved the pstore folder, check it privately on the PC even
without a phone. Use your actual folder name.

python DeathUI9-BootCheck.zip --logs a556b-pstore

Optional --images DIR verifies the original extracted system and A556B vendor
on the PC. You can combine these options. Only --adb contacts the device.
The tool never uploads logs, requests a credential, changes device settings,
mounts or writes a partition. Only recognized markers and image measurements
are recorded. Read the BootCheck-*.json file before privately returning it.
Do not share raw logs, personal data, PINs or any keys.

Exit 2 means at least one check needs review. The summary can still help.
Missing evidence or a different allocation can prevent identification.
Exit 0 only means the requested evidence was collected. This tool cannot
verify a successful boot or establish which attempt a saved record describes.
"""


def pack(path):
    return write_kit(path, "eb_boot_check", README)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New ZIP path to create")
    dest = parser.parse_args().output
    print(pack(dest), dest)
