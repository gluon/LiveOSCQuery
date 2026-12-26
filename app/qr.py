# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""A QR code for a short text, drawn here: the page that shows the address
to open on a tablet asks no service outside this computer.

Byte mode, error correction level M (15 % of the code can be lost), versions
1 to 10: up to 213 bytes, far more than an address. The mask is the one of
the eight with the lowest penalty (ISO/IEC 18004, 7.8.3).

    matrix("http://192.0.2.10:7120/app/")      # rows of booleans, True dark
    svg("http://192.0.2.10:7120/app/")         # the same as an SVG element
"""

from __future__ import annotations

# version -> (error correction codewords per block, [(blocks, data codewords per block)]), level M
BLOCKS = {
    1: (10, [(1, 16)]), 2: (16, [(1, 28)]), 3: (26, [(1, 44)]), 4: (18, [(2, 32)]), 5: (24, [(2, 43)]),
    6: (16, [(4, 27)]), 7: (18, [(4, 31)]), 8: (22, [(2, 38), (2, 39)]), 9: (22, [(3, 36), (2, 37)]),
    10: (26, [(4, 43), (1, 44)]),
}
ALIGNMENT = {1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34], 7: [6, 22, 38],
             8: [6, 24, 42], 9: [6, 26, 46], 10: [6, 28, 50]}
LEVEL_M = 0                 # the two bits of level M in the format information
QUIET = 4                   # light modules around the code


def _gf_tables():
    exp, log = [0] * 512, [0] * 256
    x = 1
    for i in range(255):
        exp[i], log[x] = x, i
        x <<= 1
        if x & 0x100:
            x ^= 0x11D
    for i in range(255, 512):
        exp[i] = exp[i - 255]
    return exp, log


EXP, LOG = _gf_tables()


def _generator(degree):
    poly = [1]
    for i in range(degree):
        nxt = [0] * (len(poly) + 1)
        for j, c in enumerate(poly):
            nxt[j] ^= c
            if c:
                nxt[j + 1] ^= EXP[LOG[c] + i]
        poly = nxt
    return poly


def _ecc(data, degree):
    gen = _generator(degree)
    rest = list(data) + [0] * degree
    for i in range(len(data)):
        c = rest[i]
        if c:
            for j in range(1, len(gen)):
                if gen[j]:
                    rest[i + j] ^= EXP[LOG[gen[j]] + LOG[c]]
    return rest[len(data):]


def _capacity(version):
    return sum(n * size for n, size in BLOCKS[version][1])


def _codewords(data):
    """The version, and the codewords of `data` with their error correction, interleaved."""
    for version in BLOCKS:
        count_bits = 8 if version < 10 else 16
        if 4 + count_bits + 8 * len(data) <= 8 * _capacity(version):
            break
    else:
        raise ValueError(f"{len(data)} bytes: too long for a QR code of version 10 at most")
    bits = [0, 1, 0, 0] + [(len(data) >> i) & 1 for i in reversed(range(count_bits))]
    for byte in data:
        bits += [(byte >> i) & 1 for i in reversed(range(8))]
    room = 8 * _capacity(version)
    bits += [0] * min(4, room - len(bits))
    bits += [0] * (-len(bits) % 8)
    words = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    pad = 0
    while len(words) < _capacity(version):
        words.append((0xEC, 0x11)[pad % 2])
        pad += 1
    degree, groups = BLOCKS[version]
    blocks, at = [], 0
    for n, size in groups:
        for _ in range(n):
            blocks.append(words[at:at + size])
            at += size
    eccs = [_ecc(b, degree) for b in blocks]
    out = [b[i] for i in range(max(map(len, blocks))) for b in blocks if i < len(b)]
    out += [e[i] for i in range(degree) for e in eccs]
    return version, out


MASKS = [
    lambda x, y: (x + y) % 2 == 0,
    lambda x, y: y % 2 == 0,
    lambda x, y: x % 3 == 0,
    lambda x, y: (x + y) % 3 == 0,
    lambda x, y: (x // 3 + y // 2) % 2 == 0,
    lambda x, y: x * y % 2 + x * y % 3 == 0,
    lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0,
    lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0,
]


class _Grid:
    def __init__(self, version):
        self.version = version
        self.size = n = 17 + 4 * version
        self.dark = [[False] * n for _ in range(n)]
        self.fixed = [[False] * n for _ in range(n)]

    def set(self, x, y, dark):
        self.dark[y][x] = dark
        self.fixed[y][x] = True

    def functions(self):
        n = self.size
        for i in range(n):
            self.set(6, i, i % 2 == 0)
            self.set(i, 6, i % 2 == 0)
        for cx, cy in ((3, 3), (n - 4, 3), (3, n - 4)):
            for dy in range(-4, 5):
                for dx in range(-4, 5):
                    x, y = cx + dx, cy + dy
                    if 0 <= x < n and 0 <= y < n:
                        self.set(x, y, max(abs(dx), abs(dy)) not in (2, 4))
        places = ALIGNMENT[self.version]
        for i, cx in enumerate(places):
            for j, cy in enumerate(places):
                if (i, j) in ((0, 0), (0, len(places) - 1), (len(places) - 1, 0)):
                    continue
                for dy in range(-2, 3):
                    for dx in range(-2, 3):
                        self.set(cx + dx, cy + dy, max(abs(dx), abs(dy)) != 1)
        self.format(0)
        if self.version >= 7:
            rem = self.version
            for _ in range(12):
                rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
            bits = self.version << 12 | rem
            for i in range(18):
                dark = (bits >> i) & 1 == 1
                a, b = n - 11 + i % 3, i // 3
                self.set(a, b, dark)
                self.set(b, a, dark)

    def format(self, mask):
        n = self.size
        data = LEVEL_M << 3 | mask
        rem = data
        for _ in range(10):
            rem = (rem << 1) ^ ((rem >> 9) * 0x537)
        bits = (data << 10 | rem) ^ 0x5412

        def bit(i):
            return (bits >> i) & 1 == 1
        for i in range(6):
            self.set(8, i, bit(i))
        self.set(8, 7, bit(6))
        self.set(8, 8, bit(7))
        self.set(7, 8, bit(8))
        for i in range(9, 15):
            self.set(14 - i, 8, bit(i))
        for i in range(8):
            self.set(n - 1 - i, 8, bit(i))
        for i in range(8, 15):
            self.set(8, n - 15 + i, bit(i))
        self.set(8, n - 8, True)

    def place(self, words):
        n, i, total = self.size, 0, len(words) * 8
        right = n - 1
        while right >= 1:
            if right == 6:
                right = 5
            for vert in range(n):
                for j in range(2):
                    x = right - j
                    y = n - 1 - vert if ((right + 1) & 2) == 0 else vert
                    if not self.fixed[y][x] and i < total:
                        self.dark[y][x] = (words[i >> 3] >> (7 - (i & 7))) & 1 == 1
                        i += 1
            right -= 2

    def masked(self, mask):
        test = MASKS[mask]
        return [[d != (not f and test(x, y)) for x, (d, f) in enumerate(zip(row, fixed))]
                for y, (row, fixed) in enumerate(zip(self.dark, self.fixed))]


def penalty(rows):
    """The penalty of a masked symbol: runs, blocks, finder-like patterns, balance."""
    n = len(rows)
    cols = [[rows[y][x] for y in range(n)] for x in range(n)]
    score = 0
    finder = [True, False, True, True, True, False, True]
    for line in rows + cols:
        run, last = 0, None
        for d in line:
            if d == last:
                run += 1
            else:
                if run >= 5:
                    score += run - 2
                run, last = 1, d
        if run >= 5:
            score += run - 2
        for i in range(n - 6):
            if line[i:i + 7] == finder:
                before = line[max(0, i - 4):i]
                after = line[i + 7:i + 11]
                if (len(before) == 4 and not any(before)) or (len(after) == 4 and not any(after)):
                    score += 40
    for y in range(n - 1):
        for x in range(n - 1):
            if rows[y][x] == rows[y][x + 1] == rows[y + 1][x] == rows[y + 1][x + 1]:
                score += 3
    dark = sum(map(sum, rows))
    score += 10 * (abs(dark * 20 - n * n * 10) // (n * n))
    return score


def matrix(text):
    """The QR code of `text` (UTF-8) as rows of booleans, True dark, without the quiet zone."""
    version, words = _codewords(text.encode("utf-8"))
    grid = _Grid(version)
    grid.functions()
    grid.place(words)
    best = None
    for mask in range(8):
        grid.format(mask)
        rows = grid.masked(mask)
        score = penalty(rows)
        if best is None or score < best[0]:
            best = (score, rows)
    return best[1]


def svg(text, size=240):
    """The QR code of `text` as an SVG element, `size` pixels wide, dark on light."""
    rows = matrix(text)
    n = len(rows) + 2 * QUIET
    path = []
    for y, row in enumerate(rows):
        x = 0
        while x < len(row):
            if row[x]:
                start = x
                while x < len(row) and row[x]:
                    x += 1
                path.append(f"M{start + QUIET} {y + QUIET}h{x - start}v1h-{x - start}z")
            else:
                x += 1
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}" width="{size}" height="{size}" '
            f'shape-rendering="crispEdges" role="img"><rect width="{n}" height="{n}" fill="#fff"/>'
            f'<path fill="#000" d="{"".join(path)}"/></svg>')
