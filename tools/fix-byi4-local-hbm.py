#!/usr/bin/env python3
"""Switch DeathUI's optical fingerprint configuration to the A55 display path."""
import argparse
from pathlib import Path
import xml.etree.ElementTree as ET

LOCAL_HBM = "SEC_FLOATING_FEATURE_LCD_CONFIG_LOCAL_HBM"
PRIVACY_DISPLAY = "SEC_FLOATING_FEATURE_LCD_CONFIG_PRIVACY_DISPLAY"


def patch_features(data):
    root = ET.fromstring(data)
    for key, expected in ((LOCAL_HBM, {"0", "1"}), (PRIVACY_DISPLAY, {"0"})):
        entries = root.findall(key)
        if len(entries) != 1 or entries[0].text not in expected:
            raise ValueError(f"Unexpected Samsung floating feature: {key}")

    original = f"<{LOCAL_HBM}>1</{LOCAL_HBM}>".encode()
    patched = f"<{LOCAL_HBM}>0</{LOCAL_HBM}>".encode()
    if root.findtext(LOCAL_HBM) == "1":
        if data.count(original) != 1:
            raise ValueError("Expected exactly one local HBM setting")
        data = data.replace(original, patched, 1)
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_bytes(patch_features(args.source.read_bytes()))


if __name__ == "__main__":
    main()
