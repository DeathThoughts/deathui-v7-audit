# Control Center — `dev.flexy.controlcenter`

| | |
|---|---|
| API | Legacy Xposed: `Entry`, `dev.codex.blurspring.BlurSpring`, `IosDolby` |
| Scope | `com.android.systemui` |
| Hook sites | 36 ([CSV](../hooks/dev.flexy.controlcenter.csv)) |
| Main targets | `SecQSPanelCompose`, `PanelTransitionAnimator`, `SecPanelSplitHelper`, `BackActionInteractor`, `ZenModeControllerImpl`/`ZenModesBackend`, `TakeScreenshotService`, `PhoneStatusBarView.onTouchEvent` |

## Graphics lifecycle

| Resource | Site | Release | Verdict |
|---|---|---|---|
| Backdrop capture → GPU blur (`Backdrop.gpuRender`: `HardwareRenderer` + `RenderNode` + `ImageReader`/`HardwareBuffer`) | panel open | every path closes the `HardwareBuffer`, `Image`, `ImageReader`, renderer and calls `discardDisplayList` (10 `RenderNode` sites / 7 `discardDisplayList`; the remainder are long-lived per-panel nodes) | OK |
| Wallpaper-derived bitmaps | 19 create / 27 recycle sites | recycled on replacement | OK |
| `BlurSpring` frame callback | `SecQpBlurController.getCalculatedFraction` | removed when the spring settles | OK |

## Findings

| # | Classification | Severity | Notes |
|---|---|---|---|
| CC-1 | Overlap (benign) | — | `BlurSpring` is byte-identical to Liquid Glass's copy. The owner is arbitrated with `System.getProperty("dev.codex.blurspring.owner")`, so only one instance runs. |
| CC-2 | Overlap | Low | `PhoneStatusBarView.onTouchEvent` is also hooked by One UI X (the status-bar pull gesture). Order-dependent if both consume the event. |

**Memory verdict: safe.** No launcher impact (SystemUI scope only).
