"""Checks what moroi leaves to an installed ffmpeg: check_ffmpeg.py FIXTURES

Needs build/moroi, build/moroi-server and ffmpeg with libopus and libmp3lame. FIXTURES is what make_fixture.py wrote.
It takes a minute, because one of its programs hangs and moroi waits that long for it.
"""

import array
import base64
import json
import os
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BIN = Path(__file__).resolve().parent.parent / "build"
PORT = 18473
FFMPEG = shutil.which("ffmpeg")
# Each kind of file, and how to make one.
KINDS = {
    "a.opus": ["-c:a", "libopus"],
    "a.ogg": ["-c:a", "vorbis", "-strict", "experimental"],
    "a.wma": ["-c:a", "wmav2"],
    "a.aiff": [],
    "a.caf": ["-c:a", "pcm_s24be"],
    "six.ac3": ["-ac", 6],
    "six.m4a": ["-ac", 6, "-c:a", "aac"],
    "mono.webm": ["-ac", 1, "-c:a", "libopus"],
    "-a:b.opus": ["-c:a", "libopus"],
}


def make(source, out, *options):
    done = subprocess.run(
        [str(x) for x in (FFMPEG, "-v", "error", "-y", "-i", source, *options, f"file:{out}")], capture_output=True
    )
    assert done.returncode == 0, done.stderr.decode()


def moroi(*args, path=None, cwd=None):
    env = dict(os.environ, PATH=path) if path else None
    return subprocess.run([str(x) for x in (BIN / "moroi", *args)], capture_output=True, text=True, env=env, cwd=cwd)


def fake(folder, name, body):
    """A program called ffmpeg that is not. Returns the PATH on which it is found."""
    place = folder / name
    place.mkdir()
    (place / "ffmpeg").write_text(f"#!/bin/sh\n{body}\n")
    (place / "ffmpeg").chmod(0o755)
    return f"{place}:/usr/bin:/bin"


def running(text):
    """Programs whose command line holds `text`."""
    lines = subprocess.run(["ps", "-A", "-ww", "-o", "pid=,args="], capture_output=True, text=True, errors="replace", check=True).stdout.splitlines()
    return [line for line in lines if text in line and int(line.split()[0]) != os.getpid()]


def reads_other_kinds(folder, source):
    for name, options in KINDS.items():
        make(source, folder / name, *options)
        # What the command should have seen, as a file it reads itself.
        make(folder / name, folder / "same.wav", "-af", "aformat=channel_layouts=mono|stereo", "-c:a", "pcm_f32le")
        got = moroi("analyze", "--json", f"./{name}", cwd=folder)
        assert got.returncode == 0 and "read with ffmpeg" in got.stderr, (name, got)
        want = moroi("analyze", "--json", folder / "same.wav")
        assert want.returncode == 0 and want.stderr == "", want
        assert json.loads(got.stdout) == json.loads(want.stdout), name
    print(f"ok  {len(KINDS)} other kinds of files are read, exactly as ffmpeg reads them")


def about(file):
    """Tags by their names in capitals, and the cover."""
    done = subprocess.run(["ffprobe", "-v", "error", "-show_format", "-of", "json", file], capture_output=True, check=True)
    cover = subprocess.run([FFMPEG, "-v", "error", "-i", file, "-map", "0:v:0", "-c", "copy", "-f", "image2pipe", "-"], capture_output=True)
    return {k.upper(): v for k, v in json.loads(done.stdout)["format"].get("tags", {}).items()}, cover.stdout


def keeps_tags(folder, source):
    side = folder / "tagged"
    side.mkdir()
    said = {"title": "Séite; A=1 #2", "artist": "One", "album": "Ålbum 日本", "track": "3/9", "date": "1961", "comment": "two\nlines"}
    tags = [x for k, v in said.items() for x in ("-metadata", f"{k}={v}")]
    subprocess.run([FFMPEG, "-v", "error", "-f", "lavfi", "-i", "color=blue:s=16x16", "-frames:v", "1", side / "c.png"], check=True)
    png = (side / "c.png").read_bytes()
    picture = struct.pack(">II", 3, 9) + b"image/png" + struct.pack(">6I", 0, 16, 16, 24, 0, len(png)) + png
    in_opus = ["-metadata:s:a", f"METADATA_BLOCK_PICTURE={base64.b64encode(picture).decode()}"]
    attached = ["-i", side / "c.png", "-map", 0, "-map", 1, "-c:v", "copy", "-disposition:v", "attached_pic", "-write_id3v2", 1]
    for name, options, cover in (
        ("a.opus", [*tags, *in_opus, "-c:a", "libopus"], png),
        ("a.ogg", [*tags, "-c:a", "vorbis", "-strict", "experimental"], b""),
        ("a.aiff", [*attached, *tags], png),
        ("a.wma", [*tags, "-c:a", "wmav2"], b""),
        ("a.wv", tags, b""),
        ("a.mka", [*tags, "-attach", side / "c.png", "-metadata:s:t", "mimetype=image/png", "-c:a", "flac"], png),
        # The picture of a film is no cover.
        ("film.mkv", ["-f", "lavfi", "-i", "testsrc=s=64x64:d=1", "-map", 0, "-map", 1, *tags, "-c:a", "libopus", "-c:v", "mpeg4"], b""),
    ):
        make(source, side / name, *options)
        out = side / f"{name}.flac"
        got = moroi("restore", side / name, out)
        assert got.returncode == 0, (name, got)
        found, seen = about(out)
        want = {"TITLE": said["title"], "ARTIST": "One", "ALBUM": said["album"], "TRACK": "3", "TRACKTOTAL": "9", "DATE": "1961", "COMMENT": "two\nlines"}
        assert {k: found.get(k) for k in want} == want and "DURATION" not in found and "ENCODER" not in found, (name, found)
        assert seen == cover, (name, len(seen), len(cover))
    print("ok  tags and covers of the other kinds are in the results, and nothing of a film's picture is")


def refuses(folder, source):
    empty = folder / "empty"
    empty.mkdir()
    got = moroi("analyze", folder / "a.opus", path=str(empty))
    assert got.returncode == 1 and "if you install ffmpeg" in got.stderr, got

    # Playlists would open other files. Text is just text.
    (folder / "list.txt").write_text("ffconcat version 1.0\nfile a.opus\n")
    (folder / "list.m3u8").write_text("#EXTM3U\n#EXTINF:6,\na.ogg\n#EXT-X-ENDLIST\n")
    (folder / "words.txt").write_text("hello " * 1000)
    for name in ("list.txt", "list.m3u8", "words.txt"):
        got = moroi("analyze", folder / name)
        assert got.returncode == 1 and "ffmpeg can't read it either" in got.stderr, got

    # Files that moroi knows and finds broken don't get that far.
    mark = folder / "mark"
    path = fake(folder, "marking", f"touch {mark}; exit 1")
    make(source, folder / "a.flac")
    make(source, folder / "a.m4a", "-c:a", "aac")
    whole = (folder / "a.flac").read_bytes()
    (folder / "broken.flac").write_bytes(whole[:50_000] + b"\0" * 50 + whole[50_050:])
    (folder / "locked.m4a").write_bytes((folder / "a.m4a").read_bytes().replace(b"mp4a", b"drms", 1))
    for name in ("broken.flac", "locked.m4a"):
        got = moroi("analyze", folder / name, path=path)
        assert got.returncode == 1 and not mark.exists(), got
    assert moroi("analyze", folder / "a.opus", path=path).returncode == 1 and mark.exists()
    print("ok  playlists, text, broken and protected files are refused with a reason")


def survives_bad_programs(folder):
    for name, body, reason in (
        ("nothing", "exit 0", "can't read it either"),
        ("nonsense", "echo hello hello hello hello hello", "makes no sense"),
        ("half", f'{FFMPEG} "$@" | head -c 100000; exit 1', "can't read it either"),
    ):
        got = moroi("analyze", folder / "a.opus", path=fake(folder, name, body))
        assert got.returncode == 1 and reason in got.stderr, (name, got)


def sound_of(file):
    done = subprocess.run([FFMPEG, "-v", "error", "-i", file, "-f", "f32le", "-"], capture_output=True, check=True)
    return array.array("f", done.stdout)


def writes_mp3(folder, source):
    made = folder / "mp3"
    made.mkdir()
    for kind in ("flac", "mp3"):
        got = moroi("restore", source, made / f"-out.{kind}")
        assert got.returncode == 0, got
    out = made / "-out.mp3"
    about = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", out], capture_output=True, check=True).stdout)
    stream = about["streams"][0]
    assert stream["codec_name"] == "mp3" and stream["bit_rate"] == "320000" and oct(out.stat().st_mode)[-3:] == "600", stream
    # In step with the FLAC file to the sample, and close to it. ffmpeg reads the lengths of the padding, as players do.
    want, have = sound_of(made / "-out.flac"), sound_of(out)
    assert len(want) == len(have), (len(want), len(have))
    error = sum((a - b) ** 2 for a, b in zip(want, have)) / sum(a * a for a in want)
    # ffmpeg loses as much when it converts the FLAC file by itself: 2.6e-4, or -36 dB, on this noisy recording.
    assert error < 5e-4, error
    got = moroi("split", source, folder / "sides", "--format", "mp3")
    assert got.returncode == 0 and [p.suffix for p in (folder / "sides").iterdir()] == [".mp3"], got

    # Without a program that can do it, it says so at once and writes nothing.
    for name, path, reason in (
        ("none", str(folder / "empty"), "needs ffmpeg"),
        ("nolame", fake(folder, "nolame", "exit 1"), "it needs LAME"),
        ("deaf", fake(folder, "deaf", "cat > /dev/null; exit 1"), "it needs LAME"),
    ):
        began = time.time()
        got = moroi("restore", source, made / f"{name}.mp3", path=path)
        assert got.returncode == 1 and reason in got.stderr and time.time() - began < 1, (name, got)
    assert sorted(p.name for p in made.iterdir()) == ["-out.flac", "-out.flac.moroi.json", "-out.mp3", "-out.mp3.moroi.json"]
    print("ok  results are saved as MP3, in step with the FLAC file, or not at all with a reason")


def stops_a_hanging_one(folder):
    began = time.time()
    got = moroi("analyze", folder / "a.opus", path=fake(folder, "hanging", "exec sleep 86399"))
    assert got.returncode == 1 and "took too long" in got.stderr and 55 < time.time() - began < 75, got
    time.sleep(0.3)
    assert not running("sleep 86399")


def call(method, address, body=None, kind="application/json"):
    headers = {"Content-Type": kind} if body else {}
    request = urllib.request.Request(f"http://127.0.0.1:{PORT}/api{address}", method=method, data=body, headers=headers)
    with urllib.request.urlopen(request, timeout=20) as answer:
        return answer.read()


def upload(file, **more):
    data = file.read_bytes()
    order = {"name": file.name, "size": len(data), "preset": "tape", "undo_riaa": False, "format": "flac", **more}
    job = json.loads(call("POST", "/jobs", json.dumps(order).encode()))["id"]
    for at in range(0, len(data), 1 << 18):
        call("PUT", f"/jobs/{job}/input?offset={at}", data[at : at + (1 << 18)], "application/octet-stream")
    return job


def outcome(job, until=("Done", "Failed")):
    for _ in range(600):
        status = json.loads(call("GET", f"/jobs/{job}"))
        if status["phase"] in until:
            return status
        time.sleep(0.1)
    raise AssertionError(status)


class Server:
    def __init__(self, folder, name, *options, path=None):
        env = dict(os.environ, PATH=path) if path else None
        self.args = [str(BIN / "moroi-server"), "serve", str(folder / name), "--port", str(PORT), *options]
        self.program = subprocess.Popen(self.args, env=env, stderr=subprocess.DEVNULL)

    def __enter__(self):
        for _ in range(100):
            try:
                call("GET", "")
                return self
            except urllib.error.HTTPError:
                return self
            except OSError:
                time.sleep(0.1)
        raise AssertionError("the server does not start")

    def __exit__(self, *_):
        self.program.send_signal(signal.SIGTERM)
        self.program.wait(timeout=20)


def serves(folder, source):
    mark = folder / "served"
    with Server(folder, "off", path=fake(folder, "watching", f"touch {mark}; exit 1")):
        status = outcome(upload(folder / "a.opus"))
        assert status["phase"] == "Failed" and "ffmpeg" not in status["note"] and not mark.exists(), status
        try:
            upload(source, format="mp3")
        except urllib.error.HTTPError as error:
            assert error.code == 422 and "MP3" in error.read().decode()
        else:
            raise AssertionError("MP3 without --ffmpeg")
    print("ok  the server leaves ffmpeg alone unless told otherwise")

    with Server(folder, "on", "--ffmpeg"):
        job = upload(folder / "a.opus")
        status = outcome(job)
        assert status["phase"] == "Done", status
        assert "read with ffmpeg" in json.loads(call("GET", f"/jobs/{job}/report"))["summary"]
        heard, after = call("GET", f"/jobs/{job}/input"), call("GET", f"/jobs/{job}/output")
        assert heard[:4] == after[:4] == b"fLaC" and heard[21:26] == after[21:26]

        job = upload(source, format="mp3", tracks=2)
        assert outcome(job)["phase"] == "Done"
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/jobs/{job}/output") as answer:
            assert answer.headers["Content-Type"] == "audio/mpeg" and "restored.mp3" in answer.headers["Content-Disposition"]
            assert answer.read(3) == b"ID3"
        assert not (folder / "on" / job / "part").exists() and (folder / "on" / job / "level").read_bytes()[:4] == b"fLaC"

        # An hour of sound takes ffmpeg long enough to be deleted in the middle.
        subprocess.run(
            [FFMPEG, "-v", "error", "-y", "-stream_loop", "150", "-i", folder / "a.opus", "-c", "copy", folder / "long.opus"],
            check=True,
        )
        job = upload(folder / "long.opus")
        for _ in range(3000):
            if running("file:input"):
                break
            time.sleep(0.005)
        else:
            raise AssertionError("ffmpeg never ran")
        call("DELETE", f"/jobs/{job}")
        for _ in range(30):
            if not running("file:input"):
                break
            time.sleep(0.1)
        assert not running("file:input") and not (folder / "on" / job).exists()

    # One megabyte of 16-bit sound is less than six seconds.
    with Server(folder, "small", "--ffmpeg", "--max-upload", "1"):
        status = outcome(upload(folder / "a.opus"))
        assert status["phase"] == "Failed" and "more audio than fits" in status["note"], status
    print("ok  a server with --ffmpeg reads them, keeps to its limits, and stops ffmpeg with the job")


def main():
    with tempfile.TemporaryDirectory() as name, ThreadPoolExecutor(1) as pool:
        folder, source = Path(name), Path(sys.argv[1]) / "damaged.wav"
        make(source, folder / "a.opus", "-c:a", "libopus")
        hanging = pool.submit(stops_a_hanging_one, folder)
        reads_other_kinds(folder, source)
        keeps_tags(folder, source)
        refuses(folder, source)
        survives_bad_programs(folder)
        writes_mp3(folder, source)
        serves(folder, source)
        hanging.result()
        print("ok  an ffmpeg that hangs, fails or talks nonsense is stopped with a reason")


main()
