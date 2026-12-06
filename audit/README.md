# Xposed module memory and graphics audit: SM-S911B, One UI 9 / Android 17

Static reverse-engineering audit of the 18 module APKs in `Xposed_Memory_Audit_20261205_234646.tar.gz`.
No APK was modified, re-signed or rebuilt. The SHA-256 of every APK was recorded before and after the audit and did not change ([`apk_sha256.txt`](apk_sha256.txt)).

| Item | Location |
|---|---|
| Per-module reports (18) | [`modules/`](modules/) |
| Cross-module hook conflict matrix | [`conflict-matrix.md`](conflict-matrix.md) |
| Machine-extracted hook inventories | [`hooks/`](hooks/) (`_all_modules.csv` + one CSV per module) |
| Runtime validation procedure (Termux, `su -c`, no ADB) | [`runtime-validation.md`](runtime-validation.md), [`scripts/`](scripts/) |

**Method.** Each APK was decompiled with jadx 1.5.3 and apktool 2.12.1. Every entry point (`assets/xposed_init`, `META-INF/xposed/java_init.list`, `scope.list`, `module.prop`, `xposedscope` meta-data) was read. Hook sites were extracted by script and then read by hand. Graphics lifecycles were traced from allocation to release. Native libraries were inspected with `nm`/`strings`. Every JADX listing that underpins a high-severity finding, and any that JADX marked "decompiled incorrectly", was checked against the apktool smali.

> Scope limit. This is static analysis. No device was attached, so nothing here has been measured at runtime. Each finding carries a classification (**Confirmed defect** / **Probable leak** / **Hypothesis**) and a confidence. The commands in `runtime-validation.md` are designed to confirm or refute each finding on the phone.

---

## 1. Executive summary

1. **No module shows a classic "allocate a full-screen bitmap on every frame and never release it" bug.** Every module that captures the screen (i launcher Genie, Liquid Glass, Control Center, Dynamic Island) releases or recycles its buffers, or holds them in a single slot. Missing `recycle()` calls are not treated as leaks in this report.
2. **The best code-level match for full-screen bitmap accumulation in One UI Home is in i launcher (`com.glass.ios27tilt`).** On every Recents → Home "fly" animation, `RT.nbSetup()` / `RT.nbOne()` render up to 11 neighbouring Recents cards into `Bitmap.createBitmap(Picture)`, which produces hardware (non-malloced) bitmaps. The Recents card containers are window-sized views drawn scaled down: the code multiplies `getWidth()` by the accumulated `scaleX`. That makes each bitmap about 1080×2340×4 ≈ **9.64 MiB**, so one gesture produces up to about **106 MiB**. They are released about 1.2 s after the animation ends, and only at the next GC. This is bounded churn, not a hard leak. It is still the code path most consistent with your before/after numbers (an average non-malloced bitmap of 7.68 MiB, 150 objects). Whether the 1.18 GB is uncollected garbage or truly retained can be decided on the device in seconds with a forced GC (`kill -10 <pid>`, see validation T1).
3. **Two confirmed WeakHashMap defects in i launcher defeat weak-key semantics** (smali-verified):
   - `OneUiGenieTransitionHooks.SESSIONS`: the value `PlayerGenieSession.reusableFrame.player` strongly references the key. Each session (holding a ≤ 2.4 MiB hardware app capture plus the player's view graph) is freed **only** if Samsung calls `PlayerImpl.reset()`.
   - `RT.fbMap`: the values are sibling Views added to the folder icon's parent. Through `mParent` they keep the key reachable, so **every `FolderIconViewImpl` ever decorated stays reachable**, together with its parent cell, two extra Views, a glow bitmap and a real-time blur. This is a plausible contributor to the View count growing from 494 to 2,876.
4. **Functional duplication that produces real conflicts:**
   - i launcher **always** loads an embedded copy of **Fluid Motion** (`Gate.u1()` calls `new dev.flexy.fluidmotion.Entry().handleLoadPackage()`). With standalone Fluid Motion also enabled, the unlock and app-unlock animations are hooked twice (`playAppUnlockAnimation`, `updateLeashAlpha`, `InteractionJankMonitorWrapper.begin`), and two Choreographer loops write `setAnimationMatrix` to the same views.
   - i launcher **also** contains its own copy of widget/folder "live blur" (`RT.WgU/WgI/WgL` → `wgBlur` → `semSetBlurInfo`) on exactly the classes One UI Live Blur rewrites (`BlurBackgroundView.updateBackground/updateImageBitmap`, `WidgetHostViewContainer`, `LargeFolderContainer`).
5. **Liquid Glass (SystemUI) is the heaviest module for frame pacing, but not for launcher memory.** While the shade is visible it captures the whole display every **16 ms** (`BackdropCapture.REFRESH_MS = 16`, 0.5 scale ≈ 2.4 MiB per capture, recycled after 160 ms, so about 10 in flight ≈ 24 MiB transient). On shade opening it captures **synchronously on the main thread** (`captureForShadeOpening`). Its bundled `liboneui_liquid_glass.so` is **dead code**: nothing in the smali references `NativeGlassBridge`.
6. **Low risk for launcher memory:** OneGlass (all bitmap caches are bounded LRUs: `PREPARED` ≤ 10, `LENSES` ≤ 32, `SmartIconBackdrop` ≤ 16), Square Widgets, Fluid Motion, One UI Live Blur, and all the Settings / system_server modules. One UI Live Blur actually **removes** Samsung's captured blur bitmaps (`clearCapturedDrawable`) and replaces them with real-time blur.
7. **The attached `Logs/launcher.txt` is not the 1.33 GB state.** It shows PSS 323 MB, EGL mtrack 112 MB, 46 non-malloced bitmaps (126 MB, average 2.74 MiB), and 919 Views. That average is close to the 540×1170 (2.41 MiB) capture size used by i launcher Genie and OneGlass `PREPARED`. It is an intermediate point on the growth curve, which means the 7.68 MiB-average population appears later, after Recents/transition use.

---

## 2. Memory accounting: what can and cannot be added together

On Adreno/KGSL with gralloc DMA-BUFs, the same physical pages appear in several counters:

| Counter | What it measures | Overlaps with |
|---|---|---|
| `Bitmap (nonmalloced)` in `dumpsys meminfo` | Bitmaps registered with `NativeAllocationRegistry` as non-malloced: **hardware bitmaps** (gralloc/DMA-BUF) and ashmem bitmaps. **Includes unreachable bitmaps that have not been collected yet.** | EGL mtrack (hardware bitmaps are gralloc buffers imported into the app's GPU context) |
| `EGL mtrack` | Per-process gralloc/DMA-BUF graphics buffers reported by the memtrack HAL (window buffers, hardware bitmaps, HWUI layers) | `Bitmap (nonmalloced)`, SurfaceFlinger's view of the same buffers, `/proc/meminfo` GpuTotal / KgslShmemUsage |
| `GL mtrack` | KGSL GPU allocations owned by the process's GL contexts (textures, FBOs, HWUI caches) | GpuTotal / KgslShmemUsage |
| `Graphics` (App Summary) | EGL mtrack + GL mtrack + Gfx dev | the two rows above |
| SurfaceFlinger RSS / `dumpsys SurfaceFlinger` layer buffers | Buffers queued to layers | The app's EGL mtrack for its window buffers |

So in your "before" capture, `Graphics 1,091,876 KB` ≈ `EGL mtrack 1,068,680 KB` + GL, and `Bitmap (nonmalloced) 1,179,195 KB` is **mostly the same memory** as EGL mtrack, not an extra 1.18 GB. The decisive measurement is the **system-wide** figure: the 959 MiB increase in `MemAvailable` after restarting the launcher is real memory, consistent with roughly 1 GB of DMA-BUF released by the launcher. To attribute it precisely, use `dmabuf_dump <pid>` / `/sys/kernel/dmabuf/buffers` (validation T5) rather than adding meminfo rows.

Two other points matter for the classification of findings:

- **GC eligibility versus release.** A hardware bitmap that has become unreachable keeps its DMA-BUF until the Java object is collected and its cleaner runs. dumpsys still counts it. A forced GC (`kill -10 <pid>`, ART's SIGUSR1 handler) separates "garbage not yet collected" from "retained by a strong reference" (T1).
- **HWUI layers are not Bitmaps.** RenderEffect/`setLayerType(HARDWARE)`/SemBlurInfo offscreen layers show up in EGL/GL mtrack, **not** in the non-malloced bitmap count. The rise from 45 to 150 non-malloced bitmaps therefore comes from Java `Bitmap` objects, not from blur layers.

---

## 3. Ranked list of suspected memory issues

Severity (S): Critical / High / Medium / Low. Confidence (C): how sure the code statement is. "Explains growth" estimates how likely the issue is to explain the measured One UI Home growth. Estimates assume a 1080×2340 window and ARGB_8888.

| # | Module | Finding | Class | S | C | Explains launcher growth? |
|---|---|---|---|---|---|---|
| 1 | i launcher | Recents→Home fly renders up to 11 window-sized Recents cards into hardware bitmaps each time (`RT.nbSetup/nbOne`) | Probable contributor: bounded churn, released only after the end callback + GC | High | High (code); Medium (size) | **Medium–High** for the bitmap population and peak; validate with T1/T2 |
| 2 | i launcher | `SESSIONS` WeakHashMap value→key cycle (`PlayerGenieSession.reusableFrame.player`) | **Confirmed defect** (weak map ineffective); leak only if `PlayerImpl.reset` is skipped | Medium–High | High (defect) / Low–Med (leak) | Low–Medium |
| 3 | i launcher | `fbMap` WeakHashMap value→key cycle via sibling Views; every decorated folder icon is retained with its parent cell, 2 Views, glow bitmap and blur | **Confirmed defect**; probable unbounded growth as folder icons are recreated | Medium | High | **Medium for the View count**, Low for GB of graphics |
| 4 | i launcher + One UI Live Blur | Two independent real-time blur implementations on the same Samsung widget/folder backgrounds; repeated `semSetBlurInfo` re-application (i launcher re-applies unconditionally: `post` + `postDelayed(320)` on every attach/resize) | Conflict + unnecessary resource recreation; memory effect is a **Hypothesis** | Medium | High (overlap) / Low (memory) | Low–Medium (GL mtrack / SurfaceFlinger) |
| 5 | i launcher (Genie) | Full-window `captureLayers` up to about 6 placeholder + 4 refresh captures per open, each ≤ 540 px short side (≈ 2.41 MiB) hardware bitmap; old `appBitmap` replaced without recycle | Churn, GC-reclaimable; bounded per session | Medium | High | Low–Medium (matches the 2.74 MiB average in `launcher.txt`) |
| 6 | Liquid Glass (SystemUI) | 16 ms display-capture loop while the shade is visible; synchronous capture on the UI thread when the shade opens | Bounded (≈ 24 MiB transient) but very high GPU/SF/CPU load | Medium (memory), **High (jank)** | High | No (SystemUI, not launcher) |
| 7 | i launcher + Fluid Motion | Embedded Fluid Motion always active, so it is installed twice when both are enabled | **Confirmed duplicate hooks** | Low (memory), Medium (correctness/CPU) | High | No |
| 8 | OneGlass | `PREPARED` LRU ≤ 10 hardware bitmaps (≤ 540×1170 each) + 1 software wallpaper copy (≈ 2.4 MiB) | Bounded cache | Low | High | Small constant (≤ about 25 MiB) |
| 9 | iOS Notifications (launcher) | Per-frame `RenderEffect.createChainEffect(colorFilter, blur)` on every child of the home container during quick-option popups + `setBackgroundBlurRadius` | Transient allocation churn on the UI thread; cleanup exists | Low | High | No (transient), unless popups are dismissed through a path that skips cleanup (Hypothesis) |
| 10 | i launcher | `RecentsFly`: two overlay ImageViews hold the full-res task thumbnail; removed only on the `fraction ≥ 1` frame (no cancel listener) | Hypothesis (leak only if the animator is cancelled or throws on the final frame) | Low | Medium | Low |
| 11 | Square Widgets | Global `View.layout` hook (every view in the launcher) | CPU on the UI thread, no retention | Low | High | No |
| 12 | One UI Live Blur | Global `ClassLoader.loadClass` hook in SystemUI/AOD, never unhooked | CPU only | Low | High | No |
| 13 | Hail | `Context.startActivity` hook sleeps on the caller thread (300 ms + up to 6×75 ms) when the target is suspended | Jank, not memory | Low | High | No |

Not leaks (checked and cleared): OneGlass `GlassIconDrawable` canvas-sized bitmaps (cached per drawable, icon-sized); `SmartIconBackdrop` (LRU 16, 192 px assets); i launcher `glMap/glBx/glSet/rcE*/caM` (weak keys, values do not reference keys); Control Center `Backdrop.gpuRender` (closes ImageReader/Image/HardwareBuffer on all paths); Dynamic Island `DisplayCaptureApi` (copies to software and recycles the hardware bitmap); Liquid Glass `BackdropCapture` (single-slot, delayed recycle); Fluid Motion `AppUnlock.stock` (cleared in `endStock`), `UnlockFlyIn` (loop terminates and `finish()` clears items).

### 3.1 Practical impact estimates

| # | Per invocation | Frequency | Bounded? | Retained after 10 / 50 / 100 transitions |
|---|---|---|---|---|
| 1 | k × 9.64 MiB hardware, k = visible Recents neighbours (≤ 11). Typical k = 2–6 → 19–58 MiB; worst case 106 MiB | Each swipe-to-home **from Recents** | Yes, if `flyEnd()` runs (1.2 s after the last frame) **and** a GC follows | Strongly reachable: ~0. **Before GC** (garbage awaiting collection): about 10×k×9.64 MiB. 150 objects at 7.68 MiB is what about 15–25 un-collected Recents flies would look like. Hard-leak scenario (end path skipped): +k×9.64 MiB per occurrence |
| 2 | ≤ 2.41 MiB hardware app capture + `PlayerImpl` graph (container views, leashes) | Every app open/close with Genie on | Only if `reset()` is always called | If `reset()` is called: 0. If skipped for interrupted transitions (fraction p): ≈ p×N×(2.4 MiB + view graph). For p = 0.1: about 2.4 / 12 / 24 MiB plus views |
| 3 | 1 retained `FolderIconViewImpl` + parent cell subtree + 2 Views + glow bitmap (icon², ≈ 0.1–0.6 MiB) + 1 SemBlurInfo layer | Whenever Samsung recreates folder icon views (page rebuild, grid/theme change, folder open/close or edit mode on some builds) | **No** (static map lives as long as the process) | Proportional to the number of folder-view recreations. With 6 folders recreated per rebuild: 10 rebuilds → 60 stale folder icons (hundreds of Views) |
| 4 | Re-creation of Samsung blur state per widget/folder background | Every attach/resize/scroll update | Yes | Not cumulative (each re-application replaces the previous one); GL/SF churn |
| 5 | ≤ 4 × 2.41 MiB per open (probe captures are 48 px) | Every app open/close | Yes (session-scoped) | ~0 after GC |
| 8 | ≤ 10 × (≤ 2.41 MiB) + 2.41 MiB | Wallpaper/blur-setting change | Yes (LRU) | Constant ≤ about 25 MiB |

---

## 4. Key evidence (excerpts)

All paths are relative to the jadx output of the named APK.

### 4.1 i launcher: Recents neighbour snapshots (`com/glass/ios26tilt/RT.java`)

```java
// RT.nbSetup(float) — called once per Recents→Home fly from RT.flyFrame()
int childCount = viewGroup.getChildCount();          // fRv = Recents list
if (childCount > 12) childCount = 12;
fNb = new View[childCount * 2]; ...
for (int i = childCount - 1; i >= 0; i--) {
    View childAt = viewGroup.getChildAt(i);
    if (childAt != view) nbOne(childAt, i, f);       // every neighbour card
}

// RT.nbOne(View,int,float)
Picture picture = new Picture();
Canvas c = picture.beginRecording(width, height);    // view's *unscaled* size
view.draw(c); picture.endRecording();
Bitmap bitmapCreateBitmap = Bitmap.createBitmap(picture);   // HARDWARE bitmap
...
float scaleX = view.getScaleX(); /* × all parents */ float f4 = width * scaleX;
ImageView imageView = new ImageView(ctx); imageView.setImageBitmap(bitmapCreateBitmap);
fOv.add(imageView);  fNb[i*2] = imageView;          // launcher-root overlay
ImageView imageView2 = ...; fOv2.add(imageView2); fNb[i*2+1] = imageView2;
```

Smali check: `smali_classes7/com/glass/ios26tilt/RT.smali:16517` `invoke-static {v3}, Landroid/graphics/Bitmap;->createBitmap(Landroid/graphics/Picture;)Landroid/graphics/Bitmap;`.

Release happens only in `RT.flyEnd()`, which removes `fNb[]` from both overlays and sets `fNb = null`. `flyEnd()` is reached either from the `FlyEnd` runnable posted with `rec.postDelayed(flyEnd, 1200)` when `flyFrame` sees `f >= 1.0f`, or when a *new* fly starts (`if (obj2 != null) flyEnd();`). Every path runs inside `try { … } catch (Throwable) {}`, so an exception on the final frame before `fEnd = true` silently skips scheduling the cleanup.

### 4.2 i launcher: Genie `SESSIONS` (`io/orvex/oneui/xposed/hooks/OneUiGenieTransitionHooks.java`)

```java
private static final Map<Object, PlayerGenieSession> SESSIONS =
        Collections.synchronizedMap(new WeakHashMap());          // key = PlayerImpl
static final class PlayerGenieSession { volatile Bitmap appBitmap; ...
        final Frame reusableFrame; ... }
static final class Frame { Object player; PlayerGenieSession session; ...
    void set(Object player, PlayerGenieSession session, ...) { this.player = player; ... } }
// onBeforePlayerApply: session3.reusableFrame.set(player, session3, ...)
// → SESSIONS value → reusableFrame → player (== key): key never weakly reachable.
// only eviction: hook on PlayerImpl.reset → SESSIONS.remove(player)
```

Smali: `OneUiGenieTransitionHooks$Frame.smali:97` `iput-object v1, v0, …$Frame;->player:Ljava/lang/Object;`, and `PlayerGenieSession.smali:332` stores `reusableFrame`.

Captures: `computeCaptureScale()` = `clamp(540/minDim, 0.32, 0.55)`, so the bitmap is at most 540 px on the short side. `session.appBitmap = bmp;` replaces the previous bitmap without `recycle()`, which is GC-reclaimable because nothing else references it after `bitmapShader` is rebuilt (`ensure…Shader`, l.1348).

### 4.3 i launcher: `fbMap` (`com/glass/ios26tilt/RT.java`, `fbApply`, hooked via `IconViewImpl.onLayout` → `FbL` → `FbR`)

```java
Map weakHashMap = fbMap; if (weakHashMap == null) { weakHashMap = new WeakHashMap(); fbMap = weakHashMap; }
Object[] objArr = (Object[]) weakHashMap.get(view);               // key = FolderIconViewImpl
if (objArr == null) {
    Object[] objArr3 = new Object[4]; weakHashMap.put(view, objArr3);
    View view2 = new View(context); View view3 = new View(context);
    objArr3[0] = view2; objArr3[1] = view3;
    viewGroup.addView(view2, 0, ...); viewGroup.addView(view3, ...);  // siblings of key
}
...  view4.semSetBlurInfo(new SemBlurInfo.Builder(0).setRadius(120)...);
     objArr2[3] = new BitmapDrawable(res, fbGlow2(view, i));
// value → view2.mParent (viewGroup) → mChildren[] → key  ⇒ entry never cleared
```

No `fbMap.remove`/`clear` exists anywhere in the APK. Smali: `RT.smali` `fbApply` `Map;->put` at method line 90, `ViewGroup;->addView` at 118/124.

### 4.4 i launcher always runs Fluid Motion (`com/glass/ios26tilt/Gate.java`)

```java
public void handleLoadPackage(LoadPackageParam p) { u1(p); ... }
public static void u1(LoadPackageParam p) {
    if (PKG_ONE_UI_HOME.equals(pkg) || PKG_SYSTEM_UI.equals(pkg)) {
        ... bundle.putBoolean(KEY_UNLOCK_ENABLED, on("uFly"));       // default true
        new dev.flexy.fluidmotion.Entry().handleLoadPackage(p);       // embedded copy
```

### 4.5 Liquid Glass capture cadence (`dev/codex/oneuiliveblur/BackdropCapture.java`)

```java
private static final long REFRESH_MS = 16;
setFrameScale.invoke(builder, 0.5f, 0.5f);                     // display capture at half scale
static void captureForShadeOpening() { ... CaptureResult r = captureFrame(); ... }  // caller: UI thread
private static void installCaptured(Bitmap b) { Bitmap old = bitmap; bitmap = b; ...
    MAIN.postDelayed(() -> old.recycle(), 160L); }
```

---

## 5. Recommended code-level fixes (for the module authors)

1. **i launcher `nbOne`**: don't snapshot the neighbours at full window size. Either draw the live view through a `RenderNode`/`drawRenderNode` with the overlay's transform (no bitmap at all), or record at the *displayed* size: `beginRecording(round(width*scaleX), round(height*scaleX))` with `canvas.scale(scaleX, scaleX)`. Also call `bitmap.recycle()`, or better, keep a reference and recycle in `flyEnd()`, so the DMA-BUF is freed immediately instead of at the next GC. Move the `flyEnd` scheduling into an `AnimatorListener.onAnimationEnd/onAnimationCancel` outside the per-frame `try` block.
2. **i launcher Genie `SESSIONS`**: make `Frame.player` a `WeakReference<Object>` (or clear `reusableFrame.player/session/stagedPose/primaryUpdateInfo` after `apply()` returns). Alternatively key the map by `System.identityHashCode` with explicit removal, and add a fallback eviction for sessions whose player has not had `apply()` called for more than 5 s. In `reset`, also null `session.appBitmap`, `bitmapShader` and `shaderBoundBitmap`, and recycle the capture.
3. **i launcher `fbMap`**: store `WeakReference<View>` in the value array, and remove the decorator views and the map entry in an `OnAttachStateChangeListener.onViewDetachedFromWindow` of the folder icon. Or attach the decorators with `setTag`/`XposedHelpers.setAdditionalInstanceField` on the folder icon itself, so they die with it.
4. **i launcher widget blur (`wg*`)** vs **One UI Live Blur**: ship a single owner, either with a `System.getProperty` arbitration like `BlurSpring` already does, or by letting i launcher detect Live Blur's marker field `OneUILiveBlur:view` and skip. Cache a signature before calling `semSetBlurInfo` (Live Blur's `blurSignature` pattern) instead of re-applying on every `post` and `postDelayed(320)`.
5. **i launcher embedded Fluid Motion**: skip `u1()` when standalone `dev.flexy.fluidmotion` is installed or enabled, for example with a `System.setProperty("dev.flexy.fluidmotion.owner")` check in the shared `Entry`.
6. **Liquid Glass**: throttle `REFRESH_MS` to the content change rate (the backdrop behind the shade is static most of the time). Capture only while the panel is moving, otherwise at ≤ 4 Hz. Move `captureForShadeOpening()` to the capture `HandlerThread` and use the previous capture for the first frame. Release `bitmap` when the shade has been closed for more than 2 s. Remove the unused `liboneui_liquid_glass.so` and `NativeGlassBridge`.
7. **iOS Notifications**: create the blur `RenderEffect` once per quantised radius step (for example every 2 px) and apply it to one container view (or use `Window.setBackgroundBlurRadius` alone), instead of per child per frame.
8. **Square Widgets**: hook `onLayout` of the specific Samsung grid classes instead of `View.layout` globally.
9. **Live Blur**: unhook the `ClassLoader.loadClass` hook (keep the `XC_MethodHook.Unhook`) once the three clock classes are found.
10. **Hail**: never `Thread.sleep` inside `startActivity`. Unfreeze asynchronously and re-dispatch the intent.

---

## 6. Recommended configuration (maximum customisation, minimum overhead)

The aim is to keep every visual feature while removing duplicates and the identified high-churn paths. Re-measure with `scripts/memwatch.sh` after each step.

| Module | Recommendation | Why |
|---|---|---|
| **i launcher** | **Keep, but understand its switches.** The module's own mode prefs are coarse. `lOn` turns all One UI Home features on or off (Recents fly, folder decor `fbMap`, widget blur `wg*`, Genie). `sOn` controls SystemUI. `uFly` / `uZoom` control the embedded Fluid Motion unlock fly-in and app zoom. The Recents→Home neighbour fly (finding #1) and `fbMap` have **no separate switch**. Turn **off `uFly` and `uZoom`** if you keep standalone Fluid Motion. In the Orvex settings screen, Genie can be turned off separately (`app_tilt_enabled`) if T3 shows growth from finding #2/#5. If T1/T2 show that the Recents fly drives the growth, the only user-level mitigation is to avoid swiping home from Recents (use the Recents "close" button or back), or to set `lOn` off. | Findings 1–5, 7. Needs substantial architectural changes (snapshot strategy, weak-map design) |
| **One UI Live Blur** | **Disable** while i launcher `lOn` is on (duplicate feature); otherwise keep | It removes Samsung's captured blur bitmaps (good), but duplicates i launcher's `wg*` blur. Minor optimisation (unhook loadClass) |
| **Fluid Motion** | Keep **either** standalone **or** i launcher's embedded copy, not both | Duplicate hooks on `KeyguardSecLegacyUnlockAnimationControllerImpl` |
| **OneGlass** | Keep | Bounded caches; small constant cost |
| **One UI Liquid Glass** | Keep only if you accept SystemUI frame-time cost. Otherwise use **Control Center's** blur stack (they share `BlurSpring`, which already arbitrates ownership) | 16 ms capture loop, UI-thread capture. Needs minor-to-moderate optimisation |
| **Square Widgets** | Keep | No retention; global layout hook costs CPU only (minor optimisation) |
| **iOS Notifications** | Keep | Transient effects; minor optimisation |
| **Control Center** | Keep | Careful resource release |
| **Dynamic Island** | Keep | Capture copies and recycles; SystemUI only |
| **Dressroom Advanced** | Keep | No retention found (most collections are reflection caches) |
| **Fullscreen Player** | Keep | Blur levels recycled |
| **RemoteViews Blur** | Keep | 9 small hooks, no allocations |
| **Now Bar Persist** | Keep | 7 hooks, no graphics |
| **One UI X** | Keep (it does not touch launcher graphics; DexKit bridges are closed) | — |
| **OneUI Settings Hook** | Keep | Settings app only |
| **Disable FLAG_SECURE** | Keep only when needed | Removes secure-layer protection globally. Screen captures done by other modules (i launcher Genie, Liquid Glass, Dynamic Island, Control Center) will then include banking/DRM windows |
| **Hail** | Keep; avoid launching frozen apps from the launcher if it stutters | `Thread.sleep` in the `startActivity` hook |
| **Hide My Applist** | Keep | system_server only |

**Do not use together** (functional duplicates):

- i launcher (embedded Fluid Motion) + standalone Fluid Motion, unless one side's unlock options are off.
- i launcher widget/folder blur + One UI Live Blur. i launcher's copy (`RT.wgApply3` → `wgBlur`, `SemBlurInfo` radius 150) is active whenever `lOn` is on and has no switch of its own. If you keep i launcher's home features, **disable One UI Live Blur**: the visual result is essentially the same real-time blur. Keep Live Blur only if you prefer its squircle folder outline and hotseat-matched radius **and** set i launcher `lOn` off.
- One UI Liquid Glass and Control Center are **safe together**: `BlurSpring` uses a `System.getProperty("dev.codex.blurspring.owner")` handshake, so only one instance acts.

**Modules needing substantial architectural changes:** i launcher (snapshot strategy, weak-map ownership), and Liquid Glass (capture strategy).
**Minor optimisation:** Live Blur, Square Widgets, iOS Notifications, Hail.
**Safe as-is (static view):** OneGlass, Control Center, Dynamic Island, Dressroom, Fullscreen Player, RemoteViews Blur, Now Bar Persist, One UI X, Settings Hook, HMA.

---

## 7. What still needs device confirmation

- Whether the 150 × 7.68 MiB population is **reachable** (leak) or **collectable** (churn). Run T1.
- The real size of the Recents card views on One UI 9 (`dumpsys activity top` / layout inspector), which settles the 9.64 MiB estimate.
- Whether Samsung's `PlayerImpl.reset()` runs for every transition, including interrupted ones (finding #2). Count `PlayerGenieSession` instances in an hprof.
- Whether repeated `semSetBlurInfo` calls (finding #4) grow SurfaceFlinger layers or GL mtrack. Check `dumpsys SurfaceFlinger --list | grep -ci blur`.
- SystemUI's 8,960 Views and 535 MB PSS are outside the launcher focus of this audit. SystemUI-scoped modules (Liquid Glass, Control Center, Dynamic Island, Dressroom, iOS Notifications) are covered in their reports, but no SystemUI-specific unbounded retention was found statically.
