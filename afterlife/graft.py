#!/usr/bin/env python3
"""Assemble the Experimental system image from the frozen Beta 1 image and the patched artifacts.

Everything in the image stays byte-for-byte the same except:
  * framework.jar, services.jar, knoxsdk.jar, SecSettings.apk and MultiSoundSetting.apk, replaced
    by the patched ones (apk.py made them: hook rules applied, the page and hook dexes added, the
    APK signing block kept);
  * the two build.props, whose build number becomes the Experimental one and whose fingerprint
    is bumped so Android treats the swap as an update and re-reads the apps without a wipe;
  * the pre-compiled code of the framework and of the two apps (oat/arm64/vdex), removed so the
    phone recompiles the changed code from its new dexes on first boot. The freed blocks take the
    bigger new files, so the image keeps its exact size (erofs.Graft, proven in grafttest).

This touches the boot path, so it refuses if any expected file or string is missing rather than
guess. It does not flash anything; it writes a new image file for the pack to install.
"""
import argparse
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import erofs  # noqa: E402

SYS = "/system"
REPLACE = {
    "framework.jar": SYS + "/framework/framework.jar",
    "services.jar": SYS + "/framework/services.jar",
    "knoxsdk.jar": SYS + "/framework/knoxsdk.jar",
    "SecSettings.apk": SYS + "/priv-app/SecSettings/SecSettings.apk",
    "MultiSoundSetting.apk": SYS + "/priv-app/MultiSoundSetting/MultiSoundSetting.apk",
}
# Pre-compiled code to drop so the new dexes are recompiled on first boot.
REMOVE_DIRS = [SYS + "/framework/arm64", SYS + "/framework/oat", SYS + "/priv-app/SecSettings/oat",
               SYS + "/priv-app/MultiSoundSetting/oat"]

DISPLAY_ID = "DeathUI-REVIVED [A55X] [S741BXXS3AZK1] [EXPERIMENTAL - BUILD 1]"
DONOR = "S741BXXS3AZK1"
# A distinct incremental so ro.build.fingerprint differs from the recorded one -> full re-scan.
REVIVED = "S741BXXS3AZK1.rev1"


def bump_system(text):
    """The /system/build.prop: new build number, and bump the incremental everywhere it appears."""
    hits = text.count(DONOR)
    if hits < 3:
        raise ValueError(f"/system/build.prop: expected the donor id at least 3 times, found {hits}")
    text = text.replace(DONOR, REVIVED)
    text, n = re.subn(r"(?m)^ro\.build\.display\.id=.*$", "ro.build.display.id=" + DISPLAY_ID, text)
    if n != 1:
        raise ValueError(f"/system/build.prop: ro.build.display.id line not found (hits={n})")
    return text


def bump_system_ext(text):
    """The /system/system_ext/etc/build.prop: bump the incremental (fingerprint + version lines)."""
    hits = text.count(DONOR)
    if hits < 1:
        raise ValueError(f"system_ext build.prop: expected the donor id, found {hits}")
    return text.replace(DONOR, REVIVED)


def build(image_path, artifacts, keep_precompiled=False):
    g = erofs.Graft(image_path)

    sysbp = g.image.read(SYS + "/build.prop").decode("utf-8")
    g.replace(SYS + "/build.prop", bump_system(sysbp).encode("utf-8"))
    extbp = g.image.read(SYS + "/system_ext/etc/build.prop").decode("utf-8")
    g.replace(SYS + "/system_ext/etc/build.prop", bump_system_ext(extbp).encode("utf-8"))

    for fname, path in REPLACE.items():
        src = os.path.join(artifacts, fname)
        if not os.path.exists(src):
            raise FileNotFoundError(f"missing artifact {src}")
        g.replace(path, open(src, "rb").read())
        print(f"   replace {path}  <- {fname} ({os.path.getsize(src)} bytes)")

    if not keep_precompiled:
        for p in REMOVE_DIRS:  # stale compiled code next to a changed file is the one thing that must not stay
            g.remove(p)
            print(f"   remove  {p}")
        names = g.folder(SYS + "/framework")[1]
        for n in [n for n in names if n.endswith(".vdex") or n.endswith(".vdex.fsv_meta")]:
            g.remove(SYS + "/framework/" + n)
            print(f"   remove  {SYS}/framework/{n}")

    with ThreadPoolExecutor(4) as pool:
        g.commit(pool.map)
    print(f"   committed; free blocks left {sum(r[1] for r in g.free)}; size {os.path.getsize(image_path)}")
    verify(image_path, artifacts, keep_precompiled)


def verify(image_path, artifacts, keep_precompiled):
    im = erofs.Image(image_path)
    for fname, path in REPLACE.items():
        if im.read(path) != open(os.path.join(artifacts, fname), "rb").read():
            raise ValueError(f"verify: {path} did not read back as the artifact")
    sysbp = im.read(SYS + "/build.prop").decode("utf-8")
    if DISPLAY_ID not in sysbp or REVIVED not in sysbp:
        raise ValueError("verify: /system/build.prop edits missing")
    if REVIVED not in im.read(SYS + "/system_ext/etc/build.prop").decode("utf-8"):
        raise ValueError("verify: system_ext build.prop edit missing")
    if not keep_precompiled:
        for p in REMOVE_DIRS:
            try:
                im.lookup(p)
            except FileNotFoundError:
                continue  # absent is what we want
            raise ValueError(f"verify: {p} still present")
    print("   verify OK")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True, help="writable COPY of the Beta 1 system image; edited in place")
    ap.add_argument("--artifacts", required=True, help="dir with the five files that build.py --assemble made")
    ap.add_argument("--keep-precompiled", action="store_true", help="debug: do not drop oat/vdex")
    a = ap.parse_args()
    build(a.image, a.artifacts, a.keep_precompiled)
    print("== graft.py done")


if __name__ == "__main__":
    sys.exit(main())
