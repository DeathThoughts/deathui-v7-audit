# Cross-module conflict matrix

The matrix is generated from the static hook inventories ([`hooks/_all_modules.csv`](hooks/_all_modules.csv)); the machine-readable list is [`conflict-matrix.csv`](conflict-matrix.csv). Every overlap was then judged by hand. **Two modules hooking the same method is not a conflict by itself.** The classes used below:

- **REAL**: both hooks run in the same process on the same objects and change the same state, or both replace the method, so the result depends on load order and work is duplicated.
- **DUP**: the same feature is implemented twice. It wastes CPU, and blur/bitmap work may be repeated.
- **BENIGN**: different methods or different state, or explicitly arbitrated, or both force the same result.
- **STATIC-ONLY**: one side is unreachable code, or targets a process the other module does not touch.

## Method-level overlaps (One UI Home and SystemUI)

| Target | Modules | Process | Class | Why |
|---|---|---|---|---|
| `BlurBackgroundView.updateBackground` / `updateImageBitmap`, `BlurScrollBackgroundView.*`, `WidgetHostViewContainer` / `CustomWidgetViewContainer` / `LargeFolderContainer` (`onAttachedToWindow`, `updateWidgetSize`) | **i launcher** (`RT.WgU/WgI/WgL/WgS`), **One UI Live Blur** | launcher | **REAL + DUP** | Both replace `updateBackground` with `setResult(null)` and each applies its own `SemBlurInfo` to the same background views (radius 150 vs the dock radius). i launcher re-applies on every attach, twice. Keep **one**. Liquid Glass's copy is STATIC-ONLY (dead code). |
| `KeyguardSecLegacyUnlockAnimationControllerImpl.playAppUnlockAnimation` / `updateLeashAlpha`, `InteractionJankMonitorWrapper.begin` | **i launcher** (embedded Fluid Motion, always on), **Fluid Motion** | SystemUI + launcher | **REAL + DUP** | Two copies in two class loaders, so the "already installed" guards don't see each other. Two `UnlockFlyIn` Choreographer loops write `setAnimationMatrix`/alpha on the same home views. Keep one. |
| `FolderIconSupplier` / `FolderIconViewImpl` | i launcher (`FdUp`, `fbApply` decor + blur), OneGlass (folder glass) | launcher | BENIGN (visual stacking) | Different methods; both decorate folder icons, so the glass and blur layers stack. i launcher's `fbMap` leak exists whether or not OneGlass is present. |
| `WallpaperAnimator` | i launcher, OneGlass | launcher | BENIGN | i launcher changes zoom/curves; OneGlass reads offsets to place its glass. |
| `RecentsActivity.onResume`, `CloseAllButton`, `DeepShortcutIconSupplier` | i launcher, One UI X | launcher | BENIGN | Different side effects (i launcher: fly state; One UI X: layout/feature options). |
| `ViewGroup.dispatchDraw` (global) | OneGlass (launcher + SystemUI), Dressroom (SystemUI/AOD), One UI X | several | BENIGN, CPU | Three global draw hooks stack in SystemUI. Each adds Xposed dispatch to every ViewGroup draw. |
| `View.layout` (global) | Square Widgets | launcher | — | Only module; a CPU note. |
| `View.semSetBlurInfo` | Live Blur (launcher/SystemUI), Dynamic Island (SystemUI) | | BENIGN | Live Blur acts only on views it marked; Dynamic Island only on the island. |
| `ClassLoader.loadClass` (global) | Live Blur (SystemUI/AOD), Dressroom (AOD/SystemUI) | SystemUI, AOD | BENIGN, CPU | Two permanent class-load hooks. Liquid Glass's entry is STATIC-ONLY. |
| `NotificationBackgroundView.setRadius` | iOS Notifications, Liquid Glass (+ RemoteViews Blur on other methods) | SystemUI | REAL (visual only) | Both rewrite the radius; the last writer wins. No memory effect. |
| `QSColorCurve.setFraction` | iOS Notifications, Liquid Glass | SystemUI | REAL (visual only) | Same as above. |
| `SecQpBlurController.getCalculatedFraction` (`BlurSpring`) | Liquid Glass, Control Center | SystemUI | BENIGN | Identical code, arbitrated by the `dev.codex.blurspring.owner` system property. |
| `PhoneStatusBarView.onTouchEvent` | Control Center, One UI X | SystemUI | REAL (input) | Both can consume the pull-down gesture. Check that the Control Center gesture still works with One UI X's status-bar options. |
| `ExpandableNotificationRow.isExpanded` | OneGlass, One UI X | SystemUI | BENIGN | Read-only for OneGlass. |
| `NotificationShadeWindowView.onAttachedToWindow` | Dressroom, Fullscreen Player | SystemUI | BENIGN | Independent views attached. |
| `WindowManagerGlobal.addView` / `updateViewLayout` | Disable FLAG_SECURE, OneGlass | all apps | BENIGN | Disable FLAG_SECURE clears a flag; OneGlass observes the layout params. |
| `WindowState.isSecureLocked` | Disable FLAG_SECURE, One UI X | system_server | BENIGN | Same forced result. |
| `SemCscFeature.getString`, Settings classes | One UI Settings Hook, One UI X | Settings | BENIGN | Different keys. |

## Capture-pipeline interactions (not hook overlaps, but real interactions)

| Producers | Effect |
|---|---|
| Liquid Glass (60 Hz full-display while the shade is open) + Control Center backdrop + Dynamic Island (10 Hz cropped) + i launcher Genie (per app open) | Each capture is a SurfaceFlinger composition into a new gralloc buffer. Their memory is short-lived, but at the same time they compete with SurfaceFlinger and GPU time. Pulling the shade down with Liquid Glass and Control Center both active causes **two** capture pipelines. |
| **Disable FLAG_SECURE** + any capturing module | Secure windows are no longer excluded from any capture. A privacy issue, not a memory one. |

## Module × module summary (only pairs that matter)

|  | Live Blur | Fluid Motion | OneGlass | Liquid Glass | Square W. | iOS Notif. | Control C. | One UI X |
|---|---|---|---|---|---|---|---|---|
| **i launcher** | **REAL/DUP** (widget/folder blur) | **REAL/DUP** (unlock fly-in) | benign (folder stack) | — (different processes for the launcher part) | — | benign | — | benign |
| **Live Blur** |  | — | — | static-only | — | — | — | — |
| **Liquid Glass** |  |  | — |  | — | visual (radius/QS curve) | benign (`BlurSpring`) + 2 capture pipelines | — |
| **OneGlass** |  |  |  | — | — | — | — | CPU (`dispatchDraw`) |
| **Control Center** |  |  |  |  |  |  |  | input (status-bar touch) |
