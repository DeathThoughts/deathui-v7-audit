# DeathUI 9 1.0.5 E/B VINTF preflight

This is the initial preflight. See the [later E/B review](docs/EB-COMPATIBILITY-MATRIX.md)
for the verified E extraction, two stock controls and eight remaining findings.

Original source reports include fork run 49454859750 artifact 16839239620
(system XML), integration run 49438000251 artifact 16831657796
(vendor/ODM XML canonical inventory). Candidate images: fork run 49456191934.
Comparison executed against the downloaded reports, not a synthetic fixture.

## Results

Both stock vendor manifests target FCM 8. The inspected system contains FCM 8
and device-specific framework matrices. Across all extracted framework
matrices there are 179 distinct HAL package names.

| Check | B | E |
| --- | ---: | ---: |
| Distinct device manifest HAL names (including overrides) | 88 | 87 |
| Device manifest names absent from all extracted framework matrices | 4 | 4 |
| Vendor matrix names absent from extracted framework manifests | 5 | 5 |

Two of the four forward findings have override=true and no declared instance
(android.hardware.radio.deprecated and vendor.samsung_slsi.hardware.radio).
They are exclusions, not evidence of a missing running service. The remaining
two are vendor.samsung.hardware.bluetooth.audio (AIDL 2) and
vendor.samsung.hardware.tlc.kg (AIDL 2). Retain stock security services and
their checks. No substitutions or bypasses are proposed.

The five reverse findings are all marked optional=true in the stock vendor
matrix: android.frameworks.displayservice, android.frameworks.schedulerservice,
android.hardware.gnss, android.hardware.media.omx and
vendor.samsung.frameworks.security.ucm.crypto.

Both models show the same name-level findings. This is not a checkvintf
verdict; version ranges, instance matching, override ordering, APEX manifests,
SKU selection, product data and kernel constraints require the actual AOSP tool.
No XML or image has been modified. Do not flash on the strength of this report.

## Candidate artifact retention

Shared system: 16841455980 (exact 1.0.5, SHA-256 f35c48bde7b20bde8a80dff6a19476aeb87e2639458494fc6d6b3660adec0a64).
Separate corrected vendor candidates: 16840606770. Both are offline only.
No additional stock firmware download is needed for this diagnostic.

Full gate remains pending: use a provenance-verified recent AOSP host
checkvintf from otatools, with complete actual partition/APEX inputs and
verified model properties. Do not mark an incomplete invocation compatible.

## Official checker result — 2026-12-15

Fork run 49461119561 completed successfully as a diagnostic job; the
actual AOSP checkvintf returned INCOMPATIBLE for SM-A556B.
Artifact 16843022672 contains the complete diagnostic. The exact verified
BYI1 product and ODM and genuine vendor APEX metadata were supplied.
The checker successfully parsed device/framework manifests and matrices.
The following ten actual instances are absent from the applicable framework
compatibility matrices:

- vendor.samsung.hardware.audio@1.0::ISehDevicesFactory/default
- vendor.samsung.hardware.bluetooth.audio.ISehBluetoothAudioProviderFactory/default (@2)
- vendor.samsung.hardware.gnss.ISehGnss/default (@3)
- vendor.samsung.hardware.khdm.ISehKhdm/default (@1)
- vendor.samsung.hardware.snap.ISehSnap/default (@2)
- vendor.samsung.hardware.sysinput.ISehSysInputDev/default (@2)
- vendor.samsung.hardware.tlc.blockchain@1.0::ISehBlockchain/default
- vendor.samsung.hardware.tlc.iccc@1.0::ISehIccc/default
- vendor.samsung.hardware.tlc.kg.ISehKg/default (@2)
- vendor.samsung.hardware.tlc.payment@1.0::ISehTlcPayment/default

The missing declarations are not proof that clients can communicate with
these services. Do not weaken requirements, omit HAL declarations, replace
trusted firmware, or bypass security services. The next reference comparison
is workflow audit-byi1-framework-contracts.yml, commit
22a3b64ca4dfe63fa93c0aaf8215614faa5801a4. It compares the pinned stock
BYI1 system and product matrices against the actual inspected donor XML.
A556E remains blocked on verified stock product; runtime SKU and kernel
constraints are also not established. No flash approval.
