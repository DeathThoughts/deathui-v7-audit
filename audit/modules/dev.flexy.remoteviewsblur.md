# RemoteViews Blur — `dev.flexy.remoteviewsblur`

| | |
|---|---|
| API | Legacy Xposed |
| Scope | `com.android.systemui` |
| Hook sites | 9: `NotificationBackgroundView` (4) |
| Code | `CustomRowBlur`, `Refl`, `TestReceiver` (debug: posts test notifications only when triggered by its own broadcast) |

Applies Samsung blur to notification rows that use custom `RemoteViews`. State: `FLIPPED = synchronizedMap(WeakHashMap<Object, Boolean>)`, with Boolean values, so no retention. No bitmaps, captures or animators.

| # | Classification | Severity | Notes |
|---|---|---|---|
| RV-1 | Overlap | Low | `NotificationBackgroundView` is also modified by iOS Notifications and Liquid Glass (radius/blur). It combines visually; there is no memory interaction. |

**Memory verdict: safe.**
