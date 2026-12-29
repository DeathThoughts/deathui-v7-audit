#!/usr/bin/env python3
"""Give the virtual phone the lists and packages of pack/make_channel.py, as GitHub would do it.

    over_the_air.py FOLDER

GitHub Releases answers with the address of another place first, and there it gives the part of the file that was asked
for. All of it is https, with a throwaway certificate that is made in FOLDER at the first time. For the phone this computer
is https://10.0.2.2:8443, and page.py --server FOLDER makes the ROM trust the certificate and look for its lists there.
"""
import re
import shutil
import ssl
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def run(*command):
    subprocess.run(command, check=True, capture_output=True)


def certificates(root):
    """One for this computer as the phone sees it, and the root that signs it, in cacerts as Android names it."""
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
    (root / 'cacerts').mkdir()
    shutil.copy(certificate, root / f'cacerts/{name}.0')


class Releases(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    folder = None

    def answer(self, code, **headers):
        self.send_response(code)
        for name, value in headers.items():
            self.send_header(name.replace('_', '-'), str(value))
        self.end_headers()

    def do_GET(self):  # noqa: N802
        name = r'((?:[\w-]+/)?[\w-]+\.bin)'
        released = re.fullmatch(f'/releases/download/{name}', self.path)
        if released:
            self.answer(302, Location=f'/asset/{released[1]}?signature=throwaway', Content_Length=0)
            return
        asset = re.fullmatch(fr'/asset/{name}\?signature=throwaway|/main/((?:stable|experimental)\.txt)', self.path)
        file = self.folder / (asset[1] or asset[2]) if asset else None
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
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    folder = Path(sys.argv[1]).resolve()
    if not (folder / 'cacerts').is_dir():
        certificates(folder)
    server(folder, 8443).serve_forever()


if __name__ == '__main__':
    main()
