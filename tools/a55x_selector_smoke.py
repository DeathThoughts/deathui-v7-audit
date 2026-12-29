#!/usr/bin/env python3
"""Run the module selector of A55 vendor_boot images under qemu-user.

OrangeFox's a55x tree starts every boot, normal and recovery, with a55x_module_init
(bootconfig kernel.rdinit). It links one module bank chosen by the kernel release and
stops the boot when no profile row matches, so a wrong table leaves the phone unable to
start anything. This runs the selector binary that is in each image, not a model of it:
the ramdisk fragments the bootloader would load are unpacked into a directory, /init is
replaced by a static stub, and the selector runs as PID 1 of a new PID namespace inside a
chroot, with qemu-aarch64 reporting each test kernel's release.

The selector writes its messages through its own /dev/kmsg node, so they land in the
kernel log of the machine running this; they are copied into the result when dmesg can
be read. Needs root (unshare and chroot), qemu-aarch64-static and a C compiler with a
static libc.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile

# python3 -I leaves the script's own directory off sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from a55x_vendor_boot import fragment_files, parse_image  # noqa: E402


CASES = (
    ('stock', '6.1.93-android14-11'),
    ('thanatos', '6.1.177-Thanatos'),
    ('lineageos', '6.1.177-g8037df8b3a8c'),
    ('unknown', '6.6.50-unknown'),
)
# Normal boots get the platform and DLKM fragments; recovery boots also get the recovery
# fragment. Type 0 (none) is loaded in both, as nothing marks it recovery-only.
COMPOSITIONS = (('normal', (0, 1, 3)), ('recovery', (0, 1, 2, 3)))
LINKS = (
    ('lib/modules', '../a55x-module-sets/{}/lib/modules'),
    ('lib/firmware', '../a55x-module-sets/{}/lib/firmware'),
    ('vendor/firmware/tsp', '../../a55x-module-sets/{}/vendor/firmware/tsp'),
)
STUB_SOURCE = '#include <unistd.h>\nint main(void) { _exit(42); }\n'
STUB_EXIT = 42
QEMU_NAME = '.a55x-smoke-qemu'
EM_AARCH64 = 183


def sha(data):
    return hashlib.sha256(data).hexdigest()


def rdinit_path(image):
    """Return the rdinit the image's bootconfig or vendor cmdline sets, if any."""
    found = set()
    for line in image.bootconfig.decode('utf-8', errors='replace').splitlines():
        key, separator, value = line.partition('=')
        if separator and key.strip() == 'kernel.rdinit':
            found.add(value.strip().strip('"'))
    for token in image.cmdline.split():
        if token.startswith('rdinit='):
            found.add(token[len('rdinit='):])
    if len(found) > 1:
        raise ValueError(f'conflicting rdinit values: {sorted(found)}')
    return found.pop() if found else None


def is_aarch64_elf(data):
    return (len(data) > 20 and data[:4] == b'\x7fELF' and data[4] == 2 and data[5] == 1
            and int.from_bytes(data[18:20], 'little') == EM_AARCH64)


def ordered_entries(image, kinds):
    """Yield (path, entry) of the selected fragments in table order, later ones overriding."""
    for fragment in image.fragments:
        if fragment.kind in kinds:
            yield from fragment_files(fragment).items()


def unpack(entries, root):
    """Write CPIO entries below root without following a link that the archive made.

    The archive comes from the image under test, and this runs as root: a parent that is a
    symlink could otherwise send a later entry anywhere on the machine.
    """
    merged, skipped = {}, []
    for name, entry in entries:
        kind = stat.S_IFMT(entry.mode)
        mode = stat.S_IMODE(entry.mode)
        if name == '.':
            if kind != stat.S_IFDIR:
                raise ValueError('the archive root entry is not a directory')
            os.chmod(root, mode)
            continue
        parts = name.split('/')
        parent = root
        for part in parts[:-1]:
            parent = parent / part
            if parent.is_symlink():
                raise ValueError(f'{name}: a parent directory is a symlink in the archive')
            if not parent.exists():
                parent.mkdir(0o755)
            elif not parent.is_dir():
                raise ValueError(f'{name}: a parent path is not a directory')
        target = root / name
        if kind not in (stat.S_IFDIR, stat.S_IFREG, stat.S_IFLNK):
            skipped.append(name)
            continue
        if os.path.lexists(target):
            if stat.S_ISDIR(os.lstat(target).st_mode):
                if kind == stat.S_IFDIR:
                    os.chmod(target, mode)
                    merged[name] = entry
                    continue
                os.rmdir(target)
            else:
                os.unlink(target)
        if kind == stat.S_IFDIR:
            os.mkdir(target, 0o700)
            os.chmod(target, mode)
        elif kind == stat.S_IFREG:
            descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(descriptor, 'wb') as output:
                output.write(entry.data)
            os.chmod(target, mode)
        else:
            os.symlink(os.fsdecode(entry.data), target)
        merged[name] = entry
    return merged, skipped


def place(root, name, data):
    """Put an executable at root/name in place of whatever the image has there."""
    target = root / name
    if os.path.lexists(target):
        if stat.S_ISDIR(os.lstat(target).st_mode):
            raise ValueError(f'/{name} is a directory in the image')
        target.unlink()
    descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o755)
    with os.fdopen(descriptor, 'wb') as output:
        output.write(data)


def build_stub(directory, compiler):
    source = directory / 'stub.c'
    source.write_text(STUB_SOURCE, encoding='ascii')
    output = directory / 'stub'
    subprocess.run([compiler, '-static', '-O2', '-o', str(output), str(source)],
                   check=True, timeout=120)
    return output.read_bytes()


def kernel_lines():
    try:
        result = subprocess.run(['dmesg'], capture_output=True, text=True, errors='replace',
                                timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode:
        return None
    return [line.split('a55x_module_init: ', 1)[1] for line in result.stdout.splitlines()
            if 'a55x_module_init: ' in line]


def new_lines(before, after):
    if before is None or after is None:
        return None
    if after[:len(before)] == before:
        return after[len(before):]
    return after[-4:]


def regular_file(merged, name):
    entry = merged.get(name)
    if entry is not None and stat.S_ISREG(entry.mode):
        return sha(entry.data)
    return None


def run_case(base, merged, rdinit, qemu, stub, release, timeout):
    """Run the selector once on a fresh copy of the unpacked ramdisk."""
    with tempfile.TemporaryDirectory(prefix='a55x-smoke-') as work:
        root = Path(work) / 'root'
        shutil.copytree(base, root, symlinks=True)
        place(root, 'init', stub)
        place(root, QEMU_NAME, qemu)
        command = ['unshare', '--pid', '--fork', '--kill-child',
                   'chroot', str(root), '/' + QEMU_NAME, '-r', release, rdinit]
        before = kernel_lines()
        try:
            result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True,
                                    timeout=timeout, env={'PATH': '/usr/sbin:/usr/bin:/sbin:/bin'})
            code = result.returncode
            stderr = result.stderr.decode('utf-8', errors='replace').strip()
        except subprocess.TimeoutExpired:
            code, stderr = None, ''
        record = {'exit': code, 'kernel_log': new_lines(before, kernel_lines())}
        if stderr:
            record['stderr'] = stderr[-2000:]
        profile_file = root / 'a55x-module-profile'
        profile = None
        if profile_file.is_file() and not profile_file.is_symlink():
            for line in profile_file.read_text(encoding='utf-8', errors='replace').splitlines():
                if line.startswith('profile='):
                    profile = line[len('profile='):]
        if code is None:
            # The selector pauses forever when it refuses to boot.
            record['outcome'] = 'stopped' if profile is None else 'error'
            if profile is not None:
                record['detail'] = f'timed out after recording profile {profile}'
            return record
        if code != STUB_EXIT:
            record['outcome'] = 'error'
            record['detail'] = 'selector refused to run as PID 1' if code == 2 else f'exit {code}'
            return record
        if profile is None:
            return {**record, 'outcome': 'error', 'detail': '/init ran without /a55x-module-profile'}
        links = {}
        for link, target in LINKS:
            path = root / link
            links[link] = os.readlink(path) if path.is_symlink() else None
            if links[link] != target.format(profile):
                return {**record, 'outcome': 'error', 'links': links,
                        'detail': f'{link} does not point at the {profile} bank'}
        bank = f'a55x-module-sets/{profile}'
        record.update(outcome=profile, links=links,
                      scsc_mx=regular_file(merged, f'{bank}/lib/modules/scsc_mx.ko'),
                      sgpu=regular_file(merged, f'{bank}/lib/modules/sgpu.ko'))
        return record


def smoke(label, path, cases, expectations, qemu, stub, timeout):
    data = path.read_bytes()
    image = parse_image(data)
    rdinit = rdinit_path(image)
    document = {'label': label, 'file': path.name, 'sha256': sha(data), 'rdinit': rdinit, 'runs': []}
    if rdinit is None:
        document['selector'] = None
        return document
    if not rdinit.startswith('/') or any(part in ('', '.', '..') for part in rdinit[1:].split('/')):
        raise ValueError(f'{label}: unsafe rdinit path {rdinit!r}')
    with tempfile.TemporaryDirectory(prefix='a55x-smoke-base-') as work:
        for composition, kinds in COMPOSITIONS:
            base = Path(work) / composition
            base.mkdir()
            merged, skipped = unpack(ordered_entries(image, kinds), base)
            selector = merged.get(rdinit[1:])
            if selector is None or not stat.S_ISREG(selector.mode):
                raise ValueError(f'{label}: {rdinit} is not a regular file in the {composition} ramdisk')
            if not is_aarch64_elf(selector.data):
                raise ValueError(f'{label}: {rdinit} is not an aarch64 ELF')
            document.setdefault('selector', sha(selector.data))
            if sha(selector.data) != document['selector']:
                raise ValueError(f'{label}: the recovery fragment replaces the selector')
            if skipped:
                document.setdefault('skipped_entries', {})[composition] = skipped
            for case, release in cases:
                record = run_case(base, merged, rdinit, qemu, stub, release, timeout)
                record.update(composition=composition, case=case, release=release)
                expected = expectations.get((label, case))
                if expected is not None:
                    record['expected'] = expected
                    record['ok'] = record['outcome'] == expected
                document['runs'].append(record)
    return document


def short(value):
    return value[:12] if value else '-'


def markdown(documents):
    lines = ['# A55x module selector smoke test', '',
             'Each image\'s own a55x_module_init ran under qemu-aarch64 as PID 1 in a chroot, '
             'with /init replaced by a stub. "stopped" means the selector refused to boot.', '']
    for document in documents:
        lines += [f'## {document["label"]}', '',
                  f'- File: `{document["file"]}` (`{short(document["sha256"])}`)',
                  f'- rdinit: `{document["rdinit"] or "none"}`']
        if document['rdinit'] is None:
            lines += ['- No selector: the first stage is the image\'s own /init.', '']
            continue
        lines += [f'- Selector: `{short(document["selector"])}`', '',
                  '| Kernel | Release | Normal boot | Recovery boot | scsc_mx | Expected |',
                  '| --- | --- | --- | --- | --- | --- |']
        runs = {(run['composition'], run['case']): run for run in document['runs']}
        for case in dict.fromkeys(run['case'] for run in document['runs']):
            normal, recovery = runs[('normal', case)], runs[('recovery', case)]
            cells = []
            for run in (normal, recovery):
                text = run['outcome']
                if run.get('detail'):
                    text += f' ({run["detail"]})'
                if run.get('ok') is False:
                    text = f'**{text}**'
                cells.append(text)
            expected = normal.get('expected', '-')
            lines.append(f'| {case} | `{normal["release"]}` | {cells[0]} | {cells[1]} | '
                         f'`{short(normal.get("scsc_mx"))}` | {expected} |')
        lines.append('')
    return '\n'.join(lines)


def labelled(argument):
    label, separator, value = argument.partition('=')
    if not separator or not label or not value:
        raise argparse.ArgumentTypeError('expected LABEL=VALUE')
    return label, value


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--image', action='append', required=True, type=labelled, metavar='LABEL=FILE')
    parser.add_argument('--expect', action='append', default=[], type=labelled,
                        metavar='LABEL:CASE=OUTCOME',
                        help='bank directory, or "stopped"; cases: ' + ', '.join(c for c, _ in CASES))
    parser.add_argument('--release', action='append', default=[], type=labelled, metavar='CASE=RELEASE')
    parser.add_argument('--qemu', default=shutil.which('qemu-aarch64-static'))
    parser.add_argument('--cc', default='cc')
    parser.add_argument('--timeout', type=float, default=10)
    parser.add_argument('--output', type=Path, required=True, metavar='DIR')
    args = parser.parse_args()

    if os.geteuid():
        parser.error('needs root for unshare and chroot')
    if not args.qemu or not Path(args.qemu).is_file():
        parser.error('qemu-aarch64-static not found')
    for tool in ('unshare', 'chroot'):
        if not shutil.which(tool):
            parser.error(f'{tool} not found')
    cases = dict(CASES)
    for case, release in args.release:
        if case not in cases:
            parser.error(f'unknown case {case}')
        cases[case] = release
    labels = [label for label, _ in args.image]
    if len(set(labels)) != len(labels):
        parser.error('image labels must be unique')
    expectations = {}
    for key, outcome in args.expect:
        label, separator, case = key.partition(':')
        if not separator or label not in labels or case not in cases:
            parser.error(f'bad expectation {key}')
        expectations[(label, case)] = outcome

    with tempfile.TemporaryDirectory(prefix='a55x-smoke-stub-') as work:
        stub = build_stub(Path(work), args.cc)
    qemu = Path(args.qemu).read_bytes()
    documents = [smoke(label, Path(file), tuple(cases.items()), expectations, qemu, stub, args.timeout)
                 for label, file in args.image]
    for (label, case) in expectations:
        document = next(d for d in documents if d['label'] == label)
        if document['rdinit'] is None:
            print(f'{label}: expectation for {case}, but the image has no selector', file=sys.stderr)
            return 1
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / 'selector-smoke.json').write_text(json.dumps(documents, indent=2) + '\n', encoding='utf-8')
    (args.output / 'selector-smoke.md').write_text(markdown(documents), encoding='utf-8')
    failed = [(d['label'], r['composition'], r['case'], r['outcome'], r.get('expected'))
              for d in documents for r in d['runs'] if r['outcome'] == 'error' or r.get('ok') is False]
    for label, composition, case, outcome, expected in failed:
        print(f'{label} {composition} {case}: got {outcome}, expected {expected}', file=sys.stderr)
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
