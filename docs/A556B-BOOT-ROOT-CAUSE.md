# A556B boot failure: root cause

**Status: B is NOT boot-validated. HOLD. No flash approval.** This report covers the 17 December SM-A556B incident. It uses the private kernel buffer (`last_kmsg`, SHA-256 `f30ccc0b…dc31f`, 2,097,152 bytes), the tester's BootCheck from 16:59 UTC and three OrangeFox logs. Raw logs stay private. Line numbers refer to that `last_kmsg`.

## Finding

The first fault is in init, before any Android service starts. At 6.121 s init replaced the shared system's build identity: SDK 37, Android 17, `CP2A.260605.016`, `S741BXXS3AZK1`. The replacement was SDK 36, Android 16, `BP4A.251205.006`, `A556BXXSIDZI3`. The only file init can still read at that point is product's property file. The product on this phone is not the A556B's own BYI1 image. The candidate package ships no product, so the installation inherited whatever product was already on the phone. The E is unaffected because it keeps its stock BYI4 product, which carries no global build identity.

Confidence: high that the identity replacement comes first and that product is its source. Medium-high on how the SDK 36 identity then breaks the framework, because no Android log of the failing boots survived.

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

## Why the log points to product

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

This assumes the shared system's Samsung init keeps AOSP's order here. The log alone cannot exclude a Samsung-specific property source. The read-only product check in the requests below reads product's file itself.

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
| Derived | Product's property file is the source of the replacement | AOSP load order and contexts applied to the lines above. `tools/eb_build_identity.py kmsg` reproduces it. |
| Hypothesis | PackageManager rejects platform packages that require SDK 37 (`INSTALL_FAILED_OLDER_SDK`), system_server fails, zygote restarts and bootchecker escalates to R2 | Consistent with Q. No Android log survived. |
| Hypothesis | The stock BYI1 product file defines no global `ro.build.*` | AOSP's generator and the E control. The hash-verified BYI1 ODM and system_dlkm files from the same build carry only partition-scoped identity. The CI replay below checks product against the real image. |
| Secondary | The B-only SEM VINTF finding | Present on all offline checks, but E boots despite INCOMPATIBLE. It is not linked to this failure. |
| Excluded | Manual reset, OrangeFox user unlock, CosmicUI parts | The reset was manual. Unlock is a recovery-only issue. CosmicUI ships its S711B donor product with A556B overlays, which cannot carry an A556B DZI3 identity. |

## Product provenance

| | B stock BYI1 | B phone (incident) | B candidate package | Working E | CosmicUI A55 |
|---|---|---|---|---|---|
| Product source | Official A556BXXSABYI1 | Unknown earlier installation | None shipped. The package has system plus the B vendor. | Stock A556EXXSABYI4, kept because the 1.0.4 package is system only | S711B donor product with A556B stock overlays (`patches/product-overlays`) |
| Length | 1,885,954,048 | Mapping 2,043,125,760, filesystem ≈ 1,917 MiB | — | 1,887,694,848 (pin) | not built here |
| SHA-256 | `014fac69…` (run 49451896420) | Not taken: the length differs | — | `4480acd9…` (pin) | — |
| Global build identity in product | None expected. Not read here; the CI replay checks it. | Android 16, SDK 36, DZI3 (attributed) | — | None effective: runtime SDK 37 | Donor-scoped properties only |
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
- [`checkvintf-eb.yml`](../.github/workflows/checkvintf-eb.yml) also replays the real mounted files and writes `report/B-build-identity.json`: the shared system, the B vendor, the BYI1 ODM and the hash-verified BYI1 product.

This needs no system rebuild. Nothing changes for E, the frozen candidate, vendor, ODM, the DLKMs, the boot chain, SELinux, AVB or encryption.

## Results

| Check | Result |
|---|---|
| `python3 -m unittest discover -s tests` | 127 tests OK: 104 existing and 23 new |
| `bash -n tools/validate-eb-runtime.sh`, `python3 tools/eb_release.py` | OK, "Verified reference" |
| `eb_build_identity.py kmsg` on the private log | `identity_replaced`, one burst at 6.121 s, 18 records, 17 identity keys (7 critical). After `vendor` at line 3570. Candidates `[product]`, attributed to `product`. Loading completes at line 3589. Exit 3. |
| `eb_build_identity.py plan --bootcheck` on the 16:59 report | `blocked`. Blocker `product` (`not_reference`, mapping 2,043,125,760, BYI1 image fits). system, vendor, ODM and both DLKMs verified. Remedy `restore_verified_byi1_product_with_maintainer_approval`. Exit 3. |
| `eb_build_identity.py props` with the real BYI1 ODM (`b1cfe01b…`) and system_dlkm (`86daae6b…`) property files, plus the shared system identity | `coherent`, SDK 37 effective. Both files define only partition-scoped identity. system_dlkm is read as init, like product. |
| Workflow replay step | Exercised on a simulated mount layout only. The real run with product needs the maintainer's source token. |
| Phone | Not tested |

## Requests

Tester, one read-only request, in the same authorized BYI1 OrangeFox session if it is still open:

```sh
python DeathUI9-PanicCheck-v2.zip --product --android-evidence
```

Send the new `PanicCheck-*.json` privately. Also say what was on the phone before DeathUI 9, for example an Android 16 / One UI 8 or DZI3-based ROM, or a separately flashed product. Do not reboot, flash, format or wipe anything.

Maintainer, in this order:

1. Run `checkvintf-eb.yml` manually. `report/B-build-identity.json` should show `coherent`, SDK 37 with the real BYI1 product.
2. Run `python3 tools/eb_build_identity.py plan --bootcheck BootCheck-….json --paniccheck PanicCheck-….json`.
3. If product is confirmed foreign, decide whether to restore only the tester's product from the official A556BXXSABYI1 firmware. Accept only an image with SHA-256 `014fac69…` and 1,885,954,048 bytes, under the rollback plan the release draft requires. No other partition changes.
4. Read back with BootCheck or PanicCheck until `plan` reports `coherent_pending_boot_test`, then run one authorized B boot test. Until that test passes, B stays experimental and on hold.
