#!/system/bin/sh

LOG_TAG="stock_tee"
STOCK_VENDOR="/mnt/vendor_stock"
ROM_SYSTEM="/mnt/system_rom"
STOCK_TEE_ROOT="${STOCK_VENDOR}/tee"
BUNDLED_TEE_ROOT="/vendor/tee_compat"
STOCK_TEE=""
TARGET_TEE="/vendor/tee"
BOOT_SLOT="$(getprop ro.boot.slot_suffix)"
RESETPROP="/sbin/resetprop"
DMCTL="/system/bin/dmctl"
PREPARED_MARKER="/tmp/stock_tee_prepared"

log_msg() {
    echo "${LOG_TAG}: $*" > /dev/kmsg
}

is_mounted() {
    grep -q " $1 " /proc/mounts
}

cleanup_stock_vendor() {
    if is_mounted "$STOCK_VENDOR"; then
        if umount "$STOCK_VENDOR" 2>/dev/null; then
            log_msg "unmounted stock vendor"
            return 0
        fi

        log_msg "failed to unmount stock vendor"
        return 1
    fi

    return 0
}

cleanup_rom_system() {
    if is_mounted "$ROM_SYSTEM"; then
        if umount "$ROM_SYSTEM" 2>/dev/null; then
            log_msg "unmounted ROM system"
            return 0
        fi

        log_msg "failed to unmount ROM system"
        return 1
    fi

    return 0
}

cleanup_dyndata_mapping() {
    if [ ! -e /dev/block/mapper/dyndata ]; then
        return 0
    fi

    if [ ! -x "$DMCTL" ]; then
        log_msg "dmctl is missing, keeping dyndata mapped"
        return 1
    fi

    if "$DMCTL" delete dyndata >/dev/null 2>&1; then
        log_msg "unmapped dyndata"
        return 0
    fi

    log_msg "failed to unmap dyndata"
    return 1
}

try_mount_vendor() {
    local blockdev="$1"

    [ -e "$blockdev" ] || return 1

    mount -t erofs -o ro "$blockdev" "$STOCK_VENDOR" 2>/dev/null && return 0
    mount -t ext4 -o ro "$blockdev" "$STOCK_VENDOR" 2>/dev/null && return 0
    return 1
}

try_mount_partition() {
    local blockdev="$1"
    local mountpoint="$2"

    [ -e "$blockdev" ] || return 1

    mount -t erofs -o ro "$blockdev" "$mountpoint" 2>/dev/null && return 0
    mount -t ext4 -o ro "$blockdev" "$mountpoint" 2>/dev/null && return 0
    return 1
}

read_stock_prop() {
    grep -m 1 "^$1=" "${STOCK_VENDOR}/build.prop" 2>/dev/null | cut -d= -f2-
}

read_system_prop() {
    local prop="$1"
    local prop_file
    local value

    for prop_file in \
        "${ROM_SYSTEM}/system/build.prop" \
        "${ROM_SYSTEM}/build.prop"; do
        value="$(grep -m 1 "^${prop}=" "$prop_file" 2>/dev/null | cut -d= -f2-)"
        if [ -n "$value" ]; then
            echo "$value"
            return 0
        fi
    done

    return 1
}

set_readonly_prop() {
    local prop="$1"
    local value="$2"

    [ -n "$value" ] || return 1

    if [ -x "$RESETPROP" ]; then
        "$RESETPROP" -n "$prop" "$value" && return 0
    fi

    setprop "$prop" "$value" 2>/dev/null
}

find_and_mount_system() {
    local slot_system="/dev/block/mapper/system${BOOT_SLOT}"
    local candidates="/dev/block/by-name/system $slot_system"
    local blockdev

    mkdir -p "$ROM_SYSTEM"

    if is_mounted "$ROM_SYSTEM"; then
        return 0
    fi

    for blockdev in $candidates; do
        if try_mount_partition "$blockdev" "$ROM_SYSTEM"; then
            log_msg "mounted ROM system from $blockdev"
            return 0
        fi
    done

    return 1
}

apply_stock_build_props() {
    local system_release
    local system_spl
    local vendor_spl

    vendor_spl="$(read_stock_prop ro.vendor.build.security_patch)"
    if [ -z "$vendor_spl" ]; then
        log_msg "stock vendor security patch is missing"
        return 1
    fi

    if find_and_mount_system; then
        system_release="$(read_system_prop ro.build.version.release)"
        [ -n "$system_release" ] || system_release="$(read_system_prop ro.system.build.version.release)"
        system_spl="$(read_system_prop ro.build.version.security_patch)"
        [ -n "$system_spl" ] || system_spl="$(read_system_prop ro.system.build.version.security_patch)"
        cleanup_rom_system
    fi

    [ -n "$system_spl" ] || system_spl="$vendor_spl"

    if [ -n "$system_release" ]; then
        set_readonly_prop ro.build.version.release "$system_release"
        set_readonly_prop ro.build.version.release_or_codename "$system_release"
        set_readonly_prop ro.system.build.version.release "$system_release"
        set_readonly_prop ro.system.build.version.release_or_codename "$system_release"
    fi

    set_readonly_prop ro.build.version.security_patch "$system_spl"
    set_readonly_prop ro.system.build.version.security_patch "$system_spl"
    set_readonly_prop ro.vendor.build.security_patch "$vendor_spl"
    log_msg "using ROM release ${system_release:-unknown}, ROM security patch $system_spl and vendor security patch $vendor_spl"
}

has_required_tee_files() {
    local file

    # Keep the trustlets and their secure-world drivers from the same set.
    for file in \
        00000000-0000-0000-0000-0053545354ab \
        00000000-0000-0000-0000-4662436b6d52 \
        00000000-0000-0000-0000-474154454b45 \
        00000000-0000-0000-0000-487641557457 \
        00000000-0000-0000-0000-4b45594d5354 \
        driver/00000000-0000-0000-0000-494363447256 \
        driver/00000000-0000-0000-0000-4d53546d7374 \
        driver/00000000-0000-0000-0000-53626f786476 \
        driver/00000000-0000-0000-0000-564c544b4456; do
        [ -s "$1/$file" ] || return 1
    done

    return 0
}

find_stock_tee() {
    local bootloader

    STOCK_TEE=""
    bootloader="$(getprop ro.bootloader)"
    # A flat custom-ROM vendor may contain A556B-signed trustlets on an
    # A556E device. Prefer an exact bootloader match over that flat layout.
    if [ -n "$bootloader" ] && has_required_tee_files "${STOCK_TEE_ROOT}/${bootloader}"; then
        STOCK_TEE="${STOCK_TEE_ROOT}/${bootloader}"
        return 0
    fi

    if [ -n "$bootloader" ] && has_required_tee_files "${BUNDLED_TEE_ROOT}/${bootloader}"; then
        STOCK_TEE="${BUNDLED_TEE_ROOT}/${bootloader}"
        return 0
    fi

    # Other firmware revisions (including OneUI) keep using their own TAs.
    # Never guess a compatible revision by model prefix or directory order.
    if has_required_tee_files "$STOCK_TEE_ROOT"; then
        STOCK_TEE="$STOCK_TEE_ROOT"
        return 0
    fi

    return 1
}

find_and_mount_vendor() {
    local slot_vendor="/dev/block/mapper/vendor${BOOT_SLOT}"
    local candidates="/dev/block/by-name/vendor $slot_vendor"
    local i
    local blockdev

    mkdir -p "$STOCK_VENDOR" "$TARGET_TEE"

    if is_mounted "$STOCK_VENDOR"; then
        return 0
    fi

    i=0
    while [ "$i" -lt 12 ]; do
        for blockdev in $candidates; do
            if try_mount_vendor "$blockdev"; then
                log_msg "mounted stock vendor from $blockdev"
                return 0
            fi
        done
        i=$((i + 1))
        sleep 1
    done

    return 1
}

use_stock_tee() {
    local staged="${TARGET_TEE}.new"
    local backup="${TARGET_TEE}.previous"

    if ! find_stock_tee; then
        log_msg "no complete TEE set found, keeping ramdisk tee"
        return 1
    fi

    if is_mounted "$TARGET_TEE" && ! umount "$TARGET_TEE"; then
        log_msg "failed to unmount ramdisk tee, leaving it unchanged"
        return 1
    fi

    # Stage on the ramdisk before replacing anything. Dereference symlinks
    # so the copied TAs remain usable after the ROM vendor is unmounted.
    rm -rf "$staged"
    if ! mkdir -p "$staged" ||
        ! cp -afL "${STOCK_TEE}/." "$staged/" 2>/dev/null ||
        ! has_required_tee_files "$staged"; then
        rm -rf "$staged"
        log_msg "failed to stage TEE from ${STOCK_TEE}, keeping ramdisk tee"
        return 1
    fi

    rm -rf "$backup"
    if ! mv "$TARGET_TEE" "$backup"; then
        rm -rf "$staged"
        log_msg "failed to preserve ramdisk tee, leaving it unchanged"
        return 1
    fi
    if ! mv "$staged" "$TARGET_TEE"; then
        mv "$backup" "$TARGET_TEE"
        rm -rf "$staged"
        log_msg "failed to install prepared TEE, restored ramdisk tee"
        return 1
    fi

    rm -rf "$backup"
    log_msg "using TEE from ${STOCK_TEE} via copy"
    echo "$STOCK_TEE" > "$PREPARED_MARKER"
    return 0
}

# TWRP and OrangeFox write their mode here before they map the logical partitions. In fastboot mode they
# then unmap them once, for fastbootd. A vendor that this script has mounted at that moment stays mapped,
# and fastbootd cannot open it any more: on a tester's SM-A556B (20 December 2026) only vendor_a answered
# "Could not open partition", and flashing it failed with "No such file or directory".
in_fastboot_mode() {
    local mode
    local i=0

    while [ "$i" -lt 12 ]; do
        mode="$(getprop ro.twrp.fastbootd)"
        [ -n "$mode" ] && break
        i=$((i + 1))
        sleep 1
    done

    [ "$mode" = 1 ]
}

if in_fastboot_mode; then
    log_msg "fastboot mode, leaving the stock vendor unmounted"
    exit 0
fi

log_msg "preparing stock tee for bootloader $(getprop ro.bootloader)"

if [ -f "$PREPARED_MARKER" ]; then
    log_msg "stock tee already prepared"
    cleanup_dyndata_mapping
    setprop vendor.recovery.tee_prepared 1
    exit 0
fi

if find_and_mount_vendor; then
    apply_stock_build_props
    use_stock_tee
    cleanup_stock_vendor
else
    log_msg "failed to mount stock vendor, trying bundled bootloader TEE"
    use_stock_tee
fi
cleanup_dyndata_mapping
setprop vendor.recovery.tee_prepared 1

exit 0
