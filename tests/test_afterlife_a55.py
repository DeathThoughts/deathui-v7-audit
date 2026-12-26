"""The two changes that describe the A55 to the system, without an image: the feature list and the heat policy."""
import hashlib
import io
import re
import shutil
import sys
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from unittest import mock

AF = Path(__file__).resolve().parents[1] / 'afterlife'
sys.path.insert(0, str(AF))
import a55_features as features  # noqa: E402
import a55_heat as heat  # noqa: E402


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

    def test_the_name_of_the_policy_is_the_key_of_its_files(self):
        self.assertEqual(features.VALUES['SYSTEM_CONFIG_SIOP_POLICY_FILENAME'], (heat.DONOR, heat.A55))
        self.assertIn('_a55x_', heat.A55)  # what the framework looks for


def policy():
    """A made-up policy in which every place of ours has another value, with some that are not ours."""
    root = ET.Element('siop_document')
    for place in [*heat.REMOVE, *heat.CHANGES, "scenarios/scenario[@name='FOTA']/limiter[@name='Charging']"]:
        here = root
        for step in place.split('/'):
            tag, keys = step.split('[')[0], dict(re.findall(r"@(\w+)='([^']*)'", step))
            found = [child for child in here if child.tag == tag and {k: child.get(k) for k in ('name', 'region') if child.get(k)} == keys]
            here = found[0] if found else ET.SubElement(here, tag, keys)
        for name in heat.CHANGES.get(place, {}):
            here.set(name, '1')
    head = b'<?xml version="1.0" encoding="UTF-8"?>\n\n<!DOCTYPE siop_document [\n<!ELEMENT siop_document (a)>\n]>\n'
    return head + ET.tostring(root) + b'\n' + b' ' * 400 + b'\n'


def app(model, key=heat.DONOR, method=zipfile.ZIP_STORED):
    """A made-up APK with the three encrypted files between two others."""
    made = io.BytesIO()
    with zipfile.ZipFile(made, 'w') as z:
        z.writestr('classes.dex', b'dex' * 100, zipfile.ZIP_STORED)
        for name, text in ((heat.SHARED[0], b'<a/>'), (heat.MODEL, model), (heat.SHARED[1], b'<b/>\n')):
            z.writestr(zipfile.ZipInfo(name, (2020, 1, 1, 0, 0, 0)), heat.crypt('-e', key, bytes(range(16)) + text), method)
        z.writestr('res/x.xml', b'text ' * 50, zipfile.ZIP_DEFLATED)
    return made.getvalue()


@unittest.skipUnless(shutil.which('openssl'), 'needs openssl')
class HeatTests(unittest.TestCase):
    def test_the_app_gets_the_a55s_policy(self):
        old, text = app(policy()), policy()
        new = heat.swap(old)
        self.assertEqual(len(new), len(old))
        with zipfile.ZipFile(io.BytesIO(old)) as before, zipfile.ZipFile(io.BytesIO(new)) as after:
            self.assertIsNone(after.testzip())
            self.assertEqual([i.header_offset for i in before.infolist()], [i.header_offset for i in after.infolist()])
            for name in ('classes.dex', 'res/x.xml'):
                self.assertEqual(before.read(name), after.read(name))
            for name in heat.SHARED:
                self.assertEqual(heat.crypt('-d', heat.DONOR, before.read(name)), heat.crypt('-d', heat.A55, after.read(name)))
            model = heat.crypt('-d', heat.A55, after.read(heat.MODEL))
        self.assertEqual(len(model), len(text))
        self.assertEqual(model[:model.index(b'<siop')], text[:text.index(b'<siop')])  # with its document type
        root = ET.fromstring(model)
        for place in heat.REMOVE:
            self.assertEqual(root.findall(place), [])
        for place, values in heat.CHANGES.items():
            element = heat.one(root, place)
            self.assertEqual({name: element.get(name) for name in values}, values)
        heat.one(root, "scenarios/scenario[@name='FOTA']/limiter[@name='Charging']")  # not ours, so it stays

    def test_it_refuses_another_app(self):
        with self.assertRaisesRegex(ValueError, 'not the app of the frozen image'):
            heat.patch(app(policy()))
        with mock.patch.object(heat, 'BEFORE', hashlib.sha256(app(policy())).hexdigest()):
            with self.assertRaisesRegex(ValueError, 'not the one that was checked'):
                heat.patch(app(policy()))
        with self.assertRaisesRegex(ValueError, 'is not the key of this file|substring not found'):
            heat.swap(app(policy(), key='siop_r13s_s5e9945'))
        with self.assertRaisesRegex(ValueError, 'lie in the APK as it is'):
            heat.swap(app(policy(), method=zipfile.ZIP_DEFLATED))
        with self.assertRaisesRegex(ValueError, 'NPUStateMax'):
            heat.swap(app(policy().replace(b'NPUStateMax', b'NpuStateMax')))
        with self.assertRaisesRegex(ValueError, 'does not fit'):
            heat.swap(app(policy().replace(b' ' * 400, b'')))


class LimitTests(unittest.TestCase):
    """The numbers have to make sense together, whatever phone they are for."""

    def test_every_list_has_a_value_for_each_temperature(self):
        for place, values in heat.CHANGES.items():
            if 'formula' in values:
                self.assertEqual(values['formula'].count('*'), values['temp'].count('.'), place)
                continue
            steps = {name: value.split(':') for name, value in values.items() if value and ':' in value}
            if 'temp' in steps:
                temperatures = [int(t) for t in steps['temp']]
                self.assertEqual(temperatures, sorted(temperatures), place)
            self.assertLessEqual(len({len(step) for step in steps.values()}), 1, place)

    def test_a_hotter_phone_is_never_faster(self):
        for place, values in heat.CHANGES.items():
            for name in {'min', 'min_high', 'value'} & set(values):
                if re.search('FreqMax|OverLimit|Brightness', place):
                    speeds = [int(v) for v in values[name].split(':') if v != '-1']
                    self.assertEqual(speeds, sorted(speeds, reverse=True), place)


if __name__ == '__main__':
    unittest.main()
