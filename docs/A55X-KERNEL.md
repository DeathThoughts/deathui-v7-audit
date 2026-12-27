# The DeathUI 9 kernel for the Galaxy A55

A kernel for the SM-A556B and the SM-A556E with Android 17: the newest 6.1 long-term release on Samsung's source, with
root (KernelSU Next) and without Samsung's kernel protections. It has not been tried on a phone yet.

## Sources

`kernel/pins.json` records every commit.

- The device tree of the [exynos1480 organisation](https://github.com/exynos1480/android_kernel_samsung_a55x): Google's
  `android14-6.1` with a small import of Samsung's source, 6.1.177.
- Google's `android14-6.1-lts`, 6.1.196.

`tools/kernel_merge.py` merges the two without a build tree. `kernel/resolutions.py` records the choice for each
conflict: upstream wins, and Samsung's lines stay where the stock modules or the hardware need them. It also has the
few edits that git could not see:

| Change | Why |
| --- | --- |
| `fs/f2fs/file.c`: one unlock less | An earlier merge of the device tree doubled it (`fallocate` on a pinned file). |
| `fs/f2fs/data.c`: the "mapped to disk" mark of a page | 6.1.193 stopped setting it. The phone keeps 400 MiB aside for the camera and holds file pages there while the camera is closed, but only pages with this mark. Without it, no file of `/data` got in. |
| `block/bio.c`: two limits of 1 MiB for a block request | Samsung has three of them, the device tree had one. |
| `struct usb_hub`, `struct usb_udc`: the new fields at the end | Upstream added them in the middle. Samsung's USB modules have the old layout, and no checksum covers these two. |
| Protected export lists from upstream | The device tree had deleted them. |
| f2fs, device mapper, GPU scheduler, one Wi-Fi test driver | Samsung's lines still used the older upstream forms. |

## Settings

The settings of the stock kernel (read from the stock boot image), with these changes:

- UH, RKP, KDP, DEFEX, PROCA, FIVE and DSMS off. SELinux stays enforcing.
- KernelSU Next 3.4.2 (version 33355, the manager app of the pack). Without root hiding.
- The two certificates that signed the stock `system_dlkm` modules are trusted (BYI1 and BYI4 have different keys), so
  that those modules still count as signed.
- The debug settings stay as on stock. Without BTF, `struct module` is 64 bytes smaller and no stock module loads.
  All 324 stock modules also carry BTF of their own, which does not fit another kernel. They load because stock allows
  that (`MODULE_ALLOW_BTF_MISMATCH`).

## Build

The workflow `deathui9-kernel.yml` builds it when a commit message names its tag, or by hand. The run keeps the
AnyKernel3 zip, the module report and `vmlinux.symvers` as artifacts, and publishes nothing.

Before the zip is made, `tools/kernel_kmi.py` checks every module of both models against the kernel: the stock
`vendor_boot`, `vendor_dlkm` and `system_dlkm` modules, and the module bank that our recoveries put in place of
the stock `vendor_boot` modules for an unknown kernel version. One wrong symbol checksum, missing symbol or refused
export fails the run.

## Checked on 27 December 2026

On a build here (Ubuntu's clang 18, not the compiler of the workflow), against the stock BYI1 and BYI4 files:

- All four module sets (B and E, each with stock `vendor_boot` or with the bank of our recoveries) resolve every
  symbol with the right checksum.
- Structure layouts compared through the BTF of the stock boot image: the nine changed structures that stock modules
  refer to only gained fields in space that was free. No module has a private copy that matched the stock layout and
  no longer matches. Each of the nine is made by the kernel itself or starts out as zeros, so a stock module, which does
  not know the new fields, leaves no garbage in them.
- The 108 hooks and tracepoints that the modules register have the same parameters as on stock.
- The set with our own drivers (below) resolves every symbol too, on B and E.

None of this shows how the code behaves. Only a phone does.

## Our own drivers

The zip replaces only the kernel. The 324 modules of the phone stay the stock ones of 6.1.93, so the fixes since then
reach the kernel and not them: 261 in `vendor_boot` (USB, storage, GPU, camera, charging, sound), 60 of Google's in
`system_dlkm` (Bluetooth, NFC) and 3 in `vendor_dlkm` (Wi-Fi).

The build also makes the `vendor_boot` drivers from the merged source, as `our-own-drivers-not-for-flashing.zip`. The
plan is to put them into our OrangeFox and TWRP as the module bank of exactly this kernel version, after the kernel
alone has started on a phone. Of the 261, 236 come from our source and 25 stay stock (`drivers` in `kernel/pins.json`):

| Stays stock | Why |
| --- | --- |
| Wi-Fi and Bluetooth base (`scsc_*`) | The newer `scsc_mx` has two other checksums than the stock `scsc_wlan` asks for, so Wi-Fi would not load. The same fault took Wi-Fi from Thanatos. |
| Camera | Samsung's Android 17 source reads `dualized_sensorinfo` and `sensor_headerver` for the rear camera. The device trees of BYI1 and BYI4 ask for that check and have neither name, and the driver hands the empty pointer to `strlen`. Read in the code, not tried. |
| NPU | The newer driver does not start without `samsung,npunode-*`. The stock device tree has none; the one in OrangeFox and TWRP has them. |

The device tree properties that our drivers read, from a scan of their source, were compared with what the stock
drivers name. The storage and scheduler drivers read three new ones, and have a default for each. No driver lost a
compatible string or a parameter.

## The organisation's own build

Its kernel repository, looked through on 27 December 2026:

| Branch | What it holds |
| --- | --- |
| `A556BXXUEDZE4` | For One UI: Google's kernel at 6.1.177, a small import of Samsung's source, and the source of A556BXXUIEZJ1 (Android 17) on top. The base of this kernel. |
| `lineage-24.0` | Left the first one on 31 October 2026. Changes for LineageOS, without Samsung's Android 17 source. |
| Pull request 2, `A556EXXUACYIA` | The first way: all of Samsung's source with Google's releases merged into it, past 6.1.172. Last commit on 6 June 2026. |
| `dependabot/…` | One KernelSU update, already in the first branch. |

Their build ([fiqys/build-kernel](https://github.com/fiqys/build-kernel)) replaces the `vendor_boot` drivers together
with the kernel, and leaves the modules of `system_dlkm` and `vendor_dlkm` to the ROM. Taken as it is, it does not fit
DeathUI 9: the table above, and its `vendor_boot` would take the place of our recovery.

### What is left to finish that branch

Its maintainer says that the rebase in `A556BXXUEDZE4` is not finished. On 27 December 2026 its commit `874b64e2a` was
compared with Samsung's newest source for this phone (A556EXXUIEZJ1, Android 17, 6.1.162: every line of the 525 files
that Samsung changed), with the settings of the stock kernel and with Google's 6.1.196:

| What is left | In this kernel |
| --- | --- |
| `fs/f2fs/file.c`: `f2fs_expand_inode_data()` gives one lock back twice, since the merge `c42205c6`. Every `fallocate` on a pinned file runs it. | Fixed |
| `block/bio.c`: two of the three places where Samsung limits a block request to 1 MiB | Put back. The file is now the same as Samsung's. |
| Google's releases after 6.1.177: 26 files conflict, and a few that git merges by itself no longer fit | Done up to 6.1.196, in `kernel/resolutions.py` |
| From 6.1.193 on, f2fs no longer sets the mark that the file cache in the camera's memory needs (above) | One line put back |
| `a55x_defconfig`: lazy RCU starts switched on (stock: off), and `SEC_DEBUG` and `PINCTRL_SAMSUNG_PMIC` are built in (stock: modules) | The settings of the stock kernel |
| Camera and NPU drivers need the device tree of their own firmware, and `scsc_mx` and `scsc_wlan` have to come from one build | The stock drivers stay |
| Knox: the network monitor (NCM), NGKSM, KZT, HDM and the protections | Left out on purpose |

The other lines of Samsung's that the branch lacks do nothing here: self-tests for a certificate that the stock kernel
does not switch on either, statistics, a permission check of the old freezer, code for Qualcomm phones, and older forms
of lines that Google has changed since. Pull request 2 also has a newer zstd, a faster CRC32 and changes to `mbcache` and
`cpufreq`. Those are not in Samsung's source, so they are extras.

So the source of this kernel is that branch with the first five points done.

## The kernels that DeathUI used before

[cynicalfruitbat](https://github.com/cynicalfruitbat) made them and publishes the source. The last zip (built on
18 February 2026) was taken apart on 27 December 2026 and compared with the stock kernel of BYI1:

| | That kernel, 6.1.138 | This one, 6.1.196 |
| --- | --- | --- |
| Source | All of Samsung's source of A556EXXUACYIA. 6.1.138 is Samsung's own version: nothing newer from Google was added. | Google's kernel, a small import of Samsung's source, the newest LTS |
| Changed by hand | Root, root hiding, the protected export list deleted, the time stamp of the build | `kernel/resolutions.py`, KernelSU Next without root hiding |
| Settings that differ from stock | 22: 9 for root, 13 that came with Samsung's newer source | 56: mostly the protections, the compiler and new errata |
| Samsung's protections | All on | Off |
| What the zip replaces | Only the Image | Only the Image |
| Stock modules of B and E | All 324 load by their checksums | The same |
| Structures that those modules use | None changed | 9 got a field in space that was free; nothing moved, no size changed |

It stays close to stock: Samsung's whole source, its compiler and build, its settings, and no module replaced. An older
line by the same person, 6.1.148, has Google's LTS merged into Samsung's source and replaces only the Image too. DeathUI's
maintainer says that these kernels always worked, with a newer LTS or without. This kernel follows the same plan.

## Installing and going back

- Flash the zip in the OrangeFox or TWRP of the DeathUI pack. Do not use it with the official OrangeFox: that one stops
  the start of Android on a kernel version it does not know.
- **Have a way back before you flash.** The recovery starts with the kernel in `boot`: if this kernel does not start, the
  recovery does not start either. Only Download mode works then. Keep the `boot.img` of your firmware in a `.tar` for
  Odin's AP slot; flashing only it keeps your data.
- The first test is only: does the phone start, and do Wi-Fi, Bluetooth, camera, touch, charging, USB and sound work.
