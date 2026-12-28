#!/usr/bin/env python3
"""Check that stock kernel modules would load on a kernel that we built.

Every symbol that a module takes has to be exported, by the kernel or by another module that loads with it, with the
same modversion CRC. Android's kernel also limits a module that it did not sign (kernel/module/main.c): it may not
export a symbol of the protected GKI modules, and may not take a symbol of a signed module that is in no KMI list. The
stock modules are not signed by our build, so they count as unsigned here, also the GKI ones of system_dlkm.
The report has names and CRC values only.
"""

import argparse
from dataclasses import dataclass
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from a55x_vendor_boot_report import module_info  # noqa: E402


@dataclass(frozen=True)
class Module:
    name: str
    signed: bool
    imports: dict
    exports: dict


@dataclass(frozen=True)
class Problem:
    kind: str
    module: str
    symbol: str
    detail: str


def read_symvers(path):
    """The symbols and CRCs that the kernel itself exports, from the Module.symvers of its build."""
    kernel = {}
    for line in Path(path).read_text().splitlines():
        fields = line.split('\t')
        if len(fields) >= 3 and fields[2] == 'vmlinux':
            kernel[fields[1]] = int(fields[0], 16)
    if not kernel:
        raise ValueError(f'{path} names no symbol of vmlinux')
    return kernel


def read_symbol_lists(paths):
    """Symbol list files of the kernel tree, read the way scripts/gen_gki_modules_headers.sh reads them."""
    names = set()
    for path in paths:
        for line in Path(path).read_text().splitlines():
            line = line.strip()
            if line and not line.startswith('#') and line != '[abi_symbol_list]':
                names.add(line)
    return names


def read_modules(paths, signed_paths=()):
    signed = [Path(path).resolve() for path in signed_paths]
    modules = []
    for path in map(Path, paths):
        files = sorted(path.rglob('*.ko')) if path.is_dir() else [path]
        if not files:
            raise ValueError(f'no module in {path}')
        for file in files:
            _, imports, exports = module_info(file.read_bytes())
            resolved = file.resolve()
            modules.append(Module(f'{path.name}/{file.name}' if path.is_dir() else file.name,
                                  any(resolved.is_relative_to(root) for root in signed), imports, exports))
    return modules


def check(kernel, modules, unprotected=frozenset(), protected=frozenset()):
    """Return the problems of one set of modules on a kernel."""
    providers = {}
    for module in modules:
        for symbol, crc in module.exports.items():
            providers.setdefault(symbol, []).append((module, crc))
    problems = []
    for module in modules:
        # The kernel refuses a whole module that exports a name it has itself (kernel/module/main.c).
        for symbol in sorted(set(module.exports) & set(kernel)):
            problems.append(Problem('duplicate export', module.name, symbol, 'the kernel exports it itself'))
        # The kernel enforces the two GKI rules only when it was built with KMI symbol lists.
        if unprotected and not module.signed:
            for symbol in sorted(set(module.exports) & protected):
                problems.append(Problem('protected export', module.name, symbol,
                                        'a signed GKI module has to export it'))
        for symbol, crc in sorted(module.imports.items()):
            if symbol in kernel:
                if kernel[symbol] != crc:
                    detail = f'wants {crc:#010x}, kernel has {kernel[symbol]:#010x}'
                    problems.append(Problem('crc', module.name, symbol, detail))
                continue
            found = providers.get(symbol)
            if not found:
                problems.append(Problem('missing', module.name, symbol, 'no one exports it'))
                continue
            matching = [provider for provider, have in found if have == crc]
            if not matching:
                have = ', '.join(sorted({f'{value:#010x} ({provider.name})' for provider, value in found}))
                problems.append(Problem('crc', module.name, symbol, f'wants {crc:#010x}, {have}'))
            elif (unprotected and not module.signed and symbol not in unprotected
                  and all(provider.signed for provider in matching)):
                problems.append(Problem('protected access', module.name, symbol, 'of a signed module, in no KMI list'))
    return problems


def markdown(results, limit=60):
    lines = ['# Modules on the built kernel', '']
    for name, modules, problems in results:
        imports = sum(len(module.imports) for module in modules)
        lines += [f'## {name}', '',
                  f'{len(modules)} modules take {imports} symbols: '
                  + (f'**{len(problems)} problems**.' if problems else 'all resolve.'), '']
        if problems:
            lines += ['| Problem | Symbol | Module | Detail |', '| --- | --- | --- | --- |']
            shown = sorted(problems, key=lambda p: (p.kind, p.symbol, p.module))[:limit]
            lines += [f'| {p.kind} | `{p.symbol}` | {p.module} | {p.detail} |' for p in shown]
            if len(problems) > limit:
                lines.append(f'| … | and {len(problems) - limit} more | | |')
            lines.append('')
    return '\n'.join(lines) + '\n'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n', 1)[0])
    parser.add_argument('--symvers', required=True, help='Module.symvers of the built kernel')
    parser.add_argument('--set', required=True, action='append', nargs='+', metavar=('NAME', 'PATH'),
                        help='a name, then the folders or files of the modules that one phone loads together')
    parser.add_argument('--signed', action='append', default=[], help='modules under this path are signed by our build')
    parser.add_argument('--kmi-lists', nargs='*', default=[], help='android/abi_gki_aarch64* of the kernel tree')
    parser.add_argument('--protected-exports', help='android/abi_gki_protected_exports_aarch64 of the kernel tree')
    parser.add_argument('--report', help='write the report to this file too')
    args = parser.parse_args(argv)
    if any(len(entry) < 2 for entry in args.set):
        parser.error('--set needs a name and at least one path')
    kernel = read_symvers(args.symvers)
    unprotected = read_symbol_lists(args.kmi_lists)
    protected = read_symbol_lists([args.protected_exports] if args.protected_exports else [])
    results = []
    for name, *paths in args.set:
        modules = read_modules(paths, args.signed)
        results.append((name, modules, check(kernel, modules, unprotected, protected)))
    text = markdown(results)
    print(text, end='')
    if args.report:
        Path(args.report).write_text(text)
    return 1 if any(problems for _, _, problems in results) else 0


if __name__ == '__main__':
    sys.exit(main())
