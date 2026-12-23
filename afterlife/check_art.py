#!/usr/bin/env python3
"""Let the compiler of the image look at the changed files, before a phone does.

A phone compiles the changed framework on its first start. A class that Android's verifier refuses would only show
there: a switch that crashes, or a phone that does not come up. This runs the same compiler, with the class path of the
image, over the original files and over the changed ones, and compares them class by class. It fails when a class that
was fine is not fine any more, when a class of ours is not, and when a class is gone.

It also makes the profiles again. They tell the phone which methods are worth compiling, by number, and the numbers of
a changed file are different. Without new ones the phone would run most of the framework uncompiled.

Usage: check_art.py --image SYSTEM_IMAGE --changed DIR --root EMPTY_DIR
  DIR has the files that build.py --assemble made, and gets the new profiles. Needs root, for the chroot, and
  qemu-aarch64-static on a computer that is not arm64. Takes about ten minutes there.
"""
import argparse
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import art  # noqa: E402
import erofs  # noqa: E402

OURS = 'Lcom/deathui/'
SERVICES = '/system/framework/services.jar'
BOOT = {'/system/framework/framework.jar': 'framework.jar', '/system/framework/knoxsdk.jar': 'knoxsdk.jar'}
APPS = {'/system/priv-app/SecSettings/SecSettings.apk': 'SecSettings.apk',
        '/system/priv-app/MultiSoundSetting/MultiSoundSetting.apk': 'MultiSoundSetting.apk'}
# The profiles that name a changed file: where they are in the image, and their kind.
PROFILES = {'/system/etc/boot-image.prof': 'boot', '/system/framework/services.jar.prof': 'app'}
GOOD = {'Verified', 'VerifiedNeedsAccessChecks', 'SuperclassValidated', 'Initialized', 'VisiblyInitialized'}


def say(*words):
    print(time.strftime('%H:%M:%S'), *words, flush=True)


def compile_all(tools, folder):
    """Compile the class path, the services and the apps that are in the root folder now: {file: {class: status}}."""
    out = f'/work/{folder}/arm64'
    (tools.root / out.lstrip('/')).mkdir(parents=True, exist_ok=True)
    jars = tools.boot_image
    tools.compile(*[part for jar in jars for part in (f'--dex-file={jar}', f'--dex-location={jar}')], '--compiler-filter=verify',
                  '--base=0x70000000', f'--image={out}/boot.art', f'--oat-file={out}/boot.oat', '--image-format=lz4',
                  '--profile-file=/apex/com.android.art/etc/boot-image.prof', f'--profile-file=/work/{folder}/boot-image.prof', boot=jars)
    found = {jar: tools.classes(f'{out}/boot-{Path(jar).stem}.oat') for jar in BOOT}
    say(f'{folder}: class path compiled')
    before = tools.server[:tools.server.index(SERVICES)]
    for path, context in [(SERVICES, ':'.join(before)), *[(app, '') for app in APPS]]:
        name = Path(path).stem
        tools.compile(f'--dex-file={path}', f'--dex-location={path}', '--compiler-filter=verify', f'--boot-image=/work/{folder}/boot.art',
                      f'--oat-file={out}/{name}.odex', f'--class-loader-context=PCL[{context}]')
        found[path] = tools.classes(f'{out}/{name}.odex')
        say(f'{folder}: {name} compiled')
    return found


def compare(before, after):
    """The reasons to stop, for one file: a list of texts."""
    wrong = [f'{name} is gone' for name in sorted(set(before) - set(after))]
    for name, status in sorted(after.items()):
        if status in GOOD:
            continue
        if name.startswith(OURS):
            wrong.append(f'{name}: {status}')
        elif name not in before or before[name] in GOOD:
            wrong.append(f'{name}: {before.get(name, "new")} -> {status}')
    return wrong


def taken(rules):
    """The methods whose original now has the name real$...: {original line of a profile: its new line}."""
    lines = {}
    for line in rules.splitlines():
        words = line.split()
        if words[:1] == ['take']:
            owner, method = words[1].split(';->')
            lines[words[1]] = f'{owner};->real${method}'
    return lines


def new_profile(text, moved, ours):
    """The text of a profile for the changed files: what a hook now calls stays as important as it was."""
    lines = []
    for line in text.splitlines():
        lines.append(line)
        flags, method = re.match(r'([HSP]*)(.*)', line).groups()
        if flags and method in moved:
            lines.append(flags + moved[method])
    return '\n'.join(lines + [f'HSPL{name}' for name in ours]) + '\n'


def main():
    ask = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name in ('--image', '--changed', '--root'):
        ask.add_argument(name, required=True, type=Path)
    given = ask.parse_args()
    here, image = Path(__file__).resolve().parent, erofs.Image(str(given.image))
    tools = art.Art(given.root).prepare(image)
    for path in APPS:
        tools.copy(path)
    say('tools and class path of the image are ready')

    # The profiles, by name.
    texts = {}
    for path, kind in PROFILES.items():
        jars = tools.boot_image if kind == 'boot' else [SERVICES]
        texts[path] = tools.profile_text(image.read(path), jars)
        say(f'{path}: {len(texts[path].splitlines())} lines')
    tools.copy('/work/original/boot-image.prof', image.read('/system/etc/boot-image.prof'))
    before = compile_all(tools, 'original')

    for path, name in {**BOOT, SERVICES: 'services.jar', **APPS}.items():
        tools.copy(path, (given.changed / name).read_bytes())
    moved = taken((here / 'hooks.txt').read_text())
    for path, kind in PROFILES.items():
        jars = tools.boot_image if kind == 'boot' else [SERVICES]
        wanted = new_profile(texts[path], moved, [])
        made = tools.make_profile(wanted, jars, kind)
        lost = set(texts[path].splitlines()) - set(tools.profile_text(made, jars).splitlines())
        if lost:
            sys.exit(f'{path}: {len(lost)} lines did not make it into the new profile, such as {sorted(lost)[:3]}')
        (given.changed / Path(path).name).write_bytes(made)
        say(f'{path}: made again, {len(made)} bytes')
    tools.copy('/work/changed/boot-image.prof', (given.changed / 'boot-image.prof').read_bytes())
    after = compile_all(tools, 'changed')

    bad = 0
    for path in before:
        wrong = compare(before[path], after[path])
        new = [name for name in after[path] if name not in before[path]]
        say(f'{path}: {len(before[path])} classes before, {len(after[path])} now, {len(new)} new, {len(wrong)} wrong')
        for text in wrong[:20]:
            print('   ', text)
        bad += len(wrong)
    if bad:
        sys.exit(f'{bad} classes would fail on the phone')
    say('== check_art.py done')


if __name__ == '__main__':
    main()
