#!/system/bin/sh
# DeathUI 9: does this phone start from its second slot? For the Galaxy A55 with root.
#
#   su -c 'sh /sdcard/Download/DeathUI-9-Slot-Test.sh'
#
# The first run installs BUILD 3 into slot B, the way Samsung updates this phone: with Android's own update engine,
# while Android runs. Slot A keeps the old system until the new one has started. After a restart, the second run says
# which slot the phone took and writes a report. If the phone does not fit, the first run ends before it changes
# anything.
#
# make_slot_test.py fills in the three lines with an @ and puts the update packages behind the last line.

folder=/data/local/tmp/deathui-slot-test
state=$folder/state
certificates=/system/etc/security/otacerts.zip
payload=/data/ota_package/deathui-slot-test.bin
download=/data/media/0/Download
report=$download/DeathUI-9-Slot-Test.txt

model=$(getprop ro.boot.em.model)
firmware=$(getprop ro.boot.bootloader)
build=$(getprop ro.build.display.id)
slot=$(getprop ro.boot.slot_suffix)
boot=$(cat /proc/sys/kernel/random/boot_id)
new_system=@SYSTEM@
new_system_size=@SIZE@

case $model in
# @MODELS@
esac

refuse() {
    rm -rf $folder $payload 2> /dev/null
    echo
    echo "STOP: $*"
    echo "Nothing was changed."
    exit 1
}

# This file has the parts at these places, in blocks of 4 KiB.
part() { tail -c "+$(($1 * 4096 + 1))" "$0" | head -c "$2"; }

# The engine has to trust the key of this test until the installation ends. So the certificate lies over the file of the
# system for that time, where the engine and the other services see it.
in_engine() { nsenter -t "$(pidof update_engine)" -m -- "$@"; }

# In KiB, because the shell counts with 32 bits.
size_of() { echo $(($(blockdev --getsz "$1") / 2)); }

# The ROM lends the free end of super to /data. In slot B system is only as large as its image, so there it can lend
# more and make /data larger at the first start. That works if /data already reaches into the lent part. If slot B fails
# after that, slot A has less room than /data believes, and new files can get lost.
data_could_grow() {
    [ "$(df -k /data | awk 'END {print $2}')" -gt "$(size_of /dev/block/by-name/userdata)" ] &&
        [ "$(size_of /dev/block/mapper/system_a)" -gt $new_system_size ]
}

# In case that it happened all the same.
data_is_too_large() {
    set -- $(df -k /data | tail -n 1)
    [ "$2" -gt "$(size_of "$1")" ]
}

slots() { od -A n -t x1 -j 2048 -N 20 /dev/block/by-name/slotinfo | tr -d '\n'; }

# The bootloader counts its own tries too, and goes back to slot A if its main part does not come up from slot B. But by
# its messages it only counts while a mark in its first stage is empty: the mark says that this bootloader has started
# before. In Samsung's firmware files the mark is empty. This package brings no first stage, so the engine copied slot
# A's, mark included. Page 42 of the first stage has the settings of that counter, page 43 the mark.
first_stage() { dd if="/dev/block/by-name/fld_$1" bs=4096 skip="$2" count="$3" 2> /dev/null; }
without_mark() { { first_stage "$1" 0 43; first_stage "$1" 44 4096; } | sha256sum; }
mark_of() { first_stage "$1" 43 1 | od -A n -t x1 -N 8 | tr -d '\n'; }

empty_the_mark() {
    local fld=/dev/block/by-name/fld_b empty locked
    empty=$(head -c 4096 /dev/zero | sha256sum)
    [ "$(first_stage b 42 1 | head -c 4)" = EXDM ] || return 1
    if [ "$(first_stage b 43 1 | sha256sum)" != "$empty" ]; then
        [ "$(first_stage b 43 1 | head -c 4)" = EXDM ] || return 1
        # The engine leaves everything that it has checked as read-only.
        locked=$(blockdev --getro $fld)
        blockdev --setrw $fld
        dd if=/dev/zero of=$fld bs=4096 seek=43 count=1 conv=notrunc,fsync 2> /dev/null
        [ "$locked" = 0 ] || blockdev --setro $fld
        blockdev --flushbufs $fld
    fi
    [ "$(first_stage b 43 1 | sha256sum)" = "$empty" ] && [ "$(without_mark a)" = "$(without_mark b)" ]
}

engine_status() {
    timeout 3 update_engine_client --follow 2>&1 |
        sed -n 's/.*onStatusUpdate(UPDATE_STATUS_\([A-Z_]*\).*/\1/p' | tail -n 1
}

# What the bootloader and the kernel said about the slots. Lines with settings of the bootloader stay out, because the
# serial number is one of them.
last_start() {
    local words='\[AB\]|EXAB|EXBC|tries_remaining|check_signature|Hash of data|snapuserd|Kernel panic|reboot reason|DDP'
    strings /proc/last_kmsg 2> /dev/null | grep -E "$words" | grep -vE 'boot\.[a-z_.]*=|serial|em\.did' |
        tail -n 100 | cut -c 1-250
}

write_report() {
    mkdir -p $download
    {
        echo "DeathUI 9 slot test: $*"
        echo "phone: $model, $firmware, kernel $(uname -r)"
        echo "system: $build, slot $slot"
        echo "slot table:$(slots), marks of the bootloader: A$(mark_of a), B$(mark_of b)"
        echo "data: $(df -k /data | tail -n 1), partition $(size_of /dev/block/by-name/userdata)," \
            "lent $(getprop sys.ddp.extdata_range)"
        for name in $(dmctl list devices | grep -oE '^ *system_[ab](-[a-z]*)? ' | sort); do
            echo "$name: $(dmctl table "$name" | tail -n +2 | tr '\n' ' ')"
        done
        echo "--- update engine"
        cat /data/misc/update_engine_log/* 2> /dev/null |
            grep -E 'ERROR|onPayload|Merge|merge|rollback|finished last action|slot' |
            grep -vE 'Loaded metadata|_slot(_on_reboot)?: ' | tail -n 60 | cut -c 1-300
        echo "--- last start"
        last_start
    } > $report 2>&1
    chown media_rw:media_rw $report
    chmod 664 $report
    echo
    echo "The report is in Download: DeathUI-9-Slot-Test.txt. Please send it in private."
}

# Android finishes the update by itself after the first complete start. That takes seconds, but it can begin late.
wait_for_merge() {
    local left=150
    while dmctl table "system$slot" | grep -qE ' (user|snapshot)'; do
        [ $left = 150 ] && echo "Android is still finishing the update. This can take a few minutes..."
        left=$((left - 1))
        [ $left -gt 0 ] || return 1
        sleep 2
    done
}

second_run() {
    if [ "$slot" = _b ]; then
        wait_for_merge && merged="and finished the update" || merged="but the update is not finished yet"
        echo "Checking the new system..."
        if [ "$(sha256sum /dev/block/mapper/system_b | cut -c 1-64)" = $new_system ]; then
            write_report "WORKS. The phone started from slot B $merged. The system is BUILD 3."
            echo "IT WORKS: the phone started from slot B $merged. You are on BUILD 3."
        else
            write_report "The phone started from slot B $merged, but the system is not the expected one."
            echo "The phone started from slot B $merged, but the system is not the expected one."
        fi
    elif data_is_too_large; then
        write_report "The phone started from slot A again. /data IS LARGER THAN ITS ROOM."
        echo "The phone did not stay on slot B. It runs the old system again."
        echo "WARNING: /data is larger than its room now. Save your files on a PC and tell me before you go on."
    else
        write_report "The phone started from slot A again."
        echo "The phone did not stay on slot B. It runs the old system again."
    fi
    rm -rf $folder
}

check_phone() {
    [ -n "$firmware_wanted" ] || refuse "this is no Galaxy A55 (${model:-unknown model})."
    [ "$firmware" = "$firmware_wanted" ] || refuse "the firmware is $firmware. This needs $firmware_wanted."
    [ "$slot" = _a ] || refuse "the phone already runs from slot B. That is the answer already: please tell me."
    case $build in
    *REVIVED*STABLE*"BUILD "[123]"]") ;;
    *) refuse "the system is \"$build\". This needs DeathUI 9: Revived, BUILD 1, 2 or 3." ;;
    esac
    [ "$(getprop sys.boot_completed)" = 1 ] || refuse "Android has not finished its start. Try again in a minute."
    [ "$(head -c 16777216 /dev/block/by-name/init_boot_a | sha256sum | cut -c 1-64)" = "$start_image" ] ||
        refuse "init_boot is not the one of the firmware. Is Magisk or KernelSU in it? This test would remove it."
    ! data_could_grow ||
        refuse "/data uses room of the system partitions here, and slot B could change that room. Please tell me."
    local battery=/sys/class/power_supply/battery/capacity
    [ ! -f $battery ] || [ "$(cat $battery)" -ge 40 ] || refuse "charge the battery to at least 40 %."
    [ "$(df -k /data | awk 'END {print $4}')" -gt 300000 ] || refuse "there is less than 300 MB free."
    [ -n "$(pidof update_engine)" ] || refuse "the update engine does not run."
}

# Shows what the engine does until it ends.
follow() {
    local step='' percent shown=''
    while kill -0 $client 2> /dev/null; do
        sleep 2
        set -- $(tail -n 5 $folder/client.log |
            sed -n 's/.*UPDATE_STATUS_\([A-Z_]*\) ([0-9]*), \([0-9.e-]*\)).*/\1 \2/p' | tail -n 1)
        case $1 in
        DOWNLOADING) step="1 of 3, copying the system" ;;
        VERIFYING) step="2 of 3, checking it" ;;
        FINALIZING) step="3 of 3, finishing" ;;
        *) continue ;;
        esac
        percent=$(echo "$2" | awk '{print int($1 * 10) * 10}')
        [ "$step$percent" = "$shown" ] || echo "Step $step: $percent %"
        shown=$step$percent
    done
}

first_run() {
    case $(engine_status) in
    UPDATED_NEED_REBOOT) ;;
    DOWNLOADING | VERIFYING | FINALIZING)
        echo "The update is being installed already."
        mkdir -p $folder
        update_engine_client --follow > $folder/client.log 2>&1 &
        client=$!
        follow
        ;;
    *)
        check_phone
        echo "$model, $build, slot A. Installing BUILD 3 into slot B."
        echo "This can take 10 minutes. You can use the phone, but do not turn it off."
        rm -rf $folder
        mkdir -p $folder
        part $certificate_at $certificate_size > $folder/otacerts.zip
        part $package_at $package_size > $payload
        [ "$(sha256sum < $payload | cut -c 1-64)" = $package_sha256 ] ||
            refuse "this file is damaged. Download it again."
        chown system:cache $payload
        chmod 644 $payload
        restorecon $payload > /dev/null 2>&1
        chcon u:object_r:system_file:s0 $folder/otacerts.zip
        in_engine mount -o bind $folder/otacerts.zip $certificates || refuse "the engine cannot see the certificate."
        echo "$boot started" > $state
        update_engine_client --update --follow --payload=file://$payload --offset=0 --size=$package_size \
            --headers="$package_headers" > $folder/client.log 2>&1 &
        client=$!
        follow
        in_engine umount $certificates
        ;;
    esac
    rm -f $payload
    if [ "$(engine_status)" != UPDATED_NEED_REBOOT ]; then
        result=$(grep -oE 'ErrorCode::[A-Za-z]* \([0-9]*\)' $folder/client.log | tail -n 1)
        write_report "The installation failed: ${result:-no answer from the engine}"
        rm -rf $folder
        refuse "the installation failed: ${result:-no answer from the engine}."
    fi
    if ! empty_the_mark; then
        update_engine_client --reset_status > /dev/null 2>&1
        write_report "The installation was taken back, the first stage of the bootloader is not as expected."
        refuse "the bootloader's way back to slot A could not be prepared. The update was taken back."
    fi
    echo "$boot installed" > $state
    echo
    echo "DONE. BUILD 3 is in slot B."
    echo "1. Restart the phone now. The first start takes longer."
    echo "2. When it is on, run the same command again."
}

if [ "$(id -u)" != 0 ]; then
    refuse "this needs root: su -c 'sh $0'"
fi
# The phone stays awake until the end, also with the screen off.
echo deathui-slot-test > /sys/power/wake_lock 2> /dev/null
trap 'echo deathui-slot-test > /sys/power/wake_unlock 2> /dev/null' EXIT
last_boot=$boot
what=
[ ! -f $state ] || read -r last_boot what < $state
if [ "$last_boot" = "$boot" ]; then
    first_run
elif [ "$what" = started ] && [ "$slot" = _a ]; then
    echo "The last installation was cut off. It starts again."
    first_run
else
    second_run
fi
exit 0
