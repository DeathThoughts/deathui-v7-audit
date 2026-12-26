DeathUI 9: Revived
One UI 9 and Android 17 for the Galaxy A55 5G, SM-A556B and SM-A556E.

This is the public release. It has Afterlife, a page in Settings with switches for things that Samsung hides or does not allow. All switches are off at first.

What was tried on phones: BUILD 1 runs on both models. This is BUILD 2. It repairs Bluetooth headphones and USB devices, and it gives One UI and the Wi-Fi the settings of the A55 instead of those of the Galaxy S26 FE. No phone has run it yet. If the installer or anything else gives you trouble, tell us what it says.

If the phone has DeathUI 9 now, go to UPDATE. The next two parts are for a phone with the stock firmware or another ROM.


BEFORE YOU START

- Installing erases the phone and trips Knox for good. Samsung Wallet payments and Secure Folder stop working, even if you go back to stock later. The bootloader has to be unlocked, and you flash at your own risk.
- The phone needs this stock firmware first: A556BXXSABYI1 on the SM-A556B, A556EXXSABYI4 on the SM-A556E.
- Look at the build number in Settings > About phone > Software information. On a custom ROM, look at the baseband version there instead: the firmware in DeathUI's build number is not the one of your phone. If the fifth character from the end is B or a later letter, the phone cannot go back to that firmware, and DeathUI 9 cannot be installed on it.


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
7. Restart to the system. The first start can take several minutes, and apps can feel slower until the phone has been charging and idle for a while, because it has to compile the changed parts of the system itself.


UPDATE

From BUILD 1 you do not need this zip. There is a small one of about 8 MB, DeathUI-9-Revived-Update-BUILD-1-to-2.zip. If the phone has root, turn off SUSFS first and restart once. Then flash the small zip in the recovery and restart to the system. Do not choose Format Data. The first start takes longer than usual, as in step 7 of INSTALL. This happens only once.

From Beta 1 or an Experimental version:

1. Copy what you cannot lose to a PC or an SD card.
2. If the phone has root, turn off SUSFS and all modules in the KernelSU Next app and restart once. With SUSFS on, a phone crashed on its way to the recovery and ended in Android again. Without modules it is clear what comes from this version.
3. Flash this zip in the recovery or from a PC, as in step 5 of INSTALL. You do not need the other steps.
4. Do not choose Format Data. Your apps and files stay, and so do the kernel, the recovery and root.
5. Restart to the system. The first start takes longer than usual, as in step 7 of INSTALL. This happens only once.

To go back to Beta 1, tap Turn everything off in Afterlife and flash the Beta 1 zip the same way, without Format Data. Did you use Dual Messenger for every app, or Several users? Then first save what you need from the clones and the users, and delete them: Beta 1 deletes the clones that Samsung does not allow, with their data, and has no page for users.


AFTERLIFE

- It is in Settings, right below Advanced features. The search in Settings finds its switches too.
- Turn on one switch at a time, and use the phone for a while before the next one. If something goes wrong, you know which one it was.
- Network speed works on a phone. The other switches were only checked on a computer, so tell us which ones work for you and which do not.
- Most switches work at once, or the next time you open an app. If the Apply row is not greyed out, tap it: it restarts only what the change needs.
- The greyed out switches are not in this version.
- If two starts in a row do not finish, the third one turns the switches off by itself. A start is finished when Android has been running for a minute. If the phone hangs, hold the Side key and Volume Down until the screen goes off, and it starts again.
- Safe mode turns the switches off too. Both ways leave Hold 120 Hz, Outdoor mode and Network speed as they are, because these three are normal Android settings.
- Call recording: the law about it differs by country. In some countries everyone in the call has to agree. Check what applies to you before you use it.


OPTIONAL

- Kernel: Thanatos 1.2.1, without root or with KernelSU Next and SUSFS. Flash one of the two in the recovery after the first start. Keep the recovery of this pack: with OrangeFox R12.0_8 this kernel has no Wi-Fi on the SM-A556B.
- Root: flash the KSU Next kernel, then install the app in "Useful APKs".
- Modules: they need the KSU Next kernel. Install them in its app, one at a time. There is a newer LSPosed than the Vector in this pack, and a note in "Useful Modules" says where to get it.
- Leave SUSFS off in the KernelSU Next app: a phone crashed at three restarts in a row with it.
- "Updated OFox for Both Models.zip" updates an older OrangeFox or TWRP without a PC.


GOOD TO KNOW

- The build number of this version is DeathUI-REVIVED [A55X] [S741BXXS3AZK1] [STABLE - BUILD 2].
- If the phone does not start any more, choose Format Data in the recovery. That erases the phone. If it still does not start, go back to stock.
- To go back to stock, flash the same stock firmware in Odin. This erases the phone again.
- Bluetooth headphones: the processor encodes the sound for them, because they stayed silent when the audio chip of the phone did it. In Developer options this is the switch Disable Bluetooth A2DP hardware offload, and it is on from the start. If your headphones are silent, look there: the phone keeps what you chose before this version. The way over the chip has a fix now, but nobody has heard it on a phone yet. To help, turn the switch off, play music, and tell us if you hear it.
- When you turn Developer options off, Android wants to restart the phone because of that switch. The switch stays on, and the headphones keep working.
- USB devices: Samsung's protection works again. After a restart, unlock the phone once before you use USB, also with a PC. Plug in new devices while the phone is unlocked: with a locked screen they get power and nothing else.
- Knox Guard is out. It is Samsung's remote lock for phones that are paid in instalments, and it could not run here: the A55 does not have the part that this version of it needs.
- There are no updates over the air. The updater is switched off, so Settings has no Software update. New versions have to be flashed by hand.
- SHA256SUMS.txt has the checksum of every file.
