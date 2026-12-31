#!/usr/bin/env python3
"""Compares the decoders of moroi-codecs with FFmpeg, mpg123 and faad: check_codecs.py FIXTURES

Needs build/decode, ffmpeg with libmp3lame, mpg123, faad, fdkaac and numpy. FIXTURES is what make_fixture.py wrote.
"""

import random
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from random_aac import build as build_aac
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
    kind = ["-c:a", "mp3float"] if file.suffix == ".mp3" else []
    return floats(run("ffmpeg", "-v", "error", *kind, "-i", file, "-f", "f32le", "-").stdout)


def faad(file, channels):
    """Its mono files are stereo ones with two equal sides."""
    out = file.with_suffix(".faad")
    run("faad", "-q", "-b", "4", "-f", "2", "-o", out, file)
    return np.fromfile(out, "<f4").astype(float)[:: 3 - channels]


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


def aac_encoders(folder, fixtures, pool):
    """Files made by FFmpeg and fdk-aac: the length of the original, and the samples of FFmpeg.

    FFmpeg's encoder replaces noise by a mere level unless told otherwise. Every decoder makes noise of its own then, so
    only its loudness can be compared.
    """
    source, jobs = fixtures / "damaged.wav", []
    fdk_aac = sys.platform != "darwin" or shutil.which("fdkaac")
    if not fdk_aac:
        print("--  no fdkaac here: its files are left out")
    for rate in RATES:
        for channels in (1, 2):
            speed = rate * channels * 5 // 2
            wave = folder / f"{rate}-{channels}.wav"
            made = run("ffmpeg", "-v", "error", "-y", "-t", "6", "-i", source, "-ar", rate, "-ac", channels, wave)
            assert made.returncode == 0, made.stderr.decode()
            jobs.append((wave, f"a-{rate}-{channels}.m4a", ["-c:a", "aac", "-aac_pns", 0, "-b:a", speed]))
            jobs.append((wave, f"n-{rate}-{channels}.m4a", ["-c:a", "aac", "-b:a", speed]))
            # At low rates, fdk-aac does so as well. Homebrew has no encoder for it any more, so on a Mac its files are left out.
            if fdk_aac:
                jobs.append((wave, f"{'n' if rate <= 12000 else 'f'}-{rate}-{channels}-fdk.m4a", speed))
            jobs.append((wave, f"l-{rate}-{channels}.m4a", ["-c:a", "alac"]))
    whole = folder / "44100-2.wav"
    jobs += [
        (whole, "l-deep.m4a", ["-c:a", "alac", "-sample_fmt", "s32p"]),
        (whole, "a-low.m4a", ["-c:a", "aac", "-aac_pns", 0, "-b:a", "24k"]),
    ]
    jobs += [(whole, "a-video.mov", ["-c:a", "aac", "-aac_pns", 0]), (whole, "p-bare.aac", ["-c:a", "aac", "-aac_pns", 0])]
    jobs += [(whole, "p-pieces.m4a", ["-c:a", "aac", "-aac_pns", 0, "-movflags", "frag_keyframe+empty_moov"])]
    jobs += [(whole, "a-first.m4a", ["-c:a", "aac", "-aac_pns", 0, "-movflags", "+faststart"])]

    def make(job):
        wave, name, options = job
        fdk = isinstance(options, int)
        done = (
            run("fdkaac", "-b", options, "-o", folder / name, wave)
            if fdk
            else run("ffmpeg", "-v", "error", "-y", "-i", wave, *options, folder / name)
        )
        assert done.returncode == 0, done.stderr.decode()

    list(pool.map(make, jobs))
    files = [folder / name for _, name, _ in jobs]
    facts, worst, loudest = ours(files), 0.0, 0.0
    for (wave, name, _), file, fact, want in zip(jobs, files, facts, pool.map(ffmpeg, files)):
        got, channels = floats(file.with_suffix(".raw").read_bytes()), int(fact[1])
        assert fact[3] == "0", (name, fact)
        if name[0] != "p":
            assert (
                len(got) == (wave.stat().st_size - 44) // 2 // 1024 * 1024 or abs(len(got) - 6 * int(fact[0]) * channels) <= 2
            ), (name, len(got))
        want = want[: len(got)]
        got = got[: len(want)]
        if name[0] == "n":
            loudest = max(loudest, abs(10 * np.log10((got**2).sum() / (want**2).sum())))
        elif name[0] == "l":
            assert np.array_equal(got, want), name
        else:
            apart = np.abs(got - want).max()
            assert apart < 1e-5, (name, apart)
            worst = max(worst, apart)
    assert loudest < 0.1, loudest
    print(
        f"ok  {len(files)} AAC and ALAC files decode like FFmpeg does: ALAC exactly, AAC at most {20 * np.log10(worst):.0f} dB apart"
    )


def compacted(data, bits):
    """An M4A file with the rare compact table of lengths. What it saves becomes free space, so nothing moves."""
    at = data.index(b"stsz") - 4
    size, count = int.from_bytes(data[at : at + 4], "big"), int.from_bytes(data[at + 16 : at + 20], "big")
    lengths = [int.from_bytes(data[at + 20 + 4 * i : at + 24 + 4 * i], "big") for i in range(count)]
    assert data[at + 12 : at + 16] == bytes(4) and size == 20 + 4 * count
    if max(lengths) >= 1 << bits:
        return None
    if bits == 4:
        lengths += [0] * (count % 2)
        table = bytes(a << 4 | b for a, b in zip(lengths[::2], lengths[1::2]))
    else:
        table = b"".join(n.to_bytes(bits // 8, "big") for n in lengths)
    box = (20 + len(table)).to_bytes(4, "big") + b"stz2" + bytes(7) + bytes([bits]) + count.to_bytes(4, "big") + table
    left = size - len(box)
    assert left >= 8
    return data[:at] + box + left.to_bytes(4, "big") + b"free" + bytes(left - 8) + data[at + size :]


def listed(data):
    """An M4A file whose blocks are all of one length, with that length listed for each. The sound must come first."""
    at = data.index(b"stsz") - 4
    assert data.index(b"mdat") < data.index(b"moov") and data[at + 12 : at + 16] != bytes(4)
    more = data[at + 12 : at + 16] * int.from_bytes(data[at + 16 : at + 20], "big")
    out = bytearray(data[: at + 12] + bytes(4) + data[at + 16 : at + 20] + more + data[at + 20 :])
    for name in (b"moov", b"trak", b"mdia", b"minf", b"stbl", b"stsz"):
        size = out.index(name) - 4
        out[size : size + 4] = (int.from_bytes(out[size : size + 4], "big") + len(more)).to_bytes(4, "big")
    return bytes(out)


def compact_tables(folder, pool):
    """M4A files with compact tables of lengths: the same samples as with the usual table, and FFmpeg reads them too."""
    silence = ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", 3, "-c:a", "aac", "-fflags", "+bitexact", "-flags:a", "+bitexact"]
    assert run("ffmpeg", "-v", "error", "-y", *silence, folder / "silence.m4a").returncode == 0
    (folder / "silence.m4a").write_bytes(listed((folder / "silence.m4a").read_bytes()))
    files, usual, kinds = [], [], set()
    for file in [folder / "silence.m4a"] + sorted(folder.glob("[al]-*.m4a")):
        for bits in (4, 8, 16):
            data = compacted(file.read_bytes(), bits)
            if data:
                files.append(folder / f"compact-{bits}-{file.name}")
                files[-1].write_bytes(data)
                usual.append(file)
                kinds.add(bits)
    assert kinds == {4, 8, 16}, kinds
    ours([folder / "silence.m4a"])
    facts = ours(files)
    for file, plain, fact, want in zip(files, usual, facts, pool.map(ffmpeg, files)):
        got = file.with_suffix(".raw").read_bytes()
        assert fact[3] == "0" and len(got) > 0 and got == plain.with_suffix(".raw").read_bytes(), (file.name, fact)
        n = min(len(want), len(got) // 4)
        assert n > 0 and np.abs(floats(got)[:n] - want[:n]).max() < 1e-5, file.name
    print(f"ok  {len(files)} M4A files with compact tables of 4, 8 and 16 bits sound the same")


def unusual_aac(folder, pool):
    """Random files with rare features. FFmpeg gives pulses on a zero the wrong sign, so faad judges those."""
    cases = [
        (row, n, p, folder / f"r-{row}-{n}-{p}.aac")
        for row in range(12)
        for n in (1, 2)
        for p in (False, True)
        if not p or row < 6
    ]
    list(pool.map(lambda c: c[3].write_bytes(build_aac(100 * c[0] + c[1], c[0], c[1], pulsed=c[2])), cases))
    facts = ours([c[3] for c in cases])

    def judge(case):
        _, channels, pulsed, file = case
        got, want = floats(file.with_suffix(".raw").read_bytes()), faad(file, channels) if pulsed else ffmpeg(file)
        assert len(got) == len(want) == 40 * 1024 * channels, (file.name, len(got), len(want))
        apart, loud = (np.abs(x).reshape(-1, 1024 * channels).max(1) for x in (got - want, want))
        return int((apart > 1e-4 * np.maximum(loud, 0.03)).sum()), file.name

    results = list(pool.map(judge, cases))
    assert not any(r[0] for r in results) and all(f[3] == "0" for f in facts), [r for r in results if r[0]]
    print(f"ok  {len(cases)} AAC files with rare features decode like FFmpeg or faad: {40 * len(cases)} blocks")


def damaged(folder, pool):
    """Broken files give an error or some silence, and nothing else."""
    seeds = [f.read_bytes()[:20000] for f in sorted(folder.glob("*.mp3"))[::7]]
    seeds += [f.read_bytes()[:20000] for f in sorted(folder.glob("r-*.aac"))[::9]]
    # In these, the places of the sound come before it.
    for name, options in (
        ("s1", ["-c:a", "aac"]),
        ("s2", ["-c:a", "alac"]),
        ("s3", ["-c:a", "alac", "-sample_fmt", "s32p", "-ac", 1]),
    ):
        run(
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-t",
            "0.6",
            "-i",
            folder / "44100-2.wav",
            *options,
            "-movflags",
            "+faststart",
            folder / f"{name}.m4a",
        )
        seeds += 4 * [(folder / f"{name}.m4a").read_bytes()]
        seeds += [compacted(seeds[-1], 16)]

    def many(which):
        chance = random.Random(which)
        files = []
        for i in range(600):
            data = bytearray(chance.choice(seeds))
            at = chance.randrange(1500 if data[4:8] == b"ftyp" and chance.random() < 0.6 else len(data))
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
    print("ok  4800 broken files give an error or some silence")


def main():
    with tempfile.TemporaryDirectory() as name, ThreadPoolExecutor(4) as pool:
        folder = Path(name)
        encoders(folder, Path(sys.argv[1]), pool)
        unusual(folder, pool)
        aac_encoders(folder, Path(sys.argv[1]), pool)
        compact_tables(folder, pool)
        unusual_aac(folder, pool)
        damaged(folder, pool)


main()
