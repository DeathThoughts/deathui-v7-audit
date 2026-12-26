#!/usr/bin/env python3
"""Slow the A55 down at the A55's own temperatures.

SamsungDeviceHealthManagerService holds the phone back when it gets warm. What it does at which temperature stands in a
policy, three encrypted files inside its APK, and Samsung puts in the ones of the phone that the system is made for. So
DeathUI 9 follows the policy of the Galaxy S26 FE. At 38 °C that one takes the graphics chip down to 509 MHz step by step.
The A55's own policy leaves it at its full 1300 MHz there and keeps at least 1152 MHz up to 45 °C.

This writes the A55's limits into the policy and gives it the A55's name, siop_a55x_s5e8845. The name is in the feature list
(a55_features.py), and it matters twice: the key of the three files is made from it, and the framework looks for "_a55x_" in
it to choose the limits of the first minutes, before this service runs. What One UI 9 added to the policy and has nothing to
do with the phone model stays.

Only the bytes of the three files and their checksums change. They keep their size, so everything else in the APK stays in
its place, Samsung's signature block and the compiled code too. The APK is pinned by its hash, before and after, and nothing
of Samsung's is in here but the A55's numbers.

    python3 afterlife/a55_heat.py --stock APK    compare the numbers below with the A55's own policy
"""
import argparse
import hashlib
import os
import re
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import apk  # noqa: E402

PATH = "/system/priv-app/SamsungDeviceHealthManagerService/SamsungDeviceHealthManagerService.apk"
BEFORE = "7a0fcd54afdd969235c1244a5a83d83af30dca138d8dbbc3ef62abf3c1d05152"
AFTER = "8cc4f8fc6d1bd0421155d6baf2387ddd4fbce1a67dcb21ebd15d9c7d46126a87"
DONOR, A55 = "siop_r14s_s5e9955", "siop_a55x_s5e8845"
MODEL = "assets/siop_model"  # the part that belongs to one phone model
SHARED = ("assets/siop_default", "assets/ssrm_default")  # the same for every phone with this One UI

AP, MODEM = "components/component[@name='AP']", "components/component[@name='CP']"
# What the donor's policy has and the A55's does not.
REMOVE = [
    "overheatcontrol/complex/EMR",
    AP + "/limiter[@name='NPUStateMax']",
    MODEM + "[@region='XSG']",
    MODEM + "[@region='KSA']",
    "scenarios/scenario[@name='DefaultLowHeatMode']",
    "scenarios/scenario[@name='LowTemp']",
]
# Where they differ: the A55's values. None takes one out. Temperatures are tenths of a degree, speeds are kHz.
CHANGES = {
    # When to dim the screen, warn and close apps. The A55 goes by three sensors: processor, skin, radio amplifier.
    "overheatcontrol/complex/LTB": {"formula": "AP*SKIN*PA", "temp": "500.470.490"},
    "overheatcontrol/complex/LCD": {"formula": "AP*SKIN*PA", "temp": "480.450.470"},
    "overheatcontrol/complex/GDMLTB": {"formula": "AP*SKIN*PA", "temp": "480.455.470"},
    "overheatcontrol/complex/GDM": {"formula": "AP*SKIN*PA", "temp": "460.435.450"},
    "overheatcontrol/complex/SS": {"formula": "AP*SKIN*PA", "temp": "615.560.640"},
    # The sensor that stands for the skin of the phone, and how it notices that somebody touches it for long. The donor also
    # asks a flicker sensor.
    "modelsettings/Skin": {"type": "LRP2"},
    "modelsettings/sensors/LTB_SENSOR": {"type": "PALM"},
    AP + "/limiter[@name='OverLimit']": {"value": "2400000:2208000:-1"},
    AP + "/limiter[@name='CPUFreqMax']": {"p": "50", "unit": "1000", "p_ratio": None,
                                          "min_high": "2208000:2016000:1824000:1632000",
                                          "min": "2016000:1824000:1632000:1440000"},
    AP + "/limiter[@name='GPUFreqMax']": {"p": "50", "min": "1300000:1152000:1152000:450000"},
    "components/component[@name='DISPLAY']/limiter[@name='Brightness']": {"value": "-1:215:172:126:101"},
    MODEM + "/limiter[@name='CpLowMode']": {"temp": "340:360:410:430"},
    MODEM + "/limiter[@name='NrCCDrop']": {"temp": "410:420"},
    MODEM + "/limiter[@name='SADisable']": {"temp": "410:440"},
    MODEM + "/limiter[@name='LteCCDrop']": {"temp": "430:450"},
    "scenarios/scenario[@name='Navigation']/limiter[@name='Brightness']": {"temp": "430:450:470", "value": "152:126:101"},
}
# The short full-speed moments: opening the keyboard or an app, a notification, a call, turning the screen on.
for moment in ("SIPStart", "AppStart", "Badge", "CallStart", "WakeUp"):
    CHANGES[f"scenarios/scenario[@name='{moment}']/limiter[@name='CPUFreqMax']"] = {"temp": "450:470", "value": "-1:2016000"}
    CHANGES[f"scenarios/scenario[@name='{moment}']/limiter[@name='GPUFreqMax']"] = {"temp": "450:470", "value": "-1:1152000"}


def crypt(direction, policy, data):
    """One of the encrypted files, read (-d) or made (-e). It starts with 16 bytes that are not secret, then comes AES."""
    key = hashlib.sha256(policy.encode()).hexdigest()
    done = subprocess.run(["openssl", "enc", direction, "-aes-256-cbc", "-K", key, "-iv", data[:16].hex()],
                          input=data[16:], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if done.returncode:
        raise ValueError(f"{policy} is not the key of this file: {done.stderr.decode(errors='replace').strip()[:200]}")
    return data[:16] * (direction == "-e") + done.stdout


def one(root, place):
    found = root.findall(place)
    if len(found) != 1:
        raise ValueError(f"expected {place} once in the policy, found it {len(found)} times")
    return found[0]


def change(text):
    """The donor's policy with the A55's limits, as long as before."""
    start = text.index(b"<siop_document>")
    root = ET.fromstring(text[start:])
    for place in REMOVE:
        gone = one(root, place)
        next(parent for parent in root.iter() if gone in list(parent)).remove(gone)
    for place, values in CHANGES.items():
        element = one(root, place)
        for name, value in values.items():
            if value is None:
                del element.attrib[name]
            else:
                element.set(name, value)
    new = text[:start] + ET.tostring(root)
    if len(new) >= len(text):
        raise ValueError("the policy does not fit into its place")
    return new + b" " * (len(text) - len(new) - 1) + b"\n"


def patch(data):
    """The APK with the A55's policy. Any other APK is refused."""
    if hashlib.sha256(data).hexdigest() != BEFORE:
        raise ValueError(f"{PATH}: this is not the app of the frozen image")
    new = swap(data)
    if hashlib.sha256(new).hexdigest() != AFTER:
        raise ValueError(f"{PATH}: the changed app is not the one that was checked: {hashlib.sha256(new).hexdigest()}")
    return new


def swap(data):
    new, left = bytearray(data), {MODEL, *SHARED}
    _, count, _, at = apk.find_eocd(data)
    for _ in range(count):  # the APK's directory
        flags, method, size, full = *struct.unpack_from("<HH", data, at + 8), *struct.unpack_from("<II", data, at + 20)
        lengths, header = struct.unpack_from("<HHH", data, at + 28), struct.unpack_from("<I", data, at + 42)[0]
        name = data[at + 46:at + 46 + lengths[0]].decode()
        if name in left:
            place = header + 30 + sum(struct.unpack_from("<HH", data, header + 26))
            if method or flags & 8 or size != full:
                raise ValueError(f"{name}: expected it to lie in the APK as it is")
            text = crypt("-d", DONOR, data[place:place + size])
            text = data[place:place + 16] + (change(text) if name == MODEL else text)
            made = crypt("-e", A55, text)
            if len(made) != size:
                raise ValueError(f"{name}: its size changed")
            new[place:place + size] = made
            for crc in (header + 14, at + 16):
                struct.pack_into("<I", new, crc, zlib.crc32(made))
            left.remove(name)
        at += 46 + sum(lengths)
    if left:
        raise ValueError(f"the APK has no {sorted(left)}")
    return bytes(new)


def own_policy(path):
    """The A55's policy in the APK of its own system. One UI 6.1 still had it as plain text."""
    with zipfile.ZipFile(path) as z:
        if MODEL in z.namelist():
            text = crypt("-d", A55, z.read(MODEL))
        else:
            text = z.read(f"res/raw/{A55}.xml")
    return ET.fromstring(text[text.index(b"<siop_document>"):])


def compare(path):
    """Refuse numbers that the A55's own policy does not have, and list what that one says besides."""
    root, wrong, seen = own_policy(path), [], set()
    for place in REMOVE:
        wrong += [f"{place}: the A55 has it" for _ in root.findall(place)]
    for place, values in CHANGES.items():
        element = one(root, place)
        seen.add(element)
        wrong += [f"{place}: {name} is {element.get(name)!r}, not {value!r}" for name, value in values.items()
                  if element.get(name) != value]

    def rest(element, place):
        for child in element:
            here = f"{place}/{child.tag}" + "".join(f"[{child.get(k)}]" for k in ("name", "region") if child.get(k))
            if child not in seen and child.attrib:
                print("  no rule:", here, {k: re.sub(r"\s+", " ", v) for k, v in child.attrib.items() if k != "name"})
            rest(child, here)
    rest(root, "")
    if wrong:
        raise ValueError("\n".join(wrong))
    print(f"the {sum(len(v) for v in CHANGES.values())} numbers are the A55's own")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stock", required=True, help="SamsungDeviceHealthManagerService.apk of the A55's own system")
    compare(ap.parse_args().stock)


if __name__ == "__main__":
    sys.exit(main())
