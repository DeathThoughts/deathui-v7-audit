# In slot A this gives an update to update_engine and shows what came out. In slot B it lets the engine finish the
# update, as after a normal start. The argument is the name of the package, a folder that update.py made.
. /metadata/test/functions.sh

engine_is_idle() { grep -qs 'Terminating cleanup previous update' /data/misc/update_engine_log/*; }

labels() {
    local name path
    for name in $(ls /dev/block/by-name); do
        path=$(readlink -f "/dev/block/by-name/$name")
        echo "$(ls -Z "$path" | sed 's/^u:object_r:\([a-z_]*\):.*/\1/') $name"
    done | sort | awk '$1 != last {printf " | %s:", $1; last = $1} {printf " %s", $2}'
}

compare_slots() {
    local name same= other=
    for name in $(ls /dev/block/by-name | sed -n 's/_a$//p'); do
        if cmp -s "/dev/block/by-name/${name}_a" "/dev/block/by-name/${name}_b"; then
            same="$same $name"
        else
            other="$other $name"
        fi
    done
    say "$1: same in both slots:${same:- none}; different:${other:- none}"
}

# What Android does when a start is complete. Without it the engine waits.
complete_start() {
    start update_verifier
    setprop sys.boot_completed 1
    sleep 3
    vdc checkpoint commitChanges > /dev/null 2>&1
    start update_engine
    within 40 there_is android.os.UpdateEngineService || finish "the engine does not answer"
}

system_runs_from() { say "system runs from: $(dmctl table system_b | tail -n +2 | tr '\n' ' ')"; }

say "slot $slot, update $argument, SELinux $(getenforce), slot service $(getprop init.svc.vendor.boot-default)"
say "the changed file: $(tail -n 1 /system/etc/hosts)"
say "labels:$(labels)"

if [ "$slot" = _a ]; then
    compare_slots "before"
    complete_start
    within 60 engine_is_idle || say "the engine is still busy with the last update"
    say "engine: $(cat "/proc/$(pidof update_engine)/attr/current")"
    update=$files/$argument
    [ -f "$update/payload.bin" ] || finish "nothing to install"
    # Our key has to be the one that the engine trusts.
    chcon u:object_r:system_file:s0 "$update/otacerts.zip"
    mount -o bind "$update/otacerts.zip" /system/etc/security/otacerts.zip || finish "no certificate"
    payload=/data/ota_package/payload.bin
    cp "$update/payload.bin" $payload
    chown system:cache $payload
    chmod 644 $payload
    restorecon $payload
    update_engine_client --update --follow --payload=file://$payload --offset=0 --size="$(stat -c %s $payload)" \
        --headers="$(cat "$update/headers")" > /data/client.log 2>&1 &
    client=$!
    while kill -0 $client 2> /dev/null; do
        sleep 20
        say "$(tail -n 1 /data/client.log | sed 's/.*] //')"
    done
    say "result: $(grep -o 'onPayloadApplicationComplete.*' /data/client.log | tail -n 1)"
    compare_slots "after"
    # The table of the slot service: eight bytes for each slot, the first four are bootable, active, successful and the
    # tries that are left.
    say "slots: $(dd if=/dev/block/by-name/slotinfo bs=1 skip=2048 count=20 2> /dev/null | od -A n -t x1 | tr -d '\n')"
    finish "slot A is done"
fi

system_runs_from
complete_start
timeout 600 update_engine_client --merge > /data/merge.log 2>&1
say "merge: exit $?, $(sed -n 's/.*] //;$p' /data/merge.log)"
system_runs_from
say "image $(sha256sum /dev/block/mapper/system_b | cut -d' ' -f1)"
finish "slot B is done"
