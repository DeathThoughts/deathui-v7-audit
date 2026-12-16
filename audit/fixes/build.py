#!/usr/bin/env python3
"""Rebuild just the affected DEX entries of the five known inputs, then sign and verify."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import secrets
import shutil
import struct
import subprocess
import tempfile
import zipfile
import zlib

from patches import MODULES

BASE = Path(__file__).resolve().parent
SIGNATURE = re.compile(r'META-INF/(MANIFEST\.MF|[^/]+\.(?:RSA|DSA|EC|SF))$', re.I)
HELPERS = {
    ('com.glass.ios27tilt', 7): ('com/glass/ios26tilt', ['Recents', 'FolderIndex']),
    ('dev.codex.oneuiliquidglass', 1): ('dev/codex/oneuiliveblur', ['BackdropPolicy']),
}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def run(*args, env=None):
    command = [str(x) for x in args]
    proc = subprocess.run(command, capture_output=True, text=True, env=env)
    if proc.returncode:
        raise RuntimeError(f'{command[0]} failed: {proc.stdout[-2000:]} {proc.stderr[-2000:]}')
    if proc.stderr:
        print(proc.stderr.strip()[:700], flush=True)
    return proc.stdout


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def dex_classes(data):
    check(data[:4] == b'dex\n' and len(data) == struct.unpack_from('<I', data, 32)[0], 'DEX header')
    check(hashlib.sha1(data[32:]).digest() == data[12:32], 'DEX signature')
    check(zlib.adler32(data[12:]) == struct.unpack_from('<I', data, 8)[0], 'DEX checksum')
    u32 = lambda offset: struct.unpack_from('<I', data, offset)[0]
    strings, types, count, classes = map(u32, (60, 68, 96, 100))
    names = set()
    for i in range(count):
        pos = u32(strings + 4 * u32(types + 4 * u32(classes + i * 32)))
        while data[pos] & 0x80:
            pos += 1
        names.add(data[pos+1:data.index(b'\0', pos+1)])
    check(len(names) == count, 'Duplicate class in DEX')
    return names


def dex_name(n):
    return 'classes' + (str(n) if n > 1 else '') + '.dex'


def write_apk(source, output, replacements):
    with zipfile.ZipFile(source) as src, zipfile.ZipFile(output, 'w') as dest:
        for old in sorted(src.infolist(), key=lambda i: i.header_offset):
            if SIGNATURE.fullmatch(old.filename):
                continue
            entry = zipfile.ZipInfo(old.filename, old.date_time)
            entry.compress_type, entry.external_attr = old.compress_type, old.external_attr
            if entry.compress_type == zipfile.ZIP_STORED:
                size = 16384 if entry.filename.endswith('.so') else 4
                offset = dest.fp.tell() + 30 + len(entry.filename.encode('utf8'))
                if offset % size:
                    pad = (-(offset + 6)) % size
                    entry.extra = struct.pack('<HHH', 0xd935, 2 + pad, size) + bytes(pad)
            data = replacements[entry.filename] if entry.filename in replacements else src.read(old)
            dest.writestr(entry, data)


def verify_payload(source, output, replacements):
    with zipfile.ZipFile(source) as src, zipfile.ZipFile(output) as result:
        names = lambda z: {n for n in z.namelist() if not SIGNATURE.fullmatch(n)}
        check(len(result.namelist()) == len(set(result.namelist())), 'Duplicate APK entry')
        check(names(src) == names(result) and result.testzip() is None, 'APK file list or CRC')
        all_names = set()
        old_names = set()
        # The original launcher repeats six status-icon classes in classes.dex
        # and classes4.dex. Enforce the same origins and reject any new collision.
        collisions = set()
        baseline = set()
        for name in names(src):
            data = result.read(name)
            if name in replacements:
                check(data == replacements[name], f'Rebuilt DEX changed: {name}')
            else:
                check(src.read(name) == data, f'Unintended change: {name}')
            if re.fullmatch(r'classes\d*\.dex', name):
                classes = dex_classes(data)
                originals = dex_classes(src.read(name))
                collisions.update(classes.intersection(all_names))
                baseline.update(originals.intersection(old_names))
                old_names.update(originals)
                check(originals <= classes, f'Missing classes in {name}')
                all_names.update(classes)
            item = result.getinfo(name)
            if item.compress_type == zipfile.ZIP_STORED:
                result.fp.seek(item.header_offset + 26)
                offset = item.header_offset + 30 + sum(struct.unpack('<HH', result.fp.read(4)))
                check(offset % (16384 if name.endswith('.so') else 4) == 0, f'Alignment: {name}')
        check(collisions == baseline, 'Changed duplicate class inventory')
        check('assets/xposed_init' in names(result), 'Missing Xposed entry point')
        for line in result.read('assets/xposed_init').splitlines():
            entry = line.strip()
            if entry and not entry.startswith(b'#'):
                check(b'L' + entry.replace(b'.', b'/') + b';' in all_names, 'Unresolved Xposed entry')
        return len(all_names)


def build(args, work):
    tools = args.tools.resolve()
    apktool, android = tools / 'apktool.jar', tools / 'android.jar'
    smali = ['java', '-Xmx1800m', '-cp', apktool, 'com.android.tools.smali.smali.Main', 'a']
    bak = ['java', '-Xmx1800m', '-cp', apktool, 'com.android.tools.smali.baksmali.Main', 'd', '-l']
    signer = ['java', '-cp', tools / 'signer.jar', 'com.android.apksigner.ApkSignerTool']
    expected = {}
    for line in (BASE.parent / 'apk_sha256.txt').read_text().splitlines():
        sha, path = line.split()
        expected[Path(path).parent.name] = sha
    sources = {pkg: args.apks / pkg / 'base.apk' for pkg in (args.only or MODULES)}
    for pkg, source in sources.items():
        check(digest(source) == expected[pkg], f'Input mismatch: {pkg}')
        run(*signer, 'verify', source)

    classes = work / 'classes'
    classes.mkdir()
    stubs = sorted((BASE / 'stubs').glob('*.java'))
    with zipfile.ZipFile(android) as jar:
        if 'android/view/ViewGroupOverlay.class' in jar.namelist():
            stubs.remove(BASE / 'stubs/ViewGroupOverlay.java')
    run('java', '-jar', tools / 'ecj.jar', '-proc:none', '-source', '1.8', '-target', '1.8',
        '-cp', android, '-d', classes, *stubs, *sorted((BASE / 'src').glob('*.java')))

    key = args.keystore
    env = dict(os.environ)
    if key is None:
        print('Using a fresh, temporary test certificate. It will not update an existing installation.')
        key = work / 'test.p12'
        env['STOREPASS'] = secrets.token_urlsafe(32)
        run('keytool', '-genkeypair', '-storetype', 'PKCS12', '-keystore', key, '-alias', args.alias,
            '-storepass:env', 'STOREPASS', '-dname', 'CN=Xposed Memory Test', '-validity', '3650',
            '-keyalg', 'RSA', '-keysize', '3072', env=env)
    else:
        check(bool(env.get('STOREPASS')), 'Set STOREPASS for your keystore')
    signed = work / 'signed'
    signed.mkdir()
    for pkg, source in sources.items():
        print(f'Building {pkg}', flush=True)
        replacements = {}
        with zipfile.ZipFile(source) as apk:
            for n, patch in MODULES[pkg].items():
                name = dex_name(n)
                raw = apk.read(name)
                dex_dir = work / pkg / name
                dex_dir.mkdir(parents=True)
                src, out, tree = dex_dir / 'orig.dex', dex_dir / 'new.dex', dex_dir / 'smali'
                src.write_bytes(raw)
                api = {b'035': 23, b'039': 29}[raw[4:7]]
                run(*bak, '-o', tree, src)
                patch(tree)
                helpers = set()
                if (pkg, n) in HELPERS:
                    directory, prefixes = HELPERS[pkg, n]
                    files = sorted(c for c in (classes / directory).glob('*.class')
                                   if c.stem.split('$')[0] in prefixes)
                    check(len(files) >= len(prefixes), 'Missing Java output')
                    run('java', '-cp', tools / 'r8.jar', 'com.android.tools.r8.D8', '--min-api', '23',
                        '--no-desugaring', '--lib', android, '--classpath', classes, '--output', dex_dir, *files)
                    helpers = dex_classes((dex_dir / 'classes.dex').read_bytes())
                    check(len(helpers) == len(files), 'Unexpected compiled helper set')
                    run(*bak, '-o', tree, dex_dir / 'classes.dex')
                run(*smali, '-a', api, '-o', out, tree)
                data = out.read_bytes()
                check(data[:8] == raw[:8], 'DEX version change')
                original = dex_classes(raw)
                check(not helpers & original and dex_classes(data) == original | helpers, 'DEX class inventory')
                # Ensure even large DEX files decode after all index changes.
                run(*bak, '-o', dex_dir / 'roundtrip', out)
                check(len(list((dex_dir / 'roundtrip').rglob('*.smali'))) == len(original | helpers),
                      'Incomplete disassembly')
                replacements[name] = data
        unsigned = work / f'{pkg}.unsigned.apk'
        target = signed / f'{pkg}-RAM-test.apk'
        write_apk(source, unsigned, replacements)
        run(*signer, 'sign', '--ks', key, '--ks-key-alias', args.alias, '--ks-pass', 'env:STOREPASS',
            '--key-pass', 'env:STOREPASS', '--v2-signing-enabled', 'true', '--v3-signing-enabled', 'true',
            '--v4-signing-enabled', 'false', '--out', target, unsigned, env=env)
        run(*signer, 'verify', target)
        # Exercise v2 too, even if this manifest's minimum SDK selects only v3.
        verification = run(*signer, 'verify', '--verbose', '--min-sdk-version', '24', target)
        for v in ('v2', 'v3'):
            check(re.search(rf'Verified using {v} scheme .*: true', verification), f'Invalid {v} signature')
        count = verify_payload(source, target, replacements)
        print(f'{count} classes, {len(replacements)} rebuilt DEX, v2/v3 + resources + alignment OK', flush=True)
    (signed / 'SHA256SUMS').write_text(''.join(f'{digest(p)}  {p.name}\n' for p in sorted(signed.glob('*.apk'))))
    args.out.mkdir(parents=True, exist_ok=False)
    for file in sorted(signed.iterdir()):
        shutil.copy2(file, args.out / file.name)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--apks', type=Path, required=True, help='Directory APKs from the audit archive')
    p.add_argument('--out', type=Path, required=True, help='New output directory')
    p.add_argument('--tools', type=Path, required=True, help='See README for tool versions')
    p.add_argument('--only', choices=list(MODULES), action='append')
    p.add_argument('--keystore', type=Path)
    p.add_argument('--alias', default='memory-test')
    args = p.parse_args()
    check(not args.out.exists(), 'Choose a new output directory')
    with tempfile.TemporaryDirectory(prefix='memory-modules-') as tmp:
        build(args, Path(tmp))


if __name__ == '__main__':
    main()
