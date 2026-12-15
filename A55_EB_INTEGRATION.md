# DeathUI 9 A55 E/B integration

Scope: common system and vendor compatibility, not boot or recovery.
Stock baselines: SM-A556E A556EXXSABYI4 and SM-A556B A556BXXSABYI1.
Retain each model's regional vendor, ODM and security configuration until
a physical shared vendor is demonstrably compatible.

## Verified inputs

- BYI1 super: three hash-pinned assets in the private integration repository
  release stock-a556b-byi1-super. No temporary firmware URL is required.
- BYI1 extraction run 49451896420 verified the stock vendor and ODM hashes,
  extracted system/product, and matched all six camera/SIOP/VNDK/SRIB inputs
  to BYI4. Artifact 16839597832 retained the actual six components; all six
  payload hashes were independently checked after artifact download.
- Stock system sizes: E 6937096192, B 7211151360 bytes.
- Actual BYI1 target test: run 49454107950 passed.
- Hima SGPU correction: E/B filesystem round-trip run 49439348809 passed.
- Shared source bundle: run 49446854028, artifact 16837450210, 538603872 bytes,
  SHA-256 e9bd3674917bfe213423b681d7a37939e54f0c8b3cca3f98538144f1210e39e5.
  Not flashable; reconstructs separate model layouts.
- Vendor VINTF inventory: run 49438000251, 53 identical declarations, 2 B-only,
  1 E-only; preserve model-specific security services.

## Next candidate

Existing DeathUI9 1.0.5, original repository DeathThoughts/deathui-v7-audit,
run 47657134926 artifact 15991655313. Original build log verifies image size
6403158016 and SHA-256
f35c48bde7b20bde8a80dff6a19476aeb87e2639458494fc6d6b3660adec0a64.
It is smaller than both stock system size references. Actual logical
partition allocation and runtime compatibility are not established by size.

The original repository's runner failed before any step. The equivalent fork
inspection succeeded in run 49454859750 (artifact 16839239620). The shared
system and both model-specific corrected vendors were built and validated
offline in run 49456191934.

| Image | Bytes | SHA-256 |
| --- | ---: | --- |
| Shared system | 6403158016 | f35c48bde7b20bde8a80dff6a19476aeb87e2639458494fc6d6b3660adec0a64 |
| B vendor | 608006144 | eb898202efde34e749914689ea614fa3f51d7c93277b353552c1385a220d618e |
| E vendor | 607727616 | e6b45278817f8ed541c729a6860ec87299da75237217bab0b16b2fe4f1708376 |

Fork artifacts 16841455980 and 16840606770 retain these images. Both vendor
filesystems passed readback and contain the verified SGPU correction. They
are offline candidates, not approved for flashing.

## Completed pre-build evidence (2026-12-15)

- E stock archive: run 49551594224 successfully extracted BYI4 system/product
  and matched the previously verified vendor and ODM hashes. E product SHA-256:
  4480acd92a0916a87bc9b498ccb21e9e81051aab9fd8a5ac30993e6629f6c0f5
  (pinned extracted digest, not independently OTA-verified).
- Both model controls: 3 diagnostic divergences; ROM: 10. Identical lists.
- Run 49558078172 verified a two-HAL matrix-only experiment on both snapshots.
  It removes Bluetooth Audio and SysInput declaration mismatches, leaving
  eight other divergences and nonzero checkvintf status. Not a runtime fix.
- Run 49558952731: 17 common SysInput transaction constants, no changed IDs.
  Bluetooth JNI is in stock com.android.btservices.apex and ROM
  com.android.bt.apex. The broad scan had 45 inspection errors.
- Run 49563815826 artifact 16894151264: actual component bundle,
  430 common SysInput methods, 423 normalized equal; two onTransact
  differences and five HIDL getHashChain differences. The extra ROM JNI
  dependency libScalable_Encoder.so is present in the ROM system, not proven
  missing at runtime. Five direct paths were unresolved in the scoped lookup,
  which excluded providers in other platform APEXes. Do not infer linker
  failure from this limitation.

## Frozen pre-build component

The only staged system replacement is the already-tested VINTF matrix from
artifact 16894151264, component-patch/compatibility_matrix.device.xml.
Original SHA-256:
2203bae22617bca212e9c715027d47e8d24c4df29d35224a22107ebf4156356d
Experimental SHA-256:
23072a8d74102cc340d1302165a4fc65d5b88cb83cf91814eb58465bcdf8e987

No functional Bluetooth or SysInput change has been demonstrated.
Do not replace signed APEXes, framework JARs, or trusted vendor services
based on static differences alone. Audio, GNSS and SNAP also fail the
reconstructed stock control; KHDM, blockchain, ICCC, KG and payment
remain untouched. VINTF remains nonzero; no release approval.

## Single runtime reproduction protocol

Use tools/validate-eb-runtime.sh from a trusted host with an authorized ADB
connection to a consenting tester's A556E or A556B. It is read-only, makes no
settings or partition changes, and does not clear logs. Capture an existing
ROM baseline while playing non-private audio through Bluetooth and testing
touch input. Review the local logs and redact personal information before
sharing. Record audible output and observed input failures separately.
The capture distinguishes missing service, native linker failure, routing
failure and Binder errors; absence of logged errors alone is not success.

Do not generate a new image in this preparation stage. The future build
requires a separate request, exact input checks, offline validation and
hardware tests. A single physical vendor remains unvalidated; retain
per-model vendor and ODM. No main merge.
