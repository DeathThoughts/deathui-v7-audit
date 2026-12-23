"""What stands between a build and a phone, without an image: afterlife/check_art.py."""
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


if __name__ == '__main__':
    unittest.main()
