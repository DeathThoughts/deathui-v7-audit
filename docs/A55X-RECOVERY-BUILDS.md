# Galaxy A55 recovery source audit

This audit covers the OrangeFox and TWRP module selector and the published SM-A556B, SM-A556E, OrangeFox R12.0_8 and AERA alpha11 reference images. The selector was compiled and tested offline. Device boot, recovery decryption and Wi-Fi runtime remain untested.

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

On B and E, the stock bank's `scsc_mx` provides matching CRCs for all 47 shared symbols imported by the stock `scsc_wlan`. The LineageOS bank provides matching CRCs for 45, with differences in `scsc_service_register_observer` and `scsc_service_unregister_observer`. This checks the module-to-module dependency. It leaves kernel-to-module loading and Wi-Fi on the device for runtime validation.

## Compare existing images offline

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

The published alpha11 recovery contains both `system/bin/nuker.sh` and `cache/recovery/openrecoveryscript`. Their execution during recovery startup remains unverified. The `vendor_boot` digest recorded in alpha11 also differs from the digest calculated over its described data. The offline inspector and AOSP `avbtool verify_image` agree on that discrepancy.
