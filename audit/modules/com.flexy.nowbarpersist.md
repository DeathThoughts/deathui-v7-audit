# Now Bar Persist — `com.flexy.nowbarpersist`

| | |
|---|---|
| API | libxposed API 101 (`java_init.list` → `NowBarPersistModule`) |
| Scope | `com.android.systemui` |
| Hook sites | 7 (`hook(method).setPriority(MAX/MIN).intercept(...)`) |
| Targets | `KeyguardSecUpdateMonitorImpl`, `NowBarCardViewModel` and its keyguard callback, `PluginFaceWidgetManager` (plugin class-loader discovery), `FingerprintManager`, obfuscated `aod.lb2` (card reset receiver) |

Keeps the Now Bar card visible across unlock and fingerprint events. State: `hookedPluginLoaders = newSetFromMap(synchronizedMap(WeakHashMap<ClassLoader,…>))`, which prevents re-hooking the same plugin loader. No graphics code.

| # | Classification | Severity | Notes |
|---|---|---|---|
| NB-1 | Compatibility | Low | It depends on the obfuscated `aod.lb2`, which will break on AOD service updates. It fails soft and logs a warning. |

**Memory verdict: safe.**
