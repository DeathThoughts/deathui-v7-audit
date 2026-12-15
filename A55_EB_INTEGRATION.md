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

Read-only inspection workflow created in the original repository's isolated
audit/v7-eb-system-layout branch, commit 84919ad8010a6f4142771d389b3ec27893af389a.
This uses the same-repository artifact, avoiding cross-private-repo token
access. The inspection does not modify or publish the image. Next gate is
review of actual framework declarations against each stock vendor and physical
tests. Do not claim VINTF compatibility until checked. No main merge.

A single physical vendor remains unvalidated; the shared source bundle
is not a substitute for a model-safe runtime implementation.
