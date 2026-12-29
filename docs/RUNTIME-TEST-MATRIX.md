# Read-only E/B test protocol

For a failed boot, use the [A556B incident protocol](#a556b-boot-investigation) below. The ordinary runtime and low-light checks require a running Android system.

Use the runtime checks only on already authorized equipment with an existing ADB connection. This document grants no installation approval. Confirm the physical model and region independently. The donor system model property may identify the donor. Check the supplied system and vendor image files against the [frozen reference](../references/eb-beta1.json) and record the provenance of the actual installed pair. The tool checks selected live files and properties. It never reads whole device partitions.

## A556B boot investigation

**17 December 2026 · B tester · SM-A556B · A556BXXSABYI1 · FAIL (reported), HOLD.** The tester saw the Android logo fade before reaching a usable system and reported flashing vendor. The next device state, exact attempt time, CSC and intervening changes are unknown. Recovery reports a BYI1 bootloader. A later readback confirmed the installed candidate pair. There is no matched baseline for a regression verdict.

| Private evidence | Observation | Scope |
|---|---|---|
| Recovery log 1, 688 and logcat 73 | OrangeFox R12.0_8, BYI1, first-stage mount skipped in recovery mode | The supplied logcat starts in recovery. The kernel excerpt overlaps this session. |
| Logcat 3528, 3577, 3585, 4123 | Recovery read Android 17 properties, copied the BYI1 compatibility TEE set, completed preparation and initialized SKeymint | This describes recovery only. |
| Recovery log 159–173 and logcat 4305, 4465 | Initial raw data mount attempts failed. Metadata decryption succeeded, F2FS mounted on the mapped device and the user 0 DE key was installed. | The early mount messages precede success. |
| Logcat 4578 and recovery log 178–193 | OrangeFox found no working CE key during automatic unlock. Its fallback could not read secdis and reported a user 0 decryption failure. | The [Android storage model](https://source.android.com/docs/security/features/encryption/file-based) permits Direct Boot with CE locked. No conclusion about user credentials, data corruption or Android's cause of failure. |
| Logcat 4596–4615, 5198–5233 and recovery log 1569–1578 | Earlier EROFS mounts succeeded. Later recovery opens failed for system, product, ODM and both DLKM mappings. Vendor still mounted. | Treat unavailable logical mappings as missing evidence. Do not recreate them. |

The displayed system size of 6,131 MB and vendor size of 579 MB cannot authenticate the pair. Both candidate vendors display as 579 whole MiB and have root NID 36. Product showed 1,917 MB, while the archived BYI1 product file is 1,885,954,048 bytes (about 1,799 MiB). The recovery display, filesystem size, logical allocation and archived file length can differ. Check exact bytes before assigning a cause.

**Preserve existing evidence.** The tester confirmed forcing a restart to enter recovery. Keep this separate from the automatic restart below. Do not reboot to obtain logs, repeat the flash, format data, wipe metadata or substitute trusted components. Keep raw files private. No PIN, keys or personal identifiers are needed.

Maintainers can run `python tools/pack_eb_boot.py DeathUI9-BootCheck.zip` from this branch. On a PC with Python 3.11+, keep the ZIP intact. Choose only the applicable checks.

- `python DeathUI9-BootCheck.zip --adb` requires one already authorized A556B in OrangeFox on BYI1. The [reader](../tools/eb_boot_check.py) checks recovery first and filters existing [ramoops records](https://docs.kernel.org/admin-guide/ramoops.html) and legacy last_kmsg on the phone. It never enters recovery, changes settings, mounts filesystems, requests credentials or reads private storage. Only the allowlisted logical system, vendor, product, ODM and DLKM nodes are eligible for an on-device SHA-256. The active slot, mapped name and exact known length must agree. An unavailable mapping or different length leaves identity unresolved.
- `python DeathUI9-BootCheck.zip --logs a556b-pstore` checks saved files locally without ADB. Recognized names include console, dmesg and pmsg ramoops files, last_kmsg, recovery.log, dmesg.log and logcat.log. Each file retains its own marker positions. Compressed or binary records may yield no usable markers. Verify the session before attributing any signal to Android.
- `python DeathUI9-BootCheck.zip --images DIR` checks original PC files against the pinned system and B vendor hashes. Host file checks cannot establish installed identity. Combine options when appropriate.

Review only the new `BootCheck-*.json` before sharing privately. Exit 2 marks incomplete or unexpected evidence. Exit 0 describes collection only. The automated boot field stays NOT TESTED. The manual result below remains FAIL. A missing panic marker cannot rule out a crash. Correlate a relevant earlier trace with the physical outcome and exact image provenance before changing the port.

**20 December 2026 · second B tester · SM-A556B · A556BXXSABYI1 · FAIL (first-stage init), HOLD.** The maintainer relayed a private `last_kmsg` from another tester's phone with the same image, and does not know what else was flashed. Both boots stopped in first-stage init: the Samsung-signed top-level vbmeta had verification on, verity for `/system` could not be set up, and init panicked. No property file was read, so this report says nothing about product. The [analysis](A556B-BOOT-ROOT-CAUSE.md#second-kernel-log-20-december) has the lines. Ask the tester how the phone was installed. Do not change vbmeta, init_boot or vendor_boot to collect evidence. The tester later described it: the BYI1 firmware, the frozen pair flashed with TWRP, the stock boot and Samsung's own vbmeta. The phone [works since it was installed again](#a556b-working-installation).

## A556B working installation

**20 and 21 December 2026 · second B tester · SM-A556B · A556BXXSABYI1 · PASS (reported).** The phone that had stopped in first-stage init reached a usable DeathUI 9, Android 17 with One UI 9. The maintainer relayed the result with screenshots.

Installation, as reported: the full official BYI1 firmware in Odin, one boot to the stock home screen, `system` and `vendor` of the frozen package with TWRP, then OrangeFox and a data format. The vbmeta that was active is not recorded. On 21 December the phone started with the [CI OrangeFox](A55X-RECOVERY-BUILDS.md#hardware-results) and Thanatos, and Wi-Fi worked.

On 21 December the tester read all six logical partitions on the running phone, as root. `system` and `vendor` equal the frozen package, and the other four equal the stock BYI1 images of the [reference](../references/eb-beta1.json). The effective identity is the system's own: `ro.build.version.sdk` 37 and `ro.build.version.incremental` `S741BXXS3AZK1`. This is the combination that the [partition plan](../references/eb-a556b-plan-v1.json) asks for.

| Mapping | Bytes | SHA-256 |
|---|---:|---|
| system_a | 6,429,159,424 | `a77ef04ce0f0b490098b1e951a7f2ef2b8226df5db8f6ca95298dba7a9006081` |
| vendor_a | 608,006,144 | `eb898202efde34e749914689ea614fa3f51d7c93277b353552c1385a220d618e` |
| product_a | 1,885,954,048 | `014fac69093b864f02e142de67a6447ddff8939ce7ef8fd6702f9c830a282acc` |
| odm_a | 1,589,248 | `b1cfe01b0dac3976c1185f8f62bfb34ebecb1351cbf8836a29e149a6621be07e` |
| vendor_dlkm_a | 5,361,664 | `2e194c3807b69eefba66ac79108d7adaf7c65b812b8950455b320e82feeb19d1` |
| system_dlkm_a | 12,455,936 | `86daae6bf95ccac4b0068c7baa0d69d6a273f187f948353df752905f88add3ca` |

- **Shown:** the frozen system and B vendor boot and run on an SM-A556B with the stock BYI1 product, ODM and DLKMs, and SDK 37 stays in effect. The [exact-image replay](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/50590403748) had predicted this offline.
- **For the first tester's phone:** BootCheck found the same two images there, so its failure comes from something else that differs between the phones. Its product mapping is 157,171,712 bytes larger than the BYI1 file, and Magisk is in its init_boot. ODM and both DLKMs are the stock ones on both phones. This leaves product and the boot chain, and only product can carry the identity that init loaded there ([analysis](A556B-BOOT-ROOT-CAUSE.md)). Nobody has read that phone's product yet.
- **Not read on this phone:** the vbmeta flags and the boot images. Its long-run stability and most of the [device checks](#per-model-observations) are open too.

These read-only commands, for a phone with root, print the six partitions and the effective identity.

```sh
su -c 's=$(getprop ro.boot.slot_suffix); for p in system vendor; do blockdev --getsize64 /dev/block/mapper/$p$s; sha256sum /dev/block/mapper/$p$s; done'
su -c 's=$(getprop ro.boot.slot_suffix); for p in product odm vendor_dlkm system_dlkm; do blockdev --getsize64 /dev/block/mapper/$p$s; sha256sum /dev/block/mapper/$p$s; done; getprop ro.build.version.sdk; getprop ro.build.version.incremental'
```

A phone installed from the Beta 1 [pack](DEATHUI9-PACK.md) has the [corrected system](DEATHUI9-PACK.md#the-system-image) instead: the same 6,429,159,424 bytes with the SHA-256 `0e0e57d0146e5a500def7d9f9c321623c3d2597d6e5be978de49e8976a84dfe8`, and the build number `DeathUI-REVIVED [A55X] [S741BXXS3AZK1] [BETA - BUILD 1]`. The [public release](AFTERLIFE.md#how-the-image-is-made) has the same size too, with the SHA-256 `4b72cb7aa6eb330c929418745fe1fcf796ca3650dbc8709ceba4f1f05ea7e938` and `[STABLE - BUILD 1]`. The older check tools compare with the frozen reference and report both as a different image.

## Previous kernel panic

**17 December 2026 · SM-A556B.** The returned BootCheck JSON reported OrangeFox on BYI1. Each of five reported byte counts and SHA-256 values was checked against the [frozen manifest](../references/eb-beta1.json). The manifest revision alone cannot identify installed files. These results describe the mappings at collection time.

| Mapping | Measured bytes | Result |
|---|---:|---|
| system | 6,429,159,424 | Frozen common system matched |
| vendor | 608,006,144 | Frozen B vendor matched |
| odm | 1,589,248 | BYI1 matched |
| vendor_dlkm | 5,361,664 | BYI1 matched |
| system_dlkm | 12,455,936 | BYI1 matched |
| product | 2,043,125,760 | 157,171,712 bytes larger than the BYI1 file. No digest was taken. |

The product length explains BootCheck exit 2. The automated boot field remains NOT TESTED because this was a recovery session. The reported failure still stands. Never change product solely on the basis of a different allocation.

One last_kmsg record yielded `display_error`, `kernel_panic` and `reboot_request` in that order. BootCheck keeps only each marker's first appearance. Its display filter includes timeouts, underruns and enable failures. Its panic filter also matches the repeated end banner. Its final marker includes power-off. The result establishes neither timing nor causality. A different attempt or manual reset could account for a saved record.

The [follow-up reader](../tools/eb_panic_check.py) separates panic headlines from end banners and keeps only fixed reason categories, selected frame names and nearby event positions. It distinguishes a preceding display timeout from a panic that names the display driver. Compare the result with the observed restart and any intervening recovery visits. Use the [Linux crash analysis guide](https://docs.kernel.org/admin-guide/bug-hunting.html) for trace interpretation. The A55 [DECON](https://github.com/LineageOS/android_kernel_samsung_a55x/blob/9032d07c2a106fc0eb40b9b5e987a51480ea11b0/drivers/gpu/drm/samsung/dpu/exynos_drm_decon.c) and [DSIM](https://github.com/LineageOS/android_kernel_samsung_a55x/blob/9032d07c2a106fc0eb40b9b5e987a51480ea11b0/drivers/gpu/drm/samsung/dpu/exynos_drm_dsim.c) sources supply diagnostic vocabulary only. The exact running kernel build is unknown.

- Maintainers can build the ZIP with `python tools/pack_eb_panic.py DeathUI9-PanicCheck-v2.zip --stock path/to/stock.zip`. Omit the stock option when reproducing the kit without the private audit.
- To inspect an existing private `last_kmsg.txt` in the same directory, run `python DeathUI9-PanicCheck-v2.zip` on the PC. Use `--log FILE` for another path. Local timestamps are relative to each headline when present. The reader keeps at most three recent headlines and bounded event windows. An unknown reason can leave an empty category list.
- If the phone is still in the authorized OrangeFox session, use `python DeathUI9-PanicCheck-v2.zip --adb`. Without a usable default file, it can filter the existing last_kmsg on the phone. The live filter preserves line positions only. The saved file takes priority. Check whether it belongs to this attempt. This mode separately compares available recovery module files, EROFS geometry and a BYI1-length product prefix for the two known mapping lengths. A prefix match cannot authenticate extra bytes. An EROFS extent larger than the reference would exclude simple trailing padding as the only difference.
- Review the new `PanicCheck-*.json` privately. Exit 2 is expected for the larger product mapping. Keep the original kernel log private. If only a footer or an unknown category survives, review that numbered line locally and redact sensitive details before describing the reason. No reboot, partition write or additional flash is required.

## A556B reset timeline

The private retained buffer contains damaged records from multiple boots. File positions below count LF separators. Uptime starts over at each boot. The later boot reads a saved R2 reason, which helps establish ordering. Reading that history does not count as a new request.

| Attempt | Uptime | Evidence and interpretation |
|---|---|---|
| Earlier | 40.77–42.88 s | Init starts zygote and then bootchecker. A damaged message reports repeated resets. Init receives a power request from bootchecker and accepts `reboot,rescueparty_by_bootchecker R2` (line 10613). The initial cause and exact reset count are unknown. |
| Earlier | 43.31–49.40 s | Zygote receives SIGTERM. The panel powers off and the kernel records the R2 reboot (line 12426). Shutdown was already underway. |
| Later | 4.56–6.12 s | Android mounts product and then loads conflicting build information. See the [build identity evidence](#a556b-build-identity). |
| Later | 7.75–7.76 s | Power and volume-down input records coincide with a partially legible timer start. The tester confirmed forcing a restart to reach recovery. The exact time of the screen fade remains unknown. |
| Later | 13.457–13.764 s | A frame start timeout (line 7915) precedes a damaged panic headline ending in `Hard Reset Hook` (line 8119). The matching callback appears in the trace (line 8128). The timer was already running when the frame timed out. |

The [A55 reference driver](https://github.com/LineageOS/android_kernel_samsung_a55x/blob/9032d07c2a106fc0eb40b9b5e987a51480ea11b0/drivers/samsung/sec_hard_reset_hook.c) starts a six-second timer when both keys are pressed. Its callback matches the recorded panic. The exact running build is unknown. A display fault may still warrant investigation if independent evidence precedes the timer. The [Android rescue history](https://source.android.com/docs/core/tests/debug/rescue-party) can help identify earlier failures. Samsung's R2 label alone cannot establish a particular AOSP trigger or threshold.

If the device is still in the same authorized OrangeFox session on BYI1, a PC with Python 3.11+ and ADB can check existing system reports. Keep the ZIP intact and run this command by itself.

```sh
python DeathUI9-PanicCheck-v2.zip --android-evidence
```

The [on-device filter](../tools/eb_android_evidence.py) checks only readable Android rescue history and up to five recent text or gzip reports for each system_server crash, native crash and watchdog tag. It returns fixed categories and collection status. Reports may describe older boots. A missing or unreadable report cannot exclude a failure. Review only the generated `PanicCheck-*.json` privately. No partition reads, mounts, unlocking, writes to the phone or network upload are requested in this mode. If the session has ended, skip this check. Do not reboot or reflash for it.

## A556B build identity

In the later boot the kernel buffer records an EROFS mount of product at line 2540. Damaged but mutually consistent init records at lines 3571–3587 then show a new display ID replacing DeathUI 9, `S741BXXS3AZK1` changing to `A556BXXSIDZI3`, SDK 37 changing to 36 and SDK 37.0 changing to 36.1. The later fingerprint also contains DZI3 (line 4918). The [DZI3 build](https://www.sammobile.com/samsung/galaxy-a55-5g/firmware/SM-A556B/EUX/download/A556BXXSIDZI3/2014523/) is Android 16. The bootloader can still be BYI1. OrangeFox properties describe its own environment.

The [AOSP property loader](https://android.googlesource.com/platform/system/core/+/refs/heads/main/init/property_service.cpp#1212) loads product after system, system_ext, vendor and ODM. Samsung may have additional inputs. The log does not give the source path. The records follow the `vendor_init` denial for `/vendor/build.prop` (line 3570) and end before init derives product properties (line 3589). Only product's file can still set `ro.build.*` there, and it is the only unidentified mapping of the six BootCheck measured ([analysis](A556B-BOOT-ROOT-CAUSE.md)). A Samsung-specific source cannot be excluded from the log alone. The product check below reads the file itself. The stock BYI1 product's own file sets no global identity key: its only global `ro.build.*` line is `ro.build.characteristics=phone`, the system's own value ([exact-image replay](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/50590403748)). The automatic R2 request was in a different attempt. Neither the override nor a size difference proves the original cause.

If the same authorized A556B BYI1 OrangeFox session is still available, run the v2 ZIP from a PC with Python 3.11+ and ADB. The combined check below also includes the optional Android evidence scan above. For product alone omit `--android-evidence`. If the session ended, skip collection.

```sh
python DeathUI9-PanicCheck-v2.zip --product --android-evidence
```

The product check compares a BYI1-length prefix and the EROFS extent on the active product mapping. It accepts only the two recorded mapping lengths. It filters the existing read-only mount or asks an available recovery `dump.erofs` to read `/etc/build.prop`. If neither is available, a strings scan can return unlocated hints only. Compressed data can hide matches. No mounts, partition changes or raw log transfers are requested. Allow a few minutes and review only the new `PanicCheck-*.json` privately. A larger mapping produces exit 2 even with useful evidence.

- `file_markers` with `global_dzi3` or `global_sdk36` identifies a conflicting global definition in product's property file. Check the actual property load sequence and the earliest Android failure before selecting a remedy.
- `product_dzi3` or `product_sdk36` alone describes partition-scoped properties. These cannot directly overwrite `ro.build.version.*`.
- `hints_only`, no markers, partial files and unreadable mappings leave the file source unconfirmed. A matching prefix cannot authenticate a longer partition.

Do not write product on the strength of this check alone. The [product-only test](A556B-PRODUCT-ONLY-TEST.md) has its own read-only `check`, a verified backup, a typed confirmation and a byte-exact rollback. It runs only with the maintainer's approval, and only on the failed boot's chain: its `check` also reads the top-level vbmeta's flags. A second tester's kernel log of 20 December showed another chain, where both boots stopped in first-stage init before product was read ([analysis](A556B-BOOT-ROOT-CAUSE.md#second-kernel-log-20-december)). Maintainers build its kit with `python tools/pack_eb_product.py DeathUI9-A556B-ProductRestore.zip`.

## Short low-light test

Use this optional test if the issue recurs or if a controlled comparison is needed. A successful observation can be recorded without logs. Use a PC with Python 3.11+ and one already authorized ADB device. If the diagnostic ZIP is available, skip the packaging command. Maintainers can generate it offline from this branch.

```sh
python tools/pack_eb_night.py DeathUI9-Night.zip
```

Keep the ZIP intact. Run the following command in the folder containing the original extracted `system-OFFLINE.img` and `SM-A556E-vendor-OFFLINE.erofs`. This example is for Hima's physical SM-A556E. Enter the actual region or CSC when prompted. Other testers must use their own alias and physical model.

```sh
python DeathUI9-Night.zip --model SM-A556E --tester Hima
```

Use `--images DIR` for a different image directory. Only use `--records` for full SHA-256 values independently recorded from those files. The summary distinguishes both routes. Wrong records stop before ADB. An unexpected live vendor profile or SELinux state stops before photos. A missing or changed file makes the run unsuitable for confirming the frozen pair until explained.

Wait for each prompt. Use the same subject with rear 1× Auto in good light, Auto in dim light with flash off, Night, then Night after reopening Camera. Check the saved image opens every time. The choices distinguish opening, capture, processing and save failures. Choose unknown when the stage is unclear. Skipped trials remain NOT TESTED. If the system becomes unstable, stop testing.

Each attempted shot has a separate log window beginning at a device timestamp. A fixed filter on the phone emits only diagnostic labels. The host rejects unexpected lines. Empty, partial or unavailable samples give warnings. A matching label can come from another process within that window. An engine name on a loader error may be the caller or a missing dependency. The result of the photo comes from the tester. Signal capture alone cannot establish root cause or success.

Review the new `Night-*` directory, including `summary.json` and `evidence/`, before privately returning it to the maintainer. Keep photos, full logs and private identifiers off the report. Record independently applied changes with paths and hashes separately. The kit never uploads anything. It does not run the full VINTF, connectivity, Gallery or Super Night protocol.

## Host setup

Use Python 3.11 or later, Bash or Git Bash, and an authorized ADB tool. Keep the review checkout together or use the review wrapper, `eb_runtime.py`, `eb_release.py` and `eb-beta1.json` in one directory. The frozen ZIP has the older script. Use a **new** output directory per session. Set the following shell variables to the verified model, exact firmware, region code, tester alias and independently computed lowercase SHA-256 values. Use no serial, account or other personal identifier.

```bash
identity=(--model "$MODEL" --firmware "$FIRMWARE" --region "$REGION" --tester "$ALIAS"
          --system-sha256 "$SYSTEM_SHA256" --vendor-sha256 "$VENDOR_SHA256")
bash tools/validate-eb-runtime.sh "logs/functional run" guided "${identity[@]}"
```

Omitting `guided` defaults to `auto`. For an earlier control, use its actual hashes and append `--baseline`. This explicitly disables frozen-file comparisons. Never substitute the expected hashes for missing evidence. A known crossed vendor or a firmware/model mismatch is rejected. Region and alias are tester declarations.

The collector reads narrow properties, approved file hashes, service indicators, device counters and filtered event markers. It never clears logs, invokes root, sends media, enrolls credentials or changes device settings. The most recent 600 log lines are filtered on device to known markers. Markers may precede the test and the buffer can roll over. A match alone cannot establish causality. No raw logcat, addresses, SSIDs or contact data belong in the reports. Keep original private evidence local. Review the generated summary before sharing.

## Match the live VINTF inputs

The archived device snapshot covers 54 XML files for BYI4 and 55 for BYI1 in the two vendor VINTF directories. The host verifier recalculates the inventory from each original evidence ZIP. On the frozen pair, the device hashes the same relative paths and returns one digest. A wrong digest fails the inventory check. Inaccessible files or failed commands get a warning. Baseline sessions skip the frozen inventory. This checks what is visible through the mounted filesystem, including overlays.

The `system_providers` row checks the frozen SNAP client, its v3 NDK dependency and the system HDR support library. The `vendor_providers` row independently checks ten files against their archived vendor hashes. These cover the model-specific camera HAL, signed camera APEX, SNAP service and v2 interface library, GNSS v3 interface library, Bluetooth Audio implementation and v2 interface library, HIDL audio implementation, and two audio policies. A partial read is a warning and a known digest mismatch fails. A matching digest alone does not prove which provider loaded or that a client can call it.

The `regional_vendor` check verifies the Wi-Fi firmware, regulatory database, radio configuration service, RIL library and NFC library against the declared physical variant. It complements the camera HAL and VINTF checks. `audio_route_files` checks the base policy plus the Bluetooth audio module, proxy and session library. Both checks run only in the full collector on the frozen pair. A partial read yields WARNING. A known mismatch yields FAIL. Keep the actual regional combination intact while investigating a mismatch.

The two first API levels are compared with the replay value 34. Board and vendor API levels, the numeric kernel version, the SNAP service marker and active camera/GNSS APEX names are sampled separately. SKU evidence retains only whether the default selection was used. An explicit SKU can change manifest selection and needs further review. No kernel configuration, service transaction, firmware origin or complete active APEX list can be inferred from these samples.

The checker row requires its own explicit result. Even if the inventory matches, an absent checker still gives a warning and an incompatible verdict fails. When a live verdict differs from offline evidence, compare the recorded inputs before drawing conclusions.

## Per-model observations

**Report received 16 December 2026.** Hima used the latest system on a physical SM-A556E. The maintainer relayed that general use and the camera at night worked. There are no logs for this report. The latest repository system is `ec0d526e` from [run 49648289587](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/49648289587). That association comes from the version description. No independent tester-side hashes, region, change list or precise test time are available. No matched regression comparison was supplied.

**SM-A556E follow-up, 17 December 2026.** The maintainer confirmed that Hima uses DeathUI 9 as their primary ROM. This strengthens the ordinary-use observation on the same handset. No duration, incident count or additional device was reported. On 21 December the maintainer added that this phone was installed with the same steps as the [working SM-A556B](#a556b-working-installation). Its partitions have not been read back.

**SM-A556E report, 22 December 2026.** A report with captures came from an SM-A556E that runs the system images 1.0.10 and 1.0.11 of another build line. It does not say whether this is the phone above. If it is, its daily use no longer speaks for the frozen image, so read the installed `system` back before counting it. The report led to [two faults](GAME-DATA-AND-MEMORY.md) that the frozen image has too.

**SM-A556B report, 17 December 2026.** The [B field report](#a556b-boot-investigation) blocks testing beyond boot.

**SM-A556B follow-up, 21 December 2026.** The second tester's phone [runs the frozen pair](#a556b-working-installation), so the remaining checks can be done there. Wi-Fi works, with no band or traffic recorded. The camera works in normal and Night modes. Many normal shots in a row gave no crash and some lag, and the camera offers 4K60. The tester found no other bug besides a Google dialog about devices on the local network. Later that day the maintainer relayed that calls, mobile data, Bluetooth audio and recorded video work there too, without bugs. That report names no headset, codec, network or recording mode, so each stands only for its part of a row below.

**SM-A556B report, 23 December 2026.** On the same phone Bluetooth audio is silent most of the time with SSC, the codec of Samsung's own earbuds, and only with that one. A bug report and the log kept by the earbuds show [why](#ssc-over-the-audio-chip-is-silent). This corrects the Bluetooth part of the report of 21 December. By then the phone no longer had the frozen system but the [corrected one of the Beta 1 pack](DEATHUI9-PACK.md#the-system-image): the bug report has its build number and its swap limit, and Android knows no updater any more.

**SM-A556E report, 24 December 2026.** The tester of this model reported that Experimental 2 starts and that everything has worked so far. The [record](AFTERLIFE.md#on-a-phone) has the two values they read. It is another system image than the frozen pair, so the table below stays as it is.

**Both models, 26 December 2026.** The maintainer reported that everything works on both with the public release. Only Bluetooth headphones still need *Disable Bluetooth A2DP hardware offload* in the developer options. The report names no codec, headset or kernel. The release has [another system image](AFTERLIFE.md#how-the-image-is-made) than the frozen pair, so of the table below only the Bluetooth row changes, because that path is the same in both images.

**Two more reports, 26 December 2026,** without a model, a build or a kernel. The logs of one show that USB devices are blocked, and the code [explains it](AFTERLIFE.md#usb-devices-otg) for both models. The other is a screenshot of a face registration that [stays black](#registering-a-face-stays-black).

PASS or FAIL (reported) records a specific tester observation. NOT TESTED means a separate result for that row has not been documented. The general success report does not establish every individual check. The exact-pair hardware gate remains open for each model.

In guided mode record each check separately as PASS, FAIL, WARNING or NOT TESTED. Indicate a regression only if there is a matched comparison. Each session records model, firmware, region, image hashes, UTC time, alias and phase. Retain mode, frame rate, failure stage and sanitized evidence references alongside each specific observation. Use a fresh session for a different image pair, frame rate or codec.

| Observation and evidence | A556E | A556B |
|---|---|---|
| Reached usable Android UI | PASS (reported) | PASS (reported, second tester), FAIL (reported, first tester) |
| Used as the primary ROM for daily tasks | PASS (reported) | NOT TESTED |
| Cold boot, reboot, touch, multi-touch and display | NOT TESTED | NOT TESTED |
| Local media, audible A2DP, resume, reconnect, second supported codec, headset calls | FAIL over the audio chip and PASS in software (reported, codec not named), the rest NOT TESTED | AAC PASS, SSC FAIL over the audio chip and PASS in software ([log](#ssc-over-the-audio-chip-is-silent), second tester), the rest NOT TESTED |
| Speaker, recorded microphone playback and ordinary calls both ways | NOT TESTED | Calls PASS (reported, second tester), the rest NOT TESTED |
| Daylight rear and front, ultrawide, macro focus, portrait and HDR save | NOT TESTED | NOT TESTED |
| Night camera use without the earlier crash | PASS (reported) | PASS (reported, second tester) |
| Dim Auto and Super Night tested independently | NOT TESTED | NOT TESTED |
| Repeated Night after reopening Camera, save and image quality | NOT TESTED | NOT TESTED |
| Front/rear 1080p and supported 4K separately, actual FPS, audio sync and playback | NOT TESTED | Recorded video PASS (reported, second tester), the separate modes NOT TESTED |
| Gallery edit, save a copy, reopen and pet detector on test media | NOT TESTED | NOT TESTED |
| WhatsApp, Telegram and screen recording playback without sending | NOT TESTED | NOT TESTED |
| Wi-Fi client traffic on each permitted band and reconnect | NOT TESTED | NOT TESTED |
| Hotspot on each permitted band, association, traffic and sharing | NOT TESTED | NOT TESTED |
| Cellular data, app switching, handover, ordinary SMS and calls with consent | NOT TESTED | Mobile data and calls PASS (reported, second tester), the rest NOT TESTED |
| Online game on mobile data ([known fault](GAME-DATA-AND-MEMORY.md)) | FAIL (reported, on another build with the same filter file) | NOT TESTED |
| Several apps open, background apps and keyboard stay alive ([known fault](GAME-DATA-AND-MEMORY.md)) | FAIL (reported, on another build with the same `lmkd`) | NOT TESTED |
| Harmless NFC tag, outdoor GNSS fix, orientation, proximity and brightness | NOT TESTED | NOT TESTED |
| Existing fingerprint, AOD, wake, lock and unlock cycles | NOT TESTED | NOT TESTED |
| Registering a face | NOT TESTED | NOT TESTED |
| USB stick, mouse or keyboard on the phone ([cause](AFTERLIFE.md#usb-devices-otg)) | FAIL (reported on 28 December with [our 6.1.196 kernel](A55X-KERNEL.md#on-phones), without a log or the DeathUI build): a USB stick is not detected | FAIL (bug report of 23 December, second tester): the kernel refuses the state of the lock and blocks USB devices |
| Heat limits ([what the log shows](#the-heat-limits-are-the-a55s-own)) | NOT TESTED, the same files as on the A556B | PASS (bug report of 23 December, second tester): the A55's own limits, up to 43 °C |
| GPU rendering, app switching, service and SystemUI stability | NOT TESTED | NOT TESTED |

Use only features already supported and permitted locally. Skip anything unavailable. Use consenting contacts only. Never call emergency services for a test or attempt payments. Stop and escalate boot loops, data loss, unusable calling, abnormal heat or a security regression.

## Bluetooth audio

`output_devices_before`, `output_devices_playback` and `output_devices_reconnect` retain only fixed labels. Each uses a single policy dump. The policy source is `vendor_base`, `vendor_main` or an unrecognized or missing source. The `a2dp_declared` marker describes a mix port mentioned in the dump. Only devices between the available output and input headings count as available. Unknown policy sources, incomplete sections and missing A2DP outputs during a playback check warrant review.

| Observation during the trial | What to investigate |
|---|---|
| Port declared, no available A2DP output | Connection state, policy registration and timing relative to the sample |
| A2DP available, sound absent | Actual media output, standby, codec and HAL stream start during that trial |
| Audio heard, policy sample incomplete or unexpected | Preserve the tester result and investigate the independent capture warning |
| No active playback observation | Leave audibility NOT TESTED |

Keep audio playing when answering the A2DP and reconnect prompts so the policy and mixer samples cover both attempts. Start each action only when prompted. The guided collector uses the phone clock immediately before each dim Auto, Night, Super Night, third-party recording, A2DP and reconnect prompt. Each completed action gets a separate filtered window of up to 600 recent lines. A skipped observation gets no action sample. A missing clock produces a warning. The final general event sample can include older records. Log rotation and unrelated activity still limit attribution. Keep the client associated through the hotspot prompts. Record codec actually selected and audible output independently. For low light use [the camera protocol](CAMERA-PROVENANCE.md). Check selected file hashes in system and effective vendor overlay paths independently from functional results.

### SSC over the audio chip is silent

On 23 December 2026 the second tester sent a bug report of the SM-A556B and the log that the earbuds keep by themselves (Galaxy Buds4 Pro). Both stay private. The Bluetooth app can encode SSC in two places: in the phone's audio chip (`format(0x200000) primary` in `dumpsys media.audio_policy`) or in software (`format(0x1F000000) bluetooth`). AAC is always encoded in software (`format(0x4000000) bluetooth`). The earbuds record every time their audio stream opens:

| Codec and path | Time in use | Stream opened |
|---|---:|---:|
| SSC, audio chip | 27.4 min | never |
| SSC, software | 31.4 min | 12 times |
| AAC, software | 13.9 min | 8 times |

- **What it looks like.** The earbuds are connected and the app plays, but nothing is heard. In the longest stretch, 27 minutes, YouTube played into the chip's output for more than four minutes. The stream opened about one second after the change to AAC.
- **Why it comes and goes.** The app chooses the path again at every connection and codec change. It takes software while 360 Audio is on and game mode is off, while Separate app sound is on, and with two headsets. Otherwise it takes the chip. A setting of the earbuds is therefore enough to bring the sound back or to lose it.
- **Why the stream never opens.** Found on 26 December 2026 in the code: the donor's audio policy library announces the headphones with new names, and the A55's audio driver looks for the old ones ([details](AFTERLIFE.md#bluetooth-headphones)). No system log of those minutes is left that would show it.
- **What it covers.** SBC and aptX use the same path and were not tried on this phone. An [older trace](../BYI4_FOLLOWUP.md#round-2-bluetooth-media-and-local-network-picker) of an SM-A556E shows this path with SBC, and the stream did not start there either. By the code the fault covers both models and all three codecs. On 26 December 2026 the maintainer reported it for both models, without naming a codec.
- **Another silence in the same report.** Once the earbuds had the stream open, in software, but the music app had paused its own track and opened no other for 33 seconds. The path did not cause that one.

**Test, without root.** Use 360 Audio off, SSC, both earbuds in the ears and YouTube or Samsung Music. If it is silent, turn on Developer options → Bluetooth → *Disable Bluetooth A2DP hardware offload* while it plays. By its code the app applies the switch at once. Sound after that confirms the path as the cause. Then turn the switch off and try SBC, which stands for ordinary headphones.

**Result.** The maintainer's report of 26 December 2026 is that this switch brings the sound back on both models. What SBC and aptX do over the chip was not reported by itself.

**Fix.** [BUILD 3 of the public release](AFTERLIFE.md#bluetooth-headphones) sends the driver the names that it knows, like the A55's own One UI 9, and needs no switch. No phone has shown it yet. Whoever has turned *Disable Bluetooth A2DP hardware offload* on has to turn it off first, because the phone keeps it. With BUILD 1 or BUILD 2 and root, [a script](AFTERLIFE.md#three-repairs-of-build-3-on-build-1-or-build-2) tries the same. Beta 1 stays as it is.

## The front camera

Looked up on 28 December 2026, after the maintainer asked whether it works in every app. The logs and photos that were
already here show that it does take pictures. Nobody has tested it for its own sake yet.

| Use | What shows it |
| --- | --- |
| Samsung's function that keeps the screen on while someone looks at it | Works. A bug report of an SM-A556B, 22 and 23 December: opened 11 times for about a second each. The last time 3 pictures came before it was closed again. |
| Another app | Works. The same report: open for 3 minutes and 11 seconds. |
| A photo by a tester, 28 December | It shows the phone itself in a mirror, and a second, smaller reflection of half the size (0.52). A camera sees that when it is as far from the mirror as the phone. So the front camera of that phone most likely took it. |
| Camera app: selfie, video, portrait, night mode | Not in any log. In that report the app only opened the back cameras. |
| Registering a face | [Stays black](#registering-a-face-stays-black) |

- The camera service has no error, refusal or crash in its list for these two days, for any camera.
- The service itself is the one of the A55's own One UI 9: 7218 of 7380 functions are the same, and none of the others is
  about the front camera.
- **4K with 60 pictures a second is not in the driver's list**, neither at the front nor at the back. It ends at 30. The
  camera app offers 60 all the same, because `camera-feature.xml` has the two entries of DeathUI V7 (`2f35a88`), which no
  One UI of the A55 has. A tester's video from before the release stayed blurred in that mode.

**Test.** Clear the log first with `adb logcat -c`.

1. Camera app, front camera: a photo, a portrait and a night photo.
2. A video with the front camera of 10 seconds in FHD 30, in UHD 30 and, if the app offers it, in UHD 60. Then play them.
3. The front camera in another app, such as a video call.
4. Register a face: hold the phone in front of your face for 40 seconds. Is there a picture in the ring? Does the percentage move?
5. This writes down which camera was opened and what the driver said, without the names of other apps:

```sh
adb shell "dumpsys media.camera | grep -E ' : (CONNECT|DISCONNECT|ERROR|REJECT|DIED) ' | sed -E 's/package [a-z.]*(smartface|app.camera)/\1/; s/package [^ ]+/another app/'; logcat -d -b all | grep -E 'sec_fr_|BSS_Face|SemFace|FaceEnrollClient|CameraService *: .*([Ee]rror|[Rr]eject|denied)|Camera3-[A-Za-z]+ *: .*([Ee]rror|Creating new stream|FpsStats)|CameraDeviceClient *: .*rror'" > front.txt
```

## Registering a face stays black

On 26 December 2026 a tester sent a screenshot of One UI's face registration: the ring that should show the face is black, and the progress stays at 0%. Model, build and kernel are not named, and there is no log. **The cause is not known.**

What was read, in the system and in both vendor images, without finding a fault:

- **The way of the picture.** Settings opens `BiometricSetting.apk`, which gives the face service in `services.jar` a window. The service passes the window to the face HAL of the A55 (AIDL, version 3). The HAL opens the front camera by itself and draws the picture into the window.
- **The pieces.** The files of the face HAL are the same on both models. The interface that carries the window is there, and SELinux lets the service use it.
- **The camera.** By its bug report of 23 December, the SM-A556B uses the front camera for Samsung's function that keeps the screen on while someone looks at it. So the camera itself works for a system service.
- **The way to the camera.** The HAL reaches the camera through the system's camera service. That one still offers the interface and still takes the kind of window that the HAL sends, and SELinux allows the calls in both directions.
- **A patch of another ROM does not fit.** A fork of UN1CA repairs a black face preview on phones whose face HAL (HIDL, version 3.0) sends its pictures through the system. The HAL of the A55 draws them itself.
- **The system's side is the A55's own.** In the A55's One UI 9 `FaceService.apk` is the same, and so are 8600 of the 8610 functions of the registration screen. The face service differs only in how bright the screen gets while it looks for a face to unlock. So what differs is the face HAL: ours is the one of One UI 7. The newer one can also fit a picture to a window of another size (`resizeAndFillBuffer`). Whether ours needs that is not known.
- **The old way to hand over a window.** The HAL needs the service `android.hidl.token`, which the newer system can leave out. It is registered on the SM-A556B of the bug report.
- **What the screenshot does not say.** The screen draws the 0% and the light at the bottom of the ring by itself, before the HAL has answered anything.

**What would show it.** Step 4 and 5 of [the test of the front camera](#the-front-camera), and with it: the model, the kernel, whether an error appears after 30 seconds, and whether *Camera access* is on in the quick settings. `sec_fr_` is the HAL itself. It names the step that fails: the choice of the camera, its opening, the window, or the secure part of the phone.

## The heat limits are the A55's own

The device health app of the donor carries the limits of the Galaxy S26 FE, whose chip and case are others. It does not use them: `framework.jar` hands the app the A55's policy when it asks for its own ([how](../BYI4_COMPATIBILITY.md)). A bug report of an SM-A556B with Beta 1 shows that this works. The app logged 2792 samples between 20 and 23 December 2026, and its limits change at the temperatures of the A55's policy:

| At the back of the phone | What the app limits |
|---|---|
| up to 37 °C | the short boost of the CPU above its normal speed, to 2400 MHz |
| from 38 °C | that boost to 2208 MHz, the screen to brightness level 215 |
| from 40 °C | no boost any more, the screen to level 172 |
| 42 and 43 °C | the CPU down to 1632 MHz, the GPU to 1152 MHz |

The donor's policy has 2688 and 2496 MHz at the first two steps, and no sample has them. **The name of the policy in `/system/etc/floating_feature.xml` has to stay the donor's** (`siop_r14s_s5e9955`): the A55's policy inside `framework.jar` is encrypted with that name, so with the A55's name the app could not open it.

## The A55's own values

[BUILD 2 tells the system that it runs on an A55](AFTERLIFE.md#what-the-system-knows-about-the-phone). What a tester can look at, once
on BUILD 1 and once on BUILD 2:

1. Settings > Display: change between *Vivid* and *Natural*, then turn Eye comfort and Adaptive tone on and off. The colours should change each time.
2. "Hi, Bixby" with the screen off, if Bixby is set up.
3. An ultra-wide photo of straight lines, such as a door frame. They should stay straight up to the edges.
4. A selfie with a face near the edge, and a portrait selfie.
5. A photo of a bright window from inside a room. For this one a log helps: `adb logcat -d | grep -E "createMultiFrameNodeChainConfiguration|MfHdrNode"`
   right after the photo. A `dsMode` that begins with `MFHDR` means that the A55 asked for the HDR step, and `V2/ArcMfHdrNode` that the app has it.
6. Hold a finger on a person in a Gallery photo to cut them out. Then scan a sheet of paper with the camera, one page. On BUILD 1 the camera
   may close there, because [the scanner of the S26 FE lacks its models](AFTERLIFE.md#what-the-system-knows-about-the-phone). BUILD 2 has the A55's scanner.
7. The rear portrait mode, which was left alone.
8. Settings > Display > Motion smoothness on *Adaptive*, in a room with normal light. `adb shell dumpsys display | grep ReportedRefreshRateMode`
   says `PASSIVE` while the screen stays at 120 Hz, and `SEAMLESS` when it may go down to 60 Hz. It should not flicker when it does.
9. Night mode inside another app that offers it, such as Instagram. The A55's own One UI does not have the service behind it. If the app stops or
    the picture stays black, `adb shell pm disable-user --user 0 com.samsung.android.cameraxservice` turns that service off, and `pm enable` with the
    same name turns it on again. This is the same in BUILD 1 and BUILD 2.

None of this was seen on a phone. A change for the worse in any of them is worth more than a pass, because each value can go back by itself.

## Wi-Fi with the A55's settings

[BUILD 2 brings the A55's Wi-Fi settings back](AFTERLIFE.md#wi-fi-settings). The part that changes most, the way over the helper `wificond`, can be
tried on BUILD 1 without a new image:

1. `adb shell cmd overlay enable --user 0 com.deathui.a55.wifi.wificond.fallback.resources`, then restart the phone.
2. Use Wi-Fi for a while, turn it off and on, connect to another network, and share the hotspot on 2.4 and on 5 GHz.
3. `adb logcat -d | grep -c "No valid wificond client interface handler"` should print `0`. Without the package it goes up once a second.
4. To go back: the same command with `disable`, then restart.

On BUILD 2, on both models:

1. The phone finds a known network by itself, also after half an hour with the screen off and out of its reach.
2. The network's settings say *Randomized MAC*, and with *Phone MAC* a router that only lets known devices in accepts the phone.
3. A network with WPA3, a speed test close to the router, and the hotspot on both bands.
4. Quick Share, Smart View and a call over Wi-Fi.

If Wi-Fi does not come on, please send `adb bugreport` before anything else. Flashing the system image of BUILD 1 brings the old settings back.

## Flip covers

[BUILD 2 declares the covers of the A55](AFTERLIFE.md#flip-covers). Only a phone with such a cover can show it:

1. Close and open the cover. The screen should go off and on.
2. With the Smart View Wallet, the clock shows in the window while the cover is closed, and a call can be taken there.
3. Without any cover, and with a plain one with a magnet: nothing should be different from BUILD 1, also in a pocket and near a speaker.

## The ring around the front camera

[BUILD 3 repairs it](AFTERLIFE.md#the-ring-around-the-front-camera). BUILD 1 and BUILD 2 cut the ring off. With root,
[a script](AFTERLIFE.md#three-repairs-of-build-3-on-build-1-or-build-2) shows the repair on them.

1. Open the camera app and change to the front camera. A black ring grows around the hole. It should be a whole circle.
2. Turn the phone on its side, both ways, and look again.
3. Close the camera app. The ring should go away.

## Files over Bluetooth

[BUILD 2 turns this on again](AFTERLIFE.md#files-over-bluetooth). On BUILD 1 the share menu should have no Bluetooth entry, which is worth a look first.

1. `adb shell getprop bluetooth.profile.opp.enabled` should say `true`. BUILD 1 says `false`.
2. Share a photo, choose Bluetooth, and send it to another phone or a computer. Then send one back.
3. Settings, Connections, Bluetooth: there should be an option to turn Bluetooth on again by itself the next day.

## Functions of the donor that stay

[Neither One UI of the A55 has these three](AFTERLIFE.md#what-the-system-knows-about-the-phone). The maintainer keeps them until a phone shows that
they fail. They are the same in BUILD 1 and BUILD 2, so BUILD 1 is enough for the test. Clear the log first with `adb logcat -c`. The commands filter on the phone,
so they work in PowerShell too.

1. **Portrait video in 4K.** Camera > More > Portrait video, choose 4K, record 10 seconds and play the video. It cannot harm the camera. If it fails, the
   preview stays black, the picture stutters or the camera shows an error. Full HD brings it back. Then the same in Full HD while you walk, for the
   stabilisation, and once with the zoom.
   Log: `adb shell "logcat -d | grep -iE 'configure_streams|CameraDevice.*error|CameraService.*(error|fail)|Camera.*FATAL' | tail -n 40"`
2. **Auto trim.** Open a few videos in the video editor of the Gallery and choose *Auto trim*. Either it cuts them, or it says "Can't auto trim videos
   because one or more of them can't be analyzed".
   Log: `adb shell "logcat -d | grep -iE 'ContextAnalyzer|MultiAnalyze|SingleAnalyze|enn|npu' | tail -n 60"`
3. **Weather effect.** Settings > Wallpaper and style, choose a photo of a landscape for the lock screen and turn on *Weather effect*. It needs *Samsung Vision
   Model* from the Galaxy Store (1.5 GB). Either the photo changes with the time and the weather, or it stays as it is.
   Log: `adb shell "logcat -d | grep -iE 'Img2Weather|GenerateAll|AiCore|LVM|enn|npu' | tail -n 80"`

With root, `adb shell "su -c dmesg | grep -iE 'npu|ncp' | tail -n 40"` after 2 and 3 shows whether the driver refused the model: *NCP version mismatch*.
Read a log before you post it. It can hold names and account data.

## AI on the phone itself

[What is known about the two models](AFTERLIFE.md#ai-on-the-phone-itself). This shows what they are made for. It only reads the names of their files:

```sh
adb shell 'for p in com.samsung.android.vision.model com.samsung.android.offline.languagemodel; do for f in $(pm path $p | cut -d: -f2); do unzip -l "$f" | sort -n | tail -n 12; done; done'
```

*Weather effect* above is the test for the model for pictures. If the driver refuses the model, commit `c5cdfc6` has the repair that takes it out.
## Boot and steady-state sampling

Collect one auto snapshot at each phase on the same physical unit and boot. Run each line at its stated time, with ordinary use only. Keep charging state, brightness, network and background workload comparable. Collect the switching sample after the same ordinary app sequence on each build. No stress loop is needed.

```bash
bash tools/validate-eb-runtime.sh "logs/boot" auto "${identity[@]}" --phase boot
bash tools/validate-eb-runtime.sh "logs/idle5" auto "${identity[@]}" --phase idle5
bash tools/validate-eb-runtime.sh "logs/idle15" auto "${identity[@]}" --phase idle15
bash tools/validate-eb-runtime.sh "logs/switch" auto "${identity[@]}" --phase switch
python3 tools/compare_eb_samples.py logs/boot logs/idle5 logs/idle15 logs/switch
```

Check the actual uptime in each row. A missing counter or a reset yields null. Swap-in/out pages and CPU busy time are interval deltas. Frame percentiles are cumulative and SystemUI counters can restart. Kernel OOM counters and bounded low-memory log mentions do not directly count LMKD kills. Compare memory pressure, thermal readings, SDHMS exit records, application behavior and the same windows on an independent control. Avoid drawing conclusions from boot load alone.

## Interpreting output

`results.tsv`, `summary.json` and `SUMMARY.md` share result rows. `capture-status.tsv` maps each measurement to its return code and completeness. `evidence/` retains only allowed measurement lines. Exit 0 means no recorded warnings or failures. Exit 1 means an explicit failure, 2 means invalid input, access, setup or connection failure, and 3 means warnings only. A timed-out tool records 124 and an unavailable tool 127. A missing or uncertain checker never counts as compatible. Automatic capture success cannot establish hardware support. Skipped tests stay NOT TESTED even on exit 0. Every report keeps flash approval false.
