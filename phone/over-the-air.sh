# Runs inside the virtual phone: an update as people would get it. A program in the rights of Settings, without root,
# gives the engine an address of over_the_air.py, the engine downloads and installs, and init starts after-update.sh.
# The argument is the name of the package, or none to see only what the last update has left. Installing one from slot A
# and the next one from slot B shows that updates can follow each other.
. /metadata/test/functions.sh
place=/mnt/over-the-air
here=${slot#_}
other=$([ "$here" = a ] && echo b || echo a)

label() { ls -dZ "$1" | cut -d' ' -f1; }
first_stage() { dd if="/dev/block/by-name/fld_$1" bs=4096 skip=43 count=1 2> /dev/null; }
mark_of() { first_stage "$1" | od -A n -t x1 -N 8 | tr -d '\n'; }
slots() { od -A n -t x1 -j 2048 -N 20 /dev/block/by-name/slotinfo | tr -d '\n'; }
engine_is_idle() { grep -qs 'Terminating cleanup previous update' /data/misc/update_engine_log/*; }
is_set() { [ -n "$(getprop "$1")" ]; }

network() {
    local module card
    for module in mii usbnet cdc_ether; do insmod /system_dlkm/lib/modules/$module.ko; done
    within 20 [ -e /sys/class/net/eth0 ] || [ -e /sys/class/net/usb0 ] || finish "no network card"
    card=$(ls /sys/class/net | grep -E '^(usb|eth)0$')
    ip link set "$card" up
    ip addr add 10.0.2.15/24 dev "$card"
    ip route add default via 10.0.2.2 dev "$card"
    ip rule add from all lookup main pref 1
}

# What a ROM with the page would have in it: the certificate of the packages, and our step where init can start it.
# /metadata allows no change of rights at the start of a program, so everything goes to a disk in memory.
prepare() {
    mkdir -p $place
    mount -t tmpfs tmpfs $place
    cp -R $files/after-update.sh $files/page.dex $files/otacerts.zip $files/cacerts $place/
    chmod -R u=rwX,go=rX $place
    chmod 755 $place/after-update.sh
    chcon u:object_r:system_file:s0 $place $place/page.dex
    chcon u:object_r:update_engine_exec:s0 $place/after-update.sh
    local file=/system/etc/security/otacerts.zip folder=/system/etc/security/cacerts
    chcon "$(label $file)" $place/otacerts.zip
    chcon "$(label $folder/6187b673.0)" $place/cacerts/*
    chcon "$(label $folder)" $place/cacerts
    mount -o bind $place/otacerts.zip $file
    mount -o bind $place/cacerts $folder
    mkdir -p /data/adb/ksu/bin
    cp $files/ksud /data/adb/ksud
    chmod 755 /data/adb/ksud
    ln -sf /data/adb/ksud /data/adb/ksu/bin/su
    /data/adb/ksud debug mark refresh > /dev/null 2>&1
}

as_settings() { /data/adb/ksu/bin/su -Z u:r:system_app:s0 1000 -c "$1"; }

fill() {
    local number=0
    mkdir -p /data/filled
    while [ $number -lt 6 ]; do
        dd if="/dev/block/mapper/system$slot" of=/data/filled/$number bs=1M count=64 skip=$((number * 64)) 2> /dev/null
        number=$((number + 1))
    done
    (cd /data/filled && sha256sum * > /data/filled.sums)
    sync
}

say "slot $slot, $(getprop ro.build.display.id), SELinux $(getenforce), package $argument"
[ -d /data/filled ] || fill
complete_start
within 120 engine_is_idle || say "the engine is still busy with the last update"
say "image $(head -c "$(cat $files/system-size)" /dev/block/mapper/system$slot | sha256sum | cut -d' ' -f1)"
say "data: $(cd /data/filled && sha256sum -c /data/filled.sums 2>&1 | grep -c ': OK') of 6 files are whole"
if [ "$argument" != none ]; then
    network
    prepare
    # A real bootloader has marked its first start from this slot by now.
    [ -n "$(first_stage $here | tr -d '\0')" ] || first_stage $other |
        dd of=/dev/block/by-name/fld_$here bs=4096 seek=43 conv=notrunc,fsync 2> /dev/null
    say "before: slots$(slots), marks: a$(mark_of a), b$(mark_of b)"
    say "Settings: $(as_settings id)"
    as_settings "CLASSPATH=$place/page.dex exec app_process64 /system/bin Page \
        https://10.0.2.2:8443/releases/download/$argument/payload.bin $(tr '\n' ' ' < $files/$argument.txt)" 2>&1 |
        grep --line-buffered -E 'page:|rror|xception' | while read -r line; do say "$line"; done
    within 60 is_set ota.warm_reset.mark
    say "our step: mark $(getprop ota.warm_reset.mark)"
    say "after: slots$(slots), marks: a$(mark_of a), b$(mark_of b)"
    dmesg | sed -n 's/.*avc:  denied *//p' | grep -E 'scontext=u:r:(update_engine|system_app):' | cut -c 1-230 |
        while read -r line; do say "denied: $line"; done
fi
finish "over"
