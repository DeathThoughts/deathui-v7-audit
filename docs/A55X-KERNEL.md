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
| `struct usb_hub`, `struct usb_udc`: the new fields at the end | Upstream added them in the middle. Samsung's USB modules have the old layout, and no checksum covers these two. |
| Protected export lists from upstream | The device tree had deleted them. |
| f2fs, device mapper | Samsung's lines still used the older upstream forms. |

## Settings

The settings of the stock kernel (read from the stock boot image), with these changes:

- UH, RKP, KDP, DEFEX, PROCA, FIVE and DSMS off. SELinux stays enforcing.
- KernelSU Next 3.4.2 (version 33355, the manager app of the pack). Without root hiding.
- The two certificates that signed the stock `system_dlkm` modules are trusted (BYI1 and BYI4 have different keys), so
  that those modules still count as signed.
- The debug settings stay as on stock. Without BTF, `struct module` is 64 bytes smaller and no stock module loads.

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
  no longer matches.
- The 108 hooks and tracepoints that the modules register have the same parameters as on stock.

None of this shows how the code behaves. Only a phone does.

## Installing and going back

- Flash the zip in the OrangeFox or TWRP of the DeathUI pack. Do not use it with the official OrangeFox: that one stops
  the start of Android on a kernel version it does not know.
- **Have a way back before you flash.** The recovery starts with the kernel in `boot`: if this kernel does not start, the
  recovery does not start either. Only Download mode works then. Keep the `boot.img` of your firmware in a `.tar` for
  Odin's AP slot; flashing only it keeps your data.
- The first test is only: does the phone start, and do Wi-Fi, Bluetooth, camera, touch, charging, USB and sound work.
