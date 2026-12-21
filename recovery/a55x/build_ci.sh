#!/usr/bin/env bash
set -eo pipefail

audit=$GITHUB_WORKSPACE
src=$RUNNER_TEMP/a55x-android
stock=$RUNNER_TEMP/a55x-stock
device=$src/device/samsung/a55x
output=$audit/a55x-build
pins=$audit/recovery/a55x/pins.json
mkdir -p "$src" "$output"

checkout() {
    local target=$1 remote=$2 commit=$3
    git init -q "$target"
    git -C "$target" fetch --depth=1 "$remote" "$commit"
    git -C "$target" checkout --detach FETCH_HEAD
    [[ $(git -C "$target" rev-parse HEAD) == "$commit"* ]]
}

case "$FLAVOR" in
    orangefox)
        checkout "$RUNNER_TEMP/fox-sync" https://gitlab.com/OrangeFox/sync.git d13bd8f021bb3c5223fc354e9e623dd01619f380
        (cd "$RUNNER_TEMP/fox-sync" && bash ./orangefox_sync.sh --branch 12.1 --path "$src")
        ;;
    twrp|hdeath)
        cd "$src"
        repo init -u https://github.com/minimal-manifest-twrp/platform_manifest_twrp_aosp.git \
            -b 6dc117d9cbd08430daa16db2013560e1c4017fa8 --manifest-upstream-branch refs/heads/twrp-12.1 --depth=1
        repo sync -c -j4 --no-tags --no-clone-bundle --no-manifest-update
        if [[ $FLAVOR == hdeath ]]; then
            git -C bootable/recovery fetch --depth=1 https://github.com/TeamWin/android_bootable_recovery.git 5c3d206a5eeb3d446bcda8248a405a4b278bab5c
            git -C bootable/recovery checkout --detach FETCH_HEAD
        fi
        ;;
    aera)
        cd "$src"
        repo init -u https://github.com/AERA-Recovery/android_manifest.git \
            -b aabd43b2478f3e6dcd0330e7cd5839746c0bf9a7 --manifest-upstream-branch refs/heads/aera-16.0 --depth=1
        test "$(grep -c 'path="external/curl"' .repo/manifests/remove-minimal.xml)" = 1
        sed -i '/path="external\/curl"/d' .repo/manifests/remove-minimal.xml
        repo sync -c -j4 --no-tags --no-clone-bundle --no-manifest-update
        for spec in \
            bootable/recovery:android_bootable_recovery:1cabc50919d2587ba986f679f946f52963130fc1 \
            vendor/recovery:android_vendor_recovery:0a060cf8c9d07961f3c468adb913b2997e7a390a \
            vendor/twrp:android_vendor_twrp:f2833af6d4bc986865979b2e7bd2da874bb9f0c1; do
            IFS=: read -r project upstream revision <<< "$spec"
            git -C "$project" fetch --depth=1 "https://github.com/AERA-Recovery/$upstream.git" "$revision"
            git -C "$project" checkout --detach FETCH_HEAD
        done
        ;;
esac

cd "$src"
repo manifest -r > "$output/sources.xml"
if [[ $FLAVOR == hdeath || $FLAVOR == aera ]]; then
    git -C bootable/recovery rev-parse HEAD > "$output/recovery-commit.txt"
fi
case "$FLAVOR" in
    orangefox|twrp)
        checkout "$device" "$(jq -r .orangefox_device.url "$pins")" "$(jq -r .orangefox_device.commit "$pins")"
        while IFS=$'\t' read -r path expected; do
            [[ $(git -C "$device" hash-object "$path") == "$expected" ]]
            cp "$audit/recovery/a55x/overlay/$path" "$device/$path"
        done < <(jq -r '.orangefox_device.overlay_base_blobs | to_entries[] | [.key,.value] | @tsv' "$pins")
        sed -i '/^BOARD_AVB_MAKE_VBMETA_IMAGE_ARGS.*--flags 3$/d' "$device/BoardConfig.mk"
        sed -i -E 's/^export OF_MAINTAINER=.*/export OF_MAINTAINER="A55x CI"/; s/^export FOX_BUILD_TYPE=.*/export FOX_BUILD_TYPE=Unofficial/; s/^export OF_ENABLE_FRP_ADDON=.*/export OF_ENABLE_FRP_ADDON=0/; s/^export FOX_MOVE_MAGISK_INSTALLER_TO_RAMDISK=.*/export FOX_MOVE_MAGISK_INSTALLER_TO_RAMDISK=0/' "$device/vendorsetup.sh"
        ;;
    hdeath)
        checkout "$device" https://github.com/simplehima/h-death-recovery.git "$DEVICE_COMMIT"
        rm -f "$device/recovery/root/system/bin/nuker.sh"
        rm -rf "$device/docs"
        sh "$device/theme/install_theme.sh" "$src/bootable/recovery"
        python3 "$device/tools/twrp-patches/apply_gui_patches.py" "$src/bootable/recovery"
        ;;
    aera)
        checkout "$device" https://github.com/simplehima/android_device_samsung_a55x-AERA.git "$DEVICE_COMMIT"
        rm -f "$device/recovery/root/system/bin/nuker.sh"
        git -C bootable/recovery apply --check "$device/patches/aera-reboot-download.patch"
        git -C bootable/recovery apply "$device/patches/aera-reboot-download.patch"
        ;;
esac
sed -i -E "s/^PRODUCT_MODEL := .*/PRODUCT_MODEL := $MODEL/" "$device/twrp_a55x.mk"
python3 "$audit/recovery/a55x/build_image.py" prepare "$MODEL" "$FLAVOR" "$stock" "$device" /dev/null
git -C "$device" rev-parse HEAD > "$output/device-commit.txt"

if [[ $FLAVOR == aera ]]; then
    rm -rf "$stock/vendor-files"
    rm -f "$stock/vendor.img"
    # The checkout is complete and the source revisions are recorded. If the
    # runner has a separate data disk, give Soong that disk for its outputs.
    if [[ $(stat -c %d /mnt) != $(stat -c %d "$src") ]] &&
       (( $(df -Pm /mnt | awk 'NR==2 { print $4 }') >= 38000 )); then
        export OUT_DIR=/mnt/aera-build
        sudo install -d -o "$(id -u)" -g "$(id -g)" "$OUT_DIR"
    else
        # Android builds consume the checked-out files. Retain the manifest
        # and Git metadata, and free the duplicated Git blob pack storage.
        find "$src/.repo/project-objects" -type f \( -name '*.pack' -o -name '*.idx' -o -name '*.rev' \) -delete
    fi
    df -h "$src" "${OUT_DIR:-$src}"
fi

if [[ $FLAVOR == orangefox ]]; then
    export FOX_BUILD_DEVICE=a55x
fi
# Android's setup scripts use standalone condition probes while defining build helpers.
set +e
source build/envsetup.sh
set -e
declare -F lunch mka >/dev/null
export ALLOW_MISSING_DEPENDENCIES=true
export TW_DEVICE_VERSION="unofficial-$MODEL"
export FOX_VARIANT="$MODEL"
if [[ $FLAVOR == aera ]]; then
    lunch twrp_a55x-bp2a-eng
    mka -j2 adbd vendorbootimage
else
    lunch twrp_a55x-eng
    jobs=$(nproc)
    if (( jobs > 4 )); then jobs=4; fi
    mka "-j$jobs" vendorbootimage
fi

image=$output/vendor_boot.img
cp "${OUT_DIR:-out}/target/product/a55x/vendor_boot.img" "$image"
test -s "$image"
avbtool=$src/external/avb/avbtool.py
if [[ $FLAVOR == aera || $FLAVOR == hdeath ]]; then
    python3 "$audit/recovery/a55x/build_image.py" repack "$MODEL" "$FLAVOR" "$stock" "$device" "$image"
else
    python3 "$avbtool" erase_footer --image "$image"
fi
key=$RUNNER_TEMP/recovery-ci-key.pem
openssl genrsa -out "$key" 4096
python3 "$avbtool" add_hash_footer --image "$image" --partition_name vendor_boot \
    --partition_size 67108864 --algorithm SHA256_RSA4096 --key "$key"
python3 "$avbtool" info_image --image "$image" > "$output/avb-info.txt"
grep -Eq '^Flags:[[:space:]]+0$' "$output/avb-info.txt"
python3 "$avbtool" verify_image --image "$image" --key "$key" | tee "$output/avb-verification.txt"
openssl pkey -in "$key" -pubout -out "$output/ci-public-key.pem"
rm -f "$key"
(cd "$output" && sha256sum vendor_boot.img > SHA256SUMS)
printf '%s\n' 'Experimental recovery. AVB footer checked offline with the included CI public key.' \
    'The device bootloader trust chain and boot behavior have not been validated.' > "$output/README.txt"
