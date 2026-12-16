"""Build the read-only Night diagnostic as a standalone Python ZIP."""
import argparse
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

import eb_release as eb

README = """DeathUI 9 / Auto and Night test for an already running candidate
Use Python 3.11+ on a PC with adb on PATH and one already authorized phone.
Keep this ZIP intact. Run in the folder with the original extracted images.

python DeathUI9-Night.zip --model SM-A556E --tester Hima

For another tester use their own alias and independently confirmed physical
model. Supply the actual CSC or region when prompted. Use --images DIR for a
different folder or --records only for independently verified SHA-256 records.
Never enter expected values in place of missing measurements.

Wait for each prompt. Use the same non-private subject and rear 1x camera.
Check the saved photo opens before marking a pass. Skip uncertain modes.
Review the Night-* directory before sharing it with the maintainer. Do not
send pictures, personal details, original images or raw logs. No upload,
flash or installation is performed. Results describe this session only.
A missing log signal cannot rule out a fault. A match is a lead, not proof.
"""


def pack(path):
    eb.load()
    files = {
        "__main__.py": b"from eb_night import main\nraise SystemExit(main())\n",
        "README.txt": README.encode(),
        "eb-beta1.json": eb.LOCK.read_bytes(),
    }
    for name in ("eb_night.py", "eb_runtime.py", "eb_release.py"):
        files[name] = Path(__file__).with_name(name).read_bytes()
    with ZipFile(path, "x") as kit:
        for name, data in sorted(files.items()):
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            kit.writestr(info, data.replace(b"\r\n", b"\n"), compress_type=ZIP_DEFLATED)
    return eb.file_hash(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New ZIP path to create")
    dest = parser.parse_args().output
    print(pack(dest), dest)
