#!/system/bin/sh
# Usage: su -c 'sh memwatch.sh <label> [interval_s=30] [samples=0(=forever)] [pkg...]'
# Writes $OUT/memwatch_<label>_<ts>.csv with one row per package per sample.
. "$(dirname "$0")/common.sh"; need_root
label=${1:-run}; iv=${2:-30}; n=${3:-0}; if [ $# -ge 3 ]; then shift 3; else set --; fi
pkgs=${*:-"$LAUNCHER $SYSUI"}
f="$OUT/memwatch_${label}_$(ts).csv"; echo "$HDR" > "$f"; echo "-> $f"
i=0
while [ "$n" = 0 ] || [ "$i" -lt "$n" ]; do
  for p in $pkgs; do row "$p" | tee -a "$f"; done
  i=$((i+1)); sleep "$iv"
done
