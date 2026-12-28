# Updates over the air for DeathUI 9

On 28 December 2026 the maintainer asked for a way to send changes to phones without the 7 GB download. This page
records what was found. **Nothing of it is built yet, and no phone has tried it.**

## What the phone does

Read that day in a bug report of an SM-A556B with DeathUI 9, in the stock vendor files of both models and in our system
image:

- **Virtual A/B** with compression and userspace snapshots. The logical partitions of slot B are empty.
- `/cache` is ext4, 36 MB with 32 free, and not encrypted. `/data` has file and metadata encryption with keys held in
  hardware, so a recovery may not be able to read a download there. No one has shown that ours can.
- `ro.product.ab_ota_partitions` is `product,system`.
- The system has `update_engine`, and only Samsung's certificate for update packages.

## Not the native A/B update

`update_engine` would install while Android runs and fall back by itself. It does not fit here:

1. It switches to the other slot. The bootloader and the other firmware there may be old or missing, and on two
   SM-A556B the bootloader marks slot B as not bootable ([the other slot](A55X-RECOVERY-BUILDS.md#the-other-slot)).
2. It can copy physical partitions from the current slot to the other one (`partition_update_generator_android.cc`
   takes the list from `ro.vendor.build.ab_ota_partitions`, which our vendor could set). Our SELinux policy lets
   `update_engine` write only boot, super, system, misc and device-mapper devices. It may not write `vendor_boot` (our
   recovery), `dtbo`, `vbmeta` or the firmware.

The report of 22 December rejected A/B because two systems do not fit in `super`. With Virtual A/B that reason is wrong;
the two above are why.

## Proposed: through the recovery, into the current slot

1. A page *Updates* in [Afterlife](AFTERLIFE.md) reads a list on GitHub, signed with our key, and downloads the small zip
   for the installed build.
2. The part of our code in `system_server` puts it in `/cache` and restarts into the recovery with
   `--update_package=`. Settings itself may not write there; `system_server` may.
3. TWRP turns that into `install` (`install/get_args.cpp`, `startupArgs.cpp`). OrangeFox is built on TWRP.
4. The zip is the one of `pack/make_update.py`: it checks the installed system, writes only the blocks of `system` that
   differ and checks the result. BUILD 1 or 2 to BUILD 3 is 19 MB.

No slot changes, no firmware and no kernel or recovery are touched. If something goes wrong, the recovery and Download
mode still work, and the pack repairs the phone.

Limits:

- A zip over about 30 MB does not fit in `/cache`. Such a change needs the pack, until the recovery can read `/data`.
- The page comes with a build that people still install by hand, once.
- The write is not atomic: a power loss during it can leave a system that does not start. A way that switches over with
  one block was tried offline on 22 December.
- It needs our OrangeFox or TWRP, which can make `system` writable. The recovery may ask for the PIN.

## Still open

Only a phone can show that the recovery takes the request and that the installer writes `system` there. A tester with
root can try both with the BUILD 3 zip in Download:

```sh
su -c 'cp /sdcard/Download/DeathUI-9-Revived-Update-to-BUILD-3.zip /cache/update.zip && mkdir -p /cache/recovery && echo "--update_package=/cache/update.zip" > /cache/recovery/command && reboot recovery'
```

Before it can be built, the maintainer has to decide:

- whether to build it;
- a key that signs the list, made by the maintainer, its private part only in the secrets of GitHub Actions;
- where the zips are kept. They hold changed blocks of Samsung's files, so beside the ROM and not in this repository.
