# Updates over the air for DeathUI 9

On 28 December 2026 the maintainer asked for a way to send changes to phones without the 7 GB download. **Nothing of it
is built into the ROM yet, and no phone has tried it.** The next step is [a file for one
tester](#the-file-for-one-tester). The first version of this page, from the same day, called Android's own update
impossible here and had a command for testers. Both were wrong, see [below](#what-the-first-version-got-wrong).

**Result:** Android's own update works with DeathUI 9 on the
[virtual phone](TESTING-WITHOUT-A-PHONE.md#the-virtual-phone). A package of 22 MB turned BUILD 1 into BUILD 3 there, on
both models. Android installs it into the other slot while it runs, the next start takes that slot, and the old system
stays until the new one has started. Nobody opens the recovery or flashes anything. The package has to bring a repaired
start image, or the new slot does not start.

Samsung updates the A55 itself in this way [since March 2024](https://www.gsmarena.com/samsung_galaxy_a55_march_2024_update_seamless_updates-news-62111.php).
So its bootloader starts the second slot in normal use, and most of what is needed is in the ROM already.

## What was tried

The ROM's own `update_engine` did the work, with SELinux enforcing, on the disk layout of the A55. The first tries used
a test update that changes 20 MB of `system`, the last ones [the file for a tester](#the-file-for-one-tester).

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
| The tester's file on BUILD 1 and 3 of the SM-A556B and on BUILD 1 and 2 of the SM-A556E. The first got the settings that a bootloader gives with the stock vbmeta, the second those with a disabled one | The same each time, and no file in `/data` changed |
| The same on phones where the recovery zip installed DeathUI, with the words of the message for the tester: the shell user, `su`, `/sdcard`. SM-A556B with KernelSU Next and SM-A556E with SukiSU | The same, also back to slot A without the button |
| The first start of slot B with Thanatos 1.2.1 | The same. The stock kernel has what it needs too (`CONFIG_DM_USER`, read in its configuration) |
| The script dies while the engine works | The engine goes on, and the next run of the script follows it to the end |
| A power cut while the engine works | Slot A starts. The next run of the script goes on where the engine stopped, and slot B starts with BUILD 3 |
| The slot button of OrangeFox and TWRP before slot B has started | Slot A is active again and starts, and Android drops the update. The button copies `optics` and `prism` back from slot B, which changes one byte in each, see below |
| The same button after slot B's bootloader has started, so with other marks in both slots | It also writes slot A's `fld` again, whole and compared. Then slot A starts, also in the code of the bootloader |
| Our own small update zip in OrangeFox after the update, from slot B | It finds the running slot and takes the update |
| copy-partitions first, as the release tells everybody, then the tester's file. SM-A556B with OrangeFox and SM-A556E with TWRP | The zip makes the firmware of both slots equal. The update and the start of slot B go as without it |
| copy-partitions between the update and the restart, SM-A556B | The zip copies `optics` and `prism` back, the rest is equal already. Slot B starts, and the update is finished |
| A start of slot B that breaks off, on a phone where `/data` reaches into the lent part of `super` | Slot A starts with all files, but `/data` is larger than its room, see below. The tester's file refuses such a phone |
| Phones that do not fit | The tester's file stops before it changes anything |
| The slot record of these updates in the code of the A55's own bootloader | It takes slot B, and goes back to slot A after 7 tries, see [below](#what-the-bootloader-does-with-slot-b) |
| The mark of the bootloader cannot be emptied after the installation | The tester's file takes the update back: slot A is active again, and the engine is idle |
| **Without root and over a network:** a program in the rights of Settings (`system_app`) gives the engine an address. The server answers like GitHub Releases, over https with a redirect | The engine follows the redirect and installs while it downloads. `/data` holds no copy of the package |
| Our own step after such an update, started by init | It empties the mark of the bootloader in the new slot, in the rights of the engine and with SELinux enforcing |
| **Two updates in a row,** from slot A to B and then from B to A. SM-A556B that got DeathUI by the zip, with OrangeFox, and SM-A556E that got it from a PC, with TWRP | Both slots start, both images have the expected hash, and the files in `/data` are whole. The second package brings no start image: the engine copies the repaired one |

The other slot needs no preparation. The engine copies the firmware by itself, which is also what
[copy-partitions](A55X-RECOVERY-BUILDS.md#the-other-slot) does. AOSP copies only the partitions that are listed in
`ro.vendor.build.ab_ota_partitions`. Samsung's engine takes every partition that exists as `_a` and `_b`, 21 here.
So copy-partitions is not needed for such an update, and it does no harm before or after it. In most of these tries
slot B held only made-up data before the update.

On the virtual phone the copies of `optics` and `prism` differ from the originals in one byte each. Android has these
two mounted, and the engine reads them with what the kernel has changed in memory only. Both slots mount either version.

## How the phone differs from the first virtual one

The first tests ran on a disk that was simpler than the phone's. Phone logs that were already here showed where, and the
virtual phone has these things now too:

- **Part of `super` belongs to `/data`.** The ROM lends its free end to the data partition, 2.8 GB on an SM-A556B, as
  the logical partition `dyndata`. The engine writes the same entries into the table of the other slot and puts the
  changed blocks into the gap behind `system`. All files stayed whole, also with 2.4 GB of them reaching into the
  borrowed part. On that phone nothing lies there: at every start `resize.f2fs` tries to make the file system larger
  and fails with `Failed to grow SSAs`. It fails on the virtual phone too.
- **How DeathUI was installed decides where there is room.** `fastboot` cuts `system` down to the size of the image, and
  the changed blocks go into the gap behind it. The zip leaves `system` as large as the firmware made it. Then the ROM
  lends less of `super` to `/data`, and the changed blocks go into the gigabyte that stays free, not into the lent
  part. The first virtual phones all looked like after `fastboot`.
- **`/data` can grow in slot B.** After the zip, `system` is smaller in slot B than in slot A, so the ROM lends 640 MB
  more to `/data` there. If `/data` already reaches into the lent part, the first start of slot B makes it that much
  larger. When that start broke off, slot A mounted it on its smaller device: `f2fs filesystem exceeds its device size`.
  All files were whole, but the ROM did not repair the size at the next starts, and new files could land behind the end.
  The tester's file refuses such a phone. An ordinary `/data` cannot grow there, because the ROM's tool fails as in the
  logs of the SM-A556B. *Format Data* in a recovery makes the ordinary kind, as large as its partition. The other kind
  may come from Android itself, when it has to format `/data` without a recovery. That was not tried.
- **Sizes.** The virtual phone has the sizes that an SM-A556B reported for the 21 pairs, `prism` with 800 MB among them.
  The names are the same as there. The list of an SM-A556E was not read.
- **The first stage of the bootloader is not in the partition table.** It has two disks of its own, `sdb` and `sdc`, and
  the vendor's start script gives them the names `fld_a` and `fld_b`. The engine copies them like the rest, with a mark
  that [switches the bootloader's own counter off](#what-the-bootloader-does-with-slot-b).
- **AVB.** With the vbmeta of the firmware the bootloader reads the signature block behind some partitions, and AOSP's
  code stops when such a block is missing, also on an unlocked phone. The logs name `dtbo`, `optics` and `prism` there
  and not `init_boot`. The repaired start image keeps its block all the same, as Magisk does.
- **The old slot after the merge.** The slot service marks it as not bootable, and the engine empties its `prism`, which
  holds the settings of the operators. Its other partitions share their blocks with the new slot. So after the merge
  the way back is an older package or the pack, not the other slot.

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
   The SELinux policy lets Settings talk to the engine, and lets the engine use the network. Nobody needs root.
3. The engine accepts only packages that are signed with a key in `/system/etc/security/otacerts.zip`. Today that file
   has only Samsung's certificate, so ours has to go into the image.
4. When the engine has chosen the new slot, it sets `ota.warm_reset`. On that, init starts `phone/after-update.sh`, which
   empties [the mark of the bootloader](#what-the-bootloader-does-with-slot-b). The page offers the restart only when
   the script says that this worked, and takes the update back if not.
5. A restart takes the new slot. When Android has started there, the engine merges the update.

Steps 2 to 5 were tried on the virtual phone, with a small program in place of the page and a certificate laid over the
one of the system. The page itself, its list and a way to announce an update do not exist yet.

GitHub Releases fit as the place for the packages. The release of Death's Kernel answers as the engine needs it: a
redirect, then the part of the file that was asked for (`302`, `206`, tried on 29 December 2026). The root certificates
in the ROM include the ones that GitHub uses.

Limits:

- The first build with the page and the certificate still has to be installed by hand, with the zip of
  `pack/make_update.py`.
- A package fits one build, because the engine checks the installed blocks. Whoever changed `system` gets no update and
  needs the pack. `phone/update.py` turns a small update zip into such a package, one for each build and model.
- The changes need room in `super` until the merge: 75 MB for BUILD 1 to BUILD 3. After `fastboot` 1.65 GB are free
  there, after the zip 1.08 GB. In `/metadata` the update took 40 KB, and that phone had 12 MB free.
- After the zip, a package for everybody has to keep `system` at its size, or the page has to refuse the phones whose
  `/data` could grow in slot B, as the tester's file does.
- Such an update makes `system` as large as the image, as `fastboot` does. So a later pack with a larger image does not
  fit in the recovery any more, see [the pack](DEATHUI9-PACK.md).

## What the bootloader does with slot B

On 29 December 2026 the maintainer sent the bootloader files of both firmwares, `A556BXXSABYI1` and `A556EXXSABYI4`.
The bootloader has three parts, and each slot has its own copy of them:

| Part | Partition | Readable | What it does when the next part fails |
| --- | --- | --- | --- |
| First stage | `fld`, two disks of its own | Yes | It takes `sld_a` or `sld_b`, whichever belongs to its own slot. It does not try the other one, and nothing counts |
| Second stage | `sld` | No, encrypted. Only its messages are readable | It has a counter with 7 tries of its own and a way back to the other slot, but only while the mark below is empty |
| Main part | `bootloader` | Yes | It counts the starts of Android |

The slot code of the main part is the same on both models. `phone/bootloader_slots.py` runs it on a computer, with the
slot record and the marks from the disks of the virtual phone. This is what it did there:

- **It accepts the update.** It finds the signal that Android left in the slot record, chooses the other slot and
  restarts the phone.
- **It comes back by itself.** When Android does not come up from slot B, it tries 7 times. The next start goes back to
  slot A and marks slot B as not bootable.
- **The way back by hand works.** With the record of a recovery's slot button it goes from slot B to slot A.

Only read, not run: the check for Download mode comes before all of that. And every start of the slot costs a try until
Android has marked it as good, a start of the recovery too.

**The mark.** Page 42 of `fld` has the settings of the second stage's counter: on, 7 tries. Page 43 has the mark that
this bootloader has started before. In the firmware file it is empty, and the main part sets it at its first start. All
logs of real phones show it set, and none has a message of the counter. The engine copies `fld` from slot A, mark
included, so in slot B that counter would stay off too. If the main part of slot B then did not come up, nothing here
suggests that the phone would come back by itself, and it would have no recovery and no Download mode either.

So the tester's file empties the mark of slot B after the installation, as in the firmware file. It checks first that
the two pages are what they should be, and afterwards that everything else in `fld` is the same as in slot A. The engine
leaves the partition read-only, so the file unlocks it for this one write. When something is not as expected, it takes
the update back. On the virtual phone, with the real `fld` of the SM-A556B in slot A, the first stage of slot B was
Samsung's file byte for byte afterwards.

That the second stage counts with an empty mark comes from its messages and from what the main part does with the mark.
Its code cannot be read, and no log of a real phone with an empty mark was here. The report of the tester has the lines
of the bootloader now, so it can show that.

What nothing covers is the first stage of slot B itself, and the second one until it counts. Both are copies of what
runs in slot A, and the engine reads them back and compares them before it changes the slot. If one of them did not
start, the phone would stay dark. The main part has a way out for that: when the phone was started over USB with
Samsung's own tool, it goes back to slot A. That tool is not public, as far as is known here.

A page for everybody has to empty the mark as well.

## The file for one tester

`phone/make_slot_test.py` makes one shell script for both models, 45 MB, with the update to BUILD 3 behind its last
line. It fits BUILD 1, 2 and 3. The tester needs root, because the ROM does not know our key yet, and runs the same
command twice with a restart in between:

```sh
adb shell "su -c 'sh /sdcard/Download/DeathUI-9-Slot-Test.sh'"
```

- **The first run** installs the update into slot B. It stops before it changes anything on another model, firmware or
  build, from slot B, with less than 40 % battery or 300 MB, when `/data` could grow in slot B, and when `init_boot` is
  not the one of the firmware, because root in there would be lost. It signs nothing on the phone: the packages are
  signed with a key that exists only while the file is made. The certificate of that key covers the one of the system
  until the installation ends.
  Afterwards it empties [the mark of the bootloader](#what-the-bootloader-does-with-slot-b) in slot B.
- **The second run** says which slot the phone took, compares the system with BUILD 3 and writes a report into the
  Download folder, with what the bootloader and the kernel said about the slots. Lines with settings of the bootloader
  stay out, because the serial number is one of them. When the phone went back to slot A, it also warns if `/data` is
  larger than its room.

`phone/slot-test-check.sh` runs that script on the virtual phone as a tester does. The file itself holds changed blocks
of Samsung's files: it goes to the tester and never into this repository or an artifact.

## What only a phone can show

- That slot B starts from its first stage on. Only the slot code of the bootloader's main part ran on a computer: the
  part before the first stage is inside the chip, and the second stage is encrypted.
- That the keys of `/data` still fit in slot B. The bootloader gives them the versions from vbmeta, which is the same in
  both slots.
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

- Whether to build the page, once a tester has started from slot B.
- A key for the packages, made by the maintainer, its private part only in the secrets of GitHub Actions.
- Where the packages are kept. They hold changed blocks of Samsung's files, so beside the ROM and not in this
  repository.
