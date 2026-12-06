# Fullscreen Player — `dev.flexy.fullscreenplayer`

| | |
|---|---|
| API | Legacy Xposed |
| Scope | `com.android.systemui` (it also inspects the AOD plugin `com.samsung.android.app.aodservice` loaded inside SystemUI) |
| Hook sites | 6 ([CSV](../hooks/dev.flexy.fullscreenplayer.csv)): `NotificationShadeWindowView` and the lock-screen media page |
| Code | about 2 k lines (`PlayerBackdrop`, `ArtBackdropView`, `Blur`, `Tune`) |

## Graphics lifecycle

| Resource | Site | Release | Verdict |
|---|---|---|---|
| Album-art blur levels | `Blur.level` (down-scale chain, intermediate `cur.recycle()`), `ArtBackdropView.make` (composite, `far.recycle()`, `composite.recycle()`) | intermediates recycled | OK |
| `ArtBackdropView.current` / `previous` `ArtSet` | cross-fade between two art sets | `previous` is dropped after the fade; 2 slots | Bounded (≤ 2 screen-sized sets, only while media is shown on the lock screen) |
| `PlayerBackdrop.BY_ROOT` | `WeakHashMap<View, PlayerBackdrop>` | `PlayerBackdrop` holds child views of the root | **value→key chain** (backdrop → hidden child views → `mParent` → root). In practice the key is SystemUI's `NotificationShadeWindowView`, which lives for the whole process, so this is one entry, not a growing leak |
| `Placeholder` drawables | swap the original background temporarily | original restored | OK |

**Memory verdict: safe** (bounded; SystemUI only).
