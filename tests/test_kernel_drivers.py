from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import kernel_drivers  # noqa: E402

BUILT = {'usb.ko': 'drivers/usb/usb.ko', 'adc.ko': 'drivers/iio/adc.ko', 'is.ko': 'drivers/camera/lib/is.ko'}
KEEP = {'drivers/camera': 'needs another device tree'}


class Choose(unittest.TestCase):
    def test_ours_except_the_folders_that_stay_stock(self):
        ours, left = kernel_drivers.choose(BUILT, ['usb.ko', 'adc_8845.ko', 'is.ko'], KEEP, '_8845')
        self.assertEqual(ours, {'usb.ko': 'drivers/usb/usb.ko', 'adc.ko': 'drivers/iio/adc.ko'})
        self.assertEqual(left, {'is.ko': 'needs another device tree'})

    def test_a_missing_driver_and_a_stale_folder_stop(self):
        with self.assertRaisesRegex(SystemExit, 'wifi.ko'):
            kernel_drivers.choose(BUILT, ['wifi.ko', 'is.ko'], KEEP, '_8845')
        with self.assertRaisesRegex(SystemExit, 'drivers/camera'):
            kernel_drivers.choose(BUILT, ['usb.ko'], KEEP, '_8845')
        with self.assertRaises(SystemExit):  # a folder, not the start of a name
            kernel_drivers.choose(BUILT, ['is.ko'], {'drivers/cam': ''}, '_8845')


class Folders(unittest.TestCase):
    def test_stock_files_stay_out_of_ours(self):
        pins = '{"drivers": {"stock_suffix": "_8845", "stay_stock": {"drivers/camera": "why"}}}'
        with tempfile.TemporaryDirectory() as work:
            work = Path(work)
            for name, text in {'build/drivers/usb/usb.ko': 'our usb', 'build/drivers/camera/is.ko': 'our camera',
                               'stock/usb.ko': 'stock usb', 'stock/is.ko': 'stock camera', 'pins.json': pins}.items():
                (work / name).parent.mkdir(parents=True, exist_ok=True)
                (work / name).write_text(text)
            with mock.patch.object(kernel_drivers, 'PINS', work / 'pins.json'), mock.patch('builtins.print'):
                kernel_drivers.main([str(work / 'build'), str(work / 'stock'), str(work / 'out')])
            read = {p.relative_to(work / 'out').as_posix(): p.read_text()
                    for p in (work / 'out').rglob('*') if p.is_file()}
        self.assertEqual(read, {'ours/usb.ko': 'our usb', 'set/usb.ko': 'our usb', 'set/is.ko': 'stock camera',
                                'from-stock.txt': 'is.ko\twhy\n'})


if __name__ == '__main__':
    unittest.main()
