#!/system/bin/sh
# One measured A/B leg: baseline -> workload -> immediate -> cooldown -> forced GC.
# Usage: su -c 'sh abrun.sh <label> <workload> <N> [cooldown_s=120]'
# Run the identical command once per configuration (module ON, module OFF, stock launcher without Xposed).
. "$(dirname "$0")/common.sh"; need_root
label=$1; wl=$2; n=${3:-50}; cd_s=${4:-120}
f="$OUT/ab_${label}_${wl}${n}_$(ts).csv"; echo "phase,$HDR" > "$f"
pid=$(pidof_pkg "$LAUNCHER")
log() { echo "$1,$(row "$LAUNCHER")" | tee -a "$f"; }
input keyevent KEYCODE_HOME; sleep 30;           log baseline
force_gc "$pid" 8;                               log baseline_gc
sh "$(dirname "$0")/workload.sh" "$wl" "$n";     log after_workload
sleep "$cd_s";                                   log after_cooldown
force_gc "$pid" 8; force_gc "$pid" 8;            log after_gc
echo "-> $f"
echo "retained = after_gc - baseline_gc  (leak);   transient = after_workload - after_gc  (churn)"
