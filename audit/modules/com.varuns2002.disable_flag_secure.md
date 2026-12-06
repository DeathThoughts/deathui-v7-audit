# Disable FLAG_SECURE — `com.varuns2002.disable_flag_secure`

| | |
|---|---|
| API | Legacy Xposed, `xposedminversion 53`, targetSdk 30 |
| Scope | `android` (system_server; also hooks `Window`/`WindowManagerGlobal`/`SurfaceView` in apps where it is loaded) |
| Hook sites | 7: `WindowManagerGlobal.addView`/`updateViewLayout` (strip `FLAG_SECURE`), `Window.setFlags`, `SurfaceView.setSecure`, `WindowState.isSecureLocked`, `WindowManagerService` |

No allocation and no state. **Memory verdict: safe.**

Cross-module effect (not memory): every capturing module (i launcher Genie, Liquid Glass, Control Center, Dynamic Island) then captures secure windows: banking apps, DRM video, password fields. Capture results otherwise marked `containsSecureLayers` become ordinary captures. Keep this module **off** unless it is actively needed.

Overlaps: `WindowManagerGlobal.addView` with OneGlass (OneGlass only reads the layout params), and `WindowState.isSecureLocked` with One UI X (same forced result).
