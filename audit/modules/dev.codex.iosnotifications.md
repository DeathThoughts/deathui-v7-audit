# iOS Notifications — `dev.codex.iosnotifications`

| | |
|---|---|
| API | Legacy Xposed |
| Scope | `com.android.systemui`, `com.sec.android.app.launcher` |
| Hook sites | 42 ([CSV](../hooks/dev.codex.iosnotifications.csv)) |
| Main targets | SystemUI `NotificationStackScrollLayout` (10), `NotificationSwipeHelper`, `SecQpBlurController`, `NotificationBackgroundView.setRadius`, keyguard; launcher `QuickOptionPopup` / `QuickOptionUtilImpl` (`HomeHooks`) |

## Graphics lifecycle

| Resource | Site | Release | Verdict |
|---|---|---|---|
| `RenderEffect.createChainEffect(blur, colour)` per child of the home container, **rebuilt every frame** while the quick-option (long-press) popup animates | `HomeHooks` frame callback | `setRenderEffect(null)` on dismiss; the frame callback is removed | Churn only. Each `RenderEffect` with blur forces an HWUI offscreen layer per child for the duration of the popup |
| `window.setBackgroundBlurRadius` | popup window | window destroyed with the popup | OK |
| Overlay "ghost" of the long-pressed icon | root overlay | removed on dismiss (`OnPreDrawListener` added and removed as a pair) | OK |
| SystemUI notification radius / blur fraction | `NotificationBackgroundView.setRadius`, `SecQpBlurController` | value overrides only | OK |

WeakHashMaps (24 sites) hold primitive or animator state keyed by views. No value→key chain found.

## Findings

| # | Classification | Severity | Notes |
|---|---|---|---|
| IN-1 | Indirect framework allocation (churn) | Low–Medium | Per-frame `RenderEffect` recreation on N home children during the popup. This creates N temporary HWUI layers (each up to the child's size; a full-page CellLayout is about 9 MiB). They are freed when the effect is removed. It shows up as an EGL mtrack spike during the popup, not as growth. Fix: create the effect once per radius bucket, or animate a single parent `RenderEffect`. |
| IN-2 | Overlap | Low | `NotificationBackgroundView.setRadius` and `QSColorCurve.setFraction` are also hooked by Liquid Glass. The last writer wins (visual only). |

**Memory verdict: safe** (transient only). Validate with T6: EGL mtrack before, during and after 20 long-presses.
