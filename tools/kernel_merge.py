#!/usr/bin/env python3
"""Bring the A55 kernel tree to the newest 6.1 LTS release, as kernel/pins.json says.

usage: kernel_merge.py REPO [--fetch] [--out DIR]

REPO is a git repository that holds the three commits of kernel/pins.json; --fetch creates it if needed and
gets them. The merge is a plain three-way merge of the device tree and Google's android14-6.1-lts branch over
the commit that both share. kernel/resolutions.py settles the conflicts and repairs what git joins wrongly
without one. Every step is pinned: if a tree differs from the recorded one, the script stops. --out writes the
merged source into DIR.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile

PINS = Path(__file__).resolve().parent.parent / 'kernel' / 'pins.json'
RESOLUTIONS = PINS.parent / 'resolutions.py'


class Stop(SystemExit):
    pass


def git(repo, *args, data=None, env=None, ok=(0,)):
    run = subprocess.run(['git', '-C', str(repo), *args], input=data, capture_output=True,
                         env={**os.environ, **(env or {})})
    if run.returncode not in ok:
        raise Stop(f'git {" ".join(map(str, args))[:90]}: {run.stderr.decode(errors="replace").strip()[:400]}')
    return run.stdout


def rev(repo, name):
    return git(repo, 'rev-parse', '--verify', name).decode().strip()


def hunks(text):
    """Split a file with diff3 markers into plain line lists and (ours, lts) conflicts."""
    parts, plain, lines, i = [], [], text.split('\n'), 0
    while i < len(lines):
        if not lines[i].startswith('<<<<<<< '):
            plain.append(lines[i])
            i += 1
            continue
        parts.append(plain)
        plain, sides = [], {'ours': [], 'base': [], 'lts': []}
        side = 'ours'
        i += 1
        while i < len(lines) and not lines[i].startswith('>>>>>>> '):
            if lines[i].startswith('||||||| '):
                side = 'base'
            elif lines[i] == '=======':
                side = 'lts'
            else:
                sides[side].append(lines[i])
            i += 1
        if i == len(lines):
            raise Stop('a conflict without an end')
        parts.append((sides['ours'], sides['lts']))
        i += 1
    parts.append(plain)
    return parts


def resolve(path, text, choices):
    """The text with each conflict replaced by its choice."""
    parts = hunks(text)
    conflicts = sum(isinstance(p, tuple) for p in parts)
    if conflicts != len(choices):
        raise Stop(f'{path}: {conflicts} conflicts, {len(choices)} resolutions')
    result, choices = [], iter(choices)
    for part in parts:
        if isinstance(part, list):
            result += part
            continue
        ours, lts = part
        choice = next(choices)
        chosen = {'ours': ours, 'lts': lts, 'both': ours + lts, 'bothr': lts + ours}.get(choice)
        if chosen is None:
            # A misspelt name must not go into the source as a line of code.
            if choice and not choice.endswith('\n'):
                raise Stop(f'{path}: unknown choice {choice!r} (a block of lines ends with a newline)')
            body = choice.strip('\n')
            chosen = body.split('\n') if body else []
        result += chosen
    return '\n'.join(result)


def edit(path, text, edits):
    for before, after, *count in edits:
        count = count[0] if count else 1
        if text.count(before) != count:
            raise Stop(f'{path}: {text.count(before)} matches for {before[:70]!r}, expected {count}')
        text = text.replace(before, after)
    return text


def fetch(repo, pins):
    """Get the three commits, without their history."""
    if not repo.exists():
        subprocess.run(['git', 'init', '-q', '--bare', str(repo)], check=True)
    for part in ('base', 'device', 'lts'):
        # After a fetch, git tidies the repository in the background. It rewrites the list of shallow commits then,
        # and the next fetch stops with "shallow file has changed since we read it".
        git(repo, 'fetch', '-q', '--no-auto-maintenance', '--depth=1', '--no-tags', pins[part]['repo'],
            pins[part]['commit'])


def merge(repo, pins):
    """(tree with conflict markers, conflicted paths)."""
    out = git(repo, '-c', 'merge.renames=false', '-c', 'merge.conflictStyle=diff3', 'merge-tree', '--write-tree',
              '--name-only', '--no-messages', f'--merge-base={pins["base"]["commit"]}', pins['device']['commit'],
              pins['lts']['commit'], ok=(0, 1)).decode().split('\n')
    return out[0], [line for line in out[1:] if line]


def entry(repo, commit, path):
    """(mode, blob) of a path in a tree, or None."""
    listed = git(repo, 'ls-tree', '--full-tree', commit, '--', path).decode()
    if not listed:
        return None
    mode, kind, blob = listed.split('\t')[0].split()
    return (mode, blob) if kind == 'blob' else None


def settle(repo, pins, tree, conflicted, resolutions, edits, restore=()):
    """The final tree: the merged one with every conflict resolved, every edit made, and `restore` from upstream."""
    missing = sorted(set(conflicted) - set(resolutions))
    stale = sorted(set(resolutions) - set(conflicted))
    if missing or stale:
        raise Stop(f'{len(missing)} conflicted files without a resolution: {" ".join(missing)[:600]}\n'
                   f'{len(stale)} resolutions without a conflict: {" ".join(stale)[:300]}')
    updates = []
    for path in sorted(set(resolutions) | set(edits) | set(restore)):
        choice = resolutions.get(path)
        if path in restore:
            choice = 'lts'
        if choice == 'delete':
            updates.append(f'0 {"0" * 40}\t{path}')
            continue
        side = {'ours': pins['device']['commit'], 'lts': pins['lts']['commit']}.get(
            choice if isinstance(choice, str) else '')
        found = entry(repo, side or tree, path)
        if not found:
            raise Stop(f'{path}: no such file to start from')
        mode, blob = found
        text = git(repo, 'cat-file', 'blob', blob).decode(errors='surrogateescape')
        if isinstance(choice, list):
            text = resolve(path, text, choice)
        text = edit(path, text, edits.get(path, []))
        if '\n<<<<<<< ' in text or '\n>>>>>>> ' in text:
            raise Stop(f'{path}: conflict markers left')
        blob = git(repo, 'hash-object', '-w', '--stdin', data=text.encode(errors='surrogateescape')).decode().strip()
        updates.append(f'{mode} {blob}\t{path}')
    with tempfile.TemporaryDirectory() as work:
        index = {'GIT_INDEX_FILE': str(Path(work) / 'index')}
        git(repo, 'read-tree', tree, env=index)
        git(repo, 'update-index', '--index-info', data=('\n'.join(updates) + '\n').encode(), env=index)
        return git(repo, 'write-tree', '--missing-ok', env=index).decode().strip()


def extract(repo, tree, out):
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise Stop(f'{out} is not empty')
    command = ['git', '-C', str(repo), 'archive', '--format=tar', tree]
    with subprocess.Popen(command, stdout=subprocess.PIPE) as archive:
        with tarfile.open(fileobj=archive.stdout, mode='r|') as tar:
            tar.extractall(out, filter='tar')
    if archive.returncode:
        raise Stop('git archive failed')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('repo', type=Path)
    parser.add_argument('--fetch', action='store_true')
    parser.add_argument('--out', type=Path)
    args = parser.parse_args(argv)
    pins = json.loads(PINS.read_text())
    scope = {}
    exec(RESOLUTIONS.read_text(), scope)

    if args.fetch:
        fetch(args.repo, pins)
    tree, conflicted = merge(args.repo, pins)
    print(f'merged: {tree}, {len(conflicted)} conflicted files')
    final = settle(args.repo, pins, tree, conflicted, scope['R'], scope['E'], scope['U'])
    print(f'final: {final}')
    if pins.get('final_tree') and final != pins['final_tree']:
        raise Stop(f'the final tree differs from the recorded {pins["final_tree"]}')
    if args.out:
        extract(args.repo, final, args.out)


if __name__ == '__main__':
    main()
