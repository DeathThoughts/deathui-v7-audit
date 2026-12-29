#!/usr/bin/env bash
# Turn the system image of Beta 1 into the image of this build, in its place.
#
#   build_image.sh IMAGE WORK [CERTIFICATE]
#
# IMAGE is a copy that may change, from "fetch.sh images" or patch_system.py. WORK is a new folder for everything in
# between, about 2 GB. CERTIFICATE is only for a try with a throwaway key: a build for people has the one of the
# repository, see docs/OTA.md. check_art.py needs root, because it runs the compiler of the image in a chroot.
set -euo pipefail
image=$(realpath "$1")
mkdir "$2"
work=$(realpath "$2")
certificate=${3:+$(realpath "$3")}
cd "$(dirname "$0")/../afterlife"
as_root() { if [ "$(id -u)" = 0 ]; then "$@"; else sudo "$@"; fi; }

javac -version
python3 fetch_tools.py "$work/jars"
python3 extract.py "$image" "$work/originals" "$work/core"
python3 build.py --originals "$work/originals" --tools "$work/jars" --core "$work/core" --out "$work/out" \
    --hooks --page --assemble "$work/asm"
# This also makes the two compile profiles that graft.py puts into the image.
as_root python3 check_art.py --image "$image" --changed "$work/asm" --root "$work/artroot"
python3 graft.py --image "$image" --artifacts "$work/asm" ${certificate:+--certificate "$certificate"}
