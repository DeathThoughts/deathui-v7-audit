"""Small offline fixtures, no firmware or privileged commands."""
import json
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch
import warnings
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import eb_release as release

builder = runpy.run_path(str(ROOT / "tools/build-eb-camera-consolidated.py"))


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.m = release.load()

    def test_reference(self):
        self.assertEqual(len(release.expected_changes(self.m)), 26)
        self.assertEqual(len(builder["LIBS"]), 8)
        stock = ROOT / "inputs/byi4-camera-feature.xml"
        self.assertEqual(self.m["camera"]["stock_feature_sha256"], release.file_hash(stock))
        self.assertIn(b'BACK_MACRO_CAMERA_ID" value="60"', stock.read_bytes())
        ref = release.decode((ROOT / "references/byi1-system-reference.json").read_bytes())
        for key, pin in ref["partitions"].items():
            self.assertEqual(pin, self.m["profiles"]["SM-A556B"]["stock"][key])
        self.assertEqual(self.m["camera"]["stock_feature_sha256"],
                         ref["components"]["camera-feature.xml"]["sha256"])

    def test_reject_mutation_and_duplicate_keys(self):
        path = self.root / "lock"
        path.write_bytes(release.LOCK.read_bytes().replace(b"1.0.5", b"1.0.7"))
        with self.assertRaises(ValueError):
            release.load(path)
        with self.assertRaises(ValueError):
            release.decode('{"model":"E","model":"B"}')

    def test_vintf_inventory_binds_model_content_and_path(self):
        rel = "manifest/service.xml"
        content = b"<manifest/>"
        pin = (1, release.digest(f"{release.digest(content)}  ./{rel}\n".encode()))
        for filename, data in ((rel, content), ("manifest/another.xml", content),
                               ("unexpected/fragment.xml", content), (rel, b"changed")):
            with self.subTest(filename=filename, data=data), patch.dict(
                    release.VENDOR_VINTF, {"SM-A556E": pin}):
                file = self.root / "snapshot.zip"
                with zipfile.ZipFile(file, "w") as z:
                    z.writestr("xml/vendor/vendor/etc/vintf/" + filename, data)
                with zipfile.ZipFile(file) as z:
                    with self.assertRaises(ValueError):
                        release.verify_vendor_xml(z, "SM-A556B")
                    if filename == rel and data == content:
                        release.verify_vendor_xml(z, "SM-A556E")
                    else:
                        with self.assertRaises(ValueError):
                            release.verify_vendor_xml(z, "SM-A556E")

    def test_semantic_schema(self):
        for mutate in (
            lambda m: m.update(schema=True),
            lambda m: m.update(flash_approved=True),
            lambda m: m["profiles"].pop("SM-A556E"),
            lambda m: m["profiles"]["SM-A556B"].update(firmware="A556EXXSABYI4"),
            lambda m: m["profiles"]["SM-A556E"].update(vendor=m["profiles"]["SM-A556B"]["vendor"]),
            lambda m: m["profiles"]["SM-A556B"]["stock"].pop("system_dlkm"),
            lambda m: m["system"].update(bytes=8 * 1024**3),
            lambda m: m["system"].update(sha256="bad"),
            lambda m: m["camera"]["files"].popitem(),
            lambda m: m["vintf_unresolved"].pop(),
        ):
            with self.subTest(mutate=mutate), self.assertRaises(ValueError):
                m = release.load()
                mutate(m)
                release.validate(m)

    def test_image_bytes(self):
        image = self.root / "system.img"
        data = bytes(1024) + b"\xe2\xe1\xf5\xe0" + bytes(3068)
        pin = dict(bytes=len(data), sha256=release.digest(data))
        image.write_bytes(data)
        release.check_file(image, pin, erofs=True)
        for bad in (data[:-1], bytes(4096), data[:-1] + b"x"):
            image.write_bytes(bad)
            with self.assertRaises(ValueError):
                release.check_file(image, pin, erofs=True)

    def test_build_metadata_and_diff(self):
        m = self.m
        report = dict(status=m["status"], system_sha256=m["system"]["sha256"],
                      system_bytes=m["system"]["bytes"], matrix_sha256=m["matrix_sha256"],
                      verified_entries=m["system"]["verified_entries"], base_sha256=m["base"]["sha256"],
                      payload_sha256=m["camera"]["payload_sha256"], changes=release.expected_changes(m),
                      vendor_sha256=builder["VENDORS"], runtime_validated=False)
        path = self.root / "validation.zip"

        def fixture(diff, extra=False):
            data = json.dumps(report).encode()
            m["manifest_sha256"] = release.digest(data)
            with zipfile.ZipFile(path, "w") as z:
                z.writestr("build-manifest.json", data)
                z.writestr("filesystem-diff.json", json.dumps(diff))
                z.writestr("planned-file-changes.json", json.dumps(report["changes"]))
                if extra:
                    z.writestr("other", "")
            m["evidence"]["validation"] = dict(bytes=path.stat().st_size, sha256=release.file_hash(path))
            release.check_report(m, "validation", path)

        clean = dict(missing=[], extra=[], different=[])
        fixture(clean)
        with self.assertRaises(ValueError):
            fixture(dict(clean, different=["security.selinux"]))
        with self.assertRaises(ValueError):
            fixture(clean, extra=True)
        report["changes"].append(report["changes"][0])
        with self.assertRaises(ValueError):
            fixture(clean)

    def test_repeated_and_extra_payload_entries(self):
        path = self.root / "input.zip"
        for extra in (builder["RC"], "../unexpected"):
            with warnings.catch_warnings(), zipfile.ZipFile(path, "w") as z:
                warnings.filterwarnings("ignore", message="Duplicate name:")
                for key in sorted(builder["ALLOW"] | {"SHA256SUMS", "build.prop.line.txt"}):
                    z.writestr(key, "")
                z.writestr(extra, "")
            fn = builder["load_payload"]
            with patch.dict(fn.__globals__, PAYLOAD=release.file_hash(path)):
                with self.assertRaisesRegex(ValueError, "unexpected or missing"):
                    fn(path)

    def test_property_and_labels(self):
        add = builder["add_property"]
        base = b"ro.hdeath.rom.version=1.0.5"
        self.assertEqual(add(add(base)), base + b"\n" + builder["PROPERTY"] + b"\n")
        with self.assertRaises(ValueError):
            add(add(base) + builder["PROPERTY"])
        label = builder["label"]
        self.assertEqual(label(builder["RC"]), "u:object_r:system_file:s0")
        self.assertEqual(label(builder["OVERLAY"] + "aip/config"), "u:object_r:vendor_configs_file:s0")
        self.assertEqual(label("system/lib64/example.so"), "u:object_r:system_lib_file:s0")

    def test_prepare_preserves_original_metadata_and_refuses_substitution(self):
        prop = builder["PROP"]
        (self.root / "system").mkdir()
        (self.root / prop).write_bytes(b"property=value\n")
        meta = dict(uid=0, gid=0, mtime_ns=123, mode=0o40755, kind="dir",
                    xattrs={"security.selinux": "7300", "user.test": "01"})
        original = {name: meta for name in ("system", "system/etc", "system/etc/init", "system/lib64")}
        original[prop] = dict(meta, kind="file", mode=0o100644, sha256="old")
        original[builder["MATRIX_PATH"]] = dict(meta, kind="file", sha256="same")
        data = {k: b"example" for k in builder["ALLOW"]}
        expected, _, changes = builder["prepare"](original, self.root, data)
        self.assertEqual(len(changes), 26)
        self.assertEqual(expected[prop]["xattrs"], meta["xattrs"])
        self.assertEqual(expected["system/etc/hdeath"]["mode"], 0o40755)
        self.assertEqual(expected[builder["RC"]]["mode"], 0o100644)
        self.assertEqual(original[prop]["sha256"], "old")
        original[builder["RC"]] = dict(meta, kind="symlink")
        with self.assertRaises(ValueError):
            builder["prepare"](original, self.root, data)

    def test_macro_guard(self):
        from audit_eb_camera import check_features
        check_features(ROOT / "inputs/byi4-camera-feature.xml", self.m["camera"]["stock_feature_sha256"])
        candidate = self.root / "camera-feature.xml"
        for value in ("", '<local name="BACK_MACRO_CAMERA_ID" value="61"/>',
                      '<local name="BACK_MACRO_CAMERA_ID" value="60"/>' * 2):
            candidate.write_text("<resources>" + value + "</resources>")
            with self.assertRaises(ValueError):
                check_features(candidate, release.file_hash(candidate))

    def test_camera_abi_guard(self):
        from audit_eb_camera import inspect_elf
        bogus = self.root / "test.so"
        bogus.write_bytes(b"not a library")
        with self.assertRaises(ValueError):
            inspect_elf(bogus, {})

    def test_extracted_frozen_inventory(self):
        m = self.m
        image = bytes(1024) + b"\xe2\xe1\xf5\xe0" + bytes(3068)
        hashes = {}
        for index, pin in enumerate([m["system"]] + [p["vendor"] for p in m["profiles"].values()]):
            data = image[:-1] + bytes([index])
            pin.update(bytes=len(data), sha256=release.digest(data))
            (self.root / pin["file"]).write_bytes(data)
            hashes[pin["file"]] = pin["sha256"]
        for name in m["package"]["companion_sha256"]:
            (self.root / name).write_text("fixture")
            hashes[name] = m["package"]["companion_sha256"][name] = release.digest(b"fixture")
        (self.root / "build-manifest.json").write_bytes(b"{}")
        hashes["build-manifest.json"] = m["manifest_sha256"] = release.digest(b"{}")
        sums = self.root / "SHA256SUMS"
        table = "".join(f"{sha}  ./{key}\n" for key, sha in hashes.items())
        sums.write_text(table)
        with patch.object(release, "check_build") as check:
            release.check_images(m, self.root)
            check.assert_called_once()
            sums.write_text(table * 2)
            with self.assertRaisesRegex(ValueError, "duplicate"):
                release.check_images(m, self.root)
            sums.write_text(table)
            (self.root / "validate-eb-runtime.sh").write_text("changed")
            with self.assertRaisesRegex(ValueError, "companion"):
                release.check_images(m, self.root)
            (self.root / "unexpected.img").touch()
            with self.assertRaisesRegex(ValueError, "layout"):
                release.check_images(m, self.root)
