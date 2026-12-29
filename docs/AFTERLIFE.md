# Afterlife — the toggles page of DeathUI 9 Revived

Afterlife is a page inside **Settings**, below *Advanced features* (and in the Settings search),
that turns on things Samsung ships but hides. It is in the public release, **DeathUI 9: Revived**, and
was in the two Experimental builds before it. **Beta 1 has none of it**. Every switch is **off out of
the box**, and as long as all are off the system answers like Beta 1, but
[without Knox Guard](#no-knox-guard). Only the phone's owner sees the page, because a switch counts
for the whole phone and not for one user.

The public release runs on [both models](#on-a-phone), as the maintainer reported on 26 December 2026. That is
BUILD 1. **BUILD 2 is [built as a pack](#the-pack)** since 27 December 2026. It repairs [Bluetooth headphones](#bluetooth-headphones) and [USB devices](#usb-devices-otg), it
[describes the A55 to the system](#what-the-system-knows-about-the-phone), and it brings the A55's
[Wi-Fi settings](#wi-fi-settings), [flip covers](#flip-covers) and [files over Bluetooth](#files-over-bluetooth) back. **BUILD 3** is a
[small update zip](#the-pack) since 28 December 2026. It repairs [the ring around the front camera](#the-ring-around-the-front-camera) too,
and Bluetooth headphones need no switch any more. **BUILD 4** brings [updates over the air](OTA.md) with a page of their own,
*Software update*. It was made on 29 December 2026 and is not released: it waits for the maintainer's key and for a phone that has
started from its second slot. No phone has run any of the three yet, or shown any of this. Of the switches
only *Network speed* has been seen working: the rest of this file was read from the image or built and checked on a
computer. Until a tester reports what a switch did, treat it as *compiled and checked offline, not tested on a phone*.

## On a phone

| Date | Phone | Build | Result |
|---|---|---|---|
| 24 December 2026 | SM-A556E, as the maintainer confirmed | Experimental 2: `service check knoxguard_service` says *not found*, and Beta 1 still has that service | Android starts. `odsign.verification.success` is `1`, so it accepted what it had compiled by itself. The tester adds: "so far everything is working". |
| 24 December 2026 | Not named. The SM-A556E above is the only phone known to run this version. | Experimental 2: the page shows `[EXPERIMENTAL - BUILD 2]` | A screen recording of 25 seconds. The row in Settings, the banner and five of the six categories open without an error (*Display & look* is not in it). Seven switches are on: Screenshot protected windows, Silent screenshots, Boot sound, High FPS in games, Battery health, Network speed and Knox pass. **Network speed works:** the status bar shows a speed, and it changes. What the other six do cannot be seen. |
| 26 December 2026 | SM-A556E and SM-A556B | The public release, BUILD 1 | The maintainer: everything works on both, except that Bluetooth headphones need *Disable Bluetooth A2DP hardware offload* in Developer options. [Why](#bluetooth-headphones) |
| 26 December 2026 | Not named | Not named | Two logs: the kernel blocks a USB device that is plugged in, and Android notes `USB HOST is BLOCKED by UNKNOWN`. [Why](#usb-devices-otg) |
| 26 December 2026 | Not named | Not named | A tester's screenshot: the ring in which One UI shows the face stays black while a face is registered, at 0%. The cause is [not known](RUNTIME-TEST-MATRIX.md#registering-a-face-stays-black) |
| 28 December 2026 | Not named | Not named | A tester's photo: the black area around the front camera is larger than the hole and cut off at its bottom. [Why](#the-ring-around-the-front-camera) |

Not reported in any of them: what the other switches do, how long a start takes, how the pack was installed, and the
recovery and kernel in use.

## Where the code lives

- `afterlife/` — the page, the hooks and the build tools. Our code is Java in dexes of its own;
  no Samsung code is in the repository. A change to a Samsung class is a rule by class/method
  name (`afterlife/hooks.txt`, `afterlife/apphooks.txt`), applied at build time.
- `afterlife/toggles.json` — the one table of switches: key, category, which file carries it, and
  the lightest restart it needs. The tests hold the page, the hooks and the guard to this table.
- `afterlife/update.sh` and `update.rc` — what the ROM itself does for [an update over the air](OTA.md#what-the-rom-does-itself).
- `pack/afterlife.json` — the public release, the edition of the pack with Afterlife (same recoveries, kernels,
  modules and installer as Beta 1, with texts of its own in `pack/texts/afterlife`).

A hook has to be in the jar that can see what it uses. Android loads `framework.jar` and
`knoxsdk.jar` first, with a loader that sees nothing of `services.jar`. So the hooks of these two
jars are in `framework.jar`, and those of `services.jar` are in `services.jar`. The first
Experimental image had all of them in `framework.jar`: its boot guard would have crashed Android at
every start. `build.py` and `check_art.py` both refuse that now.

## The switches

Each category opens its own screen, with the switches in titled cards like One UI.

| Category | Switch | What it does | Restart |
|---|---|---|---|
| Apps | downgrade | put an older version over an app and keep its data | none |
| Apps | oldapps | install apps built for an older Android | none |
| Apps | asks | turn off ASKS, Samsung's list of unknown sources | none |
| Apps | dual | Dual Messenger for every app that you installed; the clones stay when it goes off | none |
| Apps | users | allow more than one user | phone |
| Privacy | screenshots | take screenshots of protected screens | none |
| Privacy | quietshots | don't tell apps about a screenshot or a recording | none |
| Privacy | hideids | show IMEI and serial number as asterisks in Settings | none |
| Calls & sound | callrec | show the record button in calls | the phone app and the three that belong to it |
| Calls & sound | callerid | name unknown callers | phone |
| Calls & sound | appsound | *Separate app sound* for up to 20 apps instead of 5 | none |
| Calls & sound | bootsound | play a sound when the phone starts | none |
| Display | hz120 | hold 120 Hz | none |
| Display | outdoor | Outdoor mode, which ends by itself | none |
| Display | glass | the wallpaper behind the Settings screens | none |
| Display | noblur | less blur behind panels; a rest of it only changes when the phone restarts | System UI + home |
| Display | launcher | a lighter home-screen animation, with slightly smaller icons | home |
| Display | fonts | fonts that did not come from the Galaxy Store | none |
| Games, battery, net | games | some games see another phone model, which they allow more FPS | none (open the game again) |
| Games, battery, net | battery | battery health and charge cycles | none |
| Games, battery, net | netspeed | the network speed in the status bar | none |
| Integrity & Knox | knox | pass the system's Knox integrity checks | phone |

**Greyed out — "Not in this build":** `hideapps`, `keybox`, `pifauto` and `hidedev`. They would hide
apps or developer options from other apps, or change what Play Integrity sees. That is detection
evasion, so the code behind them is not built; the row is on the page but cannot be turned on.
**Play Integrity Fix was dropped entirely** at the owner's request ("Tira so o pif", 23 Dec 2026), and
`pifapps` and `pifupdate`, which only served it, are in the table but not on the page. `knox` is on
the page and compiled, and nobody has reported a result of it.

## No Knox Guard

Knox Guard is Samsung's remote lock for phones that are paid in instalments. It is out since Experimental 2, and there is no
switch for it. The maintainer asked for this on 23 December 2026.

- **Why.** Every start waited 75 seconds for a part that the A55 does not have, and the app of Knox Guard never ran here
  ([record](BETA1-STATUS.md)). It only cost time.
- **The service** does not start. `SystemServer.startOtherServices` asks one thing before it: whether this is Samsung's factory
  build, which has no Knox Guard. In that one place `KnoxGuardHook` answers yes. The real answer stays the same everywhere else.
- **Its two apps** are not in the image, `KnoxGuard` and `SIAAgent`. Samsung's own code lists the two together. The second one
  watches over the first, and only on a phone that counts as financed.
- **What asks for it.** Apps and the system go through `KnoxGuardManager`. Each of its 60 methods that use the service has an answer
  for when there is none: USB debugging, VPNs and work profiles stay allowed, and the phone is not a financed one. Besides
  `framework.jar`, `services.jar` and the two apps themselves, no code in the image names `SIAAgent`.
- **What stays.** The bootloader and the TEE are not touched. Samsung's Settings does not let a phone that Knox Guard holds turn
  on OEM unlocking, and without that this ROM cannot be installed.
- **The risk.** Something could turn out to need that time. [Both models](#on-a-phone) run without the pause, and nothing
  broken has been reported. If a phone starts with Experimental 1 and not with a later build, this is why.

## Bluetooth headphones

They stay silent on both models when the phone's audio chip encodes the sound for them, as it does for SBC, aptX and SSC.
With *Disable Bluetooth A2DP hardware offload* in Developer options the processor encodes, and the sound is there. The
[measurements](RUNTIME-TEST-MATRIX.md#ssc-over-the-audio-chip-is-silent) are from an SM-A556B, and the maintainer reports the
same for the SM-A556E.

**Why.** When headphones connect, Android's audio policy library, which belongs to the system, tells the audio driver of the
vendor the type of the device and the format that the chip has to encode. One UI for the A55 writes
`connect=128;format=2097152`. The donor's library sends the same two numbers as `l_device_connect` and `l_a2dp_format`. The
driver of the A55 looks for its own names, finds neither, and never opens the path from the chip to the headphones. It is the
same file in the vendors of both models.

**The repair** has no switch (`afterlife/bt_audio.py`). 52 bytes of `libaudiopolicymanagerdefault.so` change. When headphones
connect, the format goes out under the name `l_deathui=1;connect=128;format`. The library does not look into a name, so the driver
finds both of its own next to the new ones. Every other message is the same as before.

BUILD 2 was careful: it had the repair, but let the processor encode as the default. The maintainer does not want that in a ROM that
calls itself stable (28 December 2026), so BUILD 3 leaves the choice to the Bluetooth app again, as on the stock system. The switch in
Developer options still works. The phone keeps it for whoever turned it on, and has to forget it before the chip gets anything to do.

- **Samsung does the same.** On 28 December 2026 every function of our system was compared with the A55's own One UI 9 (EZJ1, a
  reference only), in [run 52359627013](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/52359627013). The
  policy library of the A55 builds this message from `connect`, `disconnect` and `format`, the old names.
- **The rest of the way is the same as there.** The class of the Bluetooth app that chooses between the chip and the processor
  (`A2dpServiceHelper`) has no difference. One method next to it, `setActiveDevice`, has a small one that the comparison does not name. It
  only reads the choice. The function that tells the radio to begin has another, a debug log for the radio of another maker, and it does
  nothing while the phone's debug level is low, as it is on the SM-A556B. The library between the Bluetooth app and the driver is the same file,
  and the driver reads the codec from it with the same code.
- **Tried on a computer, not on a phone.** The functions of the library and of the A55's driver ran in an emulator. The message of
  BUILD 1 never opens the path. Ours and the one of the A55's own One UI 9 open it when headphones connect. It closes when they leave
  and opens again after a change of the codec. The second message without a format, which the system sends right after the first, does not
  close it. While the processor encodes, the path stays closed.
- **What it does not cover.** Two pairs of headphones at the same time: when one leaves, the driver closes the path, and the other
  one could stay silent until it connects again.
- **Who reads the property** behind the switch, `persist.bluetooth.a2dp_offload.disabled`. Three programs in the image, and none in the
  two vendor images: the Bluetooth app at every connection and codec change, its native library when Bluetooth starts, and Settings. With
  `true` the first two encode every codec themselves. The app only ever gave SBC, aptX and SSC to the chip. AAC and LDAC never
  went there, and calls do not use this path.
- **No patched Bluetooth module.** `com.android.bt.apex` stays as Samsung signed it, because the message is not made there. UN1CA does
  rebuild that module, but for other things: feature flags of its phones and VaultKeeper. For the Galaxy A53 it takes the whole audio
  service, with this library, from the phone's own firmware. Its fork for the Galaxy S20+ had the same silence and used the property.

## USB devices (OTG)

Sticks, mice and keyboards get power and nothing else, in every build from Beta 1 to BUILD 1.

- **Why.** One UI refuses new USB devices while the phone is locked. For that the system writes the state of the lock to
  `/sys/class/usb_notify/usb_control/usb_sl`. The USB driver of the A55 reads a number there. The donor's system writes a word,
  `SUNNY_WORK_MODE` for unlocked and `RAINY_RESTRICT_MODE` for locked. The driver refuses both (`write failed: ENOMEM`), so it stays in
  the state that it starts with, and there it blocks every device. The bug report of an SM-A556B from 23 December has it like
  this for 22 hours. Every kernel that keeps the stock driver module has the fault. Thanatos 1.2.2 of 26 December unlocks
  USB once at boot, and [the DeathUI 9 kernel](A55X-KERNEL.md#on-phones) translates the words from the zip of run 52326012656
  on.
- **The repair** has no switch (`UsbHook`). One method of `services.jar` writes that file. It still writes the word first. If the kernel
  refuses it, it writes the number that a newer version of the same driver has for the word: 0, 1 or 2.
- **What comes back with it** is Samsung's protection. After a start, USB carries no data until the phone was unlocked once, not even
  for `adb`. Later, a device that is plugged in while the screen is locked stays blocked. A phone without a screen lock has none of this.
- **Checked on a computer:** the hook ran in the image's own runtime, on a kernel file that refuses words like this driver does
  (`oom_score_adj`), and each state arrived as its number. The rules for the numbers come from the code of both driver modules, the one of
  the vendor and the one of the recovery. No phone has run it yet.

## The ring around the front camera

While an app uses the front camera, One UI for the A55 draws a black ring around its hole. In DeathUI 9 the ring is cut off straight at
the bottom, and the hole sticks out below it. The same happens with the phone on its side.

- **Why.** The A55 describes its hole as `M 0,0 M 0,8.17…`: a circle, with one more move before it. That move draws nothing. It only
  stretches the rectangle of the hole up to the edge of the screen. The drawing library of Android 16
  [keeps such a move](https://android.googlesource.com/platform/external/skia/+/refs/heads/android16-release/src/core/SkPath.cpp), and the
  one of Android 17 [forgets a move that another one follows](https://android.googlesource.com/platform/external/skia/+/refs/heads/android17-release/src/core/SkPathBuilder.cpp).
  So the rectangle begins 23 pixels below the edge. System UI makes the window of the ring as high as the rectangle and half a ring, which
  is 80 pixels, and the ring needs 103.
- **Seen on a phone.** The bug report of an SM-A556B from 23 December 2026 has both numbers: `Rect(507, 23 - 573, 89)` for the hole and
  `0,0-1080,80` for the window. It also shows the ring switched on when an app opened the front camera, and off again three minutes later.
- **Nothing is missing from the phone's own files.** The A55's One UI 9 describes the hole and the ring with the same values as its
  One UI 7. They turn the ring on: System UI by itself has none. Between the two versions of One UI 9, the class that draws this
  window is one of the few in System UI whose code differs, in the two methods that set its size (`updateCutout`). So Samsung had to
  do something about it for the A55 too.
- **The repair** has no switch (`CutoutHook`). It is in the one place of `framework.jar` that reads the description. A line from the first
  point to itself keeps the point, and draws nothing either. The rectangle is the one of One UI 7 again, for System UI and for every app.
  By its code, the status bar also keeps clear of the hole again when the phone is on its side: it only does so for a hole that
  touches the edge.
- **Checked on a computer.** The image's own framework read the A55's description in an emulator and drew the ring into a window of that
  size. Without the repair it gave the numbers of the phone and the shape in the photo. With it the ring is whole, in all four positions
  of the phone. No phone has shown it yet.

## What the system knows about the phone

`/system/etc/floating_feature.xml` tells One UI and its apps what the phone can do. Up to BUILD 1 it was the donor's list, so they
took the A55 for a Galaxy S26 FE. `afterlife/a55_features.py` gives 25 names in it the value of the A55, or takes them out,
and changes two words in a list of the camera. Every other line stays.

| What | With the donor's value | With the A55's value |
|---|---|---|
| Screen colours | One UI asks for matrices that the A55's files do not have, so *Natural*, eye comfort and adaptive tone show the raw colours | One UI writes the panel's own registers |
| "Hi, Bixby" with the screen off | a model that is too big for the A55's audio chip, so it never loads | the A55's model |
| Ultra-wide photos | straightened with the numbers of another lens | the numbers of the A55's lens |
| Faces near the edge of a selfie, also in portraits | straightened with the numbers of another lens | the A55's engine, not used in portraits |
| Photos against the light (HDR) | the A55 asks for several pictures, and the app has no step that merges them | the A55's step, with the A55's library that the port already carries |
| Cutting a person or a thing out of a picture, document scan | models from the donor's vendor partition, which the A55 does not have | the A55's engines |
| Instant slow motion, sharing power with another phone, the filters of the document scanner, a fast mode of the touch panel | asked for, and cannot work | left out |
| Following a person or a thing through a video | offered, but nobody knows whether it works on an A55 | left out, as in both One UI of the A55 |
| Ring around the camera while the phone looks for a face | drawn for the donor's camera hole | drawn for the A55's |
| Window of a flip cover | none | as on the A55 |
| Rating plate and approval ID in Settings | the donor's | the A55's rating, and no ID, because this image is for two models |

- **Where the values come from.** Out of One UI 7 for the A55 (BYI1), which is the firmware of the vendor partition in use. Actions
  compares the table with it (`deathui9-hardware-audit.yml`). Samsung's One UI 9 for the A55 (EZJ1) was the second source. 21 of the
  25 values are the same there. The other four, and the two words of the camera, are explained in the file: mostly its newer vendor
  does that work itself.
- **The change between 60 and 120 Hz.** With the motion smoothness on *Adaptive*, One UI stays at 120 Hz where the eye would see the
  change: in the dark, and in bright sun. These limits are not in the list but in the code, and ours are those of the donor's screen, so
  the A55 stays at 120 Hz more often than it has to and uses more power. The code asks two properties first, so the A55's limits are
  two lines in `build.prop` (`persist.dm.passive.…`, see `afterlife/graft.py`).
- **The document scanner was tried here,** with the engine out of our image and the vendor partition of the SM-A556B, in emulation. The way of
  the A55 straightens a page. The way of the donor stops at the first step, because its models are files of the vendor partition
  (`/vendor/etc/saiv/image_understanding/db/doc_rectifier`, `/vendor/etc/midas_enhancedocumentscan`). Neither vendor image has them, and
  neither One UI 7 nor One UI 9 of the A55. With several pages only the filter is missing then. With a single page the camera app takes the
  empty answer for a picture, and by its code it closes. BUILD 1 has the way of the donor.
- **What stays although the A55's own One UI does not have it.** Portrait videos in 4K and with the other settings of the donor, *Auto trim* in
  the video editor, and the wallpaper for the time and the weather. The maintainer decided so on 27 December 2026. No file shows that the
  A55's camera driver refuses such a portrait video. The other two need models that are compiled for the donor's chip. By the code both apps
  are ready for a refusal: the editor says that it cannot analyze the videos, and the wallpaper app gets no new pictures.
  [A phone has the last word](RUNTIME-TEST-MATRIX.md#functions-of-the-donor-that-stay).
- **What stays the donor's.** Whatever is software of One UI 9, and names where the A55's drivers understand the donor's value as
  well. The name of the heat policy stays too, for [another reason](RUNTIME-TEST-MATRIX.md#the-heat-limits-are-the-a55s-own).
- **Read, not seen.** Each line of the table above was found by reading the code that asks for the value, and the files and drivers of the
  A55. No phone has shown the difference yet. [What to look at](RUNTIME-TEST-MATRIX.md#the-a55s-own-values).

### What was compared

The question was: what does the system of the S26 FE ask for that the A55 does not know? Actions compared our system with the A55's
own ones and with its drivers (`deathui9-hardware-audit.yml`, its report has names and values only):

- every name of a driver file, library, service or property that our system asks for, with everything that the vendor partition and the
  kernel of the A55 offer;
- the feature list, the libraries, the settings and the constants in the code, with One UI 7 (BYI1) and One UI 9 (EZJ1) for the A55;
- the lines of every `build.prop`, also those of the phone's own partitions, which are read after ours.

What it found and was worth a repair is in this file. The rest:

- **The same already.** All 4,456 settings of `framework-res.apk` are the same in EZJ1. What belongs to a phone comes from packages in
  the product and vendor partitions, and the port has the A55's own. Only the Wi-Fi ones [got lost](#wi-fi-settings).
- **Handled by the port.** The [heat limits](RUNTIME-TEST-MATRIX.md#the-heat-limits-are-the-a55s-own), the steps of the processor's
  speed, two functions of the donor's screen (extra brightness in one spot, privacy display) and most of the camera.
- **Seen and left alone,** because nothing shows that it does harm, and Samsung just does not offer it on the A55: the page about the
  battery's health in Settings, an option in Accessibility against flashing lights, a mix of the phone's and a Bluetooth microphone in
  Pro video, the raw data of the touch panel, the early start of the camera, and packing the memory of apps in the background. Night mode
  and HDR inside other apps belong here too: the A55's camera driver lists both, but nobody has [tried them](RUNTIME-TEST-MATRIX.md#the-a55s-own-values).
- **Different, but without an effect on the A55:** the level of the sensor hub, the pocket mode, the check of wireless chargers, the
  donor's service for sound settings, and the entry for HDR photos, whose brightness steps come from `framework-res.apk`. A file for the
  donor's chip that belongs to Samsung Pay was left as it is, like everything about payment.
- **Off in both systems:** the compensation for burnt-in pictures, so its files for the donor's screen are never asked for.
- **Settings packages of the vendor and system partitions.** Those of the vendor are the same in EZJ1, except that it adds USB
  tethering over NCM. The one for NFC differs in one entry, a list of apps that a tag must not open.
- **Only in One UI 9's own product partition.** It has more values for Google's parts than the phone's, which is from One UI 7. Among
  them are which account new contacts may go to by default, and Google's check of who made an app before it is installed. The A55's
  hardware needs none of them, so they are left alone too.

## Wi-Fi settings

**Why.** Android's Wi-Fi module has settings of its own, and every phone changes some of them with packages that hold nothing but
values. Samsung has five for the A55. One UI 7 keeps them in the system partition and One UI 9 in the product partition. DeathUI 9 has
the system of One UI 9 and the product partition of One UI 7, so all five were gone and Wi-Fi ran with Android's defaults. The port
had noticed one of the values, the 5 GHz band, and has a package for it.

| | With the defaults | With the A55's values |
|---|---|---|
| Screen off | nobody looks for a known network | the Wi-Fi chip does it alone |
| Address of the phone | the real one, in every network | another random one for each network |
| WPA3 | the older exchange of the password only | the newer one as well (H2E) |
| Changing between access points of one network | slower | with fast transition |
| Buffers for fast connections | up to 2 MB down and 1 MB up | up to 4 MB each way |
| Samsung's own Wi-Fi service | asks the helper `wificond` for the signal once a second and gets an error, 780 times in one bug report of the SM-A556B | gets its answer, because the Wi-Fi module works through the same helper, as on the A55 |

**The repair** is one new package of our own, `/system/system_ext/overlay/DeathUIWifiA55.apk`, with 60 values.
`afterlife/a55_wifi.py` writes it and explains them. There is no file of Samsung's in it. Its frame is the port's package for the 5 GHz
band, whose signing block stays.

**What the owner notices.** A router can take the phone for a new device, because it sees a new address. If it only lets devices in that
it knows, or gives the phone a fixed address, choose *Phone MAC* in the settings of that network.

**Checked on a computer.** Google's `aapt2` reads the package. `idmap2` of our image, the tool that connects such packages at every
start, took all 60 values in an emulator and found a place for each in the settings of our Wi-Fi module. The values are the ones of
One UI 7 for the A55, and its One UI 9 has the same. The few exceptions are marked in the file.

**Not tried on a phone.** The biggest change is the way over `wificond`. BUILD 1 has a package for that alone, switched off, so a tester
can [try it first](RUNTIME-TEST-MATRIX.md#wi-fi-with-the-a55s-settings).

## Flip covers

**Why.** The A55 has covers with a window, the S26 FE has not. The system starts its service for covers only when the phone declares
`com.sec.feature.cover`, and nothing in the port did. So a closed cover did nothing.

**The repair** is one new file, `/system/etc/permissions/com.deathui.a55.covers.xml`, with the six names that One UI 7 and One UI 9 for
the A55 declare. The window comes from the feature list above. The service, the window and the page in Settings were in our system all
the time, and the A55's kernel has what they ask for: the magnet sensor (`hall_ic`), the sensor hub and the NFC coil.

**Read, not seen.** Nobody has tried a cover yet. [What to look at](RUNTIME-TEST-MATRIX.md#flip-covers)

## Files over Bluetooth

**Why.** Android reads the `build.prop` of the phone's product partition after ours, and the A55 keeps the one of One UI 7. One line in
it changes a line of ours: `bluetooth.profile.opp.enabled` is `true` in our system and `false` there. OPP is the part of the Bluetooth
app that sends and receives files. The bug report of an SM-A556B shows `false`. With that the app of One UI 9 does not start this part,
and it leaves its entry in the share menu off. One UI 7 for the A55 has `false` in both partitions, One UI 9 for the A55 has `true` in both.

**The repair** is one new file, `/system/etc/init/com.deathui.a55.rc`. It sets the line back to `true` at the start of the phone, after
all these files were read and before Android starts.

The Bluetooth module of One UI 9 also takes two values from the product partition that One UI 7 does not have there. They are lines in our
`build.prop` now: the version that the phone tells other devices (`bluetooth.device_id.version`, same number as before, under its new
name), and the option in Settings to turn Bluetooth on again the next day (`bluetooth.server.automatic_turn_on`). EZJ1 has more lines of
this kind. They are left alone, because nothing is missing without them: answering a video call with the headset's button turns the
camera on, and two numbers for Bluetooth LE belong to the chip's own software, which is still the one of One UI 7.

**Read, not seen.** [What to look at](RUNTIME-TEST-MATRIX.md#files-over-bluetooth)

## AI on the phone itself

One UI 9 of the S26 FE brings a service for AI on the phone itself (`SamsungAiCore`) and small placeholders for its two models.
Neither One UI 7 nor One UI 9 for the A55 has any of them. In the bug report of an SM-A556B the Galaxy Store had replaced both
placeholders with the models, 2.6 GB together.

- **The model for pictures**, *Samsung Vision Model*, has 1.5 GB and is the one for the Exynos 2500. Samsung's store has another one for
  each chip, and its version ends in the number that the service has for that chip: 300212**310** for the S26 FE, …**320** for the S26 with
  the Exynos 2600, …**510** for the S25 with the Snapdragon. For the SM-A556B and the SM-A556E the store has none (asked on 27 December
  2026). The A55 has an AI unit too, but such a model is compiled for the unit of one chip, and the A55's driver refuses one with another
  version number.
- **The model for text** has 1.1 GB. Nothing in our image says what it runs on, and the log has no error of it.

**Both stay as they are in BUILD 1.** A repair that took out the model for pictures, and what the service offers with it, was ready for BUILD 2
(commit `c5cdfc6`). The maintainer decided on 27 December 2026 to keep all of it until a phone shows that it fails, because the A55 does
have an AI unit. The wallpaper for the time and the weather needs this model, and so does the step of the photo editor that fits the light of an
object to the photo.

**Read, not seen.** The model itself was not available to read, and no log shows an app that used it.
[How to find out](RUNTIME-TEST-MATRIX.md#ai-on-the-phone-itself)

## Restarts

A switch declares the lightest restart that makes it take effect:

- **none** — takes effect right away, or the next time the app opens.
- **app** — the apps that read it are closed, and open again when you need them.
- **home** — the home screen restarts (`forceStopPackage`, no root).
- **System UI + home** — Settings asks System UI to stop; Android brings it back because it is a
  persistent service. The screen may blink or fall back to the lock screen for a moment; the page
  says so first.
- **phone** — a full reboot.

The page collects what is still to apply and shows one **Apply** button, so several switches can be
changed and the phone restarted once. A **Restart** menu on the main page offers System UI, home
screen, phone, Recovery, Download and Fastboot.

## Not booting all the way — the guard

- A start counts as good when Android came up completely and stayed up for a minute. The third
  start in a row without that turns every switch off before anything reads one. Android crashing and
  starting again counts too, also when the phone itself did not restart.
- It comes before Samsung's own rescue can touch app data. `bootchecker` counts Android's starts too: at
  five it restarts the phone (a start after the reset reason `P|WD` counts as three), and only the third
  such round opens the recovery to ask about erasing app data (read from the program in the image).
- Android safe mode turns every switch off.
- `hz120`, `outdoor` and `netspeed` stay as they are both times: they are plain Android settings.

## How the image is made

Step 1 is in `pack/fetch.sh`, and `pack/build_image.sh` does the others.

1. Frozen system → `pack/patch_system.py` (the two Beta 1 fixes, the DeathUI-8-style build number,
   Samsung's updater off) → the Beta 1 image, **`0e0e57d0…`** (`base_system`).
2. `afterlife/extract.py` takes the five original files out of it, and `afterlife/build.py` makes the
   changed ones.
3. `afterlife/check_art.py` compiles both with the image's own tools, compares them, and makes the two
   compile profiles again.
4. `afterlife/graft.py` puts everything into the image and takes the two apps of Knox Guard out → BUILD 4
   (`corrected_system`). It has no hash yet, because the [certificate of the update packages](OTA.md#what-is-still-missing)
   goes into the image and does not exist yet. Until then `build_image.sh` stops, unless it gets another certificate for a try.
   The images before it are `b374f0a7…` (BUILD 3), `9abd7f75…` (BUILD 2), `4b72cb7a…` (BUILD 1), `af94077a…` (Experimental 2)
   and `09220064…` (Experimental 1).

Twelve files change: `framework.jar`, `services.jar`, `knoxsdk.jar`, `SecSettings.apk`,
`MultiSoundSetting.apk`, the profiles `boot-image.prof` and `services.jar.prof`, the audio policy library
([Bluetooth](#bluetooth-headphones)), the [feature list](#what-the-system-knows-about-the-phone), the list of the
[certificates for updates](OTA.md), and the two `build.prop`. Five are new, for [Wi-Fi](#wi-fi-settings), [covers](#flip-covers) and
[files over Bluetooth](#files-over-bluetooth), and two for [updates](OTA.md#what-the-rom-does-itself). The compiled code that belonged to the old files is taken out (552 files), and
so are the [two apps of Knox Guard](#no-knox-guard) (6 files). Every other file stays the same, and so does the size,
**6,429,159,424 bytes**, so it still flashes for anyone who wrote Beta 1 from a PC.

Build number: `DeathUI-REVIVED [A55X] [S741BXXS3AZK1] [STABLE - BUILD 4]`. The fingerprints and
the *incremental* get a `.rev6` as well (`.rev3` in BUILD 1). That is what makes the phone treat the image as an update:
Android reads the apps again, and the search of Settings finds the new page, without a wipe. So this
number has to go up with every build that changes an app or the framework. `ro.build.PDA` keeps the firmware's own text, because Knox and the themes take it apart.

### Checks that ran (computer only)

- The image's **own `dex2oat64`** verified every changed file, class by class: framework
  43506→43513 (7 new), services 18924→18937 (13 new), knoxsdk 1043 (0 new), SecSettings 36336→36406
  (70 new), MultiSoundSetting 7491→7492 (1 new). **No class got worse, and all of ours are fully
  verified.**
- The image's **own runtime** loaded our 19 classes of BUILD 2 in the three jars, each from the right
  place, and ran the guard: it counts, turns the switches off on the third start, and cannot take
  Android down with it. 2,843 answers of the changed classes in `framework.jar` were compared with
  Beta 1: never touched and turned off give the same answers, and turned on changes only what the
  switch is for.
- No class of Samsung is gone. In `framework.jar` all 581,889 fields and methods keep the mark that says which
  apps may use them. In `knoxsdk.jar` 961 lose the extra mark *test API*, which changes nothing, because all of them are
  open to every app.
- The package manager's own code read the certificates of the two changed apps the way it does at a start, and got
  the same one as from the original files. For an app of the system partition a start only reads it. As a control, the
  full check that an installation makes refused a changed app.
- `fsck.erofs` is clean. The kernel mounts the image, and a comparison of every file with the Beta 1
  image shows only the changes above.
- BUILD 1 and BUILD 2 are the same byte for byte, made here and in Actions. BUILD 3 was made here only.
- Four files of BUILD 3 differ from BUILD 2, out of 6,933 entries compared: `framework.jar` with [one more hook](#the-ring-around-the-front-camera), its
  profile, and the two `build.prop` with the new number and without the default for Bluetooth.
- Four files of BUILD 4 differ from BUILD 3: `SecSettings.apk`, `otacerts.zip` and the two `build.prop`. `afterlife-update` and its
  `afterlife-update.rc` are new. The image was made here from a fresh clone, with a throwaway key.
- The page of BUILD 4 and its row in the main screen of Settings were used and drawn on the
  [virtual phone](TESTING-WITHOUT-A-PHONE.md#the-page-for-updates), with the image as it is.
- The whole test suite passes (435 tests on 29 December 2026).

### The first start is slower, once

Compiled code fits only the exact file that it was made from. So the changed files have none in the
image, and the phone compiles the framework itself at its first start. That adds minutes to this start
and to no other. Tried here with Experimental 1 and the image's own tools: `odrefresh` made all of it without an error
(103 files, 73 MB in `/data`), the runtime then used it, and a second start had nothing left to
compile. How long a phone takes is not known; the emulator needed 6 minutes. All that time the screen stays on
the first logo, because `init.rc` starts the boot animation only after this step.

Apps are not compiled at a start (`pm.dexopt.boot-after-ota=skip` in the image's `build.prop`). They
can feel slower until the phone has been charging and idle for a while, because Android compiles them
then.

### What the public release corrects

The recording above showed two faults of the page in Experimental 2:

- **Apply forgot what was waiting** as soon as Android ended the Settings app. A switch like Knox pass was on, still needed the
  restart, and the row said *Nothing to apply*. The keys that wait are in the property `sys.afterlife.pending` now, which a
  restart of the phone empties.
- **Apply stood in the last card**, as if it belonged to that group. It has a card of its own now. On the main page the
  categories are one card, and *Turn everything off*, *Apply* and *Restart…* are another.

The third correction cannot be seen. In a changed app, `afterlife/apk.py` put only dex files, libraries and the resource table
on their boundary, while Samsung's files have every uncompressed file on four bytes. So 604 small files in `SecSettings.apk`, 87 in
`MultiSoundSetting.apk` and 7 in `services.jar` were off, most of them pictures, and Android copied them into memory where it could
have used them in place. Now all of them are aligned.

Everything else in the five changed files is the same as in Experimental 2, compared entry by entry. The only code that differs is
the dex with our own page.

The page was built against the image's own Settings app, and the memory of the Apply row was tried on a computer. No phone has
shown either of them yet.

## The pack

The public release:

[`DeathUI-9-Revived.zip`](https://nightly.link/neguinmaisbrabo-design/deathui-v7-audits/actions/artifacts/17802358553.zip),
6,935,987,599 bytes, SHA-256 `ee3667416464ae45dc413f3952463f0970a3bd59575a0f7ed533f602d62559d4`. GitHub keeps it until
24 March 2027. It is laid out and installed like the [Beta 1 pack](DEATHUI9-PACK.md).

The maintainer has published it on Telegram, with the zip on Google Drive (reported on 26 December 2026). The hash of that
copy was not compared with the one above yet.

That is BUILD 1, and it is the one that the maintainer has given to people.

**BUILD 3**, for testers, is a small zip for a phone with BUILD 1 or BUILD 2, without Format Data:
`DeathUI-9-Revived-Update-to-BUILD-3.zip`, 18,809,147 bytes, SHA-256
`13ce524145d1f6ddda66e44c16921b0797dfc139a416fb49e574b18eeda3d005`. `pack/make_update.py` made it on a computer that has the three
images. The installer writes only what differs, and first compares the whole partition, with the new blocks in it, with the hash of
BUILD 3. So one zip is enough for both builds. It was tried with the installer's own code over the real images of BUILD 1 and BUILD 2:
one changed byte is refused, both become BUILD 3 with the pinned hash, and a second run is harmless. It stays that small only as long as
the big files stay where BUILD 1 has them, see `HOLD` in `afterlife/graft.py`. The whole pack of BUILD 3 is not built yet.

**BUILD 2**, for testers until one of them reports it:

[`DeathUI-9-Revived.zip`](https://nightly.link/neguinmaisbrabo-design/deathui-v7-audits/actions/artifacts/17980007919.zip),
6,936,092,553 bytes, SHA-256 `08438ad2ec79a0f2cd257ebeacc73deb58490c01d9d85f90f2d352f6f419d292`. GitHub keeps it until
27 March 2027. It has the same file name as BUILD 1's, so tell the two apart by the hash or by the build number on the phone.
[Run 52116121778](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/52116121778) of 27 December
2026, commit 3d98854, made it and installed it over the stock partitions of the SM-A556B in chroots of both recoveries.

A phone with BUILD 1 does not need the 7 GB: `DeathUI-9-Revived-Update-BUILD-1-to-2.zip` (7,388,808 bytes, SHA-256
`cbeca81656e05cc94c19d73adb46e8221d7cad7324463e6b69603d88eb398c92`) changes BUILD 1 into BUILD 2 without Format Data. It
was made on a computer and is not in the run: 1,894 of the 1.57 million blocks differ from BUILD 1. It was tried like the one of
BUILD 3. In Actions the installer also updates a small sample from both recoveries.

[Run 51668930626](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/51668930626) on 24 December
2026, commit 3bd4784, made it. The image came out with the pinned hash. The real zip was then installed over the stock
partitions of the SM-A556B in chroots of both recoveries, in 146 seconds with OrangeFox and 137 with TWRP, and `system`
and `vendor` read back right. The zip that this job downloaded has the hash of the one that the build made. On 26 December it was
read to the end from the link above too: the same hash, and all files match its `SHA256SUMS.txt`. nightly.link had not answered
for hours on 24 and 25 December. None of these checks was on a phone.

Whoever is signed in to GitHub also finds the zip on the page of the run, under *Artifacts*.

The workflow *DeathUI 9 to SourceForge* sends this zip straight to a SourceForge project, with a README that has the hash and
the guide of the pack. It runs by hand only, and needs the SourceForge user name, the project's name and the secret
`SOURCEFORGE_KEY`: the private half of an SSH key made for this, without a passphrase, whose public half is in the SourceForge
account. By SourceForge's terms (read on 25 December 2026) a project has to be open source, and whoever uploads declares to
have the rights to everything in it.

GitHub deletes the inputs of a build too: the recoveries on 21 January 2027 and the frozen package on 15 March 2027. After that
nobody can build this pack in Actions again.

**Experimental 2** is the last test version, and [an SM-A556E](#on-a-phone) has started it:
[`DeathUI-9-Revived-Experimental-2.zip`](https://nightly.link/neguinmaisbrabo-design/deathui-v7-audits/actions/artifacts/17723069146.zip),
6,936,056,843 bytes, SHA-256 `0b098bd130ab6db609e6430fbb99d691fef4f0b0cf328ea70953945870e5175b`, kept until 24 March 2027.
[Run 51474543587](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/51474543587) made it from commit
a335f21, with the same checks.

**Experimental 1** still has Knox Guard. It is the one to compare with if a later version does not start:
[`DeathUI-9-Revived-Experimental-1.zip`](https://nightly.link/neguinmaisbrabo-design/deathui-v7-audits/actions/artifacts/17714598858.zip),
6,943,437,036 bytes, SHA-256 `87ee3ef1af172a598d1a9a455264f4570d8f7b8a98afe9bb5b149d7c82584e0b`, kept until 23 March 2027.
[Run 51455126566](https://github.com/neguinmaisbrabo-design/deathui-v7-audits/actions/runs/51455126566) made it from commit
9033f80, with the same checks.

To build the pack of the present code, put `[afterlife]` in the message of a commit that touches `afterlife/`, or start
the workflow *DeathUI 9 Afterlife* by hand.

## Rollback

Nobody has tried this way back yet. Beta 1 itself [has run on an SM-A556B](DEATHUI9-PACK.md).

Flash the **Beta 1** zip again, or `fastboot flash system` the Beta 1 system image. Nothing here
touches boot, vendor, the bootloader or your data. Before that, delete the clones and the extra users
that these switches allowed: Beta 1 removes the clones of apps that Samsung does not list, with their
data, and it has no page for users.

What this image compiled into `/data` is no trouble for Beta 1: its own `odrefresh` sees that
these files belong to another framework and deletes them at the first start (tried on a computer).

## For a tester (English)

### Three repairs of BUILD 3, on BUILD 1 or BUILD 2

[`try_repairs.sh`](../afterlife/try_repairs.sh) puts them into a running phone for a test. It needs root and writes to no
partition. A restart takes everything back but `ring`. A copy from before 28 December 2026 stops on every phone and says that
the system is not BUILD 1, because Android's shell takes one of its names. Copy it to the Download folder of the
phone, then:

```
adb shell su -c 'sh /sdcard/Download/try_repairs.sh bluetooth'
adb shell su -c 'sh /sdcard/Download/try_repairs.sh log'
adb shell su -c 'sh /sdcard/Download/try_repairs.sh ring'
adb shell su -c 'sh /sdcard/Download/try_repairs.sh usb'
```

- `bluetooth`: connect the headphones, choose SBC, aptX or SSC in Developer options, and play music for a minute. AAC says nothing,
  because the chip never encodes it. Is there sound? Then run `log` and send what it prints. It takes the Bluetooth addresses out.
- `ring`: open the camera app and change to the front camera. The black ring around the hole should be a whole circle. It prints the
  hole before and after, `Rect(507, 23 - 573, 89)` and `Rect(507, 0 - 573, 89)`. It is an overlay with the A55's description and the line
  that the repair adds, and it stays until `try_repairs.sh ring off`. BUILD 3 does not need it, and does not mind it.
- `usb`: unlock the phone, run it, and plug in a stick or a mouse. Run it in a terminal app on the phone if the PC and the device need
  the same port.

### A new build

0. **Only with root:** turn off SUSFS and all modules in the KernelSU Next app, and restart once. With SUSFS on, a phone
   [crashed at every restart to the recovery](A55X-RECOVERY-BUILDS.md#the-recovery-that-did-not-open).
1. **All off first.** Flash the zip the way you flashed Beta 1. The first start takes
   longer than usual (above), and the screen can stay on the first logo for some minutes. With every switch off it must behave like Beta 1 — check that first.
   Then run `adb shell getprop odsign.verification.success`. It should print `1`. Anything else means that
   Android did not accept what it compiled at the first start, and the phone stays slow: report that.
   Also restart once more and time it. An SM-A556B with Beta 1 took 1 minute 49 from the kernel to
   the end of the start, and this should be over a minute less. `adb shell service check knoxguard_service` should say
   *not found*.
2. **One switch at a time.** Turn on a single switch, do the restart the page asks for, and check
   both that it works and that nothing else broke. The two light restarts (System UI, home screen)
   are worth trying on their own too. Once, turn on *Knox pass*, close Settings in the recent apps and open
   the page again: *Apply* must still say that the phone has to restart.
3. **Safe mode** (hold the power menu's *Power off*): every switch must be off after it, except *Hold 120 Hz*,
   *Outdoor mode* and *Network speed*. Those three are plain Android settings and stay as you left them.
4. Repeat the basics with the **Thanatos** kernel and with the **stock** kernel.

| Switch | It works if |
|---|---|
| Install older versions | An older APK of an app installs over the newer one, and the data of the app is still there. |
| Install old apps | An app built for Android 6 or older installs. |
| Turn off ASKS | An APK that Samsung blocked before installs. |
| Dual Messenger for every app | *Advanced features > Dual Messenger* lists every app that you installed. |
| Several users | After the restart, *Accounts and backup > Users* is there. |
| Screenshot protected windows | You can take a screenshot of an incognito tab in Chrome. |
| Silent screenshots | An app that reacts to screenshots says nothing. |
| Hide IMEI and serial | *About phone* shows asterisks. |
| Call recording | The call screen has the record button, and the recording plays. Ask the other person first. |
| Unknown-number ID | After the restart, the settings of the Phone app have *Caller ID and spam protection*. |
| More separate app sounds | *Sounds and vibration > Separate app sound* takes more than 5 apps. |
| Boot sound | The phone plays a sound at the next start, if it is not on silent. |
| Hold 120 Hz | *Show refresh rate* in Developer options stays at 120 while you do not touch the screen. |
| Outdoor mode | The screen gets brighter, and goes back by itself after a while. |
| Translucent Settings | The wallpaper is behind the Settings screens, and every text is still readable. |
| Turn off live blur | After Apply, the quick panel has less blur behind it. |
| Lighter home animation | After Apply, apps open with a simpler animation, and the icons are a little smaller. |
| Third-party fonts | A font from outside the Galaxy Store can be chosen in *Display > Font size and style*. |
| High FPS in games | The graphics settings of PUBG Mobile, Call of Duty: Mobile or Mobile Legends offer more FPS. Use an account that you can lose. |
| Battery health | *About phone > Battery information* shows the health and the cycles. |
| Network speed | The status bar shows the speed. |
| Knox pass | After the restart, a Samsung app that refused this phone opens. Say which one, and keep nothing important in Secure Folder. |

Report back what each switch did, the restart it needed, and anything that misbehaved.
