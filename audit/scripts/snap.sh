#!/system/bin/sh
# Usage: su -c 'sh snap.sh <label> [pkg]'   Full forensic snapshot into $OUT/snap_<label>_<ts>/
. "$(dirname "$0")/common.sh"; need_root
label=${1:-snap}; pkg=${2:-$LAUNCHER}; pid=$(pidof_pkg "$pkg")
d="$OUT/snap_${label}_$(ts)"; mkdir -p "$d"
cat /proc/meminfo > "$d/proc_meminfo.txt"
cat /proc/pressure/memory > "$d/psi_memory.txt" 2>/dev/null
dumpsys meminfo -d "$pid" > "$d/meminfo_d.txt" 2>&1
dumpsys meminfo --unreachable "$pid" > "$d/meminfo_unreachable.txt" 2>&1
dumpsys gfxinfo "$pkg" > "$d/gfxinfo.txt" 2>&1
dumpsys SurfaceFlinger --list > "$d/sf_layers.txt" 2>&1
dumpsys SurfaceFlinger > "$d/sf_full.txt" 2>&1
showmap "$pid" > "$d/showmap.txt" 2>&1
command -v dmabuf_dump >/dev/null && { dmabuf_dump "$pid" > "$d/dmabuf_pid.txt" 2>&1; dmabuf_dump -a > "$d/dmabuf_all.txt" 2>&1; dmabuf_dump -b > "$d/dmabuf_buffers.txt" 2>&1; }
[ -r /sys/class/kgsl/kgsl/proc/$pid/gpumem_mapped ] && cat /sys/class/kgsl/kgsl/proc/$pid/* > "$d/kgsl_proc.txt" 2>/dev/null
cat /sys/kernel/debug/kgsl/proc/$pid/mem > "$d/kgsl_mem.txt" 2>/dev/null
ls /proc/$pid/fd -l 2>/dev/null | grep -c dmabuf > "$d/dmabuf_fd_count.txt"
echo "$HDR" > "$d/row.csv"; row "$pkg" >> "$d/row.csv"
echo "-> $d"; cat "$d/row.csv"
