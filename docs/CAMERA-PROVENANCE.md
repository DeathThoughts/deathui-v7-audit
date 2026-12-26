# Camera and Gallery evidence

**SM-A556E and SM-A556B · Night PASS by tester report.** The B result comes from the [second tester's phone](RUNTIME-TEST-MATRIX.md#a556b-working-installation), 21 December 2026. The frozen system at `ec0d526` contains all 25 proposed files, 27,159,070 bytes total. Each appears as an addition with an empty prior hash in the [validation artifact](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/49648289587/artifacts/16932821383). No existing library was replaced. The only other file change is `system/build.prop`. Its recording setting is `debug.stagefright.c2inputsurface=-1`. The previous and resulting hashes are in [the reference](../references/eb-beta1.json) under `camera.build_prop`.

## How the files were traced

The original report and the repacked attachment differ at the ZIP level. All 81 regular member paths and SHA-256 values agree after removal of the top folder. The 25 entries in `DROP-IN-SHA256SUMS.txt` agree in size and digest with the extracted files. The 28 private parts at `7a4a375d1511491e5e1bd7369d16d9c9f27d3d32` reassemble to the pinned ZIP. Its internal checksums and every validation-plan digest agree. The public review contains no firmware or device logs.

The [machine-readable inventory](../references/eb-beta1.json) under `camera.files` records **each full path, size, SHA-256, origin, component, ELF ABI, Android note and direct dependencies**. Each of the following groups was matched in full.

| System location | Count | Best established origin | Expected use and limits |
|---|---:|---|---|
| `lib64/libAIQSolution_MPI.camera.samsung.so` | 1 | Tester-adapted donor | Night processing entry point. Three absolute engine paths point into system. |
| `lib64/libLocalTM_pcc*`, `libMultiFrameProcessing30*`, `libSwIsp_*` | 6 | Tester reports stock A55 | Local tone mapping, multi-frame pipeline, tuning, SNAP wrapper and software ISP. Exact source SKU/build not authenticated. |
| `lib64/libhigh_dynamic_range.arcsoft.so` | 1 | Tester reports stock A55 | HDR. Verify `libmpbase.so` in the consuming namespace. |
| `etc/hdeath/vendor_overlay/etc/aip/config/` | 13 | Tester supplied, exact upstream unknown | Three empty timestamp files, map and nine JSON files. Front flash-on and flash-off hashes match. Keep distinct names. Sensor choice and tuning necessity remain open. |
| `etc/hdeath/vendor_overlay/etc/petdetector/studio_pd/` | 3 | Reported S741BXXS3AZK1 donor | Thresholds, model information and TFLite weights match all three hashes in `scripts/hima_media.sh` at integration commit `93e7387`. |
| `etc/init/hdeath_vendor_overlay.rc` | 1 | Tester init rule | Read-only overlay at post-fs. Its mount covers `/vendor/etc`. Check lower-layer files remain visible on each model. |

New files are root-owned 0644, new directories 0755. Libraries use `system_lib_file`, init and overlay parents use `system_file`, and AIP and pet-detector subtrees use `vendor_configs_file`. The original filesystem comparison had zero missing, extra or different entries against its plan. Verify effective labels and visibility with SELinux Enforcing on hardware. No change to camera permissions. Exclude `libsmart_cropping.camera.samsung.so` due to the earlier SystemUI crash report.

## What binary inspection establishes

All eight objects are little-endian ELF64 AArch64 shared libraries with matching SONAMEs. The Android identification notes report API 24, 26, 29 or 33. The inspected system is API 37. Lower note values do not establish access to private libraries, exported symbol versions or Binder compatibility.

- The AIQ object contains exactly one absolute path per engine for LocalTM, MultiFrameProcessing30 and SwIsp_wrapper_v1. Reversing those three prefix substitutions **in memory** yields the tester's stated donor digest `9fdd70377d3995c295b8285a4ebe752605d54090bb2dc383fca0c38128d12599`. This corroborates a hybrid composition. Authenticating the upstream donor still requires its original independent manifest.
- MultiFrameProcessing30 directly needs its SNAP wrapper and Tuning library. Name intersections with their exported dynamic symbols are 1 and 0 respectively. SwIsp_wrapper_v1 needs SwIsp_core and matches 12 names. An empty intersection cannot justify deleting a dependency. Constructors and runtime lookup may still matter.
- The SNAP wrapper and SwIsp_core both need `libsnap_aidl.snap.samsung.so`. Compare the actual loader namespace, provider version and service transaction during capture. The [SNAP v2/v3 finding](EB-COMPATIBILITY-MATRIX.md) warrants investigation. Its role in the crash remains unproven. Check the remaining external providers from the inventory, including libion, libutils, libutilscallstack and libjpeg. The snapshots do not establish the linked process's effective namespace.
- The six BYI1 reference components in [the stock report](../references/byi1-system-reference.json) match the E references. The inspected port retained the three SRIB/OpenCV libraries and VNDK 34. This does not authenticate the separate Night engines. The regional camera HALs differ.

## Regional binaries and service evidence

The E and B build inventories in integration run 49439340672 record the same size for both `vendor/lib64/hw/camera.s5e8845.so` files (6,230,920 bytes). Their SHA-256 prefixes are `1769a295b0a7` for E and `0e3a73420b66` for B. The signed UniHAL APEX and the SNAP service match between regions. A signature or size check of one component cannot identify the other. The updated diagnostic checks the complete file digests from the appropriate profile.

Both device manifests declare ISehSnap v2. In both archived ELF reports, the actual SNAP service directly needs `vendor.samsung.hardware.snap-V2-ndk.so`. That supports the provider version independently of XML. The direct dependency of two Night components is a different library, `libsnap_aidl.snap.samsung.so`. Its visibility in the loading process and its negotiated transactions remain unverified. Both old vendor trees list `libmpbase.so`. A vendor path alone does not establish that the system HDR library can load it.

## A556EXXUIEZJ1 comparison

The [stock comparison](../references/eb-stock9-control.json) establishes byte equality at the exact system library paths for all six Night engines and the HDR library. The eighth library, `libAIQSolution_MPI.camera.samsung.so`, is 995,048 bytes in the candidate and 862,272 in EZJ1. Both have the same four direct dependencies. This does not establish equivalent engine loading. The A55 stock feature XML differs from the port and still identifies macro camera 60.

A same-name search outside the eight libraries found an empty timestamp under `system/saiv/localtm` and a 1,133-byte tuning map. The candidate overlay map is 2,416 bytes at a different path. The empty file has no useful provenance signal. The other 15 names were absent in the inspected trees. This search did not inspect every embedded archive, runtime mount or private camera namespace. No overlay configuration was replaced.

[The frozen provider audit](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/49701519441) found both `CreateSnapSession` and `DestroySnapSession` in the system SNAP client exports. The MultiFrame wrapper and SwIsp core each import both. The client needs the v3 NDK library. The system v3 and vendor v2 SNAP NDK files match the corresponding EZJ1 hashes across the frozen images. GNSS v3, SysInput v2 and Bluetooth Audio v2 vendor interface libraries also match. This rules out those two missing static export names in the checked client. Actual namespace binding and Binder calls on Hima's device remain unknown. The HDR library shares six imported symbol names with each of the two distinct system and vendor libmpbase providers.

The next controlled comparison should keep the same model, regional vendor, lens, lighting, mode and scene. If the failure returns, record the failing stage and save result. Where available, compare the failing node, selected provider, unresolved symbols or transaction errors. If Hima already tried a variant, identify exactly which AIQ and tuning files changed, with full digests, before attributing any improvement. Do not replace the seven equal binaries on speculation.

## Tracing Night processing

The AIQ binary names `/vendor/etc/aip/config/`. The **64 unique keys** in the supplied map resolve to five JSON names. Each is present in the exact overlay directory. The AIQ binary contains ten distinct PCC JSON names. The five names absent from the additions concern front 3LU, front IMX874 or tele2. No rear 1× observation links any of them to the reported crash. This check establishes file coverage only. Sensor selection and live namespace visibility still matter.

LocalTM also names `/system/saiv/localtm/pcc_tunefile_map.txt` and `/system/saiv/localtm/pcctune.dat`. Treat this as a separate lookup. A LocalTM fallback message could precede a successful save. Compare it with a good-light control and the actual capture stage. SwIsp names three denoising models under `/vendor/etc/saiv/swisp_1.0/db/`. Their SHA-256 values agree across the two archived layouts. The [short test](RUNTIME-TEST-MATRIX.md#short-low-light-test) checks those paths through the live filesystem with the overlay active.

The [frozen image inspection](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/49704031236) verified all three SwIsp files on both vendors. The 1,133-byte LocalTM map in the frozen system matches the EZJ1 map exactly (SHA-256 `f7962d15b5335cc23102392dd7687c7d713010fb27355756bc94447620fa61ec`). The different 2,416-byte overlay map coexists with it. Replacing one with the other would conflate two distinct lookups. The default `pcctune.dat` was not a regular file at the exact system path checked. The stock inventory did not test this fallback path. Its necessity remains unknown.

The same run found libion, libutils, libutilscallstack, libjpeg and libcutils directly under `system/lib64`. It found neither `libudc_pcc.camera.samsung.so` nor `libObjectDetector_v1.camera.samsung.so` as regular files directly under the inspected system, system_ext and regional vendor lib64 roots. Names from an engine do not establish that these optional paths ran. Check for matching markers in repeated failures before expanding the lookup to other locations.

The diagnostic reports loader, configuration, node 2710200, SNAP and post-processing markers separately for each trial. An absent marker cannot rule out a fault. Preserve the same pair for repeated observations, distinguish changes from missing permissions, and confirm the relevant component before testing a change.

## Reproducing the configuration

The original [1.0.5 source](https://github.com/DeathThoughts/deathui-v7-audit/tree/5397e0f96f72a70f682f25441e42935a47e338a1) applies `patch_image_config` from its own `tools/patch-byi4-camera.py` to the stock XML and its `inputs/a55-camera-uhd60.xml`. Replaying this pure transform produced 18,657 bytes, SHA-256 `3b442ad4e04be0383b0132879124ef633a4e27f5102e3d4608dd81fc7e08d488`. This matches inspection run 49454859750. The two later change lists leave the XML untouched. Both stock and reproduced XML have one rear macro ID, **60**. Front/rear UHD60 rows, HDR flags and processing switches differ from stock. These settings cannot establish actual capture capability.

With the private extracted report and the exact XML available, run the following read-only checks on Linux with Python 3.11+ and GNU readelf.

```sh
python3 tools/audit_eb_camera.py --tuning-zip "$PAYLOAD_ZIP"
python3 tools/audit_eb_camera.py "$REPORT/missing-fixes" --feature "$PORT_XML"
python3 tools/build-eb-camera-consolidated.py --payload "$PAYLOAD_ZIP" --check-payload-only
```

## Field result and remaining coverage

On 16 December 2026 the maintainer relayed a successful Night result from Hima on the SM-A556E with the latest system. No logs accompanied the report. Keep the current camera chain. A successful shot alone cannot identify a particular engine, prove why the earlier crash stopped or establish image quality. The [device matrix](RUNTIME-TEST-MATRIX.md#per-model-observations) records the limits of this result.

Hima's SM-A556E older system recorded a fatal PostProcessThread exception in SuperNightNodeChainComposer, node 2710200. Separate tester captures show missing AIQ, then a missing vendor-side multi-frame engine with donor AIQ alone, then engine initialization and saved photos in a hybrid trial. Earlier reports described a low-light crash on two versions. Those observations predate the latest successful trial and lack a matched before/after comparison. Leave the processing chain unchanged.

The earlier Gallery test opened the model. WhatsApp initially logged EGL surface failure and recorder stop -1007. Hima's earlier property trial recorded WhatsApp video tracks of 60 and 64 frames, and Telegram encoder startup. Playback, audio sync, reboot persistence and normal Samsung Camera behavior need separate checks.

For the next controlled run record the physical model, CSC, image hashes, exact changes and local test time. Repeat the same lens, lighting and subject with Auto, Night and Super Night separately. Review save completion, image quality and subsequent launches. Preserve only sanitized CameraService status, node ID, failed library or symbol name, provider and error codes. Keep photos, device identifiers and full logs private. Use [the runtime checklist](RUNTIME-TEST-MATRIX.md) for Gallery and independent app playback.
