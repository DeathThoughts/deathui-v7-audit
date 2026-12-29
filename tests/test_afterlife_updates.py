"""Updates over the air, as far as they can be tried without a phone: the list of a channel, the step that the ROM does
before and after an update, and what of it goes into the image."""
import base64
import hashlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[1]
AFTERLIFE = REPO / 'afterlife'
SETTINGS = AFTERLIFE / 'java/settings/com/deathui/afterlife/settings'
ANDROIDS_SHELL = shutil.which('mksh') or 'bash'  # its numbers have 32 bits: a /data of 3 GB is negative in bytes
sys.path[:0] = [str(AFTERLIFE), str(REPO / 'pack')]
import graft  # noqa: E402
import make_channel  # noqa: E402

PACKAGE = ('package from=4 model=SM-A556B firmware=A556BXXSABYI1 size=300 url=https://example.org/b.bin '
           'FILE_HASH=q83v= FILE_SIZE=300 METADATA_HASH=EjRW= METADATA_SIZE=20')
LIST = f"""deathui-updates 1
# a remark
build 5
date 2027-01-05
page https://example.org/build-5
note en One   thing
note en Another = thing
note pt Uma coisa

{PACKAGE}
{PACKAGE.replace('SM-A556B', 'SM-A556E').replace('A556BXXSABYI1', 'A556EXXSABYI4').replace('b.bin', 'e.bin')}
"""
# Reads the list from the standard input and prints what the page would get out of it.
READER = """package com.deathui.afterlife.settings;
public class Reader {
    public static void main(String[] phone) throws Exception {
        UpdateList list;
        try {
            list = UpdateList.read(new String(System.in.readAllBytes(), "UTF-8"));
        } catch (IllegalArgumentException e) {
            System.out.println("refused: " + e.getMessage());
            return;
        }
        UpdateList.Fit fit = list.fit(Integer.parseInt(phone[0]), phone[1], phone[2]);
        System.out.println(list.build() + "|" + list.page() + "|" + list.notes(phone[3]) + "|"
            + (fit == null ? "none" : fit.address + " " + fit.size + " " + String.join(",", fit.headers)));
    }
}
"""


@unittest.skipUnless(shutil.which('javac'), 'needs Java')
class ListTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        reader = Path(cls.folder.name) / 'Reader.java'
        reader.write_text(READER)
        subprocess.run(['javac', '-d', cls.folder.name, reader, SETTINGS / 'UpdateList.java'], check=True,
                       capture_output=True)

    def read(self, text, build='4', model='SM-A556B', firmware='A556BXXSABYI1', language='en'):
        said = subprocess.run(['java', '-cp', self.folder.name, 'com.deathui.afterlife.settings.Reader', build, model,
                               firmware, language], input=text, capture_output=True, text=True, check=True)
        return said.stdout.strip()

    def test_a_phone_gets_its_own_package(self):
        self.assertEqual(self.read(LIST), '5|https://example.org/build-5|[One   thing, Another = thing]|'
                         'https://example.org/b.bin 300 FILE_HASH=q83v=,FILE_SIZE=300,METADATA_HASH=EjRW=,METADATA_SIZE=20')
        self.assertIn('/e.bin 300', self.read(LIST, model='SM-A556E', firmware='A556EXXSABYI4', language='pt'))

    def test_no_package_for_another_build_model_or_firmware(self):
        for phone in ({'build': '3'}, {'model': 'SM-A556U'}, {'firmware': 'A556BXXSCBYK2'}):
            with self.subTest(phone):
                self.assertTrue(self.read(LIST, **phone).endswith('|none'))

    def test_the_news_in_the_language_of_the_phone_or_in_english(self):
        self.assertIn('[Uma coisa]', self.read(LIST, language='pt'))
        self.assertIn('[One   thing, Another = thing]', self.read(LIST, language='de'))
        self.assertIn('|[]|', self.read(LIST.replace('note en', 'note it').replace('note pt', 'note it')))

    def test_a_list_that_is_not_whole_is_refused(self):
        for reason, text in {
                'not a list': LIST.replace('updates 1', 'updates 2'), 'not a list that': '<html>404</html>',
                'no build': LIST.replace('build 5', 'built 5'), 'For input string': LIST.replace('build 5', 'build five'),
                'not a safe address': LIST.replace('https://example.org/b.bin', 'http://example.org/b.bin'),
                'without FILE_HASH': LIST.replace('FILE_HASH', 'HASH'), 'without firmware': LIST.replace('firmware=', 'f='),
                'not a NAME=VALUE': LIST.replace('size=300', 'size 300'), 'note without': LIST.replace('en One   thing', 'en'),
        }.items():
            with self.subTest(reason):
                self.assertRegex(self.read(text), f'^refused: .*{reason}')
        self.assertRegex(self.read(''), '^refused')


class ChannelTests(unittest.TestCase):
    """make_channel.py with small files in place of the system images."""
    FIRMWARE = {'SM-A556B': 'A556BXXSABYI1', 'SM-A556E': 'A556EXXSABYI4'}
    CERTIFICATE = b'the certificate'

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        old = bytes(range(256)) * 16 * 8
        self.start_images = {}
        for model in self.FIRMWARE:
            self.start_images[model] = self.root / f'{model}.img'
            self.start_images[model].write_bytes(model.encode().ljust(8192, b'.'))
        step = ' '.join(hashlib.sha256(image.read_bytes()).hexdigest() for image in self.start_images.values()).encode()
        self.old = self.build(4, old, b'')
        self.new = self.build(5, old[:4096] + b'new'.ljust(4096) + old[8192:], step)

    def build(self, number, data, step):
        path = self.root / f'{number}.img'
        path.write_bytes(data)
        return SimpleNamespace(path=path, number=number, size=len(data), date=100, patch_level='2026-11-05', version=f'rev{number}',
                               trusted=[self.CERTIFICATE], step=step)

    def test_every_model_gets_a_package_that_the_list_describes(self):
        key = self.root / 'key.pem'
        subprocess.run(['openssl', 'genrsa', '-out', key, '2048'], check=True, capture_output=True)
        output = self.root / 'output'
        output.mkdir()
        packages = make_channel.make(self.new, [self.old], self.start_images, self.FIRMWARE, key, self.CERTIFICATE,
                                     'https://example.org/5', output)
        text = make_channel.write_list(5, 'https://example.org', make_channel.read_notes('en New\n\npt Novo\n'), packages)
        self.assertEqual(text.splitlines()[:5], ['deathui-updates 1', 'build 5', 'page https://example.org', 'note en New', 'note pt Novo'])
        for line, model in zip(text.splitlines()[5:], self.FIRMWARE, strict=True):
            file = output / f'DeathUI-9-BUILD-4-to-5-{model}.bin'
            size, digest = file.stat().st_size, base64.b64encode(hashlib.sha256(file.read_bytes()).digest()).decode()
            self.assertRegex(line, f'^package from=4 model={model} firmware={self.FIRMWARE[model]} size={size} '
                             f'url=https://example.org/5/{file.name} FILE_HASH={re.escape(digest)} FILE_SIZE={size} METADATA_HASH=.*')
            for other, image in self.start_images.items():
                self.assertEqual(hashlib.sha256(image.read_bytes()).digest() in file.read_bytes(), other == model)
        if shutil.which('javac'):
            ListTests.setUpClass()
            self.addCleanup(ListTests.doClassCleanups)
            self.assertIn('5|https://example.org|[Novo]|https://example.org/5/DeathUI-9-BUILD-4-to-5-SM-A556E.bin ',
                          ListTests.read(ListTests, text, model='SM-A556E', firmware='A556EXXSABYI4', language='pt'))

    def test_what_a_phone_would_refuse_never_becomes_a_package(self):
        make_channel.check(self.old, self.new, self.CERTIFICATE, self.start_images)
        for reason, build, change in (
                ('does not trust', self.old, {'trusted': [b'the one of Samsung']}), ('twice', self.new, {'number': 4}),
                ('would not see an update', self.new, {'version': 'rev4'}), ('bytes', self.new, {'size': 1 << 30}),
                ('older date', self.new, {'date': 99}), ('root in it', self.new, {'step': b'other hashes'})):
            with self.subTest(reason):
                before = {name: getattr(build, name) for name in change}
                build.__dict__.update(change)
                with self.assertRaisesRegex(ValueError, reason):
                    make_channel.check(self.old, self.new, self.CERTIFICATE, self.start_images)
                build.__dict__.update(before)

    def test_notes_need_their_language_and_english(self):
        for wrong in ('New things', 'pt Novo', ''):
            with self.assertRaises(ValueError):
                make_channel.read_notes(wrong)


class StepTests(unittest.TestCase):
    """fits() of update.sh on made-up devices. That init may start it and that the engine's rights are enough shows on the
    virtual phone only."""
    IMAGE = b'start image'.ljust(4096)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        script = (AFTERLIFE / 'update.sh').read_text()
        names = 'first_stage', 'size_of', 'data_could_grow', 'fits'
        functions = [re.search(rf'(?ms)^{name}\(\) (?:\{{ .*? \}}$|\{{$.*?^\}}$)', script)[0] for name in names]
        self.functions = '\n'.join(functions)
        for path, copy in (('/dev/block/by-name', ''), ('/sys/block', '/sys'), ('/proc/mounts', '/mounts')):
            self.functions = self.functions.replace(path, f'{self.root}{copy}')

    def fits(self, data=1000, partition=1000, lent=200, system=100, image=100, start_image=IMAGE, settings=b'EXDM'):
        """Sizes in MB. The device of /data is its partition with the lent part behind it."""
        for number, (name, size) in enumerate((('system_a', system), ('system_b', 50), ('dyndata', partition + (lent or 0)))):
            device = self.root / f'sys/dm-{number}'
            (device / 'dm').mkdir(parents=True, exist_ok=True)
            (device / 'dm/name').write_text(f'{name}\n')
            (device / 'size').write_text(f'{size * 2048}\n')
        (self.root / 'mounts').write_text('/dev/block/dm-0 / erofs ro 0 0\n/dev/block/dm-2 /data f2fs rw 0 0\n'
                                          '/dev/block/dm-1 /mnt/other f2fs rw 0 0\n')
        (self.root / 'init_boot_a').write_bytes(start_image)
        (self.root / 'fld_a').write_bytes(bytes(42 * 4096) + settings.ljust(8192, b'\0'))
        commands = f"""here=a
            start_images='
{hashlib.sha256(b'another one').hexdigest()}
{hashlib.sha256(self.IMAGE).hexdigest()}'
            getprop() {{ [ "$1" != sys.ddp.extdata_range ] || echo {f'20709376+{lent * 2048}' if lent else ''}; }}
            stat() {{ case $4 in /) echo {image * 256} ;; /data) echo "{data * 256} * (4096 / 1024)" ;; esac; }}
            {self.functions}
            fits"""
        said = subprocess.run([ANDROIDS_SHELL, '-c', commands], capture_output=True, text=True, check=True)
        self.assertEqual(said.stderr, '')
        return said.stdout.strip()

    def test_the_answers(self):
        self.assertEqual(self.fits(), 'ok')
        self.assertEqual(self.fits(start_image=b'patched'.ljust(4096)), 'root')
        self.assertEqual(self.fits(settings=b'else'), 'bootloader')

    def test_data_may_only_grow_where_it_cannot_reach_the_lent_part(self):
        self.assertEqual(self.fits(system=700), 'ok')  # after the zip, with /data as large as its partition
        self.assertEqual(self.fits(data=1100), 'ok')  # into the lent part, but system stays as large as it is
        self.assertEqual(self.fits(data=1100, system=700), 'data')
        self.assertEqual(self.fits(system=700, lent=None), 'ok')  # nothing is lent
        self.assertEqual(self.fits(data=3198, partition=1534, lent=1664, system=6877, image=6131), 'data')  # of the virtual phone

    def test_the_script_and_what_init_starts(self):
        script, rules = (AFTERLIFE / name for name in ('update.sh', 'update.rc'))
        self.assertEqual(subprocess.run([ANDROIDS_SHELL, '-n', script], check=False).returncode, 0)
        [program] = [path for path, (name, _) in graft.UPDATE_FILES.items() if name == script.name]
        services = re.findall(r'(?m)^service (\S+) (\S+) (\S+)$', rules.read_text())
        self.assertEqual([(path, word) for _, path, word in services], [(program, 'fit'), (program, 'after')])
        for name, _, word in services:
            self.assertIn(f'    start {name}\n', rules.read_text())
            self.assertIn(f'\n{word})\n', script.read_text())
        page = (SETTINGS / 'Updates.java').read_text()
        for name in ('sys.afterlife.update', 'ota.warm_reset.fit', 'ota.warm_reset.mark'):
            self.assertIn(name, script.read_text())
            self.assertIn(f'"{name}"', page)
        self.assertIn('on property:sys.afterlife.update=*\n', rules.read_text())


class ImageTests(unittest.TestCase):
    CERTIFICATE = b'-----BEGIN CERTIFICATE-----\nTUlJ\n-----END CERTIFICATE-----\n'

    def test_our_certificate_alone_and_always_the_same_bytes(self):
        data = graft.certificates(self.CERTIFICATE)
        self.assertEqual(data, graft.certificates(self.CERTIFICATE))
        with zipfile.ZipFile(BytesIO(data)) as trusted:
            self.assertEqual({name: trusted.read(name) for name in trusted.namelist()}, {'update.x509.pem': self.CERTIFICATE})

    def test_a_private_key_never_gets_into_the_image(self):
        for wrong in (b'', self.CERTIFICATE * 2, self.CERTIFICATE + b'-----BEGIN PRIVATE KEY-----\n',
                      b'-----BEGIN RSA PRIVATE KEY-----\n' + self.CERTIFICATE):
            with self.assertRaises(ValueError):
                graft.certificates(wrong)


if __name__ == '__main__':
    unittest.main()
