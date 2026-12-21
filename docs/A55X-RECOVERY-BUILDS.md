# Galaxy A55 recovery source audit

This audit covers the OrangeFox and TWRP module selector and the published SM-A556B, SM-A556E, OrangeFox R12.0_8 and AERA alpha11 reference images. The selector was compiled and tested offline. Device boot, recovery decryption and Wi-Fi runtime remain untested.

The [A55x recovery builds workflow](../.github/workflows/a55x-recovery-build.yml) builds unofficial OrangeFox, TWRP, H-Death and AERA test images for each model and compares them with these references. Every result below was compiled and checked offline; none of these images was tested on a phone.

## AVB verification and hardware status

AOSP's AVB integration treats verification errors as fatal on a `LOCKED` device. In `UNLOCKED` mode, the bootloader can treat certain errors as nonfatal, including key rejection, verification failure and rollback index errors. The device's bootloader supplies the verification policy, trusted keys and rollback indexes. Acceptance of a particular `vendor_boot` on SM-A556B or SM-A556E remains a device-specific result. [AOSP AVB device integration](https://android.googlesource.com/platform/external/avb/+/android17-release/README.md#locked-and-unlocked-mode) · [Android device state](https://source.android.com/docs/security/features/verifiedboot/device-state)

`avbtool verify_image` checks a VBMeta signature against its embedded key and checks the applicable descriptors using local image files. With `--key`, it also compares the embedded key against the supplied key. A standalone `vendor_boot` footer that passes these checks establishes consistency with the key and descriptors used in that offline check. Hardware acceptance depends on the bootloader's treatment of the active VBMeta chain, including any descriptor that covers `vendor_boot` and the keys the bootloader accepts. [AOSP `avbtool` verification](https://android.googlesource.com/platform/external/avb/+/android17-release/README.md#using-avbtool)

Use **Experimental, not tested on hardware** for an offline-only build. Record image verification, bootloader acceptance, recovery startup, userdata decryption and Wi-Fi with stock and Thanatos kernels as distinct results for each model. The current audit has test results for the selector and published reference images.

## Thanatos 1.2

The pinned Thanatos ZIP and its `Image` match the SHA-256 values in the source pins. The image banner gives `6.1.177-Thanatos`. Both stock boot images report `6.1.93-android14-11`. [Source and archive pins](../recovery/a55x/pins.json)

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

## CI builds

Each build job writes `a55x-<flavor>-<model>-offline`: `vendor_boot.img`, the Odin tar `vendor_boot.img.tar`, `SHA256SUMS`, a README, the AVB footer report with the run's public key, the source manifest and commits, and the hashes of the stock files staged into the tree.

| Flavor | Tree | What the CI changes |
| --- | --- | --- |
| OrangeFox, TWRP | OrangeFox `device/a55x` at `55a10875` (`feature/my-changes`), synced with the OrangeFox 12.1 or minimal TWRP 12.1 sources | The selector overlay above; the stock `scsc_mx.ko` of the model in the `6.1.93-android14-11` bank; `OF_ENABLE_FRP_ADDON=0` and `FOX_MOVE_MAGISK_INSTALLER_TO_RAMDISK=0`, where the tree sets 1; unofficial labels. The DTB stays OrangeFox's. |
| H-Death | `simplehima/h-death-recovery` at `0522ccde`, minimal TWRP 12.1 sources, `bootable/recovery` at `5c3d206a` | The project's theme and GUI patches; the recovery fragment repacked into the model's stock `vendor_boot`; unofficial labels. |
| AERA | `simplehima/android_device_samsung_a55x-AERA` at `30e4f6e2`, `AERA-Recovery/android_manifest` at `aabd43b2` with `bootable/recovery`, `vendor/recovery` and `vendor/twrp` pinned | The blobs and DTB from the model's stock images; the recovery fragment repacked into the model's stock `vendor_boot`; unofficial labels. |

Every label edit must match exactly one line of the tree, or the job fails: a CI image shows an `unofficial` or `-ci-` version instead of the maintainer's name or a release version. `PRODUCT_MODEL` is the model of the build. The stock inputs come from the stock releases and are checked against the frozen pins in [`references/eb-beta1.json`](../references/eb-beta1.json); the stock `vendor` comes from the archive's `vendor_a.img`.

The H-Death and AERA images keep the model's stock header, board string, command line, DTB, bootconfig, platform and DLKM fragments byte for byte. Only the recovery fragment changes, with the ramdisk and table sizes in the header. They carry no LineageOS modules, so the LineageOS 6.1.177 kernel is unsupported with them; for that kernel use the OrangeFox or TWRP build. On the SM-A556E that runs AERA alpha11 day to day, these two builds also swap alpha11's platform and DLKM fragments for the stock E ones; that change was not tried on that phone.

The H-Death build keeps the project's Updates screen. It follows the official `a55x-recovery` channel, whose releases are SM-A556E builds: do not install updates from it on an SM-A556B.

## Flashing and rollback

The CI footers are signed with a key made for each run, which no bootloader trusts. The phone needs a vbmeta with verification disabled (flags 2). The `vbmeta` job writes one to `a55x-vbmeta-disabled` with AOSP `avbtool` at a pinned commit (`make_vbmeta_image --flags 2 --padding_size 4096`): 4096 bytes, no signature, SHA-256 `fe1f4b55088fbc97040bc898d8b076f93c93e203c8ba7a15c8348080351f4ca2`, the same file the SM-A556B testers already flashed. It turns off AVB verification for every partition, so it stays on test phones.

1. Keep a copy of the `vendor_boot` the phone boots now, ready to flash back with Odin. `vendor_boot` starts every boot, normal and recovery: a selector that stops the boot stops Android too.
2. If the phone does not have the flags 2 vbmeta yet, flash `vbmeta.tar` in Odin's AP slot.
3. Flash `vendor_boot.img.tar` in Odin's AP slot, or `vendor_boot.img` with `fastboot flash vendor_boot` from OrangeFox's fastbootd. Samsung phones have no bootloader fastboot.
4. To go back, flash the saved `vendor_boot` with Odin. To restore verified boot, flash the model's stock firmware, vbmeta included.

Check on the phone, for each model and kernel: the recovery starts and decrypts userdata, Android boots, and Wi-Fi works. With Thanatos, `su -c 'dmesg | grep -iE "a55x_module_init|scsc_release|disagrees"'` can show the bank in use and any module the kernel rejected.

## Compare existing images offline

The workflow's `compare` job runs this comparison on every CI image that was built, the stock images of both models, R12.0_8 and alpha11, and writes `a55x-recovery-comparison` with `report.md`, `report.json`, the selector smoke results and the SHA-256 of every input. [`tools/a55x_find_image.py`](../tools/a55x_find_image.py) finds a reference image inside its release archive by its pinned size and SHA-256; a reference it cannot fetch is listed as unavailable.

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

The published alpha11 recovery contains both `system/bin/nuker.sh` and `cache/recovery/openrecoveryscript`. Their execution during recovery startup remains unverified. `nuker.sh` is a third-party script that formats userdata and rewrites `vendor` in `super`. In the H-Death and AERA trees at the pinned commits, it has two callers: `system/bin/decrypt`, which a user can type in the recovery terminal, and the cache `openrecoveryscript`. Nothing in those trees starts either one on its own; whether alpha11 also carries `decrypt` remains unverified, and the report lists every such file it finds. The CI builds remove all three files, and the repack refuses a recovery fragment that still has a file naming `nuker.sh`. The `vendor_boot` digest recorded in alpha11 also differs from the digest calculated over its described data. The offline inspector and AOSP `avbtool verify_image` agree on that discrepancy.
