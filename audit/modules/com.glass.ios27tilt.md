# i launcher — `com.glass.ios27tilt` (v1.0-Alireza)

| | |
|---|---|
| API | Legacy Xposed (`assets/xposed_init` → `com.glass.ios26tilt.Gate`), `xposedminversion 93` |
| Entry interfaces | `IXposedHookZygoteInit`, `IXposedHookInitPackageResources`, `IXposedHookLoadPackage` |
| Declared scope | `com.sec.android.app.launcher;com.android.systemui` |
| min/target SDK | 26 / 36 |
| Hook sites (static count) | 402 ([`../hooks/com.glass.ios27tilt.csv`](../hooks/com.glass.ios27tilt.csv)) |
| Native libraries | none |
| Bundled code bases | `com.glass.ios26tilt` (core: `RT` 10.4 k lines, `CenterStage`, `Hook`), **`io.orvex.oneui`** (Genie/app-transition engine), **`dev.flexy.fluidmotion`** (a copy of Fluid Motion), **`dev.flexy.pixelstatusicons`** (SystemUI status icons), `com.glass.pxwake` |

## Entry flow (`Gate.java`)

```
handleLoadPackage(p):
  u1(p)                       -> if launcher or SystemUI: new dev.flexy.fluidmotion.Entry().handleLoadPackage(p)   // ALWAYS (prefs uFly/uZoom only change options)
  launcher && on("lOn"):  l1 -> new Hook().handleLoadPackage()   (-> io.orvex Entry -> OneUiHomeHooks.install:
                                   AppTransitionHooks, OneUiGenieTransitionHooks, HomeWallpaperTransitionHooks,
                                   NoTargetCloseHooks, AnimationInterruptionHooks, AnimationHotPathHooks, AnimationSmoothnessHooks)
                          l2 -> new CenterStage().handleLoadPackage()  (Recents fly, RT.* home hooks)
  systemui && on("sOn"):  s1 -> PixelStatusIcons ; s2 -> WakeEntry
initZygote: PixelStatusIcons.initZygote (resources)
```

Preferences (`XSharedPreferences("com.glass.ios27tilt","mode")`): `lOn`, `sOn`, `uFly`, `uZoom`, all defaulting to `true`. The Orvex settings (`io.orvex.oneui.settings.ModulePrefs`) add `app_tilt_enabled` (Genie), `home_icon_anim_*`, `wallpaper_anim_*`, `frame_pacing_enabled` and others.

## Main hooked classes (One UI Home)

`com.honeyspace.transition.anim.floating.PlayerImpl` (`apply`, `makeUpdateInfo`, `applyContainer`, `swapAppTargets`, `targetsUpdate`, `lateSetup`, `reset`, `registerPositionListener$lambda$1`), `AppLaunchDelegate`/`AppCloseAnimationDelegate`, `ShellTransitionManager.launchOptions`, `BlurAnimator.start/supportBlur`, `HomeUpDataSource$GestureAnimationData.*` (getter overrides), `com.honeyspace.common.taskscene.TaskSceneView` / Recents `startHome` (`CenterStage.RecentsFly`), `IconViewImpl.onLayout`, `FolderIconSupplier.updateIcon`, `BlurBackgroundView` / `BlurScrollBackgroundView` (`updateBackground`, `updateImageBitmap`, `onScrollPage`, `onScrollContainer`), `WidgetHostViewContainer` / `CustomWidgetViewContainer` / `LargeFolderContainer` (`onAttachedToWindow`, `updateWidgetSize`, `updateBlurBackground`), `CloseAllButton`, `RecentsActivity.onResume`, `androidx.dynamicanimation.DynamicAnimation.doAnimationFrame`, `android.widget.TextView` (`setTypeface`, `setFontVariationSettings`, `onAttachedToWindow`), `android.view.LayoutInflater.inflate`.

SystemUI: `KeyguardSecLegacyUnlockAnimationControllerImpl` (`playAppUnlockAnimation`, `updateLeashAlpha` via the embedded Fluid Motion), `InteractionJankMonitorWrapper.begin`, `BatteryMeterView`, `NotificationListener`, status-bar icon classes.

## Graphics resource inventory

| Site | Resource | Size | Lifetime | Verdict |
|---|---|---|---|---|
| `RT.nbOne` (from `nbSetup` ← `flyFrame`) | `Bitmap.createBitmap(Picture)` → **HARDWARE** bitmap of each Recents neighbour card, shown in 2 overlay ImageViews | view's unscaled size, ≈ window (1080×2340) ≈ 9.64 MiB; ≤ 11 per fly | until `flyEnd()` (≥ 1.2 s after the last frame) + GC | **Finding 1** |
| `CenterStage.RecentsFly` / `Fly2` | Two overlay ImageViews with `RDraw` around Samsung's task thumbnail (`TaskSceneData.getThumbnail`, full-res hardware; owned by the launcher) | shared | removed by `Restore` 1.2 s after `fraction ≥ 1` | Finding 10 (hypothesis) |
| `OneUiGenieTransitionHooks.captureBitmapOnce` | `captureLayers` → `ScreenshotHardwareBuffer.asBitmap()` (hardware), HB closed | ≤ 540 px short side (`computeCaptureScale` 0.32–0.55) ≈ 2.41 MiB | `session.appBitmap`, replaced without recycle, session evicted on `PlayerImpl.reset` | **Findings 2, 5** |
| `OneUiGenieTransitionHooks.getPlaceholderBitmap` | 4×4 placeholder | trivial | static | OK |
| `RT.fbApply` (folder decor) | 2 extra Views per folder icon + `fbGlow/fbGlow2` bitmap + `SemBlurInfo` radius 120 | icon² ≈ 0.1–0.6 MiB + blur | **process lifetime** (`fbMap` entry never cleared) | **Finding 3** |
| `RT.wgBlur` (widget/folder background) | `semSetBlurInfo(new SemBlurInfo.Builder(0).setRadius(150)…)` | Samsung RenderThread/SF blur | per view | **Finding 4** (duplicate of Live Blur) |
| `RT.GlFb`, `glRing`, `glMap/glBx/glSet` | icon glow rings (software) | ≤ icon² × 4 bitmaps | weak-keyed by `featheredBitmap`; values don't reference keys | OK |
| `SmartIconBackdrop` | per-icon assets (64 px tiles, 192 px feathered) | ≈ 0.2 MiB per entry | `LinkedHashMap` LRU 16 + `WeakHashMap<Drawable,…>` | OK (bounded) |
| `RT.icStart` | icon-sized snapshot in the root overlay | icon² | single slot, `icEnd()` before each start | OK |
| `RT.flyCopy`, `flyIco`, `flySam` | icon-sized/overlay ImageViews for the fly | icon² | removed in `flyEnd()` / at `f ≥ 1` | OK, bounded |
| `RT.scDraw` | 2 × canvas-width square bitmaps **per draw call** | canvas² | transient | Hot-path allocation (UI thread churn) |
| `RT.eblur` | `RenderEffect.createBlurEffect` per call | HWUI layer | transient | Churn |

## Findings

### F1: Recents neighbour snapshots at full window size (Probable contributor; High severity; High confidence for the code, Medium for the size)

Evidence (`com/glass/ios26tilt/RT.java`):

```java
public static void nbSetup(float f) {                 // l.9534
    ViewGroup viewGroup = fRv; View view = fTv;
    int childCount = viewGroup.getChildCount(); if (childCount > 12) childCount = 12;
    fNb = new View[childCount * 2]; fNo = new View[childCount]; ...
    for (int i = childCount - 1; i >= 0; i--) { View c = viewGroup.getChildAt(i); if (c != view) nbOne(c, i, f); } }

public static void nbOne(View view, int i, float f) {  // l.9448
    if (view.getVisibility() != 0 || view.getAlpha() <= 0.01f || (width = view.getWidth()) <= 0 || (height = view.getHeight()) <= 0) return;
    Picture picture = new Picture(); Canvas c = picture.beginRecording(width, height);
    ... view.draw(c); picture.endRecording();
    Bitmap bitmapCreateBitmap = Bitmap.createBitmap(picture);         // hardware
    float scaleX = view.getScaleX(); for (parent…) scaleX *= parent.getScaleX();
    float f4 = width * scaleX; float f5 = height * scaleX;           // displayed size
    ImageView imageView = new ImageView(ctx); imageView.setImageBitmap(bitmapCreateBitmap);
    fOv.add(imageView); imageView.layout(...); fNb[i*2] = imageView;
    ImageView imageView2 = ...; fOv2.add(imageView2); fNb[i*2+1] = imageView2;
    fNo[i] = view; view.setAlpha(0.0f); }
```

Release (`flyEnd`, l.7278) removes each `fNb[k]` from `fOv`/`fOv2` and nulls `fNb`. It is scheduled only from inside `flyFrame`'s `try` block when `f >= 1.0f && !fEnd` (`view9.postDelayed(new FlyEnd(), 1200)`), or when the next fly starts.

- Smali-verified: `RT.smali:16517` `Bitmap;->createBitmap(Landroid/graphics/Picture;)`, overlay `add` at 16620/16651, `remove` in `flyEnd` 6942–7072.
- The bitmaps are recorded at the view's **layout** size, not the scaled size it is displayed at. Recents task-scene containers are window-sized views drawn scaled down, which the code itself handles via `width * scaleX`. So each bitmap is near full-window size.
- Memory per gesture: k × 9.64 MiB for k = 2–11. Bounded per event, but released only after a later GC, because `recycle()` is never called.
- **Why it matters for your numbers:** 150 non-malloced bitmaps averaging 7.68 MiB is what roughly 15–25 un-collected Recents flies of 6–10 cards would look like. A 1080×2340 RGBA buffer is 9.64 MiB; smaller cards and the 2.41 MiB Genie captures pull the average down.
- **Leak escalation:** any exception on the final frame (for example a Samsung class change on Android 17 making `XposedHelpers.getObjectField(obj,"rec")` throw) skips `fEnd` and the `FlyEnd` scheduling. All `fNb` ImageViews then stay in the launcher root overlay until the next fly. That is still bounded to one fly's worth.

Fix: draw neighbours through `RenderNode`s (no bitmap), or record at the displayed size (`beginRecording(round(w*s), round(h*s))` + `canvas.scale(s,s)`). Keep the bitmaps in a list and `recycle()` them in `flyEnd()`. Schedule cleanup from `AnimatorListener.onAnimationEnd/onAnimationCancel`.

Validation: T1 (forced GC), T2 (Recents-fly loop) in `../runtime-validation.md`.

### F2: Genie `SESSIONS` WeakHashMap defeated by a value→key reference (Confirmed defect; Medium–High severity)

```java
private static final Map<Object, PlayerGenieSession> SESSIONS = Collections.synchronizedMap(new WeakHashMap()); // l.111
static final class PlayerGenieSession { volatile Bitmap appBitmap; BitmapShader bitmapShader; Bitmap shaderBoundBitmap; final Frame reusableFrame; ... }
static final class Frame { Object player; PlayerGenieSession session; DrawPose stagedPose; Object primaryUpdateInfo; ...
    void set(Object player, PlayerGenieSession session, ...) { this.player = player; ... } }          // l.417
// onBeforePlayerApply (l.2189): Frame frame = session3.reusableFrame; frame.set(player, session3, ...);
// only removal: PlayerImpl.reset (before) -> lambda$installPlayerHooks$13 -> SESSIONS.remove(player)
```

Smali: `OneUiGenieTransitionHooks$Frame.smali:97` (`iput-object … ->player`), `PlayerGenieSession.smali:332` (`reusableFrame`).

Consequence: a session is collectable only after `reset()`. If Samsung abandons a `PlayerImpl` without `reset()` (interrupted transition, cancelled remote animation, process-level transition swap), the player, its container views and up to one ≈ 2.41 MiB hardware capture (plus `DrawPose.fgView/bgView/appBitmap` via `stagedPose`) remain reachable from a static field. `VIEW_POSES` has the same pattern (`DrawPose.bgView/fgView` are children of the key `containerView`), but it is cleared in about 20 call sites through `clearContainerPose`.

Fix: `WeakReference` for `Frame.player` (or null out `reusableFrame` after `apply`), plus a time-based sweep.

Validation: T3 (hprof count of `PlayerGenieSession` and `PlayerImpl` after 50 app open/close cycles).

### F3: `fbMap` retains every decorated folder icon (Confirmed defect; Medium severity)

`RT.fbApply` (l.6375) is called via `IconViewImpl.onLayout` → `FbL` → `post(FbR)`:

```java
Object[] objArr = (Object[]) fbMap.get(view);                // key: FolderIconViewImpl (WeakHashMap)
if (objArr == null) { Object[] a = new Object[4]; fbMap.put(view, a);
    View v2 = new View(ctx), v3 = new View(ctx); a[0] = v2; a[1] = v3;
    viewGroup.addView(v2, 0, lp); viewGroup.addView(v3, lp); }  // siblings of key in the same parent
... v4.semSetBlurInfo(new SemBlurInfo.Builder(0).setRadius(120).setBackgroundCornerRadius(r).build());
    a[3] = new BitmapDrawable(res, fbGlow2(view, i));
```

`v2.mParent → viewGroup.mChildren → key`, so the weak key is never cleared. There is no `fbMap.remove`/`clear` in the APK; the only bulk access (l.2319) iterates without removing. Each recreation of a folder icon by One UI Home permanently adds the old icon, its parent cell subtree, two Views, a glow bitmap and a blur-enabled View. This is the most direct static explanation for the View count growing (494 → 919 in the attached log → 2,876 at peak).

Fix: keep `WeakReference`s in the value array; remove the decorator views and the entry on `onViewDetachedFromWindow`.

Validation: T4 (View count and `FolderIconViewImpl` instance count across workspace rebuilds).

### F4: Duplicate widget/folder live blur (conflict with One UI Live Blur)

`RT.wgApply3` fills `wgMap` from `getBackgroundController().getAllowBackgroundView()` (the same API Live Blur uses). `WgU` replaces `BlurBackgroundView.updateBackground` (`setResult(null)`), `WgI` re-applies after `updateImageBitmap`, `WgS` suppresses `onScrollPage/onScrollContainer`, and `WgL` re-applies on **every** `onAttachedToWindow`/`updateWidgetSize`, twice (`post` + `postDelayed(320)`), without a change check. `wgBlur` creates a new `SemBlurInfo` every time. When both modules are active, Xposed `before` hooks short-circuit (the first `setResult` wins), so the owner depends on hook priority and load order. Repeated `semSetBlurInfo` calls may recreate Samsung's blur state each time (Hypothesis; validate with T6).

### F5: Genie capture churn

Per app open: up to `OPEN_MAX_PLACEHOLDER_RETRIES = 6` placeholder attempts at 40 ms spacing, plus up to 4 quality refreshes (`openRefreshCount < 4`). Each full capture is ≤ 2.41 MiB (48 px probe captures are recycled immediately). `session.appBitmap = bmp` replaces the old bitmap without `recycle()`, so old buffers wait for GC. Bounded, but it adds DMA-BUF churn on every transition. The capture runs on a dedicated `HandlerThread("iOneUiCapture", -4)` (good). JADX mis-decompiled the opening branch of `captureLeashIntoSession` (it shows returns before the capture); the smali shows the normal flow (probe → analyse → full capture).

### F7: Embedded Fluid Motion always installed

`Gate.u1` calls `new dev.flexy.fluidmotion.Entry().handleLoadPackage()` for launcher and SystemUI on every load. The embedded `UnlockFlyIn` (616 lines) differs from the standalone version (276 lines). With both active, `KeyguardSecLegacyUnlockAnimationControllerImpl.playAppUnlockAnimation`/`updateLeashAlpha` and `InteractionJankMonitorWrapper.begin` are hooked twice, and two Choreographer loops call `setAnimationMatrix`/`setTransitionAlpha` on the same home views. The last writer wins each frame. Memory impact is negligible; the risk is CPU and animation correctness.

### Other observations

- `Gate.on()` builds a new `XSharedPreferences` per call (I/O at load time only).
- About 60 static `View`/`View[]`/`Animator` fields in `RT` (for example `dec`, `bgv`, `esp`, `fTv`, `mfV[]`, `mtV[]`). Each is a single slot or overwritten per gesture: bounded, but they pin the last-used views (and their window) until the next gesture.
- Android 17 / One UI 9 compatibility: heavy reliance on obfuscation-free honeyspace names (`com.honeyspace.*`) and on `ScreenCaptureInternal`, which is resolved reflectively among `android.window.ScreenCaptureInternal`, `android.window.ScreenCapture` and `android.view.SurfaceControl`. Almost all hooks are wrapped in `catch (Throwable) {}`, so a renamed method fails silently and can leave features half-applied (for example a fly that never reaches `flyEnd`).
- Privacy interaction: with **Disable-FLAG_SECURE** active, `containsSecureLayers()` never reports secure content, so Genie captures include banking/DRM app windows.
