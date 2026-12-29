# Galaxy A55 recovery source audit

This audit covers the OrangeFox and TWRP module selector and the published SM-A556B, SM-A556E, OrangeFox R12.0_8 and AERA alpha11 reference images. The selector was compiled and tested offline, and then one image was tried on a phone: see [Hardware results](#hardware-results).

The [A55x recovery builds workflow](../.github/workflows/a55x-recovery-build.yml) builds unofficial test images and compares them with these references: OrangeFox and TWRP as [one image for both models](#one-image-for-both-models), H-Death and AERA for each model. Apart from the hardware results, every result below was compiled and checked offline. The unified OrangeFox and TWRP are also in the [DeathUI 9 pack](DEATHUI9-PACK.md).

## Hardware results

| Date | Phone | Image | Kernel | Result |
| --- | --- | --- | --- | --- |
| 21 December 2026 | The second tester's SM-A556B | OrangeFox CI for the SM-A556B, run 50893555318 (`c7e1103838aa…`) | Thanatos | The tester flashed `vendor_boot.img`, Android started and Wi-Fi works. On 20 December the same phone had no `wlan0` with Thanatos. |
| 22 December 2026 | The same phone | The same image | Thanatos | `adb reboot recovery` and the recovery option of KernelSU Next both end in Android. The kernel crashes while Android shuts down, most probably because of the SUSFS in KernelSU Next: see [below](#the-recovery-that-did-not-open). |
| 22 December 2026, 19:37 | The same phone | The same image | Thanatos | The restart to the recovery did not crash. Android was back after eight minutes, with one other start in between, which fits an open recovery. Nobody has confirmed what the screen showed. |

The first row is only about Android. Nobody has yet said that they saw the recovery of a CI image on a phone.

The first two rows are the tester's reports. The cause in the second row and the whole third row come from the bug report of 23 December 2026. It has no hash of the recovery, but the bootloader logs the size of the ramdisk that it loads, and 55,258,394 bytes is the size in this image only. The phone's `system` and `vendor` were read back the same day and equal the frozen DeathUI 9 pair ([record](RUNTIME-TEST-MATRIX.md#a556b-working-installation)). Nothing was reported yet on userdata decryption in this recovery, the stock kernel with this image, the SM-A556E or the other seven images.

### The recovery that did not open

Solved on 23 December 2026 from a bug report: the recovery image was not the cause. The phone never got as far as starting it.

- **What happened.** On 22 December Android was asked three times to restart, at 13:57 and 14:00 to the recovery and at 14:02 to the bootloader. Each time the kernel crashed while it shut Android down. After a crash the bootloader starts Android and the request is lost.
- **The crash.** `VFS: Busy inodes after unmount of fuse`, then `kernel BUG at fs/super.c:510!`, in `generic_shutdown_super`. All three crashes have the same address. The shared storage could not be unmounted because something in the kernel still held files of it.
- **What held them, most probably.** Fifteen seconds before the third crash the kernel module `susfs_guard_lkm` logged that it hides folders in `/sdcard/Android/data`, which is on that storage. This is the SUSFS of the KernelSU Next app. Version 3.4.2, the one in the [pack](DEATHUI9-PACK.md), carries the module inside its `libksud.so`. It stays off until someone turns it on. The ROM and the kernel image do not have it.
- **Later that day.** The same phone, with the same recovery image, restarted at 19:37 to the recovery and at 19:57 to Android without a crash. On 23 December the module is no longer loaded.

That the module is the cause is a conclusion, not a proof. The first two crashes left only their address. Before the clean restart at 19:57 a foreign module was still loaded, by the kernel's taint flag, so having it loaded is not enough. The log of that session starts too late to show whether it hid folders. Nobody has turned it on again to see the crash return.

**If a restart to the recovery ends in Android:** turn off SUSFS in the KernelSU Next app, restart, and try again. The buttons open the recovery without Android's help: connect the phone to a PC by USB, hold the Side key and Volume Down until the screen goes off, then hold the Side key and Volume Up at once ([LineageOS describes the same](https://wiki.lineageos.org/devices/a55x/)). To see whether it was a crash, read `/proc/last_kmsg` in Android right after the failed try and look for `kernel BUG`. That log can contain the serial number, so it stays private.

Still open: a tester's word that the recovery opens, decryption of the data partition in it, and all of this on an SM-A556E. The unified OrangeFox and TWRP share their source and driver banks with this image.

What was checked offline before that report, against R12.0_8:

- Compared by their strings, the two `init` programs differ only in build paths. The recovery program comes from a newer OrangeFox source (8d3349a9 instead of 8cd9df2b), and its strings differ in the options that the CI sets. None of the init files and scripts that differ restarts the phone.
- In QEMU, with Thanatos 1.2.1 and the SM-A556B's own `init_boot`, both images start the recovery program. The driver lists were empty in that test. With the drivers, both stop at the same one, because the virtual machine has no Exynos hardware.
- R12.0_8 stops on purpose with any kernel that is not 6.1.93 or 6.1.177. That is why it hung at the Samsung logo on 20 December with the boot image of the DeathUI 8 pack, which is 6.1.155.

## AVB verification and hardware status

AOSP's AVB integration treats verification errors as fatal on a `LOCKED` device. In `UNLOCKED` mode, the bootloader can treat certain errors as nonfatal, including key rejection, verification failure and rollback index errors. The device's bootloader supplies the verification policy, trusted keys and rollback indexes. Acceptance of a particular `vendor_boot` on SM-A556B or SM-A556E remains a device-specific result. [AOSP AVB device integration](https://android.googlesource.com/platform/external/avb/+/android17-release/README.md#locked-and-unlocked-mode) · [Android device state](https://source.android.com/docs/security/features/verifiedboot/device-state)

`avbtool verify_image` checks a VBMeta signature against its embedded key and checks the applicable descriptors using local image files. With `--key`, it also compares the embedded key against the supplied key. A standalone `vendor_boot` footer that passes these checks establishes consistency with the key and descriptors used in that offline check. Hardware acceptance depends on the bootloader's treatment of the active VBMeta chain, including any descriptor that covers `vendor_boot` and the keys the bootloader accepts. [AOSP `avbtool` verification](https://android.googlesource.com/platform/external/avb/+/android17-release/README.md#using-avbtool)

Use **Experimental, not tested on hardware** for an offline-only build. Record image verification, bootloader acceptance, recovery startup, userdata decryption and Wi-Fi with stock and Thanatos kernels as distinct results for each model. The current audit has test results for the selector and published reference images.

## Thanatos 1.2

The pinned Thanatos ZIP and its `Image` match the SHA-256 values in the source pins. The image banner gives `6.1.177-Thanatos`; the workflow's `compare` job reads it again from the pinned kernel on every run. Both stock boot images report `6.1.93-android14-11`. [Source and archive pins](../recovery/a55x/pins.json)

The overlay adds a full-release rule to the OrangeFox board tree for Thanatos 1.2. A release and build version match first, followed by a full release with any build version, then a base release and the wildcard fallback. The runtime rejects two matches at the same priority. The build-time validator rejects duplicate keys and requires an explicit fallback.

| Kernel | Published R12.0_8 selector in QEMU | Patched selector in the compiled harness |
| --- | --- | --- |
| Stock B and E | `6.1.93-android14-11` | `6.1.93-android14-11` |
| Thanatos 1.2 | `6.1.177-g8037df8b3a8c` | `6.1.93-android14-11` |
| LineageOS 6.1.177 | `6.1.177-g8037df8b3a8c` | `6.1.177-g8037df8b3a8c` |
| Unknown release | Stopped before the `/init` stub | `6.1.93-android14-11` fallback |

The QEMU control ran the published selector as PID 1 in an isolated chroot with an `/init` stub and fixtures for the bank paths. For the unknown release, it paused after reading the profile table until the timeout. This confirms the selector's behavior in the harness.

The workflow's `compare` job runs the same check with [`tools/a55x_selector_smoke.py`](../tools/a55x_selector_smoke.py) on every OrangeFox and TWRP CI image, and on R12.0_8 as the control, and fails when a kernel gets another bank. A local run of those steps on the OrangeFox and TWRP artifacts of run 50865253933 (commit 6c72945) gave the right-hand column on both models, and R12.0_8 gave the middle one.

On B and E, the stock bank's `scsc_mx` provides matching CRCs for all 47 shared symbols imported by the stock `scsc_wlan`. The LineageOS bank provides matching CRCs for 45, with differences in `scsc_service_register_observer` and `scsc_service_unregister_observer`. This checks the module-to-module dependency. It leaves kernel-to-module loading and Wi-Fi on the device for runtime validation.

## One image for both models

The OrangeFox and TWRP images serve the SM-A556B and the SM-A556E, as OrangeFox's own releases do. Up to run 50950502427 the CI built them per model. Those pairs differ in the model name, the build stamps and one file: the `scsc_mx.ko` (Wi-Fi and Bluetooth core driver) in the bank for the stock kernel.

It is also the only file that differs between the DLKM ramdisks of BYI1 and BYI4. Compared function by function, the two are the same code with another release number, 23 on the SM-A556B and 26 on the SM-A556E, which the driver only reports as its version. Their 118 exports, their imports and their strings are identical, and the five modules of either phone that use the driver (`scsc_wlan`, `scsc_bt`, `scsc_mmap`, `scsc_wifilogger` and `mx_client_test`) match both.

The unified images keep the SM-A556E's file, which the tree and R12.0_8 already carry, so the CI changes no module. It has run on an SM-A556B: the first tester's kernel log of 17 December comes from a phone with R12.0_8. Its recovery boot prints driver release 12.23.0.147.26, and in the Android boot before it the phone's own `scsc_wlan` loaded and created `wlan0`.

[Run 50971623374](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/50971623374) built both from the same source commits as run 50950502427, with the [fastboot change](#fastboot-mode-and-the-vendor-partition) below. Compared file by file with the per-model images of that run, each unified image differs from the SM-A556E one only in the model name, the version label, the build date and IDs and the ramdisk's list of hashes, and from the SM-A556B one also in `scsc_mx.ko`. In the workflow's `compare` job the selector picks the stock bank for the stock kernels, Thanatos and an unknown kernel, and that bank's `scsc_mx.ko` matches the `scsc_wlan` of both models. Neither image has been tried on a phone.

| Image | `vendor_boot.img` SHA-256 | `vendor_boot.img.tar` SHA-256 |
| --- | --- | --- |
| OrangeFox | `368d0edfa5fabab23fd625d127cbcc627124f467c7f0659e8010ed981747b274` | `fa65d97aab0c634880717b91648c18457bf8bc1daee949571508a9ee6354ae94` |
| TWRP | `e08c73045dff3ac2e905571f3d5727170c170e25d588cdb9477f457c1d929c0c` | `833060322ff45058e02fd60c5de6fd91f785dd13fc17f5e9aad7255f724ea56f` |

## Fastboot mode and the vendor partition

On 20 December 2026 the second tester could not flash `vendor` in the fastboot mode of OrangeFox R12.0_8 on the SM-A556B. The phone answered `Writing 'vendor_a' FAILED (remote: 'No such file or directory')` and `partition-size:vendor_a FAILED (remote: 'Could not open partition')`, while the other logical partitions gave their sizes. An older TWRP flashed the same image on that phone.

This is the cause as read in the sources, not yet confirmed on a phone. TWRP and OrangeFox map all logical partitions when they start. In fastboot mode they then unmap them once, because `fastbootd` maps a partition itself when it opens it and fails if the name is still mapped. The `prepare_stock_tee.sh` of the a55x tree runs in every recovery start, fastboot mode included, and mounts the phone's vendor for a moment to copy the TEE files that decryption needs. If that overlaps with the unmapping, vendor stays mapped and nothing tries again.

The two TWRP images of the DeathUI 8 packs, which the maintainer reports do flash `vendor`, fit this. They are `3.7.1_12-TND_B004` for the SM-A556B (`vendor_boot.img` `1d4ec889edaa…`) and `3.7.1_12-Lyinceer_04` for the SM-A556E (`cb534432238a…`). Neither has the script, and nothing in their init files mounts the phone's vendor. Their `fastbootd` is byte for byte the one in the CI TWRP (`38331e9550ac…`), so the fastboot program itself is not what differs. Two warnings about reusing them: their platform and DLKM ramdisks come from another firmware (264 of 302 paths differ from BYI1 and BYI4), so they are for flashing only, and the SM-A556E one holds `nuker.sh`, which its `decrypt` command runs.

The overlay makes the script read `ro.twrp.fastbootd`, which both recoveries set before they map the partitions, and stop there in fastboot mode, where nothing is decrypted. [`tests/test_a55x_stock_tee.py`](../tests/test_a55x_stock_tee.py) runs the script in both modes with stand-ins for the commands it calls. The images of run 50893555318 do not have this change.

[Run 50950502427](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/50950502427) built TWRP and OrangeFox with it, from the same sources. Compared file by file with run 50893555318, each image differs only in this script, the build date and IDs, and the ramdisk's two file lists. The OrangeFox for the SM-A556B is therefore the image that ran on the tester's phone plus this change. Flashing `vendor` with these images has not been tried on a phone.

| Image | `vendor_boot.img` SHA-256 |
| --- | --- |
| OrangeFox SM-A556B | `bc9a0558076f208afe20feb29caeb110757addacce8b1370b90fd17ec0dc3d90` |
| OrangeFox SM-A556E | `45ea031b2f2b95fb56696d6ab809957c7d60bc38eed9585966433403c2fae540` |
| TWRP SM-A556B | `4f8bf1a21301814137f507ec72d21adf7a6f6eaf7950e6835efd3906a05bf602` |
| TWRP SM-A556E | `9757604818897e2c531ff48ed0c7ccb2b9ce43ec24eebb0beb2db09c62785347` |

H-Death and AERA mount vendor in `hdeath-tee.sh` and keep it mounted, also in fastboot mode. To flash `vendor`, use TWRP or OrangeFox.

## CI builds

Each build job writes `a55x-<flavor>-<model>-offline`, where the model of OrangeFox and TWRP is `unified`: `vendor_boot.img`, the Odin tar `vendor_boot.img.tar`, `SHA256SUMS`, a README, the AVB footer report with the run's public key, the source manifest and commits, what the CI changed in the device tree and in `bootable/recovery` (`a55x.diff` and `recovery.diff`). For H-Death and AERA, `prepared-files.sha256` has the hashes of the stock files staged into the tree, and `replaced-files.txt` lists the platform and DLKM files of the compiled tree that gave way to the stock ones.

OrangeFox and H-Death also get `a55x-<flavor>-<model>-installer`, the zip each project publishes for flashing from an installed recovery. OrangeFox's own build makes its zip, and the job checks that the image inside is the one in the `offline` artifact, whose AVB footer differs. H-Death's `tools/make-ota-zip.py` packs the finished image. Both zips write `vendor_boot` in both slots, so no slot keeps the old one. H-Death's cannot tell an SM-A556B from an SM-A556E: take the zip of the phone's model.

| Flavor | Tree | What the CI changes |
| --- | --- | --- |
| OrangeFox, TWRP | OrangeFox `device/a55x` at `55a10875` (`feature/my-changes`), synced with the OrangeFox 12.1 or minimal TWRP 12.1 sources | The selector and fastboot overlays above; `OF_ENABLE_FRP_ADDON=0`, where the tree sets 1; unofficial labels, with `OF_ADVANCED_SECURITY=1` set by hand because OrangeFox sets it only for its Stable label. The DTB stays OrangeFox's. |
| H-Death | `simplehima/h-death-recovery` at `0522ccde`, minimal TWRP 12.1 sources, `bootable/recovery` at `5c3d206a` | The project's theme and GUI patches; the recovery fragment repacked into the model's stock `vendor_boot`; unofficial labels. |
| AERA | `simplehima/android_device_samsung_a55x-AERA` at `30e4f6e2`, `AERA-Recovery/android_manifest` at `aabd43b2`, with the 47 projects it leaves on moving branches pinned by [`aera_lock.xml`](../recovery/a55x/aera_lock.xml) | The blobs and DTB from the model's stock images; the files of [`aera_left_out.txt`](../recovery/a55x/aera_left_out.txt) out of the ramdisk; the recovery fragment repacked into the model's stock `vendor_boot`; no debug information in the object files, which filled the runner's disk; unofficial labels. |

Space used of the 64 MiB, in MiB: OrangeFox 53.0, TWRP 42.1, H-Death 56.1, AERA 63.8.

Every label edit must match exactly one line of the tree, or the job fails: a CI image shows an `unofficial` or `-ci-` version, and AERA `A55x CI` as its maintainer, instead of the maintainer's name or a release version. H-Death and AERA carry the model of the build in `PRODUCT_MODEL`; OrangeFox and TWRP keep the tree's `Galaxy A55`. The stock inputs come from the stock releases and are checked against the frozen pins in [`references/eb-beta1.json`](../references/eb-beta1.json); the stock `vendor` comes from the archive's `vendor_a.img`.

The H-Death and AERA images keep the model's stock header, board string, command line, DTB, bootconfig, platform and DLKM fragments byte for byte. Only the recovery fragment changes, with the ramdisk and table sizes in the header. They carry no LineageOS modules, so the LineageOS 6.1.177 kernel is unsupported with them; for that kernel use the OrangeFox or TWRP build. On the SM-A556E that runs AERA alpha11 day to day, these two builds also swap alpha11's platform and DLKM fragments for the stock E ones; that change was not tried on that phone. The published alpha11 and H-Death 2.5 share those two fragments, and 264 of their 302 files are not the ones of stock BYI4: all 261 modules, `first_stage_ramdisk/dpolicy` and both copies of the SGPU firmware `vangogh_lite_unified_evt0.bin`. Their board string is `SRPWK16A007`, and BYI4's is `SRPWK16A010`, so they probably come from another SM-A556E firmware.

AERA does not fit as it is compiled. `vendor_boot` is 64 MiB, and `avbtool` leaves 67,039,232 bytes of it for the image; with the stock platform and DLKM ramdisks and AERA's own recovery ramdisk, the SM-A556B image of run 50893555318 took 78,647,296. AERA's README ("Known size limit") says that its release leaves out non-essential tools and the CJK font to fit, but the tree has no step that does it. The repack leaves out the files of the pinned sources that the published alpha11 also lacks, and no others: `7za`, `aera-otaripper`, `extract.erofs64`, `lpdump`, `lpmake`, `lpunpack`, `magiskboot`, `mkfs.erofs`, `update_engine_sideload`, `zip`, `zstd` and four fonts. The image then takes 66,848,768, with 190,464 bytes to spare, and its ramdisk holds the same files as alpha11's except `nuker.sh`, its two callers and the link to `magiskboot`, which alpha11 kept without its target. The repack stops if a listed file is not in the ramdisk or if a link would lose its target, and it takes the files out of the two file lists that the ramdisk carries.

The comparison lists one stock file as changed against alpha11, `vendor/lib64/hw/gatekeeper.s5e8845.so`: alpha11 and H-Death 2.5 carry another build of it. Neither copy runs, because `hdeath-ns.sh` starts the gatekeeper with the phone's own vendor partition mounted over `/vendor`. The seven `*_contexts` files it lists differ from alpha11's only in the path of the build directory, which stays in their `#line` comments.

Read in the sources, an AERA user loses what alpha11 users already lack: opening and making archives in the file manager (`7za`), OTA zips that install through `update_engine_sideload`, the options that repack a boot or recovery image (`magiskboot`), and the Chinese, Japanese, Korean, Hindi and Bengali glyphs. Without `aera-otaripper`, AERA extracts a payload with its built-in code. `lpdump`, `lpmake`, `lpunpack`, `mkfs.erofs` and `extract.erofs64` only served `nuker.sh`, described at the end of this page.

A build that fails keeps what it compiled for 7 days in `a55x-<flavor>-<model>-failure-log`. The [AERA repack workflow](../.github/workflows/a55x-aera-repack.yml) packages the AERA images of the run it names with the current scripts, in minutes instead of a new two-hour build, and compares them with the other images of that run; `compiled-by.txt` in its artifacts names both runs. The [inventory workflow](../.github/workflows/a55x-release-inventory.yml) lists every file of the published R12.0_8, H-Death 2.5 and alpha11 with its size and hash.

The H-Death build keeps the project's Updates screen. It follows the official `a55x-recovery` channel, whose releases are SM-A556E builds: do not install updates from it on an SM-A556B.

## What the projects document and what the images hold

Checked on 21 December 2026 against each project's own pages and releases, and against the files in the published images.

| Item | What the project documents | CI image |
| --- | --- | --- |
| Magisk | OrangeFox keeps its Magisk addon in the ramdisk (`FOX_MOVE_MAGISK_INSTALLER_TO_RAMDISK=1` in the a55x tree); R12.0_8 carries v31.1. It is an installer that the user runs, so the image itself is not rooted. The wiki warns that a full ramdisk stops the recovery from booting while the build still succeeds: compare the ramdisk size with R12.0_8's in the report. TWRP, H-Death and AERA document no Magisk. | OrangeFox: `FFiles/OF_Magisk/Magisk.zip` and `uninstall.zip`, as in R12.0_8. The images of run 50865253933 (6c72945) lack both. |
| vbmeta | It is a partition of its own, so no recovery image can hold it, and no page or release read for these recoveries asks for one with verification disabled. OrangeFox's wiki lists two optional settings that patch vbmeta, both experimental and off by default, and the a55x tree sets neither. That tree does build a vbmeta with flags 3, which the R12.0_8 zip does not carry. | A separate artifact, `a55x-vbmeta-disabled` (flags 2). |
| FRP addon | OrangeFox's wiki calls the addon, which removes factory reset protection, very highly experimental and leaves it off by default. The a55x tree and R12.0_8 turn it on. | Off on purpose, so the entry is missing from the menu. `FFiles/OF_DelFRP/OF_DelFRP.zip` is there, as in R12.0_8. |
| ADB and MTP before the password | OrangeFox's Stable builds keep both off until the recovery is unlocked (`OF_ADVANCED_SECURITY`). | OrangeFox: the same. |
| Installer zip | OrangeFox and H-Death publish one. | The `installer` artifacts. |

[OrangeFox build variables](https://wiki.orangefox.tech/dev/build_vars) · [H-Death 2.5](https://github.com/simplehima/h-death-recovery/releases/tag/v2.5) · [AERA alpha11](https://github.com/simplehima/android_device_samsung_a55x-AERA/releases/tag/v3.0-alpha11) · [Magisk installation](https://topjohnwu.github.io/Magisk/install.html) · [AVB flags](https://android.googlesource.com/platform/external/avb/+/android17-release/libavb/avb_vbmeta_image.h). TeamWin publishes no TWRP for this phone, so the TWRP images have no release to compare with.

Three programs are missing or incomplete because of the sources, not of the CI:

- TWRP and H-Death have no `openaes`. TeamWin's `Android.mk` at `5c3d206a` builds it only when `TW_EXCLUDE_ENCRYPTED_BACKUPS` has a value, and otherwise compiles the recovery without encrypted backups.
- H-Death has no `debuggerd`. Its `BoardConfig.mk` lists it in `TW_RECOVERY_ADDITIONAL_RELINK_FILES`, a name that those sources do not read.
- OrangeFox's `openaes` needs `libopenaes.so`, which R12.0_8 does not carry either.

## Flashing and rollback

The CI footers are signed with a key made for each run, which no bootloader trusts. The phone needs a vbmeta with verification disabled (flags 2). The `vbmeta` job writes one to `a55x-vbmeta-disabled` with AOSP `avbtool` at a pinned commit (`make_vbmeta_image --flags 2 --padding_size 4096`): 4096 bytes, no signature, SHA-256 `fe1f4b55088fbc97040bc898d8b076f93c93e203c8ba7a15c8348080351f4ca2`, the same file the SM-A556B testers already flashed. It turns off AVB verification for every partition, so it stays on test phones.

1. Keep a copy of the `vendor_boot` the phone boots now, ready to flash back with Odin. `vendor_boot` starts every boot, normal and recovery: a selector that stops the boot stops Android too.
2. If the phone does not have the flags 2 vbmeta yet, flash `vbmeta.tar` in Odin's AP slot.
3. Flash `vendor_boot.img.tar` in Odin's AP slot, or `vendor_boot.img` with `fastboot flash vendor_boot` from OrangeFox's fastbootd. Samsung phones have no bootloader fastboot.
4. To go back, flash the saved `vendor_boot` with Odin. To restore verified boot, flash the model's stock firmware, vbmeta included.

Check on the phone, for each model and kernel: the recovery starts and decrypts userdata, Android boots, and Wi-Fi works. With Thanatos, `su -c 'dmesg | grep -iE "a55x_module_init|scsc_release|disagrees"'` can show the bank in use and any module the kernel rejected.

### The other slot

TWRP and OrangeFox can change the active slot. In the logs of two SM-A556B phones the bootloader's own table marks slot B as not bootable, with no tries left, so the phone would not pick it by itself. A slot changed by hand, by another ROM or by an OTA starts with that slot's bootloader, and LineageOS warns that the inactive slot can be empty or hold a much older firmware, up to a hard brick.

LineageOS's [`copy-partitions-20261011-signed.zip`](https://mirrorbits.lineageos.org/tools/copy-partitions-20261011-signed.zip) (SHA-256 `98634a47553f4424642e269fd0e47713358266cd23e5797b4b27b8325be91103`) copies the running slot's firmware to the other slot. Run it once per phone, after stock BYI1 or BYI4 has started.

- By the partition list of an SM-A556B it copies 15 partitions: `bootloader`, `cp_debug`, `drm_plugin`, `fld`, `harx`, `keystorage`, `ldfw`, `optics`, `prism`, `radio`, `sld`, `tzar`, `tzsw`, `uh` and `up_param`. The SM-A556E's list was not read.
- It leaves `boot`, `dtbo`, `init_boot`, `vbmeta`, `vbmeta_system`, `vendor_boot` and the logical partitions alone, so the other slot still has no working Android.
- Run in emulation by the unified OrangeFox and TWRP on made-up partitions, it made the 15 pairs equal from either slot and changed nothing else. On 29 December 2026 the recoveries themselves ran it on the [virtual phone](TESTING-WITHOUT-A-PHONE.md#a-file-for-a-tester), with the same result, before and after an [Android update](OTA.md). It has not been tried on a phone with these recoveries.

The script checks neither the firmware nor the copy. This read-only command compares the slots, in the recovery's `adb shell` or in a root shell on Android, and prints `same` or `DIFFERENT` for each partition:

```
cd /dev/block/by-name; for a in *_a; do p=${a%_a}; case $p in boot|dtbo|init_boot|vbmeta|vbmeta_system|vendor_boot) continue;; esac; cmp -s $a ${p}_b && echo $p same || echo $p DIFFERENT; done
```

Both recoveries also bring an old `snapuserd`, of Android 12.1, in `first_stage_ramdisk/system/bin`. It does nothing in normal use. After an update of Android's own kind the phone's start image would take it, and the kernel stops with a panic: seen with both on the [virtual phone](TESTING-WITHOUT-A-PHONE.md#the-virtual-phone). The recoveries can stay as they are, because a package for such an update can bring a newer one that wins over it. See [updates](OTA.md#the-repair-that-the-package-brings).

The slot buttons of our OrangeFox and TWRP copy the firmware by themselves. Both images have the slot service of the pinned device tree (`boot_control/` at `55a10875`). Before it selects the other slot, it compares the same partitions, copies the ones that differ and reads them back, and it stops if the other slot's bootloader has a higher binary revision. `/vendor/bin/hw/android.hardware.boot@1.2-service.a55x --audit` only compares them. On 29 December 2026 the [virtual phone](TESTING-WITHOUT-A-PHONE.md#a-file-for-a-tester) ran it in both recoveries, with an [Android update](OTA.md) waiting in slot B: slot A was active again and started. The service had copied `optics` and `prism` back to it, with [one other byte](OTA.md#what-was-tried) in each. The two boot areas of the storage, which the service checks first, were made up there, and no phone has tried it. Android starts only from a slot that DeathUI was installed in, by the zip or by such an update.

On a phone the buttons and copy-partitions will always write the first stage, `fld`, because the bootloader keeps a [mark](OTA.md#what-the-bootloader-does-with-slot-b) in it that differs between the slots. They copy from the running slot, so an interrupted copy leaves the running one whole. The copy brings the mark along, and with it the bootloader's own try counter stays off in the slot that it was copied to.

## Compare existing images offline

The workflow's `compare` job runs this comparison on every CI image that was built, the stock images of both models, OrangeFox R12.0_8, H-Death 2.5 and AERA alpha11, and writes `a55x-recovery-comparison` with `report.md`, `report.json`, the selector smoke results and the SHA-256 of every input. [`tools/a55x_find_image.py`](../tools/a55x_find_image.py) finds a reference image inside its release archive by its pinned size and SHA-256; a reference it cannot fetch is listed as unavailable. With `--release LABEL=PUBLISHED_LABEL`, the report also lists what each image lacks, adds and changes against the published image of its own project, and the default properties that differ.

Use `python3 tools/a55x_vendor_boot.py inspect IMAGE` to view image and fragment metadata. `tools/a55x_vendor_boot_report.py` compares the reference images and writes `report.md` and `report.json`. Pass an optional `--stock-wlan MODEL=FILE` with that model's stock `scsc_wlan.ko` to calculate the shared CRCs. The contents readers use `lz4` for stock and alpha11 and `zstd` for the official OrangeFox reference. [Stock B BYI1](https://github.com/DeathThoughts/deathui-a55-integration/releases/tag/stock-a556b-byi1) · [Stock E BYI4](https://github.com/DeathThoughts/deathui-a55-integration/releases/tag/stock-a556e-byi4)

```sh
python3 tools/a55x_vendor_boot_report.py \
  --stock SM-A556B=/path/to/b-vendor_boot.img \
  --stock SM-A556E=/path/to/e-vendor_boot.img \
  --image 'OrangeFox R12.0_8:SM-A556E=/path/to/fox-vendor_boot.img' \
  --image 'AERA alpha11:SM-A556E=/path/to/aera-vendor_boot.img' \
  --stock-wlan SM-A556E=/path/to/e-scsc_wlan.ko \
  --output a55x-report
```

Stock B, stock E and AERA alpha11 have identical DTB bytes. The OrangeFox reference uses a different DTB. The alpha11 platform has the same entries as stock on both models and differs in `first_stage_ramdisk/dpolicy` and two copies of `vangogh_lite_unified_evt0.bin`. The stock E board string is `SRPWK16A010`, and alpha11 uses `SRPWK16A007`. [OrangeFox R12.0_8](https://api.orangefox.download/v3/releases/6afef21903bb942da5556a5a) · [AERA alpha11](https://github.com/simplehima/android_device_samsung_a55x-AERA/releases/tag/v3.0-alpha11)

The published alpha11 recovery contains both `system/bin/nuker.sh` and `cache/recovery/openrecoveryscript`. Their execution during recovery startup remains unverified. `nuker.sh` is a third-party script that formats userdata and rewrites `vendor` in `super`. In the H-Death and AERA trees at the pinned commits, it has two callers: `system/bin/decrypt` and the cache `openrecoveryscript`. Nothing in those trees starts either one on its own, and the published alpha11 and H-Death 2.5 carry the script and both callers. On H-Death 2.5, typing `decrypt` in the recovery terminal runs the script; the command that decrypts is `twrp decrypt PASSWORD`. AERA's own `sbin/decrypt` comes first in its search path. The CI builds remove all three files, and the repack refuses a recovery fragment that still has a file naming `nuker.sh`. The `vendor_boot` digest recorded in alpha11 also differs from the digest calculated over its described data. The offline inspector and AOSP `avbtool verify_image` agree on that discrepancy.
