"""What stands between a build and a phone, without an image: afterlife/check_art.py and afterlife/graft.py."""
import re
import struct
import sys
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path

AF = Path(__file__).resolve().parents[1] / 'afterlife'
sys.path.insert(0, str(AF))
import art  # noqa: E402
import check_art  # noqa: E402
import graft  # noqa: E402


class PlaceTests(unittest.TestCase):
    def test_every_hook_is_where_its_jar_can_see_it(self):
        """Android's first loader has framework.jar and knoxsdk.jar, and sees nothing of services.jar."""
        first = {'framework', 'knoxsdk'}
        sees = {'framework.jar': first, 'knoxsdk.jar': first, 'services.jar': first | {'services'}}
        found = 0
        for line in (AF / 'hooks.txt').read_text().splitlines():
            if line.startswith('['):
                jar = line.strip('[] ')
            for name in re.findall(r'com\.deathui\.afterlife\.hooks\.(\w+)', line.split('#')[0]):
                place, = (path.relative_to(AF / 'java').parts[0] for path in (AF / 'java').rglob(f'{name}.java'))
                self.assertIn(place, sees[jar], f'{name}, used in {jar}')
                found += 1
        self.assertGreater(found, 20)

    def test_the_first_loader_gets_no_class_that_names_services(self):
        for folder in ('framework', 'knoxsdk'):
            for path in (AF / 'java' / folder).rglob('*.java'):
                self.assertNotRegex(path.read_text(), r'com\.android\.server', path.name)


class CompareTests(unittest.TestCase):
    """What the compiler says about each class, before and after the change."""

    def test_a_class_of_ours_has_to_be_fully_verified(self):
        for status in ('Verified', 'SuperclassValidated', 'VisiblyInitialized'):
            self.assertEqual(check_art.compare({}, {'Lcom/deathui/A;': status}), [])
        # Hooks for services.jar that were in framework.jar had this one, and the check let them pass.
        for status in ('VerifiedNeedsAccessChecks', 'RetryVerificationAtRuntime', 'ErrorResolved'):
            self.assertEqual(check_art.compare({}, {'Lcom/deathui/A;': status}), [f'Lcom/deathui/A;: new -> {status}'])

    def test_a_class_of_the_image_may_not_get_worse(self):
        def one(before, after):
            return check_art.compare({'La/B;': before}, {'La/B;': after})
        self.assertEqual(one('VisiblyInitialized', 'Verified'), [])
        self.assertEqual(one('VerifiedNeedsAccessChecks', 'VerifiedNeedsAccessChecks'), [])
        self.assertEqual(one('RetryVerificationAtRuntime', 'Verified'), [])
        self.assertEqual(one('Verified', 'VerifiedNeedsAccessChecks'), ['La/B;: Verified -> VerifiedNeedsAccessChecks'])
        self.assertEqual(one('VerifiedNeedsAccessChecks', 'RetryVerificationAtRuntime'),
                         ['La/B;: VerifiedNeedsAccessChecks -> RetryVerificationAtRuntime'])

    def test_a_class_may_not_be_gone(self):
        self.assertEqual(check_art.compare({'La/B;': 'Verified'}, {}), ['La/B; is gone'])

    def test_a_status_that_nobody_knows_stops_the_check(self):
        with self.assertRaises(ValueError):
            check_art.compare({}, {'La/B;': 'SomethingNew'})


class ProfileTests(unittest.TestCase):
    def test_the_original_of_a_hooked_method_stays_as_important(self):
        moved = check_art.taken('take  La/B;->c(I)Z   x.Hook\ncall  La/B;->d()V  La/C;->e()V  1  x.Hook\n')
        self.assertEqual(moved, {'La/B;->c(I)Z': 'La/B;->real$c(I)Z'})
        self.assertEqual(check_art.new_profile('HSPLa/B;->c(I)Z\nLa/B;\nPLa/B;->d()V', moved, ['Lx/Hook;->*']).splitlines(),
                         ['HSPLa/B;->c(I)Z', 'HSPLa/B;->real$c(I)Z', 'La/B;', 'PLa/B;->d()V', 'HSPLx/Hook;->*'])

    def test_our_classes_are_in_the_profile_of_their_file(self):
        boot, services = (check_art.our_methods(AF / 'java', *folders) for folders in (('framework', 'knoxsdk'), ('services',)))
        self.assertIn('Lcom/deathui/afterlife/Afterlife;->*', boot)
        self.assertIn('Lcom/deathui/afterlife/hooks/GuardHook;->*', services)
        self.assertFalse(set(boot) & set(services))

    def test_a_profile_counts_again_when_the_numbers_did_not_move(self):
        def profile(*rows):
            table = struct.pack('<H', len(rows)) + b''.join(struct.pack('<IIIH', *row[1:], len(row[0])) + row[0].encode() for row in rows)
            return b'pro\0' + b'016\0' + struct.pack('<5I', 1, 0, 28, len(table), 0) + table
        old = profile(('a.jar', 1, 10, 20), ('a.jar!classes2.dex', 2, 30, 40), ('b.jar', 3, 50, 60))
        known = {'a.jar': (0xffffffff, 10, 20), 'a.jar!classes2.dex': (8, 30, 41)}  # the second one has another method now
        self.assertEqual(art.renew(old, known), profile(('a.jar', 0xffffffff, 10, 20), ('a.jar!classes2.dex', 2, 30, 40), ('b.jar', 3, 50, 60)))

    def test_the_dex_files_of_a_jar_by_their_names_in_a_profile(self):
        def dex(types, methods):
            return b'dex\n039\0'.ljust(0x40, b'\0') + struct.pack('<I', types) + bytes(0x14) + struct.pack('<I', methods) + bytes(16)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'a.jar'
            with zipfile.ZipFile(path, 'w') as jar:
                for name, data in {'classes.dex': dex(10, 20), 'classes2.dex': dex(30, 40), 'res/x.dex': b''}.items():
                    jar.writestr(name, data)
            self.assertEqual(art.dexes(path), {'a.jar': (zlib.crc32(dex(10, 20)), 10, 20), 'a.jar!classes2.dex': (zlib.crc32(dex(30, 40)), 30, 40)})


class VersionTests(unittest.TestCase):
    PROPS = {
        '/system/build.prop': """ro.system.build.fingerprint=samsung/r14sxxx/a55x:17/CP2A.260605.016/S741BXXS3AZK1:user/release-keys
ro.system.build.version.incremental=S741BXXS3AZK1
ro.build.PDA=S741BXXS3AZK1
ro.build.display.id=DeathUI-REVIVED [A55X] [S741BXXS3AZK1] [BETA - BUILD 1]
ro.build.version.incremental=S741BXXS3AZK1
""",
        '/system/system_ext/etc/build.prop': """ro.system_ext.build.fingerprint=samsung/r14sxxx/a55x:17/CP2A.260605.016/S741BXXS3AZK1:user/release-keys
ro.system_ext.build.version.incremental=S741BXXS3AZK1
"""}

    def test_only_the_lines_that_make_it_an_update_change(self):
        for path, text in self.PROPS.items():
            new = graft.new_props(path, text).splitlines()
            if path == '/system/build.prop':
                self.assertEqual([new.pop() for _ in graft.DEFAULTS][::-1], [
                    'persist.bluetooth.a2dp_offload.disabled=true', 'persist.dm.passive.display_brightness=84,84',
                    'persist.dm.passive.ambient_brightness=200,3500', 'bluetooth.device_id.version=0x0201',
                    'bluetooth.server.automatic_turn_on=true'])
            for before, after in zip(text.splitlines(), new, strict=True):
                name = before.split('=')[0]
                if name in graft.VERSION_LINES[path]:
                    self.assertEqual(after, before.replace('S741BXXS3AZK1', 'S741BXXS3AZK1.rev4'))
                    self.assertLess(len(after.split('=')[1]), 92)  # a longer value of a property is lost
                elif name == 'ro.build.display.id':
                    self.assertEqual(after, 'ro.build.display.id=DeathUI-REVIVED [A55X] [S741BXXS3AZK1] [STABLE - BUILD 2]')
                else:
                    self.assertEqual(after, before)

    def test_another_build_prop_stops_it(self):
        path, text = '/system/build.prop', self.PROPS['/system/build.prop']
        for wrong in (text.replace('ro.build.version.incremental=', 'x='), text + 'ro.build.display.id=twice\n', text.replace('AZK1', 'AZK2'),
                      text + 'persist.bluetooth.a2dp_offload.disabled=false\n', text + 'persist.dm.passive.ambient_brightness=1,2\n',
                      text.rstrip('\n'), graft.new_props(path, text)):
            with self.assertRaises(ValueError):
                graft.new_props(path, wrong)

    def test_knox_guard_is_out_as_a_whole(self):
        """Its service waited 75 seconds at every start. Its two apps without it, or the other way round, was never the plan."""
        self.assertLessEqual({'/system/priv-app/KnoxGuard', '/system/priv-app/SIAAgent'}, set(graft.REMOVE_APPS))
        rule, = (line.split() for line in (AF / 'hooks.txt').read_text().splitlines() if line.endswith('KnoxGuardHook'))
        self.assertEqual(rule[0:4:3], ['call', '1'])  # one place: another question about a factory build would be another service
        self.assertIn('SystemServer;->startOtherServices(', rule[1])
        self.assertEqual(rule[2], 'Landroid/os/FactoryTest;->isFactoryBinary()Z')
        hook = (AF / 'java/services/com/deathui/afterlife/hooks/KnoxGuardHook.java').read_text()
        self.assertIn('return true;', hook)
        self.assertNotIn('Afterlife.', hook)  # no toggle

    def test_the_profiles_go_in_where_they_came_from(self):
        self.assertLessEqual({(path.rsplit('/', 1)[1], path) for path in check_art.PROFILES}, set(graft.REPLACE.items()))


if __name__ == '__main__':
    unittest.main()
