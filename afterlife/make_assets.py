#!/usr/bin/env python3
"""Draw the icon and make the boot sound of Afterlife. build.py puts everything in assets/ into the Settings app.

The files are in the repository, so a build does not need this script. It is here to show that they are ours: nothing
was downloaded or taken from Samsung. banner.png is the picture that the owner chose, drawn by a script as well: noise
bent into mist, and the name in the Inter font (SIL Open Font License). Give a bigger picture as BANNER to replace it.

Usage: make_assets.py [--out DIR] [BANNER]   (needs Pillow; --out defaults to afterlife/assets)
"""
import argparse
import math
import struct
import wave
from pathlib import Path

from PIL import Image, ImageDraw

BANNER_SIZE = (1080, 486)   # as wide as the screen of the A55
ICON_SIZE = 156             # 26 dp, twice as large as on the A55
RATE = 44100

# Start (s), frequency (Hz), loudness, time to fade to a third (s).
BELLS = ((0.30, 587.33, 0.50, 0.55), (0.52, 880.00, 0.42, 0.60), (0.74, 1174.66, 0.36, 0.75), (0.74, 739.99, 0.22, 0.75))
OVERTONES = ((1.0, 1.0), (2.0, 0.30), (3.01, 0.13), (4.17, 0.06))
PAD = ((146.83, 0.20), (220.00, 0.16), (293.66, 0.13), (440.00, 0.05))
SECONDS = 2.6


def sound(out):
    """A low chord that swells and three bells on top of it, about two and a half seconds."""
    samples = []
    for i in range(int(SECONDS * RATE)):
        t = i / RATE
        swell = min(1.0, t / 0.9) ** 2 * min(1.0, (SECONDS - t) / 1.4) ** 2
        value = swell * sum(loud * math.sin(2 * math.pi * f * t) for f, loud in PAD)
        for start, f, loud, fade in BELLS:
            if t < start:
                continue
            age = t - start
            strike = min(1.0, age / 0.006) * loud
            value += strike * sum(part * math.exp(-age * ratio ** 0.7 / fade) * math.sin(2 * math.pi * f * ratio * age) for ratio, part in OVERTONES)
        samples.append(value * min(1.0, (SECONDS - t) / 0.5))
    loudest = max(map(abs, samples))
    with wave.open(str(out / 'start.wav'), 'wb') as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(RATE)
        wav.writeframes(b''.join(struct.pack('<h', round(s / loudest * 0.6 * 32767)) for s in samples))


def icon(out):
    """A small ghost with a halo on a purple disc, in the style of the other icons of Settings."""
    n = ICON_SIZE * 8
    u = n / 104
    disc = Image.new('RGB', (n, n))
    pen = ImageDraw.Draw(disc)
    for y in range(n):
        k = y / n
        pen.line([(0, y), (n, y)], fill=tuple(round(a + (b - a) * k) for a, b in zip((139, 92, 246), (88, 40, 190))))
    shape = Image.new('L', (n, n), 0)
    pen = ImageDraw.Draw(shape)
    pen.ellipse([33 * u, 19 * u, 71 * u, 33 * u], fill=255)            # halo
    pen.ellipse([38.5 * u, 23 * u, 65.5 * u, 29 * u], fill=0)
    pen.pieslice([32 * u, 38 * u, 72 * u, 78 * u], 180, 360, fill=255)  # head
    pen.rectangle([32 * u, 57.5 * u, 72 * u, 78 * u], fill=255)
    for i in range(3):                                                  # hem
        left = (32 + i * 40 / 3) * u
        pen.ellipse([left, 71 * u, left + 40 / 3 * u, 85 * u], fill=255)
    for x in (44.5, 59.5):                                              # eyes
        pen.ellipse([(x - 3.4) * u, 55 * u, (x + 3.4) * u, 64 * u], fill=0)
    disc.paste((255, 255, 255), (0, 0), shape)
    edge = Image.new('L', (n, n), 0)
    ImageDraw.Draw(edge).ellipse([0, 0, n - 1, n - 1], fill=255)
    disc.putalpha(edge)
    disc.resize((ICON_SIZE, ICON_SIZE), Image.LANCZOS).save(out / 'icon.png', optimize=True)


def banner(source, out):
    Image.open(source).convert('RGB').resize(BANNER_SIZE, Image.LANCZOS).save(out / 'banner.png', optimize=True)


if __name__ == '__main__':
    ask = argparse.ArgumentParser()
    ask.add_argument('--out', type=Path, default=Path(__file__).resolve().parent / 'assets')
    ask.add_argument('source', nargs='?', help='a bigger banner to scale in place of the committed one')
    given = ask.parse_args()
    given.out.mkdir(parents=True, exist_ok=True)
    sound(given.out)
    icon(given.out)
    if given.source:
        banner(given.source, given.out)
