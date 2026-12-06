#!/system/bin/sh
# T1. Separates GC-able garbage (churn) from retained memory (leak).
# Usage: su -c 'sh forcegc.sh [pkg]'
. "$(dirname "$0")/common.sh"; need_root
pkg=${1:-$LAUNCHER}; pid=$(pidof_pkg "$pkg")
echo "$HDR"
row "$pkg"
force_gc "$pid" 8; row "$pkg"
force_gc "$pid" 8; row "$pkg"      # second GC lets finalizers/cleaners of hardware bitmaps run
echo "Interpretation: a large drop in bmp_nonmalloc_kb/egl_mtrack_kb = collectable churn (finding #1/#5)."
echo "No drop = still reachable -> take a heap dump: am dumpheap $pid /data/local/tmp/l.hprof"
