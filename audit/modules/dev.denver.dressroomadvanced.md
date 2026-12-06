# Dressroom Advanced — `dev.denver.dressroomadvanced`

| | |
|---|---|
| API | libxposed API 102 |
| Scope | `com.samsung.android.app.dressroom`, `com.android.systemui`, `com.samsung.android.app.aodservice`, `com.samsung.android.app.clockpack`, `com.samsung.android.wallpaper.live`. **Not the launcher.** |
| Hook sites | 227 ([CSV](../hooks/dev.denver.dressroomadvanced.csv)) |
| Main targets | lock-screen editor (`WidgetData`, `LockProfileV3`, `ClockFontData`), clocks (`ClockNonePaddingTextView`, `ClockBlurController`, `BackgroundBlurDrawable`), Now Bar / media (`FaceWidgetMusicPage`, `MediaMaskingFrameLayout`, `ChargerNowBarView`), global `ViewGroup.dispatchDraw` |

## Graphics lifecycle

| Resource | Site | Release | Verdict |
|---|---|---|---|
| Depth-effect subject mask (`DepthEffects.cachedMask`, static) | decoded from PNG bytes / segmentation | 1 slot, replaced | Bounded (one wallpaper-sized ALPHA_8/ARGB mask) |
| `DepthEffects.entries` `WeakHashMap<View, Entry>` | `Entry` holds a mask, path and PNG bytes, no view | `entries.remove` / `resetEditor` | OK |
| `DepthEffects.editorRoots` `WeakHashMap<View, OnGlobalLayoutListener>` | the listener lambda captures the key view (value→key) | **cleared** in `resetEditor` (removes each listener, then `clear()`) | OK as long as the editor resets; otherwise one editor root per editor session |
| `LiveSubject`, `MaskAlpha`, `InstalledWallpaperMask` | segmentation / wallpaper crop sampling | created and recycled in pairs (5/4, 2/3, 2/3) | OK |
| 52 `Transaction.apply` sites, 8 `RenderEffect` creations | clock depth/blur layering | — | per-state, not per-frame |

## Findings

| # | Classification | Severity | Notes |
|---|---|---|---|
| DR-1 | Weak-map pattern | Low | `editorRoots` defeats the weak key until `resetEditor`. Bounded by editor sessions; editor-only. |
| DR-2 | CPU | Low | Global `ViewGroup.dispatchDraw` hook in SystemUI/AOD (also hooked by OneGlass and One UI X). |

**Memory verdict: safe for One UI Home** (not in scope); low risk for SystemUI.
