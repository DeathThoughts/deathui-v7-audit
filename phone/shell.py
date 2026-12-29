#!/usr/bin/env python3
"""Work in a virtual phone that stays on (shell.sh, start.py --shell): a try takes seconds there instead of a new start.

    shell.py run [SECONDS] < script     runs it as root and prints what it says
    shell.py put FILE PLACE             copies a file into the phone, /mnt/test is there for that
    shell.py get PLACE FILE             copies one out of it
    shell.py off                        turns the phone off so that its disk loses nothing

PHONE_PORT is the port of start.py --shell, for more than one phone at a time.
"""
import os
import socket
import sys
import time
from pathlib import Path

ADDRESS = '127.0.0.1', int(os.environ.get('PHONE_PORT', 5555))
END = b'\n@@end '


def talk(script, data=b'', seconds=60, show=False):
    """What the phone answers. With show it is also printed as it comes."""
    said, printed, end = b'', 0, time.time() + seconds
    with socket.create_connection(ADDRESS, 5) as line:
        line.sendall(script.encode() + data)
        if data:
            line.shutdown(socket.SHUT_WR)
        line.settimeout(1)
        while time.time() < end:
            try:
                part = line.recv(1 << 16)
            except TimeoutError:
                continue
            if not part:
                break
            said += part
            if show:
                # Whole lines only, because the end can arrive in pieces.
                lines = said.replace(b'\r', b'').split(END)[0].splitlines(keepends=True)
                for one in lines[printed:]:
                    if one.endswith(b'\n') and not one.startswith(END.strip()):
                        print(one.decode(errors='replace'), end='', flush=True)
                        printed += 1
            if END in said and not data:
                break
    return said


def run(script, seconds=60, show=True):
    said = talk(f'{script}\necho; echo "@@end $?"; exit\n', seconds=seconds, show=show)
    if END not in said:
        raise TimeoutError(f'the phone was not done after {seconds} seconds')
    return said.replace(b'\r', b'').split(END)[0].decode(errors='replace')


def put(data, place):
    said = talk(f'head -c {len(data)} > {place}; stat -c %s {place}; exit\n', data)
    if said.split()[:1] != [str(len(data)).encode()]:
        raise OSError(f'{place} did not arrive: {said[:200]}')


def get(place):
    return talk(f'cat {place}; exit\n')


def main():
    command, *rest = sys.argv[1:] or ['']
    if command == 'run' and len(rest) < 2:
        run(sys.stdin.read(), int(rest[0]) if rest else 60)
    elif command == 'put' and len(rest) == 2:
        put(Path(rest[0]).read_bytes(), rest[1])
    elif command == 'get' and len(rest) == 2:
        Path(rest[1]).write_bytes(get(rest[0]))
    elif command == 'off':
        talk('. /metadata/test/functions.sh; finish "turned off"\n', seconds=15)
    else:
        sys.exit(__doc__)


if __name__ == '__main__':
    main()
