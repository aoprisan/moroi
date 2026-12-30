#!/usr/bin/env python3
"""Compares the MP3 decoder of moroi-codecs with FFmpeg and mpg123: check_mp3.py FIXTURES

Needs build/decode, ffmpeg with libmp3lame, mpg123 and numpy. FIXTURES is what make_fixture.py wrote.
"""
import random
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from random_mp3 import build

DECODE = Path(__file__).resolve().parent.parent / "build/decode"
RATES = [44100, 48000, 32000, 22050, 24000, 16000, 11025, 12000, 8000]


def run(*args):
    return subprocess.run([str(a) for a in args], capture_output=True)


def floats(raw):
    return np.frombuffer(raw, "<f4").astype(float)


def ours(files):
    """Decodes all of them in one go. The process must survive every file."""
    pairs = [x for f in files for x in (f, f.with_suffix(".raw"))]
    done = run(DECODE, *pairs)
    assert done.returncode == 0, done.stderr.decode()[-800:]
    return [line.split(None, 4) for line in done.stderr.decode().splitlines()]


def ffmpeg(file):
    return floats(run("ffmpeg", "-v", "error", "-c:a", "mp3float", "-i", file, "-f", "f32le", "-").stdout)


def mpg123(file, channels):
    layout = "-m" if channels == 1 else "--stereo"
    return floats(run("mpg123", "-q", "-e", "f32", "--no-gapless", layout, "-s", file).stdout)


def encoders(folder, fixtures, pool):
    """Files made by LAME: the same length and the same samples as FFmpeg."""
    jobs = []
    for rate in RATES:
        speeds = (64, 128, 320) if rate >= 32000 else (32, 64, 160) if rate >= 16000 else (16, 48)
        jobs += [(f"{rate}-{k}", ["-b:a", f"{k}k", "-ar", rate]) for k in speeds]
    jobs += [(f"mono-{r}", ["-ac", "1", "-ar", r]) for r in (44100, 22050, 8000)]
    jobs += [(f"vbr-{q}", ["-q:a", q]) for q in (0, 5, 9)]
    jobs += [("apart", ["-joint_stereo", 0]), ("no-tag", ["-write_xing", 0]), ("no-reserve", ["-reservoir", 0])]
    jobs += [("tags", ["-metadata", "title=A side", "-write_id3v1", 1])]
    files = [folder / f"{name}.mp3" for name, _ in jobs]

    def make(job):
        name, options = job
        source = fixtures / ("damaged.wav" if len(name) % 2 else "worn.wav")
        made = run("ffmpeg", "-v", "error", "-y", "-t", "6", "-i", source, "-c:a", "libmp3lame", *options, folder / f"{name}.mp3")
        assert made.returncode == 0, made.stderr.decode()

    list(pool.map(make, jobs))
    facts = ours(files)
    worst = 0.0
    for file, fact, want in zip(files, facts, pool.map(ffmpeg, files)):
        got = floats(file.with_suffix(".raw").read_bytes())
        assert fact[3] == "0", (file.name, fact)
        assert len(got) == len(want), (file.name, len(got), len(want))
        worst = max(worst, np.abs(got - want).max())
    assert worst < 1e-5, worst
    print(f"ok  {len(files)} files made by LAME decode like FFmpeg does: at most {20 * np.log10(worst):.0f} dB apart")


def unusual(folder, pool):
    """Random files with rare features. The others do not agree on all of these, so where they do, that counts."""
    kinds = {
        "mono": dict(mode=3, mixed_ok=False),
        "borrow": dict(mode=0, mixed_ok=False, reservoir=True),
        "sides": dict(mode=1, mixed_ok=False, intensity=0),
        "mixed": dict(mode=3),
        "crc": dict(mode=0, crc=True),
        "intensity": dict(mode=1, mixed_ok=False, intensity=1),
        "all": dict(mode=1),
        "free": dict(mode=0, free=True),
    }
    cases = [(row, kind, folder / f"{kind}-{row}.mp3") for row in range(9) for kind in kinds]
    for row, kind, file in cases:
        file.write_bytes(build(100 * row + len(kind), row, frames=40, **kinds[kind]))
    ours([c[2] for c in cases])

    def judge(case):
        row, kind, file = case
        channels = 1 if kinds[kind]["mode"] == 3 else 2
        got, a = floats(file.with_suffix(".raw").read_bytes()), mpg123(file, channels)
        assert len(got) == len(a), (file.name, len(got), len(a))
        off = lambda x, y: np.abs(x - y).reshape(-1, 576 * channels).max(1) > 2e-5
        if "intensity" not in kinds[kind] and kinds[kind]["mode"] == 1 or kind == "intensity":
            b = ffmpeg(file)
            return int((off(got, a) & off(got, b) & ~off(a, b)).sum()), len(got) // 576 // channels, file.name
        return int(off(got, a).sum()), len(got) // 576 // channels, file.name

    results = list(pool.map(judge, cases))
    assert not any(r[0] for r in results), [r for r in results if r[0]]
    print(f"ok  {len(cases)} files with rare features decode like mpg123 or FFmpeg: {sum(r[1] for r in results)} granules")


def damaged(folder, pool):
    """Broken files give an error or some silence, and nothing else."""
    seeds = [f.read_bytes()[:20000] for f in sorted(folder.glob("*.mp3"))[::7]]

    def many(which):
        chance = random.Random(which)
        files = []
        for i in range(300):
            data = bytearray(chance.choice(seeds))
            at = chance.randrange(len(data))
            how = chance.randrange(5)
            if how == 0:
                for _ in range(chance.choice((1, 3, 30, 300))):
                    data[chance.randrange(len(data))] ^= 1 << chance.randrange(8)
            elif how == 1:
                del data[at:]
            elif how == 2:
                del data[at : at + chance.randrange(1, 2000)]
            elif how == 3:
                data[at:at] = chance.randbytes(chance.randrange(1, 3000))
            else:
                for start in range(len(data) - 40):
                    if data[start] == 0xFF and data[start + 1] & 0xE0 == 0xE0 and chance.random() < 0.4:
                        data[start + 4 + chance.randrange(36)] = chance.randrange(256)
            files.append(folder / f"broken-{which}-{i}.bin")
            files[-1].write_bytes(data)
        ours(files)
        for f in files:
            raw = f.with_suffix(".raw")
            if raw.exists():
                x = np.fromfile(raw, "<f4")
                assert np.isfinite(x).all() and (len(x) == 0 or np.abs(x).max() <= 8), f

    list(pool.map(many, range(8)))
    print("ok  2400 broken files give an error or some silence")


def main():
    with tempfile.TemporaryDirectory() as name, ThreadPoolExecutor(4) as pool:
        folder = Path(name)
        encoders(folder, Path(sys.argv[1]), pool)
        unusual(folder, pool)
        damaged(folder, pool)


main()
