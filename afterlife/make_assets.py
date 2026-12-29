#!/usr/bin/env python3
"""Draw the icon and the mist, and make the boot sound of Afterlife. build.py puts everything in assets/ into the Settings app.

The files are in the repository, so a build does not need this script. It is here to show that they are ours: nothing
was downloaded or taken from Samsung. mist.webp is behind the card of the Updates page. banner.png is the picture that the
owner chose: the same kind of mist, and the name in the Inter font (SIL Open Font License). Give a bigger picture as BANNER
to replace it.

Usage: make_assets.py [--out DIR] [BANNER]   (needs Pillow and NumPy; --out defaults to afterlife/assets)
"""
import argparse
import math
import struct
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

BANNER_SIZE = (1080, 486)   # as wide as the screen of the A55
MIST_SIZE, MIST_SEED = (1080, 990), 77
# How the mist gets its colour, from thin to thick.
MIST_COLOURS = ((0, (4, 3, 8)), (0.12, (17, 8, 36)), (0.32, (52, 20, 104)), (0.55, (98, 44, 178)), (0.80, (150, 88, 236)),
                (1.0, (198, 156, 255)))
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


def noise(rng, width, height, cells, octaves=6, gain=0.55):
    """Soft spots of many sizes, from 0 to 1. cells is how many of the largest fit into the width."""
    total, loud, result = 0, 1.0, np.zeros((height, width), np.float32)
    for octave in range(octaves):
        across = max(2, int(cells * 2 ** octave))
        down = max(2, int(cells * 2 ** octave * height / width))
        grid = Image.fromarray(rng.random((down + 3, across + 3), dtype=np.float32))
        big = grid.resize((int(width * (across + 3) / across), int(height * (down + 3) / down)), Image.BICUBIC)
        x, y = int(width / across), int(height / down)
        result += loud * np.asarray(big)[y:y + height, x:x + width]
        total += loud
        loud *= gain
    return result / total


def sample(picture, x, y):
    """The picture at places between its points."""
    height, width = picture.shape
    x, y = np.clip(x, 0, width - 1.001), np.clip(y, 0, height - 1.001)
    left, top = x.astype(int), y.astype(int)
    right, low = x - left, y - top
    return ((picture[top, left] * (1 - right) + picture[top, left + 1] * right) * (1 - low)
            + (picture[top + 1, left] * (1 - right) + picture[top + 1, left + 1] * right) * low)


def smooth(start, end, x):
    t = np.clip((x - start) / (end - start), 0, 1)
    return t * t * (3 - 2 * t)


def mist(out):
    """Purple smoke on black: noise, bent by more noise, and thinner behind the drawing and the words."""
    w, h = MIST_SIZE
    rng = np.random.default_rng(MIST_SEED)
    edge = w // 4
    wide, high = w + 2 * edge, h + 2 * edge
    y, x = np.mgrid[0:high, 0:wide].astype(np.float32)

    def field(cells, octaves=6):
        return noise(rng, wide, high, cells, octaves) - 0.5

    # Bend the noise twice, so that it curls like smoke.
    first, second = field(4), field(4)
    bent_x, bent_y = x + first * 0.42 * w, y + second * 0.30 * w
    first, second = field(5), field(5)
    first, second = sample(first, bent_x, bent_y), sample(second, bent_x, bent_y)
    base = sample(field(4, 8) + 0.5, x + first * 0.62 * w, y + second * 0.40 * w)
    threads = 1 - np.abs(sample(field(6, 7), x + second * 0.5 * w, y + first * 0.5 * w)) * 5.0
    middle = np.s_[edge:edge + h, edge:edge + w]
    base, threads = base[middle], np.clip(threads[middle], 0, 1)
    down, across = np.mgrid[0:h, 0:w].astype(np.float32)
    across, down = across / w, down / h
    smoke = smooth(0.36, 0.70, base) * 0.72 + smooth(0.45, 1.0, threads) * smooth(0.34, 0.6, base) * 0.38
    side = smooth(0.16, 0.5, np.abs(across - 0.5))
    ground = 0.16 + 0.80 * smooth(0.50, 1.10, down) * (0.45 + 0.55 * side) + 0.42 * side * smooth(-0.1, 0.8, down)
    glow = np.exp(-(((across - 0.5) / 0.20) ** 2 + ((down - 0.38) / 0.40) ** 2))
    thick = np.clip(smoke * ground, 0, 1.0)
    places, colours = zip(*MIST_COLOURS)
    picture = np.stack([np.interp(thick, places, part) for part in zip(*colours)], -1)
    picture += (glow * 0.62)[..., None] * np.array([46, 18, 92], np.float32)
    picture *= (0.45 + 0.55 * smooth(-0.04, 0.22, across) * smooth(-0.04, 0.22, 1 - across))[..., None]
    picture += rng.normal(0, 1.2, picture.shape)  # a little grain, against bands in the dark
    Image.fromarray(np.clip(picture, 0, 255).astype(np.uint8)).save(out / 'mist.webp', quality=92, method=6)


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
    mist(given.out)
    if given.source:
        banner(given.source, given.out)
