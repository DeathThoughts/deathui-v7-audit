"""Verify both frozen EROFS vendor images against the stock inventory, without mounting them."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from compare_eb_reference import read as read_controls
import eb_release as eb

FSCK = "09bdee6a2dc7ccdc05547470d2b1f66dc5e1007890b8c3d8f1352e5767eb6b29"
GPU = "vendor/lib64/libSGPUOpenCL.so"
PREFIX = "vendor.samsung.hardware."
BT = "vendor.samsung.hardware.bluetooth.audio-V2-ndk.so"


def verify_tree(root, stock, sgpu_hash):
    """Compare content and link targets. Extraction cannot certify ownership or labels."""
    expected = {k: v for k, v in stock.items() if k.startswith("vendor/")}
    vendor = root / "vendor"
    eb.require(vendor.is_dir() and not vendor.is_symlink(), "Invalid vendor root")
    actual = {p.relative_to(root).as_posix(): p for p in vendor.rglob("*")}
    eb.require(actual.keys() == expected.keys(), "Unexpected or missing vendor entries")
    eb.require(GPU in expected and expected[GPU]["sha256"] != sgpu_hash, "Wrong GPU baseline")
    counts = Counter()
    for key, path in actual.items():
        record = expected[key]
        kind = record["type"]
        if kind == "symlink":
            eb.require(path.is_symlink() and os.readlink(path) == record["target"], "Link drift at " + key)
        elif kind == "directory":
            eb.require(not path.is_symlink() and path.is_dir(), "Directory drift at " + key)
        else:
            eb.require(kind == "file", "Unsupported entry type")
            digest = sgpu_hash if key == GPU else record["sha256"]
            eb.check_file(path, {"bytes": record["size"], "sha256": digest})
        counts[kind] += 1
    return dict(counts)


def dynamic(path, row):
    out = subprocess.run(["readelf", "-dW", str(path)], check=True, text=True, capture_output=True,
                         timeout=20, env=dict(os.environ, LC_ALL="C")).stdout
    fields = {}
    for tag in ("SONAME", "NEEDED"):
        values = re.findall(r"\(" + tag + r"\)[^\n]*?\[([^\]]+)\]", out)
        eb.require(sorted(values) == sorted(row.get(tag, [])), "ELF differs from source inventory")
        fields[tag] = set(values)
    return fields


def provider(root, table, finding):
    """Check the declared instance against init, the service ELF and its interface SONAME."""
    match = re.fullmatch(r"(vendor[.]samsung[.]hardware[.][a-z.]+)(?:@([0-9.]+)::|[.])"
                         r"(I[A-Za-z0-9]+)/default(?: \(@([0-9]+)\))?", finding)
    eb.require(match and bool(match[2]) != bool(match[4]), "Unsupported instance")
    package, hidl, interface, aidl = match.groups()
    version = hidl or aidl
    service = package + ("@" + hidl if hidl else "")
    soname = service + (".so" if hidl else "-V" + aidl + "-ndk.so")
    stem = service + "-service"
    exe = "vendor/bin/hw/" + stem
    init = "khdm-default-sec.rc" if package == PREFIX + "khdm" else stem + ".rc"
    commands = [line.split() for line in (root / "vendor/etc/init" / init).read_text().splitlines()]
    eb.require(sum(row[:1] == ["service"] and row[2:3] == ["/" + exe] for row in commands) == 1,
               "No unique init reference for " + service)
    lib = "vendor/lib64/" + soname
    eb.require(soname in dynamic(root / exe, table[exe])["NEEDED"] and
               dynamic(root / lib, table[lib])["SONAME"] == {soname}, "Interface binding mismatch")
    folder = root / "vendor/etc/vintf"
    matches = []
    for xml in [folder / "manifest.xml", *sorted((folder / "manifest").glob("*.xml"))]:
        for hal in ET.parse(xml).getroot().findall("hal"):
            if hal.findtext("name") != package or hal.get("format") != ("hidl" if hidl else "aidl"):
                continue
            full = ("@" + version + "::" if hidl else "") + interface + "/default"
            pair = any(it.findtext("name") == interface and it.findtext("instance") == "default"
                       for it in hal.findall("interface"))
            if (hal.findtext("version") == version and pair) or (
                    (hidl or hal.findtext("version") == version) and full in [f.text for f in hal.findall("fqname")]):
                matches.append(xml.relative_to(folder).as_posix())
    eb.require(len(matches) == 1, "Missing or ambiguous vendor declaration for " + service)
    return {"manifest": matches[0], "interface_library": soname, "service": stem}


def policy_summary(path):
    conf = ET.parse(path).getroot()
    includes = [e.get("href") for e in conf.iter("{http://www.w3.org/2001/XInclude}include")]
    routes = []
    for module in conf.iter("module"):
        sources = {port.get("name") for port in module.iter("mixPort") if port.get("role") == "source"}
        outputs = {port.get("tagName") for port in module.iter("devicePort") if port.get("role") == "sink"
                   and port.get("type", "").startswith("AUDIO_DEVICE_OUT_BLUETOOTH_A2DP")}
        for route in module.iter("route"):
            if route.get("sink") in outputs:
                names = {s.strip() for s in route.get("sources", "").split(",")}
                eb.require(names and names <= sources, "Invalid A2DP source in " + path.name)
                routes.append(route.get("sink"))
    return {"direct_a2dp_sinks": sorted(set(routes)), "includes_bluetooth":
            "bluetooth_audio_policy_configuration.xml" in includes}


def audit(images, layout, fsck):
    frozen = eb.load()
    controls = read_controls()["cases"]
    eb.check_vendor_layout(layout)
    eb.require(eb.file_hash(fsck) == FSCK, "Unrecognized fsck.erofs")
    report = {"candidate": frozen["commit"], "models": {}, "hardware_verified": False, "flash_approved": False,
              "fsck_sha256": FSCK, "layout_sha256": eb.LAYOUT_SHA256}
    for model, profile in frozen["profiles"].items():
        pin = profile["vendor"]
        eb.check_file(images / pin["file"], pin, erofs=True)
    with ZipFile(layout) as z:
        for model, profile in frozen["profiles"].items():
            key = model[-1]
            stock = eb.decode(z.read(key + "-build-layout.json"))
            table = eb.decode(z.read(key + "-elf-dynamic.json"))
            image = images / profile["vendor"]["file"]
            with TemporaryDirectory(prefix="eb-audit-") as tmp:
                root = Path(tmp)
                subprocess.run([fsck.resolve(), "--no-preserve", "--no-xattrs", "--extract=" + str(root / "vendor"),
                                image.resolve()], timeout=240, check=True, capture_output=True)
                counts = verify_tree(root, stock, frozen["sgpu_sha256"])
                extra = set(controls["candidate-" + key]["unmatched"]) - set(controls["control-7-" + key]["unmatched"])
                services = {name: provider(root, table, name) for name in sorted(extra)}
                policies = {name: policy_summary(root / "vendor/etc" / name) for name in (
                    "audio_policy_configuration.xml", "audio_policy_configuration_base.xml",
                    "bluetooth_audio_policy_configuration.xml")}
                for name in [*eb.AUDIO_FILES, "vendor/lib64/vendor.samsung.hardware.bluetooth.audio-impl.so"]:
                    if name.endswith(".so"):
                        eb.require(BT in dynamic(root / name, table[name])["NEEDED"], "BT Audio dependency changed")
                report["models"][model] = {
                    "firmware": profile["firmware"], "vendor_sha256": profile["vendor"]["sha256"],
                    "entries": counts, "sole_content_difference": GPU,
                    "contracts": services, "audio_policy": policies,
                }
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for item in ("images", "layout", "fsck"):
        parser.add_argument("--" + item, type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(audit(args.images, args.layout, args.fsck), indent=2, sort_keys=True))
