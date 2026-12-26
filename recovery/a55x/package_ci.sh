#!/usr/bin/env bash
# Turns the compiled vendor_boot.img in a55x-build/ into the files to ship: the recovery repacked on the
# stock image (H-Death and AERA), the AVB footer, the Odin tar, the checksums and the project's installer.
# build_ci.sh runs it after compiling. a55x-aera-repack.yml runs it on an image an earlier run compiled.
set -euo pipefail

audit=$GITHUB_WORKSPACE
src=$RUNNER_TEMP/a55x-android
stock=$RUNNER_TEMP/a55x-stock
device=$src/device/samsung/a55x
output=$audit/a55x-build
installer=$audit/a55x-installer
variant=${MODEL#SM-A556}
variant=${variant,,}
cd "$src"

image=$output/vendor_boot.img
test -s "$image"
avbtool=$src/external/avb/avbtool.py
if [[ $FLAVOR == aera || $FLAVOR == hdeath ]]; then
    # Removed at the end: if the repack or the footer fails, the failure log keeps what was compiled.
    cp "$image" "$output/tree-vendor_boot.img"
    python3 "$audit/recovery/a55x/build_image.py" repack "$MODEL" "$FLAVOR" "$stock" "$device" "$image" |
        tee "$output/replaced-files.txt"
else
    python3 "$avbtool" erase_footer --image "$image"
fi
if [[ $FLAVOR == orangefox ]]; then
    # OrangeFox's build makes its installer zip with the tree's image. Ship it only if that image is
    # this one; the bytes after it are the tree's own AVB footer.
    installers=(out/target/product/a55x/OrangeFox-*.zip)
    [[ ${#installers[@]} == 1 && -f ${installers[0]} ]]
    unzip -p "${installers[0]}" recovery.img > "$RUNNER_TEMP/installer-recovery.img"
    cmp --bytes="$(stat -c %s "$image")" "$image" "$RUNNER_TEMP/installer-recovery.img"
    mkdir -p "$installer"
    cp "${installers[0]}" "$installer/"
fi
key=$RUNNER_TEMP/recovery-ci-key.pem
openssl genrsa -out "$key" 4096
python3 "$avbtool" add_hash_footer --image "$image" --partition_name vendor_boot \
    --partition_size 67108864 --algorithm SHA256_RSA4096 --key "$key"
python3 "$avbtool" info_image --image "$image" > "$output/avb-info.txt"
grep -Eq '^Flags:[[:space:]]+0$' "$output/avb-info.txt"
python3 "$avbtool" verify_image --image "$image" --key "$key" | tee "$output/avb-verification.txt"
openssl pkey -in "$key" -pubout -out "$output/ci-public-key.pem"
rm -f "$key" "$output/tree-vendor_boot.img"
# Odin flashes a tar whose member is named after the partition.
(cd "$output" &&
    tar -H ustar --owner=0 --group=0 --numeric-owner --mode=0644 --mtime=@0 -cf vendor_boot.img.tar vendor_boot.img &&
    sha256sum vendor_boot.img vendor_boot.img.tar > SHA256SUMS)
if [[ $FLAVOR == hdeath ]]; then
    # The project's own installer, made as its releases make it, around the finished image.
    mkdir -p "$installer"
    python3 "$device/tools/make-ota-zip.py" "$image" "2.5-ci-$variant" \
        "$installer/H-Death_Recovery_2.5-ci-${variant}_installer.zip"
fi
if [[ -d $installer ]]; then
    (cd "$installer" && sha256sum -- *.zip > SHA256SUMS)
fi
case "$FLAVOR" in
    orangefox) project=OrangeFox ;;
    twrp) project=TWRP ;;
    hdeath) project=H-Death ;;
    aera) project=AERA ;;
esac
phones=$MODEL
if [[ $MODEL == unified ]]; then phones='SM-A556E and the SM-A556B'; fi
printf '%s\n' "Unofficial $project test build for the $phones from the A55x CI. It is not a release of the $project project." \
    'Compiled and checked offline only; not tested on a phone.' \
    'AVB footer checked offline with the included CI public key. The bootloader does not trust that key:' \
    'the phone needs a vbmeta with verification disabled (flags 2), as in the a55x-vbmeta-disabled artifact.' \
    'Flash vendor_boot.img.tar in the AP slot of Odin, or vendor_boot.img with fastboot from a recovery'"'"'s' \
    'fastbootd (Samsung phones have no bootloader fastboot). vendor_boot starts every boot, normal and recovery:' \
    'keep the vendor_boot that works on the phone now ready to flash back with Odin.' > "$output/README.txt"
