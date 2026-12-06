# Dynamic Island — `dev.android.dynamicisland`

| | |
|---|---|
| API | Legacy Xposed |
| Scope | `com.android.systemui` |
| Hook sites | 77 ([CSV](../hooks/dev.android.dynamicisland.csv)) |
| Main targets | `ActivatableNotificationView`, `EdgeLightingSuppressor`/`EdgeLightingService`, `KeyguardUpdateMonitor`, `BiometricUnlockController`, `SamsungHomeStatusBarInteractor`, Now Bar intents, `View.semSetBlurInfo` |

## Graphics lifecycle

| Resource | Site | Size / rate | Release | Verdict |
|---|---|---|---|---|
| Material backdrop capture (`island/window/MaterialCapture` → `DisplayCaptureApi`) | `captureDisplay`, **cropped to the island bounds** | island-sized; `PERIOD_MS = 100` (10 Hz) while expanded, `PREWARM_PERIOD_MS = 3000` (about 0.3 Hz) while compact | hardware bitmap → `getPixels` into a reused `int[]` → `bitmap.recycle()` immediately (l.296); unchanged frames skipped (`Arrays.equals(lastPixels, …)`); `stop()` removes the tick | OK. Well-engineered |
| `IslandView` Choreographer loop | per frame while animating | — | `removeFrameCallback` (3 sites) | OK |
| SurfaceControl (2 create / 15 release / 1 `Transaction.apply`) | island window layer | small | released | OK |

## Findings

| # | Classification | Severity | Notes |
|---|---|---|---|
| DI-1 | Static collection | Low | `ContentMeasureHooks.HOOKS` is a static strong list of `Unhook` handles. It is bounded by the number of hooked classes. Not a leak. |
| DI-2 | CPU | Low | A continuous 0.3 Hz capture while compact keeps SurfaceFlinger doing small screenshot passes. Negligible memory cost. |
| DI-3 | Overlap | Low | `View.semSetBlurInfo` is also hooked by Live Blur (different processes for the relevant views; Live Blur's hook only acts on its own marked views). |

**Memory verdict: safe.**
