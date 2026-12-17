"""Offline regression tests for the matched stock and frozen compatibility checks."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import replay_eb_controls as replay

CASES = replay.reference.read()["cases"]


def log(rows):
    return ("\x1b[31mERROR: The following instances are in the device manifest but not specified in "
            "framework compatibility matrix:\n" + "\n".join(rows) + "\nSuggested fix:\x1b[0m\nINCOMPATIBLE\n")


class ReplayTests(unittest.TestCase):
    def test_missing_duplicate_or_conflicting_diagnostics(self):
        rows = CASES["control-7-E"]["unmatched"]
        output = log(rows)
        self.assertEqual(replay.findings(65, output.replace("\n", "\r\n")), rows)
        for rc, data in ((0, output), (127, output), (65, ""), (65, log([])), (65, "INCOMPATIBLE\n"),
                         (65, log(rows + rows)), (65, output + "COMPATIBLE\n"), (65, output * 2)):
            with self.subTest(rc=rc, data=data[:20]), self.assertRaises(ValueError):
                replay.findings(rc, data)

    def test_same_count_different_instance_fails(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            matrix = root / replay.reference.FW
            matrix.parent.mkdir(parents=True)
            matrix.write_bytes(b"matrix")
            expected = dict(CASES["candidate-B"], matrix_sha256=replay.eb.file_hash(matrix))
            other = CASES["framework-9-B"]["unmatched"]
            self.assertEqual(len(expected["unmatched"]), len(other))
            proc = subprocess.CompletedProcess([], 65, log(other), "")
            with patch.object(replay.subprocess, "run", return_value=proc):
                with self.assertRaisesRegex(ValueError, "findings changed"):
                    replay.evaluate("checker", root, root, expected)
                matrix.write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError, "Wrong matrix"):
                    replay.evaluate("checker", root, root, expected)

    def test_unrecognized_checker_stops_before_execution(self):
        with tempfile.TemporaryDirectory() as temp:
            bad = Path(temp) / "checker"
            bad.write_bytes(b"other")
            with patch.object(replay.subprocess, "run") as runner:
                with self.assertRaisesRegex(ValueError, "Unexpected checkvintf"):
                    replay.replay(Path(temp), bad)
                runner.assert_not_called()

    def test_wrong_target_never_reaches_checker(self):
        bad = {replay.reference.FW: b"other", replay.MANIFEST: b"stock"}
        with patch.object(replay.subprocess, "run") as runner:
            for target in ({}, bad, dict(bad, other=b"extra")):
                with self.assertRaises(ValueError):
                    replay.byi1_trials("checker", Path("."), Path("."), target, CASES, "E")
            runner.assert_not_called()

    def test_staged_inputs_same_device_per_pair_and_separate_regions(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            tool = root / "checker"
            tool.write_bytes(b"fixture")
            with ZipFile(root / "base.zip", "w") as z:
                z.writestr("matrix-readback.xml", b"frozen")
            cases = {}
            for key in "EB":
                with ZipFile(root / f"stock_{key}.zip", "w") as z:
                    z.writestr(key + "-apex-info-list.xml", key)
                    z.writestr(key + "-stock-control-exit-code.txt", "65")
                    z.writestr(key + "-stock-control-checkvintf.log", log(CASES["control-7-" + key]["unmatched"]))
                    z.writestr("xml/vendor/vendor/etc/vintf/manifest.xml", key)
                    for directory, name, content in (("stock", "control-7-", key.encode()), ("rom", "candidate-", b"frozen")):
                        z.writestr("xml/" + directory + "/" + replay.reference.FW, b"donor" if directory == "rom" else content)
                        z.writestr("xml/" + directory + "/" + replay.MANIFEST, b"manifest-" + content)
                        z.writestr("xml/" + directory + "/system_ext/etc/vintf/manifest.xml", directory)
                        cases[name + key] = dict(CASES[name + key], matrix_sha256=replay.eb.digest(content))

            seen = {"B": [], "E": []}

            def fake(args, **kwargs):
                roots = {entry.split(":", 1)[0]: Path(entry.split(":", 1)[1])
                         for flag, entry in zip(args, args[1:]) if flag == "--dirmap"}
                self.assertEqual(set(roots), {"/system", "/system_ext", "/product", "/vendor", "/odm", "/apex"})
                key = (roots["/vendor"] / "etc/vintf/manifest.xml").read_text()
                self.assertEqual((roots["/apex"] / "apex-info-list.xml").read_text(), key)
                matrix = (roots["/system"] / "etc/vintf/compatibility_matrix.device.xml").read_bytes()
                manifest = (roots["/system"] / "etc/vintf/manifest.xml").read_bytes()
                extra = (roots["/system_ext"] / "etc/vintf/manifest.xml").read_text()
                seen[key].append((matrix, manifest, extra))
                case = ("candidate-" if matrix == b"frozen" else "control-7-") + key
                return subprocess.CompletedProcess(args, 65, log(cases[case]["unmatched"]), "")

            with patch.object(replay.reference, "CHECKER", replay.eb.file_hash(tool)), \
                    patch.object(replay.reference, "read", return_value={"cases": cases}), \
                    patch.object(replay.eb, "check_report") as validate, \
                    patch.object(replay.subprocess, "run", side_effect=fake) as runner:
                result = replay.replay(root, tool)
            self.assertEqual({c.args[1] for c in validate.call_args_list}, {"base", "validation", "stock_E", "stock_B"})
            self.assertEqual(runner.call_count, 10)
            self.assertFalse(result["flash_approved"] or result["hardware_verified"])
            for model, firmware in replay.eb.MODELS.items():
                row = result["models"][model]
                self.assertEqual(row["firmware"], firmware)
                self.assertEqual((row["stock_rc"], row["candidate_rc"]), (65, 65))
                self.assertEqual(row["common"], CASES["control-7-" + model[-1]]["unmatched"])
                self.assertEqual(len(row["candidate_only"]), 5)
                self.assertEqual(row["stock_only"], [])
                key = model[-1].encode()
                self.assertEqual(seen[model[-1]], [
                    (key, b"manifest-" + key, "stock"),
                    (b"frozen", b"manifest-frozen", "rom"),
                    (b"frozen", b"manifest-B", "rom"),
                    (b"B", b"manifest-frozen", "rom"),
                    (b"B", b"manifest-B", "rom"),
                ])
                trials = row["byi1_framework_trials"]
                self.assertEqual(set(trials), {"manifest_only", "matrix_only", "both"})
                for name, trial in trials.items():
                    self.assertEqual(trial["rc"], 65)
                    expected = "candidate-" + model[-1] if name == "manifest_only" else "control-7-B"
                    self.assertEqual(trial["unmatched"], CASES[expected]["unmatched"])
