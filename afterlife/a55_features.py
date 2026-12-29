#!/usr/bin/env python3
"""Describe the A55 to the system, where the donor's feature list describes a Galaxy S26 FE.

/system/etc/floating_feature.xml is a list of names and values. Samsung's apps, the framework and the system's libraries
ask it what the phone can do. DeathUI 9 came with the donor's list, so One UI took the A55 for an S26 FE: it asked the
screen for colour modes that its calibration files do not have, loaded a wake-up word that is too big for the A55's audio
chip, straightened wide photos with the numbers of another lens, and offered functions whose models only exist in the
vendor partition of the S26 FE.

This gives the names below the value that they have in the A55's own One UI (BYI1), or takes them out when the A55 has no
such line. Only names that describe the hardware, or that need files of the donor's vendor, are here. What belongs to
One UI 9 itself keeps the donor's value, also where the A55's older One UI has another one. Our system's code was read for
each name: it still knows the A55's value, and does without the names that are gone.

Samsung's own One UI 9 for the A55 (EZJ1) has the same values, with four exceptions. The wake-up model and the ultra-wide
lens go with its newer vendor. It writes "no dimming steps" as 0 where One UI 7 has no line, which reads the same. And its
approval ID names one model, while this image is for two.

    python3 afterlife/a55_features.py --stock FILE    compare the A55's side of the table with its own feature list
"""
import argparse
import re
import sys

PATH = "/system/etc/floating_feature.xml"
PREFIX = "SEC_FLOATING_FEATURE_"

# name: (the donor's value, the A55's value), with None where there is no such line
VALUES = {
    # The screen. One UI has two ways to change its colours: with matrices from the calibration files of the vendor (SLSI),
    # or by writing the panel's own registers (DDI), which is what the A55 has. With the donor's way, Natural, eye comfort
    # and adaptive tone ask for modes 259, 269 and 301, the A55's files stop at 258, and the colours become the raw ones.
    "LCD_CONFIG_HW_MDNIE": ("SLSI", "DDI"),
    "LCD_CONFIG_NATURAL_MODE_TYPE": ("5", "0"),
    # The step that saves power on bright pictures. The donor's panel takes 8 or 16 fine steps, the A55's has 3.
    "LCD_CONFIG_ACL_DIMMING": ("1", None),
    # The ring that One UI draws around the camera hole while it looks for a face.
    "LOCKSCREEN_CONFIG_PUNCHHOLE_VI": ("face,pos:0.5:0.0232,size:0.09:0.0368,type:circle",
                                       "face,pos:0.5:0.024,size:0.1222:0.055,type:circle"),
    # "Hi, Bixby" with the screen off. The donor's model has 39002 bytes and the A55's audio chip has room for 33536, so it
    # never loads. The app also has the two smaller models that the A55 uses.
    "BIXBY_SUPPORT_CUSTOM_WAKEUP": ("3", "2"),
    "BIXBY_CONFIG_CUSTOM_FIRMWARE": ("3", "0"),
    "BIXBY_CONFIG_BARGEIN_FUNCTION": ("2", "0"),
    "BIXBY_CONFIG_BARGEIN_PARAM_MODE": ("2", "0"),
    "AUDIO_CONFIG_REMOTE_MIC": ("DSP", "FW"),
    # The lenses. The fourth number names the calibration that straightens the edges of a photo: with the donor's, ultra-wide
    # photos of the A55 are bent to fit another lens.
    "CAMERA_CONFIG_UW_DISTORTION_CORRECTION": ("0,109,2,25032801,4000,3000,2,0,60,0", "0,109,2,19010503,4000,3000,0,0,0,0"),
    "CAMERA_CONFIG_WIDE_DISTORTION_CORRECTION": ("0,109,2,22011702,4000,3000,0,150,60,0", "0,0,0,0,0,0,0,0,0,0"),
    "CAMERA_CONFIG_SINGLE_PORTRAIT_DISTORTION_CORRECTION": ("YUV", None),
    # Functions whose models are in the donor's vendor partition. The new document scanner straightens and cleans a page with
    # them. Without them its engine gives nothing back for a single page, and the camera app does not expect that: it would
    # close. The scanner that the A55 has needs none of them. Cutting a person or a thing out of a picture: the A55 has
    # another engine for it, which is in our system too. Instant slow motion.
    "CAMERA_DOCUMENTSCAN_SOLUTIONS": ("AI_DEWARPING,SHADOW_REMOVAL,DEBLUR,OBJECT_REMOVAL,COLOR_ENHANCE,MOIRE_REMOVAL,"
                                      "DOGEAR_REMOVAL,SCANNER_FILTER,DEFAULT_COLOR_FILTER,MAGNET", "CV_DEWARPING"),
    "VIDEO_CONFIG_VIDEO_CLIPPING_MODE": ("NPU_LSI,unifiedclipper", None),
    "CAMERA_SUPPORT_AIFRC": ("TRUE", None),
    "CAMERA_CONFIG_AIFRC_SPEC": ("480,480,3840,2160,23,61,HDR", None),
    "CAMERA_CONFIG_AIFRC_EXTENSIONS": ("MP_PLAYBACK_SPEC:480,480,1920,1440,23,31,HDR", None),
    # Following a person or a thing through a video. Nobody knows whether it works on an A55, so the maintainer left it out.
    "MMFW_SUPPORT_TARGET_TRACKING": ("TRUE", None),
    # A button of Game Booster that makes the donor's touch panel answer faster. The A55's touch drivers do not know its
    # command (set_fast_response). They do know the game mode, and that does not depend on this name.
    "GRAPHICS_SUPPORT_TOUCH_FAST_RESPONSE": ("TRUE", None),
    # The A55 has no wireless charging. NIGHT_MODE is about charging without a cable at night, not about the dark mode, and
    # the battery protection has names of its own.
    "BATTERY_SUPPORT_WIRELESS_HV": ("TRUE", None),
    "BATTERY_SUPPORT_WIRELESS_TX": ("TRUE", None),
    "BATTERY_SUPPORT_WIRELESS_NIGHT_MODE": ("TRUE", None),
    # The window of a flip cover. The donor has no such cover, the A55 does.
    "LOCKSCREEN_CONFIG_SUBDISPLAY_POLICY": (None, "VIRTUAL_DISPLAY,AOD"),
    # What Settings shows as the phone's rating and approval.
    "SETTINGS_CONFIG_ELECTRIC_RATED_VALUE": ("DC 10 V; 4.5 A / DC 15 V; 3 A", "DC 9 V; 2.77 A"),
    "SETTINGS_CONFIG_FCC_ID": ("A3LSMS741B", None),
}
# Three functions of the donor stay, although neither One UI of the A55 has them. The maintainer decided so on 27 December 2026.
# Portrait videos keep 4K, the sliding zoom, the stabilisation and 30 pictures a second (CAMERA_SUPPORT_…_PORTRAITVIDEO): no
# file shows that the A55's camera driver refuses them. Auto Trim in the video editor (MMFW_…_MEDIA_CONTEXT_ANALYZER) and the
# wallpaper for the time and the weather (GENAI_SUPPORT_TIME_WEATHER_WALLPAPER) need models that are compiled for the donor's
# chip. Both apps are ready for a refusal: the editor says that it cannot analyze the videos, the wallpaper app gets no new
# pictures. A test on a phone has the last word on all three.

# name: (words that go, words that come), for a list in which only some words belong to the hardware
WORDS = {
    # What the camera app does with a photo after it was taken.
    # Faces near the edge of a selfie: version 2 straightens them with the numbers of the donor's wide lens and gives up
    # without them. Version 1 is the engine of the A55, with the same library.
    # HDR: the A55's exposure control has a state of its own that asks for several pictures at once (MfHDRShotState in
    # libIRTA.so), and its vendor has nothing that merges them. The app does, with the A55's library that the port brought
    # along. Without the word it never opens that library and hands the pictures on as they came.
    "CAMERA_CONFIG_VENDOR_LIB_INFO": (["selfie_correction.samsung.v2"], ["selfie_correction.samsung.v1", "mfhdr.arcsoft.v2"]),
}
# The name of the heat policy keeps the donor's value, and has to: the port's framework gives the heat service the A55's own
# policy (AssetManager, see BYI4_COMPATIBILITY.md), and that file is encrypted with the donor's name as its key.
HEAT = ("SYSTEM_CONFIG_SIOP_POLICY_FILENAME", "siop_r14s_s5e9955")
END = "</SecFloatingFeatureSet>"

# Flip covers. The A55 has a magnet sensor that sees them close and an NFC coil that reads which one it is, and its own
# system says so with these six names, in One UI 7 and in One UI 9. The donor has no such covers. Without the names the cover
# service never starts, so a closed cover does nothing. Everything else that a cover needs is in our system already.
COVERS_PATH = "/system/etc/permissions/com.deathui.a55.covers.xml"
COVERS_LIKE = "/system/etc/permissions/com.sec.feature.sensorhub_level29.xml"
COVERS = ["cover", "cover.sview", "cover.clearcameraviewcover", "nfc_authentication", "nfc_authentication_cover", "usb_authentication"]

# Files over Bluetooth. The phone's product partition is from One UI 7, and its build.prop is read after ours. One line in it
# changes one of ours: One UI 7 has the switch for this at false in both files, One UI 9 for the A55 at true in both. With
# false the Bluetooth app never starts the part that sends and receives files, and "Bluetooth" is missing in the share menu.
# A command of init comes after all files of that kind.
INIT_PATH = "/system/etc/init/com.deathui.a55.rc"
INIT_LIKE = "/system/etc/init/hdeath_vendor_overlay.rc"
INIT = {"bluetooth.profile.opp.enabled": "true"}


def line(name, value):
    return f"    <{PREFIX}{name}>{value}</{PREFIX}{name}>\n"


def values(text):
    return dict(re.findall(rf"<{PREFIX}(\w+)>([^<]*)</", text))


def patch(data):
    """The donor's list with the A55's values. Every other byte stays, and a list with other values is refused."""
    text = data.decode("utf-8")
    if text.count(line(*HEAT)) != 1 or text.count(END) != 1:
        raise ValueError(f"{PATH}: {HEAT[0]} is not {HEAT[1]}")
    table = dict(VALUES)
    for name, (gone, new) in WORDS.items():
        words = values(text).get(name, "").split(",")
        if any(words.count(w) != 1 for w in gone) or any(w in words for w in new):
            raise ValueError(f"{PATH}: expected {name} with {gone} and without {new}")
        table[name] = (",".join(words), ",".join([w for w in words if w not in gone] + new))
    for name, (donor, a55) in table.items():
        old = END if donor is None else line(name, donor)
        if text.count(old) != 1 or text.count(f"<{PREFIX}{name}>") != (donor is not None):
            raise ValueError(f"{PATH}: expected {name} with the donor's value {donor!r}")
        text = text.replace(old, ("" if a55 is None else line(name, a55)) + ("" if donor else END))
    return text.encode("utf-8")


def check(data):
    """Refuse a list in which one of the names has another value than the A55's."""
    found = values(data.decode("utf-8-sig"))
    wrong = [f"{name}: {found.get(name)!r} instead of {a55!r}" for name, (_, a55) in VALUES.items() if found.get(name) != a55]
    for name, (gone, new) in WORDS.items():
        words = found.get(name, "").split(",")
        wrong += [f"{name}: {w} is there" for w in gone if w in words] + [f"{name}: no {w}" for w in new if w not in words]
    if wrong:
        raise ValueError(f"{PATH}: " + "; ".join(wrong))


def covers():
    """The file that tells the system about the covers. Android reads every XML file of that folder."""
    names = "".join(f'    <feature name="com.sec.feature.{name}" />\n' for name in COVERS)
    return f'<?xml version="1.0" encoding="utf-8"?>\n<permissions>\n{names}</permissions>\n'.encode("utf-8")


def init():
    """The commands that give a property back what the phone's product partition took away."""
    return ("on early-init\n" + "".join(f"    setprop {name} {value}\n" for name, value in INIT.items())).encode("utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stock", required=True, help="floating_feature.xml of the A55's own system")
    with open(ap.parse_args().stock, "rb") as f:
        check(f.read())
    print(f"the {len(VALUES)} values and {sum(len(n) for _, n in WORDS.values())} words are the A55's own")


if __name__ == "__main__":
    sys.exit(main())
