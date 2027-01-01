"""A blind listening test: does a restored recording sound better than the recording as it was?

    listening.py make FOLDER RECORDING[@SECONDS]... [--preset NAME] [--version NAME=OPTIONS]... [--seconds N]
    listening.py report FOLDER ANSWERS.json...

`make` restores each recording with build/moroi and writes FOLDER/test.html, one page with all the sound in it that needs no
server, and FOLDER/key.json, which says what is what. Give the page to the listeners and keep the key to yourself. Each of
them sends a file with answers back, and `report` says what they add up to.

RECORDING@SECONDS says where the excerpt begins, and without it is taken from the middle. Choose the places before you hear
any result. The versions are `repaired` (the preset) and `quiet` (--denoise 9 as well), unless --version names others. Each is
compared with the original and with each other, and the first with the original is the question that the test is about.

There is no clean original of an old record, which MUSHRA (ITU-R BS.1534) needs. So listeners compare pairs on the scale of
seven steps in ITU-R BS.1284. Needs numpy and ffmpeg.
"""
import argparse
import base64
import itertools
import json
import math
import secrets
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
MOROI = HERE.parent / "build/moroi"
# They change the length or the loudness, or make other files.
NOT_HERE = ("--speed", "--reference", "--volume", "--part", "--tracks", "--like", "--format", "--first-track")
LOUDNESS = -23.0
MOST_PEAK = 10 ** (-1 / 20)


def run(*args, **more):
    done = subprocess.run([str(a) for a in args], capture_output=True, **more)
    if done.returncode:
        sys.exit(f"{Path(args[0]).name}: {done.stderr.decode(errors='replace').strip()[-500:]}")
    return done.stdout


def read(path):
    """The sound as frames by channels, and its rate."""
    told = json.loads(run("ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=sample_rate,channels", "-of", "json", path))["streams"][0]
    data = np.frombuffer(run("ffmpeg", "-v", "error", "-i", path, "-map", "0:a:0", "-f", "f64le", "-"), "<f8")
    return data.reshape(-1, told["channels"]), int(told["sample_rate"])


def weighted(x, rate):
    """`x` as loud as the ear finds each pitch: the K weighting of ITU-R BS.1770, from its filters for 48 kHz."""
    size = 2 ** math.ceil(math.log2(2 * len(x)))
    z = np.exp(-2j * np.pi * np.minimum(np.fft.rfftfreq(size, 1 / rate), 23_999) / 48_000)
    shelf = (1.53512485958697 - 2.69169618940638 * z + 1.19839281085285 * z**2) / (1 - 1.69065929318241 * z + 0.73248077421585 * z**2)
    low = (1 - 2 * z + z**2) / (1 - 1.99004745483398 * z + 0.99007225036621 * z**2)
    return np.fft.irfft(np.fft.rfft(x, size, axis=0) * (shelf * low)[:, None], size, axis=0)[: len(x)]


def matched(original, version, rate):
    """What makes the music in `version` as loud as in `original`, whatever noise went: clicks and hiss would count as loudness.

    So it is the part of the original that the version explains, block by block, and the median of the blocks."""
    a, b = weighted(original, rate), weighted(version, rate)
    size = int(0.4 * rate)
    blocks = [(np.sum(a[i : i + size] * b[i : i + size]), np.sum(b[i : i + size] ** 2), np.sum(a[i : i + size] ** 2)) for i in range(0, len(a) - size + 1, size)]
    both, mine, its = np.array(blocks).T
    loud = mine > 0.1 * np.mean(mine)
    if not loud.any() or np.sum(both[loud]) < 0.5 * math.sqrt(np.sum(mine[loud]) * np.sum(its[loud])):
        sys.exit("a version has too little in common with the original to be compared at the same loudness")
    return float(np.median(both[loud] / mine[loud]))


def loudness(x, rate):
    return -0.691 + 10 * math.log10(max(np.sum(np.mean(weighted(x, rate) ** 2, axis=0)), 1e-12))


def encoded(x, rate):
    made = run("ffmpeg", "-v", "error", "-f", "f64le", "-ar", rate, "-ac", x.shape[1], "-i", "-", "-af", "aresample=osf=s16:dither_method=triangular",
               "-sample_fmt", "s16", "-map_metadata", "-1", "-fflags", "+bitexact", "-flags:a", "+bitexact", "-f", "flac", "-", input=x.astype("<f8").tobytes())
    return base64.b64encode(made).decode()


def excerpts(source, options, seconds, folder):
    """The same seconds of the original and each version, equally loud, and where they begin."""
    path, _, place = source.rpartition("@")
    if not path or not place.replace(".", "", 1).isdigit():
        path, place = source, None
    if Path(path).suffix.lower() not in (".wav", ".flac"):
        # ffmpeg and moroi may begin an MP3 file at different samples.
        sys.exit(f"{path}: only WAV and FLAC")
    whole, rate = read(path)
    if whole.shape[1] > 2:
        sys.exit(f"{path}: only mono and stereo")
    size = int(seconds * rate)
    first = int(float(place) * rate) if place else (len(whole) - size) // 2
    if first < 0 or first + size > len(whole):
        sys.exit(f"{path}: there are no {seconds:g} seconds from there")
    cuts = [whole[first : first + size]]
    for name, given in options.items():
        # All of it, as a user would, and not just the excerpt.
        made = Path(folder) / "made.wav"
        run(MOROI, "restore", path, made, *given)
        x, its = read(made)
        made.unlink()
        if x.shape != whole.shape or its != rate:
            sys.exit(f"{path}: version {name} has another length or rate")
        x = x[first : first + size]
        cuts.append(x * matched(cuts[0], x, rate))
    gain = min(10 ** ((LOUDNESS - loudness(cuts[1], rate)) / 20), MOST_PEAK / max(np.max(np.abs(x)) for x in cuts))
    fade = np.minimum(1, np.minimum(np.arange(size), np.arange(size)[::-1]) / (0.03 * rate))[:, None]
    return Path(path).name, first / rate, [encoded(x * gain * fade, rate) for x in cuts]


def make(args):
    options = {}
    for text in args.version or ["repaired=", "quiet=--denoise 9"]:
        name, _, rest = text.partition("=")
        given = shlex.split(rest)
        if not name or name == "original" or name in options:
            sys.exit(f"--version {text}: each needs a name of its own")
        for o in given:
            if o.split("=")[0] in NOT_HERE:
                sys.exit(f"--version {text}: {o} makes something that can't be compared like this")
        options[name] = given if "--preset" in given else ["--preset", args.preset, *given]
    folder = Path(args.folder)
    if (folder / "key.json").exists():
        sys.exit(f"{folder}/key.json: already exists, and answers may still come for it")
    if not MOROI.exists():
        sys.exit("build/moroi is missing: blood build moroi_program.main -o build/moroi")
    names = ["original", *options]
    clips, key, pairs, recordings = {}, {}, [], []
    with tempfile.TemporaryDirectory() as scratch:
        for n, source in enumerate(args.recordings):
            file, begins, sounds = excerpts(source, options, args.seconds, scratch)
            recordings.append({"file": file, "from_s": round(begins, 3)})
            here = []
            for name, data in zip(names, sounds):
                code = secrets.token_hex(4)
                clips[code], key[code] = data, {"recording": n, "version": name}
                here.append(code)
            pairs += itertools.combinations(here, 2)
            print(f"{file}: {args.seconds:g} s from {begins:.1f} s", file=sys.stderr)
    dice = secrets.SystemRandom()
    trials = [{"id": secrets.token_hex(4), "x": x, "y": y} for x, y in pairs]
    # For each four recordings, a pair that comes again and one whose sides are the same, to see how steady a listener is.
    some = math.ceil(len(recordings) / 4)
    trials += [{"id": secrets.token_hex(4), "x": t["x"], "y": t["y"], "again": t["id"]} for t in dice.sample(trials, some)]
    trials += [{"id": secrets.token_hex(4), "x": c, "y": c} for c in dice.sample(list(clips), some)]
    dice.shuffle(trials)
    test = {"id": secrets.token_hex(8), "clips": dict(sorted(clips.items())), "trials": trials}
    folder.mkdir(parents=True, exist_ok=True)
    page = (HERE / "listening.html").read_text()
    assert page.count("/*TEST*/null") == 1
    (folder / "test.html").write_text(page.replace("/*TEST*/null", json.dumps(test)))
    (folder / "key.json").write_text(json.dumps({
        "test": test["id"], "moroi": run(MOROI, "--version").decode().strip(), "seconds": args.seconds, "versions": {"original": None, **options},
        "recordings": recordings, "clips": key, "trials": trials}, indent=1))
    size = (folder / "test.html").stat().st_size / 1e6
    print(f"{folder}/test.html: {len(trials)} pairs, {size:.0f} MB, for the listeners\n{folder}/key.json: what is what, for you alone")
    if len(recordings) < 6:
        print(f"Only {len(recordings)} recordings: they will hardly show more than a big difference. Aim for 8 or more.")


def beta_part(a, b, x):
    """The regularized incomplete beta function, by its continued fraction (Lentz)."""
    if x <= 0 or x >= 1:
        return float(x >= 1)
    if x > (a + 1) / (a + b + 2):
        return 1 - beta_part(b, a, 1 - x)
    tiny, c, d, h = 1e-300, 1.0, 0.0, 1.0
    for i in range(400):
        m = i // 2
        step = 1.0 if i == 0 else m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)) if i % 2 == 0 else -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1))
        d = 1 / ((1 + step * d) or tiny)
        c = (1 + step / c) or tiny
        h *= c * d
        if i and abs(c * d - 1) < 1e-12:
            break
    return math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log1p(-x)) * (h - 1) / a


def by_chance(t, df):
    """How often Student's t is at least this far from 0, on either side."""
    return beta_part(df / 2, 0.5, df / (df + t * t))


def reach(df, chance=0.05):
    """The t that is passed this often by chance."""
    low, high = 0.0, 1e4
    for _ in range(100):
        mid = (low + high) / 2
        low, high = (mid, high) if by_chance(mid, df) > chance else (low, mid)
    return high


def judge(grades):
    """The mean of listeners by recordings, its 95 % interval, and how likely so much is by chance.

    Both are samples: other listeners and other recordings would say something else. Counting every answer as one of its own
    finds differences that aren't there (Judd, Westfall & Kenny, 2012). This is the quasi-F test for crossed samples with the
    degrees of freedom of Satterthwaite, and never takes less variance than either sample shows alone."""
    people, records = grades.shape
    mean = float(grades.mean())
    if people < 2 or records < 2:
        return mean, None, None
    p, r = grades.mean(axis=1) - mean, grades.mean(axis=0) - mean
    rest = grades - mean - p[:, None] - r[None, :]
    ms_p, ms_r = records * np.sum(p**2) / (people - 1), people * np.sum(r**2) / (records - 1)
    ms_rest = np.sum(rest**2) / ((people - 1) * (records - 1))
    both = ms_p + ms_r - ms_rest
    if both >= max(ms_p, ms_r):
        spread, df = both, both**2 / max(ms_p**2 / (people - 1) + ms_r**2 / (records - 1) + ms_rest**2 / ((people - 1) * (records - 1)), 1e-300)
    else:
        spread, df = (ms_p, people - 1) if ms_p > ms_r else (ms_r, records - 1)
    df = max(1.0, min(df, people * records - 1))
    error = math.sqrt(spread / (people * records))
    if error == 0:
        # All said exactly the same, so there is nothing to tell chance by.
        return mean, None, None
    wide = reach(df) * error
    return mean, (mean - wide, mean + wide), by_chance(mean / error, df)


def report(args):
    key = json.loads((Path(args.folder) / "key.json").read_text())
    clips, trials = key["clips"], {t["id"]: t for t in key["trials"]}
    names = list(key["versions"])
    people, notes = {}, []
    for path in args.answers:
        given = json.loads(Path(path).read_text())
        if given.get("test") != key["test"]:
            sys.exit(f"{path}: belongs to another test")
        answers = {x["trial"]: x for x in given["answers"]}
        if set(answers) != set(trials) or len(given["answers"]) != len(trials):
            sys.exit(f"{path}: is not complete")
        for x in answers.values():
            t = trials[x["trial"]]
            if {x["a"], x["b"]} != {t["x"], t["y"]} or x["b_over_a"] not in range(-3, 4):
                sys.exit(f"{path}: has an answer that doesn't fit the test")
            if x.get("note"):
                notes.append((clips[x["a"]], clips[x["b"]], x))
        if given["listener"] in people:
            sys.exit(f"{path}: the answers of {given['listener']} are there twice")
        people[given["listener"]] = answers
    # How much better y is than x, whichever side it was on.
    grade = lambda answers, t: answers[t["id"]]["b_over_a"] * (1 if answers[t["id"]]["b"] == t["y"] else -1)
    plain = [t for t in trials.values() if "again" not in t and t["x"] != t["y"]]
    print(f"{len(people)} listeners, {len(key['recordings'])} recordings, {key['moroi']}\n")
    print("From -3 (much worse) to 3 (much better):\n\n| | mean | 95 % interval | by chance | better / same / worse |\n|---|---|---|---|---|")
    verdict = None
    for x, y in itertools.combinations(names, 2):
        mine = sorted((t for t in plain if (clips[t["x"]]["version"], clips[t["y"]]["version"]) == (x, y)), key=lambda t: clips[t["x"]]["recording"])
        grades = np.array([[grade(a, t) for t in mine] for a in people.values()], float)
        mean, interval, chance = judge(grades)
        told = f"{interval[0]:+.2f} to {interval[1]:+.2f} | {'below 0.001' if chance < 0.001 else f'{chance:.3f}'}" if interval else "can't be told | can't be told"
        print(f"| {y} compared with {x} | {mean:+.2f} | {told} | {(grades > 0).sum()} / {(grades == 0).sum()} / {(grades < 0).sum()} |")
        if verdict is None:
            shown = chance is not None and chance < 0.05
            verdict = f"{y} sounds {'better' if mean > 0 else 'worse'} than {x}" if shown else f"it is not shown that {y} sounds better or worse than {x}"
            by_record = [(key["recordings"][clips[t["x"]]["recording"]]["file"], grades[:, i].mean()) for i, t in enumerate(mine)]
    print(f"\n**The question of the test: {verdict}.** The other rows are only hints, because more comparisons find more by chance.")
    if len(people) < 6 or len(key["recordings"]) < 6:
        print("With fewer than 6 listeners or recordings, only a big difference can show.")
    print(f"\n{names[1]} compared with {names[0]}, by recording:\n")
    for file, mean in by_record:
        print(f"- {file}: {mean:+.2f}")
    print("\nHow steady the listeners were. Nobody is left out for it:\n")
    for who, a in people.items():
        same = [abs(a[t["id"]]["b_over_a"]) for t in trials.values() if t["x"] == t["y"]]
        twice = [abs(grade(a, t) - grade(a, trials[t["again"]])) for t in trials.values() if "again" in t]
        print(f"- {who}: {np.mean(same):.1f} steps between two sides that were the same, {np.mean(twice):.1f} between two answers to one pair")
    if notes:
        print("\nWhat they noticed:\n")
        for a, b, x in notes:
            print(f"- {key['recordings'][a['recording']]['file']}, A {a['version']}, B {b['version']}, {x['b_over_a']:+d}: {' '.join(x['note'].split())}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    what = parser.add_subparsers(required=True)
    m = what.add_parser("make")
    m.add_argument("folder")
    m.add_argument("recordings", nargs="+")
    m.add_argument("--preset", default="vinyl", choices=("vinyl", "shellac", "tape"))
    m.add_argument("--version", action="append")
    m.add_argument("--seconds", type=float, default=12)
    m.set_defaults(do=make)
    r = what.add_parser("report")
    r.add_argument("folder")
    r.add_argument("answers", nargs="+")
    r.set_defaults(do=report)
    args = parser.parse_args()
    args.do(args)


if __name__ == "__main__":
    main()
