from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import kernel_vendor_modules  # noqa: E402
from test_a55x_vendor_boot import cpio_entry  # noqa: E402
from test_a55x_vendor_boot_report import image_fixture  # noqa: E402


def archive(*entries):
    return b''.join(cpio_entry(name, payload) for name, payload in entries) + cpio_entry('TRAILER!!!')


class VendorModulesTest(unittest.TestCase):
    def setUp(self):
        platform = archive(('lib/modules/a.ko', b'stock a'), ('lib/modules/modules.load', b'a.ko'),
                           ('a55x-module-sets/6.1.93/lib/modules/a.ko', b'bank a'),
                           ('a55x-module-sets/6.1.177/lib/modules/a.ko', b'other bank'))
        recovery = archive(('lib/modules/b.ko', b'recovery only'))
        self.image = image_fixture(platform, recovery)

    def test_stock_modules_are_the_ones_outside_the_banks_and_the_recovery(self):
        self.assertEqual(kernel_vendor_modules.modules(self.image), {'a.ko': b'stock a'})

    def test_a_bank_of_a_recovery_is_taken_by_name(self):
        self.assertEqual(kernel_vendor_modules.modules(self.image, '6.1.93'), {'a.ko': b'bank a'})
        with self.assertRaisesRegex(ValueError, 'no module in the bank 6.1.55'):
            kernel_vendor_modules.modules(self.image, '6.1.55')


if __name__ == '__main__':
    unittest.main()
