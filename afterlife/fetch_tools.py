#!/usr/bin/env python3
"""Download the build tools that pins.json lists. A file with another hash is refused.

    fetch_tools.py FOLDER
"""
import hashlib
import json
import sys
import time
import urllib.request
from pathlib import Path

PINS = Path(__file__).resolve().parent / 'pins.json'
PAUSE = 5
# Google's copy of Maven Central. On 24 December 2026 the original answered 404 for guava, which it has, every other time.
CENTRAL, COPY = 'https://repo1.maven.org/maven2/', 'https://maven-central.storage-download.googleapis.com/maven2/'


def download(url, tries=3):
    places = [url]
    if url.startswith(CENTRAL):
        places.append(COPY + url.removeprefix(CENTRAL))
    for left in reversed(range(tries)):
        for place in places:
            try:
                with urllib.request.urlopen(place, timeout=60) as answer:
                    return answer.read()
            except OSError as error:
                last = error
        if left:
            time.sleep(PAUSE)
    raise last


def fetch(tools, folder):
    folder.mkdir(parents=True, exist_ok=True)
    for tool in tools:
        place = folder / tool['url'].rsplit('/', 1)[1]
        data = place.read_bytes() if place.exists() else download(tool['url'])
        found = hashlib.sha256(data).hexdigest()
        if found != tool['sha256']:
            raise ValueError(f'{place.name} has the hash {found}, and pins.json has {tool["sha256"]}')
        place.write_bytes(data)
        print(f'{found}  {place.name}')


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    fetch(json.loads(PINS.read_text())['tools'], Path(sys.argv[1]))
