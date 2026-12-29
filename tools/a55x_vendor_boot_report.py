#!/usr/bin/env python3
"""Compare existing A55 vendor_boot images against model-specific stock images."""

import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import stat
import struct

from a55x_vendor_boot import VendorBoot, fragment_files, metadata, parse_image


MODELS = ('SM-A556B', 'SM-A556E')
TYPES = {0: 'none', 1: 'platform', 2: 'recovery', 3: 'dlkm'}
KERNELS = (
    ('Stock B', '6.1.93-android14-11', None),
    ('Stock E', '6.1.93-android14-11', None),
    ('Thanatos 1.2', '6.1.177-Thanatos', '#1 SMP PREEMPT Sun Dec  6 04:00:26 EET 2026'),
    ('LineageOS 6.1.177', '6.1.177-g8037df8b3a8c', None),
    ('Unknown', 'unrecognized', None),
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_properties(data):
    properties = {}
    for line in data.decode('utf-8', errors='replace').splitlines():
        key, separator, value = line.partition('=')
        if separator and key.strip() and not key.lstrip().startswith('#'):
            properties[key.strip()] = value.strip()
    return properties


def read_profiles(data):
    rows = []
    for line in data.decode('utf-8').splitlines():
        if not line or line.startswith('#'):
            continue
        fields = line.split('\t')
        if len(fields) != 3 or not all(fields) or (fields[0] == '*' and fields[1] != '*'):
            raise ValueError('invalid row in profiles.tsv')
        rows.append(dict(zip(('release', 'version', 'bank'), fields)))
    return rows


def select_bank(profiles, release, version):
    matches = {}
    base = re.split(r'[-+]', release, maxsplit=1)[0]
    for row in profiles:
        key, requested_version = row['release'], row['version']
        if key == '*':
            rank = 0
        elif requested_version != '*':
            if key != release or requested_version != version:
                continue
            rank = 3
        elif '+' in key or '-' in key:
            if key != release:
                continue
            rank = 2
        else:
            if key != base:
                continue
            rank = 1
        if rank in matches:
            raise ValueError('ambiguous matching rows in profiles.tsv')
        matches[rank] = row['bank']
    return matches[max(matches)] if matches else None


def module_info(data):
    """Read AArch64 ELF notes and Linux modversion records."""
    if len(data) < 64 or data[:7] != b'\x7fELF\x02\x01\x01' or data[18:20] != b'\xb7\x00':
        raise ValueError('expected a little-endian AArch64 ELF module')
    section_offset, = struct.unpack_from('<Q', data, 40)
    entry_size, count, names_index = struct.unpack_from('<HHH', data, 58)
    if entry_size != 64 or names_index >= count or section_offset + count * entry_size > len(data):
        raise ValueError('invalid ELF section table')
    sections = [struct.unpack_from('<IIQQQQIIQQ', data, section_offset + index * entry_size)
                for index in range(count)]

    def section_data(index):
        _, kind, _, _, offset, size, *_ = sections[index]
        if kind == 8 or offset + size > len(data):
            raise ValueError('invalid ELF section payload')
        return data[offset:offset + size]

    def name(strings, offset):
        end = strings.find(b'\0', offset)
        if end < 0:
            raise ValueError('invalid ELF string')
        return strings[offset:end].decode('ascii')

    names = section_data(names_index)
    build_id, imports, exports = None, {}, {}
    for index, section in enumerate(sections):
        section_name = name(names, section[0])
        if section_name == '.note.gnu.build-id':
            note = section_data(index)
            if len(note) < 16:
                raise ValueError('truncated GNU build ID note')
            namesz, descsz, note_type = struct.unpack_from('<III', note)
            if namesz != 4 or note_type != 3 or note[12:16] != b'GNU\0' or not 0 < descsz <= len(note) - 16:
                raise ValueError('invalid GNU build ID note')
            build_id = note[16:16 + descsz].hex()
        elif section_name == '__versions':
            versions = section_data(index)
            if len(versions) % 64:
                raise ValueError('invalid modversion section size')
            for crc, symbol in struct.iter_unpack('<Q56s', versions):
                imports[name(symbol, 0)] = crc
        elif section[1] == 2:
            symbols = section_data(index)
            strings_index = section[6]
            if strings_index >= count or len(symbols) % 24 or section[9] != 24:
                raise ValueError('invalid ELF symbol table')
            strings = section_data(strings_index)
            for name_offset, _, _, defined, value, _ in struct.iter_unpack('<IBBHQQ', symbols):
                symbol = name(strings, name_offset)
                if not symbol.startswith('__crc_'):
                    continue
                if defined == 0xfff1:
                    crc = value
                elif defined < count and name(names, sections[defined][0]).startswith('__kcrctab'):
                    payload = section_data(defined)
                    if value + 4 > len(payload):
                        raise ValueError('CRC symbol is outside its ELF section')
                    crc, = struct.unpack_from('<I', payload, value)
                else:
                    continue
                exports[symbol.removeprefix('__crc_')] = crc
    return build_id, imports, exports


def module_record(data):
    result = {'sha256': sha(data), 'build_id': None}
    try:
        build_id, imports, exports = module_info(data)
        result.update(build_id=build_id, import_count=len(imports), export_count=len(exports))
    except ValueError as exc:
        result['abi_error'] = str(exc)
        imports, exports = {}, {}
    return result, imports, exports


def file_changes(files, stock_files):
    return {
        'added': sorted(files.keys() - stock_files.keys()),
        'removed': sorted(stock_files.keys() - files.keys()),
        'changed': sorted(name for name in files.keys() & stock_files.keys()
                          if files[name] != stock_files[name]),
    }


def release_changes(files, published):
    """Compare fragments with the project's own published image, by type: the names differ between trees."""
    merged = {}
    for (kind, _), entries in published.items():
        merged.setdefault(kind, {}).update(entries)
    return [{'type': TYPES.get(kind, 'unknown'), 'name': name, **file_changes(entries, merged[kind])}
            for (kind, name), entries in files.items() if kind in merged]


# Default properties that only say when, where and by whom an image was built.
BUILD_STAMP = re.compile(r'\.date(\.|$)|\.(fingerprint|description|host|user|incremental)$|\.display\.id$|_id$')


def property_changes(properties, published):
    """The default properties that differ: the published value, then the one of this image."""
    return {key: [published.get(key), properties.get(key)] for key in sorted(properties.keys() | published.keys())
            if properties.get(key) != published.get(key) and not BUILD_STAMP.search(key)}


def identity(entry):
    # Linux ignores the permission bits of a link, and the archivers of these images write different ones.
    return stat.S_IFLNK if stat.S_ISLNK(entry.mode) else entry.mode, sha(entry.data)


def inspect_content(image):
    files = {}
    indexes = {}
    scripts = {}
    for fragment in image.fragments:
        key = (fragment.kind, fragment.name)
        entries = fragment_files(fragment)
        files[key] = {path: identity(entry) for path, entry in entries.items() if not stat.S_ISDIR(entry.mode)}
        for path, entry in entries.items():
            if stat.S_ISDIR(entry.mode):
                continue
            filename = path.rsplit('/', 1)[-1]
            if filename in ('prop.default', 'profiles.tsv', 'a55x_module_init', 'scsc_mx.ko', 'scsc_wlan.ko', 'sgpu.ko'):
                indexes[(key, path)] = entry.data
            # The H-Death and AERA trees ship system/bin/decrypt, whose only command runs nuker.sh.
            calls_nuker = stat.S_ISREG(entry.mode) and b'nuker.sh' in entry.data
            if filename in ('openrecoveryscript', 'nuker.sh') or calls_nuker:
                scripts[(key, path)] = (files[key][path][1], calls_nuker)
    return files, indexes, scripts


def recovery_properties(index):
    properties = {}
    for (fragment, path), blob in index.items():
        if fragment[0] == 2 and path.endswith('prop.default'):
            properties.update(read_properties(blob))
    return properties


def identify_recovery(properties, is_stock):
    if is_stock:
        return 'stock'
    marker = ' '.join(properties.get(key, '') for key in (
        'ro.build.flavor', 'ro.build.display.id', 'ro.product.system.name',
        'ro.twrp.version', 'ro.modversion', 'ro.build.version.incremental',
    )).lower()
    if 'ro.build.aera_codebase' in properties or 'aera_' in marker:
        return 'AERA'
    if 'ro.build.fox_codebase' in properties or 'fox_' in marker:
        return 'OrangeFox'
    if 'h-death' in marker or 'hdeath' in marker:
        return 'H-Death'
    if 'twrp' in marker:
        return 'TWRP'
    return 'unknown'


def shadowed_files(files):
    shadows = []
    for (kind, name), records in files.items():
        if kind != 2:
            continue
        for (base_kind, base_name), base in files.items():
            if base_kind not in (1, 3):
                continue
            for path in sorted(records.keys() & base.keys()):
                shadows.append({'path': path, 'recovery_fragment': name, 'base_fragment': base_name,
                                'base_type': TYPES[base_kind], 'same': records[path] == base[path],
                                'firmware_or_module': any(part in f'/{path}' for part in
                                                          ('/lib/firmware/', '/lib/modules/'))})
    return shadows


def bank_inventory(index):
    banks, exports, wlan = {}, {}, {}
    for (fragment, path), data in index.items():
        basename = path.rsplit('/', 1)[-1]
        if basename not in ('scsc_mx.ko', 'scsc_wlan.ko', 'sgpu.ko') or fragment[0] == 2:
            continue
        parts = path.split('/')
        bank = parts[1] if parts[0] == 'a55x-module-sets' else 'embedded'
        record, imports, provided = module_record(data)
        record.update(path=path, fragment=fragment[1])
        banks.setdefault(bank, {})[basename] = record
        if basename == 'scsc_mx.ko':
            exports[bank] = provided
        elif basename == 'scsc_wlan.ko':
            wlan[bank] = imports
    return banks, exports, wlan


def wifi_pair(imports, provider, stock_provider):
    if not imports or not stock_provider:
        return {'status': 'unavailable'}
    required = imports.keys() & stock_provider.keys()
    if not required:
        return {'status': 'unavailable'}
    missing = sorted(required - provider.keys())
    mismatch = {name: {'expected': f'{imports[name]:#010x}', 'provided': f'{provider[name]:#010x}'}
                for name in sorted(required & provider.keys()) if imports[name] != provider[name]}
    return {'status': 'mismatch' if missing or mismatch else 'match',
            'checked': len(required), 'missing': missing, 'mismatched': mismatch}


def kernel_support(kernel, release, bank):
    # No profile row matches: the selector stops the boot (the R12.0_8 smoke test shows it).
    if bank is None:
        return 'unsupported'
    # The LineageOS kernel needs the modules built for it. An image without a selector carries the
    # stock set only, whichever recovery it is: the H-Death CI build reads as TWRP by its
    # properties, so the recovery name cannot decide this.
    if kernel.startswith('LineageOS') and bank != release:
        return 'unsupported'
    return 'unverified'


def kernel_matrix(profiles, exports, stock_imports, stock_exports):
    result = []
    for kernel, release, version in KERNELS:
        bank = select_bank(profiles, release, version) if profiles is not None else 'embedded'
        provider = exports.get(bank, {})
        comparison = wifi_pair(stock_imports, provider, stock_exports) if provider else {'status': 'unavailable'}
        result.append({'kernel': kernel, 'evaluated_release': release, 'bank': bank,
                       'kernel_support': kernel_support(kernel, release, bank), 'wifi_pair': comparison})
    return result


@dataclass
class Snapshot:
    image: VendorBoot
    report: dict
    properties: dict
    files: dict
    exports: dict
    wlan: dict


def snapshot(path, label, model, is_stock=False):
    raw = path.read_bytes()
    image = parse_image(raw)
    files, index, scripts = inspect_content(image)
    properties = recovery_properties(index)
    profiles = None
    selectors = []
    for (_, filename), data in index.items():
        if filename == 'a55x-module-sets/profiles.tsv':
            profiles = read_profiles(data)
        if filename.rsplit('/', 1)[-1] == 'a55x_module_init':
            selectors.append({'path': filename, 'sha256': sha(data)})
    banks, exports, wlan = bank_inventory(index)
    report = {
        'label': label, 'model': model, 'bytes': len(raw), 'sha256': sha(raw),
        'is_stock': is_stock, 'image': metadata(image), 'board': image.board,
        'header_sha256': sha(image.header), 'dtb_sha256': sha(image.dtb),
        'bootconfig_sha256': sha(image.bootconfig), 'cmdline': image.cmdline,
        'recovery': identify_recovery(properties, is_stock),
        'version_properties': {key: value for key, value in sorted(properties.items()) if key in (
            'ro.twrp.version', 'ro.modversion', 'ro.build.fox_codebase', 'ro.build.aera_codebase',
            'ro.build.version.release', 'ro.build.version.incremental', 'ro.build.display.id',
        )},
        'ro_product_model': properties.get('ro.product.model'),
        'namespaced_models': {key: value for key, value in sorted(properties.items())
                              if key.startswith('ro.product.') and key.endswith('.model')
                              and key != 'ro.product.model'},
        'shadowed_files': shadowed_files(files),
        'scripts': [{'fragment': frag[1], 'path': filename, 'sha256': digest, 'calls_nuker': calls_nuker}
                    for (frag, filename), (digest, calls_nuker) in scripts.items()],
        'selectors': selectors, 'profiles': profiles, 'banks': banks,
    }
    return Snapshot(image, report, properties, files, exports, wlan)


def compare(candidate, stock, stock_wlan):
    report = candidate.report
    image = candidate.image
    report['same_as_stock'] = {
        attribute: getattr(image, attribute) == getattr(stock.image, attribute)
        for attribute in ('header', 'board', 'dtb', 'bootconfig', 'cmdline')
    } if stock else None
    reference = {(f.kind, f.name): f.data for f in stock.image.fragments} if stock else {}
    fragments = []
    for fragment in image.fragments:
        key = (fragment.kind, fragment.name)
        baseline = reference.get(key)
        fragments.append({
            'kind': fragment.kind, 'type': TYPES.get(fragment.kind, 'unknown'),
            'name': fragment.name, 'bytes': len(fragment.data), 'sha256': sha(fragment.data),
            'stock_comparison': ('same' if fragment.data == baseline else 'different')
            if baseline is not None else ('missing in stock' if stock else 'unavailable'),
            'file_changes': file_changes(candidate.files[key], stock.files[key]) if baseline is not None else None,
        })
    report['fragments'] = fragments
    firmware = {}
    for files in candidate.files.values():
        for path, (_, digest) in files.items():
            if not re.search(r'/vangogh_lite_unified_evt0(?:_[be])?\.bin$', path):
                continue
            parts = path.split('/')
            bank = parts[1] if parts[0] == 'a55x-module-sets' else 'embedded'
            firmware.setdefault(bank, {})[path] = digest
    report['sgpu_firmware'] = firmware
    report['missing_stock_fragments'] = [{'kind': kind, 'name': name}
                                         for kind, name in sorted(reference.keys() - candidate.files.keys())]
    stock_exports = stock.exports.get('embedded', {}) if stock else {}
    stock_imports = stock_wlan or (stock.wlan.get('embedded', {}) if stock else {})
    report['kernel_matrix'] = kernel_matrix(report['profiles'], candidate.exports, stock_imports, stock_exports)
    return report


def markdown_value(value):
    if value is None:
        return '—'
    return str(value).replace('\n', ' ').replace('|', r'\|').replace('`', '′')


def markdown_row(*cells):
    return '| ' + ' | '.join(markdown_value(cell) for cell in cells) + ' |'


def release_markdown(rows):
    if not rows:
        return []
    lines = ['', '## Compared with the published image of the same project', '',
             'A missing file is in the published image and not in this one; an added file is only in this '
             'one. Every rebuilt program counts as changed, so `report.json` names those.', '',
             '| Image | Model | Published image | Fragment | Missing | Added | Changed |',
             '| --- | --- | --- | --- | ---: | ---: | ---: |']
    details = []
    for row in rows:
        release = row['release']
        if release['fragments'] is None:
            lines.append(markdown_row(row['label'], row['model'], f"{release['label']} (unavailable)", *'————'))
            continue
        for fragment in release['fragments']:
            lines.append(markdown_row(row['label'], row['model'], release['label'], fragment['type'],
                                      *(len(fragment[key]) for key in ('removed', 'added', 'changed'))))
            for key, title in (('removed', 'Missing from'), ('added', 'Added to')):
                paths = fragment[key]
                if not paths:
                    continue
                details.extend(['', f"{title} {markdown_value(row['label'])} ({row['model']}), {fragment['type']}", ''])
                details.extend(f'- `{markdown_value(path)}`' for path in paths[:60])
                if len(paths) > 60:
                    details.append(f'- {len(paths) - 60} more in `report.json`')
        name = f"{markdown_value(row['label'])} ({row['model']})"
        if not release['properties']:
            details.extend(['', f"The default properties of {name} are those of {release['label']}, but for build dates, "
                                'hosts and fingerprints.'])
            continue
        details.extend(['', f'Default properties of {name}, other than build dates, hosts and fingerprints', '',
                        markdown_row('Property', release['label'], row['label']), '| --- | --- | --- |'])
        details.extend(markdown_row(key, *values) for key, values in release['properties'].items())
    return lines + details


def markdown(document):
    lines = [
        '# A55 vendor_boot comparison', '',
        'Offline inspection of existing images. The module CRC comparison covers the dependency from '
        '`scsc_wlan.ko` to `scsc_mx.ko`. Boot, decryption, full kernel ABI compatibility and Wi-Fi operation '
        'require separate verification on a device.', '',
        '| Reference | Model used for comparison | Recovery | Bytes | Board | DTB matches stock |',
        '| --- | --- | --- | ---: | --- | --- |',
    ]
    for row in document['images']:
        same = row['same_as_stock']
        dtb_match = ('yes' if same['dtb'] else 'no') if same else None
        lines.append(markdown_row(row['label'], row['model'], row['recovery'], row['bytes'],
                                  row['board'] or '(empty)', dtb_match))

    lines.extend(['', '## Module selector and WLAN ABI', '',
                  'The Wi-Fi column describes the CRC check against the stock WLAN module for the model '
                  'under comparison. A mismatch predicts a load failure with that WLAN module. A match '
                  'establishes compatibility for this dependency only. Kernel support reads unsupported '
                  'where no profile row matches, so the selector stops the boot, or where a LineageOS '
                  'kernel would get modules built for another kernel; an image without a selector carries '
                  'the stock set only. Unverified means nothing here rules the kernel out; none was booted '
                  'on a phone.', '',
                  '| Reference | Model | Kernel | Bank selected | Wi-Fi (`scsc_wlan` pair) | Kernel support |',
                  '| --- | --- | --- | --- | --- | --- |'])
    mismatches = set()
    for row in document['images']:
        for kernel in row['kernel_matrix']:
            pair = kernel['wifi_pair']
            verdict = pair['status']
            if 'checked' in pair:
                total = pair['checked']
                matched = total - len(pair['missing']) - len(pair['mismatched'])
                verdict = f'{verdict} ({matched}/{total})'
                mismatches.update((symbol, crc['expected'], crc['provided'])
                                  for symbol, crc in pair['mismatched'].items())
            lines.append(markdown_row(row['label'], row['model'], kernel['kernel'], kernel['bank'] or 'no matching row',
                                      verdict, kernel['kernel_support']))
    if mismatches:
        lines.extend(['', '| Symbol with an ABI mismatch | Stock WLAN import CRC | Selected module export CRC |',
                      '| --- | --- | --- |'])
        lines.extend(markdown_row(*entry) for entry in sorted(mismatches))
    lines.extend(release_markdown([row for row in document['images'] if row.get('release')]))

    for row in document['images']:
        model = markdown_value(row['model'])
        name = markdown_value(row['label'])
        lines.extend(['', f'## {name} ({model})', '',
                      f"- Image SHA-256 `{row['sha256']}`",
                      f"- Header SHA-256 `{row['header_sha256']}`",
                      f"- DTB SHA-256 `{row['dtb_sha256']}`",
                      f"- Bootconfig SHA-256 `{row['bootconfig_sha256']}`"])
        same = row['same_as_stock']
        if same:
            matches = ', '.join(key for key, value in same.items() if value) or '(none)'
            lines.append(f'- Byte-identical stock metadata fields {matches}')
        if row['image'].get('avb'):
            for descriptor in row['image']['avb']['hash_descriptors']:
                checked = descriptor['digest_matches']
                status = ('matches' if checked else 'differs') if checked is not None else 'unavailable'
                lines.append(f"- AVB digest for `{markdown_value(descriptor['partition'])}` {status}")
        if row['image'].get('signer_version'):
            lines.append(f"- Samsung trailer `{row['image']['signer_version']}`")
        if row['ro_product_model']:
            lines.append(f"- `ro.product.model` `{markdown_value(row['ro_product_model'])}`")
        else:
            lines.append('- `ro.product.model` absent from the recovery properties')
        for key, value in {**row['namespaced_models'], **row['version_properties']}.items():
            lines.append(f'- `{key}` `{markdown_value(value)}`')
        for script in row['scripts']:
            calls = ' (runs `nuker.sh`)' if script['calls_nuker'] else ''
            lines.append(f"- Present `{markdown_value(script['path'])}`{calls}")
        if not row['scripts']:
            lines.append('- No `nuker.sh`, `openrecoveryscript` or file that runs `nuker.sh` was present '
                         'in the inspected fragments')
        for selector in row['selectors']:
            lines.append(f"- Module selector `{markdown_value(selector['path'])}` SHA-256 `{selector['sha256']}`")
        if row['profiles'] is not None:
            lines.append('')
            lines.append('```text')
            for profile in row['profiles']:
                lines.append('\t'.join(markdown_value(profile[key]) for key in ('release', 'version', 'bank')))
            lines.append('```')
        lines.extend(['', '| Fragment | Compressed bytes | Compared with model stock |', '| --- | ---: | --- |'])
        for fragment in row['fragments']:
            fragment_label = fragment['type']
            if fragment['name'] and fragment['name'] != fragment['type']:
                fragment_label += f" ({fragment['name']})"
            lines.append(markdown_row(fragment_label, fragment['bytes'], fragment['stock_comparison']))
        if row['missing_stock_fragments']:
            lines.append('')
            for fragment in row['missing_stock_fragments']:
                missing = fragment['name'] or TYPES.get(fragment['kind'], 'unknown')
                lines.append(f'- Stock fragment `{markdown_value(missing)}` is absent from this image')
        for fragment in row['fragments']:
            changes = fragment['file_changes']
            if not changes or not any(changes.values()):
                continue
            counts = ', '.join(f'{len(paths)} {action}' for action, paths in changes.items())
            lines.extend(['', f"File differences for {fragment['type']} ({counts})"])
            paths = [(action, path) for action, paths in changes.items() for path in paths]
            if len(paths) <= 12:
                lines.append('')
                lines.extend(f'- {action.capitalize()} `{markdown_value(path)}`' for action, path in paths)
            else:
                lines.append('See the file inventory in `report.json`.')
        if row['shadowed_files']:
            all_paths = row['shadowed_files']
            priority = [item for item in all_paths if item['firmware_or_module']]
            lines.extend(['', f'Recovery shares {len(all_paths)} file paths with platform or dlkm, '
                              f'including {len(priority)} firmware or module paths.'])
            if priority:
                lines.append('')
                lines.extend(f"- `{markdown_value(item['path'])}`" for item in priority)
        for bank, modules in sorted(row['banks'].items()):
            lines.extend(['', f'Build IDs for `{markdown_value(bank)}`', ''])
            lines.extend(f"- `{module}` `{record['build_id'] or 'unavailable'}`" for module, record in sorted(modules.items()))
        for bank, firmwares in sorted(row['sgpu_firmware'].items()):
            lines.extend(['', f'SGPU firmware in `{markdown_value(bank)}`', ''])
            for path, digest in sorted(firmwares.items()):
                matches = [model for model, hashes in document['stock_sgpu_firmware'].items() if digest in hashes]
                stock_match = f" (matches stock {', '.join(matches)})" if matches else ''
                lines.append(f'- `{markdown_value(path)}` SHA-256 `{digest}`{stock_match}')

    return '\n'.join(lines) + '\n'


def run_report(stocks, images, stock_wlan_paths, releases=None):
    stock = {model: snapshot(path, 'Stock', model, is_stock=True) for model, path in stocks.items()}
    wlans = {model: module_record(path.read_bytes()) for model, path in stock_wlan_paths.items()}
    rows = [compare(item, item, wlans.get(model, (None, None, None))[1]) for model, item in stock.items()]
    contents = {}
    for label, model, path in images:
        try:
            candidate = snapshot(path, label, model)
            rows.append(compare(candidate, stock.get(model), wlans.get(model, (None, None, None))[1]))
        except (ValueError, OSError) as exc:
            raise ValueError(f'{label} ({model}): {exc}') from exc
        contents[label, model] = candidate.files, candidate.properties
    for row in rows:
        release = (releases or {}).get(row['label'])
        if release:
            files, properties = contents[row['label'], row['model']]
            published = contents.get((release, row['model']))
            row['release'] = {'label': release,
                              'fragments': release_changes(files, published[0]) if published else None,
                              'properties': property_changes(properties, published[1]) if published else None}
    stock_firmware = {}
    for model, item in stock.items():
        stock_firmware[model] = sorted(set(item.report['sgpu_firmware'].get('embedded', {}).values()))
    return {'schema': 1, 'status': 'OFFLINE_INSPECTION', 'images': rows, 'stock_sgpu_firmware': stock_firmware,
            'stock_scsc_wlan': {model: record for model, (record, _, _) in wlans.items()}}


def image_argument(argument):
    key, separator, filename = argument.partition('=')
    if not separator or not filename or not key:
        raise argparse.ArgumentTypeError('expected MODEL=FILE or LABEL:MODEL=FILE')
    return key, Path(filename)


def release_argument(argument):
    label, _, release = argument.partition('=')
    if not label or not release:
        raise argparse.ArgumentTypeError('expected LABEL=PUBLISHED_LABEL')
    return label, release


def model_arguments(parser, arguments):
    paths = {}
    for model, path in arguments:
        if model not in MODELS or model in paths:
            parser.error(f'invalid or repeated model {model!r}')
        paths[model] = path
    return paths


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stock', action='append', default=[], type=image_argument, metavar='MODEL=FILE')
    parser.add_argument('--image', action='append', default=[], type=image_argument, metavar='LABEL:MODEL=FILE')
    parser.add_argument('--stock-wlan', action='append', default=[], type=image_argument, metavar='MODEL=FILE')
    parser.add_argument('--release', action='append', default=[], type=release_argument, metavar='LABEL=PUBLISHED_LABEL',
                        help="list what an --image lacks or adds against its project's published --image")
    parser.add_argument('--output', type=Path, required=True, metavar='DIR')
    args = parser.parse_args()
    stocks = model_arguments(parser, args.stock)
    wlans = model_arguments(parser, args.stock_wlan)
    images = []
    for key, path in args.image:
        label, _, model = key.rpartition(':')
        if not label or model not in MODELS:
            parser.error(f'expected LABEL:MODEL for {key!r}')
        images.append((label, model, path))
    if not stocks and not images:
        parser.error('provide at least one --stock or --image')
    try:
        result = run_report(stocks, images, wlans, dict(args.release))
        output = markdown(result)
        args.output.mkdir(parents=True, exist_ok=True)
        (args.output / 'report.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
        (args.output / 'report.md').write_text(output, encoding='utf-8')
    except (ValueError, OSError) as exc:
        parser.exit(1, f'{parser.prog}: {exc}\n')


if __name__ == '__main__':
    main()
