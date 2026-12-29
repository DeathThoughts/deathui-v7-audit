"""The package with the A55's Wi-Fi settings, made from a small package instead of the one in the image."""
import io
import struct
import sys
import unittest
import zipfile
from pathlib import Path

AF = Path(__file__).resolve().parents[1] / 'afterlife'
sys.path.insert(0, str(AF))
import a55_wifi as wifi  # noqa: E402
import apk  # noqa: E402
import arsc  # noqa: E402

TREE = b'the rest of the manifest'


def manifest(*texts):
    body = wifi.pool(texts) + TREE
    return struct.pack('<HHI', 3, 8, 8 + len(body)) + body


def signed(files):
    """An APK with a signing block, and that block."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        for name, data in files.items():
            z.writestr(name, data)
    data = out.getvalue()
    end, _, _, directory = apk.find_eocd(data)
    pair = struct.pack('<QI', 15, apk.V2_BLOCK_ID) + b'certificate'
    size = struct.pack('<Q', len(pair) + 24)
    block = size + pair + size + apk.SIG_BLOCK_MAGIC
    tail = bytearray(data[end:])
    struct.pack_into('<I', tail, 16, directory + len(block))
    return data[:directory] + block + data[directory:end] + bytes(tail), block


def plain(value):
    """A value of the resource table as Python would write it."""
    kind, *rest = value
    if kind == 'bag':
        return [plain(item) for _, item in rest[1]]
    if kind == 'text':
        return rest[0]
    number = rest[0] - (rest[0] >> 31 << 32)
    return bool(number) if kind == 0x12 else number


class WifiTests(unittest.TestCase):
    def test_every_value_reads_back(self):
        table = arsc.Table(wifi.table(wifi.NAME, wifi.VALUES))
        self.assertEqual(table.packages, [(0x7f, wifi.NAME)])
        found = {table.names[number]: configs for number, configs in table.entries.items()}
        self.assertEqual({len(configs) for configs in found.values()}, {1})
        found = {name: plain(configs[b'']) for name, configs in found.items()}
        self.assertEqual(repr(sorted(found.items())), repr(sorted(wifi.VALUES.items())))  # so that True is not 1

    def test_the_names_and_values_have_the_form_that_android_expects(self):
        kinds = {'bool': bool, 'integer': int, 'string': str, 'array': list}
        for name, value in wifi.VALUES.items():
            kind, _, rest = name.partition('/')
            self.assertRegex(rest, r'^config_\w+$')
            self.assertIs(type(value), kinds[kind], name)
            if kind == 'array':
                self.assertEqual(len({type(item) for item in value}), 1, name)

    def test_long_texts_and_other_alphabets(self):
        texts = ['', 'a' * 127, 'b' * 128, 'é' * 100, '\N{SKULL}\N{GHOST}' * 300]
        self.assertEqual(arsc.strings(b'before' + wifi.pool(texts) + b'after', 6)[0], texts)

    def test_the_frame_stays_and_the_contents_are_new(self):
        old = manifest('a', wifi.MODEL_NAME, 'é', wifi.MODEL_VERSION)
        model, block = signed({'AndroidManifest.xml': old, 'resources.arsc': b'one value', 'META-INF/A.SF': b'old signature'})
        new = wifi.build(model)
        self.assertEqual(new, wifi.build(model))
        with zipfile.ZipFile(io.BytesIO(new)) as z:
            self.assertEqual(z.namelist(), ['AndroidManifest.xml', 'resources.arsc', 'META-INF/A.SF'])
            self.assertEqual(z.read('resources.arsc'), wifi.table(wifi.NAME, wifi.VALUES))
            self.assertEqual(z.read('AndroidManifest.xml'), manifest('a', wifi.NAME, 'é', '1.0'))
            info = z.getinfo('resources.arsc')
        # Android reads the table in place, so it has to be uncompressed and at a multiple of four.
        name, extra = struct.unpack_from('<HH', new, info.header_offset + 26)
        self.assertEqual((info.compress_type, (info.header_offset + 30 + name + extra) % 4), (0, 0))
        start, end = apk.find_sig_block(new, apk.find_eocd(new)[3])
        self.assertEqual(new[start:end], block)

    def test_another_model_is_refused(self):
        for texts in ((wifi.MODEL_NAME,), (wifi.MODEL_NAME, 'another version'), (wifi.NAME, '1.0')):
            with self.assertRaisesRegex(ValueError, 'is not the package'):
                wifi.manifest(manifest(*texts))


if __name__ == '__main__':
    unittest.main()
