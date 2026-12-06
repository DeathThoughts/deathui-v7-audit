# One UI Live Blur — `dev.codex.oneuiliveblur` (v1.4.7)

| | |
|---|---|
| API | Legacy Xposed, `assets/xposed_init` → `dev.codex.oneuiliveblur.LiveBlurModule` |
| Scope | `com.sec.android.app.launcher`, `com.android.systemui`, `com.samsung.android.app.aodservice` |
| min/target SDK | 31 / 35 |
| Hook sites | 33 ([`../hooks/dev.codex.oneuiliveblur.csv`](../hooks/dev.codex.oneuiliveblur.csv)) |
| Code size | one class, 1,604 lines; no native code |

## Behaviour

**Launcher**
- `hookFavoritesReference`: `HotseatBackgroundView` methods taking `SemBlurInfo` record the dock's blur radius and corner radius.
- `hookCapturedBackgroundUpdates`: `BlurBackgroundView.updateBackground` is **replaced** (`setResult(null)`); `updateImageBitmap` is post-hooked to `clearCapturedDrawable` (`ImageView.setImageDrawable(null)`) and `applyLiveBlur`.
- `hookExternalBlurClears`: `View.semSetBlurInfo` is hooked globally (after); when a marked view's blur is cleared to `null`, the blur is re-applied on the next `post`.
- `hookContainers`: constructor / `onAttachedToWindow` / `updateWidgetSize` of `WidgetHostViewContainer`, `CustomWidgetViewContainer`, `LargeFolderContainer`, and the `FolderIconContainer` methods. Each marks the background views and applies `SemBlurInfoWrapper.setSemBlurInfo(view, 0, radius, …, corner, …)`, falling back to `SemBlurInfo.Builder(0)`.

**SystemUI / AOD**
- Clock blur: `AbsClockView`, `ClockBlurController`, the obfuscated `aod.lp0/mp0/dx0/r60`.
- A global hook on `ClassLoader.loadClass` (after) to catch the clock plugin classes. **It is never unhooked.**

## Resource lifecycle

- Per-view state is stored with `XposedHelpers.setAdditionalInstanceField`, which uses a weak-keyed map inside XposedHelpers. It dies with the view. OK.
- `trackedViews = Collections.newSetFromMap(new WeakHashMap())`: values are `Boolean`. OK.
- `blurSignature()` (radius, width, height, corner, shape) prevents re-applying an identical blur: a good pattern.
- `addOnLayoutChangeListener` is added once per view (guarded by `MARKED_VIEW`). It is not removed, but it lives on the view itself, so it is not a leak.
- **Effect on bitmaps:** it replaces Samsung's *captured* blur (a pre-blurred wallpaper crop bitmap shown in an `ImageView`) with real-time `SemBlurInfo` blur, and actively nulls the captured drawable. This reduces non-malloced bitmap memory; it moves cost to GPU blur (RenderThread / SurfaceFlinger, which appears as EGL/GL mtrack, not as Bitmaps).

## Findings

| # | Classification | Severity | Notes |
|---|---|---|---|
| LB-1 | Conflict (duplicate feature) | Medium | i launcher (`RT.WgU/WgI/WgL/WgS/wgBlur`) implements the same live blur on the same classes. Both short-circuit `updateBackground`. Use only one. |
| LB-2 | CPU | Low | `ClassLoader.loadClass` hooked for the process lifetime in SystemUI/AOD. Fix: keep the `Unhook` handle and unhook once `AbsClockView`, `ClockBlurController` and `aod.lp0` are hooked. |
| LB-3 | Hypothesis | Low | Real-time blur on N widgets/folders costs one Samsung blur pass each per frame while visible. Measure with T6 (GL mtrack + `dumpsys SurfaceFlinger` blur layer count, with and without the module). |

No retention defects found. **Memory verdict: safe** (likely net-positive versus Samsung's captured-bitmap blur).

## Android 17 / One UI 9

It depends on `com.honeyspace.sdk.SemBlurInfoWrapper.INSTANCE.setSemBlurInfo(10 args)` (signature-sensitive; falls back to `SemBlurInfo.Builder`) and on obfuscated AOD class names `aod.lp0/mp0/dx0/r60`, which **will change** across AOD service updates. When they change, the clock hooks silently do nothing.
