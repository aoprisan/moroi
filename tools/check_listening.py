"""Tries the listening test of tools/listening.py in Chromium: check_listening.py FIXTURES [PICTURE.png]

FIXTURES is the folder that make_fixture.py wrote. Needs build/moroi, ffmpeg, numpy and playwright.
"""
import base64
import json
import random
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from playwright.sync_api import expect, sync_playwright

import listening

TOOL = Path(__file__).resolve().parent / "listening.py"


def ok(text):
    print("ok ", text, flush=True)


def tool(*args, fails=None):
    done = subprocess.run([sys.executable, TOOL, *map(str, args)], capture_output=True, text=True)
    if fails:
        assert done.returncode and fails in done.stderr, (fails, done.stderr)
    else:
        assert done.returncode == 0, done.stderr
    return done.stdout


def sums():
    for df, t in ((1, 12.706), (2, 4.303), (5, 2.571), (10, 2.228), (30, 2.042), (1000, 1.962)):  # From any table.
        assert abs(listening.reach(df) - t) < 0.001
    noise = np.random.default_rng(1)
    false = missed = 0
    for _ in range(400):
        # Listeners and recordings differ, as they do. Nothing, or one step, is there to be found.
        grades = noise.normal(0, 0.5, (8, 1)) + noise.normal(0, 0.5, (1, 10)) + noise.normal(0, 1, (8, 10))
        false += listening.judge(np.clip(np.round(grades), -3, 3))[2] < 0.05
        missed += listening.judge(np.clip(np.round(grades + 1), -3, 3))[2] >= 0.05
    assert false <= 32 and missed <= 80, (false, missed)  # 5 % is 20, give or take 4.4.
    rate = 48_000
    music = np.sum([np.sin(2 * np.pi * f * np.arange(4 * rate) / rate) for f in (220, 440, 1760)], axis=0)[:, None] * 0.1
    worn = music + noise.normal(0, 0.02, music.shape)
    worn[::9001] += 0.7
    assert abs(20 * np.log10(listening.matched(worn, music / 2, rate) / 2)) < 0.1  # Noise and clicks don't count.
    tone = np.sin(2 * np.pi * 997 * np.arange(4 * rate) / rate)[:, None]
    assert abs(listening.loudness(tone, rate) + 3.01) < 0.05  # BS.1770: 0 dBFS at 997 Hz in one channel.
    ok(f"no difference is called one in {false} of 400 tests, and one step is missed in {missed}")


def listen(browser, page_file, key, folder, grade, picture=None):
    """Takes the whole test, and answers with grade(version of A, version of B)."""
    context = browser.new_context(accept_downloads=True, device_scale_factor=2, viewport={"width": 420, "height": 860})
    page = context.new_page()
    troubles, asked = [], []
    page.on("pageerror", lambda e: troubles.append(str(e)))
    page.on("request", lambda r: asked.append(r.url) if not r.url.startswith(("file:", "blob:", "data:")) else None)
    page.goto(page_file.as_uri())
    page.get_by_role("button", name="Begin").click()
    version = lambda code: key["clips"][code]["version"]
    order = []
    for i in range(len(key["trials"])):
        expect(page.locator("body")).to_have_attribute("data-ready", str(i))
        expect(page.get_by_role("heading", name=f"Pair {i + 1} of")).to_be_visible()
        expect(page.get_by_label("the same")).to_be_disabled()  # Not before both were heard.
        page.keyboard.press("a")
        page.get_by_role("button", name="B", exact=True).click()
        page.wait_for_function("playing.b.level.gain.value > 0.9 && playing.a.level.gain.value < 0.1")
        now = page.evaluate("({ id: trials[at].id, a: trials[at].a, b: trials[at].b, lengths: [shown.a.length, shown.b.length] })")
        assert now["lengths"][0] == now["lengths"][1] > 0
        order.append(now["id"])
        expect(page.get_by_role("button", name="Next")).to_be_disabled()
        page.locator(f"input[name=grade][value='{grade(version(now['a']), version(now['b']))}']").check()
        if i == 0:
            page.get_by_role("textbox").fill("a stub, sub\nand a bass")  # The keys must not work in here.
            assert page.get_by_role("button", name="B", exact=True).get_attribute("aria-pressed") == "true"
            if picture:
                page.screenshot(path=picture, full_page=True)
        page.get_by_role("button", name="Next").click()
    with page.expect_download() as saved:
        page.get_by_role("button", name="Save answers").click()
    path = folder / saved.value.suggested_filename
    saved.value.save_as(path)
    assert not troubles and not asked, (troubles, asked)
    context.close()
    return path, order


def main():
    fixtures, picture = Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else None
    sums()
    with tempfile.TemporaryDirectory() as scratch:
        folder = Path(scratch)
        # The names must not show in the page.
        for n, name in enumerate(("worn", "damaged", "worn")):
            shutil.copy(fixtures / f"{name}.wav", folder / f"side{n}.wav")
        made = folder / "test"
        tool("make", made, f"{folder}/side0.wav@2", f"{folder}/side1.wav", f"{folder}/side2.wav@6", "--seconds", 2)
        text, key = (made / "test.html").read_text(), json.loads((made / "key.json").read_text())
        assert not re.search(r"side\d|repaired|quiet|original\b|denoise|moroi", re.sub(r'"[A-Za-z0-9+/=]{200,}"|a quiet place', "", text))
        assert len(key["trials"]) == 3 * 3 + 2 and len(key["clips"]) == 9
        ok("the page does not tell what is what")
        clips = json.loads(re.search(r"const TEST = (\{.*\})\n", text)[1])["clips"]
        sounds = {}
        for code, what in key["clips"].items():
            path = folder / f"{code}.flac"
            path.write_bytes(base64.b64decode(clips[code]))
            sounds[what["recording"], what["version"]], rate = listening.read(path)
        for n in range(3):
            first = sounds[n, "original"]
            for version in ("repaired", "quiet"):
                assert first.shape == sounds[n, version].shape and np.any(first != sounds[n, version])
                assert abs(20 * np.log10(listening.matched(first, sounds[n, version], rate))) < 0.1
            assert all(np.max(np.abs(sounds[n, v])) < 0.9 for v in key["versions"])
        ok("the music of all versions is equally loud, and nothing is cut off")
        tool("make", made, fixtures / "worn.wav", fails="already exists")
        tool("make", folder / "x", fixtures / "worn.wav", "--version", "fast=--speed 2", fails="can't be compared")
        tool("make", folder / "x", f"{fixtures}/worn.wav@9999", fails="there are no")
        tool("make", folder / "x", "side.mp3", fails="only WAV and FLAC")

        worth = {"original": 0, "repaired": 2, "quiet": 1}
        dice = random.Random(3)
        with sync_playwright() as p:
            browser = p.chromium.launch()
            steady = lambda a, b: worth[b] - worth[a]
            taken = [listen(browser, made / "test.html", key, folder, steady, picture)]
            unsure = lambda a, b: 0 if a == b else max(-3, min(3, worth[b] - worth[a] + dice.choice((0, 1))))
            taken += [listen(browser, made / "test.html", key, folder, unsure) for _ in range(2)]
            browser.close()
        files = [f for f, _ in taken]
        assert len({tuple(o) for _, o in taken}) == 3
        ok("three listeners take the test, each in an order of their own, and nothing is sent")
        told = tool("report", made, *files)
        print(told)
        row = re.search(r"\| repaired compared with original \| ([+-][\d.]+) \| .* \| (\d+) / (\d+) / (\d+) \|", told)
        assert float(row[1]) > 1 and row[2] == "9" and "| quiet compared with repaired | -" in told  # Nobody has it the wrong way round.
        assert "0.0 steps between two sides that were the same, 0.0 between two answers to one pair" in told
        assert "a stub, sub and a bass" in told
        ok("the report has the answers the right way round")
        tool("report", made, files[0], files[0], fails="twice")
        broken = json.loads(files[0].read_text())
        for change, why in (({"test": "other"}, "another test"), ({"answers": broken["answers"][1:]}, "not complete")):
            (folder / "broken.json").write_text(json.dumps(broken | change))
            tool("report", made, folder / "broken.json", fails=why)
        broken["answers"][0]["b_over_a"] = 9
        (folder / "broken.json").write_text(json.dumps(broken))
        tool("report", made, folder / "broken.json", fails="doesn't fit")
        ok("answers that don't belong, are not complete or are there twice are refused")


main()
