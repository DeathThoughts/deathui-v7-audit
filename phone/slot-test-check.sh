# Runs slot-test.sh inside the virtual phone as a tester does, before and after the restart. The argument says which
# part of the test this start is:
#   grow      the first start: the ROM lends the end of super to /data
#   install   fill half of the free space, then the first run of the script
#   after     from slot B, or back in slot A: the second run, and whether the data is still whole
#   broken    from slot B: the start ends before Android is complete, and then slot A has to open /data again
#   back      slot A after the update was finished
#   refuse    phones that do not fit
#   forced    a phone whose /data could grow in slot B: the script refuses it, and then goes on because df lies
#   undone    the mark of the bootloader cannot be emptied: the script takes the update back
#   cut       the script dies while the engine works, and the tester starts it again
#   power     the phone dies while the engine works
#   again     the tester starts the script again after that
#
# With the program of a root app among the files, as ksud, the script starts in the words of the message for the tester:
# the shell user asks for root with su.
. /metadata/test/functions.sh
script=/data/media/0/Download/DeathUI-9-Slot-Test.sh

# The apps would show /data/media as /sdcard, and none runs here.
prepare_su() {
    mkdir -p /data/adb/ksu/bin
    cp $files/ksud /data/adb/ksud
    chmod 755 /data/adb/ksud
    ln -sf /data/adb/ksud /data/adb/ksu/bin/su
    mkdir -p /storage/self
    [ -e /storage/self/primary ] || ln -s /data/media/0 /storage/self/primary
    /data/adb/ksud debug mark refresh > /dev/null 2>&1
    say "as the shell user: $(as_shell 'id -un; su -c id; ls -l /sdcard/Download/' 2>&1 | tr '\n' ' ')"
}

as_shell() { /data/adb/ksu/bin/su -Z u:r:shell:s0 2000 -c "$1"; }

start_script() {
    if [ -f $files/ksud ]; then
        as_shell "su -c 'sh /sdcard/Download/DeathUI-9-Slot-Test.sh'"
    else
        sh $script
    fi
}

tester() { start_script 2>&1 | while read -r line; do [ -z "$line" ] || say "> $line"; done; }

fill() {
    local number=0 files=$(($(df -k /data | awk 'END {print $4}') / 1024 / 2 / 64))
    mkdir -p /data/filled
    while [ $number -lt $files ]; do
        dd if="/dev/block/mapper/system$slot" of=/data/filled/$number bs=1M count=64 skip=$((number * 64)) 2> /dev/null
        number=$((number + 1))
    done
    (cd /data/filled && sha256sum * > /data/filled.sums)
    sync
}

check_data() {
    if (cd /data/filled && sha256sum -c /data/filled.sums > /data/filled.log 2>&1); then
        say "data: all $(grep -c . /data/filled.sums) files are whole," \
            "$(df -k /data | awk 'END {print $3 " of " $2}') KiB"
    else
        say "DATA IS BROKEN: $(grep -v ': OK' /data/filled.log | tail -n 5 | tr '\n' ' ')"
    fi
}

borrowed_in() {
    lpdump --slot="$1" | sed -n 's/^super: \([0-9]*\) .*: dyndata (.*/\1/p' | sort -n | sed -n '1p;$p' | tr '\n' ' '
}

digest() { sha256sum "/dev/block/by-name/$1" | cut -c 1-8; }

mark_of() { dd if="/dev/block/by-name/fld_$1" bs=4096 skip=43 count=1 2> /dev/null | od -A n -t x1 -N 8 | tr -d '\n'; }

without_mark() {
    {
        dd if="/dev/block/by-name/fld_$1" bs=4096 count=43
        dd if="/dev/block/by-name/fld_$1" bs=4096 skip=44
    } 2> /dev/null | sha256sum | cut -c 1-8
}

show_partitions() {
    say "borrowed from super: $(getprop sys.ddp.extdata_range), table A: $(borrowed_in 0)table B: $(borrowed_in 1)"
    say "prism: $(cat /prism/name 2>&1), A $(digest prism_a), B $(digest prism_b)"
    say "optics: $(cat /optics/name 2>&1), A $(digest optics_a), B $(digest optics_b)"
    say "fld without its mark: A $(without_mark a) ($(readlink /dev/block/by-name/fld_a)), B $(without_mark b)"
    say "marks of the bootloader: A$(mark_of a), B$(mark_of b), read-only: A" \
        "$(blockdev --getro /dev/block/by-name/fld_a), B $(blockdev --getro /dev/block/by-name/fld_b)"
    say "slot table:$(od -A n -t x1 -j 2048 -N 32 /dev/block/by-name/slotinfo | tr -d '\n')"
    say "changed blocks in super: $(lpdump --slot=1 | grep '^super:.*cow' | tr '\n' ' ')in /data:" \
        "$(ls -s /data/gsi/ota 2>&1 | tr '\n' ' ')"
    say "notes in /metadata: $(du -sk /metadata/ota /metadata/gsi 2>&1 | tr '\n\t' '  ')"
}

# fake NAME VALUE...: the script asks for these properties and gets other answers
fake() {
    mkdir -p /data/fake
    {
        echo '#!/system/bin/sh'
        echo 'case $1 in'
        while [ $# -gt 1 ]; do
            echo "$1) echo \"$2\" ;;"
            shift 2
        done
        echo '*) /system/bin/getprop "$@" ;;'
        echo 'esac'
    } > /data/fake/getprop
    chmod 755 /data/fake/getprop
}

# The first run of the script in the background, until the engine has written something.
start_and_wait() {
    sh $script > /data/first.log 2>&1 &
    first=$!
    within 300 grep -q 'Step 1 .* [1-9]0 %' /data/first.log
}

tester_as() {
    fake "$@"
    say "as $*"
    PATH=/data/fake:$PATH sh $script 2>&1 | grep STOP | while read -r line; do say "> $line"; done
}

say "$argument: slot $slot, $(getprop ro.build.display.id)"
say "$(getprop ro.boot.em.model), verity $(getprop ro.boot.veritymode), data $(df -k /data | tail -n 1)"
[ "$(mark_of a)" = " 45 58 44 4d 01 00 00 00" ] || say "WRONG: slot A's first stage has no mark"
mkdir -p /data/media/0/Download
[ -f $script ] || cp $files/DeathUI-9-Slot-Test.sh $script
[ ! -f $files/ksud ] || prepare_su

case $argument in
grow) complete_start ;;
install)
    fill
    check_data
    show_partitions
    complete_start
    tester
    show_partitions
    check_data
    ;;
after)
    check_data
    show_partitions
    complete_start
    tester
    while read -r line; do say "report: $line"; done < /data/media/0/Download/DeathUI-9-Slot-Test.txt
    show_partitions
    check_data
    ;;
broken)
    check_data
    show_partitions
    ;;
back)
    check_data
    show_partitions
    complete_start
    say "system: $(sha256sum /dev/block/mapper/system_a | cut -d' ' -f1)"
    ;;
refuse)
    complete_start
    tester_as ro.boot.em.model SM-A566B
    tester_as ro.boot.bootloader A556BXXSDEZE4
    tester_as ro.boot.slot_suffix _b
    tester_as ro.build.display.id "DeathUI-ELITE [A55X] [S731BXXS5AZBB] [STABLE - BUILD 7]"
    tester_as sys.boot_completed ""
    printf x | dd of=/dev/block/by-name/init_boot_a bs=1 seek=16000000 conv=notrunc 2> /dev/null
    say "with a changed init_boot"
    tester
    ;;
forced)
    complete_start
    tester
    mkdir -p /data/fake
    printf '%s\n' '#!/system/bin/sh' '/system/bin/df "$@" | sed "s/^\(\/dev[^ ]* *\)[0-9]*/\11/"' > /data/fake/df
    chmod 755 /data/fake/df
    say "with another df: $(/data/fake/df -k /data | tail -n 1)"
    PATH=/data/fake:$PATH sh $script 2>&1 | while read -r line; do [ -z "$line" ] || say "> $line"; done
    ;;
undone)
    complete_start
    show_partitions
    mkdir -p /data/fake
    printf '%s\n' '#!/system/bin/sh' 'case "$*" in *of=/dev/block*) exit 1 ;; esac' 'exec /system/bin/dd "$@"' \
        > /data/fake/dd
    chmod 755 /data/fake/dd
    PATH=/data/fake:$PATH sh $script 2>&1 | while read -r line; do [ -z "$line" ] || say "> $line"; done
    while read -r line; do say "report: $line"; done < /data/media/0/Download/DeathUI-9-Slot-Test.txt
    say "engine: $(timeout 3 update_engine_client --follow 2>&1 | tail -n 1)"
    show_partitions
    ;;
cut)
    complete_start
    start_and_wait
    kill -9 $first
    say "the first run is dead: $(tail -n 1 /data/first.log)"
    tester
    ;;
power)
    complete_start
    start_and_wait
    say "the power goes: $(tail -n 1 /data/first.log)"
    echo "@phone end"
    echo b > /proc/sysrq-trigger
    sleep 30
    ;;
again)
    complete_start
    tester
    show_partitions
    ;;
esac
finish "$argument is done"
