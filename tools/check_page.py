"""Tries the page of build/moroi-server in Chromium: check_page.py FIXTURES

FIXTURES is the folder that make_fixture.py wrote. Needs: pip install playwright && playwright install chromium
"""
import json
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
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
            get("/_dreyri/health")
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


def restores(page, data, fixtures):
    page.locator("summary").click()
    page.select_option("#format", "wav")
    page.locator("input[value=shellac]").check()
    page.select_option("#clicks", "strong")
    page.set_input_files("#recording", fixtures / "worn.wav")
    page.evaluate("window.same = true")
    page.get_by_role("button", name="Restore").click()
    expect(page.locator("#note")).to_have_text("Finished", timeout=JOB_MS)
    clicks = page.locator("tr", has_text="Clicks per minute").locator("td").all_inner_texts()
    assert float(clicks[0]) > 1000 and float(clicks[1]) < 10, clicks

    assert page.locator("figure svg").bounding_box()["height"] > 100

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
    """Every recording plays and jumps, and goes on playing while the page changes around it."""
    expect(page.locator(".players b")).to_have_text(["Before", "After", "Removed"])
    for player in page.locator("audio").all():
        length = player.evaluate("""a => new Promise((ok, no) => {
            a.onerror = () => no(a.error.message); a.muted = true
            a.onseeked = () => a.play().then(() => ok(a.duration), no)
            const jump = () => a.currentTime = a.duration - 5
            a.readyState ? jump() : a.onloadedmetadata = jump
        })""")
        assert 19 < length < 21, length
        page.click("text=Delete this job")
        page.get_by_role("button", name="No", exact=True).click()
        page.wait_for_function("a => a.currentTime > a.duration - 4.5 && !a.paused", arg=player.element_handle())
        player.evaluate("a => a.pause()")
    ok("the recording before and after, and what was removed, can be played from any place")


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
    expect(page.locator("#clicks")).to_have_value("strong")
    expect(page.locator("#format")).to_have_value("wav")
    expect(page.locator("input[value=shellac]")).to_be_checked()
    page.click("text=Back to the result")
    expect(page.locator("#download")).to_be_visible()
    page.go_back()
    page.select_option("#clicks", "off")
    page.wait_for_timeout(2500)  # The page asks about the job again and again. That must not undo the choice.
    expect(page.locator("#clicks")).to_have_value("off")
    page.get_by_role("button", name="Restore again").click()
    page.wait_for_url(lambda url: "/again" not in url)
    expect(page.locator("#note")).to_have_text("Finished", timeout=JOB_MS)
    expect(page.locator("#summary")).to_contain_text("Settings: shellac, clicks off. Left clicks alone")
    new = page.url.split("/")[-1]
    assert new != job and not sent, sent
    assert (data / new / "input").read_bytes() == (data / job / "input").read_bytes()
    assert (data / new / "output").read_bytes() != (data / job / "output").read_bytes()
    page.goto(f"{URL}/jobs/{job}")
    expect(page.locator("#download")).to_be_visible()
    ok("a recording is restored again with other settings, without another upload")


def deletes(page, data, job):
    page.click("text=Delete this job")
    page.get_by_role("button", name="No", exact=True).click()
    page.click("text=Delete this job")
    page.click("text=Yes, delete")
    expect(page.locator("[role=alert]")).to_contain_text("no such job")
    assert not (data / job).exists()
    ok("deleting asks first, and removes the files")


def refuses(page):
    page.click("text=Restore another")
    expect(page).to_have_url(URL + "/")
    page.set_input_files("#recording", {"name": "no.wav", "mimeType": "audio/wav", "buffer": b"hello"})
    page.get_by_role("button", name="Restore").click()
    expect(page.locator("#note.failed")).to_have_text("Not a WAV or FLAC file.", timeout=15_000)
    ok("a file that isn't audio fails with a reason")


def outlives_a_restart(page, data, fixtures, server):
    page.click("text=Restore another")
    expect(page).to_have_url(URL + "/")
    pieces = 0

    def lose_some(route):
        nonlocal pieces
        pieces += 1
        route.abort() if pieces in (2, 3, 7) else route.continue_()

    page.route("**/_dreyri/upload", lose_some)
    page.set_input_files("#recording", fixtures / "damaged.wav")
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
            refuses(page)
            server = outlives_a_restart(page, data, fixtures, server)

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
