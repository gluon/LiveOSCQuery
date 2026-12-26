# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The QR code app/qr.py draws for the address of the app.

For "http://192.0.2.10:7120/app/", qrencode 4.1.1 (-8 -l M) draws the same
modules, mask included. For other texts the two may pick another mask, both
valid: with each mask forced, app/qr.py drew the modules of qrencode for
every text tried; and macOS's own reader (CoreImage, CIDetector) read back
each code drawn here, versions 1 to 10, as it was written.

    .venv/bin/python -m unittest tests.test_qr
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import qr  # noqa: E402

QRENCODE = [
    "11111110000110011111001111111",
    "10000010001000000100001000001",
    "10111010111010101000001011101",
    "10111010111000001100101011101",
    "10111010100101110011001011101",
    "10000010100011111010001000001",
    "11111110101010101010101111111",
    "00000000111011010001000000000",
    "10111110011010110100101111100",
    "01100100010010011001011010001",
    "00010010010000000010101010000",
    "01101100110110101010011010010",
    "10101010101110001100110101100",
    "10100100000111110001001010101",
    "00101011111111111010110000100",
    "10111100000001010011111100010",
    "11010111000110110110110000100",
    "11011000010010011111011011101",
    "10001111101010000100001001100",
    "10101001011100101001011010010",
    "10011011111010001011111110111",
    "00000000100011110111100011111",
    "11111110011111111101101011100",
    "10000010110111010110100010001",
    "10111010100000110000111111111",
    "10111010100001011010010100000",
    "10111010101010000010001011010",
    "10000010000111001001110110010",
    "11111110111101001010000001100",
]


def format_mask(rows):
    """The level and mask read back from the first copy of the format information."""
    bits = [rows[i][8] for i in range(6)] + [rows[7][8], rows[8][8], rows[8][7]] + [rows[8][14 - i] for i in range(9, 15)]
    value = sum(b << i for i, b in enumerate(bits)) ^ 0x5412
    data = value >> 10
    return data >> 3, data & 7


class Code(unittest.TestCase):
    def test_the_modules_of_qrencode(self):
        rows = qr.matrix("http://192.0.2.10:7120/app/")
        self.assertEqual(["".join("1" if d else "0" for d in row) for row in rows], QRENCODE)

    def test_the_version_grows_with_the_text(self):
        for length, size in ((10, 21), (27, 29), (60, 33), (63, 37), (120, 45), (213, 57)):
            self.assertEqual(len(qr.matrix("x" * length)), size, length)
        with self.assertRaises(ValueError):
            qr.matrix("x" * 214)

    def test_finders_timing_and_format(self):
        rows = qr.matrix("http://liveoscquery-studio.local:7120/app/")
        n = len(rows)
        for x0, y0 in ((0, 0), (n - 7, 0), (0, n - 7)):
            ring = [rows[y0][x0 + i] for i in range(7)] + [rows[y0 + i][x0] for i in range(7)]
            self.assertTrue(all(ring))
            self.assertTrue(rows[y0 + 3][x0 + 3])
        self.assertEqual([rows[6][x] for x in range(8, n - 8)], [i % 2 == 0 for i in range(8, n - 8)])
        level, mask = format_mask(rows)
        self.assertEqual(level, qr.LEVEL_M)
        self.assertIn(mask, range(8))
        self.assertTrue(rows[n - 8][8], "the dark module")

    def test_svg(self):
        text = qr.svg("http://192.0.2.10:7120/app/")
        self.assertTrue(text.startswith('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 37 37"'))
        self.assertNotIn("<script", text)
        self.assertNotIn("style", text)


if __name__ == "__main__":
    unittest.main()
