"""The repairs that have no switch, without an image."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

AF = Path(__file__).resolve().parents[1] / 'afterlife'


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


if __name__ == '__main__':
    unittest.main()
