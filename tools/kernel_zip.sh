#!/usr/bin/env bash
# Packs the kernel that kernel_image.sh built into a zip for the recovery.
#   kernel_zip.sh MANAGER WORK
# WORK has the kernel (out), a clone of AnyKernel3 (ak3) and the folder for the zips (result).
set -euo pipefail
manager=$1
work=$2
kernel=$(dirname "$0")/../kernel
name=$(jq -er --arg manager "$manager" '.managers[] | select(.zip == $manager) | .name' "$kernel/pins.json")
version=$(jq -er .lts_version "$kernel/pins.json")
suffix=$(jq -er .release_suffix "$kernel/pins.json")
# The recovery shows which root manager the zip is for.
sed "s/@MANAGER@/$name/" "$kernel/anykernel.sh" > "$work/ak3/anykernel.sh"
grep "^kernel.string=.*, $name\$" "$work/ak3/anykernel.sh"
cp "$work/out/arch/arm64/boot/Image" "$work/ak3/Image"
mkdir -p "$work/result"
# The name that the phone shows, without Google's part of it.
zip=$(realpath "$work/result")/${suffix#-android14-11-}-A55x-$version-$manager.zip
rm -f "$zip"
(cd "$work/ak3" && zip -q -r -9 "$zip" META-INF tools anykernel.sh Image LICENSE)
ls -l "$zip"
