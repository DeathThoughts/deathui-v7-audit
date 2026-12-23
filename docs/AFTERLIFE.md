# Afterlife — the toggles page of DeathUI 9 Revived (Experimental)

Afterlife is a page inside **Settings**, below *Advanced features* (and in the Settings search),
that turns on things Samsung ships but hides. It is only in the **Experimental** channel; **Beta 1
has none of it**. Every switch is **off out of the box**, so a fresh Experimental image behaves
exactly like Beta 1 until someone turns a switch on.

Nothing here has run on a phone yet. Everything below was read from the image or built and
checked on a computer. Until a tester flashes it, treat it as *compiled and checked offline, not
tested on a phone*.

## Where the code lives

- `afterlife/` — the page, the hooks and the build tools. Our code is Java in a dex of its own;
  no Samsung code is in the repository. A change to a Samsung class is a rule by class/method
  name (`afterlife/hooks.txt`, `afterlife/apphooks.txt`), applied at build time.
- `afterlife/toggles.json` — the one table of switches: key, category, which file carries it, and
  the lightest restart it needs. The tests read this table.
- `pack/experimental.json` — the Experimental edition of the pack (same recoveries, kernels,
  modules and installer as Beta 1).

## The switches

Each category opens its own screen, with the switches in titled cards like One UI.

| Category | Switch | What it does | Restart |
|---|---|---|---|
| Apps | downgrade | install an older version over a newer one | none |
| Apps | oldapps | install apps built for old Android | none |
| Apps | asks | turn off the "Auto Blocker" source check (ASKS) | none |
| Apps | dual | Dual Messenger for every app, not only the few Samsung allows | none |
| Apps | users | let the phone add extra users | phone |
| Privacy | screenshots | allow a screenshot on a protected screen | none |
| Privacy | quietshots | don't tell the app I took a screenshot | none |
| Privacy | hideids | show IMEI and serial as asterisks on the Settings pages | none |
| Calls & sound | callrec | record calls | app (Phone) |
| Calls & sound | callerid | caller ID / spam lookup | phone |
| Calls & sound | appsound | separate the sound per app | none |
| Calls & sound | bootsound | play a sound at boot | none |
| Display | hz120 | keep 120 Hz all the time | none |
| Display | outdoor | the extra-bright outdoor mode | none |
| Display | glass | translucent Settings | none |
| Display | noblur | turn off the live blur | System UI + home |
| Display | launcher | the home-screen open/close animation | home |
| Display | fonts | install fonts from outside | none |
| Games, battery, net | games | high FPS in games | none |
| Games, battery, net | battery | battery health and charge cycles | none |
| Games, battery, net | netspeed | the network-speed indicator | none |
| Integrity & Knox | knox | KnoxPatch — pass the Knox integrity check | phone |

**Greyed out — "Not in this build":** `hideapps`, `keybox`, `pifapps`, `pifauto`, `pifupdate`,
`hidedev`. These are the switches that spoof Play Integrity / import a keybox / hide root and
developer options from detection. That is detection evasion, so the code behind them is not built;
the switch shows on the page but cannot be turned on. **Play Integrity Fix was dropped entirely**
at the owner's request ("Tira so o pif", 23 Dec 2026). `knox` is on the page and compiled, but
like everything else it has not been tried on a phone.

## Restarts

A switch declares the lightest restart that makes it take effect:

- **none** — takes effect right away, or the next time the app opens.
- **app** — the one app closes and reopens.
- **home** — the home screen restarts (`forceStopPackage`, no root).
- **System UI + home** — Settings asks System UI to stop; Android brings it back because it is a
  persistent service. The screen may flash or fall back to the lock screen for a moment; the page
  warns first.
- **phone** — a full reboot.

The page collects what is still to apply and shows one **Apply** button, so several switches can be
changed and the phone restarted once. A **Restart** menu on the main page offers System UI, home
screen, phone, Recovery, Download and Fastboot.

## Not booting all the way — the guard

- Three incomplete boots in a row turn **every** switch off by themselves.
- Android safe mode turns every switch off.
- The counter runs at the very start of `system_server`, before any switch is read, so a switch
  that would stop the boot cannot keep stopping it.

## How the Experimental image is made

Frozen Beta-1 system → `pack/patch_system.py` (the two Beta 1 fixes, the DeathUI-8-style build
number, the updater off) → **`0e0e57d0…`** (`base_system`) → `afterlife/graft.py` (the five patched
files, the Experimental build number, the stale pre-compiled code removed) → **`d06b7415…`**
(`corrected_system`, what the pack ships).

Six files change, nothing else: `framework.jar`, `services.jar`, `knoxsdk.jar`,
`SecSettings.apk`, `MultiSoundSetting.apk`, and the two `build.prop`. The image keeps the same
**6,429,159,424 bytes**, so it still flashes for anyone who wrote Beta 1 from a PC.

Build number: `DeathUI-REVIVED [A55X] [S741BXXS3AZK1] [EXPERIMENTAL - BUILD 1]`.

### Checks that ran (computer only)

- The image's **own `dex2oat64`** verified every changed file, class by class: framework
  43506→43523 (17 new hook classes), services 18924 (0 new), knoxsdk 1043 (0 new), SecSettings
  36336→36360 (24 new), MultiSoundSetting 7491→7492 (1 new) — **0 classes wrong, nothing that
  verified before stopped verifying.** The compile profiles were remade so the same methods stay
  compiled on the phone.
- `fsck.erofs` is clean; the five files read back byte for byte; the updater stays disabled.
- The whole test suite passes (273 tests), including that every switch that is on is read by a
  hook and no hook reads a switch that isn't on the page.

### First boot is slower, once

Because `framework.jar` changes, the phone rebuilds the boot image and the system-server code on
the first boot (`odrefresh`, about a minute). After that, the apps that shipped with compiled
native code — **48 files**, the big ones being **System UI (117 MB)**, Samsung Camera, the keyboard,
Contacts, Dialer, Gallery, My Files, the dialer UI, Telecom, SettingsProvider and KeyChain — run
interpreted/JIT until the phone's background optimiser runs (it waits for the phone to be charging
and idle). To force it: `adb shell pm bg-dexopt-job`. The other ~400 app files were verify-only and
lose nothing. This is normal for any ROM that patches the framework, and it is a one-time cost.

## Rollback

Flash the **Beta 1** zip again, or `fastboot flash system` the Beta 1 system image. Nothing here
touches boot, vendor, the bootloader or your data.

## For a tester (English)

1. **All off first.** Flash the Experimental zip the way you flashed Beta 1. First boot takes longer
   than usual (above). With every switch off it must behave exactly like Beta 1 — check that first.
2. **One switch at a time.** Turn on a single switch, do the restart the page asks for, and check
   both that it works and that nothing else broke. The two light restarts (System UI, home screen)
   are worth trying on their own too.
3. **Safe mode** (hold the power menu's *Power off*): everything must go back to off.
4. Repeat the basics with the **Thanatos** kernel and with the **stock** kernel.

Report back what each switch did, the restart it needed, and anything that misbehaved.
