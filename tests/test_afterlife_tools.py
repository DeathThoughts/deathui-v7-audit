"""Offline tests of the pinned tools of Afterlife: the list, the download and the names of the files of the image."""
import contextlib
import hashlib
import io
import json
import re
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'afterlife'))
import apk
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

    def test_a_file_that_maven_central_denies_comes_from_its_copy(self):
        jar = next(tool['url'] for tool in PINS['tools'] if 'repo1.maven.org' in tool['url'])
        gone = urllib.error.HTTPError(jar, 404, 'Not Found', {}, None)
        self.addCleanup(gone.close)
        with mock.patch('urllib.request.urlopen', side_effect=[gone, io.BytesIO(b'a tool')]) as urlopen:
            self.assertEqual(fetch_tools.download(jar), b'a tool')
        asked = [call.args[0] for call in urlopen.call_args_list]
        self.assertEqual(asked, [jar, jar.replace('repo1.maven.org', 'maven-central.storage-download.googleapis.com')])


class RepackAlignmentTests(unittest.TestCase):
    """apk.repack must keep a stored .so page-aligned, or an app with extractNativeLibs=false (MultiSoundSetting carries
    a native library) fails to load it off the phone. Everything else that is stored starts on four bytes."""

    def _source(self):
        """A small archive like the ones we patch: a native lib, a dex, a resource table and an asset, all stored."""
        import zipfile
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_STORED) as z:
            z.writestr('AndroidManifest.xml', b'binary-xml-here')          # deflated-by-default would be fine too
            z.writestr('lib/arm64-v8a/libx.so', b'\x7fELF' + b'x' * 500)
            z.writestr('classes.dex', b'dex\n035\0' + b'c' * 900)
            z.writestr('assets/afterlife/a.wav', b'RIFFwav' + b'w' * 77)
            z.writestr('resources.arsc', b'\x02\x00\x0c\x00' + b'r' * 300)
        return buffer.getvalue()

    def _data_offsets(self, data):
        """{name: absolute offset of its payload} read from the local headers."""
        import struct
        offsets, at = {}, 0
        while data[at:at + 4] == b'PK\x03\x04':
            name_len, extra_len = struct.unpack_from('<HH', data, at + 26)
            csize = struct.unpack_from('<I', data, at + 18)[0]
            name = data[at + 30:at + 30 + name_len].decode()
            start = at + 30 + name_len + extra_len
            offsets[name] = start
            at = start + csize
        return offsets

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.src = self.folder / 'in.apk'
        self.src.write_bytes(self._source())

    def test_every_stored_file_is_aligned(self):
        out = self.folder / 'out.apk'
        apk.repack(self.src, out, replace={'classes.dex': b'dex\n035\0' + b'C' * 1500}, is_apk=False)
        offsets = self._data_offsets(out.read_bytes())
        self.assertEqual(offsets['lib/arm64-v8a/libx.so'] % apk.PAGE_ALIGN, 0, 'the .so must stay page-aligned')
        self.assertEqual(len(offsets), 5)
        self.assertEqual({name: start % apk.ALIGN for name, start in offsets.items()}, dict.fromkeys(offsets, 0))

    def test_the_so_is_page_aligned_even_after_an_added_dex(self):
        out = self.folder / 'out.apk'
        apk.repack(self.src, out, add=[('classes2.dex', b'dex\n035\0' + b'N' * 40)], is_apk=False)
        import zipfile
        with zipfile.ZipFile(out) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(z.read('lib/arm64-v8a/libx.so'), b'\x7fELF' + b'x' * 500)
        self.assertEqual(self._data_offsets(out.read_bytes())['lib/arm64-v8a/libx.so'] % apk.PAGE_ALIGN, 0)


if __name__ == '__main__':
    unittest.main()
