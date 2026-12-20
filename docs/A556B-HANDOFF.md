# DeathUI 9: SM-A556B boot failure, handoff

**Status: root cause found and B-specific fix pushed. B is NOT boot-validated. HOLD. No flash approval.**

## Summary

- **Root cause:** the A556B's product partition is not its own stock BYI1 product. Its build.prop carries a global Android 16 identity: `ro.build.version.sdk=36`, release 16, `BP4A.251205.006`, `A556BXXSIDZI3`.
- **How it breaks the boot:** init reads product last, so at boot it overwrites the shared DeathUI system's identity: SDK 37, Android 17, `CP2A.260605.016`, `S741BXXS3AZK1`.
- **Why B and not E:** the candidate package ships no product, so B inherited whatever an earlier installation left there. E keeps its stock BYI4 product, and its runtime identity stays SDK 37.
- **What was done:**
  - a versioned B partition plan requiring B's own BYI1 product;
  - an offline checker for property precedence, kernel-log attribution and the plan;
  - 23 tests;
  - a real-image CI replay step;
  - a forensic report.
- **Constraints kept:** no system rebuild, and nothing changes for E.
- **Next:** read B's product read-only, run the CI replay, then the maintainer decides on restoring only the verified BYI1 product. After that, one authorized B boot test.

## Repositories and branch

| Item | Value |
|---|---|
| Work branch | `DeathThoughts/deathui-v7-audit` → `claude/quirky-franklin-0vjtow`. The fix ends at `8728597`; this handoff was committed on top of it. |
| Base | `neguinmaisbrabo-design/deathui-v7-audits` → `integration/deathui9-beta1-hardening` at `c381250` |
| Frozen candidate commit | `ec0d526`, the HEAD of `integration/deathui9-a556b`, pinned in `references/eb-beta1.json` |
| PR | None opened |

Commits on top of `c381250`:

1. `6de3679`, the patch: `references/eb-a556b-plan-v1.json` and `tools/eb_build_identity.py`.
2. `08fc7da`, the tests: `tests/test_eb_build_identity.py` and a replay step in `.github/workflows/checkvintf-eb.yml`.
3. `46cdcc5` and `8728597`, the results: `docs/A556B-BOOT-ROOT-CAUSE.md`, plus links from `docs/BETA1-STATUS.md` and `docs/RUNTIME-TEST-MATRIX.md`.

## Constraints

These carry over from the original handoff. Keep them.

- **No device writes without the maintainer's approval:** no flash, format, wipe, factory reset, key deletion, data unlock or bootloader change. Device checks are read-only, in an already authorized OrangeFox session.
- **No security bypass:** never mock or bypass Knox Guard, TEE, payment, encryption, AVB or signature checks. Keep SELinux enforcing. Do not suppress BootChecker. Do not remove policies to hide denials.
- **Do not copy a boot chain or security component blindly.** CosmicUI's `vbmeta-patch` sets flags 0x03, which disables AVB. Do not copy it.
- **Ask first:** get maintainer approval before any heavy build, large download or installation. Avoid system rebuilds and re-downloading multi-GB images.
- **E is out of scope:** do not modify E to fix B. The SM-A556E is a daily driver.
- **Frozen files:** never edit `references/eb-beta1.json`. `tools/eb_release.py` pins it with `LOCK_SHA256`. Version new manifests instead.
- **Partition provenance:** never choose product by filename or size alone. Accept it by SHA-256, and by EROFS extent for a prefix.
- **Private logs:** keep raw logs private and redact user identifiers. The `last_kmsg` holds several boots in one ring buffer; they are not independent samples.
- **Patch discipline:** one causal hypothesis per patch. Patch, tests and results go in separate commits.
- **No success claims** without an authorized B hardware test. B stays experimental.
- **Wrong project:** this is not OneOS/EvoX for the S23.

## Evidence

The private inputs stay with the maintainer:

- `last_kmsg_1`, SHA-256 `f30ccc0b6eb4a0ed119799ec5be8d544f4c9cfabe555dc9161622c33a0ddc31f`, 2,097,152 bytes;
- `BootCheck-20261217-165902-….json`;
- OrangeFox `recovery.log`, `logcat.log` and `dmesg_2.log`.

### Ring buffer layout of `last_kmsg`

| Lines | Content |
|---|---|
| 1 to ~10219 | Attempt P, from 2.335 s |
| 10220–12439 | Tail of the earlier attempt Q |
| 12440–13898 | P's bootloader |
| 13899 to ~18100 | P's kernel, 0–2.25 s |
| 18110 onward | The recovery boot |

Damaged bytes are in-place substitutions: bit flips and NULs. Number lines by `\n` only.

### Timeline

| Attempt | Time | Lines | Event |
|---|---|---|---|
| Q | ≤ 40 s | — | Overwritten. P's bootloader "build info" records Q's fingerprint as `…/a55x:16/BP4A.251205.006/A556BXXSIDZI3` (line 13207), so Q also ran with the replaced identity. |
| Q | 40.38–42.15 s | 10261–10560 | `service.bootanim.exit = 0` repeats. zygote is started again as pid 1749 at 40.77 s. |
| Q | 42.87 s | 10612 | bootchecker requests `reboot,rescueparty_by_bootchecker R2`. The restart follows at 49.39 s (line 12239). Offreason R2 at 17:31:10 UTC, bcnt 53 (line 13215). |
| P | 4.56 s | 2540 | product mounts as EROFS from dm-2. |
| P | 6.1206 s | 3570 | `vendor_init` is denied `ro.apk_verity.mode` in `/vendor/build.prop`. |
| P | **6.1213–6.1214 s** | **3571–3588** | **18 "Overriding previous property" records.** 17 are `ro.build.*`, including SDK 37→36, sdk_full 37.0→36.1, release 17→16, id CP2A→BP4A and incremental S741BXXS3AZK1→A556BXXSIDZI3. The last record is `bluetooth.profile.opp.enabled`. |
| P | 6.1224 s | 3589–3594 | init derives `ro.product.*` from the ODM values. "Detected Unified Vendor" renames the product to `r14sxxx`. |
| P | 12.52 s | 6575–6588 | zygote starts as pid 840. |
| P | 13.76 s | 8118–8119 | Hard Reset Hook panic. This is the tester's manual forced restart, not a fault. |
| Recovery | — | 18113 onward | PINRESET, then OrangeFox R12.0_8. Its user-0 decryption failure is a recovery limitation. |

### Attribution: why product

AOSP `PropertyLoadBootDefaults` reads property files in this order:

1. system
2. system_ext
3. system_dlkm
4. `/vendor/default.prop`
5. `/vendor/build.prop`
6. vendor_dlkm
7. odm_dlkm
8. odm
9. **product**
10. the debug ramdisk, only if it exists

Files under `/vendor`, `/odm`, `/vendor_dlkm` and `/odm_dlkm` are checked as `vendor_init`. That context cannot set `ro.build.*`: a refused value is logged as "Do not have permissions", not as an override. system, system_ext, system_dlkm and product use the init context.

The override burst comes after the vendor build.prop denial and before init derives product properties. In that window only product and the debug ramdisk use the init context. No debug ramdisk load was logged, and the phone runs a user build. That leaves product.

system_ext is inside the shared system image: `system_ext_a` does not exist. system_dlkm matched BYI1 and is read before vendor anyway.

**Caveat:** this assumes the system's Samsung init keeps AOSP's order. A Samsung-specific property source cannot be excluded from the log alone. The read-only PanicCheck `--product` run reads product's file directly.

### Proven facts and hypotheses

- **Proven:**
  - The identity replacement at 6.121 s (lines above).
  - BootCheck at 16:59 UTC:
    - system matches the candidate (`a77ef04c…`, 6,429,159,424 B);
    - the B vendor matches the candidate (`eb898202…`, 608,006,144 B);
    - ODM, vendor_dlkm and system_dlkm match BYI1;
    - product is unverified: the mapping is 2,043,125,760 B against the BYI1 file's 1,885,954,048 B.
  - OrangeFox reports a product filesystem of about 1,917 MiB. That is larger than the whole BYI1 image, so the content differs; it is not padding.
  - Q ran with the DZI3 identity and ended in R2.
  - The packages ship no product.
  - E's runtime identity is SDK 37: its 4 December log shows Play Store reporting `sdk=37` and `buildId=CP2A.260605.016`.
- **Derived:** product's property file is the source, from the load order and contexts above. `tools/eb_build_identity.py kmsg` reproduces it.
- **Hypotheses:**
  - With SDK 36, PackageManager rejects platform APKs whose minSdk is 37 (`INSTALL_FAILED_OLDER_SDK`). system_server then fails, zygote restarts and R2 follows. No Android logcat of a failing boot survived.
  - The stock BYI1 product file defines no global `ro.build.*`. The CI replay checks this.
- **Not the cause:**
  - The manual Hard Reset Hook.
  - The OrangeFox unlock failure.
  - CosmicUI. Its product is the S711B donor product with A556B overlays, so it cannot carry an A556B DZI3 identity.
- **Secondary:** the B-only SEM VINTF finding (`ISehSem`). It is not linked to this failure: E boots although checkvintf also returns INCOMPATIBLE for E.

### Product provenance

| | B stock BYI1 | B phone (incident) | B candidate package | Working E | CosmicUI A55 |
|---|---|---|---|---|---|
| Source | Official A556BXXSABYI1 | Unknown earlier installation | No product shipped (system plus B vendor) | Stock A556EXXSABYI4, kept because the 1.0.4 package is `system.img` only | S711B donor product with A556B overlays |
| Bytes | 1,885,954,048 | Mapping 2,043,125,760, filesystem ≈ 1,917 MiB | — | 1,887,694,848 | — |
| SHA-256 | `014fac69093b864f02e142de67a6447ddff8939ce7ef8fd6702f9c830a282acc` | Not taken | — | `4480acd9…` | — |
| Global `ro.build.*` in product | None expected; the CI replay checks it | Android 16, SDK 36, DZI3 (attributed) | — | None effective | Donor-scoped only |

The BYI1 product pin comes from `references/byi1-system-reference.json`: run 49451896420, artifact 16839597832.

## What was implemented

### `references/eb-a556b-plan-v1.json`

This is the B partition plan, schema 1.

- **Binding:** it is bound to `eb_release.LOCK_SHA256`, with status `EXPERIMENTAL_OFFLINE_NOT_FLASH_APPROVED`, `flash_approved: false` and `hardware: NOT TESTED`.
- **Partitions:** system and vendor come from the candidate. product, odm, vendor_dlkm and system_dlkm must be stock BYI1.
- **`never_written`:** boot, init_boot, vendor_boot, dtbo, vbmeta, recovery, metadata, userdata and efs.
- **`product_acceptance`:** `whole_digest`, or `prefix_digest_within_filesystem`: the BYI1-length prefix hash matches and the EROFS extent is not larger than the reference.
- **`identity`:** SDK 37, release 17, `CP2A.260605.016` and `S741BXXS3AZK1`, which is the lock's `donor`.

### `tools/eb_build_identity.py`

An offline, read-only tool with no device, mount, network or flash operations. It has three modes:

- **`kmsg LOG`** parses init override records in a damaged kernel log.
  - Positional fuzzy matching tolerates bit flips. NUL is kept as a substitution. Lines are split on `\n` only.
  - It groups records into bursts, anchors them to file records ("Do not have permissions", "Couldn't load property file", "Loading /debug_ramdisk…", "Setting product property", the boot banner), and attributes a burst when exactly one init-context file remains possible.
  - It emits fixed labels only: known keys and a few known value tokens.
  - Exit codes: 3 for `identity_replaced`, 0 for no records, 2 otherwise.
- **`props --file LABEL=FILE …`** replays AOSP order and contexts. It models only the `vendor_init` restriction on `ro.build.*`.
  - It returns `coherent`, `foreign_build_props` or `identity_replaced`, with the effective and system identity.
  - Exit codes: 0 for coherent, 3 otherwise.
- **`plan --bootcheck JSON --paniccheck JSON`** checks existing BootCheck and PanicCheck v2 reports against the plan.
  - Partition rows read `verified`, `verified_prefix`, `not_reference`, `other_variant_or_build`, `not_checked` or `unavailable`.
  - The result is `coherent_pending_boot_test` (exit 0), `blocked` (exit 3, with remedy `restore_verified_byi1_product_with_maintainer_approval`) or `incomplete` (exit 2).
  - PanicCheck `hints_only` markers count as hints, never as a verdict.

### `tests/test_eb_build_identity.py`

23 tests on synthetic data only. They cover:

- the incident precedence, stock layout, vendor_init denials and the E control;
- damaged records with NUL/NEL, debug ramdisk, missing-file and boot boundaries, and the privacy of values;
- plan schema mutations and the BootCheck/PanicCheck verdicts, including the prefix restore and an E product on a B.

### `.github/workflows/checkvintf-eb.yml`

A new step inside the B loop runs `audit/tools/eb_build_identity.py props` over the mounted real files:

- the 1.0.5 shared system `f35c48bd…` (`build.prop`, `system_ext/etc/build.prop`);
- the B vendor (`default.prop`, `build.prop`);
- the BYI1 ODM;
- the hash-verified BYI1 product.

It writes `report/B-build-identity.json` and an exit-code file, and records missing files as input gaps. It needs the `DEATHUI_SOURCE_TOKEN` secret. It was exercised only on a simulated mount layout, not with the real images. It runs on `workflow_dispatch` or on a push of that workflow file to `integration/deathui9-a556b`.

## Validation done

| Check | Result |
|---|---|
| `python3 -m unittest discover -s tests` | 127 OK: 104 existing and 23 new |
| `bash -n tools/validate-eb-runtime.sh`, `python3 tools/eb_release.py` | OK, "Verified reference" |
| `kmsg` on the private log | `identity_replaced`. One burst at 6.121 s, 18 records, 17 identity keys. After `vendor` (line 3570), candidates `[product]`, attributed `product`, load complete at line 3589. |
| `plan --bootcheck` on the 16:59 report | `blocked`. The only blocker is `product` (`not_reference`). BYI1 fits the mapping: 1,885,954,048 ≤ 2,043,125,760. |
| `props` with the real BYI1 ODM (`b1cfe01b…`) and system_dlkm (`86daae6b…`) property files | `coherent`, SDK 37 stays effective. Both carry only partition-scoped identity. |
| CI replay with the real BYI1 product | Not run (token) |
| Phone | Not tested |

No workflow ran on the branch: all push triggers are limited to other branches.

## Next steps, in order

1. **Tester, read-only, in the same authorized BYI1 OrangeFox session:** `python DeathUI9-PanicCheck-v2.zip --product --android-evidence`. Collect the `PanicCheck-*.json` privately, and ask what was installed before DeathUI 9 (any Android 16 / One UI 8 / DZI3-based ROM or separately flashed product). No reboot, flash or wipe.
2. **Maintainer:** run `checkvintf-eb.yml` manually and check `report/B-build-identity.json`.
   - If `coherent`: the stock BYI1 product is safe.
   - If not: stop. The plan's premise fails and must be re-planned before any restore.
3. **Run** `python3 tools/eb_build_identity.py plan --bootcheck <BootCheck.json> --paniccheck <PanicCheck.json>`.
4. **If product is confirmed foreign,** the maintainer decides whether to restore only B's product from official A556BXXSABYI1 firmware.
   - Accept only an image with SHA-256 `014fac69…` and 1,885,954,048 B.
   - Do it under the rollback plan required by `docs/BETA1-RELEASE-DRAFT.md`, which withholds installation instructions until such a plan exists.
   - No other partition changes. No system rebuild.
5. **Read back** with BootCheck or PanicCheck until `plan` reports `coherent_pending_boot_test`. Then run one authorized B boot test and capture Android logs.
6. **If B still fails with the verified product,** look next at the B-only `ISehSem` VINTF finding, with real Android logs. Do not guess.

## Do not

- Mask the SDK in the system or with Magisk `resetprop`. That hides a foreign product whose overlays, apps and permissions are also wrong.
- Treat the absence of "Overriding previous property" in a logcat as evidence. init writes those records to kmsg only.
- Read the test fixture extent 2,010,128,384 as measured. It derives from OrangeFox statfs, not a superblock read.

## Access notes

- `neguinmaisbrabo-design/deathui-v7-audits` and `neguinmaisbrabo-design/deathui-a55-integration`: anonymous git read only.
  - The private release `stock-a556b-byi1-super`, which holds the BYI1 product, needs the maintainer's token.
- `DeathThoughts/deathui-a55-integration`, release `stock-a556b-byi1`, holds `particoes.a556b.zip` (asset 880788537).
  - It contains boot, dtbo, init_boot, odm, system_dlkm, vendor, vendor_boot and vendor_dlkm.
  - It has no product and no system.
