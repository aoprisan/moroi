"""A terminal to try `moroi-tui` in: keys go in, and what a person would see comes out. Needs `pyte`."""

import fcntl
import html
import os
import pty
import select
import signal
import struct
import termios
import time

import pyte

UP, DOWN, RIGHT, LEFT = "\x1b[A", "\x1b[B", "\x1b[C", "\x1b[D"
ENTER, TAB, ESC, BACKSPACE, CTRL_C = "\r", "\t", "\x1b", "\x7f", "\x03"


class Screen(pyte.Screen):
    """`pyte` ignores the codes that scroll a part of the screen."""

    def scroll_up(self, count=1):
        at, self.cursor.y = self.cursor.y, self.margins.bottom if self.margins else self.lines - 1
        for _ in range(count or 1):
            self.index()
        self.cursor.y = at

    def scroll_down(self, count=1):
        at, self.cursor.y = self.cursor.y, self.margins.top if self.margins else 0
        for _ in range(count or 1):
            self.reverse_index()
        self.cursor.y = at


class Stream(pyte.ByteStream):
    csi = {**pyte.ByteStream.csi, "S": "scroll_up", "T": "scroll_down"}
    events = pyte.ByteStream.events | {"scroll_up", "scroll_down"}


class Terminal:
    def __init__(self, args, env=None, cwd=None, cols=80, rows=24):
        self.screen = Screen(cols, rows)
        self.stream = Stream(self.screen)
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            if cwd:
                os.chdir(cwd)
            os.execve(args[0], args, {**os.environ, "TERM": "xterm-256color", "COLORTERM": "truecolor", **(env or {})})
        self.resize(cols, rows)

    def resize(self, cols, rows):
        self.screen.resize(rows, cols)
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    def take(self):
        """Shows what has come. False at the end."""
        try:
            data = os.read(self.fd, 65536)
        except OSError:
            return False
        self.stream.feed(data)
        return bool(data)

    def read(self, seconds=0.3):
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0:
            if select.select([self.fd], [], [], left)[0]:
                if not self.take():
                    return

    def text(self):
        return "\n".join(line.rstrip() for line in self.screen.display)

    def send(self, keys, seconds=0.3):
        os.write(self.fd, keys.encode())
        self.read(seconds)

    def paste(self, text):
        self.send(f"\x1b[200~{text}\x1b[201~")

    def click(self, what, dx=0):
        """Clicks on the first place that shows `what`."""
        for row, line in enumerate(self.screen.display):
            if what in line:
                col = line.index(what) + dx
                self.send(f"\x1b[<35;{col + 1};{row + 1}M\x1b[<0;{col + 1};{row + 1}M\x1b[<0;{col + 1};{row + 1}m")
                return
        raise AssertionError(f"no {what!r} in:\n{self.text()}")

    def wait(self, what, seconds=60):
        end = time.monotonic() + seconds
        while what not in self.text():
            assert time.monotonic() < end, f"no {what!r} in:\n{self.text()}"
            self.read(0.1)
        self.settle()

    def settle(self):
        """Reads the rest of what is being drawn: the top of the screen can be new while the rest is still old."""
        end = time.monotonic() + 1
        while time.monotonic() < end and select.select([self.fd], [], [], 0.1)[0]:
            if not self.take():
                return

    def ended(self, seconds=10):
        """The exit status."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.read(0.1)
            pid, status = os.waitpid(self.pid, os.WNOHANG)
            if pid:
                return os.waitstatus_to_exitcode(status)
        os.kill(self.pid, signal.SIGKILL)
        raise AssertionError(f"it did not end:\n{self.text()}")

    def html(self):
        """The screen as a page, to take a picture of."""
        def color(name, other):
            names = {"default": other, "black": "#000", "white": "#eee"}
            return names.get(name) or (f"#{name}" if len(name) == 6 else name)

        lines = []
        for y in range(self.screen.lines):
            cells = []
            for x in range(self.screen.columns):
                c = self.screen.buffer[y][x]
                fg, bg = color(c.fg, "#e6e8f2"), color(c.bg, "#11131f")
                if c.reverse:
                    fg, bg = bg, fg
                style = f"color:{fg};background:{bg}" + (";font-weight:700" if c.bold else "") + (";text-decoration:underline" if c.underscore else "")
                cells.append(f'<i style="{style}">{html.escape(c.data)}</i>')
            lines.append("<div>" + "".join(cells) + "</div>")
        return (
            "<meta charset=utf-8><style>body{margin:0;background:#11131f;display:inline-block}div{display:flex;height:20px}"
            "i{font:15px/20px 'DejaVu Sans Mono',monospace;width:9px;height:20px;white-space:pre;overflow:hidden}</style>" + "".join(lines)
        )
