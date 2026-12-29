import gzip
import hashlib
import io
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile

TOOL = Path(__file__).resolve().parents[1] / 'tools/a55x_find_image.py'
PAYLOAD = b'VNDRBOOT' + bytes(range(256)) * 64


def tar_bytes(members, trailer=b''):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode='w', format=tarfile.USTAR_FORMAT) as archive:
        for name, data in members:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return buffer.getvalue() + trailer


def zip_bytes(members):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        for name, data in members:
            archive.writestr(name, data)
    return buffer.getvalue()


class FindImageTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.output = self.root / 'out/found.img'

    def tearDown(self):
        self.directory.cleanup()

    def asset(self, name, data):
        path = self.root / name
        path.write_bytes(data)
        return path

    def run_tool(self, *assets, payload=PAYLOAD, extra=()):
        command = [sys.executable, '-I', str(TOOL), '--sha256', hashlib.sha256(payload).hexdigest(),
                   '--size', str(len(payload)), '--output', str(self.output), *extra,
                   *map(str, assets)]
        return subprocess.run(command, capture_output=True, text=True, check=False, cwd=self.root)

    def test_raw_asset(self):
        result = self.run_tool(self.asset('other.bin', b'x' * 100), self.asset('vendor_boot.img', PAYLOAD))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), 'vendor_boot.img')
        self.assertEqual(self.output.read_bytes(), PAYLOAD)

    def test_gzip_in_an_odin_tar_md5_in_a_zip(self):
        odin = tar_bytes([('boot.img', b'b' * 512), ('vendor_boot.img.gz', gzip.compress(PAYLOAD))],
                         trailer=b'0123456789abcdef0123456789abcdef  AP.tar\n')
        result = self.run_tool(self.asset('release.zip', zip_bytes([('AP.tar.md5', odin)])))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), 'release.zip > AP.tar.md5 > vendor_boot.img.gz > (gzip)')
        self.assertEqual(self.output.read_bytes(), PAYLOAD)

    @unittest.skipUnless(shutil.which('lz4'), 'lz4 executable is unavailable')
    def test_lz4_member(self):
        packed = subprocess.run(['lz4', '-c'], input=PAYLOAD, capture_output=True, check=True).stdout
        result = self.run_tool(self.asset('AP.tar', tar_bytes([('vendor_boot.img.lz4', packed)])))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), 'AP.tar > vendor_boot.img.lz4 > (lz4)')

    def test_member_names_never_become_paths(self):
        result = self.run_tool(self.asset('AP.tar', tar_bytes([('../../escaped.img', PAYLOAD)])))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.root.parent / 'escaped.img').exists())
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ['AP.tar', 'out'])

    def test_member_over_the_limit_is_skipped(self):
        asset = self.asset('AP.tar', tar_bytes([('vendor_boot.img', PAYLOAD)]))
        result = self.run_tool(asset, extra=('--limit', str(len(PAYLOAD) - 1)))
        self.assertEqual(result.returncode, 1)
        self.assertIn("skipped 'vendor_boot.img'", result.stderr)
        self.assertFalse(self.output.exists())

    def test_depth_limit(self):
        asset = self.asset('release.zip', zip_bytes([('AP.tar', tar_bytes([('vendor_boot.img', PAYLOAD)]))]))
        self.assertEqual(self.run_tool(asset, extra=('--depth', '1')).returncode, 1)
        self.assertEqual(self.run_tool(asset, extra=('--depth', '2')).returncode, 0)

    def test_damaged_archive_is_noted(self):
        damaged = gzip.compress(PAYLOAD)[:-20]
        result = self.run_tool(self.asset('vendor_boot.img.gz', damaged))
        self.assertEqual(result.returncode, 1)
        self.assertIn('vendor_boot.img.gz:', result.stderr)

    def test_refuses_a_malformed_digest(self):
        result = subprocess.run([sys.executable, '-I', str(TOOL), '--sha256', 'abc', '--size', '1',
                                 '--output', str(self.output), str(self.asset('a', b'a'))],
                                capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 2)


if __name__ == '__main__':
    unittest.main()
