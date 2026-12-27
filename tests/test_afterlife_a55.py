"""What tells the system and its apps that the phone is an A55, without an image."""
import hashlib
import io
import json
import sys
import unittest
import zipfile
import xml.etree.ElementTree as ElementTree
from pathlib import Path
from unittest import mock

AF = Path(__file__).resolve().parents[1] / 'afterlife'
sys.path.insert(0, str(AF))
import a55_ai as ai  # noqa: E402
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

    def test_the_covers_are_declared_the_way_android_reads_it(self):
        root = ElementTree.fromstring(features.covers())
        self.assertEqual(root.tag, 'permissions')
        self.assertEqual([(e.tag, e.attrib) for e in root], [('feature', {'name': f'com.sec.feature.{name}'}) for name in features.COVERS])
        self.assertEqual(Path(features.COVERS_PATH).parent, Path(features.COVERS_LIKE).parent)

    def test_files_over_bluetooth_come_back(self):
        """init reads a section, then one command a line."""
        self.assertEqual(features.init(), b'on early-init\n    setprop bluetooth.profile.opp.enabled true\n')
        self.assertEqual(Path(features.INIT_PATH).parent, Path(features.INIT_LIKE).parent)



class Stream(io.BytesIO):
    """A file that cannot go back, so zipfile writes checksum and lengths behind each entry, as Samsung's tools do."""
    def seek(self, *place):
        raise OSError('this file cannot go back')


def ai_app():
    chips = [{'name': name, 'flavorNumber': number, 'features': ['FEATURE_WALLPAPER', 'FEATURE_INOUT_PAINTING']}
             for name, number in (('ex2400', '300'), (ai.CHIP, '310'), ('sm8750', '510'))]
    out = Stream()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('classes.dex', b'dex' * 500)
        z.writestr(ai.LIST, json.dumps({'version': 3, 'chipsets': chips}, indent=4))
        z.writestr('resources.arsc', b'\0' * 1001)
    return out.getvalue()


class AiTests(unittest.TestCase):
    def test_the_list_offers_nothing_that_needs_the_model(self):
        old, new = ai_app(), ai.shorten(ai_app())
        with zipfile.ZipFile(io.BytesIO(old)) as before, zipfile.ZipFile(io.BytesIO(new)) as after:
            self.assertIsNone(after.testzip())
            self.assertEqual(json.loads(after.read(ai.LIST)),
                             {'version': 3, 'chipsets': [{'name': ai.CHIP, 'flavorNumber': '310', 'features': []}]})
            self.assertEqual(before.namelist(), after.namelist())
            place, others = before.getinfo(ai.LIST), [name for name in before.namelist() if name != ai.LIST]
            self.assertEqual([before.read(name) for name in others], [after.read(name) for name in others])
        # Only the entry changes, with the 12 bytes about it behind it and in the directory at the end.
        self.assertEqual(len(old), len(new))
        self.assertTrue(place.flag_bits & 8)
        first = place.header_offset + 30 + len(ai.LIST)
        directory = old.rindex(b'PK\1\2', 0, old.rindex(ai.LIST.encode()))
        allowed = {*range(first, first + place.compress_size), *range(first + place.compress_size + 4, first + place.compress_size + 16),
                   *range(directory + 16, directory + 28)}
        self.assertLessEqual({i for i, (a, b) in enumerate(zip(old, new)) if a != b}, allowed)

    def test_only_the_pinned_app_is_changed_and_only_into_the_pinned_one(self):
        old = ai_app()
        with self.assertRaisesRegex(ValueError, 'not the app of the frozen image'):
            ai.patch(old)
        with mock.patch.object(ai, 'BEFORE', hashlib.sha256(old).hexdigest()):
            with self.assertRaisesRegex(ValueError, 'not the one that was checked'):
                ai.patch(old)
            with mock.patch.object(ai, 'AFTER', hashlib.sha256(ai.shorten(old)).hexdigest()):
                self.assertEqual(ai.patch(old), ai.shorten(old))

    def test_nobody_brings_the_model_or_asks_for_it(self):
        self.assertIn('/system/app/VisionModel-Stub', graft.REMOVE_APPS)
        self.assertEqual(features.VALUES['GENAI_SUPPORT_TIME_WEATHER_WALLPAPER'][1], 'None')


if __name__ == '__main__':
    unittest.main()
