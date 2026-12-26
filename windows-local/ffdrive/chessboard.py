"""A chess board in a picture: where it is, what stands on which square, and which move was just made. It knows no website: it looks for eight times eight
squares in two colours, on any page and in any program, turned to either side.

What the pieces look like it learns from the board itself: at the start of a game everybody knows what stands where. In the middle of a game the model
reads the board once (`READ`), and what it says is compared with what can be seen: pieces that look alike are the same."""

from __future__ import annotations

import re

from . import chess

SMALL = 24  # pixels of a square when two are compared
FULL = 0.09  # how much of a square a piece covers at least. A dot that shows where one can go covers less
DIM = 5  # so many squares may be unclear, for example under the pointer
READ = """The picture shows a chess board, cut out exactly. Write its eight rows from the top to the bottom, just as they are in the picture, never turned around. Each row has eight signs from left to right:
K Q R B N P for white pieces (king, queen, rook, bishop, knight, pawn), k q r b n p for black pieces, a dot for an empty square.
Then one line "bottom: white" or "bottom: black": whose side is at the bottom. The small letters and numbers at the edge tell it: with 1 at the bottom it is white. Without them it is the side whose king and pawns began there.
Then one line "turn: white", "turn: black" or "turn: ?": whose move it is, when the picture shows it.
Write nothing else."""


_N, _ALL = SMALL, (1 << SMALL * SMALL) - 1
_LEFT = sum(1 << _N * y + _N - 1 for y in range(_N))  # the first pixel of each row
_RIGHT = sum(1 << _N * y for y in range(_N))
_EDGE = _LEFT | _RIGHT | (1 << _N) - 1 | (1 << _N) - 1 << _N * (_N - 1)


def _spread(bits):
    return bits | (bits & ~_LEFT) << 1 | (bits & ~_RIGHT) >> 1 | bits << _N & _ALL | bits >> _N


def outline(bits):
    """The whole piece out of the pixels that stand out from the ground: what the ground cannot reach from the edge belongs to it. Single dots are no piece."""
    free = ~bits & _ALL
    reach = free & _EDGE
    while (more := _spread(reach) & free) != reach:
        reach = more
    whole = ~reach & _ALL
    core = ~_spread(~whole & _ALL | _EDGE) & _ALL
    return _spread(core) & whole


def rows_in(text):
    """What the model wrote for READ: (64 signs as in the picture, whether Black is at the bottom, whose turn it is: 1, -1 or 0). None when it is no board."""
    rows = [re.sub(r"[\s|]", "", line) for line in str(text).splitlines()]
    rows = [row for row in rows if re.fullmatch(r"[KQRBNPkqrbnp.]{8}", row)]
    if len(rows) != 8:
        return None
    bottom = re.search(r"bottom\s*:\s*(white|black)", text, re.I)
    turn = re.search(r"turn\s*:\s*(white|black)", text, re.I)
    return (
        "".join(rows),
        bool(bottom and bottom[1].lower() == "black"),
        dict(white=1, black=-1).get(turn[1].lower(), 0) if turn else 0,
    )


def _lines(grey, size, upright):
    """For each column of a small grey picture, how much of it is an edge that turns around after `size` pixels down, as only a chess board has it."""
    from PIL import Image, ImageChops

    if not upright:
        grey = grey.transpose(Image.TRANSPOSE)
    slope = ImageChops.subtract(ImageChops.offset(grey, -1, 0), ImageChops.offset(grey, 1, 0), 1, 128)
    up, down = slope.point([0] * 138 + [255] * 118), slope.point([255] * 119 + [0] * 137)
    wide, high = grey.size
    out = {}
    for s in size:
        turns = ImageChops.lighter(
            ImageChops.darker(up, ImageChops.offset(down, 0, -s)), ImageChops.darker(down, ImageChops.offset(up, 0, -s))
        ).crop((0, 0, wide, high - s))
        out[s] = [v * (high - s) / 255 for v in turns.convert("F").resize((wide, 1), Image.BOX).get_flattened_data()]
    return out


def _comb(row, size, parts=4):
    """The best place and width for seven lines with the same distance: (how good, where the first square begins, width)."""
    best = 0, 0, 0
    smooth = [max(row[max(0, n - 1) : n + 2]) for n in range(len(row))]
    for step in range(-parts // 2, parts // 2 + 1):
        s = size + step / parts
        far = [round(k * s) for k in range(1, 8)]
        for x in range(-1, len(row) - round(8 * s) + 2):
            if x + far[0] < 0 or x + far[6] >= len(row):
                continue
            hits = [smooth[x + f] for f in far]
            value = sum(hits) / (49 * s)
            if value > best[0] and min(hits) > 2.2 * s:
                best = value, x, s
    return best


def _sharpen(row, x, s):
    """The same comb, laid on the lines themselves: (first square, width). The first search lets a line be some pixels away."""

    def at(place):
        n = int(place)
        return row[n] + (row[n + 1] - row[n]) * (place - n) if 0 <= n < len(row) - 1 else 0.0

    return max(
        (
            (sum(at(begin / 4 + k * width / 16) for k in range(1, 8)), begin / 4, width / 16)
            for width in range(round(16 * s) - 24, round(16 * s) + 25)
            for begin in range(round(4 * x) - 24, round(4 * x) + 25)
        )
    )[1:]


class Board:
    """`left`, `top`, `side`: where it is in the picture that it was found in. `turned`: Black is at the bottom."""

    def __init__(self, left, top, side):
        self.left, self.top, self.side, self.turned = left, top, side, False
        self.looks = {}  # sign of a piece -> [(its shape, how light it is)]

    def __repr__(self):
        return f"Board({self.left:.1f}, {self.top:.1f}, {self.side:.1f}{', turned' if self.turned else ''})"

    @property
    def box(self):
        return round(self.left), round(self.top), round(self.left + self.side), round(self.top + self.side)

    def place(self, sq):
        """The middle of a square, in the picture that the board was found in."""
        x, y = (7 - (sq & 7), sq >> 3) if self.turned else (sq & 7, 7 - (sq >> 3))
        s = self.side / 8
        return round(self.left + (x + 0.5) * s), round(self.top + (y + 0.5) * s)

    def square(self, n):
        """Which square the n-th one of the picture is, from the top left."""
        x, y = n % 8, n // 8
        return 7 - x + 8 * y if self.turned else x + 8 * (7 - y)

    # ---- what can be seen
    def cells(self, image):
        """What is on each of the 64 squares of the picture, from the top left: (how much is covered, how light that is, its shape). `image` is the board alone."""
        from PIL import Image, ImageChops

        n = SMALL
        small = image.convert("RGB").resize((8 * n, 8 * n), Image.BOX)
        px = small.load()
        ground = Image.new("RGB", (8, 8))
        gp = ground.load()
        for y in range(8):
            for x in range(8):
                corners = [
                    [sum(px[x * n + u + a, y * n + v + b][c] for a in (0, 1) for b in (0, 1)) / 4 for c in range(3)]
                    for u, v in ((1, 1), (n - 3, 1), (1, n - 3), (n - 3, n - 3))
                ]
                gp[x, y] = tuple(round(sum(sorted(corner[c] for corner in corners)[1:3]) / 2) for c in range(3))
        base = ground.resize(small.size, Image.NEAREST)
        r, g, b = ImageChops.difference(small, base).split()
        dots = ImageChops.lighter(ImageChops.lighter(r, g), b).point([0] * 24 + [255] * 232).convert("1")
        shape, bits = Image.new("1", small.size), []
        for k in range(64):
            box = (
                k % 8 * n + 2,
                k // 8 * n + 2,
                k % 8 * n + n - 2,
                k // 8 * n + n - 2,
            )  # the edge of a square has letters, numbers and lines
            part = Image.new("1", (n, n))
            part.paste(dots.crop(box), (2, 2))
            bits.append(outline(int.from_bytes(part.tobytes(), "big")))
            shape.paste(Image.frombytes("1", (n, n), bits[-1].to_bytes(n * n // 8, "big")), (k % 8 * n, k // 8 * n))
        light = Image.composite(small.convert("L"), Image.new("L", small.size), shape)
        tone = list(light.convert("F").resize((8, 8), Image.BOX).get_flattened_data())
        out = []
        for k in range(64):
            part = bits[k].bit_count() / (n * n)
            out.append((part, tone[k] / part if part > 0.01 else 0.0, bits[k]))
        return out

    def turn(self, image, signs):
        """Whose turn it is, by the two squares that nearly every board marks after a move: one is empty now, and on the other stands the piece that came from there.
        1 White, -1 Black, 0 when the board does not show it for sure. `image` is the board alone, `signs` go from a1 to h8."""
        from PIL import Image

        n, squares = SMALL, {}
        px = image.convert("RGB").resize((8 * n, 8 * n), Image.BOX).load()
        for k in range(64):
            x, y = k % 8 * n, k // 8 * n
            corners = [
                px[x + u, y + v] for u, v in ((2, 2), (n - 3, 2), (2, n - 3), (n - 3, n - 3))
            ]  # a letter or a number stands in one or two of them
            squares[k] = tuple(sum(sorted(c[i] for c in corners)[1:3]) / 2 for i in range(3))
        marked = []
        for shade in (0, 1):
            some = [k for k in range(64) if (k % 8 + k // 8) % 2 == shade]
            usual = [sorted(squares[k][i] for k in some)[16] for i in range(3)]
            marked += [self.square(k) for k in some if max(abs(a - b) for a, b in zip(squares[k], usual)) > 22]
        if len(marked) != 2:
            return 0
        left, there = sorted(marked, key=lambda sq: signs[sq] != ".")
        piece = signs[there]
        if signs[left] != "." or piece in ".?":
            return 0
        side, away, up = 1 if piece.isupper() else -1, abs((left & 7) - (there & 7)), ((there >> 3) - (left >> 3))
        far = abs(up)
        kind = piece.upper()
        goes = (
            kind == "N"
            and {away, far} == {1, 2}
            or kind in "BQ"
            and away == far
            or kind in "RQ"
            and 0 in (away, far)
            or kind == "K"
            and max(away, far) == 1
            or kind == "K"
            and (away, far) == (2, 0)
            or kind == "P"
            and away < 2
            and up * side in ((1, 2) if not away else (1,))
            or kind != "P"
            and up * side == 1
            and away < 2
            and there >> 3 in (0, 7)
        )  # the last: a pawn became this piece
        return -side if goes else 0

    @staticmethod
    def unlike(a, b):
        """How different two pieces look: 0 the same, 1 nothing in common."""
        return (a[2] ^ b[2]).bit_count() / (SMALL * SMALL) * 2.2 + abs(a[1] - b[1]) / 255 * 0.9

    def learn(self, cells, signs):
        """These are the pieces that stand there. From now on they are known by their look."""
        for cell, sign in zip(cells, signs):
            if sign == "." or cell[0] < FULL:
                continue
            known = self.looks.setdefault(sign, [])
            if len(known) < 6 and all(self.unlike(cell, one) > 0.03 for one in known):
                known.append(cell)

    def read(self, cells):
        """64 signs as they are in the picture, "?" for what cannot be told."""
        out = []
        for cell in cells:
            if cell[0] < FULL:
                out.append(".")
                continue
            ranks = sorted((min(self.unlike(cell, one) for one in some), sign) for sign, some in self.looks.items())
            if not ranks or ranks[0][0] > 0.34 or len(ranks) > 1 and ranks[1][0] - ranks[0][0] < 0.035:
                out.append("?")
            else:
                out.append(ranks[0][1])
        return "".join(out)

    def start(self, cells):
        """Whether these are the pieces before the first move. Then it learns them, and which side is at the bottom."""
        full = [cell[0] >= FULL for cell in cells]
        if full != [True] * 16 + [False] * 32 + [True] * 16:
            return False
        for row in (cells[:8], cells[56:]):
            if any(self.unlike(row[n], row[7 - n]) > 0.3 for n in range(3)) or self.unlike(row[3], row[4]) < 0.06:
                return False
        if any(self.unlike(row[0], one) > 0.3 for row in (cells[8:16], cells[48:56]) for one in row):
            return False
        top, bottom = (sum(cell[1] for cell in some) / 16 for some in (cells[:16], cells[48:]))
        if abs(top - bottom) < 25:
            return False
        self.turned = top > bottom
        order = "RNBKQBNR" if self.turned else "RNBQKBNR"
        far, near = (str.upper, str.lower) if self.turned else (str.lower, str.upper)
        signs = far(order) + far("P" * 8) + "." * 32 + near("P" * 8) + near(order)
        self.looks = {}
        self.learn(cells, signs)
        return True

    def begun(self, cells):
        """The game one or two moves after its start: then everybody still knows what stands where. -> the Game, or None. It learns the pieces from it."""
        full = sum(1 << n for n, cell in enumerate(cells) if cell[0] >= FULL)
        if not 28 < full.bit_count() < 33:
            return None
        tops, bottoms = ([cells[n][1] for n in some if cells[n][0] >= FULL] for some in (range(16), range(48, 64)))
        if len(tops) < 14 or len(bottoms) < 14 or abs(sum(tops) / len(tops) - sum(bottoms) / len(bottoms)) < 25:
            return None
        was, looks = self.turned, self.looks
        self.turned = sum(tops) / len(tops) > sum(bottoms) / len(bottoms)
        place = [self.square(n) for n in range(64)]
        fitting, game = [], chess.Game()

        def there():
            return sum(1 << n for n, sq in enumerate(place) if game.b[sq])

        for one in game.legal():
            game.make(one, True)
            if there() == full:
                fitting.append((one,))
            else:
                for two in game.legal():
                    game.make(two, True)
                    if there() == full:
                        fitting.append((one, two))
                    game.back()
            game.back()
        for path in fitting:
            for move in path:
                game.make(move, True)
            signs = "".join(chess.LETTERS[game.b[sq]] for sq in place)
            alike = [
                self.unlike(cells[a], cells[b])
                for a in range(64)
                for b in range(a + 1, 64)
                if signs[a] == signs[b] != "."
            ]
            other = [
                self.unlike(cells[a], cells[b])
                for a in range(64)
                for b in range(a + 1, 64)
                if signs[a] != signs[b] and "." not in (signs[a], signs[b])
            ]
            if max(alike) < 0.3 and sum(alike) / len(alike) < 0.12 < sum(other) / len(other):
                self.looks = {}
                self.learn(cells, signs)
                return game
            for _ in path:
                game.back()
        self.turned, self.looks = was, looks
        return None

    def agreed(self, cells, signs):
        """What the model has read, put right with what can be seen: where nothing is there is nothing, and what looks alike is the same. -> (signs, how many it had to change)"""
        signs, changed = list(signs), 0
        some = [n for n in range(64) if cells[n][0] >= FULL]
        for n in range(64):
            if cells[n][0] < FULL and signs[n] != ".":
                signs[n], changed = ".", changed + 1
        for n in some:
            votes = {}
            for m in some:
                if (d := self.unlike(cells[n], cells[m])) < 0.14 and signs[m] != ".":
                    votes[signs[m]] = votes.get(signs[m], 0) + 1 - 4 * d
            best = max(votes, key=votes.get, default=signs[n])
            if best != signs[n] and votes[best] > votes.get(signs[n], 0) + 0.5:
                signs[n], changed = best, changed + 1
        return "".join(signs), changed


def find(image, least=200):
    """The largest chess board in a picture, or None."""
    shrink = max(1, round(max(image.size) / 480))
    grey = image.convert("L").reduce(shrink) if shrink > 1 else image.convert("L")
    wide, high = grey.size
    sizes = range(max(4, least // 8 // shrink), min(wide, high) // 8 + 2)
    across = _lines(grey, sizes, True)
    found = sorted(
        ((value, x, s) for size in sizes for value, x, s in [_comb(across[size], size)] if value > 0.38), reverse=True
    )[:6]
    for _, x, s in sorted(found, key=lambda one: (round(one[0], 1), one[2]), reverse=True):
        x, s = _sharpen(across[min(across, key=lambda size: abs(size - s))], x, s)
        strip = grey.crop((max(0, round(x)), 0, min(wide, round(x + 8 * s)), high))
        near = range(max(4, int(s) - 1), int(s) + 3)
        down = _lines(strip, near, False)
        value, y, t = max((_comb(down[size], size) for size in near))
        if value < 0.38:
            continue
        y, t = _sharpen(down[min(near, key=lambda size: abs(size - t))], y, t)
        if abs(t - s) > 0.6:
            continue
        board = _exact(image, x * shrink, y * shrink, (s + t) / 2 * shrink, shrink)
        if board and checkered(image, board):
            return board
    return None


def _exact(image, x, y, s, slack):
    """The same place to a part of a pixel."""
    from PIL import Image, ImageChops

    pad = 2 * slack + 4
    box = (
        max(0, round(x - pad)),
        max(0, round(y - pad)),
        min(image.width, round(x + 8 * s + pad)),
        min(image.height, round(y + 8 * s + pad)),
    )
    part = image.crop(box).convert("L")

    def edges(picture):
        slope = ImageChops.difference(
            picture.crop((0, 0, picture.width - 1, picture.height)), picture.crop((1, 0, picture.width, picture.height))
        )
        return list(slope.convert("F").resize((slope.width, 1), Image.BOX).get_flattened_data())

    out = []
    rows = edges(part), edges(part.transpose(Image.TRANSPOSE))
    best = None
    for step in range(-4 * slack, 4 * slack + 1):
        size = s + step / 8
        value, at = 0, []
        for row, start in zip(rows, (x - box[0], y - box[1])):
            top = max(
                (
                    (
                        sum(
                            row[place]
                            for k in range(1, 8)
                            if 0 <= (place := round(begin / 2 + k * size) - 1) < len(row)
                        ),
                        begin / 2,
                    )
                    for begin in range(round(2 * start) - 3 * slack - 4, round(2 * start) + 3 * slack + 5)
                ),
                default=(0, 0),
            )
            value += top[0]
            at.append(top[1])
        if best is None or value > best[0]:
            best = value, at, size
    _, at, size = best
    out = Board(box[0] + at[0], box[1] + at[1], 8 * size)
    return (
        out
        if out.side >= 160
        and out.left > -4
        and out.top > -4
        and out.left + out.side < image.width + 4
        and out.top + out.side < image.height + 4
        else None
    )


def checkered(image, board):
    """Whether the squares there really have two colours in turn."""
    from PIL import Image

    small = image.crop(board.box).convert("RGB").resize((128, 128), Image.BOX)
    px, colours = small.load(), []
    for y in range(8):
        for x in range(8):
            corners = [px[x * 16 + u, y * 16 + v] for u, v in ((1, 1), (14, 1), (1, 14), (14, 14))]
            colours.append(tuple(sum(sorted(c[k] for c in corners)[1:3]) / 2 for k in range(3)))
    pale, dark = ([colours[n] for n in range(64) if (n % 8 + n // 8) % 2 == odd] for odd in (0, 1))
    middle = [tuple(sorted(c[k] for c in some)[16] for k in range(3)) for some in (pale, dark)]

    def far(a, b):
        return max(abs(p - q) for p, q in zip(a, b))

    if far(*middle) < 14:
        return False
    right = sum(far(c, middle[0]) <= far(c, middle[1]) for c in pale) + sum(
        far(c, middle[1]) <= far(c, middle[0]) for c in dark
    )
    return right >= 52


# ---- which move was that


def changes(game, move):
    """{square: what is there now} after a move."""
    before = list(game.b)
    game.make(move, True)
    out = {sq: p for sq, p in enumerate(game.b) if p != before[sq]}
    game.back()
    return out


def follow(game, signs, both=False):
    """The moves that lead from this position to what is seen: [] when it is the same one, [move], with `both` also [move, answer]. None when none do.
    `signs`: 64 signs from a1 to h8, "?" where nothing can be told."""
    if signs.count("?") > DIM:
        return None  # that is not the board
    want = {sq: sign for sq, sign in enumerate(signs) if sign != "?" and chess.LETTERS[game.b[sq]] != sign}
    if not want:
        return []

    def fits(change, want):
        return all(sq in change and chess.LETTERS[change[sq]] == sign for sq, sign in want.items()) and all(
            signs[sq] in ("?", chess.LETTERS[p]) for sq, p in change.items()
        )

    some = [move for move in game.legal() if fits(changes(game, move), want)]
    if len(some) > 1:  # only what becomes of a pawn can be in doubt
        some.sort(key=lambda move: move >> 12 != chess.QUEEN)
    if some:
        return some[:1]
    if both and len(want) <= 8:
        for move in game.legal():
            game.make(move, True)
            rest = follow(game, signs)
            game.back()
            if rest:
                return [move, *rest]
    return None
