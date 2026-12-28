#!/usr/bin/env python3
"""Finds the values of the phone that Samsung compiled into the code of a system.

    build_differences.py OUT.txt.xz OURS REFERENCE

Samsung builds One UI once for every phone, and the build writes values of that phone into the code: how its screen is
driven, the names of its policy files, which functions it has. The A55 has a One UI 9 of its own, so the same method is in
both systems, with the donor's value in ours and the A55's in the other. This compares every method of the two and lists

    V  a constant field that has another value
    C  a method that is the same, except for its numbers and texts
    D  a class whose methods differ in more than that (another date of the build, or a function that one phone does not have),
       with the names of some of these methods and the words and names that only one side uses
    R  a resource that has another value: a number, a switch or a setting (needs aapt2, whose path goes into $AAPT2)

as "ours > reference". Registers, offsets, the width of an instruction and the numbers of resources are left out, because
they change with every build. Nothing else of the code is written down.
"""
import hashlib
import lzma
import multiprocessing
import os
import re
import struct
import subprocess
import sys
import zipfile

from hardware_names import APPS, WIDTH, dex_parts, uleb

FIELD, METHOD, TYPE = {}, {}, {}
OTHER = re.compile(r'ExternalSynthetic|\$\$Lambda|\$\$Nest|/R\$|/R;')  # names that a compiler numbers
KINDS = {}
for op in range(0x52, 0x6e):
    KINDS[op] = 'f'
for op in (*range(0x6e, 0x73), *range(0x74, 0x79), 0xfa, 0xfb):
    KINDS[op] = 'm'
for op in (0x1c, 0x1f, 0x20, 0x22, 0x23, 0x24, 0x25):
    KINDS[op] = 't'
SAME = {0x1b: 0x1a, 0x25: 0x24, 0x29: 0x28, 0x2a: 0x28}
SAME.update({op: op - 6 for op in range(0x74, 0x79)})          # invoke/range
SAME.update({op: op - 0x20 for op in range(0xb0, 0xd0)})       # /2addr
SAME.update({op: 0x12 for op in (0x13, 0x14, 0x15)})
SAME.update({op: 0x16 for op in (0x17, 0x18, 0x19)})
SAME.update({op: op - 0xd8 + 0xd0 for op in range(0xd8, 0xe0)})  # /lit8 and /lit16


def token(text):
    return hashlib.blake2b(text, digest_size=6).digest()


def number(value):
    """Resources get other numbers with every build."""
    return 'res' if 0x1000000 <= value < 0x2000000 or 0x7f000000 <= value <= 0x7fffffff else value


def encoded(d, p):
    """One value of an encoded array: (the value or None, the next offset)."""
    kind, size = d[p] & 31, (d[p] >> 5) + 1
    p += 1
    if kind == 0x1c:
        n, p = uleb(d, p)
        for _ in range(n):
            _, p = encoded(d, p)
        return 'array', p
    if kind == 0x1f:
        return bool(size - 1), p
    if kind == 0x1e:
        return None, p
    raw = d[p:p + size]
    p += size
    if kind in (0, 2, 4, 6):
        return number(int.from_bytes(raw, 'little', signed=True)), p
    if kind == 3:
        return int.from_bytes(raw, 'little'), p
    if kind == 0x10:
        return round(struct.unpack('<f', raw.rjust(4, b'\0'))[0], 6), p
    if kind == 0x11:
        return struct.unpack('<d', raw.rjust(8, b'\0'))[0], p
    if kind == 0x17:
        return ('s', int.from_bytes(raw, 'little')), p
    return 'other', p


def read(d, head, methods, fields):
    """Fills methods: name -> (hash of the code without constants, its length, the constants, the names it uses), and
    fields: name -> constant."""
    u = lambda o: struct.unpack_from('<I', d, o)[0]
    h = lambda o: struct.unpack_from('<H', d, o)[0]
    ns, so, nt, to, np, po, nf, fo, nm, mo, nc, co = struct.unpack_from('<12I', d, head + 0x38)

    def string(i):
        _, o = uleb(d, u(so + 4 * i))
        return d[o:d.index(0, o)]
    strings = [string(i) for i in range(ns)]
    types = [strings[u(to + 4 * i)] for i in range(nt)]
    protos = []
    for i in range(np):
        _, ret, o = struct.unpack_from('<III', d, po + 12 * i)
        protos.append(b'(' + b''.join(types[h(o + 4 + 2 * k)] for k in range(u(o))) + b')' + types[ret] if o
                      else b'()' + types[ret])
    fnames = [(types[h(fo + 8 * i)], strings[u(fo + 8 * i + 4)]) for i in range(nf)]
    mnames = [types[h(mo + 8 * i)] + b'->' + strings[u(mo + 8 * i + 4)] + protos[h(mo + 8 * i + 2)] for i in range(nm)]
    refs = {'t': [token(t) for t in types], 'f': [token(a + b'.' + b) for a, b in fnames], 'm': [token(m) for m in mnames]}

    def code(p):
        end = p + 16 + 2 * u(p + 12)
        p += 16
        shape, consts, used = bytearray(), [], set()
        while p < end:
            op = d[p]
            if op == 0:
                if d[p + 1]:
                    kind, cnt = struct.unpack_from('<HH', d, p)
                    if kind == 0x300:
                        size = u(p + 4) * cnt
                        values = d[p + 8:p + 8 + size]
                        consts.append([int.from_bytes(values[k:k + cnt], 'little', signed=True) for k in range(0, size, cnt)]
                                      if size // max(cnt, 1) <= 64 else token(values).hex())
                        p += 2 * ((size + 1) // 2 + 4)
                    else:
                        keys = 1 if kind == 0x100 else cnt
                        consts.extend(number(struct.unpack_from('<i', d, p + 4 + 4 * k)[0]) for k in range(keys))
                        p += 2 * (cnt * 2 + 4 if kind == 0x100 else cnt * 4 + 2)
                    continue
                p += 2
                continue
            if op > 9:  # not a move between registers
                shape.append(SAME.get(op, op))
                kind = KINDS.get(op)
                if kind:
                    shape += refs[kind][h(p + 2)]
                    if kind != 't':
                        used.add((kind, h(p + 2)))
                elif op == 0x1a:
                    consts.append(('s', h(p + 2)))
                elif op == 0x1b:
                    consts.append(('s', u(p + 2)))
                elif op == 0x12:
                    v = d[p + 1] >> 4
                    consts.append(v - 16 if v > 7 else v)
                elif op in (0x13, 0x16) or 0xd0 <= op <= 0xd7:
                    consts.append(struct.unpack_from('<h', d, p + 2)[0])
                elif op in (0x14, 0x17):
                    consts.append(number(struct.unpack_from('<i', d, p + 2)[0]))
                elif op == 0x15:
                    consts.append(number(struct.unpack_from('<h', d, p + 2)[0] << 16))
                elif op == 0x18:
                    consts.append(struct.unpack_from('<q', d, p + 2)[0])
                elif op == 0x19:
                    consts.append(struct.unpack_from('<h', d, p + 2)[0] << 48)
                elif 0xd8 <= op <= 0xe2:
                    consts.append(struct.unpack_from('<b', d, p + 3)[0])
            p += 2 * WIDTH[op]
        return (hashlib.blake2b(shape, digest_size=8).digest(), len(shape),
                tuple(strings[c[1]].decode('utf-8', 'replace') if type(c) is tuple else str(c) if type(c) is list else c
                      for c in consts), lambda: {plain(kind, i) for kind, i in used})

    def plain(kind, i):
        """Class.name of a method or a field, without its package and its types."""
        owner, name = fnames[i] if kind == 'f' else (types[h(mo + 8 * i)], strings[u(mo + 8 * i + 4)])
        return (owner.rstrip(b';').split(b'/')[-1] + b'.' + name).decode('utf-8', 'replace')

    for c in range(nc):
        cls, _, _, _, _, _, o, static = struct.unpack_from('<8I', d, co + 32 * c)
        name = types[cls].decode('utf-8', 'replace')
        if not o or OTHER.search(name):
            continue
        sf, o = uleb(d, o)
        inf, o = uleb(d, o)
        dm, o = uleb(d, o)
        vm, o = uleb(d, o)
        own, i = [], 0
        for _ in range(sf):
            step, o = uleb(d, o)
            _, o = uleb(d, o)
            i += step
            own.append(i)
        for _ in range(2 * inf):
            _, o = uleb(d, o)
        if static:
            n, p = uleb(d, static)
            for k in range(min(n, len(own))):
                value, p = encoded(d, p)
                if type(value) is tuple:
                    value = strings[value[1]].decode('utf-8', 'replace')
                if value not in (None, 'other', 'array', 'res'):
                    fields[name + '->' + fnames[own[k]][1].decode('utf-8', 'replace')] = value
        for count in (dm, vm):
            i = 0
            for _ in range(count):
                step, o = uleb(d, o)
                _, o = uleb(d, o)
                at, o = uleb(d, o)
                i += step
                if at:
                    methods[mnames[i].decode('utf-8', 'replace')] = code(at)


def load(path):
    methods, fields = {}, {}
    with zipfile.ZipFile(path) as z:
        for i in z.namelist():
            if re.fullmatch(r'classes\d*\.dex', i):
                d = z.read(i)
                for head in dex_parts(d):
                    read(d, head, methods, fields)
    return methods, fields


def resources(path):
    """Name -> value without a qualifier, for the kinds of resources that can hold a setting."""
    out, name = {}, None
    text = subprocess.run([os.environ['AAPT2'], 'dump', 'resources', path], capture_output=True, text=True, errors='replace').stdout
    for line in text.splitlines():
        if line.startswith('    resource '):
            name = line.split()[2]
            if name.split('/')[0] not in ('bool', 'integer', 'dimen', 'fraction', 'array', 'string') or 'obfuscated' in name:
                name = None
        elif name and line.startswith('      ('):
            plain = line.startswith('      () ')
            if plain:
                out[name] = line[9:].strip()
        elif name and plain and name in out:
            out[name] += ' ' + line.strip()
    # A text with spaces is shown to people, and a number of another resource changes with every build.
    return {k: v for k, v in out.items() if '@' not in v and (k[0] != 's' or ' ' not in v)}


def show(value):
    text = repr(value) if isinstance(value, str) else str(value)
    return text if len(text) <= 90 else text[:87] + '...'


def pairs(a, b):
    """What differs between two lists of constants. They are equally long when the code is the same."""
    if len(a) != len(b):
        return [f'{len(a)} constants > {len(b)}']
    out = []
    for x, y in zip(a, b):
        if x != y and f'{show(x)} > {show(y)}' not in out:
            out.append(f'{show(x)} > {show(y)}')
    return out


def compare(job):
    name, ours, reference = job
    try:
        (m1, f1), (m2, f2) = load(ours), load(reference)
    except Exception as e:
        return name, [f'# not compared: {e!r}'[:200]]
    lines, other = [], {}
    if 'AAPT2' in os.environ and name.endswith('.apk'):
        r1, r2 = resources(ours), resources(reference)
        lines += [f'R {k}: {r1.get(k, "-")[:400]} > {r2.get(k, "-")[:400]}' for k in sorted(r1.keys() | r2.keys()) if r1.get(k) != r2.get(k)]
    if not m1 and not m2:
        return name, lines
    for k in sorted(f1.keys() & f2.keys()):
        if show(f1[k]) != show(f2[k]):  # by its text, because NaN is not equal to itself
            lines.append(f'V {k}: {show(f1[k])} > {show(f2[k])}')
    same = 0
    for k in sorted(m1.keys() & m2.keys()):
        a, b = m1[k], m2[k]
        if a[0] == b[0]:
            if a[2] != b[2]:
                lines.append(f'C {k}: ' + ', '.join(pairs(a[2], b[2])[:12]))
            else:
                same += 1
        else:
            words = [set(w for w in x[2] if type(w) is str and 2 < len(w) <= 60 and ' ' not in w) for x in (a, b)]
            names = [a[3](), b[3]()]
            row = other.setdefault(k.split('->')[0], [0, set(), set(), set(), set(), []])
            row[0] += 1
            row[1] |= words[0] - words[1]
            row[2] |= words[1] - words[0]
            row[3] |= names[0] - names[1]
            row[4] |= names[1] - names[0]
            row[5].append(k.split('->')[1].split('(')[0])
    # Shortened names change with every build. Such a method is recognised by its code, if only one on each side has it.
    left = [{}, {}]
    for side, mine, theirs in ((left[0], m1, m2), (left[1], m2, m1)):
        for k in mine.keys() - theirs.keys():
            if mine[k][1] >= 60:
                side.setdefault(mine[k][0], []).append(k)
    for shape in sorted(left[0].keys() & left[1].keys()):
        a, b = left[0][shape], left[1][shape]
        if len(a) == len(b) == 1 and m1[a[0]][2] != m2[b[0]][2]:
            lines.append(f'C {a[0]} (there {b[0].split("(")[0]}): ' + ', '.join(pairs(m1[a[0]][2], m2[b[0]][2])[:12]))
    for k, (n, a, b, c, d, found) in sorted(other.items()):
        lines.append(f'D {k}: {n} (' + ' '.join(found[:6]) + ')' + ''.join(
            f' {title} ' + ' '.join(sorted(x)[:15]) for title, x in (('ours', a), ('there', b), ('uses ours', c), ('uses there', d)) if x))
    return name, [f'# {len(m1)} methods, {len(m2)} there, {same} the same', *lines]


def main(target, ours, reference):
    jobs = []
    for folder, _, files in os.walk(ours):
        for f in files:
            path = os.path.join(folder, f)
            name = '/' + os.path.relpath(path, ours)
            there = reference + name
            if f.endswith(('.apk', '.jar')) and not os.path.islink(path) and not APPS.search(path):
                if not os.path.isfile(there):
                    # An app can have its version in its name.
                    plain = lambda s: re.sub(r'[\d._]+', '', s)
                    up = os.path.dirname(os.path.dirname(there))
                    near = [os.path.join(up, x, y) for x in (os.listdir(up) if os.path.isdir(up) else [])
                            if plain(x) == plain(os.path.basename(os.path.dirname(path))) and os.path.isdir(os.path.join(up, x))
                            for y in os.listdir(os.path.join(up, x)) if y.endswith('.apk')]
                    if len(near) != 1:
                        continue
                    there = near[0]
                jobs.append((name, path, there))
    jobs.sort(key=lambda j: -os.path.getsize(j[1]))
    count = dict.fromkeys('VCDR', 0)
    with multiprocessing.Pool() as pool, lzma.open(target, 'wt') as out:
        for name, lines in pool.imap_unordered(compare, jobs, 1):
            for line in lines:
                count[line[0]] = count.get(line[0], 0) + 1
            if lines:
                print(f'== {name}', *lines, sep='\n', file=out)
    print(f'{len(jobs)} files compared: {count["V"]} constant fields and {count["C"]} methods with other values, '
          f'{count["D"]} classes with other code, {count["R"]} resources with other values')


if __name__ == '__main__':
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
