"""Builds random but valid AAC files with a header in front of each block. They use what encoders hardly ever do: every
code book, any grouping of short blocks, noise shaping of any order, pulses, directions and turned directions.

The code books and bands are read from moroi-codecs/aac_tables.blood. That those are right shows when other decoders agree.
"""

import re
from pathlib import Path

import numpy as np

source = (Path(__file__).resolve().parent.parent / "moroi-codecs/aac_tables.blood").read_text()


def table(name):
    text = re.search(r"\b" + name + r": [^=]*= \[(.*?)\n?\]\n", source, re.S)[1]
    rows = re.findall(r"\[([^\]]*)\]", text)
    ints = lambda t: [int(x) for x in re.findall(r"\d+", t)]
    return [ints(r) for r in rows] if rows else ints(text)


SETS, STEPS = table("BANDS_OF"), list(zip(table("STEP_BITS"), table("STEP_CODES")))
STARTS = {False: table("AAC_LONG"), True: table("AAC_SHORT")}
COUNTS = {False: table("LONG_COUNT"), True: table("SHORT_COUNT")}
codes, books = list(zip(table("AAC_BITS"), table("AAC_CODES"))), {}
for number, side in enumerate([3, 3, 3, 3, 9, 9, 8, 8, 13, 13, 17], 1):
    size = 81 if side in (3, 9) else side * side
    books[number], codes = (side, codes[:size]), codes[size:]


class Bits:
    def __init__(self):
        self.parts = []

    def put(self, value, count):
        assert 0 <= value < 1 << count or count == 0, (value, count)
        if count:
            self.parts.append(format(value, f"0{count}b"))

    def bytes(self):
        text = "".join(self.parts)
        text += "0" * (-len(text) % 8)
        return int(text, 2).to_bytes(len(text) // 8, "big")


def layout(r, row, kind):
    """The windows of a block: kind, shape, how many bands, and the lengths of the groups."""
    short = kind == 2
    bands = int(r.integers(0, COUNTS[short][SETS[row]] + 1))
    lengths = [1]
    for _ in range(7 if short else 0):
        if r.random() < 0.5:
            lengths[-1] += 1
        else:
            lengths.append(1)
    return kind, int(r.integers(0, 2)), bands, lengths


def write_layout(b, l):
    kind, shape, bands, lengths = l
    b.put(0, 1)
    b.put(kind, 2)
    b.put(shape, 1)
    if kind == 2:
        b.put(bands, 4)
        b.put(int("".join("0" + "1" * (n - 1) for n in lengths)[1:], 2), 7)
    else:
        b.put(bands, 6)
        b.put(0, 1)


def write_stream(b, r, row, l, common, beside, pulsed):
    """One channel. `beside` allows directions, which only a right channel has."""
    kind, _, bands, lengths = l
    short = kind == 2
    starts = STARTS[short][SETS[row]]
    chosen = []
    for _ in lengths:
        run = []
        while len(run) < bands:
            book = int(r.choice([0, *range(1, 12)] + ([14, 15] * 3 if beside else [])))
            run += [book] * int(r.integers(1, 12))
        chosen.append(run[:bands])
    gain = int(r.integers(110, 160))
    b.put(gain, 8)
    if not common:
        write_layout(b, l)
    wide, full = (3, 7) if short else (5, 31)
    for run in chosen:
        i = 0
        while i < bands:
            j = i
            while j < bands and run[j] == run[i]:
                j += 1
            b.put(run[i], 4)
            n = j - i
            while n >= full:
                b.put(full, wide)
                n -= full
            b.put(n, wide)
            i = j
    factor, place = gain, 0
    for run in chosen:
        for book in run:
            if book == 0:
                continue
            step = int(r.integers(-12, 13))
            if book > 13:
                step = max(-20, min(20, place + step)) - place
                place += step
            else:
                # Large numbers get small factors, so that the sound does not go far beyond full scale.
                middle = {9: 125, 10: 125, 11: 100}.get(book, 140)
                step = max(-50, min(50, middle + step - factor))
                factor += step
            bits, code = STEPS[step + 60]
            b.put(code, bits)
    pulses = pulsed and not short and r.random() < 0.3
    b.put(int(pulses), 1)
    if pulses:
        count = int(r.integers(1, 5))
        b.put(count - 1, 2)
        first = int(r.integers(0, min(30, COUNTS[False][SETS[row]])))
        b.put(first, 6)
        for _ in range(count):
            b.put(int(r.integers(0, 32)), 5)
            b.put(int(r.integers(0, 16)), 4)
    shaped = r.random() < 0.5
    b.put(int(shaped), 1)
    if shaped:
        for _ in range(8 if short else 1):
            count = int(r.integers(0, 2 if short else 4))
            b.put(count, 1 if short else 2)
            if not count:
                continue
            fine = int(r.integers(0, 2))
            b.put(fine, 1)
            for _ in range(count):
                order = int(r.integers(0, 8 if short else 13))
                b.put(int(r.integers(0, 16 if short else 64)), 4 if short else 6)
                b.put(order, 3 if short else 5)
                if order:
                    b.put(int(r.integers(0, 2)), 1)
                    small = int(r.integers(0, 2))
                    b.put(small, 1)
                    for _ in range(order):
                        # Small ones, or many of them together would be deafening.
                        v = int(r.integers(-2, 3)) * (2 if fine and not small and r.random() < 0.3 else 1)
                        width = 3 + fine - small
                        b.put(max(-(1 << width - 1), min((1 << width - 1) - 1, v)) & (1 << width) - 1, width)
    b.put(0, 1)
    for run, n in zip(chosen, lengths):
        for band, book in enumerate(run):
            if not 0 < book < 12:
                continue
            side, entries = books[book]
            size = 4 if book < 5 else 2
            for _ in range(n * (starts[band + 1] - starts[band]) // size):
                # Mostly small numbers, as in music.
                digits = [min(int(side * r.random() ** (1.5 if side < 13 else 3)), side - 1) for _ in range(size)]
                index = 0
                for d in digits:
                    index = index * side + d
                bits, code = entries[index]
                b.put(code, bits)
                if book in (1, 2, 5, 6):
                    continue
                for d in digits:
                    if d:
                        b.put(int(r.integers(0, 2)), 1)
                for d in digits:
                    if d == 16 and book == 11:
                        more = int(r.choice([0, 0, 0, 1, 2, 5, 8]))
                        b.put((1 << more + 1) - 2, more + 1)
                        b.put(int(r.integers(0, 1 << more + 4)), more + 4)


def build(seed, row, channels, blocks=40, pulsed=False):
    """`row` is the sampling rate, from 96 kHz (0) to 8 kHz (11)."""
    r = np.random.default_rng(seed)
    out, last = b"", [0] * channels
    for _ in range(blocks):
        follow = lambda k: int(r.choice([0, 1] if k in (0, 3) else [2, 3]))
        b = Bits()
        common = channels == 2 and r.random() < 0.7
        last = [follow(k) for k in last]
        if channels == 1:
            b.put(0, 7)
            write_stream(b, r, row, layout(r, row, last[0]), False, False, pulsed)
        else:
            if last[0] != last[1]:
                common = False
            b.put(1, 3)
            b.put(0, 4)
            b.put(int(common), 1)
            left = right = layout(r, row, last[0])
            if common:
                write_layout(b, left)
                how = int(r.integers(0, 3))
                # The others don't agree about directions when all bands are marked as joint.
                b.put(how, 2)
                if how == 1:
                    for _ in range(left[2] * len(left[3])):
                        b.put(int(r.integers(0, 2)), 1)
            else:
                right = layout(r, row, last[1])
            write_stream(b, r, row, left, common, False, pulsed)
            write_stream(b, r, row, right, common, common and how != 2, pulsed)
        if r.random() < 0.3:
            # Bytes that mean nothing.
            count = int(r.integers(0, 14))
            b.put(6, 3)
            b.put(count, 4)
            for _ in range(count):
                b.put(0, 8)
        b.put(7, 3)
        body = b.bytes()
        size = len(body) + 7
        assert size < 8192, size
        head = 0xFFF1 << 40 | 1 << 38 | row << 34 | channels << 30 | size << 13 | 0x7FF << 2
        out += head.to_bytes(7, "big") + body
    return out
