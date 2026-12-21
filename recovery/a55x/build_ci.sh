#!/usr/bin/env bash
set -eo pipefail

audit=$GITHUB_WORKSPACE
src=$RUNNER_TEMP/a55x-android
stock=$RUNNER_TEMP/a55x-stock
device=$src/device/samsung/a55x
output=$audit/a55x-build
installer=$audit/a55x-installer
pins=$audit/recovery/a55x/pins.json
mkdir -p "$src" "$output"

checkout() {
    local target=$1 remote=$2 commit=$3
    git init -q "$target"
    git -C "$target" fetch --depth=1 "$remote" "$commit"
    git -C "$target" checkout --detach FETCH_HEAD
    [[ $(git -C "$target" rev-parse HEAD) == "$commit"* ]]
}

# A label edit must match exactly one line. A plain sed that matches nothing
# would leave the maintainer's or the project's official label on a CI build.
replace_once() {
    local file=$1 pattern=$2 replacement=$3 count
    count=$(grep -cE -- "$pattern" "$file" || true)
    if [[ $count != 1 ]]; then
        echo "expected one line matching '$pattern' in $file, found ${count:-0}" >&2
        return 1
    fi
    sed -i -E "s|$pattern|$replacement|" "$file"
}

# nuker.sh (third party, in the H-Death tree and in the published AERA alpha11) formats userdata and
# rewrites vendor in super. The H-Death and AERA trees both carry two callers of it: system/bin/decrypt,
# which a user can type in the recovery terminal, and a cache openrecoveryscript. All three stay out.
remove_nuker() {
    local root=$1/recovery/root
    rm -f "$root/system/bin/nuker.sh" "$root/system/bin/decrypt" "$root/cache/recovery/openrecoveryscript"
    if grep -rlF nuker.sh "$root"; then
        echo "a file in $root still calls nuker.sh" >&2
        return 1
    fi
}

# GitHub names a starved runner as the likely cause when it loses one, and the log goes with it. Hold
# 2 GiB back from the build: at its limit it swaps its own pages, not those of the runner agent.
hold_back_memory() {
    local group=/sys/fs/cgroup/a55x-build limit
    limit=$(awk '/^MemTotal:/ { printf "%d", ($2 - 2 * 1024 * 1024) * 1024 }' /proc/meminfo)
    if sudo mkdir "$group" && sudo tee "$group/memory.max" <<< "$limit" &&
       sudo tee "$group/cgroup.procs" <<< "$$" && grep -q a55x-build "/proc/$$/cgroup"; then
        echo "The build runs in $group with at most $limit bytes of memory"
    else
        echo "This runner refused the cgroup: the build has no memory limit" >&2
    fi
}

# One line a minute, so that the log of a failed build shows what ran out.
log_headroom() {
    while sleep 60; do
        awk '/^MemAvailable:/ { memory = $2 } /^SwapFree:/ { swap = $2 }
            END { printf "headroom: memory %d MiB, swap %d MiB", memory / 1024, swap / 1024 }' /proc/meminfo
        df -Pm "${OUT_DIR:-$src}" | awk 'NR == 2 { print ", disk " $4 " MiB" }'
    done
}

variant=${MODEL#SM-A556}
variant=${variant,,}
[[ $variant == b || $variant == e ]]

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
        mkdir -p .repo/local_manifests
        cp "$audit/recovery/a55x/aera_lock.xml" .repo/local_manifests/
        repo sync -c -j4 --no-tags --no-clone-bundle --no-manifest-update
        while read -r project revision; do
            [[ $(git -C "$project" rev-parse HEAD) == "$revision" ]]
        done < <(sed -nE 's/.*path="([^"]+)" revision="([0-9a-f]{40})".*/\1 \2/p' .repo/local_manifests/aera_lock.xml)
        ;;
esac

cd "$src"
repo manifest -r > "$output/sources.xml"
case "$FLAVOR" in
    orangefox|twrp)
        checkout "$device" "$(jq -r .orangefox_device.url "$pins")" "$(jq -r .orangefox_device.commit "$pins")"
        while IFS=$'\t' read -r path expected; do
            [[ $(git -C "$device" hash-object "$path") == "$expected" ]]
            cp "$audit/recovery/a55x/overlay/$path" "$device/$path"
        done < <(jq -r '.orangefox_device.overlay_base_blobs | to_entries[] | [.key,.value] | @tsv' "$pins")
        # The tree puts its maintainer's name in the version, and a CI build is not the maintainer's release.
        # The FRP addon stays out of the menu: it discards the whole block device in ro.frp.pst.
        replace_once "$device/BoardConfig.mk" '^TW_DEVICE_VERSION := EgaschNSK$' "TW_DEVICE_VERSION := unofficial-$MODEL"
        replace_once "$device/vendorsetup.sh" '^export OF_MAINTAINER=.*$' 'export OF_MAINTAINER="A55x CI"'
        replace_once "$device/vendorsetup.sh" '^export FOX_BUILD_TYPE=.*$' 'export FOX_BUILD_TYPE=Unofficial'
        replace_once "$device/vendorsetup.sh" '^export OF_ENABLE_FRP_ADDON=.*$' 'export OF_ENABLE_FRP_ADDON=0'
        ;;
    hdeath)
        checkout "$device" https://github.com/simplehima/h-death-recovery.git "$DEVICE_COMMIT"
        remove_nuker "$device"
        rm -rf "$device/docs"
        replace_once "$device/BoardConfig.mk" '^TW_DEVICE_VERSION := H-Death_1\.0$' "TW_DEVICE_VERSION := H-Death_1.0-ci-$variant"
        # The theme prints the model on the main screen; install_theme.sh copies it.
        replace_once "$device/theme/bootable/recovery/gui/theme/common/portrait.xml" \
            'Recovery 2\.5  ·  SM-A556E' "Recovery 2.5-ci  ·  $MODEL"
        sh "$device/theme/install_theme.sh" "$src/bootable/recovery"
        python3 "$device/tools/twrp-patches/apply_gui_patches.py" "$src/bootable/recovery"
        ;;
    aera)
        checkout "$device" https://github.com/simplehima/android_device_samsung_a55x-AERA.git "$DEVICE_COMMIT"
        remove_nuker "$device"
        replace_once "$device/BoardConfig.mk" '^AERA_DEVICE_VERSION := H-Death_2\.6$' "AERA_DEVICE_VERSION := H-Death_2.6-ci-$variant"
        git -C bootable/recovery apply --check "$device/patches/aera-reboot-download.patch"
        git -C bootable/recovery apply "$device/patches/aera-reboot-download.patch"
        ;;
esac
replace_once "$device/twrp_a55x.mk" '^PRODUCT_MODEL := .*$' "PRODUCT_MODEL := $MODEL"
python3 "$audit/recovery/a55x/build_image.py" prepare "$MODEL" "$FLAVOR" "$stock" "$device" /dev/null | tee "$output/prepared-files.sha256"
# orangefox_sync.sh clones some projects outside the manifest, so sources.xml alone misses them.
for project in device/samsung/a55x bootable/recovery vendor/recovery vendor/twrp \
    system/vold system/update_engine external/zstd; do
    if [[ -e $project/.git ]]; then
        printf '%s  %s\n' "$(git -C "$project" rev-parse HEAD)" "$project"
    fi
done > "$output/source-commits.txt"
# What the CI changed in the two trees it edits, before any build output. Binary and new files are only named.
for project in device/samsung/a55x bootable/recovery; do
    {
        git -C "$project" diff HEAD -- . ':(exclude)docs'
        git -C "$project" ls-files --others --exclude-standard | sed 's/^/new file: /'
    } > "$output/${project##*/}.diff"
done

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
    # The published Stable builds keep ADB and MTP off until the recovery is unlocked, and OrangeFox
    # sets this by itself only for that build type. An Unofficial label must not open them earlier.
    export OF_ADVANCED_SECURITY=1
fi
# Android's setup scripts use standalone condition probes while defining build helpers.
set +e
source build/envsetup.sh
set -e
declare -F lunch mka >/dev/null
export ALLOW_MISSING_DEPENDENCIES=true
export FOX_VARIANT="$MODEL"
if [[ $FLAVOR == aera ]]; then
    # Android 16's object files filled the runner's disk at a third of the build, mostly with debug
    # information. The recovery ramdisk takes stripped binaries, so compile without it.
    export CLANG_DEFAULT_DEBUG_LEVEL=debug_level_0
    hold_back_memory
    log_headroom &
    trap 'kill %1 2> /dev/null || true' EXIT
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
printf '%s\n' "Unofficial $project test build for the $MODEL from the A55x CI. It is not a release of the $project project." \
    'Compiled and checked offline only; not tested on a phone.' \
    'AVB footer checked offline with the included CI public key. The bootloader does not trust that key:' \
    'the phone needs a vbmeta with verification disabled (flags 2), as in the a55x-vbmeta-disabled artifact.' \
    'Flash vendor_boot.img.tar in the AP slot of Odin, or vendor_boot.img with fastboot from a recovery'"'"'s' \
    'fastbootd (Samsung phones have no bootloader fastboot). vendor_boot starts every boot, normal and recovery:' \
    'keep the vendor_boot that works on the phone now ready to flash back with Odin.' > "$output/README.txt"
