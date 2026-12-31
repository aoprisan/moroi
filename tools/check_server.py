#!/usr/bin/env python3
"""Tries to break the server: `python3 tools/check_server.py build/fixture`. Needs build/moroi-server.

It kills the server and its workers in the middle of a job, sends what no browser would, and looks at what others on the same
machine could see. `moroi-jobs/jobs_tests.blood` has the full disk and the power cut.
"""

import atexit
import errno
import json
import os
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

SERVER = str(Path("build/moroi-server").resolve())
PORT = 8194
PART = 4_194_304


def ok(text):
    print(f"ok  {text}", flush=True)


def call(method, path, body=None, headers=None):
    """The status, the headers and the body of the answer."""
    headers = {"Content-Type": "application/json"} | (headers or {})
    request = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as answer:
            return answer.status, answer.headers, answer.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def ask(method, path, body=None):
    status, _, text = call(method, path, body)
    assert status < 300, (method, path, status, text)
    return json.loads(text) if text else None


def order(size, **more):
    return json.dumps({"name": "Side A.wav", "size": size, "preset": "shellac", "format": "flac", "undo_riaa": False} | more).encode()


def upload(data, **more):
    job = ask("POST", "/api/jobs", order(len(data), **more))["id"]
    for at in range(0, len(data), PART):
        ask("PUT", f"/api/jobs/{job}/input?offset={at}", data[at : at + PART])
    return job


def until(what, test, seconds=30):
    end = time.time() + seconds
    while time.time() < end:
        found = test()
        if found:
            return found
        time.sleep(0.05)
    raise AssertionError(f"never: {what}")


def port_is_free():
    with socket.socket() as line:
        line.settimeout(1)
        return line.connect_ex(("127.0.0.1", PORT)) == errno.ECONNREFUSED


class Server:
    def __init__(self, data):
        self.data = data
        self.log = open(data.parent / "log", "a+")
        # The system takes some milliseconds to give back the port of a server that was killed.
        until(f"port {PORT} is free, or is something else on it?", port_is_free, 5)
        self.run = subprocess.Popen([SERVER, "serve", str(data), "--port", str(PORT)], stderr=self.log)
        # Whatever goes wrong, it doesn't outlive this check.
        atexit.register(self.run.kill)
        until("the server answers", self.answers)

    def answers(self):
        assert self.run.poll() is None, "the server ended"
        try:
            # Its health is fine some milliseconds before this is; until then there is a 503.
            return call("GET", "/api/info")[0] == 200
        except (urllib.error.URLError, ConnectionError):
            return False

    def end(self, how=signal.SIGTERM):
        self.run.send_signal(how)
        code = self.run.wait(30)
        self.log.close()
        return code


def workers(data):
    """The processes that work on jobs in `data`, as their numbers and command lines."""
    lines = subprocess.run(["ps", "-A", "-ww", "-o", "pid=,args="], capture_output=True, text=True, check=True).stdout.splitlines()
    return {int(line.split()[0]): line for line in lines if any(f" work {d} " in line for d in (data, data.resolve()))}


def working(job):
    return lambda: ask("GET", f"/api/jobs/{job}")["phase"] == "Working"


def finished(job):
    status = ask("GET", f"/api/jobs/{job}")
    return status if status["phase"] in ("Done", "Failed") else None


def keeps_to_itself(folder, long):
    data = folder / "own"
    server = Server(data)
    job = upload(long)
    until("the job begins", working(job))
    assert stat.S_IMODE(data.stat().st_mode) == 0o700
    for at, folders, files in os.walk(data):
        for name in folders:
            assert stat.S_IMODE((Path(at) / name).stat().st_mode) & 0o077 == 0, name
    lines = list(workers(data).values())
    assert len(lines) == 1 and job not in lines[0], lines
    ok("others on the machine can't list the jobs, and don't see their names in the list of processes")

    # A worker that dies takes nothing with it, and the next job goes on.
    os.kill(next(iter(workers(data))), signal.SIGKILL)
    status = until("the job fails", lambda: finished(job))
    assert status["phase"] == "Failed" and "unexpectedly" in status["note"]
    left = {p.name for p in (data / job).iterdir()}
    assert left == {"job.json", "state.json", ".worker.lock"}, left
    ok("a worker that is killed fails its job alone, and its recording goes")
    assert server.end() == 0


def survives_crashes(folder, long, short):
    data = folder / "crash"
    server = Server(data)
    job = upload(long)
    # Twice it goes on after the crash. The third time it could be the job that causes them.
    for _ in range(3):
        until("the job begins", working(job))
        old = set(workers(data))
        assert len(old) == 1
        server.end(signal.SIGKILL)
        assert set(workers(data)) == old, "without a server the worker went on, or this check tests nothing"
        server = Server(data)
        assert not old & set(workers(data)), "the old worker still runs next to the new one"
    status = finished(job)
    assert status and status["phase"] == "Failed" and "interrupted 3 times" in status["note"], status
    ok("a server that is killed ends the old worker when it is back, and gives up a job that was interrupted three times")

    job = upload(long)
    until("the job begins", working(job))
    assert server.end() == 0 and not workers(data)
    assert json.loads((data / job / "state.json").read_text())["phase"] == "Queued" and not (data / job / "tries").exists()
    ok("a server that is stopped takes its worker along, and keeps the job for the next start")
    # So that the long one doesn't run again.
    (data / job / "state.json").write_text(json.dumps({"phase": "Failed", "note": "", "percent": 0, "since_ms": 0}))
    server = Server(data)
    job = upload(short)
    assert until("the job ends", lambda: finished(job))["phase"] == "Done"
    assert server.end() == 0


def raw(text, wait=5):
    with socket.create_connection(("127.0.0.1", PORT), timeout=wait) as line:
        try:
            line.sendall(text)
            return line.recv(200)
        except ConnectionError:
            return b""


def refuses_nonsense(folder, short):
    data = folder / "open"
    data.mkdir(mode=0o755)
    os.chmod(data, 0o755)
    server = Server(data)
    assert "chmod 700" in (folder / "log").read_text()
    ok("a data folder that others can list gets a warning")

    for body, field in [
        (order(10, denoize=12), "denoize"),
        (order(10, denoise="12"), "denoise"),
        (b'{"size":1}', "name"),
        (b"[" * 100_000, None),
        (order(10)[:-1] + b',"x":' + b"[" * 100_000 + b"]" * 100_000 + b"}", None),
        (b"\xff\xfe", None),
    ]:
        status, _, text = call("POST", "/api/jobs", body)
        assert status == 400 and json.loads(text)["code"] == "bad_order", text
        assert field is None or f'"{field}"' in json.loads(text)["message"], text
    assert call("POST", "/api/jobs", order(10, noise_sample="9" * 3_000_000))[0] == 422
    assert call("POST", "/api/jobs", b"x" * (PART + 1))[0] == 413
    assert not [p for p in data.iterdir() if len(p.name) == 32]
    ok("orders with unknown, wrong, endless or nested settings are refused, with the name of the field")

    # A page of another site can make a browser send these.
    for headers in [{"Origin": "https://evil.example"}, {"Sec-Fetch-Site": "cross-site"}, {"Content-Type": "text/plain"}]:
        assert call("POST", "/api/jobs", order(10), headers)[0] in (403, 415), headers
    status, headers, _ = call("GET", "/", headers={"Origin": "https://evil.example"})
    assert status == 200 and "Access-Control-Allow-Origin" not in headers and "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    ok("pages of other sites can't start a job, read an answer or frame the page")

    name = 'a"\r\nX-Evil: 1\r\n\r\n<script>.wav'
    job = upload(short, name=name)
    assert until("the job ends", lambda: finished(job))["phase"] == "Done"
    for part in ("input", "output", "removed", "settings"):
        status, headers, _ = call("GET", f"/api/jobs/{job}/{part}")
        assert status == 200 and "X-Evil" not in headers and headers["Content-Disposition"].startswith("attachment; ")
        assert headers["X-Content-Type-Options"] == "nosniff" and headers["Cache-Control"] == "no-store"
        assert headers["Content-Type"] in ("audio/wav", "audio/flac", "application/json")
    ok("a file's name gets into no header, and nothing that was uploaded is served as a page")

    for path in ("..%2f..%2fetc%2fpasswd", f"{job}%2f..%2f{job}", job.upper(), job + "%00", "." * 32):
        assert call("GET", f"/api/jobs/{path}")[0] in (400, 404), path
    for path in (f"{job}/tracks/..%2finput", f"{job}/tracks/0", f"{job}/pid", f"{job}/job.json"):
        assert call("GET", f"/api/jobs/{path}")[0] in (400, 404), path
    ok("no address leads out of a job")

    for text in [
        b"\0" * 5000,
        b"GET /" + b"a" * 200_000 + b" HTTP/1.1\r\n\r\n",
        b"GET / HTTP/1.1\r\n" + b"X: y\r\n" * 20_000 + b"\r\n",
        b"POST /api/jobs HTTP/1.1\r\nHost: x\r\nContent-Length: -1\r\n\r\n",
        b"POST /api/jobs HTTP/1.1\r\nHost: x\r\nContent-Length: 4\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n",
        b"POST /api/jobs HTTP/1.1\r\nHost: x\r\nContent-Length: 4\r\nContent-Length: 5\r\n\r\nabcde",
    ]:
        said = raw(text)
        assert said == b"" or said.startswith(b"HTTP/1.1 4"), said
    # Many that never finish their request don't keep others out.
    idle = [socket.create_connection(("127.0.0.1", PORT)) for _ in range(150)]
    for line in idle:
        line.sendall(b"GET / HTTP/1.1\r\nHo")
    began = time.time()
    assert call("GET", "/")[0] == 200 and time.time() - began < 2
    for line in idle:
        line.close()
    assert server.answers()
    ok("broken requests are refused, and 150 that never end keep nobody out")
    assert server.end() == 0


def main():
    fixture = Path(sys.argv[1])
    with wave.open(str(fixture / "worn.wav")) as f:
        settings, sound = f.getparams(), f.readframes(f.getnframes())
    second = settings.framerate * settings.nchannels * settings.sampwidth
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)

        def recording(data):
            path = folder / "made.wav"
            with wave.open(str(path), "wb") as f:
                f.setparams(settings)
                f.writeframes(data)
            return path.read_bytes()

        # Long enough that every kill comes in the middle.
        long, short = recording(sound * 9), recording(sound[: 3 * second])
        keeps_to_itself(folder, long)
        survives_crashes(folder, long, short)
        refuses_nonsense(folder, short)


main()
