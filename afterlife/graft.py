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
  * the list of what the phone can do, which described the donor's hardware (a55_features.py), with two new files next to
    it: one for the covers of the A55, one that turns files over Bluetooth on again;
  * one new package with the A55's Wi-Fi settings, which the port had lost (a55_wifi.py);
  * what updates over the air need: our certificate in place of Samsung's, and the step that the ROM does before and after
    an update (update.sh, with update.rc for init);
  * the two build.props, whose build number becomes the one below and whose version is
    bumped, so that Android treats the swap as an update without a wipe (see VERSION_LINES),
    and a few more defaults in the system's (see DEFAULTS);
  * the pre-compiled code of the framework and of the two apps (oat/arm64/vdex), removed so the
    phone recompiles the changed code from its new dexes on first boot. The freed blocks take the
    bigger new files, so the image keeps its exact size (erofs.Graft, proven in grafttest);
  * the two apps of Knox Guard, removed. One dies at every start on the A55, the other only watches
    over it, and hooks.txt keeps their service from starting.

This touches the boot path, so it refuses if any expected file or string is missing rather than
guess. It does not flash anything; it writes a new image file for the pack to install.
"""
import argparse
import hashlib
import io
import os
import re
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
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
REMOVE_APPS = [SYS + "/priv-app/KnoxGuard", SYS + "/priv-app/SIAAgent"]

DISPLAY_ID = "DeathUI-REVIVED [A55X] [S741BXXS3AZK1] [STABLE - BUILD 4]"
DONOR = "S741BXXS3AZK1"
# Goes up with every build that changes an app or the framework, or a phone with the build before keeps what it read from
# that one.
REVIVED = DONOR + ".rev6"
# The lines that make it an update. The package manager compares the fingerprints and reads the apps again, and the search
# of Settings compares the incremental and indexes the new page. init makes ro.build.fingerprint out of the incremental.
# ro.build.PDA has the same text and stays: Knox, DualDAR and the themes take that one apart like a Samsung version.
VERSION_LINES = {
    SYS + "/build.prop": ["ro.system.build.fingerprint", "ro.system.build.version.incremental", "ro.build.version.incremental"],
    SYS + "/system_ext/etc/build.prop": ["ro.system_ext.build.fingerprint", "ro.system_ext.build.version.incremental"],
}
# With the motion smoothness on Adaptive the screen changes between 60 and 120 Hz. On this kind of panel the eye can see that
# in the dark, so One UI stays at 120 Hz below a brightness or a light around the phone, and again in bright sun. The limits
# are built into framework.jar, and ours has those of the donor's screen (89,91 and 260,2500). It asks these two properties
# first. The values are from the A55's own One UI 9 (EZJ1). Only the system server can read them, and only it needs them.
#
# The Bluetooth module of One UI 9 takes some settings from the product partition, and the phone's is from One UI 7. There the
# version that the phone tells other devices has another name, and the option to turn Bluetooth on again the next day did not
# exist, so Settings hides it. Both values are from EZJ1's product partition.
DEFAULTS = {
    "persist.dm.passive.display_brightness": "84,84",
    "persist.dm.passive.ambient_brightness": "200,3500",
    "bluetooth.device_id.version": "0x0201",
    "bluetooth.server.automatic_turn_on": "true",
}

# Android's update engine takes packages with a signature by this certificate only. The private key is the maintainer's.
CERTIFICATE = os.path.join(HERE, "updates.x509.pem")
CERTIFICATES_PATH = SYS + "/etc/security/otacerts.zip"
# The new files and the ones whose rights and label they get. With the label of the update engine init runs our step in the
# engine's rights.
UPDATE_FILES = {
    SYS + "/bin/afterlife-update": ("update.sh", SYS + "/bin/update_engine"),
    SYS + "/etc/init/afterlife-update.rc": ("update.rc", SYS + "/etc/init/update_engine.rc"),
}

# BUILD 1 has the two build.prop in the first 4 blocks of the largest free place, framework.jar in the next 6568, and the other
# big files behind it. Neither fits there any more. So the 4 blocks stay empty, and framework.jar comes last: it fills its old
# place, and its end goes somewhere else. Otherwise every big file moves on, and the update zip from BUILD 1 or BUILD 2 has to
# carry all of them: 77 MB instead of about 20.
HOLD = 4, 6568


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


def certificates(pem):
    """otacerts.zip with this certificate. The same certificate always gives the same bytes."""
    if pem.count(b"-----BEGIN CERTIFICATE-----") != 1 or b"PRIVATE KEY" in pem:
        raise ValueError("this is not one certificate and nothing else")
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as trusted:
        trusted.writestr(zipfile.ZipInfo("update.x509.pem", (2008, 1, 1, 0, 0, 0)), pem)
    return data.getvalue()


def build(image_path, artifacts, certificate, keep_precompiled=False):
    g = erofs.Graft(image_path)

    def replace(fname):
        src = os.path.join(artifacts, fname)
        if not os.path.exists(src):
            raise FileNotFoundError(f"missing artifact {src}")
        g.replace(REPLACE[fname], open(src, "rb").read())
        print(f"   replace {REPLACE[fname]}  <- {fname} ({os.path.getsize(src)} bytes)")

    # Each file gets its place in the order of these calls: the big ones first, in the order of BUILD 1, and framework.jar at
    # the end (see HOLD).
    last, *others = REPLACE
    for fname in others:
        replace(fname)
    written = {path: new_props(path, g.image.read(path).decode("utf-8")).encode("utf-8") for path in VERSION_LINES}
    written[a55_features.PATH] = a55_features.patch(g.image.read(a55_features.PATH))
    written[CERTIFICATES_PATH] = certificates(certificate)
    for path, data in written.items():
        g.replace(path, data)
        print(f"   change  {path}")
    g.edit(bt_audio.PATH, bt_audio.patch(g.image.read(bt_audio.PATH)))
    print(f"   change  {bt_audio.PATH}, in its place")
    steps = [(path, open(os.path.join(HERE, name), "rb").read(), like) for path, (name, like) in UPDATE_FILES.items()]
    for path, data, like in ((a55_features.COVERS_PATH, a55_features.covers(), a55_features.COVERS_LIKE),
                             (a55_features.INIT_PATH, a55_features.init(), a55_features.INIT_LIKE),
                             (a55_wifi.PATH, a55_wifi.build(g.image.read(a55_wifi.MODEL)), a55_wifi.MODEL), *steps):
        g.add(path, data, like)
        written[path] = data
        print(f"   add     {path}")
    replace(last)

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
    if hashlib.sha256(im.read(bt_audio.PATH)).hexdigest() != bt_audio.AFTER:
        raise ValueError(f"verify: {bt_audio.PATH} did not read back as it was changed")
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
    ap.add_argument("--certificate", default=CERTIFICATE, help="the certificate of the update packages (default: %(default)s)")
    ap.add_argument("--keep-precompiled", action="store_true", help="debug: do not drop oat/vdex")
    a = ap.parse_args()
    if not os.path.isfile(a.certificate):
        ap.error(f"{a.certificate} is missing. The maintainer makes it together with the key, see docs/OTA.md")
    with open(a.certificate, "rb") as file:
        certificate = file.read()
    build(a.image, a.artifacts, certificate, a.keep_precompiled)
    print("== graft.py done")


if __name__ == "__main__":
    sys.exit(main())
