"""What tells the system and its apps that the phone is an A55, without an image."""
import sys
import unittest
import xml.etree.ElementTree as ElementTree
from pathlib import Path

AF = Path(__file__).resolve().parents[1] / 'afterlife'
sys.path.insert(0, str(AF))
import a55_features as features  # noqa: E402
import graft  # noqa: E402


def feature_list(values):
    """A list like Samsung's, with a byte order mark and other features around ours."""
    lines = [features.line('COMMON_CONFIG_TEST_VERSION', '90000'), features.line(*features.HEAT)]
    for name, value in values.items():
        lines += [features.line(name, value), features.line(f'{name}_OTHER', 'é & more')]
    head = '\ufeff<?xml  version="1.0" encoding="UTF-8" ?>\n<SecFloatingFeatureSet>\n'
    return (head + ''.join(lines) + '</SecFloatingFeatureSet>\n').encode()


LIBS = 'CAMERA_CONFIG_VENDOR_LIB_INFO'
DONOR = {name: donor for name, (donor, _) in features.VALUES.items() if donor is not None}
DONOR[LIBS] = 'food.samsung.v1,selfie_correction.samsung.v2,llhdr.arcsoft.v4,food.samsung.v1'
A55 = {name: a55 for name, (_, a55) in features.VALUES.items() if a55 is not None}
A55[LIBS] = 'food.samsung.v1,llhdr.arcsoft.v4,food.samsung.v1,selfie_correction.samsung.v1,mfhdr.arcsoft.v2'


class FeatureTests(unittest.TestCase):
    def test_it_changes_the_values_and_nothing_else(self):
        old = feature_list(DONOR).splitlines(True)
        new = features.patch(b''.join(old)).splitlines(True)
        features.check(b''.join(new))
        found = features.values(b''.join(new).decode())
        self.assertEqual({name: found[name] for name in A55}, A55)
        ours = tuple(f'<{features.PREFIX}{name}>'.encode() for name in (*features.VALUES, *features.WORDS))
        rest = [[line for line in lines if not line.strip().startswith(ours)] for lines in (old, new)]
        self.assertEqual(*rest)
        self.assertEqual(len(old) - len(new), len(DONOR) - len(A55))
        self.assertTrue(b''.join(new).startswith(b'\xef\xbb\xbf<?xml'))

    def test_it_refuses_another_list(self):
        name = 'LCD_CONFIG_HW_MDNIE'
        good = feature_list(DONOR)
        for wrong in (feature_list({**DONOR, name: 'OTHER'}),                                # another value
                      feature_list({k: v for k, v in DONOR.items() if k != name}),           # not there
                      good.replace(b'</Sec', features.line(name, 'SLSI').encode() + b'</Sec', 1)):  # twice
            with self.assertRaisesRegex(ValueError, name):
                features.patch(wrong)
        with self.assertRaises(ValueError):                                                  # changed already
            features.patch(features.patch(good))
        new = 'LOCKSCREEN_CONFIG_SUBDISPLAY_POLICY'
        for name, value in ((LIBS, 'food.samsung.v1'), (LIBS, DONOR[LIBS] + ',mfhdr.arcsoft.v2'), (new, 'AOD')):
            with self.assertRaisesRegex(ValueError, name):
                features.patch(feature_list({**DONOR, name: value}))

    def test_the_check_tells_what_is_wrong(self):
        with self.assertRaisesRegex(ValueError, "LCD_CONFIG_HW_MDNIE: 'SLSI' instead of 'DDI'"):
            features.check(feature_list(DONOR))
        with self.assertRaisesRegex(ValueError, "SETTINGS_CONFIG_FCC_ID: 'X' instead of None"):
            features.check(feature_list({**A55, 'SETTINGS_CONFIG_FCC_ID': 'X'}))
        with self.assertRaisesRegex(ValueError, f'{LIBS}: no mfhdr.arcsoft.v2'):
            features.check(feature_list({**A55, LIBS: 'selfie_correction.samsung.v1'}))
        with self.assertRaisesRegex(ValueError, f'{LIBS}: selfie_correction.samsung.v2 is there'):
            features.check(feature_list({**A55, LIBS: A55[LIBS] + ',selfie_correction.samsung.v2'}))

    def test_the_heat_policy_keeps_its_name(self):
        name, value = features.HEAT
        self.assertNotIn(name, features.VALUES)
        good = feature_list(DONOR)
        self.assertIn(features.line(name, value).encode(), features.patch(good))
        # The A55's own name would look right, but the policy inside framework.jar could not be opened with it.
        with self.assertRaisesRegex(ValueError, name):
            features.patch(good.replace(value.encode(), b'siop_a55x_s5e8845'))

    def test_what_the_maintainer_keeps(self):
        """Portrait videos, Auto Trim, the weather wallpaper and the placeholder of its model (27 December 2026)."""
        for word in ('PORTRAITVIDEO', 'MEDIA_CONTEXT_ANALYZER', 'TIME_WEATHER_WALLPAPER'):
            self.assertEqual([name for name in features.VALUES if word in name], [])
        self.assertFalse([path for path in graft.REMOVE_APPS if 'VisionModel' in path])

    def test_the_covers_are_declared_the_way_android_reads_it(self):
        root = ElementTree.fromstring(features.covers())
        self.assertEqual(root.tag, 'permissions')
        self.assertEqual([(e.tag, e.attrib) for e in root], [('feature', {'name': f'com.sec.feature.{name}'}) for name in features.COVERS])
        self.assertEqual(Path(features.COVERS_PATH).parent, Path(features.COVERS_LIKE).parent)

    def test_files_over_bluetooth_come_back(self):
        """init reads a section, then one command a line."""
        self.assertEqual(features.init(), b'on early-init\n    setprop bluetooth.profile.opp.enabled true\n')
        self.assertEqual(Path(features.INIT_PATH).parent, Path(features.INIT_LIKE).parent)


if __name__ == '__main__':
    unittest.main()
