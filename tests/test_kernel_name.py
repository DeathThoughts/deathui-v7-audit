"""The name of the kernel, in the places that show it."""
import json
from pathlib import Path
import subprocess
import unittest

KERNEL = Path(__file__).resolve().parents[1] / 'kernel'
PINS = json.loads((KERNEL / 'pins.json').read_text(encoding='utf-8'))


class Name(unittest.TestCase):
    def test_the_version_line_is_plain(self):
        """A kernel takes the version of a module up to the first space, and the build scripts use it unquoted."""
        release = PINS['lts_version'] + PINS['release_suffix']
        self.assertRegex(release, r'^6\.1\.\d+-android14-11-[A-Za-z0-9.-]+$')
        self.assertLessEqual(len(release), 64)

    def test_the_recovery_shows_the_name(self):
        script = KERNEL / 'anykernel.sh'
        name = [line for line in script.read_text(encoding='utf-8').splitlines() if line.startswith('kernel.string=')]
        self.assertEqual(len(name), 1)
        self.assertTrue(name[0].startswith(f'kernel.string={PINS["name"]} '), name)
        # The properties stand between single quotes, so a straight apostrophe in the name would end them.
        subprocess.run(['sh', '-n', str(script)], check=True)


if __name__ == '__main__':
    unittest.main()
