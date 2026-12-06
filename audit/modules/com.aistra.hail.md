# Hail — `com.aistra.hail`

| | |
|---|---|
| API | libxposed (`rx0` hook class) |
| Scope | `com.android.launcher3` in the static scope list (does not match `com.sec.android.app.launcher`), plus a dynamic scope requested at runtime |
| Hook sites | 0 matched by the generic scanner (obfuscated `hook()` wrapper); `rx0` hooks `startActivity` |

Freezer app (it disables packages, then unfreezes them on launch). In the hook, `rx0` unfreezes the target package and then **blocks the calling thread**: `Thread.sleep(300)` plus up to 6 × 75 ms polling until the package becomes enabled. If the launcher is in its dynamic scope, launching a frozen app stalls One UI Home's main thread for 300–750 ms (frame drops, possible ANR under load). There is no graphics code; `AutoFreezeService` registers 2 receivers and removes 1 (service lifetime, its own process).

**Memory verdict: safe.** Frame-time risk only when you launch frozen apps from the home screen.
