# Updates over the air for DeathUI 9

On 28 December 2026 the maintainer asked for a way to send changes to phones without the 7 GB download. **Nothing of it
is built into the ROM yet, and no phone has tried it.** The first version of this page, from the same day, called
Android's own update impossible here and had a command for testers. Both were wrong, see
[below](#what-the-first-version-got-wrong).

**Result:** Android's own update works with DeathUI 9 on the
[virtual phone](TESTING-WITHOUT-A-PHONE.md#the-virtual-phone). A package of 22 MB turned BUILD 1 into BUILD 3 there, on
both models. Android installs it into the other slot while it runs, the next start takes that slot, and the old system
stays until the new one has started. Nobody opens the recovery or flashes anything. The package has to bring a repaired
start image, or the new slot does not start.

## What was tried

The ROM's own `update_engine` did the work, with SELinux enforcing, on the disk layout of the A55. The first tries used
a test update that changes 20 MB of `system`.

| Try | Result |
| --- | --- |
| Update without compression | Refused: `kInstallDeviceOpenError`. The engine falls back to an older kind of snapshots and does not get them open |
| Update for another system | Refused at the first block. The old slot stays active |
| Compressed update (`lz4`) | `kSuccess`. The other slot is active with 7 tries, the old one stays bootable |
| Partitions that the update does not name | The engine copied all of them to the other slot and compared them, with the bootloader, the modem, the kernel and the recovery |
| Start of the new slot with our OrangeFox or TWRP | **Fails**, see [the repair](#the-repair-that-the-package-brings) |
| The same with the repaired start image | Android starts, the engine merges the update in about 3 seconds, and the image has the expected hash |
| Back to the old slot after a failed start | The old system starts, and the engine drops the update |
| **BUILD 1 to BUILD 3** with the repair in the package, SM-A556B with OrangeFox and SM-A556E with TWRP | `kSuccess`, the new slot starts, and `system` is BUILD 3 byte for byte (`b374f0a7…`) |

The other slot needs no preparation. The engine copies the firmware by itself, which is also what
[copy-partitions](A55X-RECOVERY-BUILDS.md#the-other-slot) does. AOSP copies only the partitions that are listed in
`ro.vendor.build.ab_ota_partitions`. Samsung's engine takes every partition that exists as `_a` and `_b`, 21 here.

## The repair that the package brings

Until an update is merged, a small program of the start image serves the changed blocks: `snapuserd`. Two things go
wrong with it in the new slot:

1. OrangeFox and TWRP bring one of Android 12.1 as `first_stage_ramdisk/system/bin/snapuserd`. The start image takes a
   file that is already there, and this one does not know this kind of update. The kernel panics: `Could not connect to
   first-stage snapuserd`.
2. Without that file the phone uses its own, of Android 14. The `init` of Android 17 starts it again with the option
   `-noublk`, which it does not know. It ends, and the start hangs. So this happens with any recovery, also with the
   one of the firmware.

A newer `snapuserd` at that place in `init_boot` repairs both, because the files of `init_boot` win over the ones of
the recovery. `phone/start_image.py` makes that image from the stock one and the `snapuserd` of a LineageOS 24 build
for the A55, which is Android 17 too. It adds 3 MB to a package. Once a phone has it, packages can leave it out,
because the engine then copies it to the other slot like the rest.

Whoever has root in `init_boot` (Magisk, or KernelSU as a module) loses it with such a package, as with any other
system update. The kernels of the pack have root in `boot`, which the engine copies.

## How it could work

1. A page *Updates* in [Afterlife](AFTERLIFE.md) reads a list on the Internet and shows what is new.
2. It gives the address of the package to `update_engine`, which downloads and installs it while the phone is in use.
   The SELinux policy lets Settings talk to the engine, and lets the engine use the network.
3. The engine accepts only packages that are signed with a key in `/system/etc/security/otacerts.zip`. Today that file
   has only Samsung's certificate, so ours has to go into the image.
4. A restart takes the new slot. When Android has started there, the engine merges the update.

Limits:

- The first build with the page and the certificate still has to be installed by hand, with the zip of
  `pack/make_update.py`.
- A package fits one build, because the engine checks the installed blocks. Whoever changed `system` gets no update and
  needs the pack. `phone/update.py` turns a small update zip into such a package, one for each build and model.
- The changes need room in `super` until the merge: 75 MB for BUILD 1 to BUILD 3. A phone had 1.65 GB free there.

## What only a phone can show

- That the bootloader of the A55 starts the new slot, and goes back after failed starts. LineageOS installs and updates
  the A55 this way with the same slot service, so the first half is likely.
- What Odin and Download mode do while slot B is active.
- How the hardware services start from slot B. The virtual phone has none.

## Plan B: through the recovery

The small zip of `pack/make_update.py`, started from Android. It writes into the running slot, so there is no old
system to return to. A power cut is no disaster: the recovery and Download mode still work, and the same zip can run
again, because it also fits a phone where it stopped halfway.

- `/cache` is ext4 without encryption, 36 MB with 32 free. A zip of more than 30 MB does not fit.
- OrangeFox and TWRP ask for the PIN first when `/data` is encrypted. If that is skipped or fails, they do not run the
  request (read in both sources). Whether our recoveries can decrypt `/data` is unconfirmed.
- The request has to be in `/cache/recovery/openrecoveryscript` or in the partition `misc` (read in the sources, not
  tried).

## What the first version got wrong

- *SELinux keeps `update_engine` from writing `vendor_boot`, `dtbo`, `vbmeta` and the firmware.* That came from a text
  search in the policy files. The compiled policy allows it, and the engine did it.
- *The bootloader in the other slot may be old.* The engine copies the running one there.
- *The command for testers.* It put the request into `/cache/recovery/command`. TWRP and OrangeFox delete that file
  without reading it, so the phone only opens the recovery. It does no harm.

## What the maintainer has to decide

- Whether to build it, and whether a tester first tries the start from slot B.
- A key for the packages, made by the maintainer, its private part only in the secrets of GitHub Actions.
- Where the packages are kept. They hold changed blocks of Samsung's files, so beside the ROM and not in this
  repository.
