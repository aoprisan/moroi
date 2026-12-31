#!/usr/bin/env python3
"""Count the clicks that moroi finds, misses and imagines, for each preset and kind of music.

usage: check_clicks.py [--noise DIR] [--music DIR] [--most N] [--presets NAMES] [--baseline FILE] [--save FILE]

Clean music and noise are mixed, so that the truth is known. DIR holds WAV files of 16 or 24 bits; a kind of music is
what comes before the first "-" in a file name. --most takes at most N files
of noise with each kind. A number among the presets is a threshold. Without folders both are synthetic. Needs numpy and build/detect.

The truth comes from the noise alone, before the music covers it, by a plain rule that shares nothing with moroi:
impulses in what lies above 2 kHz, measured against its local median. One counts as found or missed if it is at least
10 deviations strong and stands 12 dB above the music around it, so that it can be heard. A detection is false if there
is not even an impulse of 5 deviations. What lies between counts neither way.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

RATE = 44100
SECONDS = 20
PRESETS = {"tape": 20.0, "vinyl": 6.0, "shellac": 3.5}   # The lowest threshold that each preset searches with.
LEVELS = (30, 15)            # Music over hiss in dB: a good disc and a poor one.
SLACK = 0.02                 # How much worse a rate may get, and a false click every two minutes, before this fails.


def read(path):
    d = path.read_bytes()
    at, form, data = 12, None, None
    while at + 8 <= len(d):
        size = int.from_bytes(d[at + 4:at + 8], "little")
        if d[at:at + 4] == b"fmt ":
            form = d[at + 8:at + 8 + size]
        elif d[at:at + 4] == b"data":
            data = d[at + 8:at + 8 + size]
        at += 8 + size + size % 2
    if form is None or data is None:
        sys.exit(f"{path}: not a WAV file")
    channels, rate, width = (int.from_bytes(form[a:b], "little") for a, b in ((2, 4), (4, 8), (14, 16)))
    if width not in (16, 24) or rate != RATE:
        sys.exit(f"{path}: must have 16 or 24 bits and {RATE} Hz")
    step = width // 8
    raw = np.frombuffer(data[:len(data) // (step * channels) * step * channels], np.uint8).reshape(-1, channels, step)[:, 0]
    x = np.zeros(len(raw), np.int32)
    for b in range(step):
        x |= raw[:, b].astype(np.int32) << (8 * (b + 4 - step))
    return x / 2.0 ** 31


def write(path, x):
    body = np.round(np.clip(x, -1, 1) * 32767).astype("<i2").tobytes()
    head = b"RIFF" + (36 + len(body)).to_bytes(4, "little") + b"WAVEfmt " + (16).to_bytes(4, "little")
    head += b"".join(v.to_bytes(n, "little") for v, n in ((1, 2), (1, 2), (RATE, 4), (2 * RATE, 4), (2, 2), (16, 2)))
    path.write_bytes(head + b"data" + len(body).to_bytes(4, "little") + body)


def treble(x):
    """What lies above 2 kHz, with a soft edge that does not ring."""
    f = np.fft.rfftfreq(len(x), 1 / RATE)
    return np.fft.irfft(np.fft.rfft(x) * (1 - np.exp(-(f / 2000) ** 2)), len(x))


def local(x, how, ms):
    """`how` of the magnitude in pieces of `ms`, one value for each sample."""
    n = RATE * ms // 1000
    pieces = np.abs(np.pad(x, (0, -len(x) % n), "edge")).reshape(-1, n)
    return np.repeat(how(pieces, axis=1), n)[:len(x)]


def impulses(noise, least):
    """[start, end) of each run in which the treble of the noise exceeds `least` deviations. Runs 0.5 ms apart are one."""
    t = np.abs(treble(noise))
    at = np.flatnonzero(t > least * 1.4826 * np.maximum(local(treble(noise), np.median, 100), 1e-7))
    if len(at) == 0:
        return []
    cut = np.flatnonzero(np.diff(at) > RATE // 2000)
    return list(zip(at[np.r_[0, cut + 1]], at[np.r_[cut, len(at) - 1]] + 1))


def made_noise(rng):
    """Hiss with rumble under it, and clicks whose sizes spread as widely as those of a real disc."""
    n = RATE * SECONDS
    hiss = rng.normal(0, 1, n)
    x = hiss + 4 * np.convolve(rng.normal(0, 1, n), np.exp(-np.arange(400) / 80.0) / 9, "same")
    for at in np.flatnonzero(rng.random(n - 200) < 12 / RATE):
        size = 12 * rng.lognormal(0, 1) * rng.choice((-1, 1))
        length = rng.integers(2, 40)
        x[at:at + length] += size * np.exp(-3 * np.arange(length) / length) * np.cos(rng.uniform(0.1, 2.5) * np.arange(length))
    return x


def made_music(rng):
    here = Path(__file__).parent
    out = {}
    with tempfile.TemporaryDirectory() as d:
        subprocess.run([sys.executable, here / "make_voices.py", d], check=True)
        subprocess.run([sys.executable, here / "make_fixture.py", d], check=True, stdout=subprocess.DEVNULL)
        for kind, name in (("voice", "voice_clean"), ("brass", "brass_clean"), ("plucked", "clean")):
            out[kind] = [read(Path(d) / f"{name}.wav")]
    drums = 0.05 * out["plucked"][0]
    for at in range(RATE // 4, len(drums) - RATE, RATE // 2):
        t = np.arange(RATE // 2)
        s = t / RATE
        drums[at:at + len(t)] += 0.5 * np.sin(2 * np.pi * 190 * s) * np.exp(-18 * s) + 0.1 * rng.normal(0, 1, len(t)) * np.exp(-25 * s)
        drums[at:at + 8] += np.array([.6, -.5, .4, -.35, .3, -.2, .1, -.05])
    out["drums"] = [drums]
    return out


def folder(path):
    files = sorted(Path(path).glob("*.wav"))
    if not files:
        sys.exit(f"{path}: no WAV files")
    return files


def judge(music, noise, found):
    """Clicks that should be found, how many were, and false ones."""
    n = len(music)
    around = local(treble(music), lambda p, axis: np.sqrt(np.mean(p ** 2, axis=axis)), 10)
    marked = np.zeros(n + 1, np.int64)
    for start, length in found:
        marked[start:start + length] = 1
    total = np.r_[0, np.cumsum(marked)]
    loud = np.abs(treble(noise))
    wanted = [(a, b) for a, b in impulses(noise, 10) if (loud[a:b] > 4 * around[a:b]).any()]
    hits = sum(total[min(b + 5, n)] > total[max(a - 5, 0)] for a, b in wanted)
    any_ = np.zeros(n + 1, np.int64)
    for a, b in impulses(noise, 5):
        any_[max(a - 20, 0):b + 20] = 1
    any_ = np.r_[0, np.cumsum(any_)]
    false = sum(any_[min(s + l, n)] == any_[s] for s, l in found)
    return len(wanted), int(hits), int(false), n / RATE / 60


def main():
    p = argparse.ArgumentParser()
    for name in ("noise", "music", "baseline", "save"):
        p.add_argument("--" + name)
    p.add_argument("--most", type=int, default=10 ** 9)
    p.add_argument("--presets", default=",".join(PRESETS))
    o = p.parse_args()
    presets = o.presets.split(",")
    rng = np.random.default_rng(6)
    noises = [read(f) for f in folder(o.noise)] if o.noise else [made_noise(rng) for _ in range(2)]
    if o.music:
        music = {}
        for f in folder(o.music):
            music.setdefault(f.stem.split("-")[0], []).append(read(f))
    else:
        music = made_music(rng)

    cases = []
    with tempfile.TemporaryDirectory() as d:
        for kind, pieces in sorted(music.items()):
            for level in LEVELS:
                for i in range(min(o.most, max(len(pieces), len(noises)))):
                    x, y = pieces[i % len(pieces)], noises[i % len(noises)]
                    n = min(len(x), len(y), RATE * SECONDS)
                    x, y = x[:n], y[:n]
                    x = x * 0.1 / np.sqrt(np.mean(x ** 2))
                    # The level of the noise is that of its hiss. Its clicks would say more about themselves.
                    y = y * 0.1 * 10 ** (-level / 20) / (1.4826 * np.median(np.abs(y - np.median(y))) + 1e-9)
                    mix = x + y
                    y = y * min(1, 0.99 / np.abs(mix).max())
                    x = x * min(1, 0.99 / np.abs(mix).max())
                    write(Path(d) / f"{len(cases)}.wav", x + y)
                    cases.append((kind, level, x, y))

        def search(job):
            preset, share = job
            names = [f"{d}/{i}.wav" for i in share]
            text = subprocess.run(["build/detect", str(PRESETS.get(preset, preset)), *names], check=True, capture_output=True, text=True).stdout
            found = [[] for _ in share]
            for line in text.splitlines():
                f, start, length = map(int, line.split()[:3])
                found[f].append((start, length))
            return [((preset, *cases[i][:2]), judge(*cases[i][2:], f)) for i, f in zip(share, found)]

        table = {}
        with ThreadPoolExecutor(os.cpu_count()) as pool:
            for parts in pool.map(search, [(s, range(i, min(i + 8, len(cases)))) for s in presets for i in range(0, len(cases), 8)]):
                for key, part in parts:
                    table[key] = [a + b for a, b in zip(table.get(key, (0, 0, 0, 0)), part)]

    result = {}
    print("| Preset | Music | Over noise | Clicks | Found | Missed | False a minute |\n|---|---|---|---|---|---|---|")
    for (preset, kind, level), (wanted, hits, false, minutes) in table.items():
        rate = hits / wanted if wanted else 1.0
        result[f"{preset} {kind} {level}"] = [round(rate, 4), round(false / minutes, 2)]
        print(f"| {preset} | {kind} | {level} dB | {wanted} | {100 * rate:.1f}% | {wanted - hits} | {false / minutes:.1f} |")
    if o.save:
        Path(o.save).write_text(json.dumps(result, indent=1) + "\n")
    if o.baseline:
        before = json.loads(Path(o.baseline).read_text())
        if before.keys() != result.keys():
            sys.exit("the cases are not those of the baseline")
        worse = [f"{k}: found {a[0]:.3f}, was {b[0]:.3f}; false {a[1]}, was {b[1]}"
                 for k, a in result.items() for b in [before[k]] if a[0] < b[0] - SLACK or a[1] > b[1] * (1 + SLACK) + 0.5]
        if worse:
            sys.exit("worse than the baseline:\n" + "\n".join(worse))


main()
