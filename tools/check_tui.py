#!/usr/bin/env python3
"""Tries `moroi-tui` in a terminal, as a person would, with a player that only writes down what it was given.

Usage: check_tui.py FIXTURE_FOLDER [PICTURE.html]. Build `build/moroi-tui` first. Needs `pyte`.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import wave

from terminal import BACKSPACE, CTRL_C, DOWN, ENTER, ESC, RIGHT, TAB, Terminal

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROGRAM = os.path.join(ROOT, "build", "moroi-tui")


def ok(what):
    print("ok", what, flush=True)


def digest(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def played(log):
    """Seconds of sound that each start of the player got."""
    return [float(line) for line in open(log)] if os.path.exists(log) else []


def main():
    fixture = os.path.abspath(sys.argv[1])
    with tempfile.TemporaryDirectory() as home:
        music, players, work, log = (os.path.join(home, n) for n in ("music", "players", "work", "log"))
        for folder in (music, players, work):
            os.mkdir(folder)
        worn = os.path.join(music, "worn side.wav")
        with open(os.path.join(fixture, "worn.wav"), "rb") as src, open(worn, "wb") as dst:
            dst.write(src.read())
        with wave.open(worn) as w:
            seconds = w.getnframes() / w.getframerate()
        before = digest(worn)
        player = os.path.join(players, "aplay")
        with open(player, "w") as f:
            f.write(f"#!{sys.executable}\nimport sys, time, wave\nw = wave.open(sys.argv[-1])\nn = w.getnframes() / w.getframerate()\n"
                    f"open({log!r}, 'a').write(f'{{n}}\\n')\ntime.sleep(n)\n")
        os.chmod(player, 0o755)
        env = {"PATH": players, "TMPDIR": work, "HOME": home}

        t = Terminal([PROGRAM], env, home)
        t.wait("Restore a worn recording")
        t.send(ENTER)
        t.wait("music/")
        t.send("mus")
        t.send(DOWN + ENTER)
        t.wait("worn side.wav")
        t.send(DOWN + ENTER)
        t.wait("Restore a worn")
        assert "worn side.wav" in t.text()
        ok("a recording is chosen from the list of files")

        t.click("Strong")
        assert "● Strong" in t.text(), t.text()
        t.click("−12 dB")
        assert "● −12 dB" in t.text(), t.text()
        t.click("WAV")
        assert "● WAV" in t.text(), t.text()
        t.click("Reset settings")
        assert "● Normal" in t.text() and "● FLAC" in t.text(), t.text()
        t.send(RIGHT)
        assert "‹ Shellac ›" in t.text() and "dense crackle" in t.text(), t.text()
        t.send(DOWN * 7 + RIGHT)
        assert "‹ Split it at the silences ›" in t.text(), t.text()
        t.click("●─  Rebuild them")
        assert "─●  Rebuild them" in t.text(), t.text()
        t.click("     Restore", 6)
        t.wait("%")
        ok("the choices change with keys and clicks")
        t.wait("Peaks removed", 120)
        text = t.text()
        assert "Settings: shellac, clicks normal" in text and "3 Removed" in text and "Tracks" in text, text
        if len(sys.argv) > 2:
            open(sys.argv[2], "w").write(t.html())
        t.send(TAB)
        assert "Clicks per minute" in t.text() and "Before" in t.text(), t.text()
        ok("the result shows the outline, the summary and what was measured")

        t.click("Play")
        t.wait("▶", 20)
        t.send("", 1)
        t.send("1")
        t.wait("▶", 20)
        t.send("", 0.5)
        starts = played(log)
        assert len(starts) == 2 and abs(starts[0] - seconds) < 0.1, (starts, seconds)
        assert 0.8 < starts[0] - starts[1] < 6, starts
        t.send(" ")
        assert "■" in t.text(), t.text()
        t.click("▲", 40)
        t.send("3 ", 1)
        t.wait("▶", 20)
        assert played(log)[-1] < seconds * 0.6, (played(log), seconds)
        t.send(" ")
        ok("the versions play, change at the same moment, and start where the outline is clicked")

        t.send("s")
        t.wait("worn side restored.flac")
        t.send(ENTER)
        t.wait("Saved as")
        saved = os.path.join(music, "worn side restored.flac")
        assert open(saved, "rb").read(4) == b"fLaC"
        t.send("s", 0.5)
        t.wait("restored 2.flac")
        t.send(BACKSPACE * 7 + ".flac" + ENTER)
        t.wait("already a file")
        t.send(ESC, 0.5)
        with open(saved + ".moroi.json") as f:
            assert json.load(f)["settings"]["preset"] == "shellac"
        ok("the result is saved with its settings, and never over another file")

        t.send("o", 0.5)
        t.wait("Try other settings")
        assert "worn side.wav" in t.text() and "─●  Rebuild them" in t.text(), t.text()
        t.send(DOWN + RIGHT)
        t.click("As it is")
        t.send("33:45", 0.5)
        t.click("Restore again", 2)
        t.wait("2 of 2", 20)
        t.wait("clicks strong, speed 33:45", 120)
        t.wait("made it 35.00% faster")
        t.send("[")
        t.wait("1 of 2")
        t.wait("clicks normal")
        ok("other settings make a second result, and both stay")

        t.send("o", 0.5)
        t.wait("Try other settings")
        t.send(DOWN * 8 + RIGHT)
        assert "‹ Only the music ›" in t.text(), t.text()
        t.send(RIGHT)
        assert "‹ Try 30 seconds first ›" in t.text(), t.text()
        t.click("Restore again", 2)
        t.wait("only a part", 120)
        # The marker is at the start.
        t.send("l")
        t.wait("4 of 4", 20)
        t.wait("hiss 12 dB learned at 0", 120)
        t.send("a")
        t.wait("5 of 5", 20)
        t.wait("Restored: worn side.wav", 120)
        assert "only a part" not in t.text() and "learned at 0" in t.text(), t.text()
        ok("settings are tried on a part, the hiss is learned at the marker, and one key restores all of it")
        for left in (4, 3, 2):
            t.send("dy")
            t.wait(f"of {left}")

        t.send("q")
        t.wait("Not everything is saved")
        t.send("n")
        t.send("]")
        t.wait("clicks strong")
        t.send("dy")
        t.wait("Deleted")
        t.resize(40, 12)
        t.send("", 0.5)
        t.resize(100, 30)
        t.wait("clicks normal")
        t.send("q")
        assert t.ended() == 0
        assert digest(worn) == before and os.listdir(work) == [], os.listdir(work)
        ok("it asks before results are lost, and leaves nothing behind")

        # A damaged file, dropped on the window.
        bad = os.path.join(music, "bad file.wav")
        with open(worn, "rb") as src, open(bad, "wb") as dst:
            dst.write(src.read(60)[:40])
        t = Terminal([PROGRAM, music], env, home)
        t.wait("Restore a worn recording")
        t.paste(f"'{bad}'")
        t.wait("bad file.wav")
        t.send(ENTER)
        t.wait("Failed: bad file.wav", 20)
        t.send("n")
        t.send(ENTER)
        t.wait("worn side.wav")
        t.send("worn side.wav" + DOWN + ENTER)
        t.wait("▸  Restore", 5)
        t.send(ENTER)
        t.wait("Restoring", 20)
        t.send(CTRL_C, 0.5)
        t.send(CTRL_C, 0.5)
        assert t.ended(20) == 0 and os.listdir(work) == []
        time.sleep(0.5)
        left = subprocess.run(["pgrep", "-f", f"{PROGRAM} work"], capture_output=True, text=True).stdout
        assert left == "", left
        ok("a damaged file is explained, and quitting stops the work")

        other = os.path.join(music, "worn side.opus")
        subprocess.run([shutil.which("ffmpeg"), "-v", "error", "-i", worn, "-c:a", "libopus", other], check=True)
        os.symlink(shutil.which("ffmpeg"), os.path.join(players, "ffmpeg"))
        t = Terminal([PROGRAM, other], env, home)
        t.wait("worn side.opus")
        t.send(ENTER)
        t.wait("Peaks removed", 120)
        assert "read with ffmpeg" in " ".join(t.text().split()), t.text()
        t.send("1 ")
        t.wait("▶", 20)
        t.send("q", 0.5)
        t.send("y")
        assert t.ended() == 0
        ok("ffmpeg reads other files, and the original plays")

        t = Terminal([PROGRAM, worn], {**env, "PATH": home}, home)
        t.wait("worn side.wav")
        t.send(ENTER)
        t.wait("Peaks removed", 120)
        t.send(" ")
        t.wait("no program here that plays sound")
        t.send("qy")
        assert t.ended() == 0
        ok("without a player it says so")
        assert subprocess.run([PROGRAM], stdin=subprocess.DEVNULL, capture_output=True).returncode == 1
        assert b"recording" in subprocess.run([PROGRAM, "--help"], capture_output=True).stdout.lower()
        ok("without a terminal it says so")


main()
