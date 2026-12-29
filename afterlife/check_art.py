#!/usr/bin/env python3
"""Let the compiler of the image look at the changed files, before a phone does.

A phone compiles the changed framework on its first start. A class that Android's verifier refuses would only show
there: a switch that crashes, or a phone that does not come up. This runs the same compiler, with the class path of the
image, over the original files and over the changed ones, and compares them class by class. It fails when a class got
worse, when a class of ours is not fully verified, and when a class is gone.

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
# How far the compiler got with a class, from bad to good (class_status.h of the runtime). VerifiedNeedsAccessChecks is
# not good enough for a class of ours: it means that the class names something that it cannot see from where it is, and
# it throws when it gets there. The boot guard was like that once, and the phone would never have come up.
STATUS = ['NotReady', 'Retired', 'ErrorResolved', 'ErrorUnresolved', 'Idx', 'Loaded', 'Resolving', 'Resolved', 'Verifying',
          'RetryVerificationAtRuntime', 'VerifiedNeedsAccessChecks', 'Verified', 'SuperclassValidated', 'Initializing',
          'Initialized', 'VisiblyInitialized']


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
        needed = 'Verified' if name.startswith(OURS) else min('Verified', before.get(name, 'Verified'), key=STATUS.index)
        if STATUS.index(status) < STATUS.index(needed):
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


def our_methods(java, *folders):
    """All methods of our classes in one file, in the words of a profile."""
    return [f'L{file.relative_to(java / folder).with_suffix("").as_posix()};->*'
            for folder in folders for file in sorted((java / folder).rglob('*.java'))]


def new_profile(text, moved, ours):
    """The text of a profile for the changed files: what a hook now calls stays as important as it was, and so is the hook."""
    lines = []
    for line in text.splitlines():
        lines.append(line)
        flags, method = re.match(r'([HSP]*)(.*)', line).groups()
        if flags and method in moved:
            lines.append(flags + moved[method])
    return '\n'.join(lines + [f'HSP{name}' for name in ours]) + '\n'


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
        known = {name: dex for jar in jars for name, dex in art.dexes(tools.root / jar.lstrip('/')).items()}
        texts[path] = tools.profile_text(art.renew(image.read(path), known), jars)
        say(f'{path}: {len(texts[path].splitlines())} lines')
    tools.copy('/work/original/boot-image.prof', image.read('/system/etc/boot-image.prof'))
    before = compile_all(tools, 'original')

    for path, name in {**BOOT, SERVICES: 'services.jar', **APPS}.items():
        tools.copy(path, (given.changed / name).read_bytes())
    moved = taken((here / 'hooks.txt').read_text())
    for path, kind in PROFILES.items():
        jars = tools.boot_image if kind == 'boot' else [SERVICES]
        ours = our_methods(here / 'java', *(['framework', 'knoxsdk'] if kind == 'boot' else ['services']))
        made = tools.make_profile(new_profile(texts[path], moved, ours), jars, kind)
        kept = tools.profile_text(made, jars)
        lost = set(texts[path].splitlines()) - set(kept.splitlines()) | {name for name in ours if name.split('->')[0] not in kept}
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
