# Runs in the recovery of the virtual phone while a native update waits for its first start. It does what the slot
# button of the recovery does: it asks the slot service for slot A. Start it with start.py --recovery from slot B.
#
# The service first makes sure that sdb and sdc are the two boot areas of the phone's storage. A PC has none, so this
# script puts their numbers where the service looks for them.
. /phonetest/functions.sh

slots() { od -A n -t x1 -j 2048 -N 20 /dev/block/by-name/slotinfo | tr -d '\n'; }

# The content of all partitions of slot A, to see what the service changes.
digests() { (cd /dev/block/by-name && for partition in *_a; do sha256sum "$partition"; done); }

# give_boot_area DISK NUMBER: other files in place of the ones that the kernel shows for this disk
give_boot_area() {
    local device
    device=$(readlink -f "/sys/block/$1/device")
    mount -t tmpfs tmpfs "$device"
    mkdir -p "$device/unit_descriptor" "$device/block/$1"
    echo "$2" > "$device/unit_descriptor/boot_lun_id"
    ln -s "$device" "$device/block/$1/device"
}

say "recovery from slot $slot, $(getprop ro.twrp.version)$(getprop ro.orangefox.version)"
give_boot_area sdb 0x01
give_boot_area sdc 0x02
within 60 bootctl get-current-slot > /dev/null || finish "the slot service does not answer"
say "slot table:$(slots)"
digests > /tmp/before
say "slot A: $(bootctl set-active-boot-slot 0 2>&1 | tail -n 1)"
say "slot table:$(slots), active $(bootctl get-active-boot-slot)"
digests > /tmp/after
# Not with diff: the one of the recoveries writes another format than expected here, and nothing would be found.
changed=$(grep -vxFf /tmp/before /tmp/after | sed 's/^[0-9a-f]*  //' | tr '\n' ' ')
say "slot A has $(grep -c . /tmp/after) partitions, changed: ${changed:-none}"
finish "the recovery is done"
