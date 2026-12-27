#!/usr/bin/env python3
"""Assemble the system image with Afterlife from the frozen Beta 1 image and the patched artifacts.

Everything in the image stays byte-for-byte the same except:
  * framework.jar, services.jar, knoxsdk.jar, SecSettings.apk and MultiSoundSetting.apk, replaced
    by the patched ones (apk.py made them: hook rules applied, the page and hook dexes added, the
    APK signing block kept);
  * the two compile profiles that name methods of those jars by number, replaced by the ones that
    check_art.py made again. With the old ones the phone would compile other methods than it should;
  * the audio policy library, which now tells the A55's driver about Bluetooth headphones with the
    names that this driver knows (bt_audio.py);
  * the AI service, which no longer offers what needs a model for the donor's chip (a55_ai.py). Both stay
    where they are: only the pieces with a difference are written;
  * the list of what the phone can do, which described the donor's hardware (a55_features.py), with two new files next to
    it: one for the covers of the A55, one that turns files over Bluetooth on again;
  * one new package with the A55's Wi-Fi settings, which the port had lost (a55_wifi.py);
  * the two build.props, whose build number becomes the one below and whose version is
    bumped, so that Android treats the swap as an update without a wipe (see VERSION_LINES),
    and a few more defaults in the system's (see DEFAULTS);
  * the pre-compiled code of the framework and of the two apps (oat/arm64/vdex), removed so the
    phone recompiles the changed code from its new dexes on first boot. The freed blocks take the
    bigger new files, so the image keeps its exact size (erofs.Graft, proven in grafttest);
  * the two apps of Knox Guard, removed. One dies at every start on the A55, the other only watches
    over it, and hooks.txt keeps their service from starting;
  * the placeholder of that AI model, removed. The Galaxy Store put 1.5 GB in its place, for nothing.

This touches the boot path, so it refuses if any expected file or string is missing rather than
guess. It does not flash anything; it writes a new image file for the pack to install.
"""
import argparse
import hashlib
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import a55_ai  # noqa: E402
import a55_features  # noqa: E402
import a55_wifi  # noqa: E402
import bt_audio  # noqa: E402
import erofs  # noqa: E402

SYS = "/system"
REPLACE = {
    "framework.jar": SYS + "/framework/framework.jar",
    "services.jar": SYS + "/framework/services.jar",
    "knoxsdk.jar": SYS + "/framework/knoxsdk.jar",
    "SecSettings.apk": SYS + "/priv-app/SecSettings/SecSettings.apk",
    "MultiSoundSetting.apk": SYS + "/priv-app/MultiSoundSetting/MultiSoundSetting.apk",
    "boot-image.prof": SYS + "/etc/boot-image.prof",
    "services.jar.prof": SYS + "/framework/services.jar.prof",
}
# Pre-compiled code to drop so the new dexes are recompiled on first boot.
REMOVE_DIRS = [SYS + "/framework/arm64", SYS + "/framework/oat", SYS + "/priv-app/SecSettings/oat",
               SYS + "/priv-app/MultiSoundSetting/oat"]
REMOVE_APPS = [SYS + "/priv-app/KnoxGuard", SYS + "/priv-app/SIAAgent", SYS + "/app/VisionModel-Stub"]

DISPLAY_ID = "DeathUI-REVIVED [A55X] [S741BXXS3AZK1] [STABLE - BUILD 2]"
DONOR = "S741BXXS3AZK1"
# Goes up with every build that changes an app or the framework, or a phone with the build before keeps what it read from
# that one.
REVIVED = DONOR + ".rev4"
# The lines that make it an update. The package manager compares the fingerprints and reads the apps again, and the search
# of Settings compares the incremental and indexes the new page. init makes ro.build.fingerprint out of the incremental.
# ro.build.PDA has the same text and stays: Knox, DualDAR and the themes take that one apart like a Samsung version.
VERSION_LINES = {
    SYS + "/build.prop": ["ro.system.build.fingerprint", "ro.system.build.version.incremental", "ro.build.version.incremental"],
    SYS + "/system_ext/etc/build.prop": ["ro.system_ext.build.fingerprint", "ro.system_ext.build.version.incremental"],
}
# Bluetooth headphones stay silent on both models when the audio chip encodes for them, and the Bluetooth app chooses the
# chip for SBC, aptX and SSC. This is the switch "Disable Bluetooth A2DP hardware offload" of the developer options, turned
# on: the app and its native library read it and then encode everything themselves, as they always do for AAC. It is only a
# default. Whoever used the switch keeps their own value, and it still works in both directions.
#
# With the motion smoothness on Adaptive the screen changes between 60 and 120 Hz. On this kind of panel the eye can see that
# in the dark, so One UI stays at 120 Hz below a brightness or a light around the phone, and again in bright sun. The limits
# are built into framework.jar, and ours has those of the donor's screen (89,91 and 260,2500). It asks these two properties
# first. The values are from the A55's own One UI 9 (EZJ1). Only the system server can read them, and only it needs them.
#
# The Bluetooth module of One UI 9 takes some settings from the product partition, and the phone's is from One UI 7. There the
# version that the phone tells other devices has another name, and the option to turn Bluetooth on again the next day did not
# exist, so Settings hides it. Both values are from EZJ1's product partition.
DEFAULTS = {
    "persist.bluetooth.a2dp_offload.disabled": "true",
    "persist.dm.passive.display_brightness": "84,84",
    "persist.dm.passive.ambient_brightness": "200,3500",
    "bluetooth.device_id.version": "0x0201",
    "bluetooth.server.automatic_turn_on": "true",
}

# BUILD 1 has the two build.prop in the first blocks of the largest free place, and framework.jar right behind them. They need
# one block more now. So they go in after the big files, and these blocks stay empty. Otherwise every big file moves on by a
# block, and the update zip from BUILD 1 has to carry all of them: 95 MB instead of 8.
HOLD = 4


def new_props(path, text):
    """A build.prop with the bumped version. The system's also gets the new build number and the defaults."""
    def change(name, new):
        nonlocal text
        text, hits = re.subn(rf"(?m)^{re.escape(name)}=(.*)$", lambda line: f"{name}={new(line[1])}", text)
        if hits != 1:
            raise ValueError(f"{path}: expected {name} once, found it {hits} times")

    def bump(value):
        if value.count(DONOR) != 1 or REVIVED in value:
            raise ValueError(f"{path}: this is not the version of Beta 1: {value}")
        return value.replace(DONOR, REVIVED)
    for name in VERSION_LINES[path]:
        change(name, bump)
    if path == SYS + "/build.prop":
        change("ro.build.display.id", lambda old: DISPLAY_ID)
        for name, value in DEFAULTS.items():
            if re.search(rf"(?m)^{re.escape(name)}=", text) or not text.endswith("\n"):
                raise ValueError(f"{path}: no place for {name} at its end")
            text += f"{name}={value}\n"
    return text


def build(image_path, artifacts, keep_precompiled=False):
    g = erofs.Graft(image_path)

    # Each file gets its place in the order of these calls: the big ones first, and in the order of BUILD 1 (see HOLD).
    for fname, path in REPLACE.items():
        src = os.path.join(artifacts, fname)
        if not os.path.exists(src):
            raise FileNotFoundError(f"missing artifact {src}")
        g.replace(path, open(src, "rb").read())
        print(f"   replace {path}  <- {fname} ({os.path.getsize(src)} bytes)")
    written = {path: new_props(path, g.image.read(path).decode("utf-8")).encode("utf-8") for path in VERSION_LINES}
    written[a55_features.PATH] = a55_features.patch(g.image.read(a55_features.PATH))
    for path, data in written.items():
        g.replace(path, data)
        print(f"   change  {path}")
    for part in (bt_audio, a55_ai):
        g.edit(part.PATH, part.patch(g.image.read(part.PATH)))
        print(f"   change  {part.PATH}, in its place")
    for path, data, like in ((a55_features.COVERS_PATH, a55_features.covers(), a55_features.COVERS_LIKE),
                             (a55_features.INIT_PATH, a55_features.init(), a55_features.INIT_LIKE),
                             (a55_wifi.PATH, a55_wifi.build(g.image.read(a55_wifi.MODEL)), a55_wifi.MODEL)):
        g.add(path, data, like)
        written[path] = data
        print(f"   add     {path}")

    for p in REMOVE_APPS:
        g.remove(p)
        print(f"   remove  {p}")

    if not keep_precompiled:
        for p in REMOVE_DIRS:  # stale compiled code next to a changed file is the one thing that must not stay
            g.remove(p)
            print(f"   remove  {p}")
        names = g.folder(SYS + "/framework")[1]
        for n in [n for n in names if n.endswith(".vdex") or n.endswith(".vdex.fsv_meta")]:
            g.remove(SYS + "/framework/" + n)
            print(f"   remove  {SYS}/framework/{n}")

    with ThreadPoolExecutor(4) as pool:
        g.commit(pool.map, HOLD)
    print(f"   committed; free blocks left {sum(r[1] for r in g.free)}; size {os.path.getsize(image_path)}")
    verify(image_path, artifacts, written, keep_precompiled)


def verify(image_path, artifacts, written, keep_precompiled):
    im = erofs.Image(image_path)
    for fname, path in REPLACE.items():
        if im.read(path) != open(os.path.join(artifacts, fname), "rb").read():
            raise ValueError(f"verify: {path} did not read back as the artifact")
    for path, data in written.items():
        if im.read(path) != data:
            raise ValueError(f"verify: {path} did not read back as it was written")
    for part in (bt_audio, a55_ai):
        if hashlib.sha256(im.read(part.PATH)).hexdigest() != part.AFTER:
            raise ValueError(f"verify: {part.PATH} did not read back as it was changed")
    a55_features.check(im.read(a55_features.PATH))
    for p in REMOVE_APPS + ([] if keep_precompiled else REMOVE_DIRS):
        try:
            im.lookup(p)
        except FileNotFoundError:
            continue  # absent is what we want
        raise ValueError(f"verify: {p} still present")
    print("   verify OK")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True, help="writable COPY of the Beta 1 system image; edited in place")
    ap.add_argument("--artifacts", required=True, help="dir with the files of build.py --assemble and the profiles of check_art.py")
    ap.add_argument("--keep-precompiled", action="store_true", help="debug: do not drop oat/vdex")
    a = ap.parse_args()
    build(a.image, a.artifacts, a.keep_precompiled)
    print("== graft.py done")


if __name__ == "__main__":
    sys.exit(main())
