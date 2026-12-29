#!/usr/bin/env python3
"""Write synthetic singing and brass, clean and with crackle added.

usage: make_voices.py OUTDIR

Both have a natural impulse in every period: the vocal folds snapping shut, and the steep wave
front of a loud horn. That makes them the hardest test for click detection, which must leave them
alone. Only the standard library is used.
"""
import math
import random
import sys
import wave
from array import array
from pathlib import Path

RATE = 44100
SECONDS = 12
BED = 0.0005        # RMS of the noise every real recording has
CRACKLE = 60        # impulses a second in the damaged copies


def voice(rng):
    """Glottal pulses (Rosenberg's shape, differentiated) through five formants a vowel."""
    vowels = [(730, 1090, 2440, 3400, 4500), (270, 2290, 3010, 3600, 4600), (570, 840, 2410, 3300, 4400)]
    widths = (80, 90, 120, 180, 250)
    n = RATE * SECONDS
    out = [0.0] * n
    note_len = RATE * 3 // 4
    state = [[0.0, 0.0] for _ in widths]
    phase = 0.0
    for i in range(n):
        note = i // note_len
        if i % note_len == 0:
            f0 = 130 * 2 ** (rng.randrange(18) / 12)
            formants = vowels[note % 3]
            coef = []
            for f, w in zip(formants, widths):
                r = math.exp(-math.pi * w / RATE)
                coef.append((2 * r * math.cos(2 * math.pi * f / RATE), -r * r))
            gains = [(1 - a - b) for a, b in coef]
        t = (i % note_len) / RATE
        f = f0 * (1 + 0.006 * math.sin(2 * math.pi * 5.5 * t))
        phase = (phase + f / RATE) % 1.0
        if phase < 0.4:
            pulse = math.sin(math.pi * phase / 0.4) * 0.5
        elif phase < 0.56:
            pulse = -math.sin(math.pi / 2 * (phase - 0.4) / 0.16)
        else:
            pulse = 0.0
        level = min(t / 0.05, 1.0) * min((note_len / RATE - t) / 0.08, 1.0)
        v = level * (pulse + 0.01 * rng.gauss(0, 1))
        for (a, b), g, s in zip(coef, gains, state):
            y = g * v + a * s[0] + b * s[1]
            s[1], s[0] = s[0], y
            v = y
        out[i] = v
    return out


def brass(rng):
    """Harmonics that line up into a steep front once a period, brighter when louder."""
    n = RATE * SECONDS
    out = [0.0] * n
    note_len = RATE // 2
    for start in range(0, n, note_len):
        f0 = 116.5 * 2 ** (rng.randrange(20) / 12)
        for h in range(1, int(12000 / f0)):
            for i in range(note_len):
                t = i / RATE
                level = min(t / 0.03, 1.0) * min((note_len - i) / RATE / 0.05, 1.0) * (0.6 + 0.4 * math.exp(-6 * t))
                out[start + i] += level / h * math.exp(-h * f0 / (5000 * level + 200)) * math.sin(2 * math.pi * f0 * h * t)
    return out


def write(path, x):
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes(array("h", (max(-32768, min(32767, round(v * 32767))) for v in x)).tobytes())


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for name, make in (("voice", voice), ("brass", brass)):
        rng = random.Random(7)
        x = make(rng)
        gain = 0.4 / max(map(abs, x))
        clean = [gain * v + rng.gauss(0, BED) for v in x]
        write(out / f"{name}_clean.wav", clean)
        for _ in range(CRACKLE * SECONDS):
            at = rng.randrange(len(clean) - 3)
            size = rng.uniform(0.02, 0.15) * rng.choice((-1, 1))
            for k in range(rng.randrange(1, 4)):
                clean[at + k] += size * (1 if k == 0 else rng.uniform(-0.6, 0.6))
        write(out / f"{name}_crackle.wav", clean)


main()
