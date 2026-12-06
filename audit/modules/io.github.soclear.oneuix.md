# One UI X — `io.github.soclear.oneuix`

| | |
|---|---|
| API | libxposed API 102 (R8-obfuscated, `defpackage.*`) + DexKit (`libdexkit.so`) for method discovery |
| Scope | `android` (system_server) and many apps, **including `com.sec.android.app.launcher`**, SystemUI, Settings, Gallery, Galaxy Store, … |
| Hook sites | 224 ([CSV](../hooks/io.github.soclear.oneuix.csv)) |
| Main targets | `SemCscFeature` (feature flags), `BatteryMeterView`, `RecentsActivity`, `RecyclerView$LayoutManager`, `AlbumHelper`, Galaxy Store ad inventory, `WindowState.isSecureLocked`, `SurfaceControl$CaptureArgs` / `ScreenshotHardwareBuffer`, `PhoneStatusBarView.onTouchEvent`, global `ViewGroup.dispatchDraw` |

## Resource lifecycle

- DexKit: every `DexKitBridge` is closed after use (`use`/`close` in a `finally`), so the native dex index is freed.
- Captures (10 sites): screenshot-related hooks change capture **arguments** (for example, allowing secure layers). They do not keep the buffers.
- 23 `recycle` sites against 4 bitmap creations; RenderNodes are discarded (2/2); frame callbacks are paired (4/3, the remaining one is a one-shot).
- Static collections (89) are mostly R8-generated lookup tables and per-class reflection caches.

## Findings

| # | Classification | Severity | Notes |
|---|---|---|---|
| UX-1 | Overlap | Low | `RecentsActivity.onResume` and `BatteryMeterView` are also hooked by i launcher; `PhoneStatusBarView.onTouchEvent` by Control Center; `WindowState.isSecureLocked` by Disable FLAG_SECURE (both force the same result, so the duplicate is harmless). |
| UX-2 | CPU | Low | Global `ViewGroup.dispatchDraw` hook. Check which feature enables it and turn that feature off in the launcher if it is unused. |

**Memory verdict: safe** (no retention found). It does load DexKit native code into each scoped process at start-up (a one-off cost of a few MB per process, released after `close`).
