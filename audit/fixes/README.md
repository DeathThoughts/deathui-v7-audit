# Xposed memory fixes for One UI Home and SystemUI

Experimental builds for the SM-S911B Android 17 audit. This directory is the patch source. Supply the five matching APKs from the 2026-12-05 archive. The build checks [the original SHA-256 list](../apk_sha256.txt) first. It does not need the device logs. No module binaries, private signing keys or handset data belong in this repository.

## What changes

| Package and input version | Changes | Check on the phone |
| --- | --- | --- |
| com.glass.ios27tilt 1.0-Alireza | Weak folder bindings, detach cleanup, weak player and pose references, snapshot bounds and animator cleanup | Repeated Recents → Home, interrupted gestures, icon visibility, folder effects after reattachment |
| dev.codex.oneuiliquidglass 2.8.0-livebackground-test2 | Async shade opening, reduced sampling, idle eviction | First frame, quick open/close, lock screen, tint and blur on moving backgrounds |
| dev.flexy.fluidmotion 0.1.0 | Shares ownership of the two unlock hooks with the patched launcher | Unlock to Home and to an app, standalone shade fly-in |
| dev.codex.iosnotifications 0.14-header2 | Shares the last blur effect across consecutive frames in the same 2 px radius bucket. Drops it at reset | Long press, cancel and dismiss. A newer module may have other features |
| com.monotonnoe.oneglass 8.93 | Caps prepared wallpaper entries at five instead of ten. Keeps the existing eviction callbacks | Frequent wallpaper changes can cause more cache misses |

### Launcher lifetime

* Each folder icon owns a binding through its attach listener. The global index has weak keys and weak binding references. Detaching the icon removes the entry immediately. The main queue removes only that binding's two decorative siblings after detach dispatch. A later binding stays intact.
* A reusable Genie frame no longer strongly owns its player. Pose foreground and background views also use weak references. Accessors reuse references while the target stays the same. The apply hook drops transient update info and the staged pose before restoring the previous thread-local frame. Reset releases bitmap, shader and paint references after invalidating work in flight. The nominal capture short side changes from 540 to 480 px with the stock scale clamp preserved.
* Each visible neighbouring Recents card records at its accumulated scale or half the original linear resolution, whichever is smaller, with a 540 × 1170 cap in either orientation. Canvas scaling preserves the original clip and layout coordinates. Off-screen cards are skipped. Normal completion, cancellation and replacement release overlays and clear static references. The previous 1200 ms restore tasks are removed. Shared thumbnails are never forcibly recycled by this change.
* On a 1080 × 2340 source with 4 bytes per pixel, one neighbouring snapshot changes from 9.64 MiB to at most 2.41 MiB before stride and allocator overhead. This is a pixel budget, not a measured PSS reduction. The number of visible cards varies. EGL, Graphics and hardware bitmap counters overlap.
* The widget blur path respects the original Live Blur marker. The glow remains separate. When both patched unlock modules are active, the first enabled installer in a process claims each common hook. A disabled embedded uFly or uZoom does not claim it. Standalone ShadeFlyIn remains independent. With a stock copy of either module, use a single unlock provider.

### SystemUI

Opening now submits through the existing capture thread and its in-flight guard. While shade height changes, the minimum interval is 50 ms, returning to 250 ms after 180 ms without movement. This changes backdrop sampling only. The display scale changes from 0.5 to 0.375 on each axis. The original layer exclusion, retry and capture error handling stay in place.

After closing, a two-second idle callback clears the last capture reference and renderer state cache. Visible lock-screen consumers may request another frame and rearm expiry. A quick reopen cancels expiry. The previous post-close refresh no longer runs. Check the first frame and sharpness on actual hardware.

## Build locally

The repository holds an audit, with no original app projects. The build patches exact methods and compiles small Java helpers into the affected DEX files. The declarations under `stubs` are compile-only. Java object lifetimes, UI callbacks and graphics caches are the targets. A native rewrite would still have to handle these Android objects.

Tested with Python 3.12, Java 21 (including keytool) and the following jars in a tools directory. Bring your own trusted copies.

| Local name | Tool |
| --- | --- |
| apktool.jar | Apktool 2.12.1 with Android smali/baksmali 3.0.9 |
| ecj.jar | Eclipse compiler 3.37.0 |
| r8.jar | R8/D8 8.3.37 |
| android.jar | Android API 16 compilation library or newer. A compile-only overlay declaration is used for API 16 |
| signer.jar | Uber APK Signer 1.3.0 with com.android.apksigner.ApkSignerTool |

From this directory, with `APKS` pointing to the extracted `APKs` directory and `TOOLS` to the jars, run

```sh
python3 tests/run.py "$TOOLS/ecj.jar"
python3 build.py --apks "$APKS" --tools "$TOOLS" --out ./ram-test
```

Use `--only com.glass.ios27tilt` to build one module. By default each build generates an ephemeral test certificate. A fresh certificate cannot update an existing package with a different signer. For repeat installations with your own signing identity, pass `--keystore /path/to/your.p12 --alias your-alias` with the store and key password in `STOREPASS`. Keep signing material outside the repository. Use a new output directory.

The build checks input hashes and signatures, DEX headers, class inventories, full re-disassembly, archive contents, CRCs, 4-byte alignment and 16 KiB alignment of uncompressed native libraries, Xposed entry points and both v2 and v3 signatures. It checks the normal SDK range and forces the verifier to exercise v2 from API 24. Six repeated status-icon classes are present in the unmodified launcher DEX 1 and 4. The two duplicate field declarations for glN and icP in RT are normalized by baksmali. The build preserves the original manifest, resources and untouched DEX payloads.

## Validation

The Java tests exercise the actual helper sources with fake Android components. They cover capture sizing, offscreen cards, repeated detach/rebind, weak reachability without detach, interrupted animations, callback coalescing and cache expiry. They cannot verify ART, LSPosed or Samsung rendering. The original audit represents the baseline only.

Follow [the device checklist](LEIA-ME.txt) for installation, rollback and an optional read-only comparison. The scripts use the package hashes in the parent directory or a copy next to the scripts. The original [runtime validation notes](../runtime-validation.md) contain additional experiments. No forced GC, process restart or global system setting is required by the included measurement script.
