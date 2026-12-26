"""Shapes and letters as the lines of a pen, for drawing in any program with a sheet: Paint, a whiteboard, a photo editor. Everything becomes a path that the pointer follows with
the button down. So nothing depends on the shape tools of a program, whose last shape stays selected and is moved by the next drag, nor on its text boxes.

The letters are single lines, drawn on a grid: 0 is the top of a capital letter and 10 the line it stands on. Small letters are small capitals."""

from __future__ import annotations

import math

SPEED = 1700.0  # pixels in a second. Quicker, and a paint program sees corners where a curve was
APART, BLANK, LINES = (
    2.4,
    4.0,
    17.0,
)  # between two letters, between two words, from one line to the next: in the units of the grid


def arc(x, y, wide, high, begin, end, every=9.0):
    """Points along an oval, in degrees: 0 is at the right, 90 below, as on a screen."""
    count = max(3, math.ceil(abs(end - begin) / every))
    return [
        (
            x + wide * math.cos(math.radians(begin + (end - begin) * n / count)),
            y + high * math.sin(math.radians(begin + (end - begin) * n / count)),
        )
        for n in range(count + 1)
    ]


_O = arc(3.8, 5, 3.8, 5, -90, 270)
_P = [(0, 10), (0, 0), (3.2, 0), *arc(3.2, 2.6, 2.7, 2.6, -90, 90), (0, 5.2)]
# {letter: (how wide, [its lines])}
LETTERS = {
    "A": (7, [[(0, 10), (3.5, 0), (7, 10)], [(1.2, 6.6), (5.8, 6.6)]]),
    "B": (
        6.1,
        [
            [(0, 0), (0, 10)],
            [(0, 0), (3, 0), *arc(3, 2.4, 2.4, 2.4, -90, 90), (0, 4.8)],
            [(0, 4.8), (3.4, 4.8), *arc(3.4, 7.4, 2.7, 2.6, -90, 90), (0, 10)],
        ],
    ),
    "C": (6.8, [arc(3.8, 5, 3.8, 5, -42, -318)]),
    "D": (6.8, [[(0, 0), (0, 10)], [(0, 0), (2.4, 0), *arc(2.4, 5, 4.4, 5, -90, 90), (0, 10)]]),
    "E": (5.4, [[(5.4, 0), (0, 0), (0, 10), (5.4, 10)], [(0, 4.8), (4.4, 4.8)]]),
    "F": (5.2, [[(5.2, 0), (0, 0), (0, 10)], [(0, 4.8), (4.2, 4.8)]]),
    "G": (7.4, [[*arc(3.8, 5, 3.8, 5, -42, -345), (7.4, 5.6), (4.4, 5.6)]]),
    "H": (6.4, [[(0, 0), (0, 10)], [(6.4, 0), (6.4, 10)], [(0, 4.8), (6.4, 4.8)]]),
    "I": (0.4, [[(0.2, 0), (0.2, 10)]]),
    "J": (4.4, [[(4.4, 0), (4.4, 7.2), *arc(2.2, 7.2, 2.2, 2.8, 0, 170)]]),
    "K": (6, [[(0, 0), (0, 10)], [(5.8, 0), (0, 6.2)], [(2.1, 4), (6, 10)]]),
    "L": (5, [[(0, 0), (0, 10), (5, 10)]]),
    "M": (8, [[(0, 10), (0, 0), (4, 7), (8, 0), (8, 10)]]),
    "N": (6.6, [[(0, 10), (0, 0), (6.6, 10), (6.6, 0)]]),
    "O": (7.6, [_O]),
    "P": (5.9, [_P]),
    "Q": (7.6, [_O, [(4.8, 7.2), (7.4, 10.6)]]),
    "R": (6.2, [_P, [(3, 5.2), (6.2, 10)]]),
    "S": (5.8, [[*arc(2.9, 2.6, 2.6, 2.6, -35, -270), *arc(2.9, 7.5, 2.9, 2.5, -90, 150)]]),
    "T": (7, [[(0, 0), (7, 0)], [(3.5, 0), (3.5, 10)]]),
    "U": (6.6, [[(0, 0), (0, 6.7), *arc(3.3, 6.7, 3.3, 3.3, 180, 0), (6.6, 0)]]),
    "V": (7, [[(0, 0), (3.5, 10), (7, 0)]]),
    "W": (9, [[(0, 0), (2.3, 10), (4.5, 2.5), (6.7, 10), (9, 0)]]),
    "X": (6.4, [[(0, 0), (6.4, 10)], [(6.4, 0), (0, 10)]]),
    "Y": (6.8, [[(0, 0), (3.4, 5)], [(6.8, 0), (3.4, 5), (3.4, 10)]]),
    "Z": (6.4, [[(0, 0), (6.4, 0), (0, 10), (6.4, 10)]]),
    "0": (6, [arc(3, 5, 3, 5, -90, 270)]),
    "1": (2.6, [[(0, 2.2), (2.6, 0), (2.6, 10)]]),
    "2": (6, [[*arc(3, 2.9, 2.8, 2.9, -165, 35), (0, 10), (6, 10)]]),
    "3": (5.8, [[*arc(2.8, 2.5, 2.4, 2.5, -155, 85), *arc(2.8, 7.4, 3, 2.6, -85, 155)]]),
    "4": (6.4, [[(4.8, 10), (4.8, 0), (0, 7), (6.4, 7)]]),
    "5": (5.9, [[(5.2, 0), (0.8, 0), (0.5, 4.6), *arc(2.8, 6.8, 3.1, 3.2, -125, 150)]]),
    "6": (6, [[(4.8, 0), (2, 3.2), (0.3, 5.8), *arc(3, 7, 3, 3, 180, 545)]]),
    "7": (6, [[(0, 0), (6, 0), (2.2, 10)]]),
    "8": (6, [arc(3, 2.5, 2.4, 2.5, 90, 450), arc(3, 7.5, 3, 2.5, -90, 270)]),
    "9": (6, [[*arc(3, 3, 3, 3, 0, -360), (5.6, 6), (3, 10)]]),
    ".": (0.6, [[(0.1, 9.5), (0.5, 10)]]),
    ",": (1, [[(0.8, 9.4), (0, 11.4)]]),
    ":": (0.6, [[(0.1, 3.6), (0.5, 4)], [(0.1, 9.5), (0.5, 10)]]),
    ";": (1, [[(0.6, 3.6), (1, 4)], [(0.8, 9.4), (0, 11.4)]]),
    "!": (0.6, [[(0.3, 0), (0.3, 7)], [(0.1, 9.5), (0.5, 10)]]),
    "?": (5, [[*arc(2.5, 2.5, 2.4, 2.5, -170, 60), (2.5, 7)], [(2.3, 9.5), (2.7, 10)]]),
    "-": (4, [[(0, 5.4), (4, 5.4)]]),
    "+": (5, [[(0, 5.4), (5, 5.4)], [(2.5, 2.9), (2.5, 7.9)]]),
    "=": (5, [[(0, 4.2), (5, 4.2)], [(0, 6.8), (5, 6.8)]]),
    "/": (4.6, [[(4.6, 0), (0, 10)]]),
    "(": (2.2, [arc(5.4, 5, 5.4, 6, 235, 125)]),
    ")": (2.2, [arc(-3.2, 5, 5.4, 6, -55, 55)]),
    "'": (0.4, [[(0.2, 0), (0.2, 2.6)]]),
    '"': (2, [[(0.2, 0), (0.2, 2.6)], [(1.8, 0), (1.8, 2.6)]]),
    "°": (2.6, [arc(1.3, 1.3, 1.3, 1.3, -90, 270, 30)]),
    "%": (7, [arc(1.7, 2, 1.7, 2, -90, 270, 24), [(6.4, 0), (0.6, 10)], arc(5.3, 8, 1.7, 2, -90, 270, 24)]),
    "*": (4, [[(2, 1), (2, 5)], [(0.3, 2), (3.7, 4)], [(3.7, 2), (0.3, 4)]]),
    "<": (5, [[(5, 2), (0, 5.4), (5, 8.8)]]),
    ">": (5, [[(0, 2), (5, 5.4), (0, 8.8)]]),
    "_": (6, [[(0, 11), (6, 11)]]),
    "#": (6.6, [[(2.4, 1), (1.2, 9)], [(5.4, 1), (4.2, 9)], [(0.4, 3.6), (6.6, 3.6)], [(0, 6.6), (6.2, 6.6)]]),
    "&": (
        7,
        [[(7, 10), (1.6, 3.4), *arc(3, 2, 1.7, 2, 160, 380), (0.8, 6), *arc(2.8, 7.6, 2.6, 2.4, 200, 30), (6.6, 5.4)]],
    ),
}
SAME = {"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-", "×": "X", "…": "...", "•": "*"}
SMALL = 0.74  # of a capital letter


def letters(x, y, text, size=28.0):
    """The lines of a text, its middle at x,y. `size`: how high a capital letter is, in pixels."""
    text = "".join(SAME.get(one, one) for one in str(text))
    if odd := next((one for one in text if not one.isspace() and one.upper() not in LETTERS), ""):
        raise ValueError(f"the pen does not know the letter “{odd}”. Take the text tool of the program for these words")
    k, rows, out = max(4.0, float(size)) / 10, text.split("\n"), []
    for n, row in enumerate(rows):
        spots, at = [], 0.0
        for one in row:
            if one.isspace():
                at += BLANK
                continue
            small = SMALL if one.isalpha() and one != one.upper() else 1.0
            wide, lines = LETTERS[one.upper()]
            spots.append((at, small, lines))
            at += wide * small + APART
        left, top = x - (at - APART) * k / 2, y + (LINES * (n - (len(rows) - 1) / 2) - 5) * k
        out += [
            [(left + (begin + p * small) * k, top + (10 - (10 - q) * small) * k) for p, q in line]
            for begin, small, lines in spots
            for line in lines
        ]
    return out


def circle(x, y, radius, high=None):
    """A ring, or an oval when `high` is another half than `radius`. It ends a little behind its beginning, so that it is closed and can be filled."""
    return arc(x, y, radius, high or radius, -90, 278, max(3.0, min(9.0, 500 / max(10.0, radius))))


def box(left, top, right, bottom):
    return [(left, top), (right, top), (right, bottom), (left, bottom), (left, top), (left + min(6, right - left), top)]


def seconds(line):
    """How long the pointer takes for a line."""
    return max(0.03, sum(math.dist(a, b) for a, b in zip(line, line[1:])) / SPEED)
