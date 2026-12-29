# Testing DeathUI 9 without a phone

The testers are far away, and every wrong guess costs them a flash. On 28 December 2026 the maintainer asked that the
way these tests are done stays here, so that any later session can do the same without finding it out again.

The rule behind it: a cause, a repair or a command for testers goes out only after it ran somewhere. That same day an
answer about [updates](OTA.md) that was only reasoned had three faults, and each one showed as soon as it was tried.

## Which test answers which question

| Question | Test |
| --- | --- |
| What happened on a tester's phone? | The logs that are already here. They are private and not in this repository. Ask for a new one only when they do not have the answer |
| Does our system ask the A55 for something that it does not have? How does Samsung do it on the A55 itself? | The artifacts of `deathui9-hardware-audit.yml`: names, numbers and hashes of the A55's own systems next to ours |
| May this program do that? Which label does a device get? | [The compiled SELinux policy](#selinux), seconds |
| Does a kernel start, and does it take the stock modules? | `tools/kernel_boot.py`, about a minute for each model ([kernel](A55X-KERNEL.md)) |
| Does Android start? Does an update install? What does the ROM's own code do? | [The virtual phone](#the-virtual-phone), two minutes until the test runs |
| How does a page of Settings look, and what do its buttons do? | [`page.py`](#the-page-for-updates) in a virtual phone that stays on, 20 seconds for each try |
| Does a zip install in our recoveries? | `pack/try_install.py`, on an arm64 machine such as a runner of Actions |
| Does changed Java code pass the phone's compiler? | `afterlife/check_art.py`, ten minutes |
| Will a workflow pass? | Its steps, run here one after the other in a fresh clone. Collect every error, repair them together, push once |

For all of them:

- **Look into the ROM, not into AOSP.** Samsung changes AOSP. Its `update_engine` copies partitions that the one of
  AOSP leaves alone, for example.
- **Test one thing at a time,** and next to it something that has to fail. A test that cannot fail shows nothing.
- **Say how it was tested.** "Runs on the virtual phone" is not "works on the phone", see
  [the last section](#what-only-a-phone-can-show).
- Images, disks and logs of these tests hold files of Samsung. They never go into this repository or an Actions
  artifact.

## The virtual phone

An emulated ARM machine with a disk like the A55's: both slots, `super` with the partitions in their real places and
its end lent to `/data`, the bootloader's first stage on disks of its own, our recovery, the stock start files, the
ROM's `system`. The phone's own first start stage finds and mounts it all. After that Android runs with its real
services and SELinux enforcing, and a script of ours tests something in it.

Setup, as root on Ubuntu 24.04. The files need 16 GB of space while they unpack, and the token of `gh` has to reach
this repository and the private `DeathThoughts/deathui-a55-integration`:

```sh
apt-get install -y qemu-system-arm qemu-utils erofs-utils f2fs-tools gcc-aarch64-linux-gnu lz4 jq
phone/fetch.sh work                # the files of the SM-A556B; for the other model: phone/fetch.sh work-e SM-A556E
```

### A test of your own

```sh
cat > my-test.sh <<'EOF'
. /metadata/test/functions.sh
say "build $(getprop ro.build.display.id), SELinux $(getenforce)"
finish "done"
EOF
phone/disk.py --system work/system.img --vendor work/vendor.img --stock work/stock --recovery work/orangefox.img \
    --script my-test.sh --output work/disk
phone/start.py first --disk work/disk --kernel work/Image
```

The disk takes 15 seconds. `start.py` prints the lines of `say` and ends when the script does. The script runs as root
with the rights of the root driver, and it can start services with `start NAME`. `--files FOLDER` puts more files next
to it in `/metadata/test`. Zygote and the apps are not started: there is no screen and no key hardware for them.

### The ROM's own Java code

It runs there too, with the real framework and the real properties, in 10 to 16 seconds for each start. Reflection
saves the stubs. This asks Samsung's feature list:

```sh
cat > Show.java <<'EOF'
public class Show {
    public static void main(String[] arguments) throws Exception {
        Class<?> features = Class.forName("com.samsung.android.feature.SemFloatingFeature");
        Object all = features.getMethod("getInstance").invoke(null);
        System.out.println("@phone " + features.getMethod("getString", String.class).invoke(all, arguments[0]));
    }
}
EOF
cat > java-test.sh <<'EOF'
. /metadata/test/functions.sh
CLASSPATH=$files/classes.dex app_process64 /system/bin Show SEC_FLOATING_FEATURE_LCD_CONFIG_HFR_MODE
finish "exit $?"
EOF
mkdir -p files
curl -fsSLo r8.jar "$(jq -r '.tools[0].url' afterlife/pins.json)"
javac --release 17 Show.java
java -cp r8.jar com.android.tools.r8.D8 --min-api 36 --output files Show.class
phone/disk.py --system work/system.img --vendor work/vendor.img --stock work/stock --recovery work/orangefox.img \
    --script java-test.sh --files files --output work/java-disk
phone/start.py java --disk work/java-disk --kernel work/Image
```

The `product` partition is empty on this disk. So the settings that the phone's own overlays make there are missing,
such as the place of the camera hole.

### An update

This installs BUILD 3 over BUILD 1 as Android does it, see [updates](OTA.md):

```sh
phone/start_image.py work/stock/init_boot.img work/lineage-init_boot.img init_boot.img
phone/update.py BUILD-1.img --zip DeathUI-9-Revived-Update-to-BUILD-3.zip --whole init_boot=init_boot.img \
    --output updates/build3
phone/disk.py --system BUILD-1.img --vendor work/vendor.img --stock work/stock --recovery work/orangefox.img \
    --files updates --output work/disk
phone/start.py a --disk work/disk --kernel work/Image --argument build3        # installs it, 7 to 10 minutes
phone/start.py b --disk work/disk --kernel work/Image --from a --slot b        # starts the other slot, 5 minutes
```

`update.py --trial` makes up a change for any system image, and `--wrong-base` makes a package that has to be refused.

### A phone that stays on

Each start takes one to two minutes. For many small tries the phone can stay on, and `shell.py` is a root shell in it:

```sh
mkdir work/shell && cp libksud.so work/shell/ksud
phone/disk.py --system BUILD-4.img --vendor work/vendor.img --stock work/stock --recovery work/orangefox.img \
    --script phone/shell.sh --files work/shell --data 1536 --output work/shell-disk
phone/start.py one --disk work/shell-disk --kernel work/Image --shell --seconds 20000 > work/one.txt &
echo 'getprop ro.boot.slot_suffix; dmctl list devices' | phone/shell.py run
phone/shell.py off
```

It is ready when `work/one.txt` says so. `libksud.so` comes out of the app of the kernel's root. With it a script can take
the rights of an app, as SELinux sees them: `/data/adb/ksu/bin/su -Z u:r:system_app:s0 1000 -c '...'`. A second phone can run
at the same time with another port: `--shell 5556`, and `PHONE_PORT=5556` in front of `shell.py` and `page.py`.

### The page for updates

`page.py` opens a page of the Settings app in that phone, presses its buttons and draws it into pictures. The framework, the
app, its resources and the fonts are the ROM's own, and the page runs in the rights of Settings. There is no system server and
no window, so a dialog does not show. It leaves `InputChannel is not initialized` in the output.

This makes a build with a throwaway key, a made-up next one, and the packages for the way there and back. `BUILD-4.img` is at
first a copy of the Beta 1 image, from `pack/fetch.sh` or `pack/patch_system.py`:

```sh
openssl req -x509 -newkey rsa:2048 -nodes -sha256 -subj '/CN=Throwaway test key' -keyout test.key -out test.crt
pack/build_image.sh BUILD-4.img work/build-4 test.crt        # a quarter of an hour
cp --sparse=always BUILD-4.img BUILD-5.img
phone/next_build.py BUILD-5.img experimental
echo 'en A made-up change' > notes.txt
for way in '4 5' '5 4'; do
    set -- $way
    python3 pack/make_channel.py --old BUILD-$1.img --new BUILD-$2.img --key test.key --certificate test.crt \
        --start-image SM-A556B=init_boot-b.img SM-A556E=init_boot-e.img --notes notes.txt \
        --page https://github.com/DeathThoughts --packages https://10.0.2.2:8443/releases/download --output work/to-$2
done
mkdir work/server && mv work/to-*/* work/server/
phone/over_the_air.py work/server &
```

Then the page can go from BUILD 4 to BUILD 5 in a phone that stays on:

```sh
cat > install.txt <<'END'
tap Experimental
until OFFER 60
draw offer
tap Download and install
until READY|FAILED 1200
draw ready
END
phone/page.py install.txt --server work/server --pictures work/pictures --seconds 1300 \
    --build work/build-4/out --tools work/build-4/jars --core work/build-4/core
phone/shell.py off
phone/start.py two --disk work/shell-disk --kernel work/Image --shell --seconds 20000 --from one --slot b > work/two.txt &
```

With `--new` the page and `afterlife/update.sh` of the working copy lie over those in the ROM, after
`afterlife/build.py --page` has made them (30 seconds). So a change shows without a new image. `height=3200` makes the screen
longer, because `tap` only finds what is on it. `night=1`, `lang=pt-BR` and `font=1.3` change the look, and `show state=FAILED
trouble=NO_ROOM` puts the page into a state that is hard to reach.

Other pages work as well, the main screen of Settings among them: `--page com.android.settings.homepage.TopLevelSettings`. On 29
December 2026 its picture showed that our row there had no place for the dot of a new update. Nothing before had shown that. The
test says of every app that it is installed, so rows show there that a phone would hide.

`leave` goes away from the page and counts the animations before and after. One that goes on costs battery, and the first
version of the updates page had one. Notifications and jobs are printed. `background started`, `background daily` and `background follow` run what the updates do
without their page, for example with `--page com.deathui.afterlife.settings.AfterlifeFragment`.

### A file for a tester

What goes to a tester runs here first, in the same words. `phone/slot-test-check.sh` is the example: it starts the
script of the [update test](OTA.md#the-file-for-one-tester) as a tester does, before and after the restart, and checks
that no file of `/data` changed.

```sh
mkdir -p tester
phone/make_slot_test.py BUILD-1.img DeathUI-9-Revived-Update-to-BUILD-3.zip work/lineage-init_boot.img \
    --stock SM-A556B=work/stock --stock SM-A556E=work-e/stock --output tester/DeathUI-9-Slot-Test.sh
phone/disk.py --system BUILD-1.img --vendor work/vendor.img --stock work/stock --recovery work/orangefox.img \
    --script phone/slot-test-check.sh --files tester --data 1536 --output work/tester-disk
phone/start.py grow --disk work/tester-disk --kernel work/Image --argument grow
phone/start.py install --disk work/tester-disk --kernel work/Image --argument install --from grow
phone/start.py after --disk work/tester-disk --kernel work/Image --argument after --from install --slot b
```

The other words that it takes stand at its top: phones that have to be refused, a script that dies, a power cut.

- `disk.py --flashed-with fastboot` makes a phone that got DeathUI from a PC. Without it the phone got the zip in the
  recovery. The two have their free room in `super` at different places, so an update has to be tried on both.
- `disk.py --grown` lets the files of `/data` also lie in the part that the ROM borrows from `super`.
- With the program of a root app in the folder of `--files`, as `ksud`, the script starts like the tester's command: the
  shell user asks for root with `su`. The kernel has to have the same root.
- `start.py --boot NAME=VALUE` changes what the bootloader says: a phone that does not fit with `em.model=SM-A556E` on a disk of
  the other model, a phone with a disabled vbmeta with `veritymode=`, `vbmeta.device_state=` and
  `vbmeta.avb_version=`.
- `start.py --recovery SCRIPT` starts the recovery of the slot instead of Android and runs the script there.
  `phone/recovery-slot.sh` presses the slot button like that. TWRP has no `bootctl`: take the one of OrangeFox and add
  `--with system/bin/bootctl=FILE`. `phone/recovery-zip.sh` with `--with phonetest/test.zip=FILE` installs a zip and
  compares the firmware of both slots before and after it.

### What the bootloader makes of it

The virtual phone begins at the kernel. What the A55's own bootloader does with the slots after that start can be asked
too, because the slot code of its main part runs as a normal program:

```sh
phone/bootloader_slots.py BL_A556BXXSABYI1_....tar.md5 work/tester-disk --after install
phone/bootloader_slots.py BL_A556BXXSABYI1_....tar.md5 work/tester-disk --after install --android fails
```

The BL file is a part of the firmware (Samfw has it), and it stays out of this repository. The tool knows the
bootloaders of `A556BXXSABYI1` and `A556EXXSABYI4` and refuses others, because their functions can lie elsewhere. It
needs `lz4`, `gcc-aarch64-linux-gnu` and `qemu-user-static`. What it found is in
[the page about updates](OTA.md#what-the-bootloader-does-with-slot-b).

### When something fails

The whole log is in `NAME.log` beside the disk.

- `--level 7` also logs what `init` does and what SELinux denies. Without it a start that hangs looks silent.
- `--without FILE` and `--with FILE=PATH` change the first files that the kernel gets. They show whether a file is the
  cause before anything is built: this is how the old `snapuserd` of the recoveries was found.
- `--from NAME` starts with the disk of an earlier run, so a slow first part runs only once.
- At most two machines at a time on four processors. More only makes all of them slower.

## SELinux

Searching the `.cil` files misses rules, because the vendor's rules name the types with a version. Compile the policy
as `init` does and ask the result:

```sh
apt-get install -y secilc setools
mkdir -p mnt/system mnt/vendor
mount -o loop,ro work/system.img mnt/system && mount -o loop,ro work/vendor.img mnt/vendor
phone/policy.py mnt/system mnt/vendor --output policy
/usr/bin/python3.12 /usr/bin/sesearch -A -s update_engine -c blk_file -p write policy
phone/policy.py mnt/system mnt/vendor --label /dev/block/sda20 /dev/block/platform/13500000.ufs/by-name/dtbo_a \
    /dev/block/by-name/dtbo_a
```

The last command gives the label of a device from its name and its links. The storage of the phone is `sda`, and the
result depends on that: as `nvme0n1p20` the same partition gets another label.

## Traps

Each of these took time once:

- **Android's shell is mksh.** It has aliases such as `hash`, `type`, `stop` and `login`, and a function with one of
  these names never runs. A test in `tests/test_phone.py` looks for them.
- **Its numbers have 32 bits.** `$((818688 * 4096))`, the bytes of a `/data` of 3 GB, is negative there, and a check of
  ours said yes to a phone that it has to refuse. The tests passed, because `bash` has 64 bits. They use `mksh` now where
  it is installed. Count in KiB or in blocks.
- **Its tools are toybox and not GNU.** `nsenter`, for example, needs `--` before the command, or it takes the options
  of the command for its own.
- **A check that has never failed proves nothing.** Toybox's `diff` writes `+line` and not `> line`, so a check that
  looked for `>` called every slot unchanged. Let a check see a change once before you believe it.
- **No denial of SELinux in `dmesg` proves nothing either.** `keystore2` fails again and again on the virtual phone, and
  its messages push the older ones out of the kernel log within a minute. An update that seemed to have no denial had
  only lost them. Count them in `NAME.log` after a start with `--level 7`, and provoke one first, for example with
  `/data/adb/ksu/bin/su -Z u:r:system_app:s0 1000 -c 'ls /data/vendor'`.
- **A copy brings its state along.** The engine copies the bootloader from slot A byte for byte, and that was the
  fault: the copy says that it has started before, so the bootloader does not watch over it. Ask what a copied part
  knows about itself.
- **One real phone is one kind of phone.** The first disk was made like the one phone whose log was here, and that one
  was flashed with `fastboot`. Most people use the zip, and their `super` looks different.
- **A virtual phone that is simpler than the real one passes too easily.** Before a tester gets something that writes
  to a phone, read the logs of real phones next to those of the virtual one. That is how the borrowed part of `/data`
  and the two extra disks were found.
- **Labels of files that we add.** A file without the right SELinux label makes `apexd` or `init` give up, with a
  message that names another reason.
- **The disk has to be `sda`.** With an NVMe disk everything starts too, but the partitions get other labels, and a
  test of rights says nothing about the phone.
- **`update_engine` waits** until `sys.boot_completed` is set and `vdc checkpoint commitChanges` ran. Before that it
  answers "Already processing an update".
- **The hash of an image is the proof.** An update that reports success and a system that starts can still differ.
- **A green run in Actions is no start.** A kernel passed there and stopped in the emulator.

## What only a phone can show

Nothing here has the first stages of Samsung's bootloader, key hardware, modem, Wi-Fi, Bluetooth, sensors, cameras or a
screen. So these stay open until a tester has tried them: whether the other slot starts at all, PIN, fingerprint and
encryption, sound, calls, pictures, speed and battery. In a request to a tester say what to do, what should happen, how to get back, and
which log to send when it does not.
