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

# OrangeFox and TWRP make one image for both models. H-Death and AERA are repacked on each model's stock image.
case "$FLAVOR:$MODEL" in
    orangefox:unified | twrp:unified | hdeath:SM-A556[BE] | aera:SM-A556[BE]) ;;
    *)
        echo "there is no $FLAVOR build for $MODEL" >&2
        exit 1
        ;;
esac
variant=${MODEL#SM-A556}
variant=${variant,,}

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
        # The two stock scsc_mx.ko are one driver with two release numbers, and it is the only stock module here
        # that differs between the models. The tree's bank for the stock kernel holds the SM-A556E's.
        sha256sum -c - <<< "$(jq -er .orangefox_device.scsc_mx_sha256 "$pins")  $device/prebuilt/module-sets/6.1.93-android14-11/lib/modules/scsc_mx.ko"
        # The tree puts its maintainer's name in the version, and a CI build is not the maintainer's release.
        # The FRP addon stays out of the menu: it discards the whole block device in ro.frp.pst.
        replace_once "$device/BoardConfig.mk" '^TW_DEVICE_VERSION := EgaschNSK$' 'TW_DEVICE_VERSION := unofficial-a55x'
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
        # AERA shows the maintainer on its About screen, and AERA_DEVICE_VERSION nowhere.
        replace_once "$device/aera_a55x.mk" '^AERA_MAINTAINER := simplehima$' "AERA_MAINTAINER := A55x CI ($MODEL)"
        git -C bootable/recovery apply --check "$device/patches/aera-reboot-download.patch"
        git -C bootable/recovery apply "$device/patches/aera-reboot-download.patch"
        ;;
esac
if [[ $MODEL != unified ]]; then
    replace_once "$device/twrp_a55x.mk" '^PRODUCT_MODEL := .*$' "PRODUCT_MODEL := $MODEL"
    python3 "$audit/recovery/a55x/build_image.py" prepare "$MODEL" "$FLAVOR" "$stock" "$device" /dev/null | tee "$output/prepared-files.sha256"
fi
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
        # AERA reads the date and commit it shows as its codebase from the history of bootable/recovery.
        find "$src/.repo/project-objects" -type f ! -path '*/android_bootable_recovery.git/*' \
            \( -name '*.pack' -o -name '*.idx' -o -name '*.rev' \) -delete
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

cp "${OUT_DIR:-out}/target/product/a55x/vendor_boot.img" "$output/vendor_boot.img"
bash "$audit/recovery/a55x/package_ci.sh"
