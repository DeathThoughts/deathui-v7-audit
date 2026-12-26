from pathlib import Path
import stat
import struct
import tempfile
import unittest

from test_a55x_vendor_boot import cpio_entry, pad
import a55x_vendor_boot_report as report


def image_fixture(platform, recovery):
    page = 4096
    ramdisk = platform + recovery
    dtb = b'shared device tree'
    header = struct.pack('<8s5I2048sI16sIIQ4I', b'VNDRBOOT', 4, page, 0, 0,
                         len(ramdisk), b'cmdline', 0, b'board', 2128, len(dtb), 0,
                         2 * 108, 2, 108, 0)
    board_ids = [0] * 16
    table = struct.pack('<III32s16I', len(platform), 0, 1, b'', *board_ids) + struct.pack(
        '<III32s16I', len(recovery), len(platform), 2, b'recovery', *board_ids)
    return b''.join(pad(data, page) for data in (header, ramdisk, dtb, table))


class VendorBootReportTests(unittest.TestCase):
    def test_profile_precedence_and_no_matching_row(self):
        profiles = report.read_profiles(
            b'6.1.177\t*\tlineage\n6.1.177-Thanatos\t*\tstock\n6.1.177-Thanatos\t#1 PREEMPT\texact\n'
        )
        self.assertEqual(report.select_bank(profiles, '6.1.177-Thanatos', '#1 PREEMPT'), 'exact')
        self.assertEqual(report.select_bank(profiles, '6.1.177-Thanatos', '#2 PREEMPT'), 'stock')
        self.assertEqual(report.select_bank(profiles, '6.1.177-g123', None), 'lineage')
        self.assertIsNone(report.select_bank(profiles, '7.99.0', None))
        profiles += report.read_profiles(b'*\t*\tfallback\n')
        self.assertEqual(report.select_bank(profiles, '7.99.0', None), 'fallback')

    def test_wifi_pair_measures_stock_dependency_and_detects_missing_export(self):
        imports = {'correct': 1, 'wrong': 2, 'missing': 3, 'unrelated': 4}
        stock = {'correct': 1, 'wrong': 2, 'missing': 3}
        provider = {'correct': 1, 'wrong': 7, 'unrelated': 8}
        result = report.wifi_pair(imports, provider, stock)
        self.assertEqual(result['checked'], 3)
        self.assertEqual(result['missing'], ['missing'])
        self.assertEqual(result['mismatched'], {'wrong': {'expected': '0x00000002', 'provided': '0x00000007'}})
        self.assertEqual(result['status'], 'mismatch')
        self.assertEqual(report.wifi_pair(imports, stock, stock)['status'], 'match')
        self.assertEqual(report.wifi_pair({}, stock, stock)['status'], 'unavailable')

    def test_kernel_support_follows_the_selected_bank_not_the_recovery_name(self):
        def support(profiles):
            return {row['kernel']: row['kernel_support'] for row in report.kernel_matrix(profiles, {}, {}, {})}

        # No selector: the stock set serves every kernel, so LineageOS is unsupported whatever the
        # recovery calls itself (the H-Death CI build reads as TWRP).
        embedded = support(None)
        self.assertEqual(embedded['LineageOS 6.1.177'], 'unsupported')
        self.assertEqual(embedded['Thanatos 1.2'], 'unverified')
        self.assertEqual(embedded['Unknown'], 'unverified')
        selector = support(report.read_profiles(
            b'6.1.93-android14-11\t*\tstock\n6.1.177-g8037df8b3a8c\t*\t6.1.177-g8037df8b3a8c\n'
        ))
        self.assertEqual(selector['Stock B'], 'unverified')
        self.assertEqual(selector['LineageOS 6.1.177'], 'unverified')
        self.assertEqual(selector['Unknown'], 'unsupported')
        fallback = support(report.read_profiles(b'6.1.93-android14-11\t*\tstock\n*\t*\tstock\n'))
        self.assertEqual(fallback['LineageOS 6.1.177'], 'unsupported')
        self.assertEqual(fallback['Unknown'], 'unverified')

    def test_tracks_fragment_differences_shadowing_and_scripts(self):
        target = 'lib/modules/test.ko'
        trailer = cpio_entry('TRAILER!!!')
        stock_platform = cpio_entry('first_stage_ramdisk/dpolicy', b'original') + cpio_entry(target, b'first') + trailer
        candidate_platform = cpio_entry('first_stage_ramdisk/dpolicy', b'changed') + cpio_entry(target, b'first') + trailer
        stock_recovery = cpio_entry('prop.default', b'ro.product.model=SM-A556E\n') + trailer
        candidate_recovery = (
            cpio_entry('prop.default', b'ro.product.system.model=SM-A556E\nro.build.flavor=aera_a55x-eng\n')
            + cpio_entry(target, b'/other/path', stat.S_IFLNK | 0o777)
            + cpio_entry('system/bin/nuker.sh', b'synthetic example')
            + cpio_entry('system/bin/decrypt', b'#!/system/bin/sh\n/system/bin/nuker.sh\n')
            + cpio_entry('system/bin/caller-link', b'/system/bin/nuker.sh', stat.S_IFLNK | 0o777)
            + cpio_entry('cache/recovery/openrecoveryscript', b'synthetic example') + trailer
        )
        with tempfile.TemporaryDirectory() as tempdir:
            stock_path = Path(tempdir) / 'stock.img'
            candidate_path = Path(tempdir) / 'recovery.img'
            stock_path.write_bytes(image_fixture(stock_platform, stock_recovery))
            candidate_path.write_bytes(image_fixture(candidate_platform, candidate_recovery))
            document = report.run_report({'SM-A556E': stock_path}, [('Example', 'SM-A556E', candidate_path)], {})
        row = document['images'][1]
        self.assertEqual(row['recovery'], 'AERA')
        self.assertIsNone(row['ro_product_model'])
        self.assertEqual(row['namespaced_models'], {'ro.product.system.model': 'SM-A556E'})
        self.assertTrue(row['same_as_stock']['dtb'])
        self.assertEqual(row['fragments'][0]['stock_comparison'], 'different')
        self.assertEqual(row['fragments'][0]['file_changes']['changed'], ['first_stage_ramdisk/dpolicy'])
        self.assertEqual(row['shadowed_files'], [{'path': target, 'recovery_fragment': 'recovery',
                                                 'base_fragment': '', 'base_type': 'platform',
                                                 'same': False, 'firmware_or_module': True}])
        self.assertEqual({item['path']: item['calls_nuker'] for item in row['scripts']},
                         {'system/bin/nuker.sh': False, 'system/bin/decrypt': True,
                          'cache/recovery/openrecoveryscript': False})
        output = report.markdown(document)
        self.assertIn('Changed `first_stage_ramdisk/dpolicy`', output)
        self.assertIn('Present `system/bin/nuker.sh`', output)
        self.assertIn('Present `system/bin/decrypt` (runs `nuker.sh`)', output)

    def test_lists_what_an_image_lacks_against_its_projects_release(self):
        trailer = cpio_entry('TRAILER!!!')
        platform = cpio_entry('init', b'platform') + trailer
        published = (cpio_entry('system/bin/recovery', b'release') + cpio_entry('FFiles/Magisk.zip', b'zip')
                     + cpio_entry('bin', b'/system/bin', stat.S_IFLNK | 0o777) + cpio_entry('etc', b'/etc', stat.S_IFLNK | 0o755)
                     + cpio_entry('prop.default', b'ro.build.date.utc=1\nro.product.system.model=Galaxy A55\n') + trailer)
        built = (cpio_entry('system/bin/recovery', b'rebuilt') + cpio_entry('system/bin/new', b'tool')
                 + cpio_entry('bin', b'/system/bin', stat.S_IFLNK | 0o755) + cpio_entry('etc', b'/system/etc', stat.S_IFLNK | 0o755)
                 + cpio_entry('prop.default', b'ro.build.date.utc=2\nro.product.system.model=SM-A556B\nro.new=1\n') + trailer)
        with tempfile.TemporaryDirectory() as tempdir:
            paths = {}
            for name, recovery in (('release', published), ('built', built)):
                paths[name] = Path(tempdir) / name
                paths[name].write_bytes(image_fixture(platform, recovery))
            document = report.run_report({}, [('CI', 'SM-A556B', paths['built']), ('CI', 'SM-A556E', paths['built']),
                                              ('Release', 'SM-A556B', paths['release'])], {}, {'CI': 'Release'})
        compared, unavailable, release = document['images']
        self.assertEqual(compared['release'], {'label': 'Release', 'fragments': [
            {'type': 'platform', 'name': '', 'added': [], 'removed': [], 'changed': []},
            {'type': 'recovery', 'name': 'recovery', 'added': ['system/bin/new'],
             'removed': ['FFiles/Magisk.zip'], 'changed': ['etc', 'prop.default', 'system/bin/recovery']}],
            'properties': {'ro.new': [None, '1'], 'ro.product.system.model': ['Galaxy A55', 'SM-A556B']}})
        self.assertIsNone(unavailable['release']['fragments'])
        self.assertNotIn('release', release)
        output = report.markdown(document)
        self.assertIn('| CI | SM-A556B | Release | recovery | 1 | 1 | 3 |', output)
        self.assertIn('| ro.product.system.model | Galaxy A55 | SM-A556B |', output)
        self.assertNotIn('ro.build.date.utc', output)
        self.assertIn('Missing from CI (SM-A556B), recovery\n\n- `FFiles/Magisk.zip`', output)
        self.assertIn('Added to CI (SM-A556B), recovery\n\n- `system/bin/new`', output)
        self.assertIn('| CI | SM-A556E | Release (unavailable) | — | — | — | — |', output)

    def test_non_elf_module_leaves_error_and_keeps_fingerprint(self):
        record, imports, exports = report.module_record(b'malformed module')
        self.assertEqual(record['sha256'], report.sha(b'malformed module'))
        self.assertIsNone(record['build_id'])
        self.assertIn('abi_error', record)
        self.assertEqual((imports, exports), ({}, {}))


if __name__ == '__main__':
    unittest.main()
