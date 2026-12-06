# Square Widgets — `dev.flexy.squarewidgets` (v1.31)

| | |
|---|---|
| API | Legacy Xposed, `dev.flexy.squarewidgets.Entry` |
| Scope | `com.sec.android.app.launcher` |
| min/target SDK | 31 / 34 |
| Hook sites | 4 static (expanded at runtime: `AppWidgetHostView` constructors, `onMeasure` of the widget superclass, **`View.layout` (global)**, `ViewGroup.removeView/removeViewInLayout` (global)) |

## Behaviour

`AppWidgetHostView` constructor → measure the cell grid → rewrite the widget frame to square cells. `View.layout` (before) adjusts the arguments for `AppWidgetHostView`, `HotseatCellLayout` children and home-grid children. `ViewGroup.removeView*` (after) invalidates the parent when a `ContainerWidgetView`/`GhostView`/`FloatingWidget` is removed, to clear launch-animation residue.

## Resource lifecycle

| Collection | Type | Verdict |
|---|---|---|
| `FRAME`, `RETRIES`, `DESCRIBED`, `REPORTED`, `NOTES` | `WeakHashMap<View, primitive[]>` | OK (values don't reference keys) |
| `ICON_CACHE` | `WeakHashMap<ViewGroup, Object[]{Long, float[]}>` | OK |
| `OPAQUE` | `WeakHashMap<Bitmap, float[]>` | OK |
| `SPAN_FIELDS`, `CELL_SIZE`, `HOME_GRID`, `LP_FIELDS`, `INNER`, `SOURCE_NAMES`, `UNITS` | reflection/class caches | bounded by the number of classes |

The only bitmap work: `opaque-rows` scan copies a **HARDWARE** icon bitmap to ARGB (`bitmap.copy(ARGB_8888,false)`), scans it and `recycle()`s it. The result is memoised per bitmap. Transient.

## Findings

| # | Classification | Severity | Notes |
|---|---|---|---|
| SW-1 | CPU on the UI thread | Low | Global `View.layout` hook: every layout pass of every view in One UI Home goes through Xposed dispatch plus `instanceof`/`getParent().getClass().getName().endsWith(...)` string checks. Fix: hook `onLayout` of `CellLayout`/`HotseatCellLayout` and the widget host classes. |
| SW-2 | Indirect framework work | Low | `ViewGroup.removeView*` global hook → `invalidate()` on a match only. Cheap. |

No retention, no persistent graphics. **Memory verdict: safe.**
