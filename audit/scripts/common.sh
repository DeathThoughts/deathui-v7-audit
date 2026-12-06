#!/system/bin/sh
# Shared helpers. Sourced by the other scripts. POSIX sh (works under Magisk/KernelSU su).
# Make Termux tools (awk, grep, date) visible when running under `su -c`.
[ -d /data/data/com.termux/files/usr/bin ] && PATH="$PATH:/data/data/com.termux/files/usr/bin"
export PATH
OUT=${OUT:-/sdcard/memaudit}
mkdir -p "$OUT"
LAUNCHER=${LAUNCHER:-com.sec.android.app.launcher}
SYSUI=com.android.systemui

need_root() { [ "$(id -u)" = 0 ] || { echo "run with: su -c 'sh $0 ...'"; exit 1; }; }
pidof_pkg() { pidof "$1" 2>/dev/null | awk '{print $1}'; }
ts() { date +%Y%m%d_%H%M%S; }

# One CSV row of key figures for a package: PSS, Graphics, EGL, GL, Views, bitmaps, system memory
row() {
  pkg=$1; pid=$(pidof_pkg "$pkg")
  [ -z "$pid" ] && { echo "$(date +%s),$pkg,NA"; return; }
  dumpsys meminfo "$pid" > "$OUT/.mi.$$" 2>/dev/null
  awk -v now="$(date +%s)" -v pkg="$pkg" -v pid="$pid" '
    /EGL mtrack/      {egl=$3}
    /GL mtrack/ && !/EGL/ {gl=$3}
    /Graphics:/       {gfx=$2}
    /TOTAL PSS:/      {pss=$3; swp=$NF}
    /^ *Views:/       {views=$2; vri=$4}
    /Bitmap \(nonmalloced\)/ {nmc=$3; nms=$4}
    /Bitmap \(malloced\)/    {mc=$3; ms=$4}
    END {printf "%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s", now,pkg,pid,pss,swp,gfx,egl,gl,views,vri,nmc,nms,mc,ms}' "$OUT/.mi.$$"
  rm -f "$OUT/.mi.$$"
  avail=$(awk '/MemAvailable/{print $2}' /proc/meminfo)
  gpu=$(awk '/GpuTotal/{print $2}' /proc/meminfo)
  kgsl=$(awk '/KgslShmemUsage/{print $2}' /proc/meminfo)
  dmab=$( [ -r /sys/kernel/dmabuf/buffers ] && cat /sys/kernel/dmabuf/buffers/*/size 2>/dev/null | awk '{s+=$1} END{printf "%d", s/1024}' )
  echo ",$avail,$gpu,$kgsl,${dmab:-NA}"
}
HDR="epoch,pkg,pid,pss_kb,swap_pss_kb,graphics_kb,egl_mtrack_kb,gl_mtrack_kb,views,viewroots,bmp_nonmalloc_n,bmp_nonmalloc_kb,bmp_malloc_n,bmp_malloc_kb,memavail_kb,gputotal_kb,kgsl_shmem_kb,dmabuf_total_kb"

force_gc() { kill -10 "$1" 2>/dev/null; sleep "${2:-8}"; }   # ART: SIGUSR1 = force GC
