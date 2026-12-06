# Runtime validation: Termux + root, no ADB

Every finding in [`README.md`](README.md) comes from static analysis. These tests confirm or refute each one on the phone. All commands run in **Termux** with `su -c`. Scripts are in [`scripts/`](scripts/).

## 0. Setup

```sh
# In Termux (pkg install coreutils gawk if awk is missing)
mkdir -p /sdcard/memaudit && cp scripts/* /sdcard/memaudit/
S=/sdcard/memaudit
su -c "sh $S/snap.sh sanity"      # should print a CSV row with PSS/EGL/Views for One UI Home
```

Rules for every comparison:

- **Identical workload** (same script, same N, same apps in Recents, same wallpaper and home layout).
- Start each leg from a **freshly restarted launcher**: `su -c 'am force-stop com.sec.android.app.launcher; input keyevent KEYCODE_HOME'`, then wait 60 s.
- Keep the screen on and the device on the charger (a constant thermal state), with Wi-Fi as it normally is.
- **Cooldown** of at least 120 s after the workload before the "after" sample, then **two forced GCs**.
- Changing a module's state in Vector needs a **reboot** (Zygisk injection). Toggle, reboot, wait 3 min for boot to settle, then run.
- Report **retained** = `after_gc − baseline_gc` (a leak) and **transient** = `after_workload − after_gc` (churn).

`scripts/abrun.sh` does the full baseline → workload → cooldown → GC sequence and writes one CSV per leg.

## T1: is the bitmap population garbage or retained? (decisive, 2 minutes)

Run it when the launcher is in the bloated state (high EGL mtrack, many non-malloced bitmaps):

```sh
su -c "sh $S/forcegc.sh"
```

| Result | Meaning |
|---|---|
| `bmp_nonmalloc_kb` and `egl_mtrack_kb` drop by hundreds of MB, and `memavail_kb` rises | The bitmaps were **unreachable churn** waiting for GC: findings #1 (Recents fly snapshots) and #5 (Genie captures). The fix is explicit `recycle()` / no full-size snapshots, not a leak hunt. |
| Little change | The bitmaps are **reachable**. Take a heap dump (T3) and look at what keeps `android.graphics.Bitmap` instances alive (`RT.fNb`, `OneUiGenieTransitionHooks.SESSIONS`, `RT.fbMap`, or Samsung's own caches). |

## T2: i launcher Recents → Home fly (finding #1)

```sh
su -c "sh $S/abrun.sh ilauncher_on  recents 50"                 # i launcher enabled (lOn=true)
# disable i launcher in Vector -> reboot
su -c "sh $S/abrun.sh ilauncher_off recents 50"
# repeat with the swipe gesture instead of the HOME key:
su -c "MODE=swipe sh $S/abrun.sh ilauncher_on_swipe recents 50"
```

Open about 8 apps first so Recents has neighbours to snapshot. Expected if finding #1 is correct: with i launcher ON, `after_workload` shows roughly +50–100 MB `bmp_nonmalloc_kb` (6–10 cards × ≈ 9.6 MiB), which mostly disappears at `after_gc`. With i launcher OFF, little change. Also check while the workload runs:

```sh
su -c 'while :; do dumpsys meminfo com.sec.android.app.launcher | grep -E "nonmalloced|EGL mtrack"; sleep 2; done'
```

## T3: Genie sessions and heap dump (findings #2, #5)

Find the screen coordinates of an app icon on the first home page (Settings → Developer options → Pointer location), then:

```sh
su -c "ICON_X=180 ICON_Y=1650 sh $S/abrun.sh genie_on genie 50"
pid=$(su -c 'pidof com.sec.android.app.launcher')
su -c "am dumpheap $pid /data/local/tmp/launcher.hprof && cp /data/local/tmp/launcher.hprof /sdcard/memaudit/"
```

Open the `.hprof` on a PC (Android Studio Profiler → Load heap dump, or Eclipse MAT after `hprof-conv`). Count instances of:

- `io.orvex.oneui.xposed.hooks.OneUiGenieTransitionHooks$PlayerGenieSession` and `com.honeyspace.transition.anim.floating.PlayerImpl`. **A number that grows with N confirms #2**; 0–2 is normal.
- `android.graphics.Bitmap` with width ≈ 1080: list paths to GC roots (exclude weak references). A path through `com.glass.ios26tilt.RT.fNb` means a fly that was not cleaned up.
- `com.honeyspace.ui.common.iconview.FolderIconViewImpl`: more instances than you have folders on screen confirms #3 (see T4).

## T4: View growth and the `fbMap` folder decor (finding #3)

```sh
su -c "sh $S/abrun.sh rebuild_on rebuild 20"     # toggles night mode 20x -> workspace / folder icons re-inflate
```

Watch the `views` column. Expected if #3 holds: Views grows by about (folders × subtree size) per rebuild and **does not drop after GC**. In the heap dump, `FolderIconViewImpl` instances keep growing, retained via `com.glass.ios26tilt.RT.fbMap` → `WeakHashMap$Entry.value` (an `Object[]`) → `View.mParent`. Repeat with i launcher off (or with `lOn=false`) for the control leg. Changing the icon grid or icon pack also re-inflates icons and can be used instead of night mode.

## T5: one memory, counted several ways (DMA-BUF / KGSL)

Take a snapshot in the bloated state and again right after a launcher restart:

```sh
su -c "sh $S/snap.sh bloated"
su -c 'am force-stop com.sec.android.app.launcher'; sleep 60
su -c "sh $S/snap.sh fresh"
```

Compare the figures:

| Figure | Where |
|---|---|
| App view | `meminfo_d.txt`: EGL mtrack, GL mtrack, Bitmap (nonmalloced) |
| Kernel DMA-BUF owned by the launcher | `dmabuf_pid.txt` (total of the process's buffers), `dmabuf_fd_count.txt` |
| Total DMA-BUF / GPU | `proc_meminfo.txt`: `GpuTotal`, `KgslShmemUsage`; row column `dmabuf_total_kb` |
| SurfaceFlinger | `sf_full.txt`: "Total buffer memory"; `sf_layers.txt`: layer count |

The real saving is **Δ MemAvailable** and **Δ dmabuf_total_kb**, not the sum of the app rows. Expect `EGL mtrack ≈ Bitmap(nonmalloced) + HWUI layers`, because they overlap.

## T6: blur and HWUI layers (Live Blur, i launcher widget blur, iOS Notifications)

```sh
su -c "sh $S/abrun.sh blur_both   longpress 30"   # i launcher (lOn) + Live Blur both enabled
# disable Live Blur -> reboot
su -c "sh $S/abrun.sh blur_ilonly longpress 30"
su -c 'dumpsys gfxinfo com.sec.android.app.launcher | grep -iE "layer|cache|Total|janky"'
su -c 'dumpsys SurfaceFlinger | grep -iE "blur|Total buffer"'
```

A higher `gl_mtrack_kb` / `egl_mtrack_kb` baseline on the home page with both blur modules enabled supports finding #4. Use `longpress` to watch the iOS Notifications popup spike (it should return to baseline after the popup closes).

## T7: SystemUI (Liquid Glass captures, iOS Notifications, Control Center)

```sh
su -c "sh $S/memwatch.sh sysui 5 0 com.android.systemui" &
su -c "sh $S/workload.sh shade 50"
```

Expect `egl_mtrack_kb` to oscillate by about +20 MB while the shade is open (Liquid Glass captures in flight) and return when it is closed. Steady growth across 50 cycles would be a new finding. Frame timing for the same workload is covered in T8.

## T8: Perfetto (frame timing + memory pressure)

```sh
su -c "cat $S/perfetto_mem_frames.pbtx | perfetto --txt -c - -o /data/misc/perfetto-traces/mem.pftrace" &
sleep 5; su -c "sh $S/workload.sh recents 20"; su -c "sh $S/workload.sh shade 20"
# after the 120 s trace ends:
su -c 'cp /data/misc/perfetto-traces/mem.pftrace /sdcard/memaudit/'
```

Open it at ui.perfetto.dev. Check:

- **Frame timeline**: janky frames for `com.sec.android.app.launcher` during `recents` (snapshot recording on the UI thread) and for SystemUI during `shade` (`captureForShadeOpening` on the main thread).
- `gpu_mem_total` and `dma_heap_stat` counters stepping up on each Recents fly.
- `MemAvailable`, PSI memory, kswapd and direct-reclaim slices, and LMK kills during the run.

## T9: stock baseline without Xposed

1. In Vector, remove `com.sec.android.app.launcher` from **every** module's scope (or disable all modules), then reboot.
2. Run the same legs: `abrun.sh stock recents 50`, `abrun.sh stock genie 50`, `abrun.sh stock rebuild 20`.
3. Then enable modules one at a time (bisection order: i launcher → Live Blur → OneGlass → Square Widgets → iOS Notifications → One UI X), rebooting each time, and repeat.

Compare `views`, `bmp_nonmalloc_*` and `egl_mtrack_kb` at `after_gc`. The stock numbers are the floor; any module that raises `after_gc` above it is retaining memory.

## Result table to fill in

| Leg | baseline_gc EGL / bitmaps / Views | after_workload | after_gc | retained | transient |
|---|---|---|---|---|---|
| stock recents 50 | | | | | |
| i launcher recents 50 | | | | | |
| i launcher genie 50 | | | | | |
| i launcher rebuild 20 | | | | | |
| i launcher + Live Blur, longpress 30 | | | | | |
| i launcher only, longpress 30 | | | | | |
