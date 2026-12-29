#!/system/bin/sh
# What the ROM itself has to do for an update of Android's own kind. update.rc starts this. It has the label of the
# update engine, so it runs in the engine's rights: the SELinux policy stays as it is, and nobody needs root.
#
#   fit    Does such an update fit this phone? The Updates page asks before each one, by writing a new word into
#          sys.afterlife.update. The answer goes into ota.warm_reset.fit, behind the same word:
#            ok          yes
#            root        yes, but the start image is not one that we know, so there is probably root in it. The update
#                        brings its own start image, and that root would be gone
#            data        no: the first start of the other slot could make /data larger
#            bootloader  no: the first stage of the bootloader does not look as we know it
#   after  The engine has chosen the other slot (ota.warm_reset=1). This empties the bootloader's mark "has started
#          before" there, which the engine copied from the running slot. With that mark the bootloader does not count
#          its own tries, and the phone could not always come back by itself. ota.warm_reset.mark says "empty" or
#          "failed", and the page takes the update back unless it is "empty".
#
# docs/OTA.md has the reasons.
export PATH=/system/bin
case $(getprop ro.boot.slot_suffix) in
_a) here=a other=b ;;
_b) here=b other=a ;;
*) exit 1 ;;
esac

# init_boot of the firmware (A556BXXSABYI1, A556EXXSABYI4), and the same two with the newer snapuserd of our packages.
start_images='
c6e94f503b79186eac7d6818cc1d769ad03328dfafccb9bfa3c2b467a734efde
7a05cc524f89d7e6c610d799790b7e315a5a71c985dcafe18d546e17e5ae6fb8
4b008147e000e10b77fc8599236fda5b1722869a96328c13dc4cdfec70dbe38c
c4f11e0d6bcead2a9b9722d530a5e2a92d42f7be6f640b85446060c8045d2363'

# Page 42 of the first stage has the settings of the counter, page 43 the mark.
first_stage() { dd if="/dev/block/by-name/fld_$1" bs=4096 skip="$2" count="$3" 2> /dev/null; }
without_mark() { { first_stage "$1" 0 43; first_stage "$1" 44 4096; } | sha256sum; }

empty_the_mark() {
    local fld=/dev/block/by-name/fld_$other empty locked
    empty=$(head -c 4096 /dev/zero | sha256sum)
    [ "$(first_stage $other 42 1 | head -c 4)" = EXDM ] || return 1
    if [ "$(first_stage $other 43 1 | sha256sum)" != "$empty" ]; then
        [ "$(first_stage $other 43 1 | head -c 4)" = EXDM ] || return 1
        # The engine leaves everything that it has checked as read-only.
        locked=$(blockdev --getro $fld)
        blockdev --setrw $fld
        dd if=/dev/zero of=$fld bs=4096 seek=43 count=1 conv=notrunc,fsync 2> /dev/null
        [ "$locked" = 0 ] || blockdev --setro $fld
    fi
    [ "$(first_stage $other 43 1 | sha256sum)" = "$empty" ] && [ "$(without_mark $here)" = "$(without_mark $other)" ]
}

# In KiB. The engine may not ask a partition for its size, but it may read the list of the logical ones.
size_of() {
    local device name
    for device in /sys/block/dm-*; do
        read -r name < "$device/dm/name"
        [ "$name" != "$1" ] || echo $(($(cat "$device/size") / 2))
    done
}

# The ROM lends the free end of super to /data: "START+LENGTH" in blocks of 512 bytes. The device of /data is its own
# partition with that part behind it. If system has more room than its image needs, it is smaller in the other slot, and
# the ROM can lend more there. /data only grows then if it reaches into the lent part already.
data_could_grow() {
    local device place lent own
    # df would ask every other mounted file system too, and SELinux or a slow one could be in the way.
    while read -r device place _; do
        [ "$place" != /data ] || break
    done < /proc/mounts
    lent=$(getprop sys.ddp.extdata_range)
    lent=${lent#*+}
    own=$((($(cat "/sys/block/${device##*/}/size") - ${lent:-0}) / 2))
    # Numbers have 32 bits in this shell, too few for the bytes of /data.
    [ $(($(stat -f -c '%b * (%S / 1024)' /data))) -gt "$own" ] &&
        [ "$(size_of "system_$here")" -gt $(($(stat -f -c %b /) * 4)) ]
}

fits() {
    local image
    image=$(head -c 16777216 /dev/block/by-name/init_boot_$here | sha256sum | cut -c 1-64)
    if [ "$(first_stage $here 42 1 | head -c 4)" != EXDM ]; then
        echo bootloader
    elif data_could_grow; then
        echo data
    elif echo "$start_images" | grep -qx "$image"; then
        echo ok
    else
        echo root
    fi
}

case $1 in
fit)
    setprop ota.warm_reset.mark ''
    setprop ota.warm_reset.fit "$(getprop sys.afterlife.update) $(fits)"
    ;;
after)
    if empty_the_mark; then
        setprop ota.warm_reset.mark empty
    else
        setprop ota.warm_reset.mark failed
    fi
    ;;
esac
