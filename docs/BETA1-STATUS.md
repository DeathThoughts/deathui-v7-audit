# DeathUI 9 · Beta 1 engineering status

**Hold for compatibility and hardware review · 21 December 2026**

[Review branch](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/tree/integration/deathui9-beta1-hardening) · [Offline review runs](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/workflows/eb-beta1-review.yml?query=branch%3Aintegration%2Fdeathui9-beta1-hardening) · [Immutable reference](../references/eb-beta1.json)

| Gate | Result | Next evidence |
|---|---|---|
| A · engineering | BLOCKED | Resolve the eight [VINTF findings](EB-COMPATIBILITY-MATRIX.md) per model with supported interfaces. Complete runtime SKU, APEX, kernel and allocation evidence. |
| B · SM-A556E | Daily use and Night PASS (reported), Bluetooth audio FAIL [over the audio chip](#known-faults-of-the-frozen-system) (reported), gate open | Hima uses DeathUI 9 as their primary ROM, installed with the same steps as the [working SM-A556B](RUNTIME-TEST-MATRIX.md#a556b-working-installation). Confirm the installed image pair and remaining [device checks](RUNTIME-TEST-MATRIX.md#per-model-observations) before sign-off. |
| B · SM-A556B | Boot, Wi-Fi, calls, mobile data, recorded video and Night PASS on the second tester's phone (reported), Bluetooth audio FAIL there with [SSC over the audio chip](#known-faults-of-the-frozen-system), boot FAIL on the first's, HOLD | The frozen pair was read back on both phones. The [working one](RUNTIME-TEST-MATRIX.md#a556b-working-installation) had the full BYI1 firmware restored first: its other four logical partitions equal stock BYI1, and SDK 37 is in effect. Next there: the [device checks](RUNTIME-TEST-MATRIX.md#per-model-observations). On the failed phone an Android 16 identity replaces SDK 37 at init, most probably from its product, which is not yet confirmed ([analysis](A556B-BOOT-ROOT-CAUSE.md)). The [exact-image replay](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/50590403748) keeps SDK 37 with the stock BYI1 product. Next there: the read-only check, then the [product-only test](A556B-PRODUCT-ONLY-TEST.md), prepared and awaiting maintainer approval. It stops on any chain but the failed boot's. |
| C · publication | Beta 1 stays with the testers. The final [public release](AFTERLIFE.md#the-pack) is out: the maintainer posted it on Telegram, with the zip on Google Drive, and reports that it works on both models (26 December 2026). Its BUILD 2 is prepared and corrects [Bluetooth audio](AFTERLIFE.md#bluetooth-headphones) and [USB devices](AFTERLIFE.md#usb-devices-otg) | Confirmed redistribution rights, trusted recovery, immutable downloads and independently verified checksums. A5560 remains unsupported. |

The review changes diagnostics, validation, tests, build safeguards and documentation. It leaves the frozen binaries, main, boot chain, firmware, security settings and live OTA untouched. No ROM has been rebuilt from this branch. The [pack](DEATHUI9-PACK.md) of 22 December has a copy of the frozen system with [four blocks changed](DEATHUI9-PACK.md#the-system-image).

## Known faults of the frozen system

A report of 22 December 2026 led to two faults in the common system: online games fail on mobile data, and apps are closed while there is still room in swap. Both come from the donor and apply to E and B. The [record](GAME-DATA-AND-MEMORY.md) has the causes, the checks and a fix that changes 12 KiB of the image. The maintainer approved it for Beta 1 the same day, and the [pack](DEATHUI9-PACK.md) carries the corrected system. One SM-A556B has run it since then. The frozen reference stays as it is.

A third fault turned up on 23 December 2026 and is **not fixed in Beta 1**: Android compiles its framework again at every start.

- **Cause.** The donor changed two dex files of `framework.jar` and left the code that Samsung had compiled from the old ones. The runtime compares checksums and refuses all of it: `dex file checksum 0x33823df0 does not match checksum 0xd7003057 of external dex file` (the image's own runtime, tried on a computer). `odrefresh` could compile it once and keep the result, but it only looks whether the files are there, and reports `Boot images on /system OK`. The compile profile has the old checksums too, so 6,744 methods of those two files are left out of every such compile.
- **On a phone.** The kernel log of the [failed boots](A556B-BOOT-ROOT-CAUSE.md) shows it. `dex2oat` runs 1.2 s after zygote starts, long after `odsign` is done, and again right after init restarts zygote.
- **Effect.** Every start takes longer, also when only Android restarts. On an SM-A556B with the Beta 1 image it is less than three seconds, which is all the time between the start of zygote and the loading of its classes (`/proc/boot_stat` in the bug report of 23 December). Every process there maps `/memfd:/system/framework/arm64/boot.vdex`, a file that exists only when the runtime compiled the framework in memory at that start.
- **Fix.** Take the old compiled code out of the image, as the [public release](AFTERLIFE.md#the-first-start-is-slower-once) does: the phone then compiles once and keeps it. For Beta 1 that means a new system image, so the maintainer decides.

A fourth fault came with a tester's logs the same day and is **not fixed in Beta 1** either: Bluetooth audio stays silent when the phone's audio chip encodes it with SSC, the codec of Samsung's earbuds.

- **Evidence.** On the SM-A556B the earbuds' own log shows no opened stream in 27 minutes of SSC over the chip, and 12 in 31 minutes of SSC in software. The [record](RUNTIME-TEST-MATRIX.md#ssc-over-the-audio-chip-is-silent) has the numbers, the limits and a test without root.
- **Until then.** Choose AAC in the developer options. The switch *Disable Bluetooth A2DP hardware offload* there brings the sound back on both models, as the maintainer reported on 26 December 2026.
- **Cause.** The donor's system announces the headphones to the audio driver with names that the driver of the A55 does not know.
- **Fix.** [BUILD 2 of the public release](AFTERLIFE.md#bluetooth-headphones) sends the old names too, and has that switch on by default. For Beta 1 it would mean a new system image.

A fifth fault is in the same bug report and is **not fixed** in Beta 1 or in Experimental 1: every start waits 75 seconds for a Knox Guard service that the A55 does not have. [Experimental 2](AFTERLIFE.md#no-knox-guard) does not start Knox Guard any more, and [an SM-A556E](AFTERLIFE.md#on-a-phone) has shown that the service is gone.

- **Evidence.** On the SM-A556B a start takes 109 seconds from the kernel to `bootcomplete`, and `StartKnoxGuard` takes 75.3 of them (`/proc/boot_stat`). It took just as long in an earlier start, whose kernel log has the same line.
- **Cause.** The donor's `services.jar` looks for `vendor.samsung.hardware.kg30.ISehKg30/default` (`KnoxGuard30VendorController`). The stock vendors of both models only have the older `vendor.samsung.hardware.tlc.kg.ISehKg/default`. The call that looks for it waits without an end. `KnoxGuardNative` gives up on it after 25 seconds, three times in a row. Then `knox.kg.state` is `Error`, and the start goes on.
- **Effect.** The slow start. It has to be the same on the SM-A556E, which has this system and no such service either, but no log shows it yet. The threads that wait never end: after 22 hours Android was still asking for the service three times a second. The app of Knox Guard does not run either: SELinux finds no context for its user ID, so its process dies each time that Android starts it.
- **Fix.** On 23 December 2026 the maintainer asked for Knox Guard to be taken out. Beta 1 stays as it is.

A sixth fault was found on 26 December 2026 and is **not fixed** in any build up to the public BUILD 1: USB sticks, mice and keyboards get power and nothing else.

- **Cause.** The system tells the USB driver with a word whether the phone is locked, and the driver of the A55 only takes a number. It stays in the state of the start and blocks every device ([details](AFTERLIFE.md#usb-devices-otg)).
- **Evidence.** The bug report of the SM-A556B of 23 December has the refused writes, and two logs of 26 December have the block itself.
- **Fix.** [BUILD 2 of the public release](AFTERLIFE.md#usb-devices-otg) writes the number. Beta 1 stays as it is.

## A556B boot report

On 17 December the maintainer relayed a failed boot on a physical SM-A556B. The Android logo faded before the tester reached a usable UI. The subsequent BYI1 recovery readback matches the exact shared system and regional B vendor. **Do not distribute this candidate for B.**

BootCheck also matched the BYI1 reference for ODM and both DLKM partitions. Product has a larger allocation and remains unidentified. The tester confirmed forcing a restart to enter recovery. A separate [bootchecker R2 restart](RUNTIME-TEST-MATRIX.md#a556b-reset-timeline) followed repeated resets. The initial failure is still unknown.

In the later attempt init replaced the donor build with A556BXXSIDZI3 and SDK 37 with 36 before the manual reset. The log omits the file name. AOSP's load order makes product's property file the most probable source, which is not yet confirmed ([analysis](A556B-BOOT-ROOT-CAUSE.md)). The [exact-image replay](../.github/workflows/a556b-identity-replay.yml) checked the failed system and B vendor with the stock BYI1 product. [Run 50590403748](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/50590403748) kept SDK 37: the BYI1 product's file holds only product-scoped identity. The versioned [B partition plan](../references/eb-a556b-plan-v1.json) now requires the model's own BYI1 product. The [CosmicUI comparison](EB-COMPATIBILITY-MATRIX.md#cosmicui-a55-comparison) matched all 43 regional files per model. Replaying both BYI1 XML selections still returned INCOMPATIBLE.

On 20 December a private kernel log arrived from a second tester's SM-A556B with the same image. Both of its boots stopped in first-stage init. The top-level vbmeta was Samsung-signed with verification on, and verity for `/system` could not be set up: the frozen system has no AVB footer. Neither boot read a property file, so the log says nothing about product. The first tester's failed boot of 17 December had run with verification disabled and Magisk. The second tester later described the installation behind those two boots: the BYI1 firmware, the frozen pair flashed with TWRP, the stock boot and Samsung's own vbmeta. The [analysis](A556B-BOOT-ROOT-CAUSE.md#second-kernel-log-20-december) compares the two chains. The product-only kit now stops on any chain but the failed boot's, and never writes vbmeta.

The same phone reached a usable DeathUI 9 later that day, after the full BYI1 firmware was restored in Odin. On 21 December the tester read `system` and `vendor` back from the running phone: both equal the frozen pair. Its product, ODM and both DLKMs equal stock BYI1, and SDK 37 is in effect. The maintainer also relayed that calls, mobile data, Bluetooth audio and recorded video work there without bugs. For Bluetooth audio a log of 23 December [shows otherwise](#known-faults-of-the-frozen-system). The candidate therefore runs on an SM-A556B, and the first phone's failure comes from something outside these two images. See the [working installation](RUNTIME-TEST-MATRIX.md#a556b-working-installation). Lifting the hold for B is the maintainer's decision.

The three earlier private logs cover OrangeFox R12.0_8. Recovery selected the BYI1 TEE set, initialized KeyMint, mounted data and installed the device-encrypted key. Its later user unlock failed. That sequence cannot establish the Android boot failure. The [investigation](RUNTIME-TEST-MATRIX.md#a556b-boot-investigation) records separate stages, evidence gaps and a read-only check. Preserve the current state. No TEE, encryption or firmware change is justified by these logs.

## A556E field report

On 17 December 2026 the maintainer confirmed that Hima uses DeathUI 9 as their primary ROM on the SM-A556E. This supports everyday usability on that device. The duration of use and any interruptions are unknown. Keep the current E configuration as the reference while investigating B separately.

On 16 December 2026 the maintainer relayed Hima's successful use of the latest system on an SM-A556E, specifically including the camera at night. The latest shared system in the repository is the camera consolidation at `ec0d526e`. Keep its camera files unchanged. The earlier low-light crash was absent in the reported use. Reopen that investigation if the problem returns.

The report came without logs. It establishes a user-visible result. The test time, CSC, tester-side system and vendor digests, and any local file changes were not recorded. The frozen reference identifies the original build and retains its original hardware fields. Track later [observations](RUNTIME-TEST-MATRIX.md#per-model-observations) separately. The next priority for E is field coverage of calls and data, audible Bluetooth after reconnect, hotspot traffic and saved video playback. The B failure requires independent investigation.

## Completed offline checks

Both [vendor images](EB-COMPATIBILITY-MATRIX.md#frozen-vendor-readback) passed full digest and content comparison. In each, only the expected SGPU file differs from stock. The five additional interface gaps are backed by init and ELF evidence on both models. The full runtime collector now distinguishes five more regional files and checks the base audio policy actually reported on the older E device. Replaying three older E policy dumps through the new filter reproduced a declared A2DP port with no Bluetooth device listed as available. No result from this check establishes current audibility or B hardware support.

## New evidence from the A55 reference

The SM-A556E stock package identifies itself as A556EXXUIEZJ1 across system, product, vendor and ODM. It is an Android 17 / One UI 9 **reference only**. Keep the physical E on A556EXXSABYI4 and B on A556BXXSABYI1. The [unchanged framework comparisons](EB-COMPATIBILITY-MATRIX.md#one-ui-9-stock-control) leave seven findings on E and eight on B, including a new B-specific SEM mismatch. A blanket replacement cannot clear Gate A.

[Read-only verification of the frozen ZIP and images](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/49701519441) verified the package, all three image hashes, 25 added files and 11 vendor providers or GPU files on each model. Seven of the eight camera libraries equal the A55 reference at identical paths. The adapted AIQ is different. Use the [controlled camera protocol](CAMERA-PROVENANCE.md) before changing that input.

The [second read-only inspection](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/49704031236) verified the three SwIsp models on each vendor and an exact EZJ1 match for the separate system LocalTM map. Reserve the [short Night protocol](RUNTIME-TEST-MATRIX.md#short-low-light-test) for a recurrence or a controlled comparison. The successful observation cannot identify the active processing path.

## Which build is which

1. [Original system inspection](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/49454859750) records the 1.0.5 base `f35c48bd…dec0a64` on donor S741BXXS3AZK1, SDK 37. Hima's 1.0.7 system was a separate comparison.
2. [Matrix-only build](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/49595924778) records `f480bcec387c51a198f1be86b0bc29574bdf66fb7a1512c5a1c0ae4d03d2118e`. Hima's older E report says `f480bcec…18b3`. The attached flash log contains no full digest and the live matrix hash alone cannot identify the entire image. Preserve that report as earlier device evidence. The missing discriminator is the exact old tester-side system file digest or its verified readback record.
3. [Frozen camera consolidation](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/49648289587), job 152913702435 at `ec0d526ee1892f099b53f2ec78ca54207ed04642`, contains the common system `a77ef04c…9006081`. Its authenticated-by-digest validation ZIP records 7,538 filesystem entries and an empty diff against the plan. The [25 additions and one property edit](CAMERA-PROVENANCE.md) do not establish a version upgrade or hardware success. Use the [full checksums](BETA1-RELEASE-DRAFT.md) for identification.

Hima's earlier E report describes a roughly 100-second boot, ADB access, SELinux Enforcing and working client Wi-Fi. Its auto table has 4 PASS, 2 WARNING, 19 NOT TESTED and 0 FAIL. The checker was unavailable (127), the APEX capture failed (1) and the Windows summary was reconstructed. The current review independently exercises Windows native Python with Git Bash and Linux using synthetic device responses. Hardware observations stay separate.

## Reproduce the non-device checks

From the repository root, using Python 3.11+ and Bash, run only the steps for which the pinned inputs are available.

```bash
bash -n tools/validate-eb-runtime.sh
python3 -m unittest discover -s tests -v
python3 tools/eb_release.py
# Linux with GNU readelf and fsck.erofs from the pinned 1.8.6-1 package.
python3 tools/audit_eb_vendor.py --images "$VENDOR_DIRECTORY" --layout "$VENDOR_LAYOUT" --fsck "$FSCK_EROFS" > vendor-check.json
cmp vendor-check.json references/eb-vendor-check.json
python3 tools/compare_eb_reference.py
# Run with the pinned AOSP tool directory and stock_E.zip, stock_B.zip, base.zip and validation.zip.
LD_LIBRARY_PATH="$PWD/hosttools/lib64:$PWD/hosttools/lib" python3 tools/replay_eb_controls.py --inputs "$EVIDENCE"
python3 tools/compare_eb_reference.py --archives "$STOCK9_REPORT" "$COMPARISON_REPORT" --providers "$PROVIDER_REPORT"
python3 tools/eb_release.py --validation "$VALIDATION" --base "$BASE_REPORT" --stock "$PARTITIONS" --layout "$VENDOR_LAYOUT" --stock-E "$E_CONTROL" --stock-B "$B_CONTROL" --vintf "$HAL_REPORT" --dropin "$REPORT/missing-fixes"
python3 tools/build-eb-camera-consolidated.py --payload "$PAYLOAD_ZIP" --check-payload-only
python3 tools/audit_eb_camera.py --tuning-zip "$PAYLOAD_ZIP"
python3 tools/audit_eb_camera.py "$REPORT/missing-fixes" --feature "$PORT_XML"
```

The expanded suite includes the [standalone low-light protocol](RUNTIME-TEST-MATRIX.md#short-low-light-test), its ZIP, log filtering, host image identity and tuning checks. The optional report comparison takes the original private reference and replay evidence ZIPs followed by the public frozen [provider report](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/49701519441/artifacts/16956130670). The [extended report](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/49704031236/artifacts/16956357609) is also accepted with its own pinned SHA-256 for tuning verification. The comparison verifies the exact findings and binary bindings without writing firmware. The archived report checks, private payload, readelf dependency audit and camera XML replay also passed. The first [cross-platform review run](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/49672133378) exercised the initial 17 tests and reproduced checker exit 65 on E and B. Use the review branch's latest run for the expanded suite. CI success describes reproducibility only.

The evidence inputs above are the unmodified validation ZIPs listed in `evidence` in the reference. The stock partition report comes from the integration project. The optional private layout input is the untouched vendor inventory ZIP from integration run 49439340672, artifact 16832008821. Its digest is pinned separately in `tools/eb_release.py` and verifies the ten original vendor files, three SwIsp models, five regional files and four additional audio files per device. The other report IDs are from this repository. The release checker uses a closed v1 schema, rejects duplicate keys, and verifies the SHA-256 of the entire LF-normalized reference. Shared system and package records are distinct. Profiles bind the exact firmware, original seven partition references, corrected vendor and per-model hardware status. The camera map pins paths, provenance, sizes and dynamic dependencies. A new build needs a new reference and reviewed digest, never an edit to the frozen identity.

The one-time provider job independently verified the 7.64 GB package and extracted images. Automatic jobs use the compact evidence. The large inspection workflow is now manual only. If an authorized cached copy exists, run `python3 tools/eb_release.py --package "$FROZEN_ZIP" --images "$EXTRACTED_FROZEN_DIRECTORY"` against its unmodified contents. This checks the archive, companion files, internal checksums, EROFS headers, sizes and image hashes. The stock size reference is only a ceiling for review. Actual logical partition capacity must be measured independently.

## Build and release decisions

- The review workflow runs only synthetic tests and hash-pinned diagnostic replays on push. It caches the official tool archive, compares exact findings and retains small reports. Its compatibility job must fail if a required checker or input is missing. The stand-alone runtime collector instead records unavailable tools in its report.
- The matrix and camera image workflows on this branch require manual dispatch. The camera job checks the exact private payload, original base and vendor inputs and pinned EROFS 1.8.6-1 binaries before building only the common system. It compares full filesystem metadata on readback. Image output names include run and attempt. Reusing pinned tools alone does not establish byte-for-byte reproducibility of a new build. These build steps were inspected and fixture-tested only.
- Keep Hima's result attached to the latest reported E system. Prioritize the outstanding regional, connectivity and recording checks. For a new build, obtain separate approval for **one** consolidated offline run with reviewed changes and a fresh identity. No publishing, flashing or live OTA follows from that approval. See [internal release draft](BETA1-RELEASE-DRAFT.md).
