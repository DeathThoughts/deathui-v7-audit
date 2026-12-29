#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Group versions of each bank file before Zstd; preserve native CPIO records."""
from collections import namedtuple
import re
import stat
import sys


Record = namedtuple('Record', 'name mode start end payload size')


def parse_records(data):
    records = []
    by_name = {}
    cursor = 0
    while True:
        header = data[cursor:cursor + 110]
        if len(header) != 110 or header[:6] != b'070701':
            raise ValueError('expected a complete native newc header')
        if any(c not in b'0123456789abcdefABCDEF' for c in header[6:]):
            raise ValueError('invalid hexadecimal CPIO header')
        fields = [int(header[6 + i * 8:14 + i * 8], 16) for i in range(13)]
        mode, links, size, name_size = fields[1], fields[4], fields[6], fields[11]
        name_end = cursor + 110 + name_size
        if name_size < 1 or name_end > len(data):
            raise ValueError('invalid CPIO name size')
        encoded = data[cursor + 110:name_end]
        if encoded[-1:] != b'\0' or b'\0' in encoded[:-1]:
            raise ValueError('invalid CPIO name terminator')
        name = encoded[:-1].decode('utf-8')
        payload = (name_end + 3) & ~3
        end = (payload + size + 3) & ~3
        if end > len(data):
            raise ValueError('truncated CPIO payload')
        if name == 'TRAILER!!!':
            if size or any(data[end:]):
                raise ValueError('unexpected data after the CPIO trailer')
            trailer = cursor
            break
        if (not name or name.startswith('/') or
                (name != '.' and any(p in ('', '.', '..') for p in name.split('/')))):
            raise ValueError('unsafe CPIO path: ' + name)
        if name in by_name:
            raise ValueError('duplicate CPIO path: ' + name)
        kind = stat.S_IFMT(mode)
        if name == '.' and kind != stat.S_IFDIR:
            raise ValueError('root CPIO record must be a directory')
        if kind not in (stat.S_IFREG, stat.S_IFDIR, stat.S_IFLNK):
            raise ValueError('unsupported CPIO file type: ' + name)
        if kind == stat.S_IFREG and links != 1:
            raise ValueError('hardlinks cannot be reordered: ' + name)
        if kind == stat.S_IFDIR and size:
            raise ValueError('directory has CPIO payload: ' + name)
        record = Record(name, mode, cursor, end, payload, size)
        records.append(record)
        by_name[name] = record
        cursor = end
    # Moving directories first is valid only if every path has real parents.
    # In particular, never reorder an archive that traverses a symlink parent.
    for record in records:
        parent = record.name.rpartition('/')[0]
        while parent:
            if parent not in by_name or not stat.S_ISDIR(by_name[parent].mode):
                raise ValueError('missing/non-directory CPIO parent: ' + parent)
            parent = parent.rpartition('/')[0]
    return records, trailer


def bank_path(name):
    parts = name.split('/', 2)
    if len(parts) == 3 and parts[0] == 'a55x-module-sets':
        return parts[1], parts[2]
    return None


def profile_banks(table):
    selectors = {}
    for number, raw in enumerate(table.split(b'\n'), 1):
        if len(raw) > 510 or b'\0' in raw or b'\r' in raw.rstrip(b'\r'):
            raise ValueError('invalid profile line {}'.format(number))
        row = raw.rstrip(b'\r').decode('utf-8')
        if not row or row.startswith('#'):
            continue
        fields = row.split('\t')
        if len(fields) != 3 or not all(fields):
            raise ValueError('expected three fields in profiles.tsv line {}'.format(number))
        release, version, bank = fields
        if not re.fullmatch(r'[A-Za-z0-9_-][A-Za-z0-9_.-]{0,94}', bank) or '..' in bank:
            raise ValueError('invalid module bank on line {}: {}'.format(number, bank))
        if release == '*' and version != '*':
            raise ValueError('fallback must use * in both match fields')
        if (release, version) in selectors:
            raise ValueError('duplicate kernel selector on line {}'.format(number))
        selectors[release, version] = bank

    if ('*', '*') not in selectors:
        raise ValueError('missing fallback in profiles.tsv')
    # The runtime resolves overlaps between an exact match, a release-only
    # match, a base-release match, and the fallback by precedence.
    return set(selectors.values())


def require_file(paths, name):
    record = paths.get(name)
    if record is None or not stat.S_ISREG(record.mode) or not record.size:
        raise ValueError('missing or empty module bank file: ' + name)
    return record


def module_rows(data, record):
    for line in data[record.payload:record.payload + record.size].decode('utf-8').splitlines():
        if line and not line.startswith('#'):
            words = line.split()
            if words:
                yield words


def module_name(path):
    # libmodprobe indexes by basename, with no .ko suffix and with underscores.
    name = path.rsplit('/', 1)[-1]
    if name.endswith('.ko'):
        name = name[:-3]
    return name.replace('-', '_')


def validate_modules(data, paths, prefix):
    module_dir = prefix + 'lib/modules/'
    load = require_file(paths, module_dir + 'modules.load')
    dep = require_file(paths, module_dir + 'modules.dep')
    indexed = set()
    needed = {module_name(words[0]) for words in module_rows(data, load)}
    if not needed:
        raise ValueError('no modules listed in ' + load.name)

    for entry, *dependencies in module_rows(data, dep):
        if not entry.endswith(':'):
            raise ValueError('invalid entry in {}: {}'.format(dep.name, entry))
        module = entry[:-1]
        name = module_name(module)
        if len(name) < 2 or name in indexed:
            raise ValueError('invalid or duplicate module in {}: {}'.format(dep.name, module))
        indexed.add(name)
        for path in (module, *dependencies):
            # First-stage init sees the bank through the /lib/modules symlink.
            relative = path[len('/lib/modules/'):] if path.startswith('/lib/modules/') else path
            require_file(paths, module_dir + relative)
        needed.update(module_name(path) for path in dependencies)

    missing = needed - indexed
    if missing:
        raise ValueError('{} is missing entries for {}'.format(dep.name, ', '.join(sorted(missing))))


def validate_banks(data, records):
    paths = {record.name: record for record in records}
    table = paths.get('a55x-module-sets/profiles.tsv')
    if table is None or not stat.S_ISREG(table.mode):
        raise ValueError('missing a55x-module-sets/profiles.tsv')
    expected = profile_banks(data[table.payload:table.payload + table.size])
    packaged = {bank_path(r.name)[0] for r in records
                if not stat.S_ISDIR(r.mode) and bank_path(r.name)}
    if expected != packaged:
        raise ValueError('module banks do not match profiles.tsv (missing: {}; extra: {})'.format(
            ', '.join(sorted(expected - packaged)) or 'none',
            ', '.join(sorted(packaged - expected)) or 'none'))

    # Require the same files as the early module activator.
    required_files = (
        'lib/modules/sgpu.ko',
        'lib/firmware/sgpu/vangogh_lite_unified_evt0_e.bin',
        'lib/firmware/sgpu/vangogh_lite_unified_evt0_b.bin',
    )
    for bank in sorted(expected):
        prefix = 'a55x-module-sets/' + bank + '/'
        for name in required_files:
            require_file(paths, prefix + name)
        validate_modules(data, paths, prefix)
        tsp = prefix + 'vendor/firmware/tsp'
        if tsp not in paths or not stat.S_ISDIR(paths[tsp].mode):
            raise ValueError('missing touchscreen firmware directory: ' + tsp)
    return len(expected)


def order_key(record):
    if stat.S_ISDIR(record.mode):
        return 0, record.name.count('/'), record.name, ''
    bank = bank_path(record.name)
    if bank:
        profile, relative = bank
        return 1, 0, relative, profile
    return 2, 0, record.name, ''


def reorder(data, output):
    records, trailer = parse_records(data)
    count = validate_banks(data, records)
    if count == 1:
        output.write(data)
    else:
        view = memoryview(data)
        for record in sorted(records, key=order_key):
            output.write(view[record.start:record.end])
        # Preserve the native trailer and padding as well as every full record.
        output.write(view[trailer:])
    return count


def main():
    try:
        count = reorder(sys.stdin.buffer.read(), sys.stdout.buffer)
        sys.stdout.buffer.flush()
    except (OSError, ValueError) as error:
        print('a55x_order_module_ramdisk: ' + str(error), file=sys.stderr)
        return 1
    print('A55 native CPIO: grouped {} module banks'.format(count), file=sys.stderr)
    return 0


if __name__ == '__main__':
    sys.exit(main())
