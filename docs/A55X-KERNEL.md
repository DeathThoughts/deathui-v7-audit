# The DeathUI 9 kernel for the Galaxy A55

**Death’s Kernel-V2.0**, for the SM-A556B and the SM-A556E with Android 17: the newest 6.1 long-term release on
Samsung's source, without Samsung's kernel protections, with [a root manager to choose](#the-four-zips) or without root.
It started on an SM-A556E for the first time on 28 December 2026, and [the search for faults](#on-phones) goes on.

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
| `certs/system_certificates.S`: no padding after the kernel's own key | Google pads it to 8 bytes, and the kernel stops reading its keys at the padding. The two stock keys behind it never got in. |
| `drivers/usb/dwc3/host.c`, `core.c`, `f_rndis.c`: Google's code again | Older Samsung lines had undone Google's fix against errors of the USB controller when the port goes from host back to device. Samsung's newest source has the fix. |
| `mm/sec_mm/dump_tasks.c`, `fs/f2fs/gc.c`: a lock that is only tried, an error that is reported | Two more leftovers of older source: the list of processes in a panic could wait for good, and resizing a read-only file system said that it had worked. |
| `drivers/base/core.c`: the state of the screen lock for the USB driver | One UI 9 writes a word to `usb_sl`, and the stock `usb_notify_layer.ko` only takes a number. It refuses the word and lets [no USB device](#on-phones) in. The kernel now gives it the number. |
| f2fs, device mapper, GPU scheduler, one Wi-Fi test driver | Samsung's lines still used the older upstream forms. |

## Settings

The settings of the stock kernel (read from the stock boot image), with these changes:

- UH, RKP, KDP, DEFEX, PROCA, FIVE and DSMS off. SELinux stays enforcing.
- The driver of the root manager, or none. Root hiding (SUSFS) and SukiSU's patches from outside (KPM) stay off.
- The two certificates that signed the stock `system_dlkm` modules are trusted (BYI1 and BYI4 have different keys), so
  that those modules still count as signed.
- The debug settings stay as on stock. Without BTF, `struct module` is 64 bytes smaller and no stock module loads.
  All 324 stock modules also carry BTF of their own, which does not fit another kernel. They load because stock allows
  that (`MODULE_ALLOW_BTF_MISMATCH`).

## The four zips

`kernel/pins.json` pins the driver of each manager to the commit of its published version, and names the app. The driver
only accepts an app with the signature of its own project, and the three published apps have it.

| Zip | Driver | App |
| --- | --- | --- |
| `…-KSUNext.zip` | KernelSU Next v3.4.2, version 33355 | The one of the pack |
| `…-KernelSU.zip` | KernelSU v3.3.2, version 32767 | `KernelSU_v3.3.2_32767-release.apk` |
| `…-SukiSU.zip` | SukiSU Nova v3.0.0, version 30000. The project was called SukiSU Ultra before. | `SukiSU_Nova_v3.0.0_35000-arm64-v8a-release.apk` |
| `…-NoRoot.zip` | None | None |

They are the same kernel. Only the driver changes, and `vmlinux.symvers`, the list of all symbols and checksums that a
module can use, is the same file for all four.

## Build

The workflow `deathui9-kernel.yml` builds it when a commit message names its tag, or by hand. `tools/kernel_image.sh`
builds the kernel for one manager and `tools/kernel_zip.sh` packs it. The first one compiles everything, and the others
only the driver and what contains it. The run keeps the four AnyKernel3 zips, the module report and `vmlinux.symvers` as
artifacts, and publishes nothing.

`kernel/pins.json` has the name. The recovery shows it as it is. Settings shows
`6.1.196-android14-11-Deaths-Kernel-V2.0`, because a space or an apostrophe there breaks the check of the modules or
the build.

[Run 52380961060](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/52380961060) made the four
zips from commit eb38154 of 28 December 2026. The one before it, run 52326012656, made only the zip with KernelSU Next.
It was the first with this name and with the repair for USB devices. The kernel of the new one is the same, so nobody
has to flash it again. Until run 52199302749 the kernel was still called DeathUI. The testers get the zips of
[the public repository](#the-public-repository).

Before the zip is made, `tools/kernel_kmi.py` checks every module of both models against the kernel: the stock
`vendor_boot`, `vendor_dlkm` and `system_dlkm` modules, and the module bank that our recoveries put in place of
the stock `vendor_boot` modules for an unknown kernel version. One wrong symbol checksum, missing symbol or refused
export fails the run.

After it, `tools/kernel_boot.py` starts the kernel of each zip in an emulated ARM machine (QEMU) and loads the same
modules. The kernel has to reach its first program and may refuse no module, except those that look for a part of the
phone and those that need one of them. The root driver has to start with the version of the table above.

## The public repository

The maintainer created [DeathThoughts/Deaths-Kernel](https://github.com/DeathThoughts/Deaths-Kernel) on 28 December
2026, so that everybody can get the source and build it.

- Its source is the merged tree, `final_tree` in `kernel/pins.json`. The device tree and Google's release are one commit
  each, and every repair of the tables above has a commit of its own.
- On top of that it has what a build needs: the settings (`deaths_a55x_defconfig`), the two stock certificates, the pins,
  and the names and checksums of the 2,812 symbols that the stock modules take.
- `build.sh` makes a zip with one command. The settings and the symbols are the ones of the workflow here. In a clone, the
  name of the kernel would end in the commit, so the script leaves an empty `.scmversion`.
- Its workflow *Build* runs by hand and gives each zip a download of its own.
  [Run 52384216776](https://github.com/DeathThoughts/Deaths-Kernel/actions/runs/52384216776) made the four zips for the
  testers from commit 9ce94ba0f, on 28 December 2026. Downloaded again, they passed the checks above: the emulated start
  with the modules of both models, the flashing in both recoveries and their choice of modules.
- A repair of the kernel belongs in both places: as a commit there, and in `kernel/resolutions.py` here.
- The maintainer published these four zips as [release v2.0](https://github.com/DeathThoughts/Deaths-Kernel/releases/tag/v2.0)
  on 28 December 2026. Its text says that this is a test version. A cloud session cannot publish or edit a release there.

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

The workflow's own build of 28 December, with the compiler of the stock kernel, has the same checksums.

None of this shows how the code behaves. Only a phone does.

## Started in an emulated machine on 28 December 2026

The first complete build of the workflow passed all of the above and would have left the phone without Bluetooth and
Wi-Fi. It refused 12 stock modules of `system_dlkm`, and 41 more need those: the check of the symbols takes for granted
that the kernel knows the stock keys, and it did not (`certs/system_certificates.S` above). Nobody got that zip. It
fails the new check.

The corrected kernel next to one that runs on phones, in the same machine with the stock modules of BYI1:

| | This kernel | Thanatos 1.2.1 |
| --- | --- | --- |
| Starts its first program, the 32-bit busybox of the zip | Yes | Yes |
| Modules that load, of 324 | 201 | 200 |
| Modules that find no phone, or need one of those | 120 | 120 |
| Modules that are not tried, because they stop a machine without the phone's firmware | 3 | 3 |
| Modules that are refused | None | `sec_debug_ssld_info.ko`, which wants a name of Samsung's kernel |

- The modules of BYI4, the bank of our recoveries and our own drivers give the same counts.
- With the phone's device tree entries for some of its parts, and a debug module changed for the test, 273 modules load
  on this kernel and 272 on Thanatos. Both stop at the same ones, first at Samsung's CPU scheduler (`ems.ko`).
- The zip was flashed into copies of the stock `boot` images with the shell and the programs of our OrangeFox and TWRP,
  as an SM-A556B on slot A and as an SM-A556E on slot B. Only the kernel in the active slot changed.
- The stock kernel does not start in this machine, because it calls Samsung's hypervisor.

### The finished zip, further on

[Run 52199302749](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/52199302749) made the zip
from commit 974aeeb. Its kernel gives the counts above with both models. It then went further in the same machine, with
test programs that are not in this repository:

| Tried | Result |
| --- | --- |
| Our OrangeFox and TWRP, handed over as the bootloader does it, for Android and for the recovery | All four times the module selector takes the stock 6.1.93 modules and goes on to the first program |
| f2fs with the phone's mount options: atomic and direct writes, mapped files, defragmenting, cleaning, pinned files | No wrong byte, and `fsck.f2fs` finds nothing |
| The same while the system has to swap and keeps file pages in the camera's 400 MiB | The same |
| A power cut in the middle of writes | All records that were reported as safe are there, and `fsck.f2fs` finds nothing |
| Every file of the DeathUI 9 system image and of the vendor image of B | The same checksums as on a computer |
| Encrypted `/data`: `dm-default-key`, file keys of version 2, inline encryption | Thanatos reads what this kernel wrote, and the other way round |
| Android's own start from the DeathUI 9 image, after the stock modules of B | SELinux enforces, KernelSU Next is active, 55 APEX packages mount, the BPF programs load, `netd` and `zygote` start |

- Android cannot finish its start in this machine: the screen service finds no screen and takes the others down with it.
  After 210 seconds the kernel stops, when the bug report tool opens a file of Samsung's `sec_debug_dprt.ko`. That
  module takes the name of a partition from the phone's device tree and crashes without one. Thanatos stops at the same
  line after 203 seconds, and 99 of the 100 commands of `init` that fail are the same on both.
- For this start only, the test left out the encryption of `/data` and the steps that wait for the phone's secure chip.
  The keys that this chip wraps were not tried.
- The zip of run 52326012656 differs by one source file (`drivers/base/core.c`) and the name. The modules of both models,
  the flashing in both recoveries and their choice of modules were tried again with it: the same results.

### The other root managers

The kernels for KernelSU, for SukiSU Nova and without root went through the same checks on 28 December 2026:

| | KernelSU 3.3.2 | SukiSU Nova 3.0.0 | Without root |
| --- | --- | --- | --- |
| Symbols and checksums for modules | The same file as with KernelSU Next | The same | The same |
| Stock modules of both models, and the bank of our recoveries | The counts above, none refused | The same | The same |
| Version that the driver reports at the start | 32767 | 30000 | No driver |
| The zip in OrangeFox and TWRP, as an SM-A556B on slot A and an SM-A556E on slot B | Only the kernel in the active slot changes | The same | The same |
| OrangeFox and TWRP, handed over as the bootloader does it | Both take the stock modules, and their own `init` starts the recovery | The same | Both take the stock modules |
| Android's own start from the DeathUI 9 image | As far as with KernelSU Next | The same | Not tried |
| The program of the published app (`ksud`) | Finds the driver, its version and its functions | The same | – |
| `su` for a program of the shell user | Becomes root (`u:r:ksu:s0`) and reads `/data/adb` | The same | – |

- KernelSU 3.3.2 and SukiSU Nova 3.0.0 have a part that KernelSU Next does not have. They put a small program in the
  place of the first `init selinux_setup`, and it hands over to the real `init`. So the start of Android and of both
  recoveries was tried with each of them.
- For the start of a recovery the phone's modules were left out here, because `init` gives up at the first one that finds
  no phone.
- While it compiles, SukiSU asks GitHub for its version. The build names the published version instead, so that the result
  does not depend on the answer.
- SukiSU's kernel patches at run time (KPM) are off, and none of the zips has SUSFS.
- None of these three has run on a phone.

The machine has no screen, touch, camera, sound, battery or Wi-Fi of the phone, and says nothing about heat or speed.

## On phones

| Phone | Result |
| --- | --- |
| SM-A556E | 28 December 2026: the kernel of run 52199302749 starts. A USB stick is not detected. Reported by the maintainer, without a log or the DeathUI build. |
| SM-A556B | Not tried yet |

### The USB stick

Most probably this is [the fault of DeathUI 9 up to BUILD 1](AFTERLIFE.md#usb-devices-otg), and not one of this kernel.
The log of the phone has to confirm it. In the emulated machine, with the stock `usb_notify_layer.ko` and a small test
module in place of the phone's USB port:

| Tried | Zip of run 52199302749 | Thanatos 1.2.1 | Zip of run 52326012656, with the repair |
| --- | --- | --- | --- |
| A stick on an emulated port, without the module | Found, 24 MiB written and read back | The same | The same |
| The words that DeathUI 9 writes to `usb_sl` | Refused, the module stays in its first state | The same | Taken as 0, 1 and 2 |
| A stick in the phone's port | The port never becomes a host | The same | Blocked until the first unlock, a host from then on |
| `echo 0 > /sys/class/usb_notify/usb_control/usb_sl` | A host at once | The same | Still taken |

- exFAT and the faster protocol of newer sticks (UAS) work too.
- The structures of the USB host code (hub, xHCI, dwc3, storage) are the ones of the stock kernel, field by field. Only
  `struct usb_hub` has a new field, at its end.
- The repair is `drivers/base/core.c` in the table above. Our own `usb_notify_layer.ko` takes the words without it.
- Thanatos 1.2.2 has a repair of its own: a few seconds after the start it writes the 0 once, if nothing else has set
  the state. That also helps ROMs that never write to the file, and USB is then open before the first unlock.
- With the repair here, USB is as on stock: after a restart there is no USB data, not even for `adb`, until the phone
  was unlocked once.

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

The GPU driver of this source wants `vangogh_lite_unified_evt0_b.bin` or `vangogh_lite_unified_evt0_e.bin`, by the model
of the phone. The stock `vendor_boot` has neither, so the module bank has to bring both. The module sets of OrangeFox
have them.

The device tree properties that our drivers read, from a scan of their source, were compared with what the stock
drivers name. The storage and scheduler drivers read three new ones, and have a default for each. No driver lost a
compatible string or a parameter.

## The organisation's own build

Its kernel repository, looked through on 27 December 2026:

| Branch | What it holds |
| --- | --- |
| `A556BXXUEDZE4` | For One UI: Google's kernel at 6.1.177, a small import of Samsung's source of A556BXXUEDZE4, and 167 files from A556BXXUIEZJ1 (Android 17) on top. The base of this kernel. |
| `lineage-24.0` | Left the first one on 31 October 2026. Changes for LineageOS, without Samsung's Android 17 source. |
| Pull request 2, `A556EXXUACYIA` | The first way: all of Samsung's source with Google's releases merged into it, past 6.1.172. Last commit on 6 June 2026. |
| `dependabot/…` | One KernelSU update, already in the first branch. |

Their build ([fiqys/build-kernel](https://github.com/fiqys/build-kernel)) replaces the `vendor_boot` drivers together
with the kernel, and leaves the modules of `system_dlkm` and `vendor_dlkm` to the ROM. Taken as it is, it does not fit
DeathUI 9: the table above, and its `vendor_boot` would take the place of our recovery.

### What is left to finish that branch

Its maintainer says that the rebase in `A556BXXUEDZE4` is not finished. On 27 December 2026 its commit `874b64e2a` was
compared with Samsung's newest source for this phone (A556EXXUIEZJ1, Android 17, 6.1.162), file by file and in both
directions, with the settings of the stock kernel and with Google's 6.1.196.

Most of Samsung's code in the branch is the older source of A556BXXUEDZE4, from September 2026. The newer source reached
167 files on 20 December 2026, mostly Wi-Fi, camera and device trees.

In the kernel itself:

| What is left | In this kernel |
| --- | --- |
| `fs/f2fs/file.c`: `f2fs_expand_inode_data()` gives one lock back twice, since the merge `c42205c6`. Every `fallocate` on a pinned file runs it. | Fixed |
| `block/bio.c`: two of the three places where Samsung limits a block request to 1 MiB | Put back. The file is now the same as Samsung's. |
| `drivers/usb/dwc3/host.c`: an older line of Samsung's undoes Google's fix against errors of the USB controller when the port goes from host back to device. `core.c` and `f_rndis.c` have a workaround of the same age (`host_detect`). | Google's code, as in Samsung's newest source |
| `mm/sec_mm/dump_tasks.c`: the list of processes in a panic waits for locks. `fs/f2fs/gc.c`: resizing a read-only file system says that it worked. | Fixed |
| Google's releases after 6.1.177: 26 files conflict, and a few that git merges by itself no longer fit | Done up to 6.1.196, in `kernel/resolutions.py` |
| From 6.1.193 on, f2fs no longer sets the mark that the file cache in the camera's memory needs (above) | One line put back |
| `a55x_defconfig`: 77 of about 7,500 settings differ from stock. 26 are Samsung's protections and 23 come from the newer source or the compiler. Of the other 28, those that change something are below. | All 28 are as on stock |
| The compiler: the settings were made with clang 23, and the stock kernel with clang 17 (r487747c) | The compiler of the stock kernel |
| Knox: the network monitor (NCM), NGKSM, KZT, HDM and the protections | Left out on purpose |

The settings that change something with One UI:

| Setting | Branch | Stock |
| --- | --- | --- |
| Lazy RCU (`RCU_LAZY_DEFAULT_OFF`, `RCU_NOCB_CPU_DEFAULT_ALL`) | On from the start | Off |
| Compression of the swap in memory (`ZRAM_DEF_COMP`) | zstd | lzo-rle |
| Link-time optimisation | ThinLTO | None |
| `SEC_DEBUG`, `PINCTRL_SAMSUNG_PMIC` | Built in | Modules |
| Name of the hotspot interface (`SCSC_AP_INTERFACE_NAME`), for the branch's own Wi-Fi module | `wlan1` | `swlan0`, the only name that the stock vendor's hotspot programs know |
| USB devices while the screen is locked (`DISABLE_LOCKSCREEN_USB_RESTRICTION`) | Allowed | Blocked |
| `SOFT_WATCHDOG`, `SEC_DEBUG_TSP_LOG`, `DEBUG_STACK_USAGE` | Off | On |
| `PROC_AVC`, `PM_USERSPACE_AUTOSLEEP`, `DM_BOW`, `DMA_RESTRICTED_POOL` | On | Off or not there |

In the drivers. This kernel has the same ones in its source, but its zip replaces only the kernel, so on the phone the
stock drivers stay:

- 76 files are older than in Samsung's newest source, or have changes of the organisation: USB notices, battery (with a
  switch of its own that stops charging), GPU, NPU, disk scheduler, secure world, touch, and Wi-Fi with WPA3. No driver
  is missing.
- The GPU driver picks its firmware by model, `vangogh_lite_unified_evt0_b.bin` or `vangogh_lite_unified_evt0_e.bin`. A
  stock `vendor_boot` has only `vangogh_lite_unified_evt0.bin`.
- The camera and NPU drivers need the device tree of their own firmware, and `scsc_mx` and `scsc_wlan` have to come from
  one build.

What else differs does nothing here:

- 6,791 files exist only in Samsung's source: other phones and chips, Knox, and tools for tests and builds.
- 336 files are in another folder, with the same contents.
- The organisation's own files are KernelSU, a list of SELinux denials (`/proc/avc_msg`) and the phone's device trees.
- Samsung's other lines that the branch lacks are statistics, log texts, self-tests that the stock kernel does not
  switch on either, code for Qualcomm phones, and older forms of lines that Google has changed since.

Pull request 2 also has a newer zstd, a faster CRC32 and changes to `mbcache` and `cpufreq`. Those are not in Samsung's
source, so they are extras.

So the source of this kernel is that branch with the first table done.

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
line by the same person, 6.1.148, has Google's LTS merged into Samsung's source and replaces only the Image too.
DeathUI's maintainer says that these kernels always worked, with a newer LTS or without. This kernel follows the same
plan.

## Installing and going back

- Flash the zip in the OrangeFox or TWRP of the DeathUI pack. Do not use it with the official OrangeFox: that one stops
  the start of Android on a kernel version it does not know.
- **Have a way back before you flash.** The recovery starts with the kernel in `boot`: if this kernel does not start,
  the recovery does not start either. Only Download mode works then. Keep the `boot.img` of your firmware in a `.tar`
  for Odin's AP slot; flashing only it keeps your data.
- Install only the app that belongs to the zip. To change the manager, remove the old app, flash the other zip and
  install its app.
- Leave SUSFS off in the root app. Its module `susfs_guard_lkm` most probably crashed a phone at three restarts
  ([the record](A55X-RECOVERY-BUILDS.md#the-recovery-that-did-not-open)), and would hide what comes from this kernel.
- The first test is only: does the phone start, and do Wi-Fi, Bluetooth, camera, touch, charging, USB and sound work.
