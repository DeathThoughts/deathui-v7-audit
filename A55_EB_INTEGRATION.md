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

Official AOSP checkvintf was obtained and invoked in run 49459037822.
Both invocations lacked mapped product and APEX metadata; that run is
inconclusive, despite successful CI artifact upload. Follow-up run
49461119561 uses exact BYI1 product from the existing stock super release
and AOSP apexd_host for actual vendor APEX metadata. E remains blocked
on a verified matching product; BYI1 product is not an E substitute.
Kernel and runtime SKU inputs still require validation. No main merge.

A single physical vendor remains unvalidated; the shared source bundle
is not a substitute for a model-safe runtime implementation.
