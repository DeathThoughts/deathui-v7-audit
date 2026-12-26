#!/usr/bin/env python3
"""Lists the names through which a Samsung system talks to its phone: HALs, kernel files, properties, features, policy.

    hardware_names.py OUT.json.xz ROOT [PREFIX=ROOT ...]

The DeathUI 9 system comes from another phone than its vendor and its kernel. Two faults of its first public build had the
same cause: the system used a name or a value that the drivers of the A55 do not know. This list, made from the A55's own
stock system and from ours, shows where else that can happen.

Only names go into the list. Every other string is kept as a hash of 6 bytes, per file and, for classes that touch the
hardware, per class. That answers "does the stock system send this word of the driver?" without any text of its files.
"""
import base64
import collections
import hashlib
import json
import lzma
import multiprocessing
import os
import re
import struct
import sys
import xml.etree.ElementTree as ET
import zipfile

NAMES = {
    'path': re.compile(rb'/(?:sys|proc|dev|efs|odm|vendor|mnt/vendor|data/vendor|system/etc|system/lib64)/[\w./@%:+\-]{2,150}'),
    'hal': re.compile(rb'(?:vendor|android)\.[a-z]\w*\.[\w.]+(?:@\d+\.\d+)?(?:::|\.)I[A-Z]\w+(?:/[\w.\-]+)?'),
    'prop': re.compile(rb'(?<![\w./])(?:ro|persist|vendor|sys|ril|gsm|init|odm|security|service|wlan|audio|media|debug|dev|hw'
                       rb'|storage|selinux|vold|config|bluetooth|sec|knox)\.[a-zA-Z0-9_][\w.\-]{2,90}'),
    'lib': re.compile(rb'(?<!\w)lib[\w.+\-]{2,70}\.so'),
}
TEXT = ('.rc', '.xml', '.prop', '.json', '.conf', '.sh', '.cfg', '.txt')
LEAVE = ('.vdex', '.oat', '.art', '.odex', '.ttf', '.otf', '.ogg', '.qmg', '.webp', '.fsv_meta')
# Apps that ship as they are in every phone of Samsung, Google or a partner. They are large and hold nothing of the phone.
APPS = re.compile(r'/(GmsCore|Chrome|TrichromeLibrary|WebViewGoogle|Velvet|YouTube|Gmail2|Maps|Photos|Drive|Duo|Messages|GoogleTTS'
                  r'|SamsungTTS|OfflineLanguage|Swiftkey|HoneyBoard|Facebook|Netflix|Spotify|LinkedIn|OneDrive|Office|Notes\d)')
HARDWARE = re.compile(rb'^/(sys|proc|dev|efs)/')
CALLS = {b'setParameters', b'getParameters', b'sendMiscEvent'}


def mark(word):
    return hashlib.blake2b(word, digest_size=6).digest()


def words(text):
    """The word itself, its parts, and its ends: a linker keeps "connect" only as the end of "disconnect"."""
    if text.count(b' ') > 3:
        return
    yield text
    parts = [p for p in re.split(rb'[=;,:\s|&"\'()\[\]{}<>/]+', text) if len(p) > 2]
    if len(parts) > 1:
        yield from parts
    for m in list(re.finditer(rb'(?<=[_/. :\-])\w', text))[:5]:
        if len(text) - m.start() > 2:
            yield text[m.start():]


def uleb(d, o):
    r = s = 0
    while True:
        b = d[o]
        o += 1
        r |= (b & 127) << s
        s += 7
        if b < 128:
            return r, o


# The width of each instruction in units of 16 bits.
WIDTH = [1] * 256
for op in [2, 5, 8, 0x13, 0x15, 0x16, 0x19, 0x1a, 0x1c, 0x1f, 0x20, 0x22, 0x23, 0x29, 0xfe, 0xff, *range(0x2d, 0x3e),
           *range(0x44, 0x6e), *range(0x90, 0xb0), *range(0xd0, 0xe3)]:
    WIDTH[op] = 2
for op in [3, 6, 9, 0x14, 0x17, 0x1b, 0x24, 0x25, 0x26, 0x2a, 0x2b, 0x2c, *range(0x6e, 0x73), *range(0x74, 0x79), 0xfc, 0xfd]:
    WIDTH[op] = 3
WIDTH[0x18], WIDTH[0xfa], WIDTH[0xfb] = 5, 4, 4


def dex_parts(d):
    # A dex 041 file holds several dex files, and their offsets count from the start of the file.
    head = 0
    while head < len(d) and d[head:head + 4] == b'dex\n':
        yield head
        head += struct.unpack_from('<I', d, head + 0x20)[0]


def read_dex(d, head):
    """All strings, and class -> its strings for the classes that name a kernel file or call an audio parameter."""
    u = lambda o: struct.unpack_from('<I', d, o)[0]
    ns, so, _, to, _, _, _, _, nm, mo, nc, co = struct.unpack_from('<12I', d, head + 0x38)

    def string(i):
        _, o = uleb(d, u(so + 4 * i))
        return d[o:d.index(0, o)]
    strings = [string(i) for i in range(ns)]
    if not any(HARDWARE.match(s) or s in CALLS for s in strings):
        return strings, {}
    calls = {i for i in range(nm) if strings[u(mo + 8 * i + 4)] in CALLS}
    classes = {}
    for c in range(nc):
        cls, _, _, _, _, _, o, static = struct.unpack_from('<8I', d, co + 32 * c)
        found, near = set(), False
        if static:
            # Constants of the class: only the strings among its static values are read.
            n, p = uleb(d, static)
            for _ in range(n):
                kind, size = d[p] & 31, (d[p] >> 5) + 1
                p += 1
                if kind == 0x17:
                    found.add(int.from_bytes(d[p:p + size], 'little'))
                elif kind in (0x1c, 0x1d):
                    break
                if kind not in (0x1e, 0x1f):
                    p += size
        if o:
            sf, o = uleb(d, o)
            inf, o = uleb(d, o)
            dm, o = uleb(d, o)
            vm, o = uleb(d, o)
            for _ in range(2 * (sf + inf)):
                _, o = uleb(d, o)
            for _ in range(dm + vm):
                _, o = uleb(d, o)
                _, o = uleb(d, o)
                code, o = uleb(d, o)
                if not code:
                    continue
                p = code + 16
                end = p + 2 * u(code + 12)
                while p < end:
                    op = d[p]
                    if op == 0 and d[p + 1]:
                        kind, cnt = struct.unpack_from('<HH', d, p)
                        p += 2 * (cnt * 2 + 4 if kind == 0x100 else cnt * 4 + 2 if kind == 0x200
                                  else (u(p + 4) * cnt + 1) // 2 + 4)
                        continue
                    if op == 0x1a:
                        found.add(struct.unpack_from('<H', d, p + 2)[0])
                    elif op == 0x1b:
                        found.add(u(p + 2))
                    elif 0x6e <= op <= 0x78 and op != 0x73 and struct.unpack_from('<H', d, p + 2)[0] in calls:
                        near = True
                    p += 2 * WIDTH[op]
        if near or any(HARDWARE.match(strings[i]) for i in found):
            classes[strings[u(to + 4 * cls)].decode()] = {strings[i] for i in found}
    return strings, classes


def read_file(job):
    root, prefix, path = job
    name = prefix + '/' + os.path.relpath(path, root)
    out = {k: set() for k in NAMES}
    marks, classes, assets = set(), {}, []

    def add(data, strings):
        for kind, pattern in NAMES.items():
            out[kind].update(m.decode('ascii') for m in pattern.findall(data))
        for s in strings:
            marks.update(map(mark, words(s)))
    try:
        with open(path, 'rb') as f:
            data = f.read()
        if data[:4] == b'PK\3\4':
            with zipfile.ZipFile(path) as z:
                for i in z.infolist():
                    if i.filename.startswith(('assets/', 'res/raw')):
                        assets.append(i.filename)
                    if i.filename.endswith('.dex'):
                        dex = z.read(i)
                        for head in dex_parts(dex):
                            strings, found = read_dex(dex, head)
                            add(b'\0'.join(strings), (s for s in strings if 2 < len(s) < 100 and s[-1:] != b';'))
                            for c, s in found.items():
                                classes.setdefault(c, set()).update(s)
                    elif i.filename.endswith('.so') and '/arm64' in i.filename:
                        so = z.read(i)
                        add(so, re.findall(rb'(?<![ -~])[ -~]{3,120}(?=\0)', so))
        elif data[:4] == b'\x7fELF' or name.endswith('.ko'):
            add(data, re.findall(rb'(?<![ -~])[ -~]{3,120}(?=\0)', data))
        elif name.endswith(TEXT):
            add(data, re.findall(rb'[\w./:@%+\-]{3,120}', data))
        else:
            return name, None
    except Exception as e:  # One unreadable file must not end the list.
        print('skipped', name, repr(e)[:120], file=sys.stderr)
        return name, None
    pack = lambda s: base64.b85encode(b''.join(sorted(s))).decode()
    row = {k: sorted(v) for k, v in out.items() if v}
    row.update(words=pack(marks), classes={c: pack({mark(x) for x in s}) for c, s in classes.items()}, assets=assets[:3000])
    return name, row


def settings(root, prefix):
    """The plain settings of a tree: files with a hash, features, properties, what init does to kernel files, HALs, SELinux."""
    out = collections.defaultdict(dict)
    for folder, _, files in os.walk(root):
        for f in files:
            path = os.path.join(folder, f)
            name = prefix + '/' + os.path.relpath(path, root)
            if os.path.islink(path):
                continue
            out['tree'][name] = os.path.getsize(path)
            with open(path, 'rb') as g:
                out['hash'][name] = hashlib.file_digest(g, 'sha256').hexdigest()[:16]
            try:
                if f == 'floating_feature.xml':
                    text = open(path, encoding='utf-8-sig').read()
                    out['floating'].update(re.findall(r'<(SEC_FLOATING_FEATURE_\w+)>(.*?)</\1>', text, re.S))
                elif f.endswith('.prop'):
                    lines = open(path, encoding='utf-8', errors='replace').read().splitlines()
                    out['props'][name] = dict(x.strip().split('=', 1) for x in lines if '=' in x and x.strip()[0] != '#')
                elif f.endswith('.rc'):
                    kept, user = [], ''
                    for line in open(path, encoding='utf-8', errors='replace'):
                        line = ' '.join(line.split())
                        if line.startswith(('service ', 'on ')):
                            user = line
                        if re.match(r'service |(write|chown|chmod|copy|symlink|restorecon|setprop|mount|exec|start) ', line):
                            kept.append(line if line == user else f'{user} :: {line}')
                    out['rc'][name] = kept
                elif f.endswith('.cil') or 'sepolicy' in name and f.endswith('.txt'):
                    rules = re.findall(r'^\((?:genfscon .*|allowx? \S+ (?:sysfs|proc|efs|debugfs|tracefs|hal_|vendor_|\w*_device|'
                                       r'\w*_hwservice|\w*_efs|\w*sysfs|\w*vendor)\w* .*)\)$', open(path).read(), re.M)
                    out['policy'][name] = rules
                elif f.endswith('.xml') and ('/permissions/' in name or '/vintf/' in name or '/sysconfig/' in name):
                    tree = ET.parse(path).getroot()
                    if '/vintf/' in name:
                        out['vintf'][name] = [
                            [h.get('format'), h.findtext('name'), h.get('optional'), [v.text for v in h.findall('version')],
                             [x.text for x in h.iter() if x.tag in ('fqname', 'instance', 'regex-instance')]]
                            for h in tree.findall('hal')]
                    else:
                        for x in tree.iter('feature'):
                            out['feature'].setdefault(x.get('name'), []).append(name)
            except Exception as e:
                print('skipped', name, repr(e)[:120], file=sys.stderr)
    return out


def main(target, *trees):
    jobs, plain = [], {}
    for tree in trees:
        prefix, _, root = tree.rpartition('=')
        for kind, rows in settings(root, prefix).items():
            plain.setdefault(kind, {}).update(rows)
        for folder, _, files in os.walk(root):
            for f in files:
                path = os.path.join(folder, f)
                if not os.path.islink(path) and not f.endswith(LEAVE) and not APPS.search(path):
                    jobs.append((root, prefix, path))
    jobs.sort(key=lambda j: -os.path.getsize(j[2]))
    with multiprocessing.Pool() as pool:
        files = {n: row for n, row in pool.imap_unordered(read_file, jobs) if row}
    with lzma.open(target, 'wt', preset=1) as f:
        json.dump({'files': files, **plain}, f)
    print(f'{len(jobs)} files read, {len(files)} listed, {sum(len(r["classes"]) for r in files.values())} classes that touch '
          f'the hardware,', ', '.join(f'{k} {len(v)}' for k, v in plain.items()))


if __name__ == '__main__':
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
