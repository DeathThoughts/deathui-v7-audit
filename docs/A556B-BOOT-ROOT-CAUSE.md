# A556B boot failure: first fault and probable cause

**Status: B is NOT boot-validated. HOLD. No flash approval.** This report covers the 17 December SM-A556B incident. It uses the private kernel buffer (`last_kmsg`, SHA-256 `f30ccc0b…dc31f`, 2,097,152 bytes), the tester's BootCheck from 16:59 UTC and three OrangeFox logs. Raw logs stay private. Line numbers refer to that `last_kmsg`. Each claim below carries its level of evidence. No B boot has tested any of it.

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
3. **Product-only test.** Only after steps 1 and 2, and with the maintainer's approval: restore only the tester's product from the official A556BXXSABYI1 firmware, with backup, readback and rollback. The [plan and its kit](A556B-PRODUCT-ONLY-TEST.md) are prepared, not approved. Its read-only `check` also performs step 2. Then one authorized B boot test.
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

This needs no system rebuild. Nothing changes for E, the frozen candidate, vendor, ODM, the DLKMs, the boot chain, SELinux, AVB or encryption.

## Results

| Check | Result |
|---|---|
| `python3 -m unittest discover -s tests` | 127 tests OK: 104 existing and 23 new |
| `bash -n tools/validate-eb-runtime.sh`, `python3 tools/eb_release.py` | OK, "Verified reference" |
| `eb_build_identity.py kmsg` on the private log | `identity_replaced`, one burst at 6.121 s, 18 records, 17 identity keys (7 critical). After `vendor` at line 3570. Candidates `[product]`, attributed to `product`. Loading completes at line 3589. Exit 3. |
| `eb_build_identity.py plan --bootcheck` on the 16:59 report | `blocked`. Blocker `product` (`not_reference`, mapping 2,043,125,760, BYI1 image fits). system, vendor, ODM and both DLKMs verified. Remedy `restore_verified_byi1_product_with_maintainer_approval`. Exit 3. |
| `eb_build_identity.py props` with the real BYI1 ODM (`b1cfe01b…`) and system_dlkm (`86daae6b…`) property files, plus the shared system identity | `coherent`, SDK 37 effective. Both files define only partition-scoped identity. system_dlkm is read as init, like product. |
| `a556b-identity-replay.yml`, simulated | Fake mounts with the real BYI1 ODM and system_dlkm property files. A coherent layout passes. A DZI3-like product fails on two counts. The negative control is caught. A link out of an image, a missing product and an import from product or system all fail. The YAML parses, and every step passes `bash -n` and `shellcheck`, except one intended SC2024 warning. The stock-image check passed on the real ODM and system_dlkm images. |
| `a556b-identity-replay.yml`, real run | [Run 50590403748](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/50590403748), 20 December, upstream `integration/deathui9-beta1-hardening` at `3a44fd6`, `ubuntu-24.04`: `EXACT_REPLAY_COHERENT`. Every input matched its lock pin: product `014fac69…`, ODM `b1cfe01b…`, system_dlkm `86daae6b…`, vendor_dlkm `2e194c38…`, package `a4ff99e2…`, system `a77ef04c…`, B vendor `eb898202…`. Effective identity SDK 37, Android 17, `CP2A.260605.016`, `S741BXXS3AZK1`, nothing replaced, one `vendor_init` denial. Control: `identity_replaced`, SDK 37 → 36 by product, exit 3. No import lines. `/vendor/default.prop` is absent, and init skips it too. Disk: the largest step was the 13,421,772,800-byte unsparsed super; at least 99 GB stayed free. |
| `checkvintf-eb.yml` replay step | Simulated only, before and after the root-read fix. Its real run with product needs the maintainer's source token. |
| Phone | Not tested |

## Requests

Tester, one read-only request, in the same authorized BYI1 OrangeFox session if it is still open:

```sh
python DeathUI9-PanicCheck-v2.zip --product --android-evidence
```

Send the new `PanicCheck-*.json` privately. The product-only kit's read-only `check` (Product ticked in OrangeFox Mount) gives the same reading with all six partition digests and the plan's verdict. Also say what was on the phone before DeathUI 9, for example an Android 16 / One UI 8 or DZI3-based ROM, or a separately flashed product. Do not reboot, flash, format or wipe anything.

Maintainer, in this order:

1. Done: [run 50590403748](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/50590403748) ended `EXACT_REPLAY_COHERENT`, and `product-identity-lines.txt` holds only product-scoped identity. `checkvintf-eb.yml` can still give a second replay over the 1.0.5 base system.
2. When the tester's report arrives, run `python3 tools/eb_build_identity.py plan --bootcheck BootCheck-….json --paniccheck PanicCheck-….json`.
3. Only if both confirm a foreign product: decide whether to approve the [product-only test](A556B-PRODUCT-ONLY-TEST.md). It restores only the tester's product from the official A556BXXSABYI1 firmware, an image with SHA-256 `014fac69…` and 1,885,954,048 bytes. It runs under the rollback plan the release draft requires, with a verified backup. No other partition changes.
4. Read back with BootCheck or PanicCheck until `plan` reports `coherent_pending_boot_test`, then run one authorized B boot test. Until that test passes, B stays experimental and on hold.
