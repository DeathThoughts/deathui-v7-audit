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

    python3 afterlife/a55_features.py --stock FILE    compare the A55's side of the table with its own feature list
"""
import argparse
import re
import sys

PATH = "/system/etc/floating_feature.xml"
PREFIX = "SEC_FLOATING_FEATURE_"

# name: (the donor's value, the A55's value or None if it has no such line)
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
    # Functions whose models are in the donor's vendor partition: the filters of the document scanner, cutting a person or a
    # thing out of a picture (the A55 has another engine for it, which is in our system too), instant slow motion.
    "CAMERA_DOCUMENTSCAN_SOLUTIONS": ("AI_DEWARPING,SHADOW_REMOVAL,DEBLUR,OBJECT_REMOVAL,COLOR_ENHANCE,MOIRE_REMOVAL,"
                                      "DOGEAR_REMOVAL,SCANNER_FILTER,DEFAULT_COLOR_FILTER,MAGNET", "CV_DEWARPING"),
    "VIDEO_CONFIG_VIDEO_CLIPPING_MODE": ("NPU_LSI,unifiedclipper", None),
    "CAMERA_SUPPORT_AIFRC": ("TRUE", None),
    "CAMERA_CONFIG_AIFRC_SPEC": ("480,480,3840,2160,23,61,HDR", None),
    "CAMERA_CONFIG_AIFRC_EXTENSIONS": ("MP_PLAYBACK_SPEC:480,480,1920,1440,23,31,HDR", None),
    # Five models that are compiled for the AI unit of the donor's chip.
    "MMFW_SUPPORT_MEDIA_CONTEXT_ANALYZER": ("TRUE", None),
    "MMFW_CONFIG_MEDIA_CONTEXT_ANALYZER_CORE": ("NPU", None),
    "MMFW_SUPPORT_TARGET_TRACKING": ("TRUE", None),
    # A mode of the donor's touch panel. The A55's touch drivers do not know it.
    "GRAPHICS_SUPPORT_TOUCH_FAST_RESPONSE": ("TRUE", None),
    # The A55 has no wireless charging.
    "BATTERY_SUPPORT_WIRELESS_HV": ("TRUE", None),
    "BATTERY_SUPPORT_WIRELESS_TX": ("TRUE", None),
    "BATTERY_SUPPORT_WIRELESS_NIGHT_MODE": ("TRUE", None),
    # What Settings shows as the phone's rating and approval.
    "SETTINGS_CONFIG_ELECTRIC_RATED_VALUE": ("DC 10 V; 4.5 A / DC 15 V; 3 A", "DC 9 V; 2.77 A"),
    "SETTINGS_CONFIG_FCC_ID": ("A3LSMS741B", None),
    # The heat policy, whose files a55_heat.py changes. The two have to agree: the name is also the key of the files. The A55
    # has no low-heat mode, and its policy has no limits for one.
    "SYSTEM_CONFIG_SIOP_POLICY_FILENAME": ("siop_r14s_s5e9955", "siop_a55x_s5e8845"),
    "SYSTEM_SUPPORT_LOW_HEAT_MODE": ("TRUE", None),
}


def line(name, value):
    return f"    <{PREFIX}{name}>{value}</{PREFIX}{name}>\n"


def patch(data):
    """The donor's list with the A55's values. Every other byte stays, and a list with other values is refused."""
    text = data.decode("utf-8")
    for name, (donor, a55) in VALUES.items():
        old = line(name, donor)
        if text.count(old) != 1 or text.count(f"<{PREFIX}{name}>") != 1:
            raise ValueError(f"{PATH}: expected {name} once, with the donor's value")
        text = text.replace(old, "" if a55 is None else line(name, a55))
    return text.encode("utf-8")


def check(data):
    """Refuse a list in which one of the names has another value than the A55's."""
    found = dict(re.findall(rf"<{PREFIX}(\w+)>([^<]*)</", data.decode("utf-8-sig")))
    wrong = [f"{name}: {found.get(name)!r} instead of {a55!r}" for name, (_, a55) in VALUES.items() if found.get(name) != a55]
    if wrong:
        raise ValueError(f"{PATH}: " + "; ".join(wrong))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stock", required=True, help="floating_feature.xml of the A55's own system")
    with open(ap.parse_args().stock, "rb") as f:
        check(f.read())
    print(f"the {len(VALUES)} values are the A55's own")


if __name__ == "__main__":
    sys.exit(main())
