# A556B product-only test and rollback plan

**Status: PREPARED, NOT APPROVED. Nothing has been written to any phone. The tool was tried only on a simulated phone. The first tester's B is NOT boot-validated. HOLD. No flash approval.**

**20 December:** a second tester's SM-A556B, with the same image, runs another boot chain, where both boots stopped in first-stage init before product was read. On such a chain the kit's `check` stops with `boot_chain_not_as_failed_boot` and nothing is written. See the [boot chain](#boot-chain) below.

**21 December:** that second phone [runs the same frozen pair](RUNTIME-TEST-MATRIX.md#a556b-working-installation) after the full BYI1 firmware was restored in Odin. So this test is no longer needed to know whether the images can run on a B. It still answers why the first tester's phone fails.

This plan tests one hypothesis: the tester's foreign product, with its global Android 16 identity, causes the [first fault](A556B-BOOT-ROOT-CAUSE.md) and the bootloop. The test changes only product, to the verified stock BYI1 image. One authorized boot then shows whether B boots.

Everything else stays as attempt P, the failed boot of 17 December, had it:

- the frozen system `a77ef04c…` and B vendor `eb898202…`, as BootCheck found them;
- the BYI1 ODM and both DLKMs, as BootCheck found them;
- P's boot chain, which the kit checks in part and never writes;
- recovery, metadata, data and EFS.

There is no system rebuild. The SM-A556E is not involved: every phone command refuses any bootloader but `A556BXXSABYI1`.

## Gates

All four are required, in this order.

| Gate | State |
|---|---|
| 1. The exact-image replay is coherent with the stock BYI1 product | **Passed:** [run 50590403748](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/50590403748), `EXACT_REPLAY_COHERENT`, SDK 37 effective |
| 2. The tester's read-only `check` ends `ready_for_product_restore` | Pending, on the first tester's phone. On the second tester's chain it would stop with `boot_chain_not_as_failed_boot`. |
| 3. The maintainer approves in writing, after reading that report | Pending |
| 4. The tester has the exact stock image privately: SHA-256 `014fac69093b864f02e142de67a6447ddff8939ce7ef8fd6702f9c830a282acc`, 1,885,954,048 bytes | Pending |

For gate 2, `ready_for_product_restore` requires all of these:

- product is the plan's only blocker;
- system, vendor, ODM and both DLKMs match their pins;
- product's build.prop was read as a file and carries a global Android 16 identity line (`global_dzi3`, `global_sdk35` or `global_sdk36`);
- the BYI1 image fits the mapping;
- the top-level vbmeta has `VERIFICATION_DISABLED` set, as P's had.

Other results stop the test:

- **`foreign_identity_unconfirmed`:** the file was not read. In OrangeFox, go to Mount, tick Product, then check again.
- **`no_foreign_identity_in_product`:** the file was read and holds no such identity. The attribution is wrong. Look for a Samsung-specific property source first, as the [analysis](A556B-BOOT-ROOT-CAUSE.md#what-confirms-or-refutes-it) says.
- **`not_ready`:** another partition or reading is off plan. Do not write.
- **`boot_chain_not_as_failed_boot`:** the top-level vbmeta has verification enabled, unlike P's. Do not write, and do not change vbmeta for this test. The maintainer decides how to go on.
- **`boot_chain_unreadable`:** vbmeta could not be read. Do not write.

## Boot chain

The test repeats attempt P with only product changed. A boot on another chain can stop before product is read, as both boots of a second tester's phone did on 20 December. That phone's vbmeta and init_boot were Samsung-signed. First-stage init set up verity for `/system` from that vbmeta and stopped, because the frozen system has no AVB footer of its own. The [analysis](A556B-BOOT-ROOT-CAUSE.md#second-kernel-log-20-december) compares the two chains line by line.

So the kit reads the first 124 bytes of the top-level vbmeta, read-only, and takes the header's flags:

| vbmeta | Result |
|---|---|
| `VERIFICATION_DISABLED` bit set, as in P | The other checks decide |
| That bit clear (flags 0 or 1) | `boot_chain_not_as_failed_boot`. Nothing is written. |
| Missing, short read or no `AVB0` magic | `boot_chain_unreadable`. Nothing is written. |

- The gate reads only this flag. It does not read init_boot (Magisk ran in P), vendor_boot or the first-stage fstab. BootCheck recorded none of them on 17 December.
- `rollback` never depends on the gate, so a verified backup can always go back.
- The kit never writes vbmeta, init_boot or vendor_boot. Which chain B runs on is the maintainer's decision, outside this test. Do not change vbmeta to get past the gate, and do not copy CosmicUI's `vbmeta-patch`.

## The image

- Use only the stock A556BXXSABYI1 product, from the official firmware.
- The maintainer extracts it privately, with the same commands as the step "Extract the stock BYI1 product from the verified super volumes" in [`a556b-identity-replay.yml`](../.github/workflows/a556b-identity-replay.yml):
  1. download the three volumes of the private `stock-a556b-byi1-super` release and check their pinned SHA-256;
  2. join them;
  3. take `super.img` from the ZIP and unsparse it with `simg2img`;
  4. run `lpunpack.py` (`integration-source` at `f45dc90`) for `product`.
- Run 50590403748 reproduced the pin this way. `sha256sum` must print `014fac69…`.
- Any other source is acceptable only if the SHA-256 matches. The tool checks it again.
- Deliver the image privately. Never commit it, attach it to a release or upload it as a workflow artifact: these repositories are public.

## The kit

The maintainer builds the kit with `python tools/pack_eb_product.py DeathUI9-A556B-ProductRestore.zip`. The build is reproducible. At `102ee6d` the kit's SHA-256 is `886659e9fc568a4e4c60d4bbfd0e9ec10d669fc8e654345fef504fff600e5f60`, 53,410 bytes. It replaces the `004d80c` kit, which had no boot-chain gate.

The kit runs on a PC with Python 3.11+ and ADB. It contains only:

- [`tools/eb_product_restore.py`](../tools/eb_product_restore.py);
- the BootCheck, PanicCheck and identity modules it reuses;
- the frozen lock and the [A556B plan](../references/eb-a556b-plan-v1.json).

| Mode | Writes | What it does |
|---|---|---|
| `check` | Nothing | Hashes the six logical partitions, as BootCheck does. Reads product's prefix, EROFS extent and build markers, as PanicCheck `--product` does, then evaluates the plan. Reads the top-level vbmeta's flags. Also reports product write access, OrangeFox `/tmp` space and battery. |
| `backup --out FILE` | A new file on the PC only | Copies the whole product mapping. It keeps the copy only if its length and SHA-256 equal the phone's, before and after the copy. Then it writes `FILE.json` with the digest and the `check` state. |
| `write --image IMG --backup FILE` | product only | Writes the stock image over the start of product, after the checks below. |
| `rollback --backup FILE` | product only | Writes the backup back over the whole mapping, then checks the mapping's full SHA-256. |

### What `write` checks

**On the PC:**

- the image's length, EROFS magic and SHA-256, and an EROFS extent inside the image;
- that the backup still matches its record.

**On the phone, before staging:**

- `check` reads `ready_for_product_restore`. If the file cannot be read because Product is unmounted, it accepts `foreign_identity_unconfirmed` instead, but only if the backup's record says the same bytes were read as foreign.
- The top-level vbmeta's flags are P's. Otherwise `write` stops before anything else, even when product already reads as the reference.
- The mapping's full SHA-256 equals the backup's, so a rollback can restore it.
- product is not mounted, no device holds it, it is not read-only and `dd` accepts its options.
- OrangeFox `/tmp` has room for the larger of the image and the backup, plus 256 MiB. That is 2,311,561,216 bytes on the tester's mapping, so a rollback could be staged without rebooting.
- The battery is at 50% or more.

**Then:**

1. The tester types `WRITE PRODUCT 014fac69`.
2. The image is pushed to `/tmp`, and its length and SHA-256 are checked on the phone.
3. One shell call resolves product again by name and checks the mapping size, mount, holders and read-only flag, and the staged file's length and SHA-256. Only then does it run `dd` with `conv=notrunc`, then `sync` and `blockdev --flushbufs`.

### What changes on the phone

- **Written:** the first 1,885,954,048 bytes of the 2,043,125,760-byte mapping.
- **Unchanged:** the last 157,171,712 bytes keep their old content.
  - EROFS never reads past its extent.
  - The plan accepts product by the digest of the BYI1-length prefix when the filesystem ends inside it (`prefix_digest_within_filesystem`).
  - A strings scan can still find old text in that tail. Once the prefix verifies, the tool reports it as a hint and ignores it.
- **Not touched:** the super metadata and the mapping size.
- **Not written:** vbmeta, init_boot, vendor_boot or any other boot image. On P's chain the next boot mounts product as P did, from dm-2 with no verity device. On another chain the kit stops before writing.

### Readback after `write`

The tool hashes all six partitions again and reads product's prefix and extent. It reports `product_written_and_verified` only when the plan reads `coherent_pending_boot_test`.

Any other result returns exit 3 with the instruction to roll back. The tester does not reboot.

### Device safety

Every phone command starts with BootCheck's guard: OrangeFox, not fastbootd, bootloader `A556BXXSABYI1`.

One device is pinned by serial for the whole run, and two connected phones are refused. No report contains the serial or any other device identifier.

## Procedure for the tester

Follow these steps only after gates 1 to 4. They are written for the first tester's phone, the one of 17 December. Another phone qualifies only if its own `check` ends `ready_for_product_restore`. Use an authorized OrangeFox session on BYI1. Do not wipe, format or flash anything else.

1. In OrangeFox, go to Mount and tick Product. Run `python DeathUI9-A556B-ProductRestore.zip check`, and continue only on `ready_for_product_restore`. Send the `ProductRestore-check-*.json` privately.
   - On `boot_chain_not_as_failed_boot`, stop. Do not change vbmeta, init_boot or vendor_boot to get past it. Send the report, and say what was flashed on the phone, from which package and with which tool.
2. Run `python DeathUI9-A556B-ProductRestore.zip backup --out product-before.img`, which ends `backup_verified`.
   - Copy `product-before.img` and `product-before.img.json` to a second disk.
   - Keep both private until the maintainer closes the test.
3. In OrangeFox, go to Mount and untick Product. Run `python DeathUI9-A556B-ProductRestore.zip write --image <stock product image> --backup product-before.img`, then type the phrase. It ends `product_written_and_verified`.
4. Do not reboot. Send the reports privately and wait for the maintainer to authorize the boot test.

Each step hashes gigabytes on the phone and can take several minutes.

| Exit | `check` | `backup` | `write` | `rollback` |
|---|---|---|---|---|
| 0 | Ready, or product is already the reference | Backup verified | Written and verified, or nothing to write | Restored, or product already matches the backup |
| 2 | Not ready, or another boot chain | Nothing kept | Refused, nothing written | Refused, nothing written |
| 3 | — | — | Product may have changed: run `rollback` before any reboot | Incomplete: run `rollback` again |

## The boot test

The test runs only when the maintainer authorizes it: one normal boot from OrangeFox, with no wipe.

- **If B boots:** product is confirmed as the cause. Report it, and run the [runtime checks](RUNTIME-TEST-MATRIX.md) when the maintainer asks. B stays experimental until those checks are signed off.
- **If the boot stops in first-stage init,** as both boots of the second tester's phone did, it read no property file and shows nothing about product. The phone restarts by itself. Hold the keys to enter OrangeFox, collect `last_kmsg` privately and change nothing.
- **If B still fails** (the logo fades, it loops, or bootchecker restarts it):
  1. Force the restart into OrangeFox as before, and change nothing.
  2. Collect BootCheck and PanicCheck privately, as described in the [incident protocol](RUNTIME-TEST-MATRIX.md#a556b-boot-investigation).
  3. A second fault exists. Kernel, vendor_boot, TEE and VINTF stay untouched until a log points there.

## Rollback plan

| When | What to do |
|---|---|
| Before the phrase is typed | Nothing has changed. Stop at any time. |
| `write` exits 3, or the cable drops during staging or `dd` | Do not reboot. Reconnect, leave Product unticked, and run `rollback --backup product-before.img`. Type `RESTORE PRODUCT` and the first eight characters of the backup's SHA-256, as the tool shows. It writes the exact backup and checks the whole mapping's SHA-256. If it exits 3, run it again. If product already matches, it writes nothing. |
| `write` succeeded and the boot test is not authorized | product is in the plan's expected state. Roll back only if the maintainer asks. |
| After a failed boot test, once its evidence is collected | The maintainer decides. The same rollback returns product to the exact pre-test bytes. That state did not boot either, so it serves the evidence, not a working phone. |
| After a successful boot test | No rollback. Keep the backup until the maintainer closes the test. |

- **What the rollback cannot help with:** a backup that fails its record check is refused, with nothing written. Keep the second copy.

The [release draft](BETA1-RELEASE-DRAFT.md) withholds installation steps until each of its rollback requirements is met. Here they are met as follows; the maintainer judges them at gate 3.

| Requirement | Here |
|---|---|
| Model-specific rollback plan | This plan. It covers only SM-A556B on bootloader `A556BXXSABYI1`, and every phone command re-checks that. |
| Verified backup and restoration | The backup is kept only if its SHA-256 equals the phone's before and after the copy. Rollback checks the whole mapping's SHA-256 against it. |
| Exact logical partition capacity | The mapping's size must equal the backup's in the same shell call as `dd`. The image must fit, and the super metadata is never changed. |
| Trusted compatible recovery | OrangeFox R12.0_8 on BYI1, the recovery BootCheck already used. Every call re-checks OrangeFox, not fastbootd, and the BYI1 bootloader. |
| Known-good signed restoration source | The official A556BXXSABYI1 firmware. The test image comes from it, and it can return the phone to stock One UI. |
| Stop on any identity or integrity discrepancy | Every check above refuses with nothing written. |
| Respect rollback protections | The bootloader, vbmeta and boot chain are never written, and the firmware version stays BYI1. |

- **Known-good, Samsung-signed restoration source:** the official A556BXXSABYI1 firmware returns B to stock One UI, the last system that worked on it. It matches the phone's bootloader, so no downgrade is involved. It is not part of this tool. It replaces DeathUI on the phone and needs its own decision.

## Privacy

- Reports hold partition digests and sizes, fixed property labels, `/tmp` free space and battery. They hold no serial or other device identifier.
- The backup is the tester's previous product, from an unknown earlier ROM. Keep it private and never upload it.

## Validation so far

| Check | Result |
|---|---|
| Unit tests (`tests/test_eb_product_restore.py`) | 20 tests pass, 147 with the rest of the suite. The shell tests run on POSIX only. |
| Production shell commands on a fake mapping | Pass under dash with coreutils, and under mksh with busybox, with toybox (busybox `dd`) and with busybox ash. The write replaces only the image length. Each refusal leaves the mapping unchanged. The vbmeta read passes under the same shells and refuses the A556E bootloader. |
| End-to-end on a simulated phone | A fake `adb` ran the tool's real commands under mksh on small EROFS images, with the pins swapped for theirs. 62 checks passed with coreutils, with `dump.erofs` present, and with toybox. The run covered check, backup, write, readback, repeated write and rollback. It also covered every refusal (mounted, read-only, held, room, battery, phrase, A556E bootloader, wrong image, product changed since the backup, vendor off plan, vbmeta with verification enabled, vbmeta missing) and a `dd` failing mid-write followed by a rollback with the gate's flag clear. |
| On a phone | **Not tried.** OrangeFox may map product read-only, or its `dd` may reject an option. The tool would then refuse with nothing written (exits 63 and 68). Report that, and do not change it by hand. |
