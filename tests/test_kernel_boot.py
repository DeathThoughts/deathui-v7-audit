import contextlib
import io
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import kernel_boot  # noqa: E402
from a55x_vendor_boot import parse_cpio  # noqa: E402
from test_kernel_kmi import module as module_file  # noqa: E402

UP = '@up Linux version 6.1.196-test (us@here) #1 SMP'
SYMBOL = "insmod: can't insert '/modules/x.ko': unknown symbol in module, or unknown parameter"


def module(name, imports=(), exports=()):
    return kernel_boot.Module(name, b'elf', frozenset(imports), frozenset(exports))


def console(*lines):
    """The lines with the time and the processor in front, like the console of a Samsung kernel."""
    return ''.join(f'[{number:5}.000001] [{number % 4}:           init:    1] {line}\n'
                   for number, line in enumerate(lines))


class BootTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def write(self, folder, name, **content):
        path = self.root / folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(module_file(**content))
        return self.root / folder

    def test_a_module_comes_after_the_ones_that_it_needs(self):
        vendor = self.write('vendor', 'a.ko', imports={'printk': 1, 'from_z': 2, 'from_dlkm': 3})
        self.write('vendor', 'z.ko', exports={'from_z': 2})
        dlkm = self.write('dlkm', 'kernel/net/m.ko', exports={'from_dlkm': 3})
        self.write('dlkm', 'b.ko')
        self.assertEqual([m.name for m in kernel_boot.read_modules([vendor, dlkm])], ['m.ko', 'z.ko', 'a.ko', 'b.ko'])

    def test_a_set_without_a_module_or_with_a_name_twice_is_an_error(self):
        (self.root / 'empty').mkdir()
        with self.assertRaisesRegex(ValueError, 'no module in'):
            kernel_boot.read_modules([self.root / 'empty'])
        with self.assertRaisesRegex(ValueError, 'two modules are named a.ko'):
            kernel_boot.read_modules([self.write('one', 'a.ko'), self.write('two', 'a.ko')])

    def test_the_first_files_of_the_machine(self):
        files = parse_cpio(kernel_boot.archive(kernel_boot.initial_files(b'arm', [module('z.ko'), module('a.ko')])))
        self.assertEqual(files['order'].data, b'z.ko\na.ko\n')
        self.assertEqual((files['modules/a.ko'].data, files['busybox'].data), (b'elf', b'arm'))
        self.assertTrue(files['init'].data.startswith(b'#!/busybox sh\n'))
        self.assertTrue(files['init'].mode & 0o100 and stat.S_ISCHR(files['dev/kmsg'].mode))

    def test_modules_that_load_find_no_phone_or_wait_are_counted(self):
        modules = [module('tzdev.ko', exports={'secure'}), module('good.ko'),
                   module('exynos-s2mpu.ko', exports={'s2mpu'}), module('gpu.ko', {'s2mpu', 'secure'}, {'gpu'}),
                   module('camera.ko', {'gpu'})]
        result = kernel_boot.judge(console(
            UP, '@try good.ko', '@done good.ko 0 ', '@try exynos-s2mpu.ko', 'exynos-s2mpu: probe failed',
            "@done exynos-s2mpu.ko 1 insmod: can't insert '/modules/exynos-s2mpu.ko': No such device",
            '@try gpu.ko', 'gpu: Unknown symbol s2mpu (err -2)', 'gpu: Unknown symbol secure (err -2)',
            f'@done gpu.ko 1 {SYMBOL}', '@try camera.ko', 'camera: Unknown symbol gpu (err -2)',
            f'@done camera.ko 1 {SYMBOL}', '@end'), modules)
        self.assertEqual((result.loaded, result.gave_up, result.waiting, result.problems),
                         (['good.ko'], ['exynos-s2mpu.ko'], ['gpu.ko', 'camera.ko'], []))

    def test_a_refusal_that_is_not_the_fault_of_the_machine_is_a_problem(self):
        modules = [module(name) for name in ('rfkill.ko', 'new.ko', 'exynos-s2mpu.ko', 'odd.ko')]
        denied = "insmod: can't insert '/modules/x.ko': Permission denied"
        result = kernel_boot.judge(console(
            UP, '@try rfkill.ko', *['rfkill: exports protected symbol rfkill_alloc'] * 2, f'@done rfkill.ko 1 {denied}',
            '@try new.ko', 'new: Unknown symbol gone (err -2)', f'@done new.ko 1 {SYMBOL}',
            '@try exynos-s2mpu.ko', f'@done exynos-s2mpu.ko 1 {denied}', '@try odd.ko', '@done odd.ko 1 ', '@end'),
            modules)
        self.assertEqual(result.problems, [
            'rfkill.ko was refused: rfkill: exports protected symbol rfkill_alloc',
            'new.ko was refused: nothing exports gone',
            f'exynos-s2mpu.ko was refused: {denied}', 'odd.ko was refused: error 1'])

    def test_a_changed_symbol_is_a_problem_also_when_another_one_only_waits(self):
        modules = [module('tzdev.ko', exports={'secure'}), module('tui.ko', {'secure', 'printk'})]
        result = kernel_boot.judge(console(
            UP, '@try tui.ko', 'tui: Unknown symbol secure (err -2)', 'tui: disagrees about version of symbol printk',
            'tui: Unknown symbol printk (err -22)', f'@done tui.ko 1 {SYMBOL}', '@end'), modules)
        self.assertEqual(result.problems, ['tui.ko was refused: tui: disagrees about version of symbol printk'])

    def test_a_crash_is_a_problem_whether_the_module_loads_or_not(self):
        fault = 'Unable to handle kernel NULL pointer dereference at virtual address 08'
        result = kernel_boot.judge(console(
            UP, '@try a.ko', fault, 'x0 : 0', 'pc : a_init+0x4/0x8 [a]', '@done a.ko 139 Segmentation fault',
            '@try b.ko', '@done b.ko 0 ', 'WARNING: CPU: 1 PID: 7 at b.c:1 b_work+0x4/0x8 [b]', '@end'),
            [module('a.ko'), module('b.ko')])
        self.assertEqual(result.problems, [
            f'the kernel crashed at a.ko: {fault}; pc : a_init+0x4/0x8 [a]',
            'the kernel crashed at b.ko: WARNING: CPU: 1 PID: 7 at b.c:1 b_work+0x4/0x8 [b]'])

    def test_a_kernel_that_does_not_start_says_why(self):
        panic = 'Kernel panic - not syncing: no init'
        for lines, reason in ((['Booting', panic, 'CPU: 0'], panic), (['Waiting'], 'Waiting'), ([], 'no output')):
            self.assertEqual(kernel_boot.judge(console(*lines), []).problems,
                             [f'the kernel did not reach its first program: {reason}'])

    def test_one_run_names_every_problem_although_a_module_stops_the_machine(self):
        modules = [module('a.ko'), module('b.ko', exports={'b'}), module('c.ko', {'b'}), module('d.ko')]
        starts = []

        def start(tried):
            starts.append([m.name for m in tried])
            if len(starts) == 1:
                return console(UP, '@try a.ko', '@done a.ko 1 No memory', '@try b.ko', 'kernel BUG at b.c:3!')
            return console(UP, '@try a.ko', '@done a.ko 1 No memory', '@try c.ko', 'c: Unknown symbol b (err -2)',
                           f'@done c.ko 1 {SYMBOL}', '@try d.ko', '@done d.ko 1 Odd', '@end')

        result, consoles = kernel_boot.examine(start, modules)
        self.assertEqual(starts, [['a.ko', 'b.ko', 'c.ko', 'd.ko'], ['a.ko', 'c.ko', 'd.ko']])
        self.assertEqual(result.problems, [
            'a.ko was refused: No memory', 'the machine stopped at b.ko: kernel BUG at b.c:3!',
            'd.ko was refused: Odd'])
        self.assertEqual((result.waiting, len(consoles)), (['c.ko'], 2))

    def test_a_machine_that_ends_too_early_is_a_problem(self):
        result = kernel_boot.judge(console(UP, '@try a.ko', '@done a.ko 0 '), [module('a.ko'), module('b.ko')])
        self.assertEqual(result.problems, ['the machine stopped before it had tried every module'])

    def test_the_command_reports_every_set_and_fails_on_a_problem(self):
        folder = self.write('good', 'a.ko')
        for name in ('Image', 'busybox'):
            (self.root / name).write_bytes(b'x')
        command = [str(self.root / 'Image'), str(self.root / 'busybox'), '--set', 'SM-A556B: stock', str(folder),
                   '--report', str(self.root / 'boot.md'), '--logs', str(self.root / 'logs')]
        good = console(UP, '@try a.ko', '@done a.ko 0 ', '@end')
        rooted = good.replace('@try', '@root KernelSU version 32767\n[    9.000001] @try')
        for text, options, status, word in (
                (good, [], 0, 'no root driver'), (good, ['--root', '0'], 0, '- No problem.'),
                (rooted, ['--root', '32767'], 0, 'root driver 32767'),
                (rooted, ['--root', '0'], 1, 'the root driver is version 32767 and not 0'),
                (good, ['--root', '32767'], 1, 'the root driver is version 0 and not 32767'),
                (console('Booting'), ['--root', '32767'], 1, 'The kernel does not start.')):
            with mock.patch.object(kernel_boot, 'run', return_value=text), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(kernel_boot.main([*command, *options]), status)
            self.assertIn(word, (self.root / 'boot.md').read_text())
            self.assertEqual((self.root / 'logs' / 'SM-A556B-stock-1.log').read_text(), text)


if __name__ == '__main__':
    unittest.main()
