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


def match_recording_profiles(xml):
    """Apply the A55 recording limits to the donor resolution and HDR flags."""
    root = ET.fromstring(xml)
    global_flags = {"SUPPORT_HLG", "SUPPORT_PRO_VIDEO_8K"}
    mode_name = re.compile(
        r"(?:BACK|FRONT)_CAMCORDER_RESOLUTION_FEATURE_MAP_(\d+)X\d+(?:_(\d+)FPS)?"
    )
    names = [node.get("name") for node in root.iter("local")]
    if (any(names.count(name) != 1 for name in global_flags)
            or "BACK_CAMCORDER_RESOLUTION_FEATURE_MAP_1920X1080" not in names):
        raise ValueError("unexpected donor recording profile")

    def disable(node, feature):
        nonlocal xml
        name = node.get("name")
        pattern = (rb'(<local\s+name="' + re.escape(name.encode())
                   + rb'"[^>]*?\s' + feature.encode() + rb'=")true(")')
        xml, count = re.subn(pattern, rb'\g<1>false\2', xml)
        if count != 1:
            raise ValueError(f"expected exactly one {feature} setting for {name}")
        node.set(feature, "false")

    for node in root.iter("local"):
        name = node.get("name", "")
        match = mode_name.fullmatch(name)
        if name in global_flags:
            features = ["value"]
        elif match:
            width, fps = int(match[1]), int(match[2] or 30)
            features = ["hdr10", "hlg"]
            if width >= 7680 or (width >= 3840 and fps > 30):
                features.append("value")
        else:
            continue
        for feature in features:
            if feature == "value" and node.get(feature) not in {"true", "false"}:
                raise ValueError(f"unexpected recording capability value for {name}")
            if node.get(feature) != "true":
                continue
            disable(node, feature)
    if ET.tostring(ET.fromstring(xml)) != ET.tostring(root):
        raise ValueError("camera recording profile verification failed")
    return xml


def restore_v7_uhd60(xml):
    """Opt into the two UHD60 profiles observed in V7 for device testing."""
    for facing, size, stabilization in (("BACK", "4080x2296", "true"),
                                         ("FRONT", "4000x2250", "false")):
        name = f"{facing}_CAMCORDER_RESOLUTION_FEATURE_MAP_3840X2160_60FPS"
        match = list(re.finditer(rb'<local\s+name="' + name.encode() + rb'"[^>]*?/>', xml))
        if len(match) != 1:
            raise ValueError(f"expected exactly one UHD60 profile for {facing}")
        entry = match[0]
        row = entry[0]
        expected = {"value": "true", "preview-size": "1920x1080", "snapshot-size": size,
                    "vdis": stabilization, "object-tracking": "false"}
        for key, value in expected.items():
            attribute = f' {key}="{value}"'.encode()
            row, count = re.subn(rb'\s+' + key.encode() + rb'="[^"]*"', attribute, row)
            if count == 0:
                row = row[:-2].rstrip() + attribute + b"/>"
            elif count != 1:
                raise ValueError(f"duplicate {key} in {name}")
        parsed = ET.fromstring(row)
        if any(parsed.get(key) != value for key, value in expected.items()):
            raise ValueError(f"failed to validate {name}")
        if any(parsed.get(key) != "false" for key in ("hdr10", "hlg")):
            raise ValueError(f"unexpected HDR10 or HLG setting in {name}")
        xml = xml[:entry.start()] + row + xml[entry.end():]
    return xml


def patch_config(xml, *, stock_recording=False, v7_uhd60=False):
    if v7_uhd60 and not stock_recording:
        raise ValueError("V7 UHD60 requires the A55 recording profile")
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
    if stock_recording:
        xml = match_recording_profiles(xml)
    return restore_v7_uhd60(xml) if v7_uhd60 else xml


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("donor", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--stock-recording", action="store_true")
    parser.add_argument("--v7-uhd60", action="store_true")
    args = parser.parse_args()
    patched = patch_config(args.donor.read_bytes(), stock_recording=args.stock_recording,
                           v7_uhd60=args.v7_uhd60)
    with args.output.open("xb") as destination:
        destination.write(patched)


if __name__ == "__main__":
    main()
