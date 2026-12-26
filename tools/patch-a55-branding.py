#!/usr/bin/env python3
"""Set the A55 public device branding without editing Android identity properties."""
import argparse
from pathlib import Path
import xml.etree.ElementTree as ET


BRAND_FEATURE = "SEC_FLOATING_FEATURE_SETTINGS_CONFIG_BRAND_NAME"
DONOR_NAME = "Galaxy S26 FE"
A55_NAME = "Galaxy A55 5G"


def patch_features(data):
    root = ET.fromstring(data)
    entries = root.findall(BRAND_FEATURE)
    if len(entries) != 1 or entries[0].text not in {DONOR_NAME, A55_NAME}:
        raise ValueError("unexpected Samsung device branding")
    if entries[0].text == A55_NAME:
        return data

    original = f"<{BRAND_FEATURE}>{DONOR_NAME}</{BRAND_FEATURE}>".encode()
    updated = f"<{BRAND_FEATURE}>{A55_NAME}</{BRAND_FEATURE}>".encode()
    if data.count(original) != 1:
        raise ValueError("expected one exact donor brand setting")
    return data.replace(original, updated, 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    updated = patch_features(args.source.read_bytes())
    with args.output.open("xb") as stream:
        stream.write(updated)


if __name__ == "__main__":
    main()
