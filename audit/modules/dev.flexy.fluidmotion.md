# Fluid Motion — `dev.flexy.fluidmotion` (v0.1.0)

| | |
|---|---|
| API | Legacy Xposed, `dev.flexy.fluidmotion.Entry` |
| Scope | `com.sec.android.app.launcher`, `com.android.systemui` |
| min/target SDK | 35 / 36 |
| Hook sites | 13 |
| Classes | `AppUnlock`, `ShadeFlyIn` (SystemUI), `UnlockFlyIn` (launcher), `Refl`, `SafeHook`, `Settings`, `RemoteSettings` |

## Entry

```java
if (SYSTEMUI.equals(pkg) && SYSTEMUI.equals(proc) && !systemUiInstalled) { AppUnlock.install(cl); ShadeFlyIn.install(cl); }
if (LAUNCHER.equals(pkg) && LAUNCHER.equals(proc) && !launcherInstalled) { UnlockFlyIn.install(cl); }
```

## Hooks

- SystemUI `KeyguardSecLegacyUnlockAnimationControllerImpl.playAppUnlockAnimation` / `updateLeashAlpha` (`AppUnlock`). `ValueAnimator.setDuration` is intercepted while unlocking to stretch Samsung's own animators, which are recorded in `stock`.
- SystemUI split-shade / depth `onPanelExpansionChanged`, and `AndroidComposeView.dispatchDraw` (`ShadeFlyIn`).
- Launcher `CellLayout` and `InteractionJankMonitorWrapper.begin` (`UnlockFlyIn`).

## Resource lifecycle

| Resource | Where | Release | Verdict |
|---|---|---|---|
| 2 + N `RenderNode`s (`FluidMotionQs`, `FluidMotionQsRest`, per-piece) | `ShadeFlyIn` (SystemUI) | `discardDisplayList()` on finish (l.577, 792–796) | OK |
| `stock` `ArrayList<ValueAnimator>` (static) | `AppUnlock` l.39/108 | `endStock()` copies, clears and ends them (l.172–179) | OK, bounded per unlock |
| Choreographer loop | `UnlockFlyIn.doFrame` | stops when settled or on exception, `finish()` resets the matrix and alpha and clears `items` | OK |
| `OnPreDrawListener` | `ShadeFlyIn` l.1036 | removed at l.1041 | OK |

No bitmaps, no captures, no static View collections. **Memory verdict: safe.**

## Conflicts

- **i launcher embeds this module** (`dev.flexy.fluidmotion` package inside `com.glass.ios27tilt`; `Gate.u1()` always calls its `Entry`). Because the two copies run in separate class loaders, the `systemUiInstalled` / `launcherInstalled` guards **do not** deduplicate them, so every hook is installed twice. Keep one: either disable this module, or turn off i launcher's `uFly`/`uZoom`.
- `InteractionJankMonitorWrapper.begin` is also hooked by i launcher's copy.

## Android 17 compatibility

It relies on `KeyguardSecLegacyUnlockAnimationControllerImpl`. The "Legacy" name suggests Samsung may remove the class; all hooks go through `SafeHook`/`Refl` and fail softly.
