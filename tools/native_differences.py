#!/usr/bin/env python3
"""Finds the functions that Samsung compiled differently for two phones, in the native files of two systems.

    native_differences.py OUT.txt.xz OURS REFERENCE [PATTERN]

build_differences.py does this for apps and jars. The audio service, the Bluetooth module and most of what talks to a driver
are native, and the build writes the names and numbers of a phone into them as well: the donor's audio service announces
headphones with other names than the A55's own does. This compares every function of the files that are in both trees, by the
function names that Android keeps in them (.gnu_debugdata), and lists

    T  a function that is the same, except for its texts
    C  a function that is the same, except for its numbers
    D  a function whose code differs, with the names and texts that only one side uses
    N  how many functions only one side has, with their names

as "ours > reference". Addresses are left out, because they change with every build. Only names, short texts and numbers are
written down. PATTERN limits the files, as a regular expression for their path.
"""
import hashlib
import lzma
import multiprocessing
import os
import re
import struct
import sys

SUFFIX = re.compile(r'\.(?:llvm|__uniq|part|constprop|isra)\.?\d*(?:\.\d+)*|\.cfi(?:_jt)?|\$[0-9a-f]{16,}')
QUIET = re.compile(r'^(?:\$[xd]|__cfi_|__typeid|_GLOBAL__|\.L)')


def sections(d):
    at, = struct.unpack_from('<Q', d, 0x28)
    size, count, names = struct.unpack_from('<HHH', d, 0x3a)
    rows = [struct.unpack_from('<IIQQQQIIQQ', d, at + size * i) for i in range(count)]
    text = rows[names][4]
    return {d[text + r[0]:d.index(0, text + r[0])].decode(): r for r in rows}


def symbols(d, table, names):
    """(name, address, size, is a function) of one symbol table."""
    for i in range(1, table[5] // 24):
        name, info, _, where, value, size = struct.unpack_from('<IBBHQQ', d, table[4] + 24 * i)
        at = names[4] + name
        yield d[at:d.index(0, at)].decode('utf-8', 'replace'), value, size, info & 15 == 2 and where != 0


def relocations(d, section):
    """(slot, kind, symbol, addend). Android packs most of them (APS2)."""
    p, end = section[4], section[4] + section[5]
    if d[p:p + 4] != b'APS2':
        for o in range(p, end - 23, 24):
            slot, info, add = struct.unpack_from('<QQq', d, o)
            yield slot, info & 0xffffffff, info >> 32, add
        return
    p += 4

    def number():
        nonlocal p
        r = s = 0
        while True:
            b = d[p]
            p += 1
            r |= (b & 127) << s
            s += 7
            if b < 128:
                return r - (1 << s) if b & 64 else r
    left, slot, add = number(), number(), 0
    while left > 0:
        size, flags = number(), number()
        delta = number() if flags & 2 else 0
        info = number() if flags & 1 else 0
        if not flags & 8:
            add = 0
        elif flags & 4:
            add += number()
        for _ in range(size):
            slot += delta if flags & 2 else number()
            if not flags & 1:
                info = number()
            if flags & 8 and not flags & 4:
                add += number()
            yield slot, info & 0xffffffff, info >> 32, add
        left -= size


class Library:
    def __init__(self, path):
        with open(path, 'rb') as f:
            self.d = d = f.read()
        if d[:5] != b'\x7fELF\2' or struct.unpack_from('<H', d, 18)[0] != 183:
            raise ValueError('not an arm64 file')
        self.s = s = sections(d)
        self.functions, self.names = {}, {}
        rows = []
        if '.gnu_debugdata' in s:
            small = lzma.decompress(d[s['.gnu_debugdata'][4]:s['.gnu_debugdata'][4] + s['.gnu_debugdata'][5]])
            t = sections(small)
            if '.symtab' in t:
                rows += symbols(small, t['.symtab'], t['.strtab'])
        dynamic = list(symbols(d, s['.dynsym'], s['.dynstr'])) if '.dynsym' in s else []
        for name, value, size, code in rows + dynamic:
            if code and size and not QUIET.match(name):
                name = SUFFIX.sub('', name)
                self.names.setdefault(value, name)
                self.functions.setdefault((name, value), size)
        # What a slot of the global offset table stands for, and which slot an entry of the linkage table uses.
        self.slots = {}
        imports = [''] + [r[0] for r in dynamic]
        for part in ('.rela.dyn', '.rela.plt'):
            if part in s:
                for slot, _, symbol, _ in relocations(d, s[part]):
                    if symbol:
                        self.slots[slot] = SUFFIX.sub('', imports[symbol])
        if '.plt' in s:
            _, _, _, base, at, size = s['.plt'][:6]
            for o in range(at + 32, at + size - 11, 4):
                w, x = struct.unpack_from('<II', d, o)
                if w & 0x9f00001f == 0x90000010 and x & 0xffc003ff == 0xf9400211:  # adrp x16; ldr x17, [x16, #..]
                    pc = base + o - at
                    slot = self.page(w, pc) + ((x >> 10 & 0xfff) << 3)
                    # With branch protection an entry starts one instruction earlier.
                    early = struct.unpack_from('<I', d, o - 4)[0] == 0xd503245f
                    self.names[pc - 4 * early] = self.slots.get(slot, '?')
        self.loads = []
        at, = struct.unpack_from('<Q', d, 0x20)
        size, count = struct.unpack_from('<HH', d, 0x36)
        for i in range(count):
            kind, _, offset, address, _, length = struct.unpack_from('<IIQQQQ', d, at + size * i)
            if kind == 1:
                self.loads.append((address, address + length, offset))

    @staticmethod
    def page(w, pc):
        value = (w >> 5 & 0x7ffff) << 2 | w >> 29 & 3
        return (pc & ~0xfff) + ((value - (1 << 21) if value >> 20 else value) << 12)

    def text(self, address):
        """The text at an address, if it looks like one."""
        r = self.s.get('.rodata')
        if not r or not r[3] <= address < r[3] + r[5]:
            return None
        o = r[4] + address - r[3]
        if o > r[4] and self.d[o - 1]:
            pass  # A linker also shares the end of a longer text.
        end = self.d.find(b'\0', o, o + 400)
        raw = self.d[o:end] if end > o else b''
        return raw.decode() if len(raw) > 1 and all(31 < c < 127 or c in b'\n\t' for c in raw) else None

    def read(self, address, size):
        for low, high, offset in self.loads:
            if low <= address and address + size <= high:
                return offset + address - low
        raise ValueError(hex(address))

    def code(self, name, address, size):
        """(hash of the code without its numbers, the numbers, the texts, the names it uses)"""
        shape, numbers, texts, used, base = bytearray(), [], [], [], {}
        o = self.read(address, size)
        for i in range(0, size & ~3, 4):
            w, = struct.unpack_from('<I', self.d, o + i)
            pc, rd, rn = address + i, w & 31, w >> 5 & 31
            if w & 0x9f000000 == 0x90000000:
                base[rd] = self.page(w, pc)
                shape += struct.pack('<I', 0x90000000)
                continue
            if w & 0xffc00000 == 0x91000000 and rn in base:                       # add rd, rn, #low
                target = base[rn] + (w >> 10 & 0xfff)
                base[rd] = target
                shape += struct.pack('<I', 0x91000000)
                t = self.text(target)
                if t is not None:
                    texts.append(t)
                continue
            if w & 0x9f000000 == 0x10000000:                                       # adr
                value = (w >> 5 & 0x7ffff) << 2 | w >> 29 & 3
                t = self.text(pc + (value - (1 << 21) if value >> 20 else value))
                if t is not None:
                    texts.append(t)
                shape += struct.pack('<I', 0x10000000)
                base.pop(rd, None)
                continue
            if w & 0x3b000000 == 0x39000000 and rn in base:                       # ldr or str, [rn, #low]
                width = (w >> 30) if not (w >> 26 & 1 and w >> 23 & 1) else 4
                place = base[rn] + ((w >> 10 & 0xfff) << width)
                slot = self.slots.get(place)
                if slot:
                    used.append(slot)
                elif w >> 26 & 1:                                                  # a short text is copied in one piece
                    t = self.text(place)
                    if t is not None and len(t) > 7:
                        texts.append(t)
                shape += struct.pack('<I', w & 0xffc00000)
                if w >> 22 & 3 and not w >> 26 & 1:
                    base.pop(rd, None)
                continue
            if w & 0x7c000000 == 0x14000000:                                       # b, bl
                step = w & 0x3ffffff
                target = pc + ((step - (1 << 26) if step >> 25 else step) << 2)
                shape += struct.pack('<I', w & 0xfc000000)
                if not address <= target < address + size:
                    used.append(self.names.get(target, 'f'))
                if w >> 31:
                    for k in [k for k in base if k < 19]:                          # a call may change these registers
                        del base[k]
                continue
            if w & 0xff000010 == 0x54000000 or w & 0x7e000000 == 0x34000000:       # b.cond, cbz, cbnz
                shape += struct.pack('<I', w & 0xff00001f)
                continue
            if w & 0x7e000000 == 0x36000000:                                       # tbz, tbnz: the number of the bit counts
                shape += struct.pack('<I', w & 0xfff8001f)
                continue
            if w & 0x1f800000 == 0x12800000:                                       # movn, movz, movk
                numbers.append(w >> 5 & 0xffff)
                shape += struct.pack('<I', w & 0xffe0001f)
                base.pop(rd, None)
                continue
            if w & 0x1f000000 == 0x11000000 and rn != 31 and rd != 31 or w & 0x7f80001f == 0x7100001f:  # add, sub, cmp with a number
                numbers.append(w >> 10 & 0xfff)
                shape += struct.pack('<I', w & 0xffc003ff)
                base.pop(rd, None)
                continue
            shape += struct.pack('<I', w)
            base.pop(rd, None)
        return hashlib.blake2b(shape, digest_size=8).digest(), tuple(numbers), tuple(texts), tuple(used), size

    def all(self):
        out = {}
        for (name, address), size in sorted(self.functions.items(), key=lambda x: x[0][1]):
            try:
                out.setdefault(name, []).append(self.code(name, address, size))
            except ValueError:
                pass
        return out


def short(texts, limit=12):
    kept = [' '.join(t.split())[:80] for t in texts]
    return ' | '.join(sorted(kept)[:limit]) + (f' (+{len(kept) - limit})' if len(kept) > limit else '')


def compare(job):
    name, ours, reference = job
    try:
        a, b = Library(ours).all(), Library(reference).all()
    except Exception as e:
        return name, [f'# not compared: {e!r}'[:200]]
    lines, same = [], 0
    for k in sorted(a.keys() & b.keys()):
        if sorted(a[k]) == sorted(b[k]):
            same += 1
            continue
        left = [x for x in a[k] if x not in b[k]] or a[k]
        right = [x for x in b[k] if x not in a[k]] or b[k]
        x, y = left[0], right[0]
        if x[0] == y[0] and x[3] == y[3]:
            if x[1] != y[1]:
                pairs = [f'{m} > {n}' for m, n in zip(x[1], y[1]) if m != n] or [f'{len(x[1])} numbers > {len(y[1])}']
                lines.append(f'C {k}: ' + ', '.join(dict.fromkeys(pairs)))
            if x[2] != y[2]:
                pairs = [f'"{short([m])}" > "{short([n])}"' for m, n in zip(x[2], y[2]) if m != n]
                lines.append(f'T {k}: ' + ', '.join(pairs or [f'{len(x[2])} texts > {len(y[2])}'])[:900])
            if x[1] == y[1] and x[2] == y[2]:
                lines.append(f'C {k}: {len(a[k])} copies > {len(b[k])}')
        else:
            words = []
            for i, title in ((2, 'texts'), (3, 'uses')):
                p, q = set(x[i]) - set(y[i]), set(y[i]) - set(x[i])
                if p:
                    words.append(f'{title} ours: {short(p)}')
                if q:
                    words.append(f'{title} there: {short(q)}')
            lines.append(f'D {k}: {x[4]} > {y[4]} bytes' + (', ' + '; '.join(words) if words else ''))
    for title, mine, theirs in (('ours', a, b), ('there', b, a)):
        only = sorted(mine.keys() - theirs.keys())
        if only:
            lines.append(f'N only {title}, {len(only)}: ' + ' '.join(only)[:20000])
    return name, [f'# {len(a)} functions, {len(b)} there, {same} the same', *lines] if len(lines) else []


def main(target, ours, reference, pattern='.'):
    jobs, wanted = [], re.compile(pattern)
    for folder, _, files in os.walk(ours):
        for f in files:
            path = os.path.join(folder, f)
            name = '/' + os.path.relpath(path, ours)
            there = reference + name
            if not wanted.search(name) or os.path.islink(path) or not os.path.isfile(there) or os.path.islink(there):
                continue
            with open(path, 'rb') as x, open(there, 'rb') as y:
                if x.read(4) != b'\x7fELF' or (x.read() == y.read()[4:]):
                    continue
            jobs.append((name, path, there))
    jobs.sort(key=lambda j: -os.path.getsize(j[1]))
    count = dict.fromkeys('TCDN', 0)
    with multiprocessing.Pool() as pool, lzma.open(target, 'wt') as out:
        for name, lines in pool.imap_unordered(compare, jobs, 1):
            for line in lines:
                count[line[0]] = count.get(line[0], 0) + 1
            print(f'== {name}', *lines, sep='\n', file=out)
    print(f'{len(jobs)} native files differ: {count["T"]} functions with other texts, {count["C"]} with other numbers, '
          f'{count["D"]} with other code')


if __name__ == '__main__':
    if not 4 <= len(sys.argv) <= 5:
        sys.exit(__doc__)
    main(*sys.argv[1:])
