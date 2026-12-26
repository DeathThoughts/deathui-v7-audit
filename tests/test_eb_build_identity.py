"""Static A556B build identity and partition plan checks. Synthetic data only."""
import contextlib
import copy
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import eb_boot_check
import eb_build_identity as ident
import eb_release as eb

PRIVATE = "personal-info@example.invalid 12:34:56:78:90:AB"
LOCK = eb.load()
PLAN = ident.load_plan()
SYSTEM = """# shared system, donor identity
ro.build.id=CP2A.260605.016
ro.build.display.id=DeathUI 9 [A55X]
ro.build.version.incremental=S741BXXS3AZK1
ro.build.version.sdk=37
ro.build.version.sdk_full=37.0
ro.build.version.release=17
ro.build.version.release_or_codename=17
ro.build.version.codename=REL
ro.product.system.name=r14sxxx
"""
VENDOR = """ro.vendor.build.version.sdk=34
ro.product.vendor.model=SM-A556B
ro.apk_verity.mode=2
"""
ODM = """ro.product.odm.brand=samsung
ro.product.odm.model=SM-A556B
ro.product.odm.name=a55xnaxx
ro.odm.build.version.incremental=A556BXXSABYI1
ro.odm.build.version.sdk=34
"""
# Generated product files carry only partition-scoped identity.
STOCK_PRODUCT = """ro.product.product.brand=samsung
ro.product.product.model=SM-A556B
ro.product.product.name=a55xnaxx
ro.product.build.id=AP3A.240905.015
ro.product.build.version.incremental=A556BXXSABYI1
ro.product.build.version.release=15
ro.product.build.version.sdk=35
"""
# The B incident: a product property file with another global build identity.
FOREIGN_PRODUCT = f"""ro.build.id=BP4A.251205.006
ro.build.version.incremental=A556BXXSIDZI3
ro.build.version.sdk=36
ro.build.version.sdk_full=36.1
ro.build.version.release=16
ro.build.version.release_or_codename=16
ro.build.host={PRIVATE}
bluetooth.profile.opp.enabled=false
"""


def incident_files(product=FOREIGN_PRODUCT):
    return {"system": SYSTEM, "vendor": VENDOR, "odm": ODM, "product": product}


def damage(text, *positions, byte="\x00"):
    chars = list(text)
    for at in positions:
        chars[at] = byte
    return "".join(chars)


def record(stamp, key, old, new):
    return f"[{stamp:13.6f}] [6:           init:    1] init: Overriding previous property '{key}':'{old}' with new value '{new}'"


def incident_log(extra_before=(), extra_after=()):
    lines = [
        "[    0.000000] [0:      swapper:    0] Booting Linux on physical CPU 0x0000000000 [0x412fd050]",
        *[f"[    1.{n:06d}] [0: swapper/0:    1] filler {PRIVATE}" for n in range(20)],
        "[    6.120582] [6:           init:    1] init: Do not have permissions to set 'ro.apk_verity.mode' "
        "to '2' in property file '/vendor/build.prop': SELinux permission check failed",
        *extra_before,
        record(6.121265, "ro.build.id", "CP2A.260605.016", "BP4A.251205.006"),
        # Damage like the retained buffer: NUL and NEL in place, a flipped quote and digit.
        damage(record(6.121271, "ro.build.version.incremental", "S741BXXS3AZK1", "A556BXXSIDZI3"), 3, 70, 75),
        damage(damage(record(6.121294, "ro.build.version.sdk", "37", "36"), 120, byte="\x85"), 74, byte="&"),
        damage(record(6.121321, "ro.build.version.release", "17", "16"), 105, byte="0"),
        record(6.121366, "ro.build.host", "21DN4213", PRIVATE),
        record(6.121431, "bluetooth.profile.opp.enabled", "true", "false"),
        *extra_after,
        "[    6.122371] [6:           init:    1] init: Setting product property ro.product.brand to 'samsung' "
        "(from ro.product.odm.brand)",
    ]
    return "\n".join(lines) + "\n"


class PrecedenceTests(unittest.TestCase):
    def test_foreign_product_replaces_the_platform_identity(self):
        result = ident.identity(incident_files())
        self.assertEqual(result["status"], "identity_replaced")
        self.assertEqual(result["replaced_by"], ["product"])
        self.assertTrue({"ro.build.version.sdk", "ro.build.version.release", "ro.build.id",
                         "ro.build.version.incremental"} <= set(result["replaced"]))
        self.assertEqual(result["system"]["ro.build.version.sdk"], "37")
        self.assertEqual(result["effective"]["ro.build.version.sdk"], "36")
        self.assertIn("ro.build.version.sdk", result["global_build_keys"]["product"])

    def test_stock_product_layout_keeps_the_system_identity(self):
        result = ident.identity(incident_files(STOCK_PRODUCT))
        self.assertEqual(result["status"], "coherent")
        self.assertEqual(result["effective"], result["system"])
        self.assertEqual(result["effective"]["ro.build.version.sdk"], PLAN["identity"]["ro.build.version.sdk"])
        self.assertEqual(result["global_build_keys"], {})

    def test_vendor_and_odm_cannot_set_global_build_properties(self):
        files = incident_files(STOCK_PRODUCT)
        files["vendor"] += "ro.build.version.sdk=34\n"
        files["odm"] += "ro.build.id=UP1A.231005.007\n"
        result = ident.identity(files)
        self.assertEqual(result["status"], "coherent")
        self.assertEqual(result["vendor_init_denied"], 2)

    def test_product_loads_after_every_vendor_file(self):
        order = ident.LABELS
        self.assertEqual(order[0], "system")
        for label in ("vendor_default", "vendor", "vendor_dlkm", "odm_dlkm", "odm"):
            self.assertLess(order.index(label), order.index("product"))
            self.assertEqual(ident.CONTEXT[label], "vendor_init")
        self.assertEqual(ident.CONTEXT["product"], "init")
        _, source, changes, _ = ident.simulate({"system": "a=1\n", "system_ext": "a=2\n", "product": "a=3\n"})
        self.assertEqual(source["a"], "product")
        self.assertEqual([c["partition"] for c in changes], ["system_ext", "product"])

    def test_non_identity_build_property_is_still_reported(self):
        result = ident.identity(incident_files(STOCK_PRODUCT + "ro.build.date.utc=1788763864\n"))
        self.assertEqual(result["status"], "coherent")
        result = ident.identity({"system": SYSTEM + "ro.build.date.utc=1793750171\n",
                                 "product": "ro.build.date.utc=1788763864\n"})
        self.assertEqual(result["status"], "foreign_build_props")
        self.assertEqual(result["replaced"], [])

    def test_e_control_with_its_stock_product_is_unchanged(self):
        files = incident_files(STOCK_PRODUCT.replace("SM-A556B", "SM-A556E").replace("A556BXXSABYI1", "A556EXXSABYI4"))
        files["vendor"] = VENDOR.replace("SM-A556B", "SM-A556E")
        self.assertEqual(ident.identity(files)["status"], "coherent")

    def test_rejects_unknown_partition_or_missing_system(self):
        with self.assertRaises(ValueError):
            ident.identity({"system": SYSTEM, "prism": FOREIGN_PRODUCT})
        with self.assertRaises(ValueError):
            ident.identity({"product": FOREIGN_PRODUCT})


class KernelLogTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="identity log ")
        self.addCleanup(tmp.cleanup)
        self.log = Path(tmp.name) / "last_kmsg"

    def read(self, text):
        self.log.write_bytes(text.encode("latin-1"))
        return ident.kernel_log(self.log, PLAN)

    def test_attributes_a_damaged_burst_to_product(self):
        result = self.read(incident_log())
        self.assertEqual(result["status"], "identity_replaced")
        burst, = result["bursts"]
        # Line numbers follow newline bytes only, like grep and the saved file.
        self.assertEqual((burst["line"], burst["after_line"], burst["load_complete_line"]), (23, 22, 29))
        self.assertEqual(burst["uptime_ms"], 6121)
        self.assertEqual(burst["records"], 6)
        self.assertEqual(burst["other_records"], 1)
        self.assertEqual(burst["after"], "vendor")
        self.assertEqual(burst["candidates"], ["product"])
        self.assertEqual(burst["attributed"], "product")
        self.assertTrue(burst["replaced_system_identity"])
        sdk = burst["transitions"]["ro.build.version.sdk"]
        self.assertEqual([sdk[0]["value"], sdk[1]["value"]], ["37", "36"])
        inc = burst["transitions"]["ro.build.version.incremental"]
        self.assertEqual([inc[0]["value"], inc[1]["value"]], ["S741BXXS3AZK1", "A556BXXSIDZI3"])
        rel = burst["transitions"]["ro.build.version.release"]
        self.assertEqual([rel[0]["value"], rel[1]["value"]], ["17", "16"])
        self.assertIn("ro.build.host", burst["identity_keys"])
        self.assertNotIn("bluetooth.profile.opp.enabled", str(result))
        self.assertNotIn(PRIVATE, str(result))

    def test_debug_ramdisk_is_a_candidate_only_after_init_loads_it(self):
        line = "[    6.121200] [6:           init:    1] init: Loading /debug_ramdisk/adb_debug.prop"
        burst, = self.read(incident_log(extra_before=[line]))["bursts"]
        self.assertEqual(burst["candidates"], ["debug_ramdisk"])
        self.assertEqual(burst["attributed"], "debug_ramdisk")

    def test_no_attribution_without_a_file_anchor_or_across_a_boot(self):
        text = incident_log().replace("Do not have permissions to set", "Unrelated record about")
        burst, = self.read(text)["bursts"]
        self.assertNotIn("attributed", burst)
        boot = "[    0.000000] [0:      swapper:    0] Booting Linux on physical CPU 0x0000000000"
        burst, = self.read(incident_log(extra_before=[boot]))["bursts"]
        self.assertNotIn("attributed", burst)

    def test_init_context_anchor_leaves_several_candidates(self):
        text = incident_log().replace("'/vendor/build.prop'", "'/system/build.prop'")
        burst, = self.read(text)["bursts"]
        self.assertEqual(burst["candidates"], ["system", "system_ext", "system_dlkm", "product"])
        self.assertNotIn("attributed", burst)

    def test_missing_file_anchor_excludes_that_file(self):
        missing = ("[    6.121000] [6:           init:    1] init: Couldn't load property file "
                   "'/odm_dlkm/etc/build.prop': open() failed: No such file or directory")
        burst, = self.read(incident_log(extra_before=[missing]))["bursts"]
        self.assertEqual((burst["after"], burst["candidates"], burst["attributed"]), ("odm_dlkm", ["product"], "product"))

    def test_no_records_and_bad_inputs(self):
        self.assertEqual(self.read("[    1.000000] nothing here\n")["status"], "no_override_records")
        self.log.write_bytes(b"")
        self.assertEqual(ident.kernel_log(self.log)["status"], "missing_empty_or_oversize")
        link = self.log.with_name("link")
        link.symlink_to(self.log)
        self.assertEqual(ident.kernel_log(link)["status"], "missing_empty_or_oversize")

    def test_values_outside_known_tokens_stay_private(self):
        self.assertEqual(ident.token("ro.build.version.sdk", "'37'"), {"value": "37", "corrected": False})
        self.assertEqual(ident.token("ro.build.version.sdk", "3?"), {"value": "other", "corrected": False})
        self.assertEqual(ident.token("ro.build.version.release", "!6"), {"value": "16", "corrected": True})
        self.assertEqual(ident.token("ro.build.id", PRIVATE)["value"], "other")
        self.assertIsNone(ident.token("ro.build.host", PRIVATE))


def bootcheck(product=None, **changes):
    stock = LOCK["profiles"]["SM-A556B"]["stock"]
    logical = {
        "system": {"status": "digest_match", "matches": ["shared_candidate"]},
        "vendor": {"status": "digest_match", "matches": ["SM-A556B_candidate"]},
        "product": product or {"status": "different_length_unverified", "bytes": 2043125760},
    }
    for part in ("odm", "vendor_dlkm", "system_dlkm"):
        logical[part] = {"status": "digest_match", "matches": ["SM-A556B_stock"], "bytes": stock[part]["bytes"]}
    logical.update(changes)
    return {"scope": "SM-A556B", "recovery": {"status": "orangefox_byi1", "logical": logical}}


class PlanTests(unittest.TestCase):
    def test_plan_keeps_e_untouched_and_b_on_its_own_stock(self):
        self.assertEqual(PLAN["model"], "SM-A556B")
        self.assertEqual(set(PLAN["partitions"]), set(eb_boot_check.PARTS))
        b, e = LOCK["profiles"]["SM-A556B"]["stock"], LOCK["profiles"]["SM-A556E"]["stock"]
        # Variant selection: B product is the BYI1 file, never the BYI4 one.
        self.assertEqual((b["product"]["bytes"], b["product"]["sha256"][:8]), (1885954048, "014fac69"))
        self.assertEqual((e["product"]["bytes"], e["product"]["sha256"][:8]), (1887694848, "4480acd9"))
        reference = json.loads((ROOT / "references/byi1-system-reference.json").read_text())
        self.assertEqual(reference["build"], LOCK["profiles"]["SM-A556B"]["firmware"])
        for key in ("bytes", "sha256"):
            self.assertEqual(reference["partitions"]["product"][key], b["product"][key])
        self.assertEqual(PLAN["identity"]["ro.build.version.incremental"], LOCK["donor"])

    def test_plan_rejects_unsafe_or_ambiguous_changes(self):
        mutations = (
            lambda p: p.update(flash_approved=True),
            lambda p: p.update(hardware="PASS"),
            lambda p: p.update(release_lock_sha256="0" * 64),
            lambda p: p.update(model="SM-A556E"),
            lambda p: p["partitions"].update(product="candidate"),
            lambda p: p["partitions"].pop("odm"),
            lambda p: p["never_written"].remove("vbmeta"),
            lambda p: p["never_written"].append("product"),
            lambda p: p["identity"].update({"ro.build.version.incremental": "A556BXXSIDZI3"}),
            lambda p: p["identity"].update({"ro.build.version.sdk": "38"}),
            lambda p: p.update(product_acceptance=["size_only"]),
        )
        for mutate in mutations:
            plan = copy.deepcopy(PLAN)
            mutate(plan)
            with self.assertRaises((ValueError, KeyError)):
                ident.validate_plan(plan, LOCK)

    def test_incident_readback_blocks_only_on_product(self):
        result = ident.evaluate(PLAN, LOCK, bootcheck())
        self.assertEqual((result["status"], result["blockers"]), ("blocked", ["product"]))
        self.assertEqual(result["remedy"], "restore_verified_byi1_product_with_maintainer_approval")
        product = result["partitions"]["product"]
        self.assertEqual((product["status"], product["mapping_bytes"]), ("not_reference", 2043125760))
        # The verified BYI1 product fits the existing logical mapping.
        self.assertTrue(product["reference_fits_mapping"])
        self.assertFalse(result["flash_approved"])
        self.assertEqual(result["boot"], "NOT TESTED")

    def test_verified_stock_product_clears_the_plan_but_not_the_boot(self):
        match = {"status": "digest_match", "matches": ["SM-A556B_stock"], "bytes": 1885954048}
        result = ident.evaluate(PLAN, LOCK, bootcheck(match))
        self.assertEqual(result["status"], "coherent_pending_boot_test")
        self.assertEqual(result["boot"], "NOT TESTED")

    def test_prefix_restore_counts_only_inside_the_filesystem(self):
        panic = {"product": {"mapping_bytes": 2043125760, "checked_bytes": 1885954048,
                             "reference_prefix": "matches", "status": "prefix_only",
                             "erofs_bytes": 1885954048, "filesystem_exceeds_reference": False}}
        result = ident.evaluate(PLAN, LOCK, bootcheck(), panic)
        self.assertEqual(result["partitions"]["product"]["status"], "verified_prefix")
        self.assertEqual(result["status"], "coherent_pending_boot_test")
        panic["product"].update(erofs_bytes=2010128384, filesystem_exceeds_reference=True)
        self.assertEqual(ident.evaluate(PLAN, LOCK, bootcheck(), panic)["status"], "blocked")
        panic["product"].update(reference_prefix="differs", filesystem_exceeds_reference=False)
        self.assertEqual(ident.evaluate(PLAN, LOCK, bootcheck(), panic)["status"], "blocked")

    def test_wrong_product_provenance_is_blocked(self):
        # E stock product on a B, and a product whose file carries a DZI3 identity.
        other = {"status": "digest_match", "matches": ["SM-A556E_stock"], "bytes": 1887694848}
        result = ident.evaluate(PLAN, LOCK, bootcheck(other))
        self.assertEqual(result["partitions"]["product"]["status"], "other_variant_or_build")
        self.assertEqual(result["status"], "blocked")
        panic = {"product": {"status": "unavailable", "properties": {
            "status": "file_markers", "labels": ["global_dzi3", "global_sdk36"]}}}
        result = ident.evaluate(PLAN, LOCK, None, panic)
        self.assertEqual(result["partitions"]["product"]["identity"], "foreign_global_identity")
        self.assertEqual(result["status"], "blocked")
        # Unlocated strings are a hint, never a verdict on their own.
        panic["product"]["properties"]["status"] = "hints_only"
        result = ident.evaluate(PLAN, LOCK, None, panic)
        self.assertEqual(result["partitions"]["product"]["identity"], "foreign_identity_hint")
        self.assertEqual(result["status"], "incomplete")

    def test_missing_evidence_is_incomplete_not_coherent(self):
        result = ident.evaluate(PLAN, LOCK, {"recovery": {"status": "recovery_or_firmware_unconfirmed"}})
        self.assertEqual(result["status"], "incomplete")
        self.assertEqual(result["missing"], sorted(eb_boot_check.PARTS))
        swapped = bootcheck(vendor={"status": "digest_match", "matches": ["SM-A556E_candidate"]},
                            product={"status": "digest_match", "matches": ["SM-A556B_stock"]})
        self.assertEqual(ident.evaluate(PLAN, LOCK, swapped)["blockers"], ["vendor"])


class CommandTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="identity cli ")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def run_main(self, *argv):
        out = io.StringIO()
        # Offline only: any device call fails the test.
        with contextlib.redirect_stdout(out), patch.object(eb_boot_check, "adb", side_effect=AssertionError):
            code = ident.main(list(argv))
        report = json.loads(out.getvalue())
        self.assertEqual(report["exit_code"], code)
        self.assertNotIn(PRIVATE, out.getvalue())
        return code, report

    def write(self, name, text):
        path = self.tmp / name
        path.write_text(text)
        return path

    def test_props_mode(self):
        args = [f"system={self.write('system', SYSTEM)}", f"vendor={self.write('vendor', VENDOR)}",
                f"odm={self.write('odm', ODM)}"]
        bad = self.write("bad", FOREIGN_PRODUCT)
        good = self.write("good", STOCK_PRODUCT)
        code, report = self.run_main("props", *sum((["--file", a] for a in args + [f"product={bad}"]), []))
        self.assertEqual((code, report["status"]), (3, "identity_replaced"))
        code, report = self.run_main("props", *sum((["--file", a] for a in args + [f"product={good}"]), []))
        self.assertEqual((code, report["status"]), (0, "coherent"))
        with self.assertRaises(ValueError), contextlib.redirect_stdout(io.StringIO()):
            ident.main(["props", "--file", f"prism={good}"])

    def test_plan_and_kmsg_modes(self):
        report = self.write("BootCheck.json", json.dumps(bootcheck()))
        code, result = self.run_main("plan", "--bootcheck", str(report))
        self.assertEqual((code, result["status"]), (3, "blocked"))
        log = self.tmp / "last_kmsg"
        log.write_bytes(incident_log().encode("latin-1"))
        code, result = self.run_main("kmsg", str(log))
        self.assertEqual((code, result["bursts"][0]["attributed"]), (3, "product"))


if __name__ == "__main__":
    unittest.main()
