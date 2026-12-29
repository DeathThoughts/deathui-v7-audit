#!/system/bin/sh
# What the ROM itself has to do after an update of Android's own kind. Init starts this when the update engine has
# chosen the other slot (ota.warm_reset=1). With the label update_engine_exec it runs in the rights of the engine, so
# the SELinux policy stays as it is and nobody needs root.
#
# It empties the bootloader's mark "has started before" in the other slot, which the engine copied from the running one.
# With that mark the bootloader does not count its own tries there, see docs/OTA.md. The page that asked for the update
# reads the result in ota.warm_reset.mark, and has to take the update back unless it is "empty".
export PATH=/system/bin
case $(getprop ro.boot.slot_suffix) in
_a) here=a other=b ;;
_b) here=b other=a ;;
*) exit 1 ;;
esac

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

if empty_the_mark; then
    setprop ota.warm_reset.mark empty
else
    setprop ota.warm_reset.mark failed
fi
