#!/usr/bin/env python3
"""Open a page of the Settings app on the virtual phone, use it like a person, and get pictures of it.

    page.py COMMANDS --build OUT --tools TOOLS --core CORE --pictures FOLDER [NAME=VALUE ...]

The phone has to be on, with shell.sh. Everything in the pictures is the ROM's own: the framework, the app with its
resources, the fonts. The page runs in the rights of Settings, so SELinux says no where it would on a phone. COMMANDS is a
file with one command a line, page/Page.java has the list:

    until OFFER 60
    draw offer
    tap Download and install
    until READY|FAILED 900
    draw ready

OUT, TOOLS and CORE are the folders of afterlife/build.py --page. With --new the page that was just built there and
afterlife/update.sh lie over those in the ROM, so a change of them shows in 20 seconds without a new image. --server is a folder for
over_the_air.py serve: the page then takes its lists from there. NAME=VALUE changes the look (night=1, lang=pt-BR,
font=1.3, height=3000) or opens another category of Afterlife (cat=apps).
"""
import argparse
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / 'afterlife')]
import build  # noqa: E402
import shell  # noqa: E402

UPDATES = 'com.deathui.afterlife.settings.UpdatesFragment'
SERVER = 'https://10.0.2.2:8443/main/'
PLACE, DATA = '/mnt/test', '/data/user_de/0/com.android.settings'


def program(name, stubs, args, folder):
    """One of the two Java files as a dex. The stubs are the classes that the program may use, from build.py."""
    classes = folder / name
    subprocess.run(['javac', '-nowarn', '-Xlint:none', '--release', '17', '-cp', args.build / stubs, '-d', classes,
                    HERE / f'page/{name}.java'], check=True, stderr=subprocess.PIPE)
    output = folder / f'{name}.zip'
    libraries = [args.build / stubs, args.build / 'page/fwstubs.jar', args.core / 'core-oj.jar']
    subprocess.run(['java', '-cp', build.r8_jar(args.tools), 'com.android.tools.r8.D8', '--min-api', '36', '--output', output,
                    *(word for library in libraries for word in ('--lib', library)), *sorted(classes.rglob('*.class'))],
                   check=True, stderr=subprocess.PIPE)
    return zipfile.ZipFile(output).read('classes.dex')


def assets():
    """Our pictures and sounds, laid out as in the app."""
    with tempfile.TemporaryFile() as file:
        with zipfile.ZipFile(file, 'w') as archive:
            for asset in sorted((HERE.parent / 'afterlife/assets').iterdir()):
                archive.write(asset, f'assets/afterlife/{asset.name}')
        file.seek(0)
        return file.read()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('commands', type=Path)
    parser.add_argument('look', nargs='*', metavar='NAME=VALUE')
    parser.add_argument('--build', type=Path, required=True, help='the --out folder of build.py --page')
    parser.add_argument('--tools', type=Path, required=True)
    parser.add_argument('--core', type=Path, required=True)
    parser.add_argument('--pictures', type=Path, required=True, help='folder for the pictures')
    parser.add_argument('--page', default=UPDATES, help='class of the page (default: %(default)s)')
    parser.add_argument('--new', action='store_true', help='with the page of --build instead of the one in the ROM')
    parser.add_argument('--server', type=Path, help='folder of over_the_air.py')
    parser.add_argument('--seconds', type=int, default=120)
    args = parser.parse_args()

    files = {'commands': args.commands.read_bytes()}
    with tempfile.TemporaryDirectory() as folder:
        files['page.dex'] = program('Page', 'page/fwstubs.jar', args, Path(folder))
        files['settings.dex'] = program('SettingsPage', 'apphooks/secstubs.jar', args, Path(folder))
    dex, look, server = [f'{PLACE}/settings.dex'], list(args.look), ''
    if args.new:
        files['new.dex'] = (args.build / 'page/dex/classes.dex').read_bytes()
        files['hooks.dex'] = (args.build / 'apphooks/dex/classes.dex').read_bytes()
        files['assets.zip'] = assets()
        files['update.sh'] = (HERE.parent / 'afterlife/update.sh').read_bytes()
        dex[:0] = [f'{PLACE}/new.dex', f'{PLACE}/hooks.dex']
        look.append(f'assets={PLACE}/assets.zip')
    if args.server:
        root, = (args.server / 'cacerts').iterdir()
        files['root.crt'] = root.read_bytes()
        server = f'{SERVER} {root.name}'
    for name, data in files.items():
        shell.put(data, f'{PLACE}/{name}')
    shell.run(f'set -- {server}\n' + (HERE / 'page.sh').read_text())
    program_line = ' '.join([f'CLASSPATH={PLACE}/page.dex exec app_process64 /system/bin Page page={args.page}',
                             f'dex={":".join(dex)} data={DATA} out={DATA}/pictures commands={PLACE}/commands', *look])
    said = shell.run(f"/data/adb/ksu/bin/su -Z u:r:system_app:s0 1000 -c 'cd /; {program_line} < /dev/null' 2>&1 | "
                     "grep --line-buffered '^page: '", args.seconds)
    args.pictures.mkdir(parents=True, exist_ok=True)
    for line in said.splitlines():
        if line.startswith('page: drawn '):
            name = line.split()[-1] + '.png'
            (args.pictures / name).write_bytes(shell.get(f'{DATA}/pictures/{name}'))
    if not said.rstrip().endswith('page: done'):
        sys.exit(1)


if __name__ == '__main__':
    main()
