# DeathUI 9: Revived · Beta 1 working draft

**Internal review only. Publication blocked. No installation approval.** This draft describes the frozen test candidate. The maintainer chose the public name on 21 December 2026. Assign a public version only after a separately approved build and device review.

## Candidate changes

- Shared One UI 9 / Android 17 system based on DeathUI 1.0.5 with the existing Bluetooth audio and SysInput declaration experiment.
- Twenty-five camera and Gallery additions, including Night processing components, HDR library, pet detector and read-only configuration overlay. Recording property set to -1 for third-party recording trials.
- The E and B vendor images retain their earlier regional configuration and SGPU correction. No new boot, recovery, kernel, modem, security policy or trusted component changes.

| Device | Required baseline | Current scope |
|---|---|---|
| SM-A556E | A556EXXSABYI4 | Hima uses DeathUI 9 every day and reports that Night mode works. It was installed with the same steps as the working SM-A556B. Exact image pair and broader hardware coverage pending. |
| SM-A556B | A556BXXSABYI1, restored in full | **ON HOLD until the maintainer decides.** It [runs on one tester's phone](RUNTIME-TEST-MATRIX.md#a556b-working-installation), with all six logical partitions read back, after a full BYI1 restore. The reports from that phone say that Wi-Fi, calls, mobile data, the camera, Night mode and recorded video work. Bluetooth audio works with AAC and is [often silent with SSC](BETA1-STATUS.md#known-faults-of-the-frozen-system). On another tester's phone, whose product is unidentified, the boot failed after the Android logo. |
| SM-A5560 and all other variants | None | Unsupported. |

## Known issues and release blockers

The [A556B incident](RUNTIME-TEST-MATRIX.md#a556b-build-identity) blocks B distribution. The installed system and B vendor hashes match the frozen candidate. The tester forced a restart to enter recovery. The saved kernel buffer also records a separate automatic bootchecker restart. Investigate the DZI3 build override and identify product before attributing the original failure. The same pair runs on a second phone since 20 December, so the failure comes from something outside these two images.

Both offline E/B snapshots return INCOMPATIBLE with [eight unresolved contracts](EB-COMPATIBILITY-MATRIX.md). Hima's [A556E report](RUNTIME-TEST-MATRIX.md#per-model-observations) supersedes the earlier low-light crash for that trial. Repeated Night, dim Auto and Super Night remain separate checks. Prior builds also showed an early ch_zygote abort, paired but silent Bluetooth audio, intermittent data loss and unreliable 5 GHz hotspot operation. On the working SM-A556B mobile data is now reported without bugs. Its Bluetooth audio is [silent with SSC over the audio chip](BETA1-STATUS.md#known-faults-of-the-frozen-system). The other items, and all of them on the SM-A556E, remain open on the exact image pair. Camera mode availability and quality, Gallery edits, messaging video, AOD, thermals and idle pressure require the [device checklist](RUNTIME-TEST-MATRIX.md). No UHD60, 8K, Horizon Lock, payment or security-service support claim.

## Internal checksums

[Source revision](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/commit/ec0d526ee1892f099b53f2ec78ca54207ed04642) · [Frozen run](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/49648289587) · [Machine-readable reference](../references/eb-beta1.json)

| Object | Bytes | SHA-256 |
|---|---:|---|
| Actions ZIP 16932513620 | 7,644,913,352 | `a4ff99e2530e0dfabf6bd2ba665ea1efdda14068d155187b0abf1b452de4ccc5` |
| system-OFFLINE.img | 6,429,159,424 | `a77ef04ce0f0b490098b1e951a7f2ef2b8226df5db8f6ca95298dba7a9006081` |
| SM-A556E-vendor-OFFLINE.erofs | 607,727,616 | `e6b45278817f8ed541c729a6860ec87299da75237217bab0b16b2fe4f1708376` |
| SM-A556B-vendor-OFFLINE.erofs | 608,006,144 | `eb898202efde34e749914689ea614fa3f51d7c93277b353552c1385a220d618e` |

The ZIP hash comes from GitHub metadata. The image hashes come from the verified build report. The [full GitHub package inspection](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/49704031236) verified the archive and the three image files. Check actual downloaded bytes before distribution.

On 16 December 2026 the Nightly URL for this run and artifact returned a redirect followed by HTTP 206 on range GET requests. A header-only request had returned 404. The remote ZIP length, seven entries, six checksum records, companion file contents, manifest and all three EROFS headers matched the frozen reference. The separate validation ZIP downloaded through the same route matched its SHA-256. This was a partial check of the large download. A complete download from each intended distribution endpoint still needs independent verification.

Withhold installation instructions until the maintainer approves a model-specific rollback plan, verified backup and restoration, exact logical partition capacity, trusted compatible recovery and a known-good signed restoration source. Stop on any identity or integrity discrepancy. Keep the last authorized working system available. Respect device rollback protections.

## Distribution plan

The frozen artifact expires **2027-03-15 21:10:48 UTC**. Nightly links depend on upstream retention. No durable mirror, redistribution authorization or independently verified download pair is recorded here. Resolve those items before publication.

[GitHub Releases](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases) requires each asset to be below 2 GiB. Prefer approved immutable storage for a single complete archive and an independent fallback. If split distribution is authorized for these exact bytes, a possible layout is three 2,000,000,000-byte parts and one 1,644,913,352-byte part. Use versioned names with numbered suffixes, signed ordered lengths and SHA-256 per part. Verify reassembled bytes against the ZIP digest above. The parts have not been created. Verify full downloads from both endpoints, including redirects and expiry, before Gate C. Assign a new identifier and checksums for every new package.

## OTA design review only

The integration project's `docs/OTA-INTEGRATION.md` and updater sources describe release selection, ZIP digest checks and recovery staging. The older 1.0.5 workflow also emitted a separately labeled unsigned OTA. None demonstrates an authorized, atomic E/B update path. Do not publish an update for this candidate.

**The frozen system has an active updater. The system of the [pack](DEATHUI9-PACK.md#the-system-image) has none,** because the maintainer does not plan updates over the air. `/system/priv-app/FotaAgent` 1.4 replaces Samsung's app behind Settings > Software update. It starts with the phone and asks the server in `ro.hdeath.ota.url` every six hours for releases of the device `a55x`, a name that both models share. On 22 December 2026 the server answered with an empty list for the ROM and the recovery in all three channels. The app downloads nothing on its own. For phones with the frozen image:

- A release in the `stable` channel, which the app uses until the user picks another one, notifies both models if its version is above 1.0.5.
- The integration project's patch installer compares the hash of the installed system before it changes anything, so a patch made for another image stops there. Other packages have only the checks of their own installer.
- Both systems have the version 1.0.5 in `ro.hdeath.rom.version`. The build number and the hash tell them apart.

1. Bind authenticated metadata to the physical model, firmware, region policy, layout digest and measured partition sizes, immutable release ID, display version, monotonic sequence, rollback index and channel. Treat stable and experimental trust and eligibility independently.
2. Require a trusted metadata signature, signed payload, pinned source and target hashes for each affected or preserved partition, package size and digest. Resolve trust from the device's authorized trust root. Reject unexpected fields, unknown models, altered layout, wrong channel, stale versions or a lower rollback index.
3. This draft permits only a system delta over an exact source. Preserve the verified regional vendor, ODM, vendor_boot and DLKM identities. Abort if atomic staging, verified readback, sufficient capacity, power-loss recovery and a known-good return path cannot be demonstrated. Keep the previous authorized state until successful health confirmation. A failed update must never lower the rollback floor.
4. Require maintainer review for recovery from repeated failures and a separately authorized forward update for downgrade requests that conflict with rollback protection. No live metadata, endpoints, keys or installation steps are provided.

[Offline contract examples](../tests/test_eb_ota_contract.py) use synthetic hashes and simulated trusted outcomes. They exercise rejection behavior only. Even a consistent fixture is undeployable. They perform no signature verification, device access or recovery operation.
