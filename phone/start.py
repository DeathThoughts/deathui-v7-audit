#!/usr/bin/env python3
"""Start the virtual Galaxy A55 of disk.py from one of its slots, and show what its test says.

The start files come from init_boot and vendor_boot of the chosen slot, where the phone's bootloader takes them too. The
first start stage is the phone's own: it finds super, maps the partitions and mounts them. The kernel is given on its
own, an Image with KernelSU, whose rights the test needs. No module of Samsung is loaded.

What the bootloader does besides is missing: it reads in slotinfo which slot to take, counts the failed starts and goes
back to the other slot. Here --slot decides.

Everything that Android writes goes to NAME.qcow2 and two small files beside the disk. --from starts with the state of
an earlier run.

With --recovery the slot's recovery starts instead of Android and runs the given script. It finds no screen here, so
its own program ends again and again, but its services work.
"""
import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / 'tools')]
import a55x_vendor_boot as images  # noqa: E402
import kernel_boot  # noqa: E402
import start_image  # noqa: E402

FIRST_STAGE_TARGET, HOOK = b'\0/system/bin/init\0', b'\0/metadata/stage2\0'
# The kernel leaves out messages when there are many, denials of SELinux too. The third word takes that limit away.
ARGUMENTS = ('console=ttyAMA0 printk.devkmsg=on sysctl.kernel.printk_ratelimit=0 rdinit=/init panic=-1 '
             'kernelsu.allow_shell=1')
# What the bootloader tells Android, as in the logs of the phones. With a vbmeta that switches the verification off, a
# phone does not have veritymode and the two about vbmeta.
BOOT = {'hardware': 's5e8845', 'serialno': 'VIRTUAL',
        'verifiedbootstate': 'orange', 'vbmeta.device_state': 'unlocked', 'vbmeta.avb_version': '1.1',
        'veritymode': 'enforcing', 'flash.locked': '0', 'force_normal_boot': '1', 'dynamic_partitions': 'true',
        'boot_devices': '4010000000.pcie'}
# As a USB disk it is called sda, like the storage of the phone. The SELinux labels of the partitions depend on that.
MACHINE = '''qemu-system-aarch64 -M virt,gic-version=3 -cpu cortex-a76 -smp 4 -m 3072M -nographic -no-reboot -nic none
-device qemu-xhci -device usb-uas,id=uas'''
# The stock kernel modules mii, usbnet and cdc_ether in /system_dlkm/lib/modules drive this card.
NETWORK = '-netdev user,id=net{} -device usb-net,netdev=net'
SHELL = ',hostfwd=tcp:127.0.0.1:{}-:5555'
# sda has the partitions, sdb and sdc have the first stage of the bootloader. Behind the first disk QEMU lists the last
# one before the others, so slot A's comes last here to be sdb.
DISKS = {'': 'phone.vmdk', '.fld_b': 'fld_b.img', '.fld_a': 'fld_a.img'}
# What the recovery's init gets, to run a script there.
RECOVERY_SERVICE = '''on boot
    start phonetest

service phonetest /system/bin/sh /phonetest/test.sh
    user root
    group root system
    seclabel u:r:recovery:s0
    disabled
    oneshot
'''
END = re.compile(r'@phone end|Kernel panic - not syncing|\] reboot: |no user-space daemon')
SHOWN = re.compile(END.pattern + '|@phone|Could not connect to first-stage')


def lay_over(folder, name, parent):
    """New files for everything that this run writes, and what QEMU has to know about them."""
    options = []
    for number, (suffix, image) in enumerate(DISKS.items()):
        overlay = folder / f'{name}{suffix}.qcow2'
        base, form = (f'{parent}{suffix}.qcow2', 'qcow2') if parent else (image, Path(image).suffix[1:])
        overlay.unlink(missing_ok=True)
        subprocess.run(['qemu-img', 'create', '-q', '-f', 'qcow2', '-b', base, '-F', form.replace('img', 'raw'),
                        overlay], check=True)
        options += ['-drive', f'file={overlay},if=none,id=disk{number},format=qcow2,cache=unsafe,discard=unmap,'
                    'detect-zeroes=unmap',
                    '-device', f'scsi-hd,bus=uas.0,lun={number},drive=disk{number},serial=phone{number},'
                               'logical_block_size=4096,physical_block_size=4096']
    return options


def partition(folder, overlay, name):
    """The content of a partition, as an earlier run left it."""
    first, size = json.loads((folder / 'layout.json').read_text())[name]
    copy = overlay.with_suffix('.partition')
    # This version of qemu-img counts from the start of the disk, not from where it begins to read.
    subprocess.run(['qemu-img', 'dd', '-O', 'raw', 'bs=1M', f'skip={first >> 20}', f'count={(first + size) >> 20}',
                    f'if={overlay}', f'of={copy}'], check=True)
    data = copy.read_bytes()[:size]
    copy.unlink()
    return data


def ramdisk(init_boot, vendor_boot, without, extra, script=None):
    """What the bootloader and the kernel make of the two images: the files of init_boot win."""
    files = {}
    for fragment in images.parse_image(vendor_boot).fragments:
        # Kind 2 is the recovery itself. The modules are for the phone's hardware.
        if fragment.kind != 2 or script:
            files |= {name: entry for name, entry in images.fragment_files(fragment).items()
                      if not re.match(r'(first_stage_ramdisk/)?(lib|vendor)/(modules|firmware)', name)}
    files |= start_image.read(init_boot)
    for name in without:
        del files[name]
    for name, path in extra:
        files[name] = images.CpioEntry(0o100750, Path(path).read_bytes())
    init = files['init']
    if init.data.count(FIRST_STAGE_TARGET) != 1:
        raise ValueError('the first start stage does not look as expected')
    if script:
        functions = (HERE / 'functions.sh').read_bytes()
        files |= {'phonetest': images.CpioEntry(0o040755, b''),
                  'phonetest/test.sh': images.CpioEntry(0o100755, script.read_bytes()),
                  'phonetest/functions.sh': images.CpioEntry(0o100644, functions),
                  'system/etc/init/phonetest.rc': images.CpioEntry(0o100644, RECOVERY_SERVICE.encode())}
    else:
        files['init'] = images.CpioEntry(init.mode, init.data.replace(FIRST_STAGE_TARGET, HOOK))
    return kernel_boot.archive([(name, entry.mode, entry.data, (0, 0)) for name, entry in sorted(files.items())])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('name', help='name of this run')
    parser.add_argument('--disk', type=Path, required=True, help='folder of disk.py')
    parser.add_argument('--kernel', type=Path, required=True, help='Image of a kernel with KernelSU')
    parser.add_argument('--slot', choices=('a', 'b'), default='a')
    parser.add_argument('--argument', default='', help='a word for the script, as ro.boot.phonetest; update-test.sh '
                                                       'wants the name of a package')
    parser.add_argument('--from', dest='parent', help='name of the run whose disk state to start with')
    parser.add_argument('--without', action='append', default=[], metavar='FILE', help='leave out of the ramdisk')
    parser.add_argument('--with', dest='extra', action='append', default=[], metavar='FILE=PATH',
                        type=lambda text: text.split('=', 1), help='put into the ramdisk')
    parser.add_argument('--boot', action='append', default=[], metavar='NAME=VALUE',
                        type=lambda text: text.split('=', 1), help='another value from the bootloader, or none at all')
    parser.add_argument('--recovery', type=Path, metavar='SCRIPT', help='start the recovery and run this script there')
    parser.add_argument('--network', action='store_true', help='add a network card; this computer is 10.0.2.2 there')
    parser.add_argument('--shell', type=int, nargs='?', const=5555, metavar='PORT',
                        help='for a disk with shell.sh: a network, with a way in for shell.py on this port of this computer')
    parser.add_argument('--seconds', type=int, default=900)
    parser.add_argument('--level', type=int, default=5, help='kernel messages to log, 7 shows those of init and SELinux')
    args = parser.parse_args()

    overlay, log, initrd = (args.disk / f'{args.name}.{kind}' for kind in ('qcow2', 'log', 'ramdisk'))
    disks = lay_over(args.disk, args.name, args.parent)
    start_files = (partition(args.disk, overlay, f'{name}_{args.slot}') for name in ('init_boot', 'vendor_boot'))
    initrd.write_bytes(ramdisk(*start_files, args.without, args.extra, args.recovery))
    boot = {**BOOT, **json.loads((args.disk / 'identity.json').read_text()), 'slot_suffix': f'_{args.slot}',
            'phonetest': args.argument or 'none', **dict(args.boot)}
    if args.recovery:
        del boot['force_normal_boot']
    command_line = ' '.join([ARGUMENTS, f'loglevel={args.level}',
                             *(f'androidboot.{name}={value}' for name, value in boot.items() if value)])
    network = NETWORK.format(SHELL.format(args.shell) if args.shell else '') if args.network or args.shell else ''
    machine = [*MACHINE.split(), *network.split(), *disks, '-kernel', args.kernel, '-initrd', initrd,
               '-append', command_line]
    began, shown = time.monotonic(), 0
    with log.open('wb') as output:
        process = subprocess.Popen(machine, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT)
    try:
        while True:
            over = process.poll() is not None or time.monotonic() - began > args.seconds
            text = log.read_text(encoding='utf-8', errors='replace').replace('\r', '')
            text = text[:text.rfind('\n') + 1]
            for line in text[shown:].splitlines():
                if SHOWN.search(line):
                    print(line[:1500], flush=True)
            shown = len(text)
            if over or END.search(text):
                break
            time.sleep(1)
        # The test writes everything back and turns the machine off by itself.
        if '@phone end' in text:
            process.wait(30)
    except subprocess.TimeoutExpired:
        pass
    finally:
        process.kill()
        process.wait()
        initrd.unlink()
    print(f'{args.name}: {time.monotonic() - began:.0f} s, the whole log is {log}')
    sys.exit('@phone end' not in text)


if __name__ == '__main__':
    main()
