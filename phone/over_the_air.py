#!/usr/bin/env python3
"""Try updates on the virtual phone the way people would get them: over a network, and without root.

prepare makes the folder for disk.py --files. It takes a folder with packages of update.py, each in a folder of its own
and all signed with one key (update.py --key --certificate), and adds
  - Page.java, which asks the update engine for a package as a page in Settings would do it;
  - after-update.sh and the start script of the system with a service for it;
  - the certificates: the one of the packages, and a throwaway root for the server.
serve gives the packages to the phone like GitHub Releases: over https, first the address of another place, then the
part of the file that was asked for.

over-the-air.sh is what runs in the phone. docs/TESTING-WITHOUT-A-PHONE.md has the commands.
"""
import argparse
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import disk  # noqa: E402

SERVICE = '''
service after_update /mnt/over-the-air/after-update.sh
    user root
    group root
    disabled
    oneshot

on property:ota.warm_reset=1
    start after_update
'''
# Page.java only needs to know what these look like. The phone has the real ones.
STUBS = {'UpdateEngineCallback': '''package android.os;
public abstract class UpdateEngineCallback {
    public abstract void onStatusUpdate(int status, float percent);
    public abstract void onPayloadApplicationComplete(int code);
}''', 'UpdateEngine': '''package android.os;
public class UpdateEngine {
    public boolean bind(UpdateEngineCallback callback) { return false; }
    public void applyPayload(String address, long offset, long size, String[] headers) {}
}'''}


def run(*command):
    subprocess.run(command, check=True, capture_output=True)


def compile_page(r8, output):
    """Page.java as a file that Android can run."""
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        for name, text in STUBS.items():
            (work / f'{name}.java').write_text(text)
        run('javac', '-d', work / 'stubs', *work.glob('*.java'))
        run('javac', '--release', '11', '-cp', work / 'stubs', '-d', work / 'page', HERE / 'Page.java')
        run('java', '-cp', r8, 'com.android.tools.r8.D8', '--min-api', '34', '--lib', work / 'stubs', '--output', work,
            *(work / 'page').glob('*.class'))
        shutil.copy(work / 'classes.dex', output)


def server_certificate(root, folder):
    """A certificate for this computer as the phone sees it, and the root that signs it, as Android names it."""
    key, certificate = root / 'root.key', root / 'root.crt'
    run('openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-sha256', '-days', '365', '-subj',
        '/CN=Throwaway test root', '-addext', 'basicConstraints=critical,CA:TRUE', '-keyout', key, '-out', certificate)
    run('openssl', 'req', '-newkey', 'rsa:2048', '-nodes', '-subj', '/CN=10.0.2.2', '-keyout', root / 'server.key',
        '-out', root / 'server.csr')
    (root / 'server.ext').write_text('subjectAltName=IP:10.0.2.2\nbasicConstraints=CA:FALSE\n')
    run('openssl', 'x509', '-req', '-in', root / 'server.csr', '-CA', certificate, '-CAkey', key, '-CAcreateserial',
        '-days', '365', '-sha256', '-extfile', root / 'server.ext', '-out', root / 'server.crt')
    name = subprocess.run(['openssl', 'x509', '-in', certificate, '-noout', '-subject_hash_old'], check=True,
                          capture_output=True, text=True).stdout.strip()
    folder.mkdir()
    shutil.copy(certificate, folder / f'{name}.0')


def prepare(args):
    packages = sorted(file.parent for file in args.packages.glob('*/payload.bin'))
    if len({zipfile.ZipFile(package / 'otacerts.zip').read('update.x509.pem') for package in packages}) != 1:
        raise SystemExit('the packages have to be signed with one key')
    args.output.mkdir(parents=True)
    compile_page(args.r8, args.output / 'page.dex')
    server_certificate(args.packages, args.output / 'cacerts')
    for file, name in ((HERE / 'after-update.sh', 'after-update.sh'), (args.root_app, 'ksud'),
                       (packages[0] / 'otacerts.zip', 'otacerts.zip')):
        shutil.copy(file, args.output / name)
    with disk.mounted(args.system) as system:
        text = (system / 'system/etc/init/hw/init.rc').read_text()
    (args.output / 'init.rc').write_text(disk.start_script(text) + SERVICE)
    (args.output / 'system-size').write_text(str(args.system.stat().st_size))
    for package in packages:
        size = (package / 'payload.bin').stat().st_size
        (args.output / f'{package.name}.txt').write_text(f'{size}\n{(package / "headers").read_text()}')


class Releases(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    folder = None

    def answer(self, code, **headers):
        self.send_response(code)
        for name, value in headers.items():
            self.send_header(name.replace('_', '-'), str(value))
        self.end_headers()

    def do_GET(self):  # noqa: N802
        released = re.fullmatch(r'/releases/download/([\w-]+/payload\.bin)', self.path)
        if released:
            self.answer(302, Location=f'/asset/{released[1]}?signature=throwaway', Content_Length=0)
            return
        asset = re.fullmatch(r'/asset/([\w-]+/payload\.bin)\?signature=throwaway', self.path)
        file = self.folder / asset[1] if asset else None
        if not file or not file.is_file():
            self.answer(404, Content_Length=0)
            return
        size = file.stat().st_size
        asked = re.fullmatch(r'bytes=(\d+)-(\d*)', self.headers.get('Range', ''))
        start, end = (int(asked[1]), min(int(asked[2] or size), size - 1)) if asked else (0, size - 1)
        parts = {'Content_Range': f'bytes {start}-{end}/{size}'} if asked else {}
        self.answer(206 if asked else 200, Accept_Ranges='bytes', Content_Length=end - start + 1, **parts)
        with file.open('rb') as content:
            content.seek(start)
            while start <= end:
                data = content.read(min(1 << 18, end + 1 - start))
                self.wfile.write(data)
                start += len(data)


def server(folder, port):
    """Only for this computer. QEMU brings the phone here when it asks for 10.0.2.2."""
    result = ThreadingHTTPServer(('127.0.0.1', port), type('Handler', (Releases,), {'folder': folder}))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(folder / 'server.crt', folder / 'server.key')
    result.socket = context.wrap_socket(result.socket, server_side=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--packages', type=Path, required=True, help='folder with the packages of update.py')
    commands = parser.add_subparsers(dest='command', required=True)
    making = commands.add_parser('prepare')
    making.add_argument('--system', type=Path, required=True, help='the system image that the phone starts with')
    making.add_argument('--root-app', type=Path, required=True, help='libksud.so of the root app that fits the kernel; '
                                                                     'only the test needs it, to take the rights')
    making.add_argument('--r8', type=Path, required=True, help='r8.jar, see afterlife/pins.json')
    making.add_argument('--output', type=Path, required=True, help='new folder, for disk.py --files')
    commands.add_parser('serve')
    args = parser.parse_args()
    if args.command == 'prepare':
        prepare(args)
    else:
        server(args.packages.resolve(), 8443).serve_forever()


if __name__ == '__main__':
    main()
