"""Offline tests of the pinned tools of Afterlife: the list, the download and the names of the files of the image."""
import contextlib
import hashlib
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'afterlife'))
import build
import extract
import fetch_tools

PINS = json.loads(fetch_tools.PINS.read_text())


class PinTests(unittest.TestCase):
    def test_every_download_and_file_has_a_hash(self):
        hashes = [tool['sha256'] for tool in PINS['tools']] + [*PINS['originals'].values(), *PINS['core'].values()]
        for value in hashes:
            self.assertRegex(value, '^[0-9a-f]{64}$')
        self.assertEqual(len(hashes), len(set(hashes)))

    def test_the_tools_come_from_the_official_repositories(self):
        for tool in PINS['tools']:
            self.assertRegex(tool['url'], r'^https://(dl\.google\.com/dl/android/maven2|repo1\.maven\.org/maven2)/')
            # The version is part of the name, so nothing can change behind the same address.
            version, name = tool['url'].split('/')[-2:]
            self.assertTrue(name.endswith(f'-{version}.jar'), name)

    def test_the_build_looks_for_the_names_that_the_extractor_writes(self):
        self.assertEqual(sorted(map(extract.file_name, PINS['originals'])), sorted(build.ORIG_NAMES.values()))
        for name in map(extract.file_name, PINS['originals']):
            self.assertIsNone(re.search('/', name))


class DownloadTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.source = self.folder / 'tool-1.0.jar'
        self.source.write_bytes(b'a tool')
        self.tool = {'url': self.source.as_uri(), 'sha256': hashlib.sha256(b'a tool').hexdigest()}
        self.place = self.folder / 'tools' / 'tool-1.0.jar'

    def fetch(self, tool):
        with contextlib.redirect_stdout(io.StringIO()):
            fetch_tools.fetch([tool], self.place.parent)

    def test_the_pinned_file_is_kept(self):
        self.fetch(self.tool)
        self.assertEqual(self.place.read_bytes(), b'a tool')
        # The second time it is only checked.
        self.source.unlink()
        self.fetch(self.tool)

    def test_another_file_is_refused(self):
        with self.assertRaisesRegex(ValueError, 'tool-1.0.jar has the hash'):
            self.fetch({**self.tool, 'sha256': '0' * 64})
        self.assertFalse(self.place.exists())

    def test_a_changed_file_in_the_folder_is_refused(self):
        self.place.parent.mkdir()
        self.place.write_bytes(b'something else')
        with self.assertRaisesRegex(ValueError, 'tool-1.0.jar has the hash'):
            self.fetch(self.tool)

    def test_a_download_is_tried_again(self):
        answers = [OSError('cut off'), io.BytesIO(b'a tool')]
        with mock.patch('urllib.request.urlopen', side_effect=answers), mock.patch('time.sleep') as sleep:
            self.assertEqual(fetch_tools.download('https://example.com/tool'), b'a tool')
        sleep.assert_called_once()
        with mock.patch('urllib.request.urlopen', side_effect=OSError('cut off')) as urlopen, mock.patch('time.sleep'):
            with self.assertRaises(OSError):
                fetch_tools.download('https://example.com/tool')
        self.assertEqual(urlopen.call_count, 3)


if __name__ == '__main__':
    unittest.main()
