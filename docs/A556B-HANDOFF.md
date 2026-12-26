# DeathUI 9: SM-A556B boot failure, handoff

**Status: first fault proven. Product is the most probable cause, not yet confirmed. The exact-image replay passed. A second tester's B failed earlier, in first-stage init, on another boot chain (20 December). The product-only test stops on such a chain. That second phone runs the same images since a full BYI1 restore, read back on 21 December. The first tester's B is NOT boot-validated. HOLD. No flash approval.**

## Summary

- **First fault (proven by the log):** at 6.121 s init replaced the shared DeathUI system's identity (SDK 37, Android 17, `CP2A.260605.016`, `S741BXXS3AZK1`) with SDK 36, Android 16, `BP4A.251205.006`, `A556BXXSIDZI3`.
- **Most probable cause (not yet confirmed):** the A556B's product partition is not its own stock BYI1 product, and its build.prop carries that global Android 16 identity.
  - This is derived from AOSP's load order (init reads product last), not read from the file.
  - That it breaks the boot is probable, and that it is the only cause is not proven. Only a B boot with the stock BYI1 product can confirm it.
- **Why B and not E:** the candidate package ships no product, so B inherited whatever an earlier installation left there. E keeps its stock BYI4 product, and its runtime identity stays SDK 37.
- **What was done:**
  - a versioned B partition plan requiring B's own BYI1 product;
  - an offline checker for property precedence, kernel-log attribution and the plan;
  - 23 tests;
  - a forensic report that states each claim by its level of evidence;
  - after Codex's review, an identity replay on the exact failed images (`a556b-identity-replay.yml`);
  - a fix so `checkvintf-eb.yml` reads `build.prop` as root.
- **Constraints kept:** no system rebuild, and nothing changes for E.
- **Exact-image replay, done:** [run 50590403748](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/50590403748) ended `EXACT_REPLAY_COHERENT`. With the stock BYI1 product, ODM and DLKMs over the exact failed system and B vendor, init's order keeps SDK 37. The BYI1 product's file holds only product-scoped identity.
- **Second tester's kernel log, 20 December:** another SM-A556B with the same image failed earlier, for another reason. Both boots stopped in first-stage init, because dm-verity for `/system` could not be set up. Neither read a property file, so this log says nothing about product.
  - That phone's vbmeta and init_boot carry a valid Samsung signature, it has no Magisk and its super has no dyndata. The first tester's attempt P had a vbmeta with verification disabled, and its first stage mounted `/system` with no verity.
  - The frozen system has no AVB footer and no hash tree, so it cannot mount under that chain's verity (derived).
  - The product-only kit now reads vbmeta's flags and stops on any chain but P's. It never writes vbmeta. Which chain a B runs on is the maintainer's decision. See the [analysis](A556B-BOOT-ROOT-CAUSE.md#second-kernel-log-20-december).
- **Working B, 20 and 21 December:** the second tester's phone was restored to the full BYI1 firmware, installed again and works. Its `system` and `vendor` equal the frozen pair byte for byte, its product, ODM and DLKMs equal stock BYI1, and SDK 37 is in effect ([record](RUNTIME-TEST-MATRIX.md#a556b-working-installation)). The images alone therefore do not explain the first tester's failure. ODM and the DLKMs are stock on both phones, which leaves product and the boot chain.
- **Next, in order:** the remaining device checks on the working phone. For the first tester's phone, the read-only check, then a product-only test with maintainer approval, then one authorized boot test.

## Repositories and branch

| Item | Value |
|---|---|
| Work branch | `DeathThoughts/deathui-v7-audit` → `claude/quirky-franklin-0vjtow` |
| Base | `neguinmaisbrabo-design/deathui-v7-audits` → `integration/deathui9-beta1-hardening` at `c381250` |
| Upstream hardening now | At `3a44fd6`, commit 8 below, pushed for the replay. Commits 9 onward are on the work branch only. |
| Frozen candidate commit | `ec0d526`, the HEAD of `integration/deathui9-a556b`, pinned in `references/eb-beta1.json` |
| PR | None opened |

Commits on top of `c381250`:

1. `6de3679`, the patch: `references/eb-a556b-plan-v1.json` and `tools/eb_build_identity.py`.
2. `08fc7da`, the tests: `tests/test_eb_build_identity.py` and a replay step in `.github/workflows/checkvintf-eb.yml`.
3. `46cdcc5` and `8728597`, the results: `docs/A556B-BOOT-ROOT-CAUSE.md`, plus links from `docs/BETA1-STATUS.md` and `docs/RUNTIME-TEST-MATRIX.md`.
4. `c4ff71b`, this handoff.
5. `e2c9f49`, a fix: the `checkvintf-eb.yml` replay reads `build.prop` as root.
6. `9d929ef`, the exact-image replay: `.github/workflows/a556b-identity-replay.yml`.
7. `0437939`: report and handoff wording by evidence level, and the next steps in Codex's order.
8. `3a44fd6`: the replay checks runner disk space before each download.
9. `9f64bef`: the exact-image replay result.
10. `004d80c`: the product-only restore tool and kit, `tools/eb_product_restore.py` and `tools/pack_eb_product.py`.
11. `aa334f0`: its tests, `tests/test_eb_product_restore.py`.
12. `60dd4ae`: the [product-only test and rollback plan](A556B-PRODUCT-ONLY-TEST.md).
13. `55b5f68`: the kit reads the top-level vbmeta and stops on another boot chain.
14. `eddca28`: its tests.
15. `102ee6d`: the gate's wording, by what the logs show.
16. The commit after it: the second kernel log and the gate in these documents.

## Constraints

These carry over from the original handoff. Keep them.

- **No device writes without the maintainer's approval:** no flash, format, wipe, factory reset, key deletion, data unlock or bootloader change. Device checks are read-only, in an already authorized OrangeFox session.
- **No security bypass:** never mock or bypass Knox Guard, TEE, payment, encryption, AVB or signature checks. Keep SELinux enforcing. Do not suppress BootChecker. Do not remove policies to hide denials. One exception: on 23 December 2026 the maintainer had Knox Guard taken out of the Experimental edition, where it could not run ([why](AFTERLIFE.md#no-knox-guard)).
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
- OrangeFox `recovery.log`, `logcat.log` and `dmesg_2.log`;
- `last_kmsg_2`, from a second tester's SM-A556B on 20 December, with the same image, installed before this branch's changes: SHA-256 `9552448e3fbbb046e859f1edb89055811af6517258a26d796042f6cf372e8688`, 2,097,152 bytes. Its lines end in CRLF: number them by `\n`, as for the first. Its own section is in the [analysis](A556B-BOOT-ROOT-CAUSE.md#second-kernel-log-20-december).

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
  - The replaced values are the installed system's own identity: BootCheck verified `a77ef04c…`, and the log shows its SDK 37 identity as the old values.
- **Derived:** product's property file is the source, from the load order and contexts above. `tools/eb_build_identity.py kmsg` reproduces it. It assumes Samsung's init keeps AOSP's order.
- **Probable:** the replacement causes the bootloop. With SDK 36, PackageManager rejects platform APKs whose minSdk is 37 (`INSTALL_FAILED_OLDER_SDK`). system_server then fails, zygote restarts and R2 follows. No Android logcat of a failing boot survived.
- **Not proven:** that product is the only cause. Only a B boot with the stock BYI1 product shows it.
- **Read from the image (run 50590403748):** the stock BYI1 product file defines no global identity key. Its lines 5–19 and 84 are `ro.product.product.*` and `ro.product.build.*` (SDK 35, `A556BXXSABYI1`). Its only global `ro.build.*` key, line 85, is `ro.build.characteristics=phone`, the same value the system sets.
- **Simulated on the exact images:** init's order with that product keeps SDK 37, Android 17, `CP2A.260605.016` and `S741BXXS3AZK1`. This models AOSP's order, not Samsung's init, and proves no boot.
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
| Global `ro.build.*` in product | Only `ro.build.characteristics=phone`, the system's own value (run 50590403748) | Android 16, SDK 36, DZI3 (attributed) | — | None effective | Donor-scoped only |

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

It writes `report/B-build-identity.json` and an exit-code file, and records missing files as input gaps. It needs the `DEATHUI_SOURCE_TOKEN` secret. It runs on `workflow_dispatch` or on a push of that workflow file to `integration/deathui9-a556b`.

Android images store `build.prop` as `0600 root:root`. `dump.erofs` shows this on the stock BYI1 ODM. The first version read the mounted files as the runner user and would have failed on a real runner. `e2c9f49` copies each file as root, only when it resolves inside the mounted images. The step was exercised only on simulated mounts.

### `.github/workflows/a556b-identity-replay.yml`

This is the exact-image replay Codex asked for. checkvintf mounts the older 1.0.5 base system, and this job uses the images that failed on the phone.

1. It verifies the lock (`eb_release.py`), the source token and the frozen package artifact (not expired, name as locked).
2. It extracts the stock BYI1 product from the verified super volumes, as checkvintf does, and ODM, system_dlkm and vendor_dlkm from `particoes.a556b.zip` (archive hash from the lock). It checks each image's size and SHA-256 against `profiles["SM-A556B"].stock`.
3. It downloads the frozen package (Actions ZIP `16932513620`) and checks it with `eb_release.py --package`, then the whole inventory with `--images`, as `eb-provider-review.yml` did.
4. It mounts everything read-only. It copies each `build.prop` as root, only a regular file inside its own image, and runs `eb_build_identity.py props`.
5. It records `product-identity-lines.txt`, the BYI1 product's `ro.build`, `ro.product.build` and `ro.product.product` lines, and any `import` lines.
6. A negative control appends `ro.build.version.sdk=36` to a copy of the product file. It must read as `identity_replaced`.
7. The job fails unless the replay is `coherent`, the effective identity equals the plan's, and the control is caught. An import from a file in init's own context also fails it, because the replay cannot read the imported file.

It uploads `report/` (`STATUS.txt`, `inputs.txt`, `exact-identity.json`, `control-identity.json`, the property files) for 90 days.

GitHub dispatches only a workflow that has run once or sits on the default branch. Like `eb-provider-review.yml`, this one runs once by itself when the file lands on `integration/deathui9-beta1-hardening`, filtered to its own path. After that it runs only when dispatched. Run it in the repository that holds the frozen run. Elsewhere `DEATHUI_SOURCE_TOKEN` also needs Actions read access to `neguinmaisbrabo-design/deathui-v7-audits`.

### `tools/eb_product_restore.py` and `tools/pack_eb_product.py`

The product-only test, prepared after the replay passed and **not approved**. The [plan](A556B-PRODUCT-ONLY-TEST.md) has the gates, procedure and rollback.

- It reuses BootCheck's guard and digests, PanicCheck's product reading and the plan's evaluation.
- **`check`:** read-only.
- **`backup`:** copies the product mapping to the PC and verifies the copy against the phone.
- **`write`:** writes the exact stock image over the start of product only. It requires a verified backup of the current product and a typed phrase, then reads back until the plan is coherent.
- **`rollback`:** restores the backup and verifies every byte.
- It refuses any bootloader but `A556BXXSABYI1`, a mounted, held or read-only product and a changed product. It also refuses low `/tmp` space or battery.
- **Boot-chain gate (`55b5f68`, `102ee6d`):** `check` and `write` read the first 124 bytes of the top-level vbmeta and stop unless its `VERIFICATION_DISABLED` bit is set, as in attempt P. The gate does not read init_boot, vendor_boot or the first-stage fstab. `rollback` never depends on it.
- At `102ee6d` the kit `DeathUI9-A556B-ProductRestore.zip` builds reproducibly with SHA-256 `886659e9…5f60`, 53,410 bytes. The `004d80c` kit (`925a88c5…`) has no gate. Do not use it.

## Validation done

| Check | Result |
|---|---|
| `python3 -m unittest discover -s tests` | 147 OK: 104 earlier, 23 for the identity tool and 20 for the product-only kit |
| `bash -n tools/validate-eb-runtime.sh`, `python3 tools/eb_release.py` | OK, "Verified reference" |
| `kmsg` on the private log | `identity_replaced`. One burst at 6.121 s, 18 records, 17 identity keys. After `vendor` (line 3570), candidates `[product]`, attributed `product`, load complete at line 3589. |
| `plan --bootcheck` on the 16:59 report | `blocked`. The only blocker is `product` (`not_reference`). BYI1 fits the mapping: 1,885,954,048 ≤ 2,043,125,760. |
| `props` with the real BYI1 ODM (`b1cfe01b…`) and system_dlkm (`86daae6b…`) property files | `coherent`, SDK 37 stays effective. Both carry only partition-scoped identity. |
| `a556b-identity-replay.yml`, simulated | Fake mounts with the real BYI1 ODM and system_dlkm property files. A coherent layout passes. A DZI3-like product fails on two counts. The control is caught. A link out of an image, a missing product and an import from product or system fail. The YAML parses, and every step passes `bash -n` and `shellcheck`, except one intended SC2024 warning. The stock-image check passed on the real ODM and system_dlkm images. |
| `checkvintf-eb.yml` replay after the root-read fix | Simulated: coherent 0, foreign product 3, a link out of the images is recorded as a gap |
| `a556b-identity-replay.yml` on the real images | [Run 50590403748](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/50590403748), upstream hardening at `3a44fd6`, `ubuntu-24.04`: `EXACT_REPLAY_COHERENT`. All seven inputs matched their lock pins. Nothing replaced, one `vendor_init` denial, no import lines. The control was caught: SDK 37 → 36 by product, exit 3. The largest disk step was the 13,421,772,800-byte unsparsed super, and at least 99 GB stayed free. |
| `checkvintf-eb.yml` on the real images | Not run |
| `tests/test_eb_product_restore.py` | 20 OK, 147 in the suite, including the boot-chain gate: flags 3, 2, 0 and 1, a bad magic, a short read and a missing vbmeta. The shell tests are skipped off POSIX, so the Windows job stays fast. |
| Product-only tool on a simulated phone | A fake `adb` ran the real commands under mksh with coreutils, `dump.erofs` or toybox. 62 checks passed: check, backup, write, readback and rollback, every refusal, the boot-chain gate, and a `dd` failing mid-write followed by a rollback. |
| Second `last_kmsg` (second tester's phone, 20 December), read by hand | Both boots stopped on `/system` dm-verity in first-stage init (`Hash device is too small`), with no property loading and no Magisk record. Then recovery by the keys. |
| Frozen `system-OFFLINE.img`, read by HTTP byte ranges | Bare EROFS filling all 6,429,159,424 bytes. No `AVBf` footer, no `AVB0` in the last MiB. |
| Phone | Not tested |

The replay ran once by itself when `3a44fd6` reached the upstream `integration/deathui9-beta1-hardening`. The E/B offline review of the same push passed (run 50590403676).

## Next steps, in order

Codex's order: confirm the BYI1 product's content first, then test with only product changed.

1. **Maintainer: the exact-image replay. Done:** [run 50590403748](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/50590403748) ended `EXACT_REPLAY_COHERENT` with SDK 37 effective. `product-identity-lines.txt` holds only `ro.product.*` lines and `ro.build.characteristics=phone`, which equals the system's.
2. **Second tester: how the phone was installed. Done:** the failed boots of 20 December had the BYI1 firmware, the frozen pair flashed with TWRP, the stock boot and Samsung's own vbmeta. The phone was then installed again and works ([record](RUNTIME-TEST-MATRIX.md#a556b-working-installation)). Its other partitions and its effective SDK were read too. The product-only test runs only on attempt P's chain.
3. **First tester, read-only, in OrangeFox on BYI1 with ADB already authorized:** the product-only kit's `check` with Product ticked in OrangeFox Mount. It hashes all six partitions and reads vbmeta's flags. `python DeathUI9-PanicCheck-v2.zip --product --android-evidence` still gives the product reading alone. Collect the JSON privately, and ask what was installed before DeathUI 9 (any Android 16 / One UI 8 / DZI3-based ROM or separately flashed product). No reboot, flash or wipe.
4. **Read the plan verdict** in the kit's report, or run `python3 tools/eb_build_identity.py plan --bootcheck <BootCheck.json> --paniccheck <PanicCheck.json>`.
   - Expected: product is the only blocker, with a global Android 16 identity line (`global_dzi3` or `global_sdk36`) in its property file.
   - If product's file has no such identity, the attribution is wrong. Look for a Samsung-specific property source before any product change.
5. **Only after steps 1 to 4, on P's boot chain: the product-only test.** The [plan and kit](A556B-PRODUCT-ONLY-TEST.md) are prepared. The maintainer decides whether to approve restoring only B's product from official A556BXXSABYI1 firmware.
   - Accept only an image with SHA-256 `014fac69…` and 1,885,954,048 B.
   - The plan is the rollback plan `docs/BETA1-RELEASE-DRAFT.md` requires: a verified backup, a byte-exact restore and the official firmware as the signed known-good source.
   - No other partition changes. No system rebuild.
6. **Read back** with BootCheck or PanicCheck until `plan` reports `coherent_pending_boot_test`. Then run one authorized B boot test and capture Android logs. If B boots, product is confirmed as the cause. If it stops in first-stage init, as on 20 December, it shows nothing about product.
7. **If B still fails with the verified product,** read that boot's Android logs before changing anything. Kernel, vendor_boot, TEE and VINTF stay untouched until a log points there. The B-only `ISehSem` VINTF finding is the first thing to compare those logs against. Do not guess.

## Do not

- Mask the SDK in the system or with Magisk `resetprop`. That hides a foreign product whose overlays, apps and permissions are also wrong.
- Call product the cause, or the only cause, before a B boot with the verified BYI1 product confirms it.
- Treat the absence of "Overriding previous property" in a logcat as evidence. init writes those records to kmsg only.
- Read the test fixture extent 2,010,128,384 as measured. It derives from OrangeFox statfs, not a superblock read.
- Change vbmeta, init_boot or vendor_boot to get past the kit's boot-chain gate, or copy CosmicUI's `vbmeta-patch`. The boot chain is the maintainer's decision.
- Read the 20 December log as evidence about product. Neither of its boots read a property file.

## Access notes

- `neguinmaisbrabo-design/deathui-v7-audits` and `neguinmaisbrabo-design/deathui-a55-integration`: anonymous git read only.
  - The private release `stock-a556b-byi1-super`, which holds the BYI1 product, needs the maintainer's token.
- `DeathThoughts/deathui-a55-integration`, release `stock-a556b-byi1`, holds `particoes.a556b.zip` (asset 880788537).
  - It contains boot, dtbo, init_boot, odm, system_dlkm, vendor, vendor_boot and vendor_dlkm.
  - It has no product and no system.
- GitHub lists a workflow for dispatch only after it has run once or when it is on the default branch. Neither `main` holds these diagnostics. On the `DeathThoughts` fork, `checkvintf-eb.yml` and `eb-beta1-review.yml` have never run, so they cannot be dispatched there yet.
