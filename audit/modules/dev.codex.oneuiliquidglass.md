# One UI Liquid Glass — `dev.codex.oneuiliquidglass` (v2.8.0-livebackground)

| | |
|---|---|
| API | Legacy Xposed. `xposed_init` lists `dev.codex.oneuiliveblur.LiquidGlassModule` **and** `dev.codex.blurspring.BlurSpring` |
| Scope | `com.android.systemui` only |
| min/target SDK | 31 / 35 |
| Hook sites | 78 (≈ 33 of these are in an unreachable copy of `LiveBlurModule`, see below) |
| Native | `lib/arm64-v8a/liboneui_liquid_glass.so` (113 KB). **Never loaded or called** |

## Entry

`LiquidGlassModule.handleLoadPackage` → `SystemUiLiquidGlass.install(cl)` only. The APK also contains a full copy of `dev.codex.oneuiliveblur.LiveBlurModule`, but **no code path reaches it**: no smali file outside `LiveBlurModule*` references `Ldev/codex/oneuiliveblur/LiveBlurModule;`, and it is not in `xposed_init`. The static overlaps with One UI Live Blur in the hook CSV are therefore **false positives**.

Native library: `NativeGlassBridge` declares `nativeCreate/nativeRender/nativeDestroy` and `System.loadLibrary("oneui_liquid_glass")`. No smali references `NativeGlassBridge;->`. The library is dead code (EGL context + `eglCreateImageKHR`/`eglDestroyImageKHR`, `AHardwareBuffer_acquire/release` are all present but unused).

## Hooks (SystemUI)

Notification rows (`ExpandableNotificationRow`, `NotificationContentView`, `ActivatableNotificationView`, `NotificationBackgroundView.setRadius`), QS panel (`SecQSPanelComposeRoot`, `SecQSNewBlurView`, `SecPanelWindowBlurBinder`, `SecCapturedBlurContainerBinder`, `SpannableGridScopeImpl`, `QuickTileKt.QuickTile`, `SysuiTestTagKt.sysuiResTag`, `BorderKt`), shade expansion (`NotificationPanelViewController.startExpandMotion/expand/setExpandedHeightInternal`), `QSColorCurve.setFraction`, `getSemBlurInfoBuilder`, plus `BlurSpring` → `SecQpBlurController.getCalculatedFraction`.

## Resource lifecycle

| Resource | Site | Size | Cadence / release | Verdict |
|---|---|---|---|---|
| Display capture (`BackdropCapture.bitmap`, static) | `captureFrame()` → `ScreenCaptureInternal.captureDisplay(..., frameScale 0.5)` → `asBitmap()` (hardware) | 540×1170×4 ≈ 2.41 MiB | **every 16 ms** while the shade is visible (`REFRESH_MS = 16`, re-armed through `MAIN.postDelayed(new LiveTick(), 16)`). The old bitmap is recycled 160 ms later, so ≤ about 10 in flight ≈ 24 MiB transient. 1 slot persists after the shade closes. | Bounded; **high GPU/SF/CPU load** |
| Synchronous capture | `captureForShadeOpening()`, called from `SystemUiLiquidGlass` l.977, `QsGlassController` l.38, `GlassEngine` l.150 on the **main thread** | 2.41 MiB | one per shade-open | **Jank risk** (a SurfaceFlinger round-trip on the UI thread) |
| `HandlerThread("OneUI-LiquidGlass-Capture")` | created once | — | process lifetime | OK |
| `ShapeRenderer` RenderNode + RuntimeShader per glass shape (`NativeGlassTextureView`, up to 40 renderers) | `release()` → `discardDisplayList()` | view size | released with the view | OK |
| `STATES`/`DIAGNOSTIC`/`INLINE_STATES`/`VIEWS` | `WeakHashMap<View,…>` | — | weak | OK |

## Findings

| # | Classification | Severity | Notes |
|---|---|---|---|
| LG-1 | Frame pacing / GPU | **High** (jank), Medium (memory) | 60 Hz full-display capture while the shade is open: each capture is a SurfaceFlinger composition pass plus a DMA-BUF allocation. Fix: capture only while the shade moves, otherwise ≤ 4 Hz; reuse a buffer. |
| LG-2 | UI-thread blocking | Medium | `captureForShadeOpening()` runs `captureFrame()` (synchronous listener) on the main thread. Fix: move it to the capture thread and show the previous frame. |
| LG-3 | Dead code | Low | Unused native library (113 KB mapped only if loaded; it is not loaded, so 0 runtime cost) and the `LiveBlurModule` copy. No runtime cost; APK size is not evidence of memory use. |
| LG-4 | Privacy interaction | — | With Disable-FLAG_SECURE active, captures include secure windows (the module passes `EXCLUDED_LAYERS` for system bars only). |

**Memory verdict for One UI Home: no impact** (SystemUI-only scope). Highest frame-time cost in the set.

## Conflicts

`BlurSpring` is identical (`diff` = 0) to Control Center's copy. It arbitrates through `System.getProperty("dev.codex.blurspring.owner")`, so only the first loaded instance acts. This overlap does **not** conflict. Real overlaps: `NotificationBackgroundView.setRadius` and `QSColorCurve.setFraction` with iOS Notifications (both adjust the same values; the last writer wins).
