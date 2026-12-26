"""The feature list that describes the A55 to the system, without an image."""
import sys
import unittest
from pathlib import Path

AF = Path(__file__).resolve().parents[1] / 'afterlife'
sys.path.insert(0, str(AF))
import a55_features as features  # noqa: E402


def feature_list(values):
    """A list like Samsung's, with a byte order mark and other features around ours."""
    lines = [features.line('COMMON_CONFIG_TEST_VERSION', '90000')]
    for name, value in values.items():
        lines += [features.line(name, value), features.line(f'{name}_OTHER', 'é & more')]
    head = '\ufeff<?xml  version="1.0" encoding="UTF-8" ?>\n<SecFloatingFeatureSet>\n'
    return (head + ''.join(lines) + '</SecFloatingFeatureSet>\n').encode()


DONOR = {name: donor for name, (donor, _) in features.VALUES.items()}
A55 = {name: a55 for name, (_, a55) in features.VALUES.items() if a55 is not None}


class FeatureTests(unittest.TestCase):
    def test_it_changes_the_values_and_nothing_else(self):
        old = feature_list(DONOR).splitlines(True)
        new = features.patch(b''.join(old)).splitlines(True)
        features.check(b''.join(new))
        ours = tuple(f'<{features.PREFIX}{name}>'.encode() for name in features.VALUES)
        rest = [[line for line in lines if not line.strip().startswith(ours)] for lines in (old, new)]
        self.assertEqual(*rest)
        self.assertEqual(len(old) - len(new), len(DONOR) - len(A55))
        self.assertTrue(b''.join(new).startswith(b'\xef\xbb\xbf<?xml'))

    def test_it_refuses_another_list(self):
        name = 'LCD_CONFIG_HW_MDNIE'
        good = feature_list(DONOR)
        for wrong in (feature_list({**DONOR, name: 'OTHER'}),                                # another value
                      feature_list({k: v for k, v in DONOR.items() if k != name}),           # not there
                      good.replace(b'</Sec', features.line(name, 'SLSI').encode() + b'</Sec', 1),  # twice
                      features.patch(good)):                                                 # changed already
            with self.assertRaisesRegex(ValueError, name):
                features.patch(wrong)

    def test_the_check_tells_what_is_wrong(self):
        with self.assertRaisesRegex(ValueError, "LCD_CONFIG_HW_MDNIE: 'SLSI' instead of 'DDI'"):
            features.check(feature_list(DONOR))
        with self.assertRaisesRegex(ValueError, "SETTINGS_CONFIG_FCC_ID: 'X' instead of None"):
            features.check(feature_list({**A55, 'SETTINGS_CONFIG_FCC_ID': 'X'}))

    def test_the_heat_policy_keeps_its_name(self):
        name, value = features.HEAT
        self.assertNotIn(name, features.VALUES)  # it is the key of the A55's policy inside framework.jar
        self.assertEqual(value, 'siop_r14s_s5e9955')


if __name__ == '__main__':
    unittest.main()
