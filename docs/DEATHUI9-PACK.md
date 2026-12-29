# DeathUI 9 pack

One zip for the SM-A556B and the SM-A556E, with the folders of the DeathUI 8 pack. A recovery can install it as it is, and on a PC it extracts to images for fastboot, files for Odin, kernels, the root app and modules. The [workflow](../.github/workflows/deathui9-pack.yml) builds it from [`pack/pack.json`](../pack/pack.json), which names every file and pins it by SHA-256. This page is about Beta 1, which only testers got. The [public release](AFTERLIFE.md#the-pack) is another zip. Its system image and its texts are its own, and all the rest is the same.

Both vendor images are the frozen ones of [`references/eb-beta1.json`](../references/eb-beta1.json), byte for byte. The system image is the frozen one with four small changes, and it has to match the pin in `pack.json` too. [The system image](#the-system-image) lists them.

**The installer and the recoveries in the pack have not been tried on a phone.** The results at the end say what was tested instead.

**One phone has run this system image.** A bug report of 23 December 2026 from an SM-A556B with Thanatos has its build number and its swap limit, and Android knows no updater any more. The phone had been running for 22 hours. The image went over the frozen one on 22 December, without a format. How it was written is not in the report.

## Contents

| Folder | What is in it |
| --- | --- |
| Fastboot Flashable Files | The system image, one vendor image for each model, and a flash script for Windows and one for Linux |
| Odin Flashable Files | OrangeFox and TWRP, one file each for both models, with the disabled vbmeta in the same tar |
| Optional Flashable Files | Thanatos 1.2.1 without root and with KernelSU Next and SUSFS, LineageOS's copy-partitions, and OrangeFox's own zip |
| Useful APKs | KernelSU Next v3.4.2 |
| Useful Modules | Vector (LSPosed) v2.2, Play Integrity Fork v19, ReZygisk v1.0.0, TrickyStore v1.4.1, VBMeta Fixer v1.2.0 |

`ReadME.txt`, `Changelog.txt`, the credits and the flash scripts come from [`pack/texts`](../pack/texts). `SHA256SUMS.txt` is written by the build.

Checked offline before they were pinned:

- The KernelSU Next app is signed with the certificate that the KSUN kernel accepts, and that certificate is the same as in the DeathUI 8 pack.
- Both Thanatos 1.2.1 kernels export the same 15,723 symbols with the same CRCs as 1.2. Against the stock modules of each model, 16,620 of 16,621 references match. The missing one belongs to the debug module `sec_debug_ssld_info`, as with 1.2.
- ReZygisk, TrickyStore and VBMeta Fixer are the same files as in the DeathUI 8 pack.

Nobody has tried the modules on DeathUI 9, so the pack makes no promise about Play Integrity.

On 24 December 2026 every file was still the newest release of its project, by the tags of the project and the update address inside each module.

Left out of the DeathUI 8 list:

- **LSPosed 2.2.3:** the original project went on after Vector had taken its place, and this release of 18 December 2026 is newer than Vector v2.2. It corrects a crash of its manager on One UI. But its versions 2.x are closed source, and [its notice](https://github.com/LSPosed/LSPosed/blob/docs/NOTICE) offers them for personal use, while Vector may be passed on under the GPL. A note in the folder of modules of the public release says where to get LSPosed.
- **Integrity Box:** its scripts fetch a keybox from a remote address, so what it installs cannot be pinned or checked.
- **SUSFS for KernelSU Next:** the app brings SUSFS 2.3.0 itself, as a kernel module that stays off until someone turns it on. With it on, a phone [crashed at three restarts in a row](A55X-RECOVERY-BUILDS.md#the-recovery-that-did-not-open).
- **Unlimited Photos Storage:** it makes the phone pass as a Pixel to get free storage.
- **Kernels with `-Permissive` in their name:** SELinux stays enforcing.

## The system image

[`pack/patch_system.py`](../pack/patch_system.py) makes it from a copy of the frozen image. Four blocks of 4 KiB change. The script writes nothing unless each piece has the hash that it expects.

| Change | Where |
| --- | --- |
| Online games work on mobile data | One byte in `/system/etc/bpf/tosMarker.bpf` |
| Apps are no longer closed while there is room in swap | Two lines in `/system/build.prop` |
| Build number | One line in `/system/build.prop` |
| No updater | A name and a date in the folder `/system/priv-app/FotaAgent` |

[Game data and memory limits](GAME-DATA-AND-MEMORY.md) has the causes and the tests of the first two.

**Build number.** The maintainer wants it to look like the one of DeathUI 8. Settings > About phone > Software information shows it:

| System | `ro.build.display.id` |
| --- | --- |
| DeathUI 8 Elite V7 | `DeathUI-ELITE [A55X] [S731BXXS5AZBB] [STABLE - BUILD 7]` |
| Frozen DeathUI 9 | `DeathUI 9 [A55X]` |
| DeathUI 9 of this pack | `DeathUI-REVIVED [A55X] [S741BXXS3AZK1] [BETA - BUILD 1]` |
| The public release of DeathUI 9 | `DeathUI-REVIVED [A55X] [S741BXXS3AZK1] [STABLE - BUILD 1]`, then `BUILD 2`, `BUILD 3` and `BUILD 4` |

The second bracket is the firmware that the ROM was ported from, not the firmware of the phone. A later version needs a new `BUILD_NUMBER` in the script. `ro.hdeath.rom.version` stays at 1.0.5.

**No updater.** The maintainer does not plan updates over the air and had [the updater of the frozen image](BETA1-RELEASE-DRAFT.md#ota-design-review-only) disabled on 22 December 2026. (On 28 December they asked for [updates](OTA.md) after all. Those use Android's own update engine, and Samsung's updater stays off.) `FotaAgent.apk` is called `FotaAgent.off` now, and Android passes over an app folder without an `.apk`. On the SM-A556B above the updater was gone after an install without a format. The rest was read in the code of the system image:

- A clean install logs "Missing base APK" for the folder and goes on. `/system/priv-app/SamsungCoreServices` is already a folder without an `.apk`, and phones run with it.
- After an install without a format, Android can take an app from the cache of its last start. It reads the folder again if the folder is newer than the cache, so the folder has the date 1 January 2035. If Android used the cache all the same, it would find no signature and drop the app. In both cases it deletes the data of the app.
- Settings hides Software update when the app is missing. About phone, Device care and the power menu look for the app before they use it.
- Four other apps name it. Three only have it in a list, and SmartTutor sends it a broadcast, which then reaches nobody. The permission that the updater shares with Settings and OmaCP is defined in `framework-res.apk` too.
- `platform.xml` gives nine apps a number for their data usage, and the updater is one of them. Four of the others are not in the frozen image either.

**Result.** The image has 6,429,159,424 bytes, like the frozen one, and the SHA-256 `0e0e57d0146e5a500def7d9f9c321623c3d2597d6e5be978de49e8976a84dfe8`. It mounts and passes `fsck.erofs`. All 7,537 entries keep their owner, mode, size, time and SELinux label, except for that name and that date. The kernel of Thanatos 1.2.1 (6.1.177, in QEMU) reads the changed files right: whole, mapped, and in 1,199 small reads with an emptied cache. It finds `FotaAgent.off` and no `FotaAgent.apk`. The hash holds for liblz4 1.9.4, the version of Ubuntu 24.04. Undoing the changes means flashing the frozen system again.

## The recovery installer

The pack is the flashable zip, and there is no second one inside. The recovery installs it whole, and a note in its root says so. [`pack/installer`](../pack/installer) is its `update-binary`, a static Go program. A shell script does not work here, because the `unzip` of both recoveries holds a whole file in memory and the system image is larger than that.

It writes `vendor` and `system` of the slot in use and nothing else: no firmware, boot or recovery image, no user data, no slot change. In this order it

1. refuses to run in Android, on another model, or with a firmware other than A556BXXSABYI1 or A556EXXSABYI4;
2. opens both partitions for itself. If the recovery mapped them read-only, it loads the same table again without that flag. It stops if a partition belongs to an unfinished update, is too small, or is in use, as in H-Death and AERA, which keep the vendor mounted for their decryption services;
3. compares `product`, `odm`, `vendor_dlkm` and `system_dlkm` with the stock hashes. A foreign `product` is the most probable reason why the first tester's SM-A556B did not start ([record](A556B-BOOT-ROOT-CAUSE.md));
4. reads both images in the zip and compares their hashes;
5. writes the vendor and then the system;
6. reads both back from the storage and compares the hashes.

Until step 5 a refusal leaves the phone as it was, and the message says so. If a write fails, the message says to flash the zip again before restarting.

**Updates.** The same program installs the small zips of [`pack/make_update.py`](../pack/make_update.py), which have only the blocks of the system image that changed since the last public build. It reads the whole partition as it will be, with the new blocks in it, and writes only if that gives the hash of the new image. So an update fits the build that it was made for, a phone where it stopped halfway, and one that already has it. Any other system is refused before the first write. It does not look at the stock partitions, which it leaves alone.

There is no `updater-script` in the zip. OrangeFox takes a zip with one for a ROM and does more to the phone after it.

copy-partitions stays a zip of its own. It is needed once per phone, and the DeathUI zip never touches firmware.

It does not resize partitions. Flashing with `fastboot` shrinks `system` and `vendor` to the size of the images, so a later DeathUI with larger images will not fit in the recovery any more. The installer then asks for the stock firmware, and `fastboot` can still flash it, because it resizes.

**Install Image is a trap.** In both recoveries its list has the whole `super` partition, but neither `system` nor `vendor`. The system image is smaller than `super`, so the recovery would write it over the table of all logical partitions, and only the stock firmware in Odin would bring them back. This comes from the source of both recoveries (`Setup_Super_Partition`), and the ReadME warns about it.

## The flash scripts

`Flash on Windows.bat` and `Flash on Linux.sh` need the phone in the recovery's fastboot mode. They pick the vendor by the phone's firmware, compare the size of `product` with the stock one, check both images, and then flash the vendor and the system. They stop at the first error and never format anything.

## Changing names or files

File names and pins are only in `pack/pack.json`, and the texts are in `pack/texts`. A name can have letters, digits, spaces and `._+()[]-`. The tests fail when the ReadME quotes a file that is not in the pack.

A push to `recovery/a55x-test` that touches the pack runs the tests with made-up images. To build the real pack, put `[pack]` in the commit message or start the workflow by hand.

## Test results

[Run 51050454865](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/51050454865) on 22 December 2026, commit 872e4b6. None of this was on a phone.

- **Install with made-up images,** the system larger than 4 GiB, in chroots of both recoveries on an arm64 machine. The recovery's own `unzip` took the installer out of the pack. The partitions were mapped as on the phone, read-only and in two pieces, with guard areas around them. Both models and both slots read back correctly, and neither the guard areas nor the vendor of the other slot changed. The installer also refused, without writing, another phone, another firmware, the product of the other model, partitions that are too small, an unfinished update and a vendor that a service keeps mounted.
- **Install of the real pack,** downloaded as a user gets it, over the stock `product`, ODM and DLKMs of the SM-A556B. It took 149 seconds in OrangeFox and 140 in TWRP on that machine, and `system` and `vendor` read back with the hashes of the images in the pack.
- **Flash scripts** against a stand-in for `fastboot`: the `.bat` in `cmd` on Windows, the `.sh` in bash on Ubuntu.

That run's pack is [`DeathUI-9-Revived-Beta-1.zip`](https://nightly.link/neguinmaisbrabo-design/deathui-v7-audits/actions/artifacts/17545186511.zip), 6,970,073,558 bytes, SHA-256 `048694ea59281044897f9da9751d0caacb5a8f3fbc793294791c5e3613e503fb`. GitHub keeps it until 22 March 2027. It was downloaded from that link and read to the end: all files match its `SHA256SUMS.txt`, and its system image differs from the frozen one in the four blocks above and nowhere else.

Packs of earlier runs have an older system image and must not be used any more.

Still open:

- The first install on a phone, from the recovery and with the scripts. Nobody said how the image came onto the SM-A556B above.
- The two recoveries in the pack. They share their source with an image that is installed on an SM-A556B. On 22 December 2026 that phone [crashed on the way to it](A55X-RECOVERY-BUILDS.md#the-recovery-that-did-not-open), most probably because of the SUSFS in KernelSU Next. Nobody has reported yet that it opens.
- The system image of the pack: a start after a clean install, and any start on an SM-A556E.
- The stock `product` of the SM-A556E. Its hash comes from an extracted BYI4 image and was never compared with a phone. If a phone with the full A556EXXSABYI4 has another one, the installer refuses it.
- The modules on DeathUI 9.
