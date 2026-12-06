# OneGlass — `com.monotonnoe.oneglass` (v8.93)

| | |
|---|---|
| API | Legacy Xposed, `com.monotonnoe.oneglass.engine.Entry` |
| Scope | `com.sec.android.app.launcher`, `com.android.systemui`, `com.samsung.android.biometrics.app.setting` |
| min/target SDK | 31 / 36 |
| Hook sites | 72 |
| Code | 132 classes (≈ 30 k lines); about 40% is the settings UI (`SettingsActivity`, `Intro`, `Rows`, `Page`), which never runs inside hooked processes |

## Features and hooks (launcher)

Home icon glass (`IconBlur`, `GlassIconDrawable`, `CellGlass`), dock (`DockLayout`), folders (`FolderPreview`: `drawSingleChildIcon`, `createChildIconBitmap`; `FolderIconViewImpl`/`FolderIconSupplier`), widget corners, pager scroll (`computeScroll`), `WallpaperManager.setWallpaperOffsets`, `WallpaperAnimator`, `semGetBadgedIconForIconTray`, `View.setBackgroundDrawable`, **global `ViewGroup.dispatchDraw`** (`CellGlass` l.194/199), `TextView` constructor and methods. SystemUI: lock-screen glass, notifications, bottom buttons (`LockGlass`, `LockNotifications`, `LockBottom`, `LockButtons`, `LockCard`).

## Graphics resource inventory

| Resource | Site | Size | Bound / release | Verdict |
|---|---|---|---|---|
| Wallpaper copy (`LiquidGlass.wallpaper`, static) | `lambda$load$3` → `wallpaperBitmap()` (`getDrawable` / `getWallpaperFile` / reflective `getBitmap`) → `downscale()` → `forgetLoadedWallpaper()` | `screen × 0.5` (`IOS_LIFT_OF_VEIL`) ≈ 540×1170 ARGB software ≈ 2.4 MiB | 1 slot, replaced on wallpaper change; Samsung's cached full-res wallpaper is released with `forgetLoadedWallpaper()` | OK |
| `PREPARED` blurred/saturated copies | `prepare()` → `bitmap.copy(HARDWARE)` | ≤ wallpaper size / blur divisor | `LinkedHashMap` **LRU 10** (`removeEldestEntry size()>10`), cleared in `clearEffects()` | OK (bounded, ≤ about 24 MiB) |
| `LENSES` (RuntimeShader + content) | `LiquidGlass` | per lens | **LRU 32** | OK |
| `CONTENT_SHADERS`, `LUMS` | | | weak-keyed by bitmap / pruned with `PREPARED` | OK |
| `RenderNode`s (`BlurIconsGlass`, `BlurIconsPage`, `BlurIconsEdge`, `BlurIconsLockCard`, `BlurIconsControlGlass`, `BlurIconsClockDigit`) | per drawable/page object | view size | live with their owner, `discardDisplayList` where reused | OK |
| `GlassIconDrawable.rendered` | `draw()` → `render(w,h)` cached per drawable; temp canvas-sized bitmaps inside `render()` are recycled | icon size | cached per drawable | OK. (Looked like a per-draw full-canvas allocation, but `canvas` here is the icon-sized cache bitmap.) |
| `HomePreview` 720×`MAX_SIDE` bitmap | settings preview only | — | settings process | n/a |

## Findings

| # | Classification | Severity | Evidence |
|---|---|---|---|
| OG-1 | Bounded cache | Low | `PREPARED` LRU 10 hardware bitmaps + 1 software wallpaper ≈ ≤ 25 MiB constant in One UI Home. Matches the 2.4 MiB-class objects in the attached `launcher.txt` (46 non-malloced bitmaps averaging 2.74 MiB). |
| OG-2 | CPU | Low–Medium | Global `ViewGroup.dispatchDraw` hook runs for every ViewGroup draw in both launcher and SystemUI. Fix: hook only the Samsung cell/page classes. |
| OG-3 | Compatibility | Low | Uses reflective `WallpaperManager.getBitmap` and `getWallpaperFile` (needs `READ_WALLPAPER_INTERNAL` semantics inside the launcher; falls back gracefully). |
| OG-4 | Listener | Low | `WallpaperManager.addOnColorsChangedListener` (`LiquidGlass` l.500, `LockGlass` l.246) registered once per process; no removal, but process-scoped. |

No unbounded retention found. **Memory verdict: safe** (small constant overhead).

## Conflicts

It shares `FolderIconSupplier`/`FolderIconViewImpl` targets with i launcher (`FdUp` → `updateIcon`; `fbApply` decor) and `WallpaperAnimator` with i launcher. These are different methods, and they combine visually rather than overriding each other. Both draw glass on folder icons, so expect stacked effects (visual, not memory).
