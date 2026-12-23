# Galaxy A55 E/B compatibility review

**Gate A is blocked on both variants.** The original stock controls each produced three discrepancies. The donor port produced ten. Replaying the inherited Bluetooth Audio and SysInput matrix against the archived XML leaves eight on each model. All three comparisons exit **65, INCOMPATIBLE**. The [review replay](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/49672133378) succeeded in reproducing that failure. The review branch makes no XML, HAL, boot chain, signing or SELinux changes.

## Sources and scope

- [E stock and port evidence](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/49551594224/artifacts/16888115091) and [B stock and port evidence](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/49478712597/artifacts/16851498358) contain the saved XML, APEX listings, arguments, checker logs and exit codes. Stock and ROM have separate framework trees. Both devices target FCM 8.
- [Experiment 49558078172](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/49558078172/artifacts/16888067508) records both result sets. [Base readback](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/49595924778/artifacts/16909356172) contains the actual matrix at `matrix-readback.xml`. The frozen camera manifest retains SHA-256 `23072a8d74102cc340d1302165a4fc65d5b88cb83cf91814eb58465bcdf8e987`.
- The pinned AOSP checker uses build 17174557. Snapshot replay maps six partition roots and the saved APEX listing, with product and board first API 34. Missing runtime SKU selection, active APEX state, board/vendor API levels and kernel config/version preclude a full device verdict. Missing or inaccessible tools are **unavailable**.
- The error direction matters. Each listed device instance lacks a matching framework matrix declaration. The checker did not prove a missing running service. The [AOSP matrix specification](https://source.android.com/docs/core/architecture/vintf/comp-matrices) gives an omitted AIDL version a default of 1 and deprecates the optional flag after Android 15. Explicit client and device tests must determine required features. The old stock optional annotations cannot waive these findings.

## Eight open contracts

The framework column comes from `system/etc/vintf/compatibility_matrix.device.xml`. Package names share the prefix `vendor.samsung.hardware.` and every listed instance is `/default`. Device file paths are relative to `vendor/etc/vintf/`. “Stock too” means the corresponding stock control reported the very same device instance.

| Models | Package and framework contract | Device instance and version | Device file | Evidence and status | Safe resolution |
|---|---|---|---|---|---|
| E, B | audio · AIDL ISecAudioHal and ISecEffectFactory v1/v2, ISecEffectProcess v2 | HIDL ISehDevicesFactory 1.0 | `manifest.xml` | Stock too. AIDL ISecAudioHal v1 also appears in `manifest/secaudiohalaidl_manifest.xml`. Audio path required. | Obtain the matching OEM device matrix and client contract. Verify routing, playback and calls separately. |
| E, B | gnss · AIDL ISehGnss v4 | AIDL ISehGnss v3 | `manifest.xml` | Stock too. Earlier E service list includes ISehGnss. Fix quality unknown. | Compare supported methods and OEM framework pairing. Require a physical fix and reacquisition. |
| E, B | khdm · AIDL ISehKhdm v2 | AIDL ISehKhdm v1 | `manifest/khdm-default-sec.xml` | Port-only version gap. Trusted compatibility blocker. | Obtain a mutually supported OEM framework and vendor set. |
| E, B | snap · AIDL ISehSnap v3 | AIDL ISehSnap v2 | `manifest/vendor.samsung.hardware.snap-default.xml` | Stock too. Two Night libraries require the SNAP client. | Correlate provider binding, transactions and image save. Use supported binaries if incompatible. |
| E, B | tlc.blockchain · AIDL ISehBlockchain v1 | HIDL ISehBlockchain 1.0 | `manifest.xml` | Port-only transport gap. Optional product feature unsupported. | Leave unadvertised. Require an OEM-supported transport and compatibility declaration. |
| E, B | tlc.iccc · AIDL ISehIccc v3 | HIDL ISehIccc 1.0 | `manifest/vendor.samsung.hardware.tlc.iccc@1.0-manifest.xml` | Port-only transport gap. Trusted compatibility blocker. | Request matching trusted components and OEM interface tests. |
| E, B | tlc.kg absent · kg30 AIDL ISehKg30 v1 is distinct | AIDL ISehKg v2 | `manifest/vendor.samsung.hardware.tlc.kg-manifest.xml` | Port-only name and interface gap. Earlier ch_zygote aborts require separate diagnosis. | Require supported Knox Guard framework and trusted service pairing. Keep enforcement intact. |
| E, B | tlc.payment · AIDL ISehPayment v1 | HIDL ISehTlcPayment 1.0 | `manifest.xml` | Port-only name and transport gap. Payment unsupported. | Defer to the trusted stack provider. Do not test transactions. |

The three stock-control differences need complete matched OEM references before attributing them to the port. The five additional differences require genuine client/provider compatibility. Even optional product features remain in the checker accounting. No fabricated services, relaxed requirements or removed declarations qualify as resolutions.

## CosmicUI A55 comparison

Inspected [CosmicUI c18ecf3](https://github.com/Qosmoss/CosmicUI/tree/c18ecf3b12ab2dff452400b7c95231419f6d4e26) as source only. Its [target](https://github.com/Qosmoss/CosmicUI/blob/c18ecf3b12ab2dff452400b7c95231419f6d4e26/target/a55/config.sh) is SM-A556B EUX BYI1. Its [base](https://github.com/Qosmoss/CosmicUI/blob/c18ecf3b12ab2dff452400b7c95231419f6d4e26/target/a55/s23fe.sh) selects SM-S711B EUX without a fixed build. DeathUI uses S741BXXS3AZK1. The [branding hook](https://github.com/Qosmoss/CosmicUI/blob/c18ecf3b12ab2dff452400b7c95231419f6d4e26/patches/rom-branding/customize.sh) writes the display ID and warns about further definitions. It cannot reconcile a global SDK override.

The [shared vendor recipe](https://github.com/Qosmoss/CosmicUI/tree/c18ecf3b12ab2dff452400b7c95231419f6d4e26/patches/a55/unify-vendor) selects eight firmware files by model and a TEE directory by bootloader during early init. Compared all 86 regular files in the two model directories by path, byte count and SHA-256 against the pinned vendor layout. The frozen regional vendors already include those contents at their final paths. This comparison does not verify active mounts or the running secure environment.

| Directory | Reference | Matching TEE files | Matching firmware files | Total bytes | Inventory SHA-256 |
|---|---|---:|---:|---:|---|
| A556B | BYI1 | 35/35 | 8/8 | 45,978,122 | `472c16307393a3b385e9fbf5099273c7e89faf34bd835fc55456c9d4095c34f3` |
| A556E | BYI4 | 35/35 | 8/8 | 45,752,846 | `4f37e3dc97622d592ecddfbf87df1834b762c3fc28816bb34edd814ad85fb9f0` |

To reproduce each inventory hash, sort paths relative to the model directory by ASCII bytes. Hash the concatenated lowercase SHA-256, two spaces, relative path and LF for each file. Resolve `tee/` under `vendor/` and all other paths under `vendor/firmware/` in the common plus regional stock manifests.

The [VINTF hook](https://github.com/Qosmoss/CosmicUI/blob/c18ecf3b12ab2dff452400b7c95231419f6d4e26/patches/vintf/customize.sh) selects two target files under `system/etc/vintf/`. The [AOSP checker run](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/50130848656/job/154577441721) isolated each selection in a fresh temporary copy of the DeathUI framework snapshot. Both variants used the same BYI1 pair. The remaining XML, per-device vendor and ODM snapshots, APEX listing and properties stayed fixed. No CosmicUI code was executed.

| Framework inputs | A556B unmatched | A556E unmatched | checkvintf |
|---|---:|---:|---|
| Frozen candidate | 8 | 8 | 65 |
| BYI1 manifest only | 8 | 8 | 65 |
| BYI1 device matrix only | 3 | 3 | 65 |
| Both BYI1 files | 3 | 3 | 65 |

All runs remain **INCOMPATIBLE**. The three remaining instances are audio, GNSS and SNAP. The older matrix describes older contracts. It cannot demonstrate that the newer clients implement them. The BYI1 manifest also omits SDK levels 36 and 37 and the vendor NDK 34 entry present in the donor manifest. Keep the candidate unchanged. These trials assess declarations only and cannot explain a particular reboot. See the [A556B property override](RUNTIME-TEST-MATRIX.md#a556b-build-identity) for the next device check.

## One UI 9 stock control

The private A556E reference was reconstructed in volume order and checked against all five SHA-256 digests and the original checksum manifest before extraction. All four inspected partitions identify A556EXXUIEZJ1. The system reports SM-A556E, One UI 90000, Android 17, SDK 37. The vendor reports the same model, SDK 34 and first API 34. These are self-reported properties and operator-provided hashes. They do not establish an independent Samsung signature check or a regional CSC.

The [compact evidence](../references/eb-stock9-control.json) records all nine case results, matrix hashes and exact unmatched instances. Each row below uses the pinned AOSP binary, six partition mappings, product and board first API 34 and the actual vendor APEX listing for the selected device side. The archived E/B inputs are the earlier SGPU-corrected vendor controls. An empty directory represents an inspected partition with no captured VINTF XML. Each case returned 65 and INCOMPATIBLE.

| Framework snapshot | Device side | Product | Count | Unmatched groups |
|---|---|---|---:|---|
| BYI4 or BYI1 | Corresponding E or B | Local | 3 each | Audio HIDL, GNSS, SNAP |
| EZJ1 | Matched EZJ1 E | EZJ1 | 5 | The three above, Bluetooth Audio and SysInput |
| EZJ1 | BYI4 E | EZJ1 or BYI4 | 7 in either case | The five above, KHDM and ICCC |
| EZJ1 | BYI1 B | EZJ1 or BYI1 | 8 in either case | The seven above and SEM |
| Frozen readback | BYI4 E or BYI1 B | Local | 8 each | The eight in the table above |

The B test uses an E framework as a diagnostic control. There is no B One UI 9 stock reference. Equal counts on B conceal different sets. Relative to the frozen candidate, the EZJ1 framework covers the existing Blockchain, KG and Payment declarations, while Bluetooth Audio and SysInput become unmatched again. B additionally reports SEM. The product variation did not change either result. Supporting an instance in XML cannot prove that its client or service is usable.

Fifty-one of the 54 E vendor VINTF files are byte-identical at the same path across BYI4 and EZJ1, including the top-level manifest and SNAP declaration. The KHDM fragment moves from AIDL v1 to v2, ICCC moves from HIDL 1.0 to AIDL v3 under another filename, and the telephony OEM service fragment changes. Both retained legacy bases lack the newer KHDM and ICCC provider contracts. Keep the matched trusted implementations and the original regional radio stacks intact. A real resolution needs supported framework clients for those legacy providers or a supported OEM combination with independent device evidence. Do not merge XML fragments to change the count.

The [review workflow](../.github/workflows/eb-beta1-review.yml) reruns the One UI 7 control and frozen framework on the same vendor snapshot for each model. It stages the matrix read back from the base image, checks it against the camera build manifest and preserves the original stock matrix. The separate two-declaration experiment still runs as a cross-check. The nine-case evidence checker independently binds the archived control results.

The [control replay](../tools/replay_eb_controls.py) emits `stock-comparison.json` with full instance names and exit codes. The three common findings on each model are audio, GNSS and SNAP. The five additional findings for this port are KHDM, Blockchain, ICCC, KG and Payment. No instance is exclusive to stock. The comparison describes these XML inputs only. A working Night capture on E cannot certify a SNAP transaction, and a shared stock finding still needs review. A changed case, property set, checker digest or matrix requires review. Runtime SKU choice, active APEX state and kernel configuration still limit every offline result. An incompatibility count is neither a list of crashes nor a boot test.

## Stock and module evidence

The [reference](../references/eb-beta1.json) contains exact stock archive, system, product, vendor, ODM, vendor_boot and both DLKM hashes and byte counts by model. Integration audit 49396464245, artifact 16811511466, and SGPU inventory 49439348809, artifact 16831354616, agree on the regional vendor and ODM pins. E matches the BYI4 OTA target for boot, DTBO, vendor_boot and vendor. E system and product are from the matching uploaded super extraction. B system/product use extraction 49451896420 and the [BYI1 reference](../references/byi1-system-reference.json). These are operator-supplied baseline hashes. Independent OEM authentication of every partition remains open.

| Model | Firmware | Stock vendor → corrected vendor bytes | Hardware |
|---|---|---:|---|
| SM-A556E | A556EXXSABYI4 | 1,480,421,376 → 607,727,616 | [Daily use and Night mode reported](RUNTIME-TEST-MATRIX.md#per-model-observations) on Hima's device. Installed vendor digest unconfirmed. |
| SM-A556B | A556BXXSABYI1 | 1,481,334,784 → 608,006,144 | [Runs on one phone](RUNTIME-TEST-MATRIX.md#a556b-working-installation), [boot failure reported on another](RUNTIME-TEST-MATRIX.md#a556b-boot-investigation), same image pair read back on both, B on hold |

The [original vendor build log](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/49456191934/job/152241689723) records both exact corrected image hashes, filesystem readback and SGPU verification. The eight-byte change to `vendor/lib64/libSGPUOpenCL.so` preserved metadata. Both vendors retained those hashes through the base and frozen builds. The earlier round-trip experiment produced different image hashes, so its bytes are excluded. SGPU behavior on the frozen system remains open.

Stock normal-mode ABI reports per model contain 324 modules, 2,785 resolved imports, no observed mismatch and **16,621 unresolved imports**. The result is INCOMPLETE. There are 62 differing module binaries including scsc_mx and scsc_wlan. All eight compared partition images differ. ODM build properties, DTBO, regional radio/Wi-Fi firmware, trusted applications and NFC libraries remain separate. The comparison also identifies B-only secure element and SEM manifests and E-only SSU. Never substitute an E service set for B.

The reference `scripts/audit_module_abi.py` needs full matching module trees and the exact kernel's Module.symvers per device. Stock CRC samples cannot certify Thanatos 6.1.177. Obtain the tester kernel revision, configuration, exports and matching module inventories before any independent ABI verdict. This branch generates no boot, ODM or module images.

## Frozen vendor readback

On 16 December 2026 both vendor entries were read by byte range from the [frozen run](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/49648289587). Their complete image SHA-256 values matched the manifest. The [offline reader](../tools/audit_eb_vendor.py) used the pinned fsck.erofs 1.8.6 binary without mounting, booting or executing vendor code. It compared both extracted trees against the archived stock layout, including every regular file digest, directory path and symbolic link target below the root. The [report](../references/eb-vendor-check.json) contains the results. Extraction does not independently verify original ownership, labels or active mounts.

| Model | Regular files | Directories | Symlinks | Regular files with changed content |
|---|---:|---:|---:|---:|
| SM-A556E | 1,359 | 187 | 189 | 1 |
| SM-A556B | 1,370 | 187 | 189 | 1 |

Both images contain the expected SGPU change. Every other regular file matched its own stock inventory. The shared paths with different E/B digests include the camera HAL, Wi-Fi firmware, regulatory database, radio configuration service, RIL library and NFC library. In particular, the two regulatory files have the same size, as do the RIL binaries. File sizes alone cannot identify a regional set.

The pinned stock layout contains 35 regular files under `vendor/tee` per model. Of 34 common paths, 33 differ by SHA-256. Each model also has one exclusive path. The two `vendor/etc/fstab.*` digests match across models, as do the corresponding `fstab.s5e8845` and `first_stage_ramdisk/fstab.s5e8845` files across the two stock vendor_boot inventories. These are separate comparisons within each location. The stock KeyMint and Gatekeeper service executables match across the models, while `vendor/lib64/libskeymint_cli.so` differs. Preserve the complete regional sets. BootCheck subsequently matched the installed B vendor by full SHA-256. This does not verify running secure firmware or recovery's separate compatibility copy.

The two pinned stock vendor_boot inventories place `exynos-drm`, `mcd-panel`, `mcd-panel-ana6710_a55x`, `mcd-panel-s6e3fc5_a55x` and `sgpu` in the type 3 DLKM ramdisk. The five corresponding module hashes match across stock E and B. The [diagnostic packer](../tools/pack_eb_panic.py) verifies those hashes against both inventories with `--stock`. Matching the separate system_dlkm and vendor_dlkm partitions leaves this ramdisk unverified. A recovery-visible module file also cannot identify the panel fitted or the driver actually loaded during the previous boot.

For each of the five additional VINTF findings, the reader checked the manifest instance, init executable reference, service's direct ELF dependency and interface library SONAME. Both devices expose KHDM v1 and KG v2 through AIDL, and Blockchain, ICCC and Payment through HIDL 1.0. These results agree with the archived vendor inventories. The service binaries and interface libraries for those contracts are identical between E and B. Swapping regional files cannot close these five gaps. This does not prove service startup or successful Binder transactions. Keep the trusted components intact.

## Radio and stability observations

- **Audio policy.** Both vendors contain two distinct policy files. No direct A2DP output route appears in `audio_policy_configuration.xml`. The input-only A2DP sink there serves a different direction. The `audio_policy_configuration_base.xml` file has three A2DP output routes and includes `bluetooth_audio_policy_configuration.xml`, whose Bluetooth module has three corresponding outputs. The Bluetooth audio module, audio proxy, session library and Samsung implementation each directly require the Bluetooth Audio v2 NDK library.
- **Observed route.** The three older E policy dumps name the base XML as their source. All three declare an A2DP output mix port. Only earpiece, speaker and telephony TX appear in the available outputs section. AudioFlinger has no A2DP output in those samples. Those snapshots do not establish an active, connected playback attempt. The separate [earlier SBC trace](../BYI4_FOLLOWUP.md) reached an offload session before route-not-ready and stream-not-started messages. On an SM-A556B [SSC over the audio chip](RUNTIME-TEST-MATRIX.md#ssc-over-the-audio-chip-is-silent) never opened its stream either. Keep the existing policy. Use the [before, playback and reconnect samples](RUNTIME-TEST-MATRIX.md#bluetooth-audio) to isolate availability from audibility.
- **Bluetooth and input.** The donor Bluetooth APEX introduces a JNI dependency on `libScalable_Encoder.so`, present in the ROM. Five other direct lookup misses were outside the scoped search. The SysInput audit found 423 normalized matches of 430 common methods. Two onTransact and five HIDL hash-chain differences remain. The inherited matrix lines cover AIDL v2 in the snapshot. Functional tests remain open. Preserve the signed modules.
- **Wi-Fi and cellular.** Both stock XML sets declare IWifi and IHostapd. Regional mx140 firmware, regulatory databases, secril_config_svc and libsec-ril differ. Earlier 2.4 GHz sharing worked in one trial. getUsableChannels returned NOT_SUPPORTED and 5 GHz hotspot startup was rejected in another. Hima reports a successful 5 GHz client connection. The supplied auto snapshots show 2417 MHz and zero hotspot clients. None demonstrates 5 GHz tethered traffic. Preserve local regulations. Record a spontaneous dual-SIM drop with timing relative to RIL or framework restarts before changing anything.
- **Performance.** The older E capture around five minutes reports 1,708,360 KiB available, 5,853,180 KiB swap free and load 76.10/52.57/23.15. Around seven minutes it reports 3,021,288 KiB available, 5,656,704 KiB swap free and load 50.99/51.40/25.40. These snapshots cannot establish sustained pressure, low-memory kills or a restart loop. The SEM wait and SDHMS exits need a time-correlated trace on each variant. Retain all thermal limits and normal scheduler policy. See the [sampling protocol](RUNTIME-TEST-MATRIX.md).
