#!/usr/bin/env python3
"""Write clean stereo recordings and damaged copies with known faults.

damaged.wav has clicks, hum, hiss and an offset. worn.wav has crackle, hiss and wow, starts with
a second of noise alone, and carries a pilot tone to correct the wow by.

usage: make_fixture.py OUTDIR

Independent of the Blood code on purpose: it says what `moroi analyze` should find.
Only the standard library is used.
"""
import json
import math
import random
import struct
import sys
import wave
from pathlib import Path

RATE = 44100
SECONDS = 20
CLICKS = 60          # one in every third of a second
HUM = 0.01           # 50 Hz amplitude; 100 Hz at half and 150 Hz at a third of it
HISS = 0.003         # RMS
DC = 0.01

LEAD_IN = 1.0        # seconds before the music of the worn recording
PILOT = (15000, 0.01)  # Hz, amplitude
WOW = (0.55, 0.003)  # Hz, peak speed error: a 33 rpm disc with its hole off centre
CRACKLE = 100        # impulses a second
WORN_HISS = 0.005    # RMS


def attack(i):
    """A smooth 2 ms onset. A linear ramp ends in a corner, which is itself a small impulse."""
    return 0.5 - 0.5 * math.cos(math.pi * min(i / 90, 1.0))


def music(rng):
    n = RATE * SECONDS
    out = [0.0] * n
    gap = RATE // 4
    for start in range(0, n, gap):
        f0 = 110 * 2 ** (rng.randrange(36) / 12)
        partials = [(2 * math.pi * f0 * h / RATE, math.exp(-(3 + h) / RATE), 0.15 / h) for h in range(1, 7)]
        for w, decay, amp in partials:
            for i in range(min(3 * gap, n - start)):
                out[start + i] += attack(i) * amp * math.sin(w * i)
                amp *= decay
    return out


def worn_music(rng, when):
    """Music and pilot tone, where sample i holds the original instant when(i), in samples."""
    n = RATE * SECONDS
    times = [when(i) for i in range(n)]
    out = [PILOT[1] * math.sin(2 * math.pi * PILOT[0] * t / RATE) for t in times]
    gap = RATE // 4
    for start in range(int(LEAD_IN * RATE), n, gap):
        f0 = 110 * 2 ** (rng.randrange(36) / 12)
        for h in range(1, 7):
            w = 2 * math.pi * f0 * h / RATE
            for i in range(max(start - 100, 0), min(start + 3 * gap + 100, n)):
                t = times[i] - start
                if 0 <= t < 3 * gap:
                    out[i] += attack(t) * 0.15 / h * math.exp(-(3 + h) * t / RATE) * math.sin(w * t)
    return out


def write_worn(out):
    w = 2 * math.pi * WOW[0] / RATE
    clean = worn_music(random.Random(2), lambda i: i)
    bad = worn_music(random.Random(2), lambda i: i + WOW[1] / w * math.sin(w * i))
    rng = random.Random(3)
    write(out / "worn_clean.wav", clean, clean)
    sides = [[v + rng.gauss(0, WORN_HISS) for v in bad] for _ in range(2)]
    for side in sides:
        for _ in range(CRACKLE * SECONDS):
            side[rng.randrange(len(side))] += rng.uniform(0.02, 0.08) * rng.choice((-1, 1))
    write(out / "worn.wav", *sides)


def write(path, left, right):
    data = bytearray()
    for pair in zip(left, right):
        for v in pair:
            data += struct.pack("<h", max(-32768, min(32767, round(v * 32767))))
    with wave.open(str(path), "wb") as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes(bytes(data))


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(1)
    mid = music(rng)
    # A little dither-like noise, so the clean file is not digitally perfect.
    clean = [[v * g + rng.gauss(0, 3e-5) for v in mid] for g in (1.0, 0.9)]
    write(out / "clean.wav", *clean)

    bad = [[v + rng.gauss(0, HISS) + DC for v in side] for side in clean]
    for i in range(len(mid)):
        w = 2 * math.pi * 50 * i / RATE
        hum = HUM * (math.sin(w) + math.sin(2 * w) / 2 + math.sin(3 * w) / 3)
        bad[0][i] += hum
        bad[1][i] += hum
    slot = len(mid) // CLICKS
    for c in range(CLICKS):
        at = c * slot + rng.randrange(500, slot - 500)
        size = rng.uniform(0.15, 0.5) * rng.choice((-1, 1))
        length = rng.randrange(1, 25)
        for i in range(length):
            shape = 1.0 if i == 0 else rng.uniform(-1, 1) * math.exp(-3 * i / length)
            bad[0][at + i] += size * shape
            bad[1][at + i] += 0.8 * size * shape
    write(out / "damaged.wav", *bad)

    write_worn(out)
    hum_power = HUM ** 2 / 2 * (1 + 1 / 4 + 1 / 9)
    print(json.dumps({
        "clicks_per_minute": CLICKS * 60 / SECONDS,
        "hum_hz": 50,
        "hum_level_db": round(10 * math.log10(hum_power), 1),
        "noise_floor_db": round(20 * math.log10(HISS), 1),
        "dc_offset": DC,
    }))


main()
