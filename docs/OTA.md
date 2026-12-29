# Updates over the air for DeathUI 9

On 28 December 2026 the maintainer asked for a way to send changes to phones without the 7 GB download, and on 29
December for a page in the style of One UI with the look of DeathUI, where people choose between stable and
experimental builds. **BUILD 4 has that page.** It is not published: no phone has tried it, the packages have no key and
no home yet, see [what is still missing](#what-is-still-missing).

An update is the ordinary kind of Android, the same that Samsung uses for the A55
[since March 2024](https://www.gsmarena.com/samsung_galaxy_a55_march_2024_update_seamless_updates-news-62111.php). The
update engine of the ROM installs it into the other slot while the phone is in use, the next start takes that slot, and
the old system stays until the new one has started. Nobody needs root, opens the recovery or flashes anything. A package
holds only what differs: 22 MB from BUILD 1 to BUILD 3, 3 MB for a change of a few lines.

## The page

*Settings > Software update* is back, in Samsung's own place and with Samsung's own name, and opens it. So do the page of
[Afterlife](AFTERLIFE.md) and the search of Settings. Only the owner of the phone has it.

| The card shows | When |
| --- | --- |
| BUILD 5 is here | There is a newer build and a package for this phone. The button installs it |
| BUILD 5 is here, get the zip | There is a newer build, but no package from the running one |
| Go back to BUILD 4 | The person changed to a channel with an older build, and there is a package for the way back |
| Installing BUILD 5 | The halo around the ghost is the progress. The person may leave the page, a notification goes on |
| Restart to finish | It is installed. The other slot starts next, or the person takes the update back |
| BUILD 5 didn't start | The phone came back to the old slot by itself |
| You're up to date | The build of the channel is the running one, or an older one without a way back |
| That didn't work | With the reason in plain words |

Before it installs, the page wants 40 % battery (20 % while charging), asks before it uses mobile data, and lets
[the ROM's own step](#what-the-rom-does-itself) look at the phone. Once a day a job reads the list and tells about a new
build once. The switch for that is on the page.

The code is in `afterlife/java/settings/com/deathui/afterlife/settings/`: `Updates` (what is going on), `UpdateList` (the
list), `UpdatesFragment`, `UpdateCard` and `Ghost` (what one sees), `UpdateText` (all words), `UpdateJob` and
`UpdateNews` (the background). Android needs a service in the app's manifest for background work, and Samsung's manifest
stays as it is. So the job runs in one that is there already and does nothing on an A55, the one of the button for
satellites (`UpdateHook`).

## Channels and builds

There are two channels, **Stable** and **Experimental**. A phone begins on the channel of its own build, and the page
changes it. Both channels share one count: a build number stands for one image only. When an experimental build turns out
well, it becomes the next stable one under a new number. Phones on the experimental channel look at both lists and take
the newer build, so a stable build needs no second entry.

Each channel is one text file, `stable.txt` or `experimental.txt`, which a person can read and write:

```
deathui-updates 1
build 5
page https://github.com/…/releases/tag/build-5
note en Bluetooth headphones connect faster after a restart
note pt Fones Bluetooth conectam mais rápido depois de reiniciar
package from=4 model=SM-A556B firmware=A556BXXSABYI1 size=23068672 url=https://…/DeathUI-9-BUILD-4-to-5-SM-A556B.bin FILE_HASH=… FILE_SIZE=… METADATA_HASH=… METADATA_SIZE=…
```

- The first line says which kind of list it is. The page leaves out lines that it does not know and refuses a list
  without a build or with an address that is not `https`.
- `note` is one thing that is new, in one language. Phones in another language get the English ones.
- `package` is for one build, one model and one firmware, because it brings a start image.

The list is not signed and needs no trust: the texts are only shown, and the engine takes no package without our
signature and none that was made for another system. The page reads the lists from the address in `Updates.java`. Root can
set `persist.sys.afterlife.server` to another one, for a test or a mirror.

## A new build, from here to the phones

1. Give the image its number, its channel and a higher `REVIVED` in `afterlife/graft.py`, and build it. Its size must
   not change: the ROM lends the room behind `system` to `/data`.
2. Make the packages and the list, from every build that phones may have:

   ```sh
   python3 pack/make_channel.py --new BUILD-5.img --old BUILD-4.img \
       --start-image SM-A556B=init_boot-b.img SM-A556E=init_boot-e.img \
       --key key.pem --certificate afterlife/updates.x509.pem --notes notes.txt \
       --page https://github.com/…/releases/tag/build-5 --packages https://github.com/…/releases/download/build-5 \
       --output build-5
   ```

   The start images come from `phone/start_image.py`. The program reads build, channel and date from the images and stops
   when phones would refuse the result, for example with another key or an image of another size.
3. Try it on the [virtual phone](TESTING-WITHOUT-A-PHONE.md#the-page-for-updates), with a throwaway key.
4. Put the packages into a release and the list into the main branch of the place that `Updates.java` names. Phones find
   it within a day.

Whoever changed `system`, or has a build without the page, needs the zip of `pack/make_update.py` or the pack. BUILD 4
itself still has to be installed by hand.

## What the ROM does itself

`afterlife/update.sh` is in the image as `/system/bin/afterlife-update`. Init starts it (`afterlife/update.rc`), and it has
the label of the update engine's program, so it runs in the engine's rights and the SELinux policy stays as it is.

- **Before an update** the page asks it whether the phone fits. It says no when the first start of the other slot could
  [make `/data` larger](#how-the-phone-differs-from-the-first-virtual-one), and when the first stage of the bootloader
  does not look as we know it. When `init_boot` is not one that we know, there is probably root in it, and the page
  explains how to keep it: *Install to Inactive Slot* in the root app, before the restart.
- **After an update** it empties [the mark of the bootloader](#what-the-bootloader-does-with-slot-b) in the other slot. The
  page offers the restart only when that worked, and takes the update back if not.

## What was tried

The ROM's own `update_engine` did the work, with SELinux enforcing, on the disk layout of the A55. The first tries used
a test update that changes 20 MB of `system`, the last ones [the file for a tester](#the-file-for-one-tester).

| Try | Result |
| --- | --- |
| Update without compression | Refused: `kInstallDeviceOpenError`. The engine falls back to an older kind of snapshots and does not get them open |
| Update for another system | Refused at the first block. The old slot stays active |
| A package with another key | Refused after 3 seconds, before anything is written: `kDownloadMetadataSignatureMismatch` |
| A certificate made with [the command for the maintainer](#what-is-still-missing), valid until 2056 | The engine takes packages of its key |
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
| GitHub's own certificates. Read, not tried: the virtual phone has no way to the internet | The engine trusts all 145 roots in `/system/etc/security/cacerts`. The one of `raw.githubusercontent.com` (ISRG Root X1) is among them, and those of Sectigo and DigiCert, which GitHub has used as well. Settings has the same list |
| Our own step after such an update, started by init | It empties the mark of the bootloader in the new slot, in the rights of the engine and with SELinux enforcing |
| **The page of BUILD 4,** used by its buttons in the rights of Settings, see [the guide](TESTING-WITHOUT-A-PHONE.md#the-page-for-updates) | The image of BUILD 4 as it is, with nothing laid over it. SM-A556B that got DeathUI from a PC, with OrangeFox, and SM-A556E that got it by the zip, with TWRP: *Experimental*, *Download and install*, start of slot B with BUILD 5, *Stable*, *Go back to BUILD 4*, start of slot A. `system` has the expected hash after each start, and the mark in the new slot is empty after each installation |
| The same installation and start of slot B again, SM-A556B, with every denial of SELinux in the log | Nothing that the page, the engine or our step needs is refused. The step asked for all mounted file systems then, and was refused the ones that are none of its business. It asks for `/data` alone now |
| That changed step, started by init, on an ordinary phone and on one whose `/data` could grow | `ok` and `data`, and nothing is refused |
| *Stop* while the engine works | The old build stays, and the offer is there again. The next try goes on where the engine stopped |
| The page is closed while the engine works | The engine goes on. The page finds its place again when it opens, and a notification shows each percent until then |
| *Don't install this update* before the restart | The running slot is active again |
| The new build does not start | The bootloader's code goes back after 7 tries. The page says *BUILD 4 didn't start* there, and the next try works |
| Something else in `init_boot` | The step of the ROM answers `root`, and the page asks before it installs. The dialog itself needs a window, so it was not seen |
| A `/data` that could grow | The step answers `data`, and the page leads to the zip |
| The daily look | A notification for a new build, once. Another one says that the new build runs, after its first start |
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
- That Android runs the daily look and the notifications. Their code ran here, but without Android's job service.

## Limits

- BUILD 4, the first build with the page and the certificate, has to be installed by hand, with the small zip of
  `pack/make_update.py`.
- A package fits one build, because the engine checks the installed blocks. Whoever changed `system` gets no small update:
  the page says so and leads to the zip.
- The changes need room in `super` until the merge: 75 MB for BUILD 1 to BUILD 3. After `fastboot` 1.65 GB are free
  there, after the zip 1.08 GB. In `/metadata` the update took 40 KB, and that phone had 12 MB free.
- Such an update makes `system` as large as the image, as `fastboot` does. So a later pack with a larger image does not
  fit in the recovery any more, see [the pack](DEATHUI9-PACK.md).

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

## What is still missing

- **A phone that has started from slot B.** Nothing goes to people before that. [The file for one
  tester](#the-file-for-one-tester) shows it.
- **The key.** The maintainer makes it on their own computer and keeps a copy: phones with BUILD 4 take packages of this
  key only, so without it nobody could update them over the air any more. The certificate goes into this repository as
  `afterlife/updates.x509.pem`, the key into the secrets of GitHub Actions and nowhere else.

  ```sh
  openssl req -x509 -newkey rsa:2048 -sha256 -nodes -days 10950 -subj "/CN=DeathUI updates" \
      -keyout deathui-updates.key.pem -out deathui-updates.x509.pem
  ```

  In Git Bash on Windows `MSYS_NO_PATHCONV=1` goes in front of it.
- **The place.** The packages hold changed blocks of Samsung's files, so they belong beside the ROM and not in this
  repository. A public repository of its own fits: releases for the packages, and the two lists in its main branch.
  `Updates.java` names `DeathThoughts/DeathUI-Updates`, which does not exist yet.
- **BUILD 4 with that certificate.** The one that was tried here had a throwaway key, and the step from before its last change.
  So the final image goes from BUILD 4 to a made-up one and back once more, on both models.
