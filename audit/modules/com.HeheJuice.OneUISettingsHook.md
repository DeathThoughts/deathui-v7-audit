# One UI Settings Hook — `com.HeheJuice.OneUISettingsHook`

| | |
|---|---|
| API | libxposed |
| Scope | `com.android.settings`, `com.samsung.android.daagent` |
| Hook sites | 34: Bluetooth details, device name, battery info, top-level entries, `Preference`/`PreferenceViewHolder`, `ActivityThread` (dashboard colour) |

Settings UI changes only. Its 3 bitmap creations are in its own `DetailsActivity` / settings UI (own process), with 2 recycles. One `registerReceiver` without a matching unregister lives in its own app.

**Memory verdict: safe; no launcher or SystemUI impact.**
