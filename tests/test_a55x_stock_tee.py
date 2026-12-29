import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest


A55X = Path(__file__).resolve().parents[1] / 'recovery' / 'a55x'
SCRIPT = 'recovery/root/system/bin/device/prepare_stock_tee.sh'
MODE = 'ro.twrp.fastbootd'
# The recovery's shell is mksh. The runner may not have it, and dash knows the same subset.
SHELL = shutil.which('mksh') or shutil.which('dash') or 'sh'


class StockTeeTests(unittest.TestCase):
    """Runs the overlay script with stand-ins for getprop, mount and the other commands it calls."""

    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.calls = self.root / 'calls'
        self.calls.touch()
        (self.root / 'block').mkdir()
        (self.root / 'block' / 'vendor').touch()
        (self.root / 'mounts').touch()
        text = (A55X / 'overlay' / SCRIPT).read_text(encoding='utf-8')
        for path, name in (('/dev/block/by-name', 'block'), ('/dev/block/mapper', 'mapper'), ('/dev/kmsg', 'kmsg'),
                           ('/proc/mounts', 'mounts'), ('/mnt/', 'mnt/'), ('/vendor/tee', 'tee'),
                           ('/tmp/stock_tee_prepared', 'prepared'), ('/sbin/resetprop', 'no-resetprop')):
            self.assertIn(path, text)
            text = text.replace(path, f'{self.root}/{name}')
        self.script = self.root / 'script.sh'
        self.script.write_text(text, encoding='utf-8')
        self.commands = self.root / 'bin'
        self.commands.mkdir()
        for name in ('mount', 'umount', 'setprop', 'sleep'):
            self.command(name, f'echo "{name} $*" >> "{self.calls}"')

    def command(self, name, body):
        path = self.commands / name
        path.write_text(f'#!/bin/sh\n{body}\n', encoding='utf-8')
        path.chmod(0o755)

    def run_in_mode(self, mode, *, after=0):
        """Answer the mode only after so many reads, like a recovery that starts later than the script."""
        reads = self.root / 'reads'
        reads.write_text('')
        self.command('getprop', f'''[ "$1" = {MODE} ] || exit 0
echo >> "{reads}"
[ "$(wc -l < "{reads}")" -le {after} ] || echo "{mode}"''')
        result = subprocess.run([SHELL, str(self.script)], capture_output=True, text=True, timeout=30,
                                env={'PATH': f'{self.commands}:{os.environ["PATH"]}'})
        self.assertEqual(result.returncode, 0, result.stderr)
        return self.calls.read_text(encoding='utf-8').splitlines()

    def test_vendor_stays_unmounted_in_fastboot_mode(self):
        self.assertEqual(self.run_in_mode('1'), [])
        self.assertIn('fastboot mode', (self.root / 'kmsg').read_text(encoding='utf-8'))

    def test_waits_for_a_recovery_that_starts_later(self):
        self.assertEqual(self.run_in_mode('1', after=3), ['sleep 1'] * 3)

    def test_recovery_mode_still_prepares_the_tee(self):
        calls = self.run_in_mode('0')
        self.assertRegex(calls[0], r'^mount -t erofs -o ro \S+/block/vendor \S+/mnt/vendor_stock$')
        self.assertEqual(calls[-1], 'setprop vendor.recovery.tee_prepared 1')

    def test_a_mode_that_never_comes_does_not_stop_the_tee(self):
        calls = self.run_in_mode('')
        self.assertEqual(calls[:12], ['sleep 1'] * 12)
        self.assertTrue(calls[12].startswith('mount '))
        self.assertEqual(calls[-1], 'setprop vendor.recovery.tee_prepared 1')

    def test_the_guard_is_the_only_change_to_the_pinned_file(self):
        text = (A55X / 'overlay' / SCRIPT).read_text(encoding='utf-8')
        text, functions = re.subn(r'(?:# [^\n]*\n)+in_fastboot_mode\(\) \{\n.*?\n\}\n\n', '', text, flags=re.DOTALL)
        text, checks = re.subn(r'if in_fastboot_mode; then\n.*?\nfi\n\n', '', text, flags=re.DOTALL)
        self.assertEqual((functions, checks), (1, 1))
        data = text.encode()
        blob = hashlib.sha1(b'blob %d\0' % len(data) + data).hexdigest()
        pins = json.loads((A55X / 'pins.json').read_text(encoding='utf-8'))
        self.assertEqual(blob, pins['orangefox_device']['overlay_base_blobs'][SCRIPT])


if __name__ == '__main__':
    unittest.main()
