# For the scripts that run inside Android on the virtual phone. The first line of such a script is
#   . /metadata/test/functions.sh
# and its last command is finish. Everything it prints goes to the console, where start.py shows the lines of say.
exec > /dev/console 2>&1
files=/metadata/test
slot=$(getprop ro.boot.slot_suffix)
argument=$(getprop ro.boot.phonetest)

say() { echo "@phone $(cut -d' ' -f1 /proc/uptime) $*"; }

# Android writes everything back, mounts its disks read-only and turns the machine off. So the disk loses nothing.
finish() {
    say "$*"
    echo "@phone end"
    sync
    for key in s u o; do echo $key > /proc/sysrq-trigger; sleep 1; done
    sleep 30
}

# within SECONDS COMMAND: wait until the command succeeds
within() {
    local left=$1
    shift
    until "$@"; do
        left=$((left - 1))
        [ $left -gt 0 ] || return 1
        sleep 1
    done
}

there_is() { service check "$1" 2>&1 | grep -q ': found'; }

# What Android does by itself when a start is complete: it marks the slot as good. Without it the update engine waits.
complete_start() {
    setprop sys.boot_completed 1
    sleep 3
    vdc checkpoint commitChanges > /dev/null 2>&1
    start update_engine
    within 40 there_is android.os.UpdateEngineService || finish "the engine does not answer"
}
