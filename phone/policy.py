#!/usr/bin/env python3
"""Compile the SELinux policy that a phone with our system loads, or look up the label of a path.

init puts the policy together from the rules of the system, the rules of the vendor and a mapping between them. The
vendor's rules name the types of the system with a version, such as update_engine_34_0, and only the mapping says what
that is. So searching the .cil files for a type misses rules. The compiled policy has the answer:

  policy.py SYSTEM VENDOR --output policy
  sesearch -A -s update_engine -c blk_file -p write policy

SYSTEM and VENDOR are the folders where the images are mounted. For a device, give --label its path and then its links,
as ueventd does: the rule with the longest fixed beginning wins, whichever of the paths it fits.
"""
import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SPECIAL = set('.^$?*+|[({')
# The compiler of Ubuntu 24.04 is older than Android 17 and stops at these.
UNKNOWN = re.compile(r'\(policycap netlink_xperm\)|\((allow|auditallow|dontaudit|neverallow)x .*\(nlmsg ')
CONTEXTS = ('system/etc/selinux/plat_file_contexts', 'system/system_ext/etc/selinux/system_ext_file_contexts')


def policy_files(system, vendor):
    version = (vendor / 'etc/selinux/plat_sepolicy_vers.txt').read_text().strip()
    own, extension = system / 'system/etc/selinux', system / 'system/system_ext/etc/selinux'
    files = [own / 'plat_sepolicy.cil', own / f'mapping/{version}.cil', own / f'mapping/{version}.compat.cil',
             extension / 'system_ext_sepolicy.cil', extension / f'mapping/{version}.cil',
             extension / f'mapping/{version}.compat.cil', vendor / 'etc/selinux/plat_pub_versioned.cil',
             vendor / 'etc/selinux/vendor_sepolicy.cil', vendor.parent / 'odm/etc/selinux/odm_sepolicy.cil']
    return [file for file in files if file.exists()]


def compile_policy(files, output):
    """Compile the policy like init does it, and return the lines that this compiler had to leave out."""
    left_out, copies = [], []
    with tempfile.TemporaryDirectory() as folder:
        for number, file in enumerate(files):
            lines = file.read_text().splitlines(keepends=True)
            left_out += [line for line in lines if UNKNOWN.match(line)]
            copy = Path(folder, f'{number}.cil')
            copy.write_text(''.join(line for line in lines if not UNKNOWN.match(line)))
            copies.append(copy)
        result = subprocess.run(['secilc', *copies, '-m', '-M', 'true', '-G', '-N', '-c', '30', '-o', output,
                                 '-f', '/dev/null'], capture_output=True, text=True)
    if result.returncode:
        sys.exit(f'secilc: {(result.stderr or result.stdout).strip()[-2000:]}')
    return left_out


def read_rules(files, kind='-b'):
    """(pattern, label, length of the fixed beginning, whether it is a pattern at all), in the order of libselinux."""
    rules = []
    for file in files:
        for line in file.read_text(errors='replace').splitlines():
            fields = line.split('#')[0].split()
            if len(fields) < 2 or len(fields) == 3 and fields[1] != kind:
                continue
            pattern, position, fixed = fields[0], 0, 0
            while position < len(pattern) and pattern[position] not in SPECIAL:
                position += 2 if pattern[position] == '\\' else 1
                fixed += 1
            rules.append((pattern, fields[-1], fixed, position < len(pattern)))
    # Exact names come after the patterns, and the last rule that fits is taken.
    return [rule for rule in rules if rule[3]] + [rule for rule in rules if not rule[3]]


def label(rules, path, *links):
    """What selabel_lookup_best_match() of libselinux returns for a device and its links."""
    best = None
    for name in (path, *links):
        rule = next((rule for rule in reversed(rules) if re.fullmatch(rule[0], name)), None)
        if rule and not rule[3]:
            return rule[1]
        if rule and (best is None or rule[2] > best[2]):
            best = rule
    return best and best[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('system', type=Path)
    parser.add_argument('vendor', type=Path)
    wanted = parser.add_mutually_exclusive_group(required=True)
    wanted.add_argument('--output', type=Path, help='the policy to write')
    wanted.add_argument('--label', nargs='+', metavar='PATH', help='a block device and its links')
    args = parser.parse_args()
    if args.label:
        files = [args.system / name for name in CONTEXTS] + [args.vendor / 'etc/selinux/vendor_file_contexts']
        print(label(read_rules(files), *args.label))
        return
    files = policy_files(args.system, args.vendor)
    left_out = compile_policy(files, args.output)
    print(f'{args.output}: compiled from {len(files)} files, without {len(left_out)} lines about netlink messages')


if __name__ == '__main__':
    main()
