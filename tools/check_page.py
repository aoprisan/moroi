"""Tries the page of build/moroi-server in Chromium: check_page.py FIXTURES [PICTURE.png]

FIXTURES is the folder that make_fixture.py wrote. Needs: pip install playwright && playwright install chromium
"""
import array
import json
import random
import re
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import wave
import zipfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

SERVER = Path(__file__).resolve().parent.parent / "build/moroi-server"
PORT = 8191
URL = f"http://127.0.0.1:{PORT}"
JOB_MS = 120_000  # For a recording of 20 s, on a slow machine.


def get(path):
    with urllib.request.urlopen(URL + path) as answer:
        return answer.read()


def start(data):
    server = subprocess.Popen([SERVER, "serve", data, "--port", str(PORT)])
    for _ in range(100):
        if server.poll() is not None:
            break
        try:
            get("/api/info")
            return server
        except OSError:
            time.sleep(0.1)
    server.kill()
    sys.exit("the server did not start")


def stop(server):
    server.send_signal(signal.SIGTERM)
    assert server.wait(20) == 0, "the server did not stop cleanly"


def ok(text):
    print("ok ", text, flush=True)


def long(page, player):
    """The seconds of a player, once it knows them. A function, because the page lets no script come as text."""
    return page.wait_for_function("id => document.getElementById(id)?.duration", arg=player).json_value()


def restores(page, data, fixtures):
    page.locator("summary").click()
    # MP3 needs ffmpeg, which this server may not use.
    assert page.locator("#format option").count() == 2
    page.select_option("#format", "wav")
    page.locator("input[value=shellac]").check()
    page.locator("input[name=clicks][value=strong]").check()
    page.set_input_files("#recording", fixtures / "worn.wav")
    page.evaluate("window.same = true")
    page.get_by_role("button", name="Restore").click()
    expect(page.locator("#note")).to_have_text("Finished", timeout=JOB_MS)
    clicks = page.locator("tr", has_text="Clicks per minute").locator("td").all_inner_texts()
    assert float(clicks[0]) > 1000 and float(clicks[1]) < 10, clicks

    assert page.locator("figure svg").first.bounding_box()["height"] > 100

    with page.expect_download() as download:
        page.click("#download")
    job = page.locator("#download").get_attribute("href").split("/")[3]
    assert download.value.suggested_filename == "worn restored.wav"
    body = Path(download.value.path()).read_bytes()
    assert body[:4] == b"RIFF" and body == (data / job / "output").read_bytes()
    assert json.loads(get(f"/api/jobs/{job}/report"))["repairs"]
    ok("a recording is restored, and the download is whole")
    return job


def plays(page):
    """One player for every version. It changes between them where the music is, and plays on while the page changes."""
    expect(page.locator(".versions label")).to_have_text(["Before", "After", "Removed"])
    ids = ["audio-output", "audio-input", "audio-removed"]
    state = """() => Object.fromEntries([...document.querySelectorAll("audio")].map(a => [a.id, {
        on: !a.paused, at: a.currentTime, seen: a.checkVisibility(), ready: a.readyState }]))"""

    def is_only(name):
        page.wait_for_function("""name => [...document.querySelectorAll("audio")].every(a =>
            a.paused === (a.id !== name) && a.checkVisibility() === (a.id === name)
            && (a.id !== name || (a.readyState > 2 && !a.seeking)))""", arg=name)
        return page.evaluate(state)[name]["at"]

    for name in ids:
        page.wait_for_function("name => document.getElementById(name).duration > 19", arg=name)
    page.evaluate("""() => { const a = document.querySelector("#audio-output"); a.muted = true; a.currentTime = 4; return a.play(); }""")
    at = is_only("audio-output")
    assert 4 <= at < 8, at
    for label, name in (("Before", "audio-input"), ("Removed", "audio-removed"), ("After", "audio-output")):
        page.get_by_role("radio", name=label).check()
        now = is_only(name)
        assert at <= now < at + 4, (label, at, now)
        at = now
    # The arrow keys do it too.
    page.keyboard.press("ArrowLeft")
    is_only("audio-input")
    page.click("text=Delete this job")
    page.get_by_role("button", name="No", exact=True).click()
    at = is_only("audio-input")
    page.wait_for_function("at => document.querySelector('#audio-input').currentTime > at + 1", arg=at)
    # Not playing, it changes in silence, and to the same place.
    page.evaluate("document.querySelector('#audio-input').pause()")
    page.get_by_role("radio", name="Removed").check()
    rest = page.evaluate(state)
    assert not any(one["on"] for one in rest.values()) and rest["audio-removed"]["seen"], rest
    assert abs(rest["audio-removed"]["at"] - rest["audio-input"]["at"]) < 0.05, rest
    ok("before, after and what was removed play in one player, and change at the same moment")

    # A click on the picture moves the player, and the line in the picture follows it.
    page.get_by_role("radio", name="After").check()
    box = page.locator(".timeline").bounding_box()
    assert page.locator(".timeline svg").count() == 2
    whole = page.evaluate("document.querySelector('#audio-output').duration")
    for part in (0.25, 0.75):
        page.mouse.click(box["x"] + box["width"] * part, box["y"] + box["height"] / 2)
        page.wait_for_function("at => Math.abs(document.querySelector('#audio-output').currentTime - at) < 0.2", arg=whole * part)
        assert abs(float(page.locator("#where").input_value()) - whole * part) < 0.2
    # Every moment of this recording has a click of much the same size, so there is none to go to.
    assert page.get_by_role("button", name="Play the next big repair").count() == 0
    ok("a click on the picture plays from there, and its line follows")


def visits(page, fixtures, folder):
    """One button goes from one big repair to the next, in the version that was chosen."""
    with wave.open(str(fixtures / "clean.wav")) as f:
        params, pcm = f.getparams(), array.array("h", f.readframes(f.getnframes()))
    for at in (3, 9, 16):
        pcm[2 * at * params.framerate] = 30000
    side = Path(folder) / "three clicks.wav"
    with wave.open(str(side), "wb") as f:
        f.setparams(params)
        f.writeframes(pcm.tobytes())
    page.goto(URL)
    page.set_input_files("#recording", side)
    page.get_by_role("button", name="Restore", exact=True).click()
    expect(page.locator("#note")).to_have_text("Finished", timeout=JOB_MS)
    jump = page.get_by_role("button", name="Play the next big repair")
    places = [float(t) for t in jump.get_attribute("data-dreyri-to").split()]
    assert len(places) == 3 and all(abs(a - b) < 0.02 for a, b in zip(places, (2, 8, 15))), places
    page.evaluate("document.querySelectorAll('audio').forEach(a => a.muted = true)")
    # "After" is chosen to begin with, and nothing was played yet.
    for want, name in ((2, "output"), (8, "output"), (15, "input"), (2, "input")):
        if name == "input":
            page.get_by_role("radio", name="Before").check()
        jump.click()
        page.wait_for_function("""([at, id]) => [...document.querySelectorAll("audio")].every(a => a.paused === (a.id !== id))
            && (a => !a.seeking && a.currentTime >= at - 0.02 && a.currentTime < at + 3)(document.getElementById(id))""", arg=[want, f"audio-{name}"])
    ok("a button goes from one big repair to the next, and starts again after the last")

    # The same button marks a stretch from 2 to 3 s and stops it. What it says is what the next press does.
    page.evaluate("document.querySelector('#audio-input').pause()")
    whole = page.evaluate("document.querySelector('#audio-input').duration")
    picture = page.locator("#where")
    stretch, buttons = page.locator(".stretch"), page.locator(".visits button")

    def go(at):
        picture.click(position={"x": picture.bounding_box()["width"] * at / whole, "y": 20})
        page.wait_for_function("at => Math.abs(document.querySelector('#audio-input').currentTime - at) < 0.15", arg=at)

    def turns(name):
        """How often it went back, and the first and last place that was played. Watches until it has gone back once, because a
        slow machine takes a while to begin, and then for a second more."""
        return page.evaluate("""id => new Promise(done => {
            const a = document.getElementById(id), seen = [a.currentTime];
            const back = () => seen.filter((at, i) => i && at < seen[i - 1]).length;
            const end = () => { clearInterval(t); done([back(), Math.min(...seen), Math.max(...seen)]); };
            const late = setTimeout(end, 20000);
            const t = setInterval(() => {
                seen.push(a.currentTime);
                if (seen.at(-1) < seen.at(-2) && back() === 1) { clearTimeout(late); setTimeout(end, 1000); }
            }, 5);
        })""", f"audio-{name}")

    expect(stretch).to_be_hidden()
    expect(buttons.first).to_have_accessible_name("Repeat from here")
    go(2)
    buttons.first.click()
    expect(buttons.first).to_have_accessible_name("Repeat to here")
    go(3)
    buttons.first.click()
    expect(buttons.first).to_have_accessible_name("Stop repeating")
    for name, label in (("input", "Before"), ("output", "After")):
        page.get_by_role("radio", name=label).check()
        page.wait_for_function("id => !document.getElementById(id).paused", arg=f"audio-{name}")
        back, first, last = turns(name)
        assert back >= 1 and 1.8 < first < 2.2 and 2.8 < last < 3.3, (name, back, first, last)
    marked, box = stretch.bounding_box(), picture.bounding_box()
    assert abs(marked["x"] - box["x"] - box["width"] * 2 / whole) < 3 and abs(marked["width"] - box["width"] / whole) < 4, (marked, box)
    # It is still there after the page has changed, and goes along to the next big repair.
    page.click("text=Delete this job")
    page.get_by_role("button", name="No", exact=True).click()
    expect(page.get_by_text("Delete this job")).to_be_visible()
    expect(stretch).to_be_visible()
    expect(buttons.first).to_have_accessible_name("Stop repeating")
    jump.click()
    back, first, last = turns("output")
    assert back >= 1 and 7.9 < first < 8.1 and 8.8 < last < 9.3, (back, first, last)
    buttons.first.click()
    expect(stretch).to_be_hidden()
    page.wait_for_function("() => document.querySelector('#audio-output').currentTime > 10")
    page.evaluate("document.querySelector('#audio-output').pause()")
    ok("a stretch is repeated in whichever version plays, and goes along to another place")


def has_an_address(page, tab, job):
    expect(page).to_have_url(f"{URL}/jobs/{job}")
    page.go_back()
    expect(page).to_have_url(URL + "/")
    expect(page.locator("#recording")).to_be_visible()
    page.go_forward()
    expect(page.locator("#download")).to_be_visible()
    assert page.evaluate("window.same"), "the page was reloaded"
    page.reload()
    expect(page.locator("#download")).to_be_visible()
    other = tab(f"/jobs/{job}")
    expect(other.locator("#download")).to_be_visible()
    ok("the job is at its address: back, forward, a reload and another tab find it")
    return other


def tries_again(page, data, job):
    """The same recording with other settings, without another upload. The first result stays."""
    sent = []
    page.on("request", lambda request: sent.append(request.url) if "upload" in request.url else None)
    page.click("text=Try other settings")
    expect(page).to_have_url(f"{URL}/jobs/{job}/again")
    page.reload()
    expect(page.locator("input[name=clicks]:checked")).to_have_value("strong")
    expect(page.locator("#format")).to_have_value("wav")
    expect(page.locator("input[value=shellac]")).to_be_checked()
    page.click("text=Back to the result")
    expect(page.locator("#download")).to_be_visible()
    page.go_back()
    page.locator("input[name=clicks][value=off]").check()
    page.select_option("#volume", "full")
    page.click("text=Advanced settings") if not page.locator("#speed").is_visible() else None
    for text, fine in (("quick", False), ("33/45", False), ("-61", False), ("151", False), ("2.", False), ("33:45", True),
                       ("446.5 : 440", True), ("+1,5 %", True), ("−60", True), ("150", True), ("", True), ("-2", True)):
        page.fill("#speed", text)
        assert page.locator("#speed").evaluate("e => e.checkValidity()") == fine, text
    page.wait_for_timeout(2500)  # The page asks about the job again and again. That must not undo the choice.
    expect(page.locator("input[name=clicks]:checked")).to_have_value("off")
    expect(page.locator("#speed")).to_have_value("-2")
    page.get_by_role("button", name="Restore again").click()
    page.wait_for_url(lambda url: "/again" not in url)
    expect(page.locator("#note")).to_have_text("Finished", timeout=JOB_MS)
    expect(page.locator("#summary")).to_contain_text("Settings: shellac, clicks off, speed -2. Left clicks alone")
    expect(page.locator("#summary")).to_contain_text("turned it up by")
    expect(page.locator("#summary")).to_contain_text("made it 2.00% slower")
    expect(page.locator("#respeeded")).to_be_visible()
    lengths = [long(page, f"audio-{name}") for name in ("input", "output", "removed")]
    assert max(lengths) - min(lengths) < 0.001 and abs(lengths[0] - 20 / 0.98) < 0.01, lengths
    # The players compare at one level, and the download is louder.
    expect(page.locator("#louder")).to_contain_text("dB louder")
    louder = page.url.split("/")[-1]
    assert page.locator("#audio-output").get_attribute("src") == f"/api/jobs/{louder}/level"
    report = json.loads(get(f"/api/jobs/{louder}/report"))
    assert get(f"/api/jobs/{louder}/level") != get(f"/api/jobs/{louder}/output") and report["rise"]["raised_db"] > 0.5, report["rise"]
    assert report["after"]["true_peak_db"] < -0.9 and report["after"]["clipped_samples"] == 0, report["after"]
    new = page.url.split("/")[-1]
    assert new != job and not sent, sent
    assert (data / new / "input").read_bytes() == (data / job / "input").read_bytes()
    assert (data / new / "output").read_bytes() != (data / job / "output").read_bytes()
    page.goto(f"{URL}/jobs/{job}")
    expect(page.locator("#download")).to_be_visible()
    ok("a recording is restored again with other settings, without another upload")


def rebuilds_peaks(page, data, fixtures):
    """An overloaded recording: the result says so, and other settings rebuild the peaks."""
    loud = data / "loud.wav"
    with wave.open(str(fixtures / "clean.wav")) as f:
        params, pcm = f.getparams(), array.array("h", f.readframes(f.getnframes()))
    top = max(map(abs, pcm))
    with wave.open(str(loud), "wb") as f:
        f.setparams(params)
        f.writeframes(array.array("h", (max(-32768, min(32767, v * 43000 // top)) for v in pcm)).tobytes())
    page.goto(URL)
    page.set_input_files("#recording", loud)
    page.get_by_role("button", name="Restore", exact=True).click()
    expect(page.locator("#note")).to_have_text("Finished", timeout=JOB_MS)
    expect(page.locator(".advice", has_text="recorded too loud")).to_be_visible()
    first = page.url
    page.get_by_role("button", name="Rebuild the peaks").click()
    page.wait_for_url(lambda url: "/jobs/" in url and url != first)
    expect(page.locator("#note")).to_have_text("Finished", timeout=JOB_MS)
    expect(page.locator("#summary")).to_contain_text("clipped peaks")
    expect(page.locator(".advice", has_text="recorded too loud")).to_have_count(0)
    ok("a recording that was too loud says so, and its peaks can be rebuilt")


def fills_dropouts(page, data, fixtures):
    """A tape with one weak moment on the right: it is filled, unless told not to."""
    worn = data / "dropout.wav"
    with wave.open(str(fixtures / "clean.wav")) as f:
        params, pcm = f.getparams(), array.array("h", f.readframes(f.getnframes()))
    for i in range(5000):
        edge = min(i, 4999 - i, 300) / 300
        at = 2 * (8 * params.framerate + i) + 1
        pcm[at] = round(pcm[at] * (1 - 0.75 * edge))
    with wave.open(str(worn), "wb") as f:
        f.setparams(params)
        f.writeframes(pcm.tobytes())
    page.goto(URL)
    page.set_input_files("#recording", worn)
    page.get_by_text("Tape", exact=True).click()
    expect(page.locator("#dropouts")).to_be_checked()
    page.get_by_role("button", name="Restore", exact=True).click()
    expect(page.locator("#note")).to_have_text("Finished", timeout=JOB_MS)
    expect(page.locator("#summary")).to_contain_text("filled 1 dropout,")
    first = page.url
    page.get_by_role("link", name="Try other settings").click()
    page.locator("#dropouts").uncheck()
    page.get_by_role("button", name="Restore", exact=False).click()
    page.wait_for_url(lambda url: "/jobs/" in url and "again" not in url and url != first)
    expect(page.locator("#note")).to_have_text("Finished", timeout=JOB_MS)
    expect(page.locator("#summary")).not_to_contain_text("dropout")
    ok("a dropout of a tape is filled, and left alone when asked to")


def splits(page, data, fixtures):
    """Two recordings with a silence between them, as on a record side. Each comes back as a track."""
    side = data / "side.wav"
    parts = []
    for name in ("clean.wav", "worn_clean.wav"):
        with wave.open(str(fixtures / name)) as f:
            params = f.getparams()
            parts.append(f.readframes(f.getnframes()))
    noise = random.Random(1)
    gap = bytes(2 * 2 * 2 * params.framerate)
    whole = array.array("h", gap + parts[0] + gap + parts[1] + gap)
    # Noise throughout, different in each channel, as on a tape.
    for i, v in enumerate(whole):
        whole[i] = max(-32768, min(32767, v + round(noise.gauss(0, 60))))
    with wave.open(str(side), "wb") as f:
        f.setparams(params)
        f.writeframes(whole.tobytes())
    page.goto(URL)
    page.set_input_files("#recording", side)
    page.check("input[value=tape]")
    page.get_by_role("button", name="Restore", exact=True).click()
    # Nobody asked for these, so the page suggests all of them, one after the other.
    for label, left in (("Turn down the hiss", 2), ("Make it mono", 1), ("Split it into tracks", 0)):
        expect(page.locator("#note")).to_have_text("Finished", timeout=JOB_MS)
        expect(page.locator(".advice")).to_have_count(left + 1)
        before = page.url
        page.get_by_role("button", name=label).click()
        page.wait_for_url(lambda url: url != before)
    expect(page.locator("#note")).to_have_text("Finished", timeout=JOB_MS)
    expect(page.locator(".advice")).to_have_count(0)
    expect(page.locator("#summary")).to_contain_text("Settings: tape, clicks normal, hiss 12 dB, channels mono")
    expect(page.locator("#summary")).to_contain_text("made it mono")
    rows = page.locator("#tracks tbody tr")
    expect(rows).to_have_count(2)
    with page.expect_download() as file:
        rows.nth(1).get_by_role("link").click()
    assert file.value.suggested_filename == "side 02.flac", file.value.suggested_filename
    job = page.url.split("/")[-1]
    assert Path(file.value.path()).read_bytes() == (data / job / "track-2").read_bytes()
    with page.expect_download() as file:
        page.get_by_role("link", name="Download all").click()
    assert file.value.suggested_filename == "side tracks.zip", file.value.suggested_filename
    with zipfile.ZipFile(file.value.path()) as together:
        assert together.testzip() is None
        assert together.namelist() == ["side 01.flac", "side 02.flac"], together.namelist()
        for n in (1, 2):
            assert together.read(f"side 0{n}.flac") == (data / job / f"track-{n}").read_bytes()
    page.get_by_role("link", name="Try other settings").click()
    titles = page.get_by_label("Track titles")
    expect(titles).to_have_value("")
    titles.fill("one\ntwo\nthree")
    page.get_by_label("Tracks", exact=True).select_option("2")
    page.get_by_role("button", name="Restore again").click()
    expect(page.get_by_text("there are 3 titles for 2 tracks")).to_be_visible()
    expect(titles).to_have_value("one\ntwo\nthree")
    titles.fill("Où est-tu?\n\n  <b>Second</b> & last ")
    page.get_by_label("Tracks", exact=True).select_option("")
    before = page.url
    page.get_by_role("button", name="Restore again").click()
    page.wait_for_url(lambda url: url != before and not url.endswith("again"))
    expect(page.locator("#note")).to_have_text("Finished", timeout=JOB_MS)
    expect(rows.nth(0).get_by_role("rowheader")).to_contain_text("Où est-tu?")
    expect(rows.nth(1).get_by_role("rowheader")).to_contain_text("<b>Second</b> & last")
    assert "TITLE=<b>Second</b> & last".encode() in (data / page.url.split("/")[-1] / "track-2").read_bytes()[:5000]
    page.get_by_role("link", name="Try other settings").click()
    expect(titles).to_have_value("Où est-tu?\n<b>Second</b> & last")
    # With times, the tracks begin there.
    titles.fill("0:02 One\n0:05.5 Two\n0:08 Three")
    before = page.url
    page.get_by_role("button", name="Restore again").click()
    page.wait_for_url(lambda url: url != before and not url.endswith("again"))
    expect(page.locator("#note")).to_have_text("Finished", timeout=JOB_MS)
    expect(rows).to_have_count(3)
    expect(rows.nth(1).get_by_role("rowheader")).to_have_text("2  Two")
    report = json.loads((data / page.url.split("/")[-1] / "report.json").read_text())
    assert [t["from_s"] for t in report["tracks"]] == [2, 5.5, 8], report["tracks"]
    page.get_by_role("link", name="Correct where they begin").click()
    expect(titles).to_have_value("0:02.0-0:05.5 One\n0:05.5-0:08.0 Two\n0:08.0-0:46.0 Three")
    titles.fill("0:02.0-0:05.5 One\n0:07.0-0:08.0 Two")
    before = page.url
    page.get_by_role("button", name="Restore again").click()
    page.wait_for_url(lambda url: url != before and not url.endswith("places"))
    expect(page.locator("#note")).to_have_text("Finished", timeout=JOB_MS)
    report = json.loads((data / page.url.split("/")[-1] / "report.json").read_text())
    assert [(t["from_s"], t["seconds"]) for t in report["tracks"]] == [(2, 3.5), (7, 1)], report["tracks"]
    ok("tracks get the titles that are typed in, begin at their times, and a wrong number of them is refused")
    ok("hiss and tracks are pointed out, a button deals with each, and tracks download one by one or as a ZIP file")


def tries_a_part(page, data, fixtures):
    """Half a minute first, then the hiss is learned where the outline is clicked, and then all of it."""
    side = data / "part.wav"
    with wave.open(str(fixtures / "clean.wav")) as f:
        params, pcm = f.getparams(), array.array("h", f.readframes(f.getnframes()))
    second = 2 * params.framerate
    noise = random.Random(2)
    # 20 s of music, 3 s of hiss alone, and 20 s of music. The middle 30 s begin at 6.5 s.
    whole = pcm[:20 * second] + array.array("h", bytes(2 * 3 * second)) + pcm[:20 * second]
    for i, v in enumerate(whole):
        whole[i] = max(-32768, min(32767, v + round(noise.gauss(0, 60))))
    with wave.open(str(side), "wb") as f:
        f.setparams(params)
        f.writeframes(whole.tobytes())
    page.goto(URL)
    page.set_input_files("#recording", side)
    page.select_option("#part", "auto")
    page.get_by_role("button", name="Restore", exact=True).click()
    expect(page.locator("#note")).to_have_text("Finished", timeout=JOB_MS)
    length = lambda: long(page, "audio-output")
    assert abs(length() - 30) < 0.01
    page.get_by_role("button", name="Learn the hiss from a place").click()
    # The marker is where it is quietest to begin with. A click on the outline moves it, and so do the arrow keys.
    outline = page.locator("figure svg").first.bounding_box()
    learn = page.locator(".learn button").first
    expect(learn).to_have_text(re.compile("Learn the hiss at 0:1[345]"))
    page.mouse.click(outline["x"] + outline["width"] * 0.9, outline["y"] + outline["height"] / 2)
    expect(learn).to_have_text(re.compile("Learn the hiss at 0:2[678]"))
    page.mouse.click(outline["x"] + outline["width"] * 14.5 / 30, outline["y"] + outline["height"] / 2)
    expect(learn).to_have_text(re.compile("Learn the hiss at 0:1[45]"))
    page.keyboard.press("ArrowRight")
    if len(sys.argv) > 2:
        page.screenshot(path=sys.argv[2], full_page=True)
    first = page.url
    learn.click()
    page.wait_for_url(lambda url: url != first)
    expect(page.locator("#note")).to_have_text("Finished", timeout=JOB_MS)
    expect(page.locator("#summary")).to_contain_text("hiss 12 dB learned at 2")
    second_try = page.url
    page.get_by_role("button", name="Restore all of it").click()
    page.wait_for_url(lambda url: url != second_try)
    expect(page.locator("#note")).to_have_text("Finished", timeout=JOB_MS)
    assert abs(length() - 43) < 0.01
    with page.expect_download() as file:
        page.click("#settings")
    assert file.value.suggested_filename == "part restored.flac.moroi.json", file.value.suggested_filename
    notes = json.loads(Path(file.value.path()).read_text())["settings"]
    start, end = map(float, notes["noise_sample"].split("-"))
    assert 20 <= start < end <= 23.1 and notes["denoise"] == 12 and notes["part"] is None, notes
    ok("settings are tried on 30 seconds, the hiss is learned on the outline, and the settings can be saved")


def deletes(page, data, job):
    page.click("text=Delete this job")
    page.get_by_role("button", name="No", exact=True).click()
    page.click("text=Delete this job")
    page.click("text=Yes, delete")
    expect(page.locator("[role=alert]")).to_contain_text("no such job")
    assert not (data / job).exists()
    ok("deleting asks first, and removes the files")


def takes_large_parts():
    """Scripts may send as much at a time as /api/info says."""
    def ask(method, path, body, kind):
        request = urllib.request.Request(URL + path, body, {"Content-Type": kind}, method=method)
        with urllib.request.urlopen(request) as answer:
            return json.loads(answer.read())

    most = json.loads(get("/api/info"))["part_bytes"]
    order = {"name": "a.wav", "size": most + 1, "preset": "vinyl", "format": "wav", "undo_riaa": False}
    job = ask("POST", "/api/jobs", json.dumps(order).encode(), "application/json")["id"]
    part = ask("PUT", f"/api/jobs/{job}/input?offset=0", bytes(most), "application/octet-stream")
    assert part["received"] == most, part
    ok("a script can upload in parts as large as the server says")


def opens_compressed(page, data, fixtures):
    """Before and after of an MP3 and an M4A have the same length, to the sample."""
    for name, codec in (("Side A.mp3", "libmp3lame"), ("Memo.m4a", "aac"), ("Memo.m4a", "alac")):
        side = data / name
        made = ["ffmpeg", "-v", "error", "-y", "-i", fixtures / "damaged.wav", "-c:a", codec, "-b:a", "192k", side]
        subprocess.run(made, check=True)
        page.click("text=Restore another")
        expect(page).to_have_url(URL + "/")
        page.set_input_files("#recording", side)
        page.get_by_role("button", name="Restore").click()
        expect(page.locator("#note")).to_have_text("Finished", timeout=JOB_MS)
        job = page.locator("#download").get_attribute("href").split("/")[3]
        long = lambda part: int.from_bytes(get(f"/api/jobs/{job}/{part}")[21:26], "big") & 0xFFFFFFFFF
        assert long("input") == long("output") == 882000, (codec, long("input"), long("output"))
    ok("MP3 and M4A files are restored, and before and after are in step")


def takes_drops(page, fixtures):
    """Files dropped near the edges of the panel, also when one is chosen already. Anywhere else the browser would open them."""
    page.goto(URL)
    mouse = page.context.new_cdp_session(page)
    for name, across, down in (("worn.wav", 0.95, 0.1), ("clean.wav", 0.05, 0.9), ("worn.wav", 0.95, 0.9), ("clean.wav", 0.05, 0.05), ("worn.wav", 0.5, 0.5)):
        box = page.locator(".drop").bounding_box()
        at = {"x": box["x"] + box["width"] * across, "y": box["y"] + box["height"] * down}
        files = {"items": [], "files": [str(fixtures / name)], "dragOperationsMask": 1}
        for kind in ("dragEnter", "dragOver", "drop"):
            mouse.send("Input.dispatchDragEvent", {"type": kind, "data": files, **at})
        page.wait_for_function("name => document.querySelector('#recording')?.files[0]?.name === name", arg=name, timeout=5_000)
    ok("a file can be dropped anywhere on the panel, and another one after it")


def refuses(page):
    page.click("text=Restore another")
    expect(page).to_have_url(URL + "/")
    page.set_input_files("#recording", {"name": "no.wav", "mimeType": "audio/wav", "buffer": b"hello"})
    page.get_by_role("button", name="Restore").click()
    expect(page.locator("#note.failed")).to_have_text("Not a WAV, FLAC, MP3 or M4A file.", timeout=15_000)
    ok("a file that isn't audio fails with a reason")


def long_recording(folder, fixtures):
    """Two minutes, because 20 seconds can be done before the server is stopped."""
    path = folder / "long.wav"
    with wave.open(str(fixtures / "damaged.wav"), "rb") as f:
        form, sound = f.getparams(), f.readframes(f.getnframes())
    with wave.open(str(path), "wb") as f:
        f.setparams(form)
        for _ in range(6):
            f.writeframes(sound)
    return path


def outlives_a_restart(page, data, fixtures, server):
    page.click("text=Restore another")
    expect(page).to_have_url(URL + "/")
    pieces = 0

    def lose_some(route):
        nonlocal pieces
        pieces += 1
        route.abort() if pieces in (2, 3, 7) else route.continue_()

    page.route("**/_dreyri/upload", lose_some)
    page.set_input_files("#recording", long_recording(data.parent, fixtures))
    page.evaluate("window.same = true")
    page.get_by_role("button", name="Restore").click()
    expect(page.locator("progress")).to_be_visible(timeout=60_000)
    assert pieces > 7
    address = page.url
    time.sleep(1)  # So that the job is under way.
    assert page.locator("#note").inner_text() != "Finished"
    stop(server)
    server = start(data)
    try:
        expect(page.locator("#note")).to_have_text("Finished", timeout=JOB_MS)
        assert page.evaluate("window.same") and page.url == address, "the page was reloaded"
        assert not list((data / "uploads").iterdir()), "an upload was left behind"
    except BaseException:
        server.kill()
        raise
    ok("lost pieces go again, and a job and its page outlive a restart")
    return server


def main():
    fixtures = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as playwright:
        data = Path(folder) / "data"
        browser = playwright.chromium.launch()
        errors = []

        def tab(path="/", **options):
            page = browser.new_context(**options).new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(URL + path)
            expect(page.locator("#dreyri[data-online]")).to_be_visible()
            return page

        server = start(data)
        try:
            page = tab()
            job = restores(page, data, fixtures)
            plays(page)
            other = has_an_address(page, tab, job)
            tries_again(other, data, job)
            deletes(other, data, job)
            rebuilds_peaks(other, data, fixtures)
            fills_dropouts(other, data, fixtures)
            splits(other, data, fixtures)
            tries_a_part(other, data, fixtures)
            visits(other, fixtures, folder)
            takes_large_parts()
            opens_compressed(page, data, fixtures)
            refuses(page)
            server = outlives_a_restart(page, data, fixtures, server)
            takes_drops(page, fixtures)

            phone = tab(viewport={"width": 375, "height": 700})
            phone.locator("summary").click()
            assert phone.evaluate("document.documentElement.scrollWidth <= 375")
            ok("nothing is wider than a phone")

            for path in ("/jobs/x", "/jobs/../server", "/api/jobs/" + "0" * 32):
                try:
                    get(path)
                except urllib.error.HTTPError as error:
                    assert error.code == 404, (path, error.code)
                else:
                    raise AssertionError(f"{path} exists")
            ok("other addresses are a 404")
            assert not errors, errors
            stop(server)
        finally:
            if server.poll() is None:
                server.kill()


main()
