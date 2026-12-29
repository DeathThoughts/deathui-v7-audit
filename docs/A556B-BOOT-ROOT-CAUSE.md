# A556B boot failure: first fault and probable cause

**Status: the cause is not proven and the phone that failed is NOT boot-validated. HOLD. No flash approval.** This report covers the 17 December SM-A556B incident. It uses the private kernel buffer (`last_kmsg`, SHA-256 `f30ccc0b…dc31f`, 2,097,152 bytes), the tester's BootCheck from 16:59 UTC and three OrangeFox logs. Raw logs stay private. Line numbers refer to that `last_kmsg`, except in the [second log's section](#second-kernel-log-20-december). Each claim below carries its level of evidence. No later boot of that phone has tested any of it.

**20 December:** a second tester's SM-A556B, with the same image, failed earlier and for another reason. Its `last_kmsg` shows a boot chain unlike attempt P's. Both of its boots stop in first-stage init on `/system`, before any property file is read, so that log says nothing about product. The product-only test now stops on such a chain.

**21 December:** the same two images [run on the second tester's SM-A556B](RUNTIME-TEST-MATRIX.md#a556b-working-installation) after a full BYI1 restore, read back byte for byte. That phone's product, ODM and DLKMs are the stock BYI1 ones, and SDK 37 stays in effect, as the exact-image replay had predicted. So the frozen system and B vendor do not cause this failure by themselves. ODM and the DLKMs are stock on both phones, which leaves product and the boot chain. The cause stays unproven until the failed phone's product is read.

## Finding

The first fault is in init, before any Android service starts. At 6.121 s init replaced the shared system's build identity: SDK 37, Android 17, `CP2A.260605.016`, `S741BXXS3AZK1`. The replacement was SDK 36, Android 16, `BP4A.251205.006`, `A556BXXSIDZI3`. The replaced values are the installed candidate's own: BootCheck found the frozen system `a77ef04c…` on the phone, and the log shows its identity as the old values. Under AOSP's load order, the only file init still reads at that point that may set these keys is product's property file. The product on this phone is not the A556B's own BYI1 image. The candidate package ships no product, so the installation inherited whatever product was already on the phone. The E is unaffected because it keeps its stock BYI4 product and runs with SDK 37.

| Level | Claim |
|---|---|
| Proven by the log | init replaced the identity at 6.121 s, and this is the first fault recorded |
| Derived, not proven | Product's property file is the source. This follows from AOSP's load order and contexts, and assumes Samsung's init keeps that order. |
| Read from the images | The stock BYI1 product sets no global identity key. Init's order replayed over the exact failed system and B vendor with it keeps SDK 37 ([run 50590403748](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/50590403748)). |
| Probable | The replacement causes the bootloop. SDK 36 under a system built for SDK 37 fits what attempt Q shows, but no Android log of the failing boots survived. |
| Not proven | Product is the only cause. Another fault may sit behind the first one. Only a B boot with the stock BYI1 product can show that. |

## What confirms or refutes it

Each step must pass before the next. Only step 3 writes to a phone, and only with maintainer approval.

1. **Exact-image replay: passed on 20 December** ([run 50590403748](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/50590403748)). [`a556b-identity-replay.yml`](../.github/workflows/a556b-identity-replay.yml) replays init over the files that failed: the frozen system `a77ef04c…` and B vendor `eb898202…` that BootCheck found installed. It adds the hash-verified stock BYI1 product, ODM and DLKMs. It ended `EXACT_REPLAY_COHERENT` with SDK 37 effective, and its `product-identity-lines.txt` shows only product-scoped identity in the BYI1 product (see [Results](#results)). Had it not been coherent, a stock BYI1 product would not fix the B.
2. **Tester readback.** PanicCheck `--product` must find a global Android 16 identity line (`global_dzi3` or `global_sdk36`) in the phone's product property file, and `eb_build_identity.py plan` must name product as the only blocker. If product's file carries no such identity, the attribution is wrong. Then look for a Samsung-specific property source before any product change.
   - This readback is for the first tester's phone. The second tester's phone never read its product ([second log](#second-kernel-log-20-december)), so its product is unknown.
3. **Product-only test.** Only after steps 1 and 2, and with the maintainer's approval: restore only the tester's product from the official A556BXXSABYI1 firmware, with backup, readback and rollback. The [plan and its kit](A556B-PRODUCT-ONLY-TEST.md) are prepared, not approved. Its read-only `check` also performs step 2. Then one authorized B boot test.
   - The test repeats attempt P with only product changed, so the phone must be on P's boot chain. On another chain a boot can stop before product is read, as both boots of the second phone did on 20 December (see the [second log](#second-kernel-log-20-december)). The kit checks the top-level vbmeta's flags.
   - If B boots, product is confirmed as the cause.
   - If B still fails, capture that boot's Android logs (logcat, `last_kmsg`) before changing anything else. Kernel, vendor_boot, TEE and VINTF stay untouched until a log points there.

## Boot timeline

The ring buffer holds the tail of one attempt (Q), a complete later attempt (P) and the recovery boot.

| Attempt | Time | Lines | Event |
|---|---|---|---|
| Q | ≤ 40 s | — | Overwritten. P's bootloader records Q's fingerprint as `…/a55x:16/BP4A.251205.006/A556BXXSIDZI3` (line 13207), so Q also ran with the replaced identity. |
| Q | 40.38–42.15 s | 10261–10560 | The boot animation is still waiting (`service.bootanim.exit = 0`). zygote is started again as pid 1749 at 40.77 s. |
| Q | 42.87 s | 10612 | bootchecker requests `reboot,rescueparty_by_bootchecker R2`. The restart follows at 49.39 s (line 12239). The bootloader records offreason R2 at 17:31:10 UTC, bcnt 53 (line 13215). |
| P | 2.35 s | 344 | The Samsung hard reset key module loads. |
| P | 4.56 s | 2540 | Product mounts as EROFS from dm-2. |
| P | 6.1206 s | 3570 | `vendor_init` is denied `ro.apk_verity.mode` from `/vendor/build.prop`. |
| P | **6.1213–6.1214 s** | **3571–3588** | **18 init override records. 17 replace `ro.build.*` identity keys, the last one replaces a Bluetooth key.** |
| P | 6.1224 s | 3589–3594 | init derives `ro.product.*` from ODM values. "Unified Vendor" renames the product to `r14sxxx`. |
| P | damaged | 4258 | The boot reason persisted from Q is R2. |
| P | 8.11 s | 4918 | The derived fingerprint carries Android 16 and DZI3. |
| P | 12.52 s | 6575–6588 | zygote starts as pid 840. |
| P | 13.76 s | 8118–8119 | Hard Reset Hook panic. This is the tester's forced restart into recovery. |
| Recovery | — | 18113– | PINRESET, then OrangeFox. Its decryption failure is a recovery limitation (see the [investigation](RUNTIME-TEST-MATRIX.md#a556b-boot-investigation)). |

## Why the log points to product (derived)

AOSP init (`PropertyLoadBootDefaults`) reads property files in a fixed order:

1. system
2. system_ext
3. system_dlkm
4. `/vendor/default.prop`
5. `/vendor/build.prop`
6. vendor_dlkm
7. odm_dlkm
8. ODM
9. **product**
10. the debug ramdisk, and only if it exists

Files below `/vendor`, `/odm`, `/vendor_dlkm` and `/odm_dlkm` are checked as `vendor_init`. That context cannot set `ro.build.*`, and a refused value is logged as "Do not have permissions", not as an override. system, system_ext, system_dlkm and product are read as init and may replace earlier values. init logs each replacement without the file name.

The 18 records sit after the denial for `/vendor/build.prop` and before init derives product properties. Between those two points init still reads vendor_dlkm, odm_dlkm, ODM, product and the debug ramdisk. Only product and the debug ramdisk use the init context. No debug ramdisk load was logged, and the B is a user build. That leaves product. system_ext lives inside the verified shared system on the A55: `system_ext_a` does not exist. system_dlkm matched BYI1 and is read before vendor anyway.

This assumes the shared system's Samsung init keeps AOSP's order here. The log alone cannot exclude a Samsung-specific property source. The tester's read-only product check reads product's file itself (step 2 above).

Supporting, but not proof:

- Product is the only one of the six logical partitions BootCheck could not match. Its mapping is 2,043,125,760 bytes. OrangeFox reports about 1,917 MiB of filesystem on it, more than the whole 1,885,954,048-byte BYI1 image, so the content differs. This is not trailing padding.
- init derived `ro.product.brand`, `model` and `name` from the ODM values. A generated product file normally supplies `ro.product.product.*`, which init would prefer. The stock BYI1 ODM, read here and matching `b1cfe01b…`, sets no `ro.product.property_source_order`. Another file could still set it, so this point is not proof.
- The replaced values are an A556B Android 16 system identity: `a55xnaxx-user 16 BP4A.251205.006 A556BXXSIDZI3`, base OS `…DZE4`, and the opposite Bluetooth OPP default. This looks like a system property file copied into product, as some earlier ports do. Which ROM left it is unknown.

## Proven facts and hypotheses

| | Statement | Basis |
|---|---|---|
| Proven | init replaced 17 identity keys at 6.121 s, including SDK 37 → 36, release 17 → 16, ID `CP2A…` → `BP4A…` and incremental `S741BXXS3AZK1` → `A556BXXSIDZI3` | `last_kmsg` 3571–3588. Damaged characters are read by position. |
| Proven | The installed system and B vendor are the frozen candidate. ODM, vendor_dlkm and system_dlkm are BYI1. | BootCheck 16:59 UTC |
| Proven | The product filesystem is larger than the BYI1 product image | BootCheck mapping, OrangeFox statfs, pinned BYI1 length |
| Proven | Q ran with the DZI3 identity and ended in zygote restarts, a boot animation that never exited, and bootchecker R2. P ended in the tester's manual reset. | Lines 13207, 10261–12239, 8118 |
| Proven | The packages ship no product. E keeps stock BYI4 and runs with SDK 37, `CP2A.260605.016` and `S741BXXS3AZK1`. | `eb-beta1.json`, the E 1.0.4 package listing, the 4 December E log |
| Proven | The replaced values are the installed system's own identity | BootCheck verified the frozen system `a77ef04c…` installed. The old values in lines 3571–3588 are its SDK 37 identity. The exact-image replay read the same identity from that system file. |
| Derived | Product's property file is the source of the replacement | AOSP load order and contexts applied to the lines above. `tools/eb_build_identity.py kmsg` reproduces it. It assumes Samsung's init keeps AOSP's order. |
| Probable | The replacement causes the bootloop: PackageManager rejects platform packages that require SDK 37 (`INSTALL_FAILED_OLDER_SDK`), system_server fails, zygote restarts and bootchecker escalates to R2 | Consistent with Q. No Android log survived. |
| Not proven | Product is the only cause | Needs a B boot with the stock BYI1 product |
| Read from the image | The stock BYI1 product file defines no global identity key. Its only global `ro.build.*` key is `ro.build.characteristics=phone`, the system's own value. | `product-identity-lines.txt` of run 50590403748: lines 5–19 and 84 are `ro.product.product.*` and `ro.product.build.*` (SDK 35, `A556BXXSABYI1`), line 85 is `ro.build.characteristics`. The system sets `phone` at its line 117. |
| Simulated on the exact images | With the stock BYI1 product, ODM and DLKMs, init's order keeps the system's identity: SDK 37, Android 17, `CP2A.260605.016`, `S741BXXS3AZK1` | Run 50590403748: `coherent`, nothing replaced. A control product with one added SDK 36 line was caught. This models AOSP's order and contexts, not Samsung's init, and proves no boot. |
| Proven | The second log comes from another phone | The maintainer's report. The chip identifiers in the two logs differ, compared privately and not published. |
| Proven | Both boots of the second phone, 20 December, stopped in first-stage init, because verity for `/system` could not be set up. Neither read a property file. | Second `last_kmsg` 8211–8232 and 19355–19389 |
| Proven | The second phone's boot chain is not P's: vbmeta and init_boot Samsung-signed, first stage sets up verity, no Magisk, no `dyndata` | Both logs, [compared above](#the-boot-chain-is-not-attempt-ps) |
| Proven | The frozen system image has no AVB footer, and its EROFS fills the whole image | Byte ranges of the frozen artifact |
| Derived | On the second phone's chain the frozen system cannot reach product, whatever product holds | AOSP first-stage mount applied to the records above |
| Secondary | The B-only SEM VINTF finding | Present on all offline checks, but E boots despite INCOMPATIBLE. It is not linked to this failure. |
| Excluded | Manual reset, OrangeFox user unlock, CosmicUI parts | The reset was manual. Unlock is a recovery-only issue. CosmicUI ships its S711B donor product with A556B overlays, which cannot carry an A556B DZI3 identity. |

## Product provenance

| | B stock BYI1 | B phone (incident) | B candidate package | Working E | CosmicUI A55 |
|---|---|---|---|---|---|
| Product source | Official A556BXXSABYI1 | Unknown earlier installation | None shipped. The package has system plus the B vendor. | Stock A556EXXSABYI4, kept because the 1.0.4 package is system only | S711B donor product with A556B stock overlays (`patches/product-overlays`) |
| Length | 1,885,954,048 | Mapping 2,043,125,760, filesystem ≈ 1,917 MiB | — | 1,887,694,848 (pin) | not built here |
| SHA-256 | `014fac69…` (run 49451896420) | Not taken: the length differs | — | `4480acd9…` (pin) | — |
| Global build identity in product | None. Only `ro.build.characteristics=phone`, as in the system (run 50590403748). | Android 16, SDK 36, DZI3 (attributed) | — | None effective: runtime SDK 37 | Donor-scoped properties only |
| Effective SDK at boot | — | 36 | 37 by design | 37 | — |

## Second kernel log: 20 December

A second `last_kmsg` (SHA-256 `9552448e…8688`, 2,097,152 bytes) arrived on 20 December from a second tester's SM-A556B. The maintainer reports the same 1.0.5-based image, installed before this branch's changes, and does not know what else that tester flashed. The chip identifiers in the two logs differ, so this is another phone. It stays private, like the first. Line numbers in this section refer to this file.

- The bootloader clock dates its boots 20 December 2026, 14:46 to 14:47.
- Its bootloader is A556BXXSABYI1 (line 11051), like the first phone's.
- Its system partition has the frozen system's length, 6,429,159,424 bytes, not the 1.0.5 base's 6,412,652,544. That fits the maintainer's report. The log cannot show its content.

| Lines | Content |
|---|---|
| 1–9484 | Attempt T, from the start of the buffer to its panic at 3.971 s (line 8232), then the panic dump |
| 9486–11143 | The bootloader of attempt U. Its clock reads 14:46:51 (line 9529). It records T's panic (line 9583). |
| 11144–20645 | Attempt U, from 0 s to its panic at 3.960 s (line 19389), then the panic dump |
| 20647–22357 | The bootloader of the recovery boot. Its clock reads 14:47:12 (line 20690). The keys select recovery (lines 21242–21247). It records U's panic (line 20744). |

### Both attempts stop in first-stage init

| Lines in T | Record |
|---|---|
| 8198–8208 | init creates system_a, odm_a, product_a, system_dlkm_a, vendor_a and vendor_dlkm_a as dm-0 to dm-5 |
| 8211 | `Returning avb_handle with status: Success`: the top-level vbmeta disables neither verification nor the hashtree |
| 8212 | `AVB footer verification failed at offset 6429159360`: the system partition is 6,429,159,424 bytes, the frozen system's length, and ends in no AVB footer |
| 8215–8216 | `Failed to load offline vbmeta for /system`, then `Fallback to built-in hashtree for /system` |
| 8217 | The verity table comes from the top-level vbmeta: 1,732,735 data blocks of 4 KiB, a 7,097,282,560-byte system |
| 8221–8223 | `Hash device is too small (-E2BIG)`, and the table does not load |
| 8226–8229 | `Failed to setup verity for '/system'`, `Failed to mount /system`, `Failed to mount required partitions early ...` |
| 8230–8232 | `InitFatalReboot: signal 6`, then `Kernel panic - not syncing: Attempted to kill init! exitcode=0x00000600` |

U repeats each record at lines 19355–19389. Neither attempt reaches the point where init reads property files.

The frozen system has no footer of its own. Read from the frozen artifact by HTTP byte ranges, `system-OFFLINE.img` is a bare EROFS image. Its superblock counts 1,569,619 blocks of 4 KiB, exactly the file's 6,429,159,424 bytes. Its last 64 bytes hold no `AVBf` footer, and its last MiB holds no `AVB0` header. With no hash tree in the image, dm-verity has nothing to check it against, so it can only be mounted without verity (derived).

### The boot chain is not attempt P's

| | First phone, 17 December: P and its recovery boot | Second phone, 20 December: T, U and their recovery boot |
|---|---|---|
| Top-level vbmeta | `HASH_MISMATCH` and `VERIFICATION_DISABLED bit is set`. Samsung signature invalid. `vbmeta type` 3. Lines 13575–13577, 19204–19217, 19264. | Samsung signature valid. `vbmeta type` 1. `androidboot.veritymode=enforcing`. Lines 10801, 10850, 10895. |
| init_boot | Signature invalid (19257). Magisk's init logs its second stage (2565). | Signature valid (10841). No Magisk record. |
| vendor_boot | Custom, signature invalid (13617, 19248–19249) | Custom, its hash differs from the vbmeta descriptor (10797, 10834) |
| boot and dtbo | Valid (13603, 19224, 19235) | Valid (10809, 10820) |
| First-stage AVB | `Failed to read vbmeta partitions.` (2437): no first-stage fstab entry names a vbmeta partition. No `libfs_avb` record follows. `/system` mounts from dm-0 with no verity device (2516). `ro.boot.veritymode` is empty (5524). | `libfs_avb` opens the top-level vbmeta (8211) and sets up verity for `/system` from it (8212–8217) |
| Logical partitions | Include `dyndata` as dm-5 (2510) | No `dyndata` (8198–8208) |
| Knox Guard state, as logged | Broken (13664, 19299) | Completed (10896) |
| Verified boot state | orange (13632, 19267) | orange (10866) |

The first log's lines are damaged in place and are read by position, as in the timeline above. Samsung's `vbmeta type` and Knox Guard fields are quoted, not interpreted.

What this shows:

- **Nothing about product.** Neither attempt read a property file. The first phone's finding of 17 December stands as it was.
- **The second phone fails earlier, and for another reason (proven by its log).** On both boots, first-stage init cannot set up verity for `/system` and panics. The Samsung vbmeta describes a 7,097,282,560-byte system, and the frozen system has no footer of its own. The second boot fails the same way, and the keys then select recovery.
- **Its boot chain is not P's.** Its vbmeta and init_boot carry a valid Samsung signature, it has no Magisk, its first stage sets up verity for `/system`, and its super has no `dyndata`. What that tester flashed, and how, is not known. The tester later described it: the BYI1 firmware, the frozen pair flashed with TWRP, the stock boot and Samsung's own vbmeta.
- **On this chain the frozen system cannot reach product, whatever product holds** (derived). A product-only test on this chain would show nothing about product.
- **P mounted `/system` without verity.** Its first stage found no vbmeta partition (2437) and mounted system directly (2516). In AOSP that happens when no first-stage fstab entry asks for AVB, and vbmeta is then not opened at all (derived). P's bootloader also found verification disabled in vbmeta (13577), which on its own would skip verity for `/system` too (derived). The log does not say what made P's fstab ask for no AVB, a custom vendor_boot or Magisk.

### The kit's boot-chain gate

The product-only kit now reads the first 124 bytes of the top-level vbmeta, read-only, and takes the header's flags. `check` and `write` go on only when `VERIFICATION_DISABLED` is set, as in P. Otherwise they end `boot_chain_not_as_failed_boot`, or `boot_chain_unreadable`, and write nothing. `rollback` never depends on the gate.

The gate reads only that flag. With it set, first stage skips verity for `/system`, so the boot can reach product (derived). A phone whose fstab asks for no AVB, as P's did, could reach product with the flag clear too. The gate still stops there, because that chain is not P's. It does not read init_boot (Magisk ran in P), vendor_boot or the first-stage fstab, and BootCheck recorded none of them on 17 December. With the flag as in P, the test repeats P only as far as those match too. On the second phone's chain the gate stops the test.

This report does not recommend a boot chain. Which chain B runs DeathUI on is the maintainer's decision. The test never writes vbmeta, init_boot or vendor_boot, and nothing here calls for CosmicUI's `vbmeta-patch` (see the [handoff's constraints](A556B-HANDOFF.md#constraints)).

## Change

- [`references/eb-a556b-plan-v1.json`](../references/eb-a556b-plan-v1.json) is the versioned B partition plan, bound to the frozen candidate's lock hash:
  - system and vendor come from the candidate;
  - product, ODM, vendor_dlkm and system_dlkm must be the model's own BYI1 images;
  - the boot chain, data and EFS are never written;
  - product is accepted by whole digest, or by a digest of the BYI1-length prefix when the EROFS extent ends inside it.
- [`tools/eb_build_identity.py`](../tools/eb_build_identity.py) works offline and has three modes:
  - `kmsg` attributes init override records in a private kernel log and emits fixed labels only;
  - `props` replays init's order and contexts over extracted property files;
  - `plan` checks BootCheck or PanicCheck reports against the plan.
- [`a556b-identity-replay.yml`](../.github/workflows/a556b-identity-replay.yml) replays the exact failed images, as Codex's review asked:
  - it checks the frozen package, the inventory and every image digest against `references/eb-beta1.json`;
  - it reads each `build.prop` as root, only from inside its own image, and records the BYI1 product's identity lines;
  - a negative control must be caught: one foreign SDK line added to the same product;
  - it fails if the replay is not coherent or loses the plan identity, and if a file in init's own context imports a file the replay did not read.

  GitHub dispatches only a workflow it already knows. Like `eb-provider-review.yml`, this one runs once by itself when the file lands on `integration/deathui9-beta1-hardening`. After that it runs only when dispatched.
- [`checkvintf-eb.yml`](../.github/workflows/checkvintf-eb.yml) replays the older 1.0.5 base system with the BYI1 product and ODM and writes `report/B-build-identity.json`. It now reads `build.prop` as root: Android images store it as `0600 root:root`, the stock BYI1 ODM included, so the first version would have failed on a real runner.

- [`tools/eb_product_restore.py`](../tools/eb_product_restore.py), the product-only kit, reads the top-level vbmeta's flags and stops on another boot chain, as [above](#the-kits-boot-chain-gate). It only reads vbmeta.

This needs no system rebuild. Nothing changes for E, the frozen candidate, vendor, ODM, the DLKMs, the boot chain, SELinux, AVB or encryption.

## Results

| Check | Result |
|---|---|
| `python3 -m unittest discover -s tests` | 147 tests OK: 104 earlier, 23 for the identity tool and 20 for the product-only kit |
| `bash -n tools/validate-eb-runtime.sh`, `python3 tools/eb_release.py` | OK, "Verified reference" |
| `eb_build_identity.py kmsg` on the private log | `identity_replaced`, one burst at 6.121 s, 18 records, 17 identity keys (7 critical). After `vendor` at line 3570. Candidates `[product]`, attributed to `product`. Loading completes at line 3589. Exit 3. |
| `eb_build_identity.py plan --bootcheck` on the 16:59 report | `blocked`. Blocker `product` (`not_reference`, mapping 2,043,125,760, BYI1 image fits). system, vendor, ODM and both DLKMs verified. Remedy `restore_verified_byi1_product_with_maintainer_approval`. Exit 3. |
| `eb_build_identity.py props` with the real BYI1 ODM (`b1cfe01b…`) and system_dlkm (`86daae6b…`) property files, plus the shared system identity | `coherent`, SDK 37 effective. Both files define only partition-scoped identity. system_dlkm is read as init, like product. |
| `a556b-identity-replay.yml`, simulated | Fake mounts with the real BYI1 ODM and system_dlkm property files. A coherent layout passes. A DZI3-like product fails on two counts. The negative control is caught. A link out of an image, a missing product and an import from product or system all fail. The YAML parses, and every step passes `bash -n` and `shellcheck`, except one intended SC2024 warning. The stock-image check passed on the real ODM and system_dlkm images. |
| `a556b-identity-replay.yml`, real run | [Run 50590403748](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/50590403748), 20 December, upstream `integration/deathui9-beta1-hardening` at `3a44fd6`, `ubuntu-24.04`: `EXACT_REPLAY_COHERENT`. Every input matched its lock pin: product `014fac69…`, ODM `b1cfe01b…`, system_dlkm `86daae6b…`, vendor_dlkm `2e194c38…`, package `a4ff99e2…`, system `a77ef04c…`, B vendor `eb898202…`. Effective identity SDK 37, Android 17, `CP2A.260605.016`, `S741BXXS3AZK1`, nothing replaced, one `vendor_init` denial. Control: `identity_replaced`, SDK 37 → 36 by product, exit 3. No import lines. `/vendor/default.prop` is absent, and init skips it too. Disk: the largest step was the 13,421,772,800-byte unsparsed super; at least 99 GB stayed free. |
| `checkvintf-eb.yml` replay step | Simulated only, before and after the root-read fix. Its real run with product needs the maintainer's source token. |
| Second `last_kmsg` (second phone, 20 December), read by hand | Two attempts, both stopped by dm-verity on `/system` in first-stage init at 3.97 s and 3.96 s, then recovery by the keys. No property loading, no Magisk record. Top-level vbmeta and init_boot Samsung-signed, vendor_boot custom, verity `enforcing`. Line numbers in the [section above](#second-kernel-log-20-december). |
| Frozen `system-OFFLINE.img`, read by HTTP byte ranges | Bare EROFS: 1,569,619 blocks of 4 KiB, the whole 6,429,159,424 bytes. No `AVBf` footer in the last 64 bytes, no `AVB0` in the last MiB. |
| Product-only kit's boot-chain gate | 20 unit tests, including flags 3, 2, 0 and 1, a bad magic, a short read, a missing vbmeta and the A556E bootloader. The vbmeta read passes under dash, mksh with busybox, mksh with toybox and busybox ash. On a simulated phone all 62 checks pass, including a write refused on verification enabled, a `check` that names it, a missing vbmeta, and a rollback that ignores the gate. |
| Phone | Not tested |

## Requests

First tester (the 17 December phone), read-only, in OrangeFox on BYI1 with ADB already authorized:

1. In OrangeFox, go to Mount and tick Product. Then run the product-only kit's read-only check. The maintainer builds the kit from this branch.

   ```sh
   python DeathUI9-A556B-ProductRestore.zip check
   ```

   It hashes all six logical partitions, reads product's property file and reads the top-level vbmeta's flags. For the product reading alone, `python DeathUI9-PanicCheck-v2.zip --product --android-evidence` still works.
2. Send the `ProductRestore-check-*.json` privately.
3. Say what was on the phone before DeathUI 9, for example an Android 16 / One UI 8 or DZI3-based ROM, or a separately flashed product.

Second tester (the 20 December phone):

1. Done: the tester described the installation. The phone was then installed again and works ([record](RUNTIME-TEST-MATRIX.md#a556b-working-installation)).
2. Done: its product, ODM and DLKMs equal stock BYI1, and SDK 37 is in effect.

Neither tester should reboot, flash, format or wipe anything for this. Do not change vbmeta, init_boot or vendor_boot to get past the check.

Maintainer, in this order:

1. Done: [run 50590403748](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/50590403748) ended `EXACT_REPLAY_COHERENT`, and `product-identity-lines.txt` holds only product-scoped identity. `checkvintf-eb.yml` can still give a second replay over the 1.0.5 base system.
2. Done: the second phone, which failed twice under Samsung's own vbmeta, was installed again and runs the frozen pair. The product-only test runs only where the kit reads vbmeta's flags as P's.
3. When the first tester's report arrives, read the kit check's plan verdict, or run `python3 tools/eb_build_identity.py plan --bootcheck BootCheck-….json --paniccheck PanicCheck-….json`.
4. Only if both confirm a foreign product, on P's chain: decide whether to approve the [product-only test](A556B-PRODUCT-ONLY-TEST.md). It restores only the tester's product from the official A556BXXSABYI1 firmware, an image with SHA-256 `014fac69…` and 1,885,954,048 bytes. It runs under the rollback plan the release draft requires, with a verified backup. No other partition changes.
5. Read back with BootCheck or PanicCheck until `plan` reports `coherent_pending_boot_test`, then run one authorized boot test of that phone. B stays on hold until the maintainer decides.
