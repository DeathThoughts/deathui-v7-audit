"""Offline design examples only. No updater, keys, endpoints or installation capability."""
from copy import deepcopy
import hashlib
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from eb_release import MODELS, load, require

REFERENCE = load()


def fake_hash(label):
    return hashlib.sha256(("offline-fixture/" + label).encode()).hexdigest()


def example(model):
    stock = REFERENCE["profiles"][model]["stock"]
    partitions = {k: stock[k]["sha256"] for k in ("odm", "vendor_boot", "vendor_dlkm", "system_dlkm")}
    partitions.update(vendor=fake_hash(model + "/vendor"), system=fake_hash("old"))
    local = dict(model=model, firmware=MODELS[model], channel="experimental", layout=fake_hash(model + "/layout"),
                 installed=partitions, sequence=7, rollback_floor=4, allocation=8192)
    proposal = dict(model=model, firmware=MODELS[model], channel="experimental", layout=local["layout"],
                    source=partitions.copy(), target=dict(partitions, system=fake_hash("next")),
                    size=4096, sequence=8, version="0.0.8-fixture", rollback_index=5,
                    package_sha256=fake_hash("fixture-package"))
    # Stand-ins for results from trusted local components, never remote metadata fields.
    evidence = dict(trusted_metadata=True, trusted_payload=True, rollback_supported=True,
                    atomic_recovery=True, verified_readback=True,
                    package_sha256=fake_hash("fixture-package"), system_sha256=fake_hash("next"))
    return local, proposal, evidence


def evaluate(local, proposed, evidence):
    """Reject examples that violate the draft. Even a valid example is never deployable."""
    require(proposed.keys() == {"model", "firmware", "channel", "layout", "source", "target", "size",
                                "sequence", "version", "rollback_index", "package_sha256"}, "Unexpected fields")
    for flag in ("trusted_metadata", "trusted_payload", "rollback_supported", "atomic_recovery", "verified_readback"):
        require(evidence.get(flag) is True, "Missing trusted result")
    require(local["model"] in MODELS and MODELS[local["model"]] == local["firmware"], "Unsupported device")
    for field in ("model", "firmware", "layout", "channel"):
        require(proposed[field] == local[field], "Incompatible " + field)
    require(local["channel"] == "experimental", "Only the experimental channel has a draft")
    require(proposed["source"] == local["installed"], "Wrong source")
    require(set(proposed["target"]) == set(local["installed"]), "Partition set changed")
    changed = {k for k, v in proposed["target"].items() if local["installed"][k] != v}
    require(changed == {"system"}, "Only the common system may change in this draft")
    for value in [proposed["package_sha256"], proposed["layout"], *proposed["source"].values(),
                  *proposed["target"].values()]:
        require(isinstance(value, str) and len(value) == 64 and set(value) <= set("0123456789abcdef"),
                "Invalid digest")
    require(proposed["target"]["system"] == evidence.get("system_sha256") and
            proposed["package_sha256"] == evidence.get("package_sha256"), "Integrity failure")
    require(all(type(proposed[k]) is int for k in ("sequence", "size", "rollback_index")), "Expected integers")
    require(proposed["sequence"] > local["sequence"] and proposed["version"] == f"0.0.{proposed['sequence']}-fixture",
            "Version mismatch or replay")
    require(proposed["rollback_index"] >= local["rollback_floor"], "Downgrade")
    require(0 < proposed["size"] <= local["allocation"] and proposed["size"] % 4096 == 0, "Allocation")
    return dict(contract_consistent=True, deployable=False, flash_approved=False)


class OtaDraftTests(unittest.TestCase):
    def test_models_remain_offline(self):
        for model in MODELS:
            self.assertEqual(evaluate(*example(model)), dict(contract_consistent=True,
                                                             deployable=False, flash_approved=False))

    def test_reject_cross_model_and_unknown(self):
        e, b = example("SM-A556E"), example("SM-A556B")
        with self.assertRaises(ValueError):
            evaluate(e[0], b[1], b[2])
        for model in ("SM-A5560", "SM-A556B"):
            changed = deepcopy(e)
            changed[0]["model"] = changed[1]["model"] = model
            with self.assertRaises(ValueError):
                evaluate(*changed)

    def test_require_independent_trust_and_recovery(self):
        for flag in example("SM-A556B")[2]:
            local, proposal, evidence = example("SM-A556B")
            evidence.pop(flag)
            with self.subTest(flag=flag), self.assertRaises(ValueError):
                evaluate(local, proposal, evidence)

    def test_reject_downgrade_mixed_channels_and_bad_metadata(self):
        for field, value in [("firmware", "A556BXXSABYI1"), ("channel", "stable"),
                             ("version", "1.0.7"), ("sequence", 7), ("rollback_index", 3),
                             ("rollback_index", True), ("size", 12288), ("size", -1),
                             ("layout", fake_hash("different")), ("package_sha256", "wrong"),
                             ("trusted_metadata", True)]:
            local, proposal, evidence = example("SM-A556E")
            proposal[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                evaluate(local, proposal, evidence)

    def test_reject_partition_drift(self):
        for side, part in [("source", "system"), ("source", "vendor"), ("source", "odm"),
                           ("target", "system"), ("target", "vendor"), ("target", "vendor_boot"),
                           ("target", "boot"), ("target", "vendor_dlkm"), ("target", "system_dlkm")]:
            local, proposal, evidence = example("SM-A556B")
            proposal[side][part] = fake_hash("bad")
            with self.subTest(side=side, part=part), self.assertRaises(ValueError):
                evaluate(local, proposal, evidence)
