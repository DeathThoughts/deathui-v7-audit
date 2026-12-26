#!/usr/bin/env python3
"""Read the resource table of an APK, and list what differs between two of them.

The page adds resources to Samsung's Settings app. Its code finds every resource by number, so the rebuilt table has
to give each old number the same name and the same values in every language, size and theme as before.
"""
import argparse
import struct
import zipfile


def strings(data, at):
    """One string pool: its texts, with the spans of the styled ones."""
    head, size, count, styles, flags, start, style_start = struct.unpack_from('<2xHIIIIII', data, at)
    offsets = struct.unpack_from(f'<{count}I', data, at + head)
    base, texts = at + start, []
    for offset in offsets:
        p = base + offset
        if flags & 0x100:
            p += 2 if data[p] & 0x80 else 1  # the length in UTF-16 units
            length = data[p]
            p += 1
            if length & 0x80:
                length = (length & 0x7f) << 8 | data[p]
                p += 1
            texts.append(data[p:p + length].decode('utf-8', 'surrogatepass'))
        else:
            length, = struct.unpack_from('<H', data, p)
            p += 2
            if length & 0x8000:
                length = (length & 0x7fff) << 16 | struct.unpack_from('<H', data, p)[0]
                p += 2
            texts.append(data[p:p + 2 * length].decode('utf-16-le', 'surrogatepass'))
    for i, offset in enumerate(struct.unpack_from(f'<{styles}I', data, at + head + 4 * count)):
        p, spans = at + style_start + offset, []
        while (name := struct.unpack_from('<I', data, p)[0]) != 0xffffffff:
            spans.append((texts[name], *struct.unpack_from('<II', data, p + 4)))
            p += 12
        if spans:
            texts[i] = (texts[i], tuple(spans))
    return texts, at + size


class Table:
    """entries: {number: {config: value}}, names: {number: 'type/name'}, flags: {number: what the entry depends on}"""

    def __init__(self, data):
        self.entries, self.names, self.flags = {}, {}, {}
        kind, head, size, packages = struct.unpack_from('<HHII', data)
        if kind != 2 or size != len(data):
            raise ValueError('not a resource table')
        self.pool, at = strings(data, head)
        self.packages = []
        while at < size:
            kind, head, length = struct.unpack_from('<HHI', data, at)
            if kind == 0x200:
                self.package(data, at, head, at + length)
            at += length
        if len(self.packages) != packages:
            raise ValueError('a package is missing')

    def package(self, data, at, head, end):
        number, = struct.unpack_from('<I', data, at + 8)
        self.packages.append((number, data[at + 12:at + 268].decode('utf-16-le').rstrip('\0')))
        type_strings, _, key_strings = struct.unpack_from('<III', data, at + 268)
        types, _ = strings(data, at + type_strings)
        keys, _ = strings(data, at + key_strings)
        p = at + head
        while p < end:
            kind, head, length = struct.unpack_from('<HHI', data, p)
            if kind == 0x202:
                kind_id, count = struct.unpack_from('<BxxxI', data, p + 8)
                for i, flags in enumerate(struct.unpack_from(f'<{count}I', data, p + head)):
                    self.flags[number << 24 | kind_id << 16 | i] = flags
            elif kind == 0x201:
                self.type(data, p, head, number, types, keys)
            p += length

    def type(self, data, at, head, package, types, keys):
        kind, flags, _, count, start = struct.unpack_from('<BBHII', data, at + 8)
        size, = struct.unpack_from('<I', data, at + 20)
        config = data[at + 24:at + 20 + size].rstrip(b'\0')
        if flags & 1:  # sparse: pairs of number and offset
            offsets = [(i, 4 * o) for i, o in struct.iter_unpack('<HH', data[at + head:at + head + 4 * count])]
        elif flags & 2:  # offsets of 16 bits
            offsets = [(i, 4 * o) for i, (o,) in enumerate(struct.iter_unpack('<H', data[at + head:at + head + 2 * count])) if o != 0xffff]
        else:
            offsets = [(i, o) for i, (o,) in enumerate(struct.iter_unpack('<I', data[at + head:at + head + 4 * count])) if o != 0xffffffff]
        for i, offset in offsets:
            p = at + start + offset
            size, flags, key = struct.unpack_from('<HHI', data, p)
            if flags & 8:  # compact: the first field is the name, and the value follows directly
                name, value = keys[size], self.value(flags >> 8, key)
            elif flags & 1:
                parent, items = struct.unpack_from('<II', data, p + 8)
                name = keys[key]
                value = ('bag', parent, tuple((attribute, self.value(kind_, raw)) for attribute, kind_, raw in
                                              (struct.unpack_from('<I2xxBI', data, p + size + 12 * n) for n in range(items))))
            else:
                name, value = keys[key], self.value(*struct.unpack_from('<BI', data, p + size + 3))
            number = package << 24 | kind << 16 | i
            if self.names.setdefault(number, f'{types[kind - 1]}/{name}') != f'{types[kind - 1]}/{name}':
                raise ValueError(f'{number:#x} has two names')
            self.entries.setdefault(number, {})[config] = value

    def value(self, kind, raw):
        return ('text', self.pool[raw]) if kind == 3 else (kind, raw)


def read(path):
    with zipfile.ZipFile(path) as apk:
        return Table(apk.read('resources.arsc'))


def compare(old, new):
    """What an old number lost or changed, and the numbers that are new."""
    changed = []
    for number, configs in old.entries.items():
        if new.names.get(number) != old.names[number]:
            changed.append((number, old.names[number], 'name', None, new.names.get(number)))
            continue
        other = new.entries[number]
        for config in configs.keys() | other.keys():
            if configs.get(config) != other.get(config):
                changed.append((number, old.names[number], config, configs.get(config), other.get(config)))
    return changed, sorted(new.entries.keys() - old.entries.keys())


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('old')
    parser.add_argument('new')
    args = parser.parse_args()
    old, new = read(args.old), read(args.new)
    changed, added = compare(old, new)
    print(f'{len(old.entries)} resources, {sum(map(len, old.entries.values()))} values; {len(changed)} values differ, {len(added)} resources are new')
    for row in changed[:60]:
        print(f'{row[0]:#x} {row[1]} {row[2]!r}\n    {str(row[3])[:200]}\n    {str(row[4])[:200]}')


if __name__ == '__main__':
    main()
