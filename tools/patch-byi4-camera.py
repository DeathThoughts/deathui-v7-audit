#!/usr/bin/env python3
"""Apply BYI4 camera sizes and portrait zoom configuration to the DeathUI 9 camera feature XML."""
import argparse
from pathlib import Path
import re
import xml.etree.ElementTree as ET

FEATURES = {
    "FRONT_CAMERA_SENSOR_CROP_RESOLUTION_4BY3_LARGE": ("value", "3264x2448"),
    "FRONT_CAMERA_SENSOR_CROP_RESOLUTION_16BY9_LARGE": ("value", "3264x1836"),
    "FRONT_CAMERA_SENSOR_CROP_RESOLUTION_1BY1_LARGE": ("value", "2448x2448"),
    "FRONT_CAMERA_SENSOR_CROP_RESOLUTION_FULL_RATIO": ("value", "3264x1504"),
    "BACK_CAMCORDER_RESOLUTION_FEATURE_MAP_3840X2160": ("snapshot-size", "4080x2296"),
    "BACK_CAMCORDER_RESOLUTION_FEATURE_MAP_1920X1080": ("snapshot-size", "4080x2296"),
    "BACK_CAMCORDER_RESOLUTION_FEATURE_MAP_1920X1080_60FPS": ("snapshot-size", "4080x2296"),
    "BACK_CAMCORDER_RESOLUTION_FEATURE_MAP_1280X720": ("snapshot-size", "4080x2296"),
    "FRONT_CAMCORDER_RESOLUTION_FEATURE_MAP_3840X2160": ("snapshot-size", "4000x2250"),
    "FRONT_CAMCORDER_RESOLUTION_FEATURE_MAP_1920X1080": ("snapshot-size", "4000x2250"),
    "FRONT_CAMCORDER_RESOLUTION_FEATURE_MAP_1920X1080_60FPS": ("snapshot-size", "4000x2250"),
    "FRONT_CAMCORDER_RESOLUTION_FEATURE_MAP_1280X720": ("snapshot-size", "4000x2250"),
    "SUPPORT_PORTRAIT_SEAMLESS_ZOOM": ("value", "false"),
}
DONOR_ANCHORS = {
    "FRONT_CAMERA_SENSOR_CROP_RESOLUTION_4BY3_LARGE": "3056x2296",
    "BACK_CAMCORDER_RESOLUTION_FEATURE_MAP_3840X2160": "4000x2252",
    "BACK_CAMCORDER_RESOLUTION_FEATURE_MAP_1920X1080": "4000x2252",
    "BACK_CAMCORDER_RESOLUTION_FEATURE_MAP_1920X1080_60FPS": "4000x2252",
    "BACK_CAMCORDER_RESOLUTION_FEATURE_MAP_1280X720": "4000x2252",
    "FRONT_CAMCORDER_RESOLUTION_FEATURE_MAP_3840X2160": "4000x2252",
    "FRONT_CAMCORDER_RESOLUTION_FEATURE_MAP_1920X1080": "4000x2252",
    "FRONT_CAMCORDER_RESOLUTION_FEATURE_MAP_1920X1080_60FPS": "4000x2252",
    "FRONT_CAMCORDER_RESOLUTION_FEATURE_MAP_1280X720": "4000x2252",
    "SUPPORT_PORTRAIT_SEAMLESS_ZOOM": "true",
}


def value_pattern(expected):
    if expected in {"true", "false"}:
        return r"(?:true|false)"
    return r"[1-9]\d*x[1-9]\d*"


def feature_values(xml):
    values = {}
    for entry in ET.fromstring(xml).iter("local"):
        key = entry.get("name")
        if key not in FEATURES:
            continue
        attribute, expected = FEATURES[key]
        value = entry.get(attribute, "")
        if key in values or not re.fullmatch(value_pattern(expected), value):
            raise ValueError(f"invalid or duplicate camera feature: {key}")
        values[key] = value
    if values.keys() != FEATURES.keys():
        raise ValueError(f"missing camera features: {', '.join(sorted(FEATURES.keys() - values.keys()))}")
    return values


def patch_config(xml):
    original = feature_values(xml)
    for key, donor in DONOR_ANCHORS.items():
        if original[key] not in {donor, FEATURES[key][1]}:
            raise ValueError(f"unexpected donor size for {key}: {original[key]}")
    for key, (attribute, value) in FEATURES.items():
        if original[key] == value:
            continue
        pattern = (rb'(<local\s+name="' + key.encode()
                   + rb'"[^>]*?\s' + attribute.encode() + rb'=")'
                   + value_pattern(value).encode() + rb'(")')
        xml, count = re.subn(pattern, lambda m: m[1] + value.encode() + m[2], xml)
        if count != 1:
            raise ValueError(f"expected exactly one camera XML entry: {key}")
    if feature_values(xml) != {key: value for key, (_, value) in FEATURES.items()}:
        raise ValueError("camera XML verification failed")
    return xml


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("donor", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    patched = patch_config(args.donor.read_bytes())
    with args.output.open("xb") as destination:
        destination.write(patched)


if __name__ == "__main__":
    main()
