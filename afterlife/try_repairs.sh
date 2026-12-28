#!/system/bin/sh
# Try the repairs of DeathUI 9: Revived, BUILD 2, on a phone with BUILD 1, before there is a BUILD 2. It needs root.
# Nothing is written to a partition, and a restart takes everything back. One at a time:
#
#   su -c 'sh /sdcard/Download/try_repairs.sh bluetooth'   music over the audio chip, as on the stock system
#   su -c 'sh /sdcard/Download/try_repairs.sh log'         what the phone wrote about it, without addresses
#   su -c 'sh /sdcard/Download/try_repairs.sh usb'         USB devices: a stick, a mouse, a keyboard
set -u
trap '' HUP # "usb" cuts a connection over USB for a moment, and this has to go on

# The numbers are the ones of bt_audio.py. A test compares them.
LIB=/system/lib64/libaudiopolicymanagerdefault.so
BEFORE=2896f0689945b4f41b1810ac3ceadbd201a504720b15d87ce771705f5860a542
AFTER=65af5dcf43565d1c47e554946158dfe46367d299b8c464ec64ebbcf4646046ca
COPY=/data/local/tmp/deathui_audio_policy.so
OFF=persist.bluetooth.a2dp_offload.disabled
NODE=/sys/class/usb_notify/usb_control/usb_sl

die() { echo "STOPPED: $*"; exit 1; }
sum_of() { sha256sum "$1" | cut -d ' ' -f 1; }
put() { printf "$2" | dd of="$COPY" bs=1 seek="$1" conv=notrunc 2> /dev/null; }

[ "$(id -u)" = 0 ] || die "this needs root. Put it between the quotes of su -c '...'"

case "${1:-}" in
bluetooth)
    case "$(sum_of $LIB)" in
    "$AFTER") echo "The changed library is there already." ;;
    "$BEFORE")
        cp $LIB $COPY || die "could not copy the library"
        put 152 '\316'
        put 160 '\316'
        put 247200 'l_deathui=1;connect=128;format'
        put 247232 'l_a2dp_format'
        put 402268 '\041\022\355\020\041\024\023\213'
        [ "$(sum_of $COPY)" = $AFTER ] || die "the copy did not come out right, and nothing was changed"
        chown 0:0 $COPY && chmod 644 $COPY && chcon u:object_r:system_lib_file:s0 $COPY || die "could not prepare the copy"
        nsenter -t 1 -m -- mount -o bind $COPY $LIB || die "could not put the copy in place"
        ;;
    *) die "this phone does not have the system of DeathUI 9: Revived, BUILD 1" ;;
    esac
    # Only until the restart: -n does not store it. Without the tool of the root app the setting stays, so say it.
    for tool in "$(command -v resetprop)" /data/adb/ksu/bin/resetprop; do
        [ -x "$tool" ] && "$tool" -n $OFF false && break
    done
    if [ "$(getprop $OFF)" != false ]; then
        setprop $OFF false
        echo "NOTE: after this test turn \"Disable Bluetooth A2DP hardware offload\" on again in the developer options."
    fi
    old=$(pidof audioserver)
    killall audioserver
    n=0
    while [ $n -lt 10 ]; do
        n=$((n + 1))
        sleep 1
        new=$(pidof audioserver) && [ "$new" != "$old" ] && break
    done
    [ "$(sum_of "/proc/$(pidof audioserver)/root$LIB")" = $AFTER ] || die "the audio server does not see the copy. Restart the phone"
    svc bluetooth disable
    sleep 3
    svc bluetooth enable
    echo "Ready. Connect the headphones, choose SBC, aptX or SSC, and play music for a minute. AAC never uses the chip."
    echo "Then run this again with: log"
    ;;
log)
    echo "$OFF=$(getprop $OFF)"
    logcat -b all -d | grep -E 'l_deathui=|audio_hw_a2dp_proxy' | sed -E 's/([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}/(address)/g' | tail -n 60
    ;;
usb)
    [ -e $NODE ] || die "this kernel has no $NODE"
    echo "before: $(cat $NODE)"
    # Locked and unlocked again, as the system reports it after a start. Every module of the A55 lets go after that.
    { echo 2 > $NODE && echo 0 > $NODE; } 2> /dev/null || die "this kernel does not take numbers, so the fault is another one"
    echo "after: $(cat $NODE)"
    echo "Take the USB device out and plug it in again. Until the next restart the phone accepts such devices while it is locked, too."
    ;;
*) die "say what to try: bluetooth, log or usb" ;;
esac
