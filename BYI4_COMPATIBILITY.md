# DeathUI 9 BYI4 compatibility

Target is SM-A556E on A556EXXSABYI4. The candidate workflow reuses the system artifact from Actions run 47035294060. It pins that image, the bytecode tool, the camera configuration input and output, and the stock VNDK 34 APEX by SHA-256.

## System changes

- SDHMS: the stock A55 model policy adds a legacy `DEX` thermal controller. The DeathUI 9 SDHMS enum only defines `LTB`, `LCD`, `GDM`, `GDMLTB`, `SS` and `EMR`. The previous combined build sent the stock policy to that parser. Two crash dumps name the unsupported enum and the boot reason identifies RescueParty. The update removes the single legacy entry from the model asset before encoding it and verifies that the remaining XML is identical. The signed SDHMS APK, donor default asset, BYI4 sensor and cooling rules, trip points and GPU frequency limits are preserved. The adapted model XML SHA-256 is `a3ea4b9dc11e87661e2c99fbebfef42f3ce6473ebfa43987d5dafbc6c273ba89`. The legacy controller is absent from the donor code and the tester log reports that the DeX listener is unsupported. The device's temporary RescueParty override must be cleared for boot verification.
- Camera: the BYI4 stock camera configuration has no HDR10 or HLG recording modes. The captured HAL metadata has no standard 10-bit dynamic-range capability, and the tester's HDR10 capture had dropped buffers and freezes. The One UI 9 camera configuration now disables HDR10 and HLG recording flags and retains its other settings, including the existing BYI4 portrait and snapshot-size fixes. This restores a stock capability boundary. Recording quality, the SRIB native crash, JPEG paths, stabilization and optional capture tags still need separate verification.
- VINTF: the existing verified BYI4 VNDK 34 APEX and framework declaration are retained. The previous combined build passed on-device VINTF. The candidate still needs an on-device VINTF check.

## Vendor comparison

The A556E BYG2 and BYG4 V7 entries were extracted from the V7 release with range requests. Their ZIP CRCs and uncompressed sizes passed. The original BYI4 vendor image matches the release SHA-256.

| Reference | SHA-256 | Content differences from BYI4 |
| --- | --- | --- |
| BYI4 stock | `77808534a62c6a8cf743569bbc3b1bca697c0124c3264d8f7bee82246c16a96d` | Reference |
| V7 A556E BYG2 | `66c7b3ca20fdd03532803606f2b821d1643fd4e307a61b675a767e35202485f4` | 67 changed, 0 added, 0 removed |
| V7 A556E BYG4 | `d3671cd4ad10d9a84e884cc12e46ff7989a0c304ff623d194904b8c3ef82fddd` | 66 changed, 0 added, 0 removed |

All three have 1,735 paths below the root. The camera provider, its manifest, media profiles, CSC and hardware JPEG libraries have identical contents across the three images. The camera HAL binaries differ, along with the image-processor firmware. The HALs have identical ELF dependency names and dynamic symbol sets, which does not verify their runtime contracts with the different firmware. Both V7 images are also missing seven `user.pa` xattrs present in stock BYI4 on executables including KeyMint, Gatekeeper and Knox Guard. Use stock BYI4 vendor and ODM with the system-only candidate. [Full per-file comparison](BYI4_VENDOR_DIFF.csv)

## Validation and remaining issues

- Assembled and disassembled the modified framework DEX using the recovered donor framework and the existing project bytecode tools. Verified the six stock GPU limit rules use the A55 clock table and the adapted XML differs by one entry. Ran the combined repacker against a local EROFS fixture containing the recovered camera XML, signed SDHMS APK, donor framework with the existing NPU patch, VINTF manifest and stock APEX. The repack passed full EROFS readback and metadata checks.
- The recovered NFC null-map patch also assembled and passed its bytecode checks. Its target is `framework-nfc.jar` inside the signed NFC services APEX. It is excluded from the candidate pending a verified signing and activation path.
- Knox Guard still needs an end-to-end compatible interface and SELinux identity. BYI4 exposes the legacy `tlc.kg` HAL and the donor expects `kg30`. No Knox Guard, attestation, SELinux or boot-chain changes are included.
- The current CellBroadcast capture includes receiver configuration starts. The crash records in the archive are insufficient to justify another emergency-alert module change. Samsung Health appears in package and UI logs, but has no confirmed application crash stack in this capture. Wi-Fi, IMS, brightness, and remaining SystemUI toggles still lack evidence for a targeted change.
- The log ZIP matched the handoff hash. The nested scans and TAR members were examined with the available contents. Four inner gzip members are truncated in the original capture. The archive includes two frames and no sample MP4, so video timing and quality still need direct measurement.

On the tester, confirm several normal boots with RescueParty enabled, SDHMS startup and thermal control, VINTF compatibility, and rear/front SDR recording and lens switching. Verify JPEG, portrait, stabilization, NFC reads, emergency alerts, fingerprint, telephony and Samsung Health before treating this as release-ready.
