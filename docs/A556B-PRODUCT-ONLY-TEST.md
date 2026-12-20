# A556B product-only test and rollback plan

**Status: PREPARED, NOT APPROVED. Nothing has been written to any phone. The tool was tried only on a simulated phone. B is NOT boot-validated. HOLD. No flash approval.**

This plan tests one hypothesis: the tester's foreign product, with its global Android 16 identity, causes the [first fault](A556B-BOOT-ROOT-CAUSE.md) and the bootloop. The test changes only product, to the verified stock BYI1 image. One authorized boot then shows whether B boots.

Everything else stays as BootCheck found it on 17 December:

- the frozen system `a77ef04c…` and B vendor `eb898202…`;
- the BYI1 ODM and both DLKMs;
- the boot chain, vbmeta, recovery, metadata, data and EFS.

There is no system rebuild. The SM-A556E is not involved: every phone command refuses any bootloader but `A556BXXSABYI1`.

## Gates

All four are required, in this order.

| Gate | State |
|---|---|
| 1. The exact-image replay is coherent with the stock BYI1 product | **Passed:** [run 50590403748](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/50590403748), `EXACT_REPLAY_COHERENT`, SDK 37 effective |
| 2. The tester's read-only `check` ends `ready_for_product_restore` | Pending |
| 3. The maintainer approves in writing, after reading that report | Pending |
| 4. The tester has the exact stock image privately: SHA-256 `014fac69093b864f02e142de67a6447ddff8939ce7ef8fd6702f9c830a282acc`, 1,885,954,048 bytes | Pending |

For gate 2, `ready_for_product_restore` requires all of these:

- product is the plan's only blocker;
- system, vendor, ODM and both DLKMs match their pins;
- product's build.prop was read as a file and carries a global Android 16 identity line (`global_dzi3`, `global_sdk35` or `global_sdk36`);
- the BYI1 image fits the mapping.

Other results stop the test:

- **`foreign_identity_unconfirmed`:** the file was not read. In OrangeFox, go to Mount, tick Product, then check again.
- **`no_foreign_identity_in_product`:** the file was read and holds no such identity. The attribution is wrong. Look for a Samsung-specific property source first, as the [analysis](A556B-BOOT-ROOT-CAUSE.md#what-confirms-or-refutes-it) says.
- **`not_ready`:** another partition or reading is off plan. Do not write.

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

The maintainer builds the kit with `python tools/pack_eb_product.py DeathUI9-A556B-ProductRestore.zip`. The build is reproducible. At `004d80c` the kit's SHA-256 is `925a88c5a01c1800ea3571c893b743e310ea9888d412b250255168070ef4f66d`.

The kit runs on a PC with Python 3.11+ and ADB. It contains only:

- [`tools/eb_product_restore.py`](../tools/eb_product_restore.py);
- the BootCheck, PanicCheck and identity modules it reuses;
- the frozen lock and the [A556B plan](../references/eb-a556b-plan-v1.json).

| Mode | Writes | What it does |
|---|---|---|
| `check` | Nothing | Hashes the six logical partitions, as BootCheck does. Reads product's prefix, EROFS extent and build markers, as PanicCheck `--product` does, then evaluates the plan. Also reports product write access, OrangeFox `/tmp` space and battery. |
| `backup --out FILE` | A new file on the PC only | Copies the whole product mapping. It keeps the copy only if its length and SHA-256 equal the phone's, before and after the copy. Then it writes `FILE.json` with the digest and the `check` state. |
| `write --image IMG --backup FILE` | product only | Writes the stock image over the start of product, after the checks below. |
| `rollback --backup FILE` | product only | Writes the backup back over the whole mapping, then checks the mapping's full SHA-256. |

### What `write` checks

**On the PC:**

- the image's length, EROFS magic and SHA-256, and an EROFS extent inside the image;
- that the backup still matches its record.

**On the phone, before staging:**

- `check` reads `ready_for_product_restore`. If the file cannot be read because Product is unmounted, it accepts `foreign_identity_unconfirmed` instead, but only if the backup's record says the same bytes were read as foreign.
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
- **Not written:** vbmeta. The next boot handles product as the failed boot did, which mounted it from dm-2 with no verity device.

### Readback after `write`

The tool hashes all six partitions again and reads product's prefix and extent. It reports `product_written_and_verified` only when the plan reads `coherent_pending_boot_test`.

Any other result returns exit 3 with the instruction to roll back. The tester does not reboot.

### Device safety

Every phone command starts with BootCheck's guard: OrangeFox, not fastbootd, bootloader `A556BXXSABYI1`.

One device is pinned by serial for the whole run, and two connected phones are refused. No report contains the serial or any other device identifier.

## Procedure for the tester

Follow these steps only after gates 1 to 4. Use the authorized OrangeFox session on BYI1. Do not wipe, format or flash anything else.

1. In OrangeFox, go to Mount and tick Product. Run `python DeathUI9-A556B-ProductRestore.zip check`, and continue only on `ready_for_product_restore`. Send the `ProductRestore-check-*.json` privately.
2. Run `python DeathUI9-A556B-ProductRestore.zip backup --out product-before.img`, which ends `backup_verified`.
   - Copy `product-before.img` and `product-before.img.json` to a second disk.
   - Keep both private until the maintainer closes the test.
3. In OrangeFox, go to Mount and untick Product. Run `python DeathUI9-A556B-ProductRestore.zip write --image <stock product image> --backup product-before.img`, then type the phrase. It ends `product_written_and_verified`.
4. Do not reboot. Send the reports privately and wait for the maintainer to authorize the boot test.

Each step hashes gigabytes on the phone and can take several minutes.

| Exit | `check` | `backup` | `write` | `rollback` |
|---|---|---|---|---|
| 0 | Ready, or product is already the reference | Backup verified | Written and verified, or nothing to write | Restored, or product already matches the backup |
| 2 | Not ready | Nothing kept | Refused, nothing written | Refused, nothing written |
| 3 | — | — | Product may have changed: run `rollback` before any reboot | Incomplete: run `rollback` again |

## The boot test

The test runs only when the maintainer authorizes it: one normal boot from OrangeFox, with no wipe.

- **If B boots:** product is confirmed as the cause. Report it, and run the [runtime checks](RUNTIME-TEST-MATRIX.md) when the maintainer asks. B stays experimental until those checks are signed off.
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
| Trusted compatible recovery | OrangeFox R12.0_8 on BYI1, the session BootCheck already used. Every call re-checks OrangeFox, not fastbootd, and the BYI1 bootloader. |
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
| Unit tests (`tests/test_eb_product_restore.py`) | 17 tests pass, 144 with the rest of the suite. The shell tests run on POSIX only. |
| Production shell commands on a fake mapping | Pass under dash with coreutils, and under mksh with busybox, with toybox (busybox `dd`) and with busybox ash. The write replaces only the image length. Each refusal leaves the mapping unchanged. |
| End-to-end on a simulated phone | A fake `adb` ran the tool's real commands under mksh on small EROFS images, with the pins swapped for theirs. 58 checks passed with coreutils, with `dump.erofs` present, and with toybox. The run covered check, backup, write, readback, repeated write and rollback. It also covered every refusal (mounted, read-only, held, room, battery, phrase, A556E bootloader, wrong image, product changed since the backup, vendor off plan) and a `dd` failing mid-write followed by a rollback. |
| On a phone | **Not tried.** OrangeFox may map product read-only, or its `dd` may reject an option. The tool would then refuse with nothing written (exits 63 and 68). Report that, and do not change it by hand. |
