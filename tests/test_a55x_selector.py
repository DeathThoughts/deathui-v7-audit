import errno
import itertools
import json
from pathlib import Path
import subprocess
import tempfile
import unittest


A55X = Path(__file__).resolve().parents[1] / 'recovery' / 'a55x'
OVERLAY = A55X / 'overlay' / 'vendor_ramdisk'
FIXTURES = A55X / 'tests'
STOCK_BANK = '6.1.93-android14-11'
LINEAGE_BANK = '6.1.177-g8037df8b3a8c'
OLD_PROFILES = (FIXTURES / 'profiles-fox12_1.tsv').read_text(encoding='utf-8')
RELEASE = json.loads((A55X / 'pins.json').read_text(encoding='utf-8'))['thanatos_1_2']['uname_release']
VERSION = '#1 SMP PREEMPT Sun Dec  6 04:00:26 EET 2026'
PRECEDENCE_ROWS = (
    '*\t*\tfallback\n',
    '6.1.177\t*\tbase\n',
    f'{RELEASE}\t*\trelease\n',
    f'{RELEASE}\t{VERSION}\texact\n',
)


class SelectorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.harness = Path(work.name) / 'selector'
        cls.table = Path(work.name) / 'profiles.tsv'
        subprocess.run([
            'cc', '-std=c11', '-D_DEFAULT_SOURCE', '-Wall', '-Wextra', '-Werror',
            '-I', str(FIXTURES), str(OVERLAY / 'module_selector.c'),
            str(FIXTURES / 'selector_harness.c'), '-o', str(cls.harness),
        ], check=True, timeout=30)

    def check_selection(self, table, release, version, *, bank=None, error=None):
        self.table.write_text(table, encoding='utf-8')
        proc = subprocess.run(
            [self.harness, self.table, release, version],
            capture_output=True, text=True, timeout=5,
        )
        self.assertEqual(proc.stderr, '')
        if error is None:
            self.assertEqual((proc.returncode, proc.stdout), (0, bank + '\n'))
        else:
            self.assertEqual((proc.returncode, proc.stdout), (2, f'{error}\n'))

    def test_pinned_profiles(self):
        table = (OVERLAY / 'profiles.tsv').read_text(encoding='utf-8')
        for release, bank in (
            ('6.1.93-android14-11', STOCK_BANK),
            (RELEASE, STOCK_BANK),
            ('6.1.177-g8037df8b3a8c', LINEAGE_BANK),
            ('6.1.177-Thanatos-other', LINEAGE_BANK),
            ('6.1.999-unknown', STOCK_BANK),
        ):
            with self.subTest(release=release):
                self.check_selection(table, release, VERSION, bank=bank)

    def test_fox12_1_base_rules_and_missing_fallback(self):
        for release, bank in (
            ('6.1.93', STOCK_BANK),
            ('6.1.93-android14-11', STOCK_BANK),
            ('6.1.93+local', STOCK_BANK),
            (RELEASE, LINEAGE_BANK),
            ('6.1.177-g8037df8b3a8c', LINEAGE_BANK),
        ):
            with self.subTest(release=release):
                self.check_selection(OLD_PROFILES, release, VERSION, bank=bank)
        self.check_selection(OLD_PROFILES, '6.1.999-unknown', VERSION, error=errno.ENOENT)

    def test_highest_precedence_wins_in_either_order(self):
        for rank, bank in enumerate(('fallback', 'base', 'release', 'exact'), 1):
            for rows in itertools.permutations(PRECEDENCE_ROWS[:rank]):
                with self.subTest(rows=rows):
                    self.check_selection(''.join(rows), RELEASE, VERSION, bank=bank)

    def test_build_version_is_required_only_at_highest_precedence(self):
        self.check_selection(''.join(PRECEDENCE_ROWS), RELEASE, '#2 SMP', bank='release')
        table = '6.1.177+product\t*\trelease\n' + PRECEDENCE_ROWS[1]
        self.check_selection(table, '6.1.177+product', VERSION, bank='release')

    def test_duplicate_matching_rank_is_an_error(self):
        table = ''.join(PRECEDENCE_ROWS)
        for row in PRECEDENCE_ROWS:
            with self.subTest(row=row):
                self.check_selection(table + row, RELEASE, VERSION, error=errno.EEXIST)

    def test_malformed_row_is_an_error_even_with_a_matching_profile(self):
        for invalid in ('too few\tfields\n', '*\tversion\tbad\n', '*\t*\t../bad\n'):
            with self.subTest(row=invalid):
                self.check_selection(OLD_PROFILES + invalid, RELEASE, VERSION, error=errno.EINVAL)

    def test_long_row_is_an_error(self):
        for ending in ('', '\n'):
            with self.subTest(ending=ending):
                table = OLD_PROFILES + '#' + 'x' * 511 + ending
                self.check_selection(table, RELEASE, VERSION, error=errno.EOVERFLOW)

    def test_missing_match(self):
        self.check_selection(PRECEDENCE_ROWS[1], '6.1.93', VERSION, error=errno.ENOENT)
