#!/usr/bin/env python3
"""Start a kernel that we built in an emulated ARM machine and load the stock modules of the phone in it.

tools/kernel_kmi.py compares symbols and checksums. This one runs the kernel: it has to reach its first program, know
the keys that signed the stock modules and take the modules one after the other. Its first program is the 32-bit
busybox of the flashable zip, because the installer of a kernel zip needs that to run in the recovery. The root driver
has to start too, with the version that belongs to the manager app of the zip.

The machine is no Galaxy A55. A module that finds nothing of the phone gives up, and what needs that module cannot load
either. The report counts them; every other refusal is an error.
"""

import argparse
from dataclasses import dataclass, field
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from a55x_vendor_boot_report import module_info  # noqa: E402

# They call the secure firmware or write into memory that the bootloader sets aside, and stop a machine without them.
NOT_TRIED = {'exyswd-rng.ko', 'tzdev.ko', 'scsc_logring.ko'}
# They look for a part of the phone when they load, and give up with this error without it.
GIVE_UP = {
    'exynos-cpif-iommu_v9.ko': 'No such device',
    'exynos-el2.ko': 'Operation not permitted',
    'exynos-s2mpu.ko': 'No such device',
    'sec_debug_extra_info.ko': 'Bad address',
}
# What the kernel says when it does not want a module, whatever the machine is (kernel/module/), and when it crashes.
REFUSAL = re.compile(r'disagrees about version|protected symbol|duplicate symbol|version magic|verification failed|'
                     r'Loading of .* is rejected', re.IGNORECASE)
CRASH = re.compile(r'Unable to handle kernel|kernel BUG|BUG: |WARNING: CPU|CFI failure|^pc : |Kernel panic')

INIT = '''#!/busybox sh
/busybox mount -t proc proc /proc
echo "<5>@up $(/busybox cat /proc/version)" > /dev/kmsg
echo "<5>@root $(/busybox dmesg | /busybox grep -o 'KernelSU version [0-9]*')" > /dev/kmsg
while read -r module; do
  echo "<5>@try $module" > /dev/kmsg
  message=$(/busybox insmod "/modules/$module" 2>&1)
  echo "<5>@done $module $? $message" > /dev/kmsg
done < /order
echo "<5>@end" > /dev/kmsg
while :; do /busybox sleep 60; done
'''
MACHINE = ['qemu-system-aarch64', '-M', 'virt,gic-version=3', '-cpu', 'cortex-a76', '-smp', '4', '-m', '2048',
           '-nographic', '-no-reboot', '-nic', 'none']
COMMAND_LINE = 'console=ttyAMA0 loglevel=6 printk.devkmsg=on panic=1 rdinit=/init'


@dataclass(frozen=True)
class Module:
    name: str
    content: bytes = field(repr=False)
    imports: frozenset
    exports: frozenset


@dataclass
class Result:
    loaded: list = field(default_factory=list)
    gave_up: list = field(default_factory=list)
    waiting: list = field(default_factory=list)
    problems: list = field(default_factory=list)
    stopped_at: str = None


def read_modules(folders):
    """The modules of some folders in the order of the folders, each one after the modules that it needs."""
    found = {}
    for folder in map(Path, folders):
        files = sorted(folder.rglob('*.ko'))
        if not files:
            raise ValueError(f'no module in {folder}')
        for file in files:
            content = file.read_bytes()
            _, imports, exports = module_info(content)
            if file.name in found:
                raise ValueError(f'two modules are named {file.name}')
            found[file.name] = Module(file.name, content, frozenset(imports), frozenset(exports))
    provider = {symbol: module for module in found.values() for symbol in module.exports}
    ordered, seen = [], set()

    def add(module):
        if module.name in seen:
            return
        seen.add(module.name)
        for needed in sorted({provider[s].name for s in module.imports if s in provider}):
            add(found[needed])
        ordered.append(module)

    for module in found.values():
        add(module)
    return ordered


def archive(files):
    """A cpio archive in the format that the kernel unpacks. `files` is (path, mode, content, device numbers)."""
    data = bytearray()
    for number, (path, mode, content, device) in enumerate([*files, ('TRAILER!!!', 0, b'', (0, 0))], 1):
        name = path.encode() + b'\0'
        fields = (number, mode, 0, 0, 1, 0, len(content), 0, 0, *device, len(name), 0)
        for part in (b'070701' + b''.join(b'%08X' % value for value in fields) + name, content):
            data += part
            data += bytes(-len(data) % 4)
    return bytes(data)


def initial_files(busybox, modules):
    program, folder, node = stat.S_IFREG | 0o755, stat.S_IFDIR | 0o755, stat.S_IFCHR | 0o600
    order = ''.join(f'{module.name}\n' for module in modules).encode()
    return [('dev', folder, b'', (0, 0)), ('proc', folder, b'', (0, 0)), ('modules', folder, b'', (0, 0)),
            ('dev/console', node, b'', (5, 1)), ('dev/kmsg', node, b'', (1, 11)), ('dev/null', node, b'', (1, 3)),
            ('busybox', program, busybox, (0, 0)), ('init', program, INIT.encode(), (0, 0)),
            ('order', program, order, (0, 0)),
            *((f'modules/{module.name}', program, module.content, (0, 0)) for module in modules)]


def run(image, files, seconds=300, silence=60):
    """The console of the machine, until its program is done, the kernel stops or nothing comes for a while."""
    with tempfile.TemporaryDirectory() as folder:
        initrd, console = Path(folder, 'initrd'), Path(folder, 'console')
        initrd.write_bytes(archive(files))
        with console.open('wb') as output:
            machine = subprocess.Popen(
                [*MACHINE, '-kernel', str(image), '-initrd', str(initrd), '-append', COMMAND_LINE],
                stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT)
        started = changed = time.monotonic()
        size = 0
        try:
            while machine.poll() is None:
                time.sleep(0.5)
                now, text = time.monotonic(), console.read_bytes()
                if len(text) != size:
                    size, changed = len(text), now
                if b'] @end' in text or now - started > seconds or now - changed > silence:
                    break
                if b'Kernel panic - not syncing' in text:
                    # The registers and the call trace follow this line.
                    time.sleep(2)
                    break
        finally:
            machine.kill()
            machine.wait()
        return console.read_text(encoding='utf-8', errors='replace').replace('\r', '')


def message(line):
    """A console line without its time and the processor and program that Samsung's kernel adds."""
    return re.sub(r'^\[[^]]*\]\s*(\[[^]]*\]\s*)?', '', line).strip()


def matches(pattern, lines):
    """The first three different lines with the pattern. busybox tries every module twice."""
    return '; '.join(list(dict.fromkeys(line for line in lines if pattern.search(line)))[:3])


def judge(console, modules, left_out=frozenset(NOT_TRIED)):
    """Say which modules loaded, and which refusals are not the machine's fault."""
    result = Result()
    if '] @up' not in console:
        lines = [message(line) for line in console.splitlines() if line.strip()]
        reason = matches(CRASH, lines) or ''.join(lines[-1:]) or 'no output'
        result.problems.append(f'the kernel did not reach its first program: {reason}')
        return result
    provider = {symbol: module.name for module in modules for symbol in module.exports}
    absent_modules = set(left_out)
    for part in console.split('] @end')[0].split('] @try ')[1:]:
        name = part.split()[0]
        done = re.search(r'\] @done \S+ (\d+) ?(.*)', part)
        lines = [message(line) for line in part.splitlines()[1:]]
        crash = matches(CRASH, lines)
        if not done:
            result.stopped_at = name
            result.problems.append(f'the machine stopped at {name}: {crash or "no answer"}')
            return result
        if crash:
            result.problems.append(f'the kernel crashed at {name}: {crash}')
        if done[1] == '0':
            result.loaded.append(name)
            continue
        absent_modules.add(name)
        if crash:
            continue
        refusal = matches(REFUSAL, lines)
        symbols = {symbol for line in lines for symbol in re.findall(r'Unknown symbol (\S+)', line)}
        if refusal:
            result.problems.append(f'{name} was refused: {refusal}')
        elif symbols and all(provider.get(symbol) in absent_modules for symbol in symbols):
            result.waiting.append(name)
        elif symbols:
            missing = sorted(symbol for symbol in symbols if provider.get(symbol) not in absent_modules)
            result.problems.append(f'{name} was refused: nothing exports {", ".join(missing[:3])}')
        elif name in GIVE_UP and done[2].strip().endswith(GIVE_UP[name]):
            result.gave_up.append(name)
        else:
            result.problems.append(f'{name} was refused: {done[2].strip() or f"error {done[1]}"}')
    if '] @end' not in console:
        result.problems.append('the machine stopped before it had tried every module')
    return result


def root_driver(console):
    """The version that the root driver of the kernel gives at its start, or 0 without one."""
    found = re.search(r'\] @root KernelSU version (\d+)', console)
    return int(found[1]) if found else 0


def examine(start, modules, tries=5):
    """Judge a start. If a module stops the machine, start again without it, so that one run names every problem."""
    left_out, problems, consoles = set(NOT_TRIED), [], []
    for _ in range(tries):
        consoles.append(start([module for module in modules if module.name not in left_out]))
        result = judge(consoles[-1], modules, left_out)
        problems += result.problems
        if result.stopped_at is None:
            break
        left_out.add(result.stopped_at)
    result.problems = list(dict.fromkeys(problems))
    return result, consoles


def markdown(name, version, root, modules, result):
    not_tried = sum(module.name in NOT_TRIED for module in modules)
    driver = f'root driver {root}' if root else 'no root driver'
    lines = [f'## {name}', '', f'`{version}`, {driver}' if version else 'The kernel does not start.', '',
             f'{len(modules)} modules: {len(result.loaded)} load, {len(result.gave_up)} find no phone, '
             f'{len(result.waiting)} need one that is not there, {not_tried} are not tried.', '',
             *(f'- {problem}' for problem in result.problems or ['No problem.']), '']
    return '\n'.join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n', 1)[0])
    parser.add_argument('image', type=Path)
    parser.add_argument('busybox', type=Path, help='a static ARM busybox, for example the one of AnyKernel3')
    parser.add_argument('--set', nargs='+', action='append', required=True, metavar=('NAME', 'FOLDER'),
                        help='modules that load together, in this order of folders')
    parser.add_argument('--root', type=int, metavar='VERSION',
                        help='the version that the root driver must give, or 0 for a kernel without one')
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--logs', type=Path, required=True, help='a folder for the console of every start')
    args = parser.parse_args(argv)
    if any(len(entry) < 2 for entry in args.set):
        parser.error('a set needs a name and at least one folder')
    busybox = args.busybox.read_bytes()
    args.logs.mkdir(parents=True, exist_ok=True)
    report, failed = ['# The kernel in an emulated machine', ''], False
    for name, *folders in args.set:
        modules = read_modules(folders)
        result, consoles = examine(lambda tried: run(args.image, initial_files(busybox, tried)), modules)
        for number, console in enumerate(consoles, 1):
            (args.logs / f'{re.sub(r"[^A-Za-z0-9-]+", "-", name)}-{number}.log').write_text(console)
        version, root = re.search(r'\] @up (Linux version \S+)', consoles[0]), root_driver(consoles[0])
        if version and args.root is not None and root != args.root:
            result.problems.append(f'the root driver is version {root} and not {args.root}')
        report.append(markdown(name, version and version[1], root, modules, result))
        print(report[-1], flush=True)
        failed |= bool(result.problems)
    args.report.write_text('\n'.join(report))
    return int(failed)


if __name__ == '__main__':
    raise SystemExit(main())
