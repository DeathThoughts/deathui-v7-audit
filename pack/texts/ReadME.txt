DeathUI 9: Revived - Beta 1
One UI 9 and Android 17 for the Galaxy A55 5G, SM-A556B and SM-A556E.

This is a test build. Its zip installer, its two recoveries and the newest fixes in its system image have not been tried on a phone yet.


BEFORE YOU START

- Installing erases the phone and trips Knox for good. Samsung Wallet payments and Secure Folder stop working, even if you go back to stock later. The bootloader has to be unlocked, and you flash at your own risk.
- The phone needs this stock firmware first: A556BXXSABYI1 on the SM-A556B, A556EXXSABYI4 on the SM-A556E.
- Look at the build number in Settings > About phone > Software information. On a custom ROM, look at the baseband version there instead: the firmware in DeathUI's build number is not the one of your phone. If the fifth character from the end is B or a later letter, the phone cannot go back to that firmware, and this beta cannot be installed on it.


INSTALL

1. Flash the full stock firmware in Odin: BL, AP, CP and CSC, not HOME_CSC. Do it even if the phone already has that version, because DeathUI uses parts of it. Let the phone start once, up to the home screen.
2. In Download mode, flash "OrangeFox with Disabled VBMeta.tar" in Odin's AP slot. TWRP is in the same folder, and you need only one of them.
3. Start the recovery: with the cable connected, hold Volume Up and the Side key.
4. Once per phone, flash "Copy Partitions [LineageOS].zip" in the recovery. The other slot can be empty or hold an old firmware, and this copies yours to it. Do not change the slot after that: DeathUI is only in the slot in use.
5. Install DeathUI in one of these two ways:
   - In the recovery, flash the DeathUI zip itself, without extracting it: the whole zip is the installer. Use an SD card (exFAT, because the zip is larger than 4 GB) or ADB Sideload. It checks the phone and the images first, and changes nothing if something is wrong.
   - On a PC, extract the zip. In the recovery, choose Reboot, then Fastboot. Then open "Flash on Windows.bat" in "Fastboot Flashable Files", or run "Flash on Linux.sh" there with bash.
   Never use Install Image in the recovery for the system or vendor image. Its list has Super instead of these two, and writing there erases the layout of all system partitions. After that, only the stock firmware in Odin brings the phone back.
6. In the recovery, choose Format Data and type yes.
7. Restart to the system. The first start can take several minutes.


OPTIONAL

- Kernel: Thanatos 1.2.1, without root or with KernelSU Next and SUSFS. Flash one of the two in the recovery after the first start. Keep the recovery of this pack: with OrangeFox R12.0_8 this kernel has no Wi-Fi on the SM-A556B.
- Root: flash the KSU Next kernel, then install the app in "Useful APKs".
- Modules: they need the KSU Next kernel. Install them in its app, one at a time.
- "Updated OFox for Both Models.zip" updates an older OrangeFox or TWRP without a PC.


GOOD TO KNOW

- The build number of this version is DeathUI-REVIVED [A55X] [S741BXXS3AZK1] [BETA - BUILD 1].
- There are no updates over the air. The updater is switched off, so Settings has no Software update. New versions have to be flashed by hand.
- To go back to stock, flash the same stock firmware in Odin. This erases the phone again.
- SHA256SUMS.txt has the checksum of every file.
