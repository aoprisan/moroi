#!/usr/bin/env python3
"""Restores a folder of tagged record sides with build/moroi, and lets ffmpeg read what comes out: check_folder.py FIXTURES

FIXTURES is the folder that make_fixture.py wrote. Needs ffmpeg and numpy.
"""
import json
import re
import struct
import subprocess
import sys
import tempfile
import wave
import zlib
from pathlib import Path

import numpy as np

MOROI = Path(__file__).resolve().parent.parent / "build/moroi"
TAGS = {"artist": "Ärtist", "album": "Ålbum", "album_artist": "Various", "date": "1961", "genre": "Jazz", "composer": "Some One"}

# What a broadcast WAV file says about where it comes from. The time is in samples since midnight.
ORIGIN = {"description": "Tape 12", "originator": "Archive", "originator_reference": "ROARC000012", "origination_date": "1999-12-31",
          "origination_time": "23:59:58", "time_reference": "4410000", "coding_history": "A=ANALOGUE,M=stereo,T=Studer A80"}


def ok(text):
    print("ok ", text, flush=True)


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], check=True)


def cover(path):
    """A small blue PNG."""
    def chunk(name, data):
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))
    rows = (b"\0" + b"\x10\x80\xf0" * 8) * 8
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 8, 8, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def side(fixtures, path):
    """Two damaged recordings with a silence between them, and hiss throughout."""
    sound = []
    for name in ("damaged.wav", "worn.wav"):
        with wave.open(str(fixtures / name)) as f:
            rate = f.getframerate()
            pcm = np.frombuffer(f.readframes(f.getnframes()), "<i2").reshape(-1, f.getnchannels())
        # The fixtures go on to the last sample, and a needle would leave the music more softly.
        fade = np.minimum(1, np.minimum(np.arange(len(pcm)), np.arange(len(pcm))[::-1]) / (0.05 * rate))
        sound += [np.zeros((2 * rate, 2)), pcm * fade[:, None]]
    sound = np.concatenate([*sound, np.zeros((2 * rate, 2))])
    sound += np.random.default_rng(1).normal(0, 30, sound.shape)
    with wave.open(str(path), "wb") as f:
        f.setparams((2, 2, rate, 0, "NONE", ""))
        f.writeframes(np.clip(sound, -32768, 32767).round().astype("<i2").tobytes())


def probe(path):
    """Tags by their names in small letters, the codecs, and how long it is. Fails if ffmpeg finds anything wrong."""
    told = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags:format=duration:stream=codec_name", "-of", "json", path],
                          capture_output=True, text=True, check=True)
    heard = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-map", "0:a", "-f", "null", "-"], capture_output=True, text=True, check=True)
    assert told.stderr + heard.stderr == "", (path, told.stderr, heard.stderr)
    told = json.loads(told.stdout)
    return {k.lower(): v for k, v in told["format"].get("tags", {}).items()}, [s["codec_name"] for s in told["streams"]], float(told["format"]["duration"])


def origin(path):
    """The chunk of a broadcast WAV file, read by its bytes, because ffmpeg shows some of it under other names."""
    data, at = path.read_bytes(), 12
    while data[at : at + 4] != b"bext":
        assert data[at : at + 4] != b"data", "the chunk belongs before the sound"
        at += 8 + (int.from_bytes(data[at + 4 : at + 8], "little") + 1) // 2 * 2
    body = data[at + 8 : at + 8 + int.from_bytes(data[at + 4 : at + 8], "little")]
    places = {"description": (0, 256), "originator": (256, 288), "originator_reference": (288, 320), "origination_date": (320, 330),
              "origination_time": (330, 338), "coding_history": (602, len(body))}
    found = {name: body[a:b].split(b"\0")[0].decode() for name, (a, b) in places.items()}
    return found | {"time_reference": str(int.from_bytes(body[338:346], "little"))}


def chunk(name, body):
    return name + len(body).to_bytes(4, "little") + body + b"\0" * (len(body) % 2)


def chunks(path):
    """The chunks of a WAV file, or those that a FLAC file carries in blocks for `riff`, as (name, body)."""
    data, found = path.read_bytes(), []
    if data[:4] == b"fLaC":
        at, last = 4, False
        while not last:
            last, kind, size = data[at] >= 128, data[at] & 127, int.from_bytes(data[at + 1 : at + 4], "big")
            if kind == 2 and data[at + 4 : at + 8] == b"riff":
                long = int.from_bytes(data[at + 12 : at + 16], "little")
                found.append((data[at + 8 : at + 12], data[at + 16 : at + 16 + long]))
            at += 4 + size
        return found
    assert int.from_bytes(data[4:8], "little") == len(data) - 8, path
    at = 12
    while at < len(data):
        size = int.from_bytes(data[at + 4 : at + 8], "little")
        found.append((data[at : at + 4], data[at + 8 : at + 8 + size]))
        at += 8 + size + size % 2
    assert at == len(data), path
    return found


def marks(path):
    """The marks as {name: (frame, frames that it takes)}."""
    all_of = chunks(path)
    cue = next((b for n, b in all_of if n == b"cue "), b"\0" * 4)
    places = {struct.unpack_from("<I", cue, 4 + 24 * i)[0]: struct.unpack_from("<I", cue, 24 + 24 * i)[0] for i in range(struct.unpack_from("<I", cue)[0])}
    names, takes = {}, {}
    for body in (b for n, b in all_of if n == b"LIST" and b[:4] == b"adtl"):
        at = 4
        while at < len(body):
            kind, size, number = struct.unpack_from("<4sII", body, at)
            if kind == b"labl":
                names[number] = body[at + 12 : at + 8 + size].rstrip(b"\0").decode()
            if kind == b"ltxt":
                takes[number] = struct.unpack_from("<I", body, at + 12)[0]
            at += 8 + size + size % 2
    return {names[i]: (place, takes.get(i, 0)) for i, place in places.items()}


def last_frame(path):
    """The sample rate, the kbit/s and the mode of the last frame of an MP3, where 1 is joint stereo. The first one is not sound."""
    data = path.read_bytes()
    at, said = 10 + sum((data[6 + i] & 127) << (21 - 7 * i) for i in range(4)), None
    while at + 4 <= len(data) and data[at] == 255:
        version = data[at + 1] >> 3 & 3
        kbits = ((0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320) if version == 3
                 else (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160))[data[at + 2] >> 4]
        rate = (44100, 48000, 32000)[data[at + 2] >> 2 & 3] // {3: 1, 2: 2, 0: 4}[version]
        said = (rate, kbits, data[at + 3] >> 6)
        at += (144 if version == 3 else 72) * 1000 * kbits // rate + (data[at + 2] >> 1 & 1)
    return said


def moroi(*args, code=0):
    run = subprocess.run([MOROI, *map(str, args)], capture_output=True, text=True)
    assert run.returncode == code, (args, run.returncode, run.stdout, run.stderr)
    return run.stdout


def main():
    fixtures = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as folder:
        home = Path(folder)
        sides, out = home / "sides", home / "out"
        sides.mkdir()
        cover(home / "cover.png")
        side(fixtures, home / "side.wav")
        tags = [x for k, v in TAGS.items() for x in ("-metadata", f"{k}={v}")]
        # A kind for each side, as they pile up in an archive.
        for name, codec in (("1 Side A.flac", ["flac"]), ("2 Side B.mp3", ["libmp3lame", "-b:a", "256k"]), ("3 Side C.m4a", ["aac", "-b:a", "256k"])):
            ffmpeg("-i", home / "side.wav", "-i", home / "cover.png", "-map", "0:a", "-map", "1:v", "-c:a", *codec, "-c:v", "copy", "-disposition:v", "attached_pic",
                   *tags, "-metadata", f"title={name[2:8]}", sides / name)
        ffmpeg("-i", home / "side.wav", *tags, "-metadata", "title=Side D", "-metadata", "album=Another", *[x for k, v in ORIGIN.items() for x in ("-metadata", f"{k}={v}")], "-write_bext", "1", "-rf64", "never", sides / "5 Side D.wav")
        (sides / "4 broken.wav").write_bytes((home / "side.wav").read_bytes()[:30])
        (sides / "notes.txt").write_text("not a recording")
        before = {p.name: p.read_bytes() for p in sides.iterdir()}

        said = moroi("restore", sides, out, "--tracks", "auto", "--denoise", "9", code=1)
        assert "restored 4 of 5 recordings" in said and "failed: " in said, said
        report = json.loads((out / "moroi-report.json").read_text())
        assert [f["outcome"] for f in report["files"]] == ["restored", "restored", "restored", "failed", "restored"], report["files"]
        assert all(f["problem"] if f["outcome"] == "failed" else f["after"]["clicks_per_minute"] < f["before"]["clicks_per_minute"] for f in report["files"])
        ok("a folder is restored, and goes on after a broken file")

        number = 0
        for name in ("1 Side A", "2 Side B", "3 Side C", "5 Side D"):
            number = 0 if name.startswith("5") else number
            for track in (None, 1, 2):
                path = out / (f"{name}.flac" if track is None else f"{name} 0{track}.flac")
                found, codecs, long = probe(path)
                want = {**TAGS, "title": name[2:] + (f" 0{track}" if track else "")}
                if name.startswith("5"):
                    want["album"] = "Another"
                    # WAV files that ffmpeg writes have no place for these.
                    del want["album_artist"], want["composer"]
                if track:
                    number += 1
                    want["track"] = str(number)
                for key, value in want.items():
                    assert found.get(key) == value, (path.name, key, value, found)
                assert codecs == (["flac"] if name.startswith("5") else ["flac", "png"]), (path.name, codecs)
                assert (45.5 < long < 46.5) if track is None else (19 < long < 22.5), (path.name, long)
        assert number == 2
        ok("results and tracks have the tags and the cover, and the tracks are numbered through the record")

        version = moroi("--version").strip()
        done = f"{ORIGIN['coding_history']}\r\nA=PCM,F=44100,W=24,M=stereo,T=moroi {version}"
        places = report["files"][4]["tracks"]
        for path, later in ((out / "5 Side D.flac", 0), (out / "5 Side D 02.flac", places[1]["from_s"])):
            # From the FLAC file into a WAV file, which has the chunk again, by moroi and by ffmpeg.
            moroi("restore", path, home / "back.wav", "--part", "1-4")
            ffmpeg("-i", path, "-write_bext", "1", home / "theirs.wav")
            for file, more, lines in ((path, 0, done), (home / "back.wav", 1, f"{done}\r\n{done.splitlines()[1]}"), (home / "theirs.wav", 0, done)):
                found = probe(file)[0] if file.suffix == ".flac" else origin(file)
                if file.name != "back.wav":
                    # ffmpeg calls it a comment in FLAC files, and then doesn't write it into the chunk.
                    found["description"] = probe(file)[0]["comment"]
                start = 4410000 + round(44100 * (later + more))
                want = {**ORIGIN, "time_reference": str(start), "coding_history": lines}
                assert {k: found.get(k, "").strip() for k in want} == want, (file.name, found, want)
            data = (home / "back.wav").read_bytes()
            assert data[36:40] == b"bext" and b"\0" * 254 in data[44 + 348 : 44 + 602]
        assert "originator" not in probe(out / "1 Side A.flac")[0]
        ok("the origin and the history of a broadcast WAV file are kept, in FLAC and in WAV, and go on")

        made = {p.name: p.read_bytes() for p in out.iterdir() if p.suffix == ".flac"}
        assert len(made) == 12, sorted(made)
        (sides / "4 broken.wav").unlink()
        said = moroi("restore", sides, out, "--tracks", "auto", "--denoise", "9")
        assert said.count("was restored already") == 4, said
        moroi("restore", sides, out, "--tracks", "auto", "--denoise", "10", code=1)
        assert made == {p.name: p.read_bytes() for p in out.iterdir() if p.suffix == ".flac"}
        ok("a second run keeps what is there, and replaces nothing that was made with other settings")

        named = home / "named"
        named.mkdir()
        for name in ("1 Side A.flac", "2 Side B.mp3"):
            (named / name).write_bytes(before[name])
        (named / "1 Side A.txt").write_text("Où est-tu?\n\nSecond one\n", encoding="utf-8")
        said = moroi("restore", named, home / "titled", "--titles", "auto")
        assert said.count("; 2 tracks") == 1, said
        found = [probe(home / "titled" / f"1 Side A 0{n}.flac")[0] for n in (1, 2)]
        assert [(f["title"], f["track"], f["album"]) for f in found] == [("Où est-tu?", "1", TAGS["album"]), ("Second one", "2", TAGS["album"])], found
        assert not (home / "titled/2 Side B 01.flac").exists()
        assert moroi("restore", named, home / "titled", "--titles", "auto").count("was restored already") == 2
        (named / "1 Side A.txt").write_text("Other\nSecond one\n")
        moroi("restore", named, home / "titled", "--titles", "auto", code=1)
        moroi("restore", named, home / "titled", "--titles", named / "1 Side A.txt", code=1)
        ok("tracks get the titles in the text file next to a side")

        deep = home / "deep"
        for place in ("Box 1/Disc 1", "Box 1/Disc 2", ".hidden", "empty"):
            (deep / place).mkdir(parents=True)
        for place in ("Box 1/Disc 1/a.wav", "Box 1/Disc 2/a.wav", "Box 1/Disc 2/A.flac", ".hidden/a.wav", "top.wav"):
            (deep / place).write_bytes((fixtures / "damaged.wav").read_bytes())
        (deep / "loop").symlink_to(deep)
        whole = ["Box 1/Disc 1/a.flac", "Box 1/Disc 2/A.flac.flac", "Box 1/Disc 2/a.wav.flac", "top.flac"]
        # The results lie within, and the second run must not restore them again.
        for word in ("restored 4 of 4", "was restored already"):
            said = moroi("restore", deep, deep / "done", "--subfolders")
            assert word in said, said
            assert sorted(str(p.relative_to(deep / "done")) for p in (deep / "done").rglob("*.flac")) == whole
        report = json.loads((deep / "done/moroi-report.json").read_text())
        assert sorted(f["output"] for f in report["files"]) == whole and "Box 1/Disc 1/a.wav" in [f["input"] for f in report["files"]]
        moroi("restore", deep, home / "flat")
        assert [p.name for p in (home / "flat").glob("*.flac")] == ["top.flac"]
        moroi("restore", deep / "Box 1", home / "none", code=1)
        moroi("restore", deep / "top.wav", home / "none.flac", "--subfolders", code=1)
        ok("folders within a folder are restored when asked for, and links and results are left out")

        again = home / "again.flac"
        moroi("restore", sides / "1 Side A.flac", again, "--like", out / "1 Side A.flac.moroi.json")
        assert again.read_bytes() == made["1 Side A.flac"] and (home / "again 02.flac").read_bytes() == made["1 Side A 02.flac"]
        ok("the notes next to a result make the same result again")

        moroi("restore", sides / "2 Side B.mp3", home / "try.wav", "--part", "auto")
        assert abs(probe(home / "try.wav")[2] - 30) < 0.01
        for kind in ("wav", "mp3"):
            moroi("restore", sides / "1 Side A.flac", home / f"whole.{kind}")
            found, codecs, long = probe(home / f"whole.{kind}")
            assert codecs[1:] == ["png"] and found["title"] == "Side A" and found["composer"] == TAGS["composer"] and abs(long - 46) < 0.06, (found, codecs, long)
        ok("30 seconds can be tried first, and WAV and MP3 results are tagged too")

        # The rate of a broadcast WAV file, that of its MP3, and what R 98 of the EBU says about that: the bit rate is for each channel.
        for rate, new, line in ((96000, 48000, "A=MPEG1L3,F=48000,B=160"), (22050, 22050, "A=MPEG2L3,F=22050,B=80"), (11025, 11025, "A=MPEG2L3,F=11025,B=32")):
            ffmpeg("-t", "5", "-i", home / "side.wav", "-ar", str(rate), "-metadata", "originator=Archive", "-metadata", f"time_reference={rate * 60}",
                   "-write_bext", "1", home / f"{rate}.wav")
            moroi("restore", home / f"{rate}.wav", home / f"{rate}.mp3", "--part", "1-4")
            found = probe(home / f"{rate}.mp3")[0]
            assert found["time_reference"] == str(new * 61) and found["coding_history"] == f"{line},W=24,M=joint-stereo,T=moroi {version}", found
            assert last_frame(home / f"{rate}.mp3") == (new, 2 * int(line.split("B=")[1]), 1)
        ok("an MP3 of a broadcast WAV file says how it is coded, and counts its time at its own rate")

        # Marks at 1, 3 and 30 seconds, of which the second is a region of 2 seconds, and XML, as an editor and a recorder write them.
        points = ((1, 44100, "one"), (2, 3 * 44100, "two"), (3, 30 * 44100, "three"))
        cue = struct.pack("<I", 3) + b"".join(struct.pack("<II4sIII", i, at, b"data", 0, 0, at) for i, at, _ in points)
        adtl = b"adtl" + b"".join(chunk(b"labl", struct.pack("<I", i) + name.encode() + b"\0") for i, _, name in points)
        adtl += chunk(b"ltxt", struct.pack("<II4sHHHH", 2, 2 * 44100, b"rgn ", 0, 0, 0, 0))
        ixml = (b'<?xml version="1.0" encoding="UTF-8"?><BWFXML><SCENE>21</SCENE><SPEED><AUDIO_BIT_DEPTH>16</AUDIO_BIT_DEPTH>'
                b"<TIMESTAMP_SAMPLES_SINCE_MIDNIGHT_HI>0</TIMESTAMP_SAMPLES_SINCE_MIDNIGHT_HI>"
                b"<TIMESTAMP_SAMPLES_SINCE_MIDNIGHT_LO>1000</TIMESTAMP_SAMPLES_SINCE_MIDNIGHT_LO></SPEED></BWFXML>")
        plain = (home / "side.wav").read_bytes()
        body = plain[8:] + chunk(b"cue ", cue) + chunk(b"LIST", adtl) + chunk(b"iXML", ixml) + chunk(b"axml", b"<ebu>x</ebu>")
        (home / "marked.wav").write_bytes(b"RIFF" + len(body).to_bytes(4, "little") + body)
        assert marks(home / "marked.wav") == {"one": (44100, 0), "two": (132300, 88200), "three": (1323000, 0)}

        def xml(path, name=b"iXML"):
            return dict(chunks(path))[name].decode()

        whole = ixml.decode().replace(">16<", ">24<")
        moroi("restore", home / "marked.wav", home / "marked.flac", "--tracks", "auto")
        assert marks(home / "marked.flac") == marks(home / "marked.wav") and xml(home / "marked.flac") == whole and xml(home / "marked.flac", b"axml") == "<ebu>x</ebu>"
        # Each track has those that lie in it.
        places = [t["from_s"] for t in json.loads((home / "marked.flac.moroi.json").read_text())["tracks"]]
        first, second = (marks(home / f"marked 0{n}.flac") for n in (1, 2))
        assert set(first) == {"two"} and set(second) == {"three"} and second["three"][0] == 1323000 - round(places[1] * 44100), (first, second, places)
        for name, options, want, time in (("whole.wav", (), marks(home / "marked.wav"), 1000), ("part.wav", ("--part", "2-4"), {"two": (44100, 44100)}, 1000 + 88200),
                                          ("fast.wav", ("--speed", "25", "--part", "0-10"), {"one": (35280, 0), "two": (105840, 70560)}, 1000)):
            # From the FLAC file, which carried them.
            moroi("restore", home / "marked.flac", home / name, *options)
            assert marks(home / name) == want and xml(home / name) == whole.replace(">1000<", f">{time}<"), (name, marks(home / name), xml(home / name))
            probe(home / name)
        # Three seconds without the needle come first.
        lead = 3 * 44100
        with wave.open(str(home / "marked.wav")) as w:
            how, sound = w.getparams(), w.readframes(w.getnframes())
        plain = home / "late"
        plain.mkdir()
        with wave.open(str(plain / "late.wav"), "wb") as w:
            w.setparams(how)
            w.writeframes(bytes(lead * how.nchannels * how.sampwidth) + sound + bytes(lead * how.nchannels * how.sampwidth))
        moroi("restore", plain, home / "trimmed", "--trim", "--format", "wav")
        told = json.loads((home / "trimmed" / "late.wav.moroi.json").read_text())
        with wave.open(str(home / "trimmed" / "late.wav")) as w:
            length = w.getnframes()
        assert told["settings"]["trim"] and "before the music and" in told["summary"] and how.nframes - 3 * 44100 < length <= how.nframes + 2 * 44100, (told["summary"], length, how.nframes)
        moroi("restore", home / "marked.flac", home / "trim.wav", "--trim")
        with wave.open(str(home / "trim.wav")) as w:
            length = w.getnframes()
        gone = int(re.search(r">(\d+)<", re.search(r"TIMESTAMP_SAMPLES_SINCE_MIDNIGHT_LO.*", xml(home / "trim.wav")).group()).group(1)) - 1000
        want = {n: (at - gone, size) for n, (at, size) in marks(home / "marked.wav").items() if at >= gone}
        assert 0 < gone < 3 * 44100 and marks(home / "trim.wav").keys() == want.keys() and all(marks(home / "trim.wav")[n][0] == want[n][0] for n in want), (gone, marks(home / "trim.wav"), want)
        ok("marks and the XML of recorders are kept in WAV and FLAC, and the marks move along with parts, tracks, a trim and the speed")

        for p in sides.iterdir():
            assert p.read_bytes() == before[p.name], p
        ok("the recordings are as they were")


main()
