# Read-only E/B test protocol

Use this only on already authorized equipment with an existing ADB connection. This document grants no installation approval. Confirm the physical model and region independently. The donor system model property may identify the donor. Check the supplied system and vendor image files against the [frozen reference](../references/eb-beta1.json) and record the provenance of the actual installed pair. The tool checks selected live files and properties. It never reads whole device partitions.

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

PASS (reported) records a specific tester observation. NOT TESTED means a separate result for that row has not been documented. The general success report does not establish every individual check. The exact-pair hardware gate remains open for each model.

In guided mode record each check separately as PASS, FAIL, WARNING or NOT TESTED. Indicate a regression only if there is a matched comparison. Each session records model, firmware, region, image hashes, UTC time, alias and phase. Retain mode, frame rate, failure stage and sanitized evidence references alongside each specific observation. Use a fresh session for a different image pair, frame rate or codec.

| Observation and evidence | A556E | A556B |
|---|---|---|
| Usable system during ordinary use | PASS (reported) | NOT TESTED |
| Cold boot, reboot, touch, multi-touch and display | NOT TESTED | NOT TESTED |
| Local media, audible A2DP, resume, reconnect, second supported codec, headset calls | NOT TESTED | NOT TESTED |
| Speaker, recorded microphone playback and ordinary calls both ways | NOT TESTED | NOT TESTED |
| Daylight rear and front, ultrawide, macro focus, portrait and HDR save | NOT TESTED | NOT TESTED |
| Night camera use without the earlier crash | PASS (reported) | NOT TESTED |
| Dim Auto and Super Night tested independently | NOT TESTED | NOT TESTED |
| Repeated Night after reopening Camera, save and image quality | NOT TESTED | NOT TESTED |
| Front/rear 1080p and supported 4K separately, actual FPS, audio sync and playback | NOT TESTED | NOT TESTED |
| Gallery edit, save a copy, reopen and pet detector on test media | NOT TESTED | NOT TESTED |
| WhatsApp, Telegram and screen recording playback without sending | NOT TESTED | NOT TESTED |
| Wi-Fi client traffic on each permitted band and reconnect | NOT TESTED | NOT TESTED |
| Hotspot on each permitted band, association, traffic and sharing | NOT TESTED | NOT TESTED |
| Cellular data, app switching, handover, ordinary SMS and calls with consent | NOT TESTED | NOT TESTED |
| Harmless NFC tag, outdoor GNSS fix, orientation, proximity and brightness | NOT TESTED | NOT TESTED |
| Existing fingerprint, AOD, wake, lock and unlock cycles | NOT TESTED | NOT TESTED |
| GPU rendering, app switching, thermal behavior, service and SystemUI stability | NOT TESTED | NOT TESTED |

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
