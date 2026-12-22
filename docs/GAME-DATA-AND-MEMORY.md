# Game data and memory limits in the frozen system

The frozen system `a77ef04c…9006081` carries two faults that come from the donor. It is shared, so both models have them. The [pack](DEATHUI9-PACK.md) of Beta 1 has a corrected image.

| Fault | What the user sees | Fix | State |
| --- | --- | --- | --- |
| Games on mobile data | An online game cannot log in or stays on its loading screen. Wi-Fi works. | One byte in `/system/etc/bpf/tosMarker.bpf` | Checked in the phone's kernel, in an emulator |
| Swap limit too high | Lag, and background apps and the keyboard are closed while there is still room | Two lines in `/system/build.prop` | Checked by running the system's own `lmkd` code |

**Neither fix has been on a phone.** The maintainer approved the corrected image on 22 December 2026. [`pack/patch_system.py`](../pack/patch_system.py) makes it from the frozen one, which stays the reference.

The faults came to light in a report with captures that the maintainer received on 22 December 2026. It describes an SM-A556E on A556EXXSABYI4 with Thanatos 6.1.177 and the system images 1.0.10 and 1.0.11, which come from another line of builds than the frozen one. Its logs show personal app use and stay private. Everything below was checked again on the frozen image, unless it says "reported".

## Games on mobile data

1. `tosMarker.bpf` (SHA-256 `abb48e3e…f097d6`) holds the program `set_queue_mapping`. For the packets of an app that the system marks as a game, it writes 1 into the packet's queue number.
2. On the A55 the modem driver keeps queue 1 for small ACK packets: `pktproc_ul_hiprio_ack_only` is 1 in the stock device tree overlay of both models, and `cpif.ko` drops everything above 256 bytes there. Both models have the same `cpif.ko`.
3. So a game's larger packets never leave the phone. Reported: with that filter removed on the running phone, two games worked.

The fix changes the byte at offset 0x6d4 from 1 to 0. The program then writes the number that the packet already has. The new file has the SHA-256 `af2fbdb3…89ccd1` and the same size.

**Test in the phone's kernel.** The `Image` of Thanatos 1.2.1 without root (6.1.177) was started in QEMU, with a two-queue interface named `rmnet0`, the queue layout of the phone and both programs of the file attached. One UID was entered as a game.

| Filter | Game's packet | Other app's packet |
| --- | --- | --- |
| None | queue 0 | queue 0 |
| Donor's file | **queue 1** | queue 0 |
| Corrected file | queue 0 | queue 0 |

The kernel accepts the programs of both files. The stock kernel 6.1.93 does not start in that emulator. In the public 6.1.93 and 6.1.177 sources the path from the filter to the driver differs only in how many packets go in one batch and in the name of a helper. Samsung's own changes to it were not read.

The donor's file also gives games a priority class of their own. With the fix they go out in the same class as other apps.

## Swap limit too high

`lmkd` closes apps when memory is short and swap counts as low. On the donor phone its vendor sets the limit: swap is low when less than 15 % is free. The A55 vendor does not set it, so the donor's `lmkd` (SHA-256 `e35169a7…bf92988`) works it out in two steps:

1. When it starts, it takes a value from a table by RAM: 55 % on an 8 GB phone.
2. When Android has finished starting, a rule for phones that left the factory with Android 15 or older raises it, to 77 % with RAM Plus at 4 GB.

The donor's `libfs_mgr.so` also makes the swap larger than on the stock A55: RAM Plus and 4 GB more, so 8 GB with RAM Plus at 4 GB. With these numbers swap counts as low once 1.8 GB of 8 GB are used. Reported: in one boot 252 of 346 kills gave this reason, and the keyboard was closed 10 times.

These two lines give the donor phone's own limit:

```properties
ro.slmk.swap_free_low_percentage=15
ro.slmk.override.ro.product.first_api_level=36
```

The second line only switches off step 2. Among 3,656 programs, libraries, framework and configuration files of the system and the B vendor, only `lmkd` names these two properties.

**Test.** `lmkd`'s own code was run in an emulator, with the properties of the A55 vendor. For the reported phone it gives the limit of that phone's log to the last digit: 6,459,224 kB. The table shows how much of the 8 GB of swap can be used before it counts as low, with RAM Plus at 4 GB.

| RAM | Now | With the two lines |
| --- | --- | --- |
| 6 GB | 1.6 GB (80 %) | 6.8 GB (15 %) |
| 8 GB | 1.8 GB (77 %) | 6.8 GB (15 %) |
| 12 GB | 2.4 GB (70 %) | 6.8 GB (15 %) |

**An init script does not do it.** The report's system sets `sys.lmk.slmk_16up_swap_free_low_percentage` and `sys.lmk.slmk_16up_swap_used_threshold_kb` and restarts `lmkd`. `lmkd` only writes these two and never reads them. The restart alone skips step 2 and leaves 55 %. The 15 % in the report's log appears only with the flag `persist.device_config.lmkd_native.swap_free_low_percentage`, which was probably still set from an earlier attempt. A restarted `lmkd` also begins with an empty list of running apps, and `system_server` does not send that list again.

**The trade-off.** The 77 % is Samsung's own choice for older phones, so this is tuning and not a repair of something broken. With 15 % more apps stay open and more swap is used, which costs some CPU time.

**Without a new image,** RAM Plus at 8 GB helps where the settings offer it: swap grows to 12 GB and counts as low at 5.4 GB used instead of 1.8.

## How the fixes fit in the image

Both files are stored compressed, in blocks of their own. Their new contents have the same length and still fit, so only these three blocks of 4 KiB change:

| File | Offset in the image | Blocks | Compressed bytes, before and after |
| --- | ---: | ---: | ---: |
| `/system/build.prop` | 36,864 | 1 | 4,044 and 4,072 of 4,096 |
| `/system/etc/bpf/tosMarker.bpf` | 1,964,552,192 | 2 | 5,836 and 5,814 of 8,192 |

The two lines replace a comment in `build.prop`, and a line of `#` keeps its length.

That comment also makes room for a new build number, the one under Settings > About phone > Software information. The maintainer wants it to look like the one of DeathUI 8:

| System | `ro.build.display.id` |
| --- | --- |
| DeathUI 8 Elite V7 | `DeathUI-ELITE [A55X] [S731BXXS5AZBB] [STABLE - BUILD 7]` |
| Frozen DeathUI 9 | `DeathUI 9 [A55X]` |
| Corrected DeathUI 9 | `DeathUI-REVIVED [A55X] [S741BXXS3AZK1] [BETA - BUILD 1]` |

The second bracket is the firmware that the ROM was ported from, not the firmware of the phone. `ro.hdeath.rom.version` stays at 1.0.5.

The corrected image has 6,429,159,424 bytes, like the frozen one, and the SHA-256 `38a526cccb48c2e8d9b311c3aeb2405aca1b65be8780fefbe1f69bad835e3f7c`. It mounts, both files read back correctly, and all 7,537 entries keep their owner, mode, size, time and SELinux label. The kernel of Thanatos 1.2.1 (6.1.177, in QEMU) reads both files right as well: whole, mapped, and in 799 small reads with an emptied cache. The hash holds for liblz4 1.9.4, the version of Ubuntu 24.04. Undoing the change means flashing the frozen system again.

## Still open

- The corrected image on both models: it starts, Wi-Fi, calls and the camera work as before, and an online game connects on mobile data.
- The limit that `lmkd` prints with a kill. It should be near 1,258,000 kB with 8 GB of swap.

  ```sh
  su -c 'logcat -d -s lmkd | grep -m3 "swap is low"'
  ```
