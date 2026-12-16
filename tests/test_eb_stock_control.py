"""Verify diagnostic evidence without mixing device families or reclassifying a failed gate."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import compare_eb_reference as control


class StockControlTests(unittest.TestCase):
    def test_nine_cases_and_identical_counts_with_different_meaning(self):
        cases = control.read()['cases']
        self.assertEqual(len(cases), 9)
        candidate = cases['candidate-B']['unmatched']
        other = cases['framework-9-B']['unmatched']
        self.assertEqual(len(candidate), len(other))
        self.assertNotEqual(candidate, other)
        self.assertIn(control.SEM, other)
        self.assertNotIn(control.SEM, cases['framework-9-E']['unmatched'])
        self.assertTrue(all(r['verdict'] == 'INCOMPATIBLE' and r['rc'] == 65 for r in cases.values()))

    def test_reject_substitutions_and_promotions(self):
        for mutate in (
            lambda d: d.update(hardware_verified=True),
            lambda d: d.update(flash_approved=True),
            lambda d: d.update(model='SM-A556B'),
            lambda d: d['cases'].pop('matched-9-E'),
            lambda d: d['cases']['candidate-B'].update(unmatched=d['cases']['framework-9-B']['unmatched']),
            lambda d: d['cases']['control-7-E'].update(rc=0),
            lambda d: d['cases']['framework-9-E'].update(properties=[]),
            lambda d: d['cases']['candidate-E'].update(matrix_sha256=d['matrices']['EZJ1']),
            lambda d: d['camera_libraries'].pop(control.AIQ),
            lambda d: d['camera_libraries'].update({control.AIQ: control.load()['camera']['files'][control.AIQ]}),
            lambda d: d.update(checker='0'*64),
        ):
            data = control.read()
            mutate(data)
            with self.assertRaises(ValueError):
                control.verify(data, control.load())

    def test_untrusted_archives_are_rejected_before_parsing(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / 'evidence.zip'
            bad.write_bytes(b'bad')
            with self.assertRaisesRegex(ValueError, 'Wrong evidence archive'):
                control.check_archives(control.read(), bad, bad)
            with self.assertRaisesRegex(ValueError, 'Control digest'):
                control.read(bad)

    def test_tuning_requires_each_scope_and_both_vendors(self):
        path, = control.LOCALTM_FILES
        inventory = {"files": control.LOCALTM_FILES}
        tuning = {"localtm": {"saiv/localtm/pcctune.dat": None,
                              path.removeprefix("system/"): inventory["files"][path]},
                  "overlay": {"keys": 64, "mapped": list("abcde"), "runtime_selection_verified": False}}
        report = {"tuning": tuning, "models": {model: {"verified_swisp_models": 3}
                                               for model in ("SM-A556E", "SM-A556B")}}
        control.check_tuning(report, inventory)
        with self.assertRaisesRegex(ValueError, "LocalTM map differs"):
            control.check_tuning(report, {"files": {path: {}}})
        report["models"]["SM-A556B"]["verified_swisp_models"] = 2
        with self.assertRaisesRegex(ValueError, "Incomplete SwIsp"):
            control.check_tuning(report, inventory)
