#!/usr/bin/env python3
"""Take the files that Afterlife changes, and the jars of Android's modules that the build needs, out of the system
image. pins.json has the hash of each one. The image is read directly, without root.

    extract.py IMAGE ORIGINALS CORE

The frozen image and the corrected one of the Beta 1 pack give the same files: pack/patch_system.py changes other ones.
"""
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import art  # noqa: E402
import erofs  # noqa: E402

PINS = HERE / 'pins.json'


def file_name(path):
    """/system/framework/framework.jar -> framework__framework.jar"""
    return path.removeprefix('/system/').replace('/', '__')


def keep(place, data, sha256):
    found = hashlib.sha256(data).hexdigest()
    if found != sha256:
        raise ValueError(f'{place.name} has the hash {found}, and pins.json has {sha256}')
    place.write_bytes(data)
    print(f'{found}  {place.name}')


def extract(image_path, originals, core, pins):
    for folder in (originals, core):
        folder.mkdir(parents=True, exist_ok=True)
    image = erofs.Image(os.fspath(image_path))
    for path, sha256 in pins['originals'].items():
        keep(originals / file_name(path), image.read(path), sha256)
    # Each module has a file system inside, with its jars.
    with tempfile.TemporaryDirectory(dir=core) as folder:
        module = art.Art(folder)
        module.image = image
        (module.root / 'apex').mkdir()
        module.unpack_apexes({path.split('/')[2] for path in pins['core']})
        for path, sha256 in pins['core'].items():
            keep(core / Path(path).name, (module.root / path.lstrip('/')).read_bytes(), sha256)


if __name__ == '__main__':
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    extract(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]), json.loads(PINS.read_text()))
