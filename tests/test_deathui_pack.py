"""Offline tests of the pack builder, the texts and the flash scripts, with made-up images and a stand-in for fastboot.

On Windows the flash script tests run the .bat, elsewhere the .sh.
"""
import ctypes
import datetime
import hashlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'pack'), str(ROOT / 'afterlife')]
import build_pack
import graft
import make_update
import patch_system
import sample_pack

WINDOWS = sys.platform == 'win32'
REAL = json.loads((ROOT / 'pack/pack.json').read_text())
AFTERLIFE = json.loads((ROOT / 'pack/afterlife.json').read_text())
LOCK = build_pack.eb_release.load()
FASTBOOT = f'{REAL["folder"]}/{build_pack.FASTBOOT}'


class PackTests(unittest.TestCase):
    real = REAL

    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.directory = Path(directory.name)
        cls.inputs = cls.directory / 'inputs'
        cls.installer = cls.directory / 'installer'
        cls.installer.write_bytes(b'\x7fELF installer')
        cls.pack, cls.lock = sample_pack.sample(cls.real, LOCK, cls.inputs, cls.directory / 'stock')
        cls.path = cls.directory / cls.real['file']
        build_pack.build(cls.pack, cls.lock, cls.inputs, cls.installer, cls.path)
        archive = zipfile.ZipFile(cls.path)
        cls.addClassCleanup(archive.close)
        cls.archive = archive

    def names(self):
        return self.archive.namelist()

    def read(self, name):
        return self.archive.read(f'{self.real["folder"]}/{name}')


class LayoutTests(PackTests):
    def test_the_recovery_finds_the_installer(self):
        self.assertEqual(self.names()[:2], ['META-INF/com/google/android/update-binary', 'META-INF/com/deathui/install.json'])
        self.assertEqual(self.archive.read(self.names()[0]), b'\x7fELF installer')
        self.assertEqual(self.archive.getinfo(self.names()[0]).external_attr >> 16, stat.S_IFREG | 0o755)
        for name in self.names():
            # Each of these makes a recovery handle the zip as another kind.
            self.assertNotIn(name, ('payload_properties.txt', 'file_contexts', 'compatibility.zip'))
            self.assertNotIn('updater-script', name)

    def test_the_manifest_pins_what_the_zip_holds(self):
        manifest = json.loads(self.archive.read('META-INF/com/deathui/install.json'))
        self.assertEqual(manifest['name'], REAL['name'])
        self.assertEqual({m: v['firmware'] for m, v in manifest['models'].items()},
                         {'SM-A556B': 'A556BXXSABYI1', 'SM-A556E': 'A556EXXSABYI4'})
        for model, held in manifest['models'].items():
            self.assertEqual(sorted(held['stock']), ['odm', 'product', 'system_dlkm', 'vendor_dlkm'])
            for part, pin in held['stock'].items():
                data = (self.directory / f'stock/{model}/{part}.img').read_bytes()
                self.assertEqual(pin, {'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()})
        self.assertEqual([(i['partition'], i['models']) for i in manifest['images']],
                         [('vendor', ['SM-A556B']), ('vendor', ['SM-A556E']), ('system', ['SM-A556E', 'SM-A556B'])])
        for image in manifest['images']:
            data = self.archive.read(image['file'])
            self.assertEqual((image['size'], image['sha256']), (len(data), hashlib.sha256(data).hexdigest()))
        self.assertIn('A556B', manifest['images'][0]['file'])
        self.assertIn('A556E', manifest['images'][1]['file'])

    def test_the_folders_of_the_v8_pack(self):
        folders = {name.split('/')[1] for name in self.names() if name.startswith(REAL['folder'] + '/')}
        self.assertEqual(folders, {'ReadME.txt', 'Changelog.txt', 'Credits and Sources.txt', 'SHA256SUMS.txt', 'Useful APKs',
                                   'Useful Modules', 'Fastboot Flashable Files', 'Odin Flashable Files', 'Optional Flashable Files'})
        self.assertEqual({name.split('/')[0] for name in self.names()}, {'META-INF', REAL['folder'], *REAL['root']})

    def test_odin_files(self):
        self.assertEqual(len(self.pack['odin']), 2)
        for name, members in self.pack['odin'].items():
            data = self.read(name)
            self.assertEqual(data[257:265], b'ustar\x0000')
            with tarfile.open(fileobj=io.BytesIO(data)) as tar:
                self.assertEqual(tar.getnames(), ['vendor_boot.img', 'vbmeta.img'])
                for entry in tar:
                    self.assertEqual((entry.mode, entry.uid, entry.gid, entry.mtime), (0o644, 0, 0, 0))
                    self.assertEqual(hashlib.sha256(tar.extractfile(entry).read()).hexdigest(), members[entry.name])

    def test_checksums(self):
        sums = dict(line.split('  ', 1)[::-1] for line in self.read('SHA256SUMS.txt').decode().splitlines())
        held = {name.removeprefix(REAL['folder'] + '/') for name in self.names() if name.startswith(REAL['folder'] + '/')}
        self.assertEqual(sums.keys(), held - {'SHA256SUMS.txt'})
        for name, sha256 in sums.items():
            self.assertEqual(hashlib.sha256(self.read(name)).hexdigest(), sha256)

    def test_the_scripts_are_filled_in(self):
        for name in ('Flash on Windows.bat', 'Flash on Linux.sh'):
            text = self.read(f'{build_pack.FASTBOOT}/{name}').decode()
            self.assertNotRegex(text, r'@[A-Z]')
            self.assertEqual('\r\n' in text, name.endswith('.bat'))
            self.assertEqual(text.count('\n'), text.count('\r\n') or text.count('\n'))
        mode = self.archive.getinfo(f'{FASTBOOT}/Flash on Linux.sh').external_attr >> 16
        self.assertEqual(mode, stat.S_IFREG | 0o755)

    @unittest.skipUnless(shutil.which('shellcheck'), 'needs shellcheck')
    def test_the_linux_script_is_clean(self):
        result = subprocess.run(['shellcheck', '-S', 'warning', '-'], input=self.read(f'{build_pack.FASTBOOT}/Flash on Linux.sh'), capture_output=True)
        self.assertEqual((result.returncode, result.stdout.decode()), (0, ''))

    def test_the_same_inputs_give_the_same_pack(self):
        again = self.directory / 'again.zip'
        build_pack.build(self.pack, self.lock, self.inputs, self.installer, again)
        self.assertEqual(again.read_bytes(), self.path.read_bytes())

    def test_a_wrong_input_stops_the_build(self):
        system = self.pack['corrected_system']['sha256']
        vbmeta = self.pack['odin']['Odin Flashable Files/TWRP with Disabled VBMeta.tar']['vbmeta.img']
        for sha256 in (system, vbmeta, *self.pack['files'].values()):
            with self.subTest(sha256), tempfile.TemporaryDirectory() as directory:
                inputs = shutil.copytree(self.inputs, Path(directory) / 'inputs')
                data = bytearray((inputs / sha256).read_bytes())
                data[len(data) // 2] ^= 1
                (inputs / sha256).write_bytes(data)
                with self.assertRaisesRegex(ValueError, 'is not the pinned'):
                    build_pack.build(self.pack, self.lock, inputs, self.installer, Path(directory) / 'pack.zip')

    def test_names_that_do_not_work_everywhere(self):
        for name in ('a/b?.img', 'a/100%.img', 'a/Hello!.zip', 'a/dot.', 'a/space ', 'a/é.txt', "a/it's.txt", 'a:b', 'x&y'):
            with self.assertRaises(ValueError, msg=name):
                build_pack.check_names([name])
        with self.assertRaisesRegex(ValueError, 'same name'):
            build_pack.check_names(['A/x.img', 'a/X.img'])


class TextTests(PackTests):
    """Each edition has its own texts in its zip. These are the ones of Beta 1."""
    build_number = patch_system.BUILD_NUMBER.decode()

    def test_the_readme_is_the_one_of_this_edition(self):
        text = self.read('ReadME.txt').decode()
        self.assertEqual(text.splitlines()[0], self.real['name'])
        self.assertIn(self.build_number, text)
        for profile in LOCK['profiles'].values():
            self.assertIn(profile['firmware'], text)

    def test_the_readme_names_files_of_the_pack(self):
        known = {part for name in self.names() for part in Path(name).parts}
        named = re.findall(r'"([^"]+)"', self.read('ReadME.txt').decode())
        self.assertGreater(len(named), 5)
        for name in named:
            self.assertIn(name, known)

    def test_the_credits_name_every_download(self):
        text = self.read('Credits and Sources.txt').decode()
        for url in self.real['downloads']:
            project = {'mirrorbits.lineageos.org': 'wiki.lineageos.org', 'raw.githubusercontent.com': 'PerformanC/ReZygisk'}
            host, *path = url.removeprefix('https://').split('/')
            self.assertIn(project.get(host, '/'.join(path[:2])), text)


class AfterlifeTextTests(TextTests):
    real = AFTERLIFE
    build_number = graft.DISPLAY_ID

    def test_no_text_calls_itself_a_beta(self):
        # Only Beta 1 may be named: the ReadME says how to go back to it.
        for entry in self.names():
            if entry.endswith(('.txt', '.bat', '.sh', '.json')):
                text = self.archive.read(entry).decode().lower()
                self.assertNotRegex(text, r'beta(?! 1\b)', entry)
                for own in (REAL['name'], REAL['folder'], REAL['file'], patch_system.BUILD_NUMBER.decode()):
                    self.assertNotIn(own.lower(), text, entry)

    def test_the_changelog_names_the_switches(self):
        """By their titles on the page: the ones that can be turned on, and none of the greyed out ones."""
        text = self.read('Changelog.txt').decode()
        named = {entry.get('name').removeprefix('afterlife_').removesuffix('_title')
                 for entry in ElementTree.parse(ROOT / 'afterlife/strings/values/strings.xml').getroot()
                 if entry.get('name').endswith('_title') and entry.text in text}
        toggles = json.loads((ROOT / 'afterlife/toggles.json').read_bytes())['toggles']
        self.assertEqual(named, {toggle['key'] for toggle in toggles if toggle['implemented']})


class UpdateTests(PackTests):
    """The small zip that turns the system of the pack into the next one."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.updates = cls.directory / 'updates'
        cls.updates.mkdir()
        cls.next = sample_pack.sample_update(cls.pack, cls.lock, cls.inputs, cls.installer, cls.updates)
        cls.old = cls.inputs / cls.pack['corrected_system']['sha256']
        cls.new = cls.inputs / 'next system'

    def make(self, folder, old=None, new=None, pack=None):
        make_update.build(pack or self.next, self.lock, old or [self.old], new or self.new, self.installer, folder / 'again.zip')
        return folder / 'again.zip'

    def follow(self, update, old):
        """The system that the installer makes of an old one, if it has the pinned hash."""
        image, = json.loads(update.read(build_pack.MANIFEST))['images']
        system, blocks = bytearray(old), update.read(make_update.PIECES)
        for start, length in image['pieces']:
            system[start:start + length], blocks = blocks[:length], blocks[length:]
        self.assertEqual((blocks, len(system), hashlib.sha256(system).hexdigest()), (b'', image['size'], image['sha256']))
        return bytes(system)

    def test_the_pieces_make_the_next_system_out_of_the_old_one(self):
        with zipfile.ZipFile(self.updates / self.next['update']['file']) as update:
            self.assertEqual(update.namelist(), [build_pack.INSTALLER, build_pack.MANIFEST, make_update.PIECES])
            self.assertEqual(update.getinfo(build_pack.INSTALLER).external_attr >> 16, stat.S_IFREG | 0o755)
            self.assertEqual(update.read(build_pack.INSTALLER), self.installer.read_bytes())
            manifest = json.loads(update.read(build_pack.MANIFEST))
            self.assertEqual(self.follow(update, self.old.read_bytes()), self.new.read_bytes())
        image, = manifest['images']
        self.assertEqual((manifest['from'], image['partition'], image['file']), (f'{REAL["name"]}, BUILD 1', 'system', make_update.PIECES))
        self.assertEqual(manifest['models'], {'SM-A556B': {'firmware': 'A556BXXSABYI1'}, 'SM-A556E': {'firmware': 'A556EXXSABYI4'}})
        self.assertEqual(sorted(image['models']), sorted(manifest['models']))
        size = image['size']
        self.assertEqual(image['pieces'], [[0, 4096], [size // 2 // 4096 * 4096, 1 << 20], [size - 4096, 4096]])

    def test_one_zip_updates_several_builds(self):
        old, between = self.old.read_bytes(), bytearray(self.old.read_bytes())
        between[4096 * 5:4096 * 7] = bytes(4096 * 2)                       # changed here, and changed back in the next one
        between[len(old) - 4096:] = self.new.read_bytes()[-4096:]          # this one it has already
        update = self.next['update'] | {'from': [*self.next['update']['from'], {
            'name': 'BUILD 2', 'bytes': len(between), 'sha256': hashlib.sha256(between).hexdigest()}]}
        with tempfile.TemporaryDirectory() as folder:
            second = Path(folder) / 'second'
            second.write_bytes(between)
            with zipfile.ZipFile(self.make(Path(folder), [self.old, second], pack=self.next | {'update': update})) as archive:
                for system in (old, between, self.new.read_bytes()):       # the last one: a second run changes nothing
                    self.assertEqual(self.follow(archive, system), self.new.read_bytes())
                self.assertEqual(json.loads(archive.read(build_pack.MANIFEST))['from'], f'{REAL["name"]}, BUILD 1 or BUILD 2')
            (Path(folder) / 'again.zip').unlink()
            for olds in [second, self.old], [self.old]:                    # in another order, and one too few
                with self.assertRaisesRegex(ValueError, 'not the pinned'):
                    self.make(Path(folder), olds, pack=self.next | {'update': update})

    def test_the_same_images_give_the_same_zip(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(self.make(Path(folder)).read_bytes(), (self.updates / self.next['update']['file']).read_bytes())

    def test_other_images_stop_it(self):
        with tempfile.TemporaryDirectory() as folder:
            short = Path(folder) / 'short'
            short.write_bytes(self.new.read_bytes()[:-4096])
            for images, reason in ({'old': [self.new]}, 'not the pinned'), ({'new': self.old}, 'not the pinned'), ({'new': short}, 'different sizes'):
                with self.assertRaisesRegex(ValueError, reason):
                    self.make(Path(folder), **images)
                self.assertFalse((Path(folder) / 'again.zip').exists())


class RealPackTests(unittest.TestCase):
    """The real list of files. The images themselves are only in Actions."""

    def test_the_editions_have_the_same_files(self):
        for key in ('files', 'odin', 'downloads', 'recoveries'):
            self.assertEqual(AFTERLIFE[key], REAL[key], key)
        self.assertEqual(AFTERLIFE['images']['vendor'], REAL['images']['vendor'])
        # Only the system image is another one, and it is made from the one of Beta 1.
        self.assertEqual(AFTERLIFE['base_system'], REAL['corrected_system'])
        self.assertNotEqual(AFTERLIFE['corrected_system'], REAL['corrected_system'])

    def test_the_update_leads_to_the_system_of_the_pack(self):
        update = AFTERLIFE['update']
        self.assertEqual({old['bytes'] for old in update['from']}, {AFTERLIFE['corrected_system']['bytes']})
        self.assertEqual(len({AFTERLIFE['corrected_system']['sha256'], *(old['sha256'] for old in update['from'])}), len(update['from']) + 1)
        # Every earlier build can take it. Its name says to which one, and the page About phone shows that number.
        new = int(re.search(r'to BUILD (\d+)$', update['name'])[1])
        self.assertEqual([old['name'] for old in update['from']], [f'BUILD {old}' for old in range(1, new)])
        self.assertTrue(graft.DISPLAY_ID.endswith(f'[STABLE - BUILD {new}]'))
        # The image can only be pinned when the maintainer's certificate is there (docs/OTA.md). Until then the pin is
        # empty, and the workflow stops.
        self.assertEqual(AFTERLIFE['corrected_system']['sha256'] == '0' * 64, not Path(graft.CERTIFICATE).exists())
        self.assertIn(update['file'], (ROOT / 'pack/texts/afterlife/ReadME.txt').read_text())
        build_pack.check_names([update['file']])

    def test_every_file_has_a_source(self):
        pins = [*REAL['files'].values(), *(sha for members in REAL['odin'].values() for sha in members.values())]
        for sha256 in pins:
            self.assertRegex(sha256, r'\A[0-9a-f]{64}\Z')
        # All of them come from a download, but for OrangeFox's own zip, which is one of our builds.
        self.assertEqual(len(REAL['downloads']), len(REAL['files']) - 1)
        for url in REAL['downloads']:
            self.assertTrue(url.startswith('https://'), url)
            self.assertNotIn('Permissive', url)

    def test_the_vendors_are_the_frozen_ones_and_the_system_is_corrected(self):
        manifest = build_pack.install_manifest(REAL, LOCK)
        self.assertEqual([(image['partition'], image['sha256']) for image in manifest['images']], [
            ('vendor', 'eb898202efde34e749914689ea614fa3f51d7c93277b353552c1385a220d618e'),
            ('vendor', 'e6b45278817f8ed541c729a6860ec87299da75237217bab0b16b2fe4f1708376'),
            ('system', '0e0e57d0146e5a500def7d9f9c321623c3d2597d6e5be978de49e8976a84dfe8')])
        self.assertEqual(manifest['images'][2]['size'], LOCK['system']['bytes'])


def has_lz4():
    try:
        return bool(ctypes.CDLL('liblz4.so.1'))
    except OSError:
        return False


@unittest.skipUnless(has_lz4(), 'needs liblz4')
class SystemPatchTests(unittest.TestCase):
    """Two files and a folder of the made-up image look like the real ones where the patch looks at them."""

    def setUp(self):
        self.lz4 = ctypes.CDLL('liblz4.so.1')
        properties = b''.join(b'ro.made.up.%d=%d\n' % (n, n * 7919) for n in range(200))
        self.build_prop = (b'ro.build.id=made.up\nro.build.display.id=DeathUI 9 [A55X]             \n' + properties +
                           b'# The following backported fixes' + b' are explained here at some length' * 10 +
                           b'\nro.build.backported_fixes.alias_bitset.long_list=\n' + properties)
        # More than one block, also when it is compressed.
        code = bytearray(sample_pack.random.Random('code').randbytes(5000) + bytes(5000))
        code[0x6d0:0x6d8] = bytes.fromhex('b701000001000000')
        # An inode of 64 bytes with its time at 32, 48 bytes of attributes, three entries of 12 bytes and their names.
        self.folder = sample_pack.random.Random('folder').randbytes(64 + 48 + 3 * 12) + b'...FotaAgent.apk'
        self.files = (self.build_prop, bytes(code), self.folder)
        self.image = io.BytesIO(sample_pack.random.Random('image').randbytes(10 * 4096))
        self.changes = []
        for real, data, offset, room in zip(patch_system.CHANGES, self.files, (4096, 5 * 4096, 8 * 4096 + 2944), (4096, 8192, 164), strict=True):
            self.image.seek(offset)
            self.image.write(patch_system.pack(self.lz4, data, room))
            self.changes.append(real._replace(offset=offset, room=room, size=len(data), before=hashlib.sha256(data).hexdigest(),
                                              after=hashlib.sha256(real.edit(data)).hexdigest()))

    def read(self, change):
        self.image.seek(change.offset)
        return patch_system.unpack(self.lz4, self.image.read(change.room), change.size)

    def refuses(self, reason):
        before = self.image.getvalue()
        with self.assertRaisesRegex(ValueError, reason):
            patch_system.patch(self.image, self.changes)
        self.assertEqual(self.image.getvalue(), before)

    def test_makes_the_changes_and_no_others(self):
        before = self.image.getvalue()
        patch_system.patch(self.image, self.changes)
        after = self.image.getvalue()
        self.assertEqual(len(after), len(before))
        changed = {n for n in range(len(before) // 4096) if before[n * 4096:][:4096] != after[n * 4096:][:4096]}
        self.assertLessEqual(changed, {1, 5, 6, 8})
        properties, code, folder = map(self.read, self.changes)
        self.assertEqual(len(properties), len(self.build_prop))
        old, new = ({line for line in text.decode().splitlines() if not line.startswith('#')} for text in (self.build_prop, properties))
        self.assertEqual(old - new, {'ro.build.display.id=DeathUI 9 [A55X]             '})
        self.assertEqual(new - old, {'ro.build.display.id=DeathUI-REVIVED [A55X] [S741BXXS3AZK1] [BETA - BUILD 1]',
                                     'ro.slmk.swap_free_low_percentage=15', 'ro.slmk.override.ro.product.first_api_level=36'})
        self.assertEqual([(n, a, b) for n, (a, b) in enumerate(zip(self.files[1], code)) if a != b], [(0x6d4, 1, 0)])
        start = 8 * 4096 + 2944
        self.assertEqual((before[8 * 4096:start], before[start + 164:]), (after[8 * 4096:start], after[start + 164:]))
        self.assertEqual((folder[:32], folder[40:-13], folder[-13:]), (self.folder[:32], self.folder[40:-13], b'FotaAgent.off'))
        # Later than the cache of any phone, and still a time that 32 bits can hold.
        self.assertEqual(int.from_bytes(folder[32:40], 'little'), datetime.datetime(2035, 1, 1, tzinfo=datetime.timezone.utc).timestamp())

    def test_refuses_another_file_without_a_write(self):
        # The first file is right, so a write that came too early would show.
        self.changes[1] = self.changes[1]._replace(before='0' * 64)
        self.refuses('tosMarker.bpf is not the one of the frozen image')

    def test_refuses_a_second_run(self):
        patch_system.patch(self.image, self.changes)
        self.refuses('build.prop is not the one of the frozen image')

    def test_refuses_what_does_not_fit(self):
        self.changes[1] = self.changes[1]._replace(edit=lambda old: sample_pack.random.Random('new').randbytes(len(old)))
        self.refuses('do not fit')

    def test_the_real_places(self):
        self.assertEqual([(c.name, c.offset % 4096, c.room) for c in patch_system.CHANGES],
                         [('/system/build.prop', 0, 4096), ('/system/etc/bpf/tosMarker.bpf', 0, 8192), ('/system/priv-app/FotaAgent', 2944, 164)])
        for change in patch_system.CHANGES:
            self.assertLess(change.offset + change.room, LOCK['system']['bytes'])


@unittest.skipUnless(shutil.which('go'), 'needs Go for the stand-in for fastboot')
class FlashScriptTests(PackTests):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.archive.extractall(cls.directory / 'extracted')
        cls.folder = cls.directory / 'extracted' / FASTBOOT
        # A phone's own fastboot must not be in the way, so the stand-in is the only one that the script finds.
        cls.bin = cls.directory / 'bin'
        subprocess.run(['go', 'build', '-o', str(cls.bin / ('fastboot.exe' if WINDOWS else 'fastboot')),
                        str(ROOT / 'tests/fake_fastboot/main.go')], check=True, cwd=cls.directory)

    def phone(self, model, **changes):
        firmware = self.lock['profiles'][model]['firmware']
        product = self.lock['profiles'][model]['stock']['product']['bytes']
        # The names and the format are those of a real SM-A556B in OrangeFox's fastboot mode.
        return {'product': 'a55x', 'is-userspace': 'yes', 'version-bootloader': firmware, 'current-slot': 'a',
                'partition-size:product_a': f'0x{product:X}', **changes}

    def flash(self, variables, fails='', folder=None, path=None):
        with tempfile.TemporaryDirectory() as directory:
            log, state = Path(directory) / 'log', Path(directory) / 'phone.json'
            state.write_text(json.dumps({'Variables': variables, 'Fails': fails, 'Log': str(log)}))
            folder = folder or self.folder
            # cmd takes the outer quotes away, so a path with parentheses needs its own.
            command = f'cmd /d /s /c ""{folder / "Flash on Windows.bat"}""' if WINDOWS else ['bash', str(folder / 'Flash on Linux.sh')]
            result = subprocess.run(command, cwd=directory, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True, timeout=60,
                                    env=os.environ | {'FAKE_PHONE': str(state), 'PATH': path or f'{self.bin}{os.pathsep}{os.environ["PATH"]}'})
            flashed = log.read_text().splitlines() if log.exists() else []
            return result.returncode, result.stdout, flashed

    def test_flashes_the_images_of_the_model(self):
        for model, profile in self.lock['profiles'].items():
            for slot in 'ab':
                with self.subTest(model=model, slot=slot):
                    variables = self.phone(model)
                    variables |= {'current-slot': slot, f'partition-size:product_{slot}': variables.pop('partition-size:product_a')}
                    code, output, flashed = self.flash(variables)
                    self.assertEqual(code, 0, output)
                    self.assertEqual(flashed, [f'vendor {profile["vendor"]["sha256"]}', f'system {self.pack["corrected_system"]["sha256"]}'])
                    self.assertIn(f'Phone: {model}, {profile["firmware"]}', output)
                    self.assertIn('DeathUI is installed.', output)

    def test_refuses_without_flashing(self):
        b, e = self.lock['profiles']['SM-A556B'], self.lock['profiles']['SM-A556E']
        for changes, reason in (
                ({'product': 'a35x'}, 'This phone is not a Galaxy A55.'),
                ({'is-userspace': 'no'}, 'not in the fastboot mode'),
                ({'version-bootloader': 'A556BXXUBBZA1'}, 'DeathUI needs the firmware A556EXXSABYI4 or A556BXXSABYI1, and this phone has A556BXXUBBZA1.'),
                ({'version-bootloader': e['firmware']}, f'The product partition is not the one of {e["firmware"]}.'),
                ({'partition-size:product_a': '0x1000'}, f'The product partition is not the one of {b["firmware"]}.'),
                ({'current-slot': 'b'}, 'The product partition is not the one of')):
            with self.subTest(changes):
                code, output, flashed = self.flash(self.phone('SM-A556B', **changes))
                self.assertEqual((code, flashed), (1, []), output)
                self.assertIn(reason, output)
                self.assertIn('Nothing on the phone was changed.', output)

    def test_refuses_a_phone_that_does_not_answer(self):
        code, output, flashed = self.flash({})
        self.assertEqual((code, flashed), (1, []), output)

    def test_refuses_damaged_or_missing_images(self):
        for file in (REAL['images']['system'], REAL['images']['vendor']['SM-A556B']):
            for change in ('damaged', 'missing'):
                with self.subTest(file=file, change=change), tempfile.TemporaryDirectory() as directory:
                    # Brackets and parentheses in the path are normal for a second download on Windows.
                    folder = shutil.copytree(self.folder, Path(directory) / 'Downloads' / 'DeathUI-9 (1)' / build_pack.FASTBOOT)
                    image = folder / file.removeprefix(build_pack.FASTBOOT + '/')
                    data = bytearray(image.read_bytes())
                    data[-1] ^= 1
                    image.write_bytes(data) if change == 'damaged' else image.unlink()
                    code, output, flashed = self.flash(self.phone('SM-A556B'), folder=folder)
                    self.assertEqual((code, flashed), (1, []), output)
                    self.assertIn('This file is missing or damaged.', output)

    def test_stops_at_the_first_error(self):
        code, output, flashed = self.flash(self.phone('SM-A556B'), fails='vendor')
        self.assertEqual((code, [line.split()[0] for line in flashed]), (1, ['vendor']), output)
        self.assertIn('Do not restart the phone to the system', output)
        self.assertNotIn('Nothing on the phone was changed.', output)
        code, output, flashed = self.flash(self.phone('SM-A556B'), fails='system')
        self.assertEqual((code, [line.split()[0] for line in flashed]), (1, ['vendor', 'system']), output)
        self.assertNotIn('DeathUI is installed.', output)

    def test_says_where_to_get_fastboot(self):
        if WINDOWS:
            path = str(Path(os.environ['SystemRoot']) / 'System32')
        else:
            path = tempfile.mkdtemp(dir=self.directory)
            for tool in ('bash', 'dirname'):
                (Path(path) / tool).symlink_to(shutil.which(tool))
        code, output, flashed = self.flash(self.phone('SM-A556B'), path=path)
        self.assertEqual((code, flashed), (1, []), output)
        self.assertIn('fastboot was not found.', output)

    @unittest.skipIf(WINDOWS, 'the .bat finds it because Windows looks in the current folder first')
    def test_uses_a_fastboot_next_to_the_script(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = shutil.copytree(self.folder, Path(directory) / 'folder')
            shutil.copy2(self.bin / 'fastboot', folder)
            code, output, flashed = self.flash(self.phone('SM-A556E'), folder=folder, path='/usr/bin:/bin')
            self.assertEqual((code, len(flashed)), (0, 2), output)


if __name__ == '__main__':
    unittest.main()
