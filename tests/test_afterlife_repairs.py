"""The repairs that have no switch, without an image: Bluetooth over the audio chip, USB devices, and the hole of the camera."""
import hashlib
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

AF = Path(__file__).resolve().parents[1] / 'afterlife'
sys.path.insert(0, str(AF))
import bt_audio  # noqa: E402

CONNECTED, DISCONNECTED = 0, 1  # DeviceConnectedState, which the library has in x19


def name_of_the_format(state):
    """What the two changed instructions leave in x1, read from their bytes."""
    place, code = next((place, own) for place, own in bt_audio.PLACES.items() if len(own) == 8 and place > 0x40000)
    adr, add = struct.unpack('<2I', code)
    assert adr & 0x9F00001F == 0x10000001, 'adr x1, ...'
    distance = (adr >> 5 & 0x7FFFF) << 2 | adr >> 29 & 3
    distance -= (distance >> 20) << 21
    assert add & 0xFFFF03FF == 0x8B130021, 'add x1, x1, x19, lsl #...'
    return place + distance + (state << (add >> 10 & 63))


class ChipAudioTests(unittest.TestCase):
    def test_the_code_points_at_the_names(self):
        self.assertEqual([name_of_the_format(state) for state in (CONNECTED, DISCONNECTED)], list(bt_audio.NAMES))

    def test_the_driver_reads_its_own_names_out_of_the_message(self):
        def message(state, format, others):
            # AudioParameter sorts by name and does not look into it.
            pairs = {bt_audio.NAMES[name_of_the_format(state)].decode(): format, **others}
            return ';'.join(f'{name}={value}' for name, value in sorted(pairs.items()))
        connected = message(CONNECTED, 2097152, {'l_a2dp_reconfig': 'true', 'l_device_connect': 128})
        self.assertEqual(connected, 'l_a2dp_reconfig=true;l_deathui=1;connect=128;format=2097152;l_device_connect=128')
        self.assertEqual(message(DISCONNECTED, 2097152, {'l_device_disconnect': 128}), 'l_a2dp_format=2097152;l_device_disconnect=128')
        pairs = dict(part.split('=') for part in connected.split(';'))  # as the driver does it
        self.assertEqual((pairs['connect'], pairs['format']), ('128', '2097152'))

    def test_the_names_fit_into_the_empty_space(self):
        """The read-only data ended at 0x3c594, and the next part of the file begins at 0x40000."""
        last = 0x3C594
        for place, name in bt_audio.NAMES.items():
            self.assertGreaterEqual(place, last)
            last = place + len(name) + 1  # with the zero that closes it
        self.assertEqual(last, bt_audio.END)
        self.assertLess(last, 0x40000)

    def test_only_the_pinned_library_is_changed_and_only_into_the_pinned_one(self):
        old = bytes(0x70000)
        new = bytearray(old)
        for place, own in bt_audio.PLACES.items():
            new[place:place + len(own)] = own
        with self.assertRaisesRegex(ValueError, 'not the library of the frozen image'):
            bt_audio.patch(old)
        with mock.patch.object(bt_audio, 'BEFORE', hashlib.sha256(old).hexdigest()):
            with self.assertRaisesRegex(ValueError, 'not the one that was checked'):
                bt_audio.patch(old)
            with mock.patch.object(bt_audio, 'AFTER', hashlib.sha256(new).hexdigest()):
                self.assertEqual(bt_audio.patch(old), bytes(new))


class TryTests(unittest.TestCase):
    """The script that puts the same bytes into a copy of the library on a tester's phone."""
    SCRIPT = AF / 'try_repairs.sh'

    def test_it_makes_the_library_of_the_image(self):
        text = self.SCRIPT.read_text()
        for name, value in (('LIB', bt_audio.PATH), ('BEFORE', bt_audio.BEFORE), ('AFTER', bt_audio.AFTER)):
            self.assertEqual(re.findall(rf'(?m)^{name}=(.*)$', text), [value])
        ours, theirs = bytearray(0x70000), bytearray(0x70000)
        for place in (152, 160):  # the size that the pinned library has there
            ours[place:place + 8] = theirs[place:place + 8] = (0x3C594).to_bytes(8, 'little')
        for place, own in bt_audio.PLACES.items():
            ours[place:place + len(own)] = own
        for place, own in re.findall(r"(?m)^ +put (\d+) '(.*)'$", text):
            own = re.sub(rb'\\([0-7]{3})', lambda octal: bytes([int(octal[1], 8)]), own.encode())
            theirs[int(place):int(place) + len(own)] = own
        self.assertEqual(ours, theirs)

    def test_it_describes_the_hole_like_the_hook(self):
        self.assertEqual(re.findall(r"(?m)^HOLE='(.*)'$", self.SCRIPT.read_text()), [f'M 0,0 L 0,0 {HOLE}@dp'])

    def test_it_changes_nothing_for_good(self):
        text = self.SCRIPT.read_text()
        self.assertNotRegex(text, r'remount|/dev/block|by-name|/data/adb/modules')
        self.assertIn('-n $OFF false', text)

    def test_no_function_takes_a_name_of_the_phones_shell(self):
        """Android's shell is mksh, which reads these words as aliases. A function "hash" became "alias -t" there."""
        aliases = {'autoload', 'functions', 'hash', 'history', 'integer', 'local', 'login', 'nameref', 'nohup', 'r',
                   'source', 'stop', 'suspend', 'type'}
        names = set(re.findall(r'(?m)^([A-Za-z_]\w*)\(\)', self.SCRIPT.read_text()))
        self.assertTrue(names)
        self.assertEqual(names & aliases, set())

    @unittest.skipUnless(shutil.which('sh'), 'needs a shell')
    def test_it_is_valid(self):
        checks = [['sh', '-n']] + [['shellcheck', '-s', 'sh', '-S', 'warning', '-e', 'SC2059']] * bool(shutil.which('shellcheck'))
        for check in checks:
            result = subprocess.run([*check, self.SCRIPT], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            self.assertEqual((result.returncode, result.stdout), (0, ''))


FILE_UTILS = '''package android.os;
public class FileUtils {
    public static boolean words;  // whether this kernel knows the words, like LineageOS's, or only numbers, like the A55's
    public static final java.util.List<String> written = new java.util.ArrayList<>();
    public static void stringToFile(String file, String text) throws java.io.IOException {
        if (!file.equals("/usb_sl") || text.matches("[0-9]+") == words) throw new java.io.IOException("write failed: ENOMEM");
        written.add(text);
    }
}
'''
TRY = '''import android.os.FileUtils;
public class Try {
    public static void main(String[] states) {
        for (boolean words : new boolean[] {false, true}) {
            FileUtils.words = words;
            for (String state : states) {
                FileUtils.written.clear();
                String end = "";
                try { com.deathui.afterlife.hooks.UsbHook.stringToFile("/usb_sl", state); } catch (java.io.IOException e) { end = " " + e.getMessage(); }
                System.out.println(words + " " + state + " " + FileUtils.written + end);
            }
        }
    }
}
'''


@unittest.skipUnless(shutil.which('javac') and shutil.which('java'), 'needs a JDK')
class UsbTests(unittest.TestCase):
    def test_each_kernel_gets_what_it_understands(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            (folder / 'FileUtils.java').write_text(FILE_UTILS)
            (folder / 'Try.java').write_text(TRY)
            hook = AF / 'java/services/com/deathui/afterlife/hooks/UsbHook.java'
            subprocess.run(['javac', '-d', folder, folder / 'FileUtils.java', folder / 'Try.java', hook], check=True, capture_output=True)
            states = ['SUNNY_WORK_MODE', 'CLOUDY_WORK_MODE', 'RAINY_RESTRICT_MODE', 'STORMY_RESTRICT_MODE', 'SKY_DEFAULT']
            result = subprocess.run(['java', '-cp', folder, 'Try', *states], check=True, capture_output=True, text=True)
        self.assertEqual(result.stdout.splitlines(), [
            'false SUNNY_WORK_MODE [0]', 'false CLOUDY_WORK_MODE [1]', 'false RAINY_RESTRICT_MODE [2]', 'false STORMY_RESTRICT_MODE [2]',
            'false SKY_DEFAULT [] write failed: ENOMEM',  # the system logs it, as before
            'true SUNNY_WORK_MODE [SUNNY_WORK_MODE]', 'true CLOUDY_WORK_MODE [CLOUDY_WORK_MODE]',
            'true RAINY_RESTRICT_MODE [RAINY_RESTRICT_MODE]', 'true STORMY_RESTRICT_MODE [STORMY_RESTRICT_MODE]',
            'true SKY_DEFAULT [SKY_DEFAULT]'])


HOLE = ('M 0,8.177777777777778 a 11.73333333333333,11.73333333333333 0 1,0 0,23.46666666666667 '
        'a 11.73333333333333,11.73333333333333 0 1,0 0,-23.46666666666667 Z ')  # the A55's, without "@dp"
STUBS = {
    'android/graphics/Path.java': 'package android.graphics; public class Path { public String shape; }',
    'android/util/PathParser.java': """package android.util; import android.graphics.Path;
public class PathParser { public static Path createPathFromPathData(String s) { Path p = new Path(); p.shape = s; return p; } }""",
    'Try.java': """public class Try { public static void main(String[] shapes) {
        for (String s : shapes) System.out.println(com.deathui.afterlife.hooks.CutoutHook.createPathFromPathData(s).shape); } }""",
}


@unittest.skipUnless(shutil.which('javac') and shutil.which('java'), 'needs a JDK')
class CutoutTests(unittest.TestCase):
    def test_the_first_point_of_the_hole_is_kept(self):
        shapes = ['M 0,0 ' + HOLE, HOLE, 'M 0,0 L -48,0 L -44.3940446283,36.0595537175 Z', '']
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            for name, text in STUBS.items():
                (folder / name).parent.mkdir(parents=True, exist_ok=True)
                (folder / name).write_text(text)
            hook = AF / 'java/framework/com/deathui/afterlife/hooks/CutoutHook.java'
            subprocess.run(['javac', '-d', folder, *(folder / name for name in STUBS), hook], check=True, capture_output=True)
            result = subprocess.run(['java', '-cp', folder, 'Try', *shapes], check=True, capture_output=True, text=True)
        # Only a move that another move follows is changed. The emulated holes of the developer options draw from their first point.
        self.assertEqual(result.stdout.split('\n')[:4], ['M 0,0 L 0,0 ' + HOLE, *shapes[1:]])


if __name__ == '__main__':
    unittest.main()
