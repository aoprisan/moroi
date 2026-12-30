"""Builds random but valid MP3 files. They use what encoders hardly ever do: every code book, mixed blocks, intensity
stereo, free bit rates and any number of bits borrowed from the frames before.

The code books and bands are read from moroi-codecs/tables.blood. That those are right shows when other decoders agree.
"""

import re
from pathlib import Path

import numpy as np

source = (Path(__file__).resolve().parent.parent / "moroi-codecs/tables.blood").read_text()


def table(name):
    text = re.search(name + r": [^=]*= \[(.*?)\n?\]\n", source, re.S)[1]
    rows = re.findall(r"\[([^\]]*)\]", text)
    ints = lambda t: [int(x) for x in re.findall(r"-?\d+", t)]
    return [ints(r) for r in rows] if rows else ints(text)


SIDES, BOOK_OF, LIN = table("BOOK_SIDES"), table("BOOK_OF"), table("MORE_BITS")
LONG, SHORT = table("LONG_BANDS"), table("SHORT_BANDS")
all_bits, all_codes = table("CODE_BITS"), table("CODES")
all_books, spot = [], 0
for n in [s * s for s in SIDES] + [16, 16]:
    all_books.append((all_bits[spot : spot + n], all_codes[spot : spot + n]))
    spot += n
books = {n: all_books[b] for n, b in enumerate(BOOK_OF) if b != 99}
quads = {"A": all_books[15], "B": all_books[16]}
src = lambda n: n
RATES = [44100, 48000, 32000, 22050, 24000, 16000, 11025, 12000, 8000]
SL1 = [0, 0, 0, 0, 3, 1, 1, 1, 2, 2, 2, 3, 3, 3, 4, 4]
SL2 = [0, 1, 2, 3, 0, 1, 2, 3, 1, 2, 3, 1, 2, 3, 2, 3]
RUNS = [
    [[6, 5, 5, 5], [9, 9, 9, 9], [6, 9, 9, 9]],
    [[6, 5, 7, 3], [9, 9, 12, 6], [6, 9, 12, 6]],
    [[11, 10, 0, 0], [18, 18, 0, 0], [15, 18, 0, 0]],
    [[7, 7, 7, 0], [12, 12, 12, 0], [6, 15, 12, 0]],
    [[6, 6, 6, 3], [12, 9, 9, 6], [6, 12, 9, 6]],
    [[8, 8, 5, 0], [15, 12, 9, 0], [6, 18, 9, 0]],
]


class B:
    def __init__(s):
        s.v = 0
        s.n = 0

    def put(s, x, n):
        assert 0 <= x < (1 << n) or n == 0, (x, n)
        s.v = (s.v << n) | (x if n else 0)
        s.n += n

    def add(s, o):
        s.v = (s.v << o.n) | o.v
        s.n += o.n

    def bytes(s, size):
        return (s.v << (size * 8 - s.n)).to_bytes(size, "big")


def build(
    seed,
    row,
    mode,
    frames=60,
    mixed_ok=True,
    intensity=None,
    free=False,
    kbps=None,
    crc=False,
    reservoir=False,
    illegal=False,
    legal=True,
):
    r = np.random.default_rng(seed)
    R = lambda a, b: int(r.integers(a, b + 1))
    low = row >= 3
    ngr = 1 if low else 2
    ch = 1 if mode == 3 else 2
    br = 14
    kb = kbps or (160 if low else 320)
    base = (72000 if low else 144000) * kb // RATES[row]
    out = b""
    types = [0] * ch
    bank = 0
    pend = b""  # reservoir: bytes of earlier frames left free
    side_n = (17 if ch == 2 else 9) if low else (32 if ch == 2 else 17)
    recs = []
    for fr in range(frames):
        ext = 0 if mode != 1 else (R(0, 3) if intensity is None else intensity * 1 + 2 * R(0, 1))
        main = B()
        parts = []
        room = (base - 4 - side_n - 2) * 8 // (ngr * ch)
        for g in range(ngr):
            for c in range(ch):
                m = B()
                if legal:
                    if mode == 1 and c == 1:
                        types[1] = types[0]
                    else:
                        types[c] = {0: [0, 1], 1: [2, 2], 2: [2, 3], 3: [0, 1]}[types[c]][R(0, 1)]
                        mixes = mixed_ok and R(0, 1)
                    bt = types[c]
                    sw = int(bt > 0)
                    mix = int(bt == 2 and mixes)
                else:
                    sw = R(0, 2) > 0
                    bt = R(1, 3) if sw else 0
                    mix = int(sw and bt == 2 and mixed_ok and R(0, 1))
                IS = low and c == 1 and ext & 1
                quant = []
                # numbers
                pairs = R(0, min(288, room // 26)) if R(0, 5) else 0
                if c == 1 and ext & 1:
                    pairs = min(pairs, R(0, 60))
                if sw:
                    tabs = [R(0, 31) for _ in range(2)] + [0]
                    b2 = (
                        3 * SHORT[row][3]
                        if (bt == 2 and not mix)
                        else 36 if bt == 2 and 3 <= row <= 5 else LONG[row][8]
                    )
                    b3 = 576
                    r0 = r1 = 0
                else:
                    tabs = [R(0, 31) for _ in range(3)]
                    r0 = R(0, 15)
                    r1 = R(0, 7)
                    b2 = LONG[row][r0 + 1]
                    b3 = LONG[row][min(r0 + r1 + 2, 22)]
                tabs = [t if t not in (4, 14) else 5 for t in tabs]
                h = B()
                top = 1
                q = np.zeros(576, int)
                for i in range(0, 2 * pairs, 2):
                    t = tabs[0] if i < b2 else tabs[1] if i < b3 else tabs[2]
                    if t == 0:
                        continue
                    bits, codes = books[src(t)]
                    w = int(len(bits) ** 0.5)
                    lim = w - 1 + ((1 << LIN[t]) - 1 if LIN[t] else 0)
                    x, y = [
                        min(lim, int(r.exponential(1 + min(lim, 40) * 0.35))) if R(0, 30) else R(0, lim) for _ in "xy"
                    ]
                    cx, cy = min(x, w - 1), min(y, w - 1)
                    h.put(codes[cx * w + cy], bits[cx * w + cy])
                    for v, cv in ((x, cx), (y, cy)):
                        if cv == 15 and LIN[t]:
                            h.put(v - 15, LIN[t])
                        if v:
                            h.put(R(0, 1), 1)
                    top = max(top, x, y)
                c1 = R(0, 1)
                n4 = R(0, (576 - 2 * pairs) // 4) if R(0, 2) else 0
                if c == 1 and ext & 1:
                    n4 = min(n4, R(0, 10))
                bits, codes = quads["AB"[c1]]
                for _ in range(n4):
                    v = R(0, 15) if R(0, 1) else 0
                    h.put(codes[v], bits[v])
                    for k in (8, 4, 2, 1):
                        if v & k:
                            h.put(R(0, 1), 1)
                gain = min(255, max(0, int(210 + 4 * np.log2(0.03 / top ** (4 / 3))) + R(-4, 4)))
                # factors
                if not low:
                    lim7 = 7 if c == 1 and ext & 1 else 15
                    sc = R(0, 15)
                    a, b = SL1[sc], SL2[sc]
                    share = 0
                    if g == 1 and bt != 2 and not last_short[c]:
                        share = R(0, 15)
                    if g == 1:
                        scf[c] = share
                    if bt != 2:
                        for k, (lo, hi) in enumerate(((0, 6), (6, 11), (11, 16), (16, 21))):
                            if not (g == 1 and (share >> (3 - k)) & 1):
                                for _ in range(lo, hi):
                                    n = a if k < 2 else b
                                    m.put(R(0, min(lim7, (1 << n) - 1)) if n else 0, n)
                    else:
                        for _ in range(8 + 9 if mix else 18):
                            m.put(R(0, min(lim7, (1 << a) - 1)) if a else 0, a)
                        for _ in range(18):
                            m.put(R(0, min(lim7, (1 << b) - 1)) if b else 0, b)
                    if g == 0:
                        if c == 0:
                            scf = [0] * 2
                            last_short = [False] * 2
                        last_short[c] = bt == 2
                else:
                    sc = R(0, 511)
                    kind = 0 if bt != 2 else 2 if mix else 1
                    if IS:
                        hh = sc >> 1
                        if hh < 180:
                            w, s = 3, [hh // 36, hh % 36 // 6, hh % 6, 0]
                        elif hh < 244:
                            w, s = 4, [(hh - 180) >> 4, ((hh - 180) >> 2) & 3, (hh - 180) & 3, 0]
                        else:
                            w, s = 5, [(hh - 244) // 3, (hh - 244) % 3, 0, 0]
                    elif sc < 400:
                        w, s = 0, [(sc >> 4) // 5, (sc >> 4) % 5, (sc >> 2) & 3, sc & 3]
                    elif sc < 500:
                        w, s = 1, [((sc - 400) >> 2) // 5, ((sc - 400) >> 2) % 5, (sc - 400) & 3, 0]
                    else:
                        w, s = 2, [(sc - 500) // 3, (sc - 500) % 3, 0, 0]
                    for k in range(4):
                        for _ in range(RUNS[w][kind][k]):
                            hi = (1 << s[k]) - 1
                            m.put(
                                (
                                    R(
                                        0,
                                        min(
                                            hi - (1 if IS and not illegal and hi else 0),
                                            15 if IS and not illegal else 31,
                                        ),
                                    )
                                    if s[k]
                                    else 0
                                ),
                                s[k],
                            )
                if m.n + h.n > 4095 or m.n + h.n > room:
                    h = B()
                    pairs = 0
                m.add(h)
                main.add(m)
                p = B()
                p.put(m.n, 12)
                p.put(pairs, 9)
                p.put(gain, 8)
                p.put(sc, 9 if low else 4)
                p.put(int(sw), 1)
                if sw:
                    p.put(bt, 2)
                    p.put(mix, 1)
                    [p.put(t, 5) for t in tabs[:2]]
                    [p.put(R(0, 3), 3) for _ in range(3)]
                else:
                    [p.put(t, 5) for t in tabs]
                    p.put(r0, 4)
                    p.put(r1, 3)
                if not low:
                    p.put(R(0, 1), 1)
                p.put(R(0, 1), 1)
                p.put(c1, 1)
                parts.append(p)
        sound = main.bytes((main.n + 7) // 8)
        recs.append((ext, parts, None if low else list(scf), sound))
    # lay out, using the reservoir where wanted: every frame's sound starts right behind that of the one before, if that is allowed
    frames_b = []
    hole = []  # hole: stream of free main-data bytes
    stream = bytearray()
    pos = 0
    acc = 0
    for i, (ext, parts, sf, sound) in enumerate(recs):
        pad = 0
        if not free:
            acc += (72000 if low else 144000) * kb % RATES[row]
            if acc >= RATES[row]:
                acc -= RATES[row]
                pad = 1
        else:
            pad = R(0, 1)
        size = base + pad
        cap = size - 4 - side_n - (2 if crc else 0)
        start = len(stream)
        back = 0
        if reservoir:
            back = min(start - pos, 255 if low else 511)
        begin = start - back
        stream.extend(b"\0" * cap)
        assert begin + len(sound) <= len(stream)
        stream[begin : begin + len(sound)] = sound
        pos = begin + len(sound)
        hd = B()
        hd.put(0x7FF, 11)
        hd.put([3, 2, 0][row // 3], 2)
        hd.put(1, 2)
        hd.put(0 if crc else 1, 1)
        hd.put(0 if free else br, 4)
        hd.put(row % 3, 2)
        hd.put(pad, 1)
        hd.put(0, 1)
        hd.put(mode, 2)
        hd.put(ext, 2)
        hd.put(0, 4)
        sd = B()
        sd.put(back, 8 if low else 9)
        sd.put(0, (1 if ch == 1 else 2) if low else (5 if ch == 1 else 3))
        if not low:
            [sd.put(x, 4) for x in sf[:ch]]
        [sd.add(p) for p in parts]
        assert sd.n == side_n * 8, (sd.n, side_n)
        frames_b.append((hd.bytes(4) + (b"\0\0" if crc else b"") + sd.bytes(side_n), start, cap))
    return b"".join(h + bytes(stream[s : s + c]) for h, s, c in frames_b)
