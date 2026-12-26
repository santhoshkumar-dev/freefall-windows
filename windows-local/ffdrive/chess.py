"""Chess: its rules, and a player that thinks for about a second. It knows no website and no picture. chessboard.py reads the
board from the screen, and eyes.py moves the pieces.

The 64 squares go from a1 (0) to h8 (63). White's pieces are 1 to 6, Black's the same with a minus. A move is one number: from, to
and what a pawn becomes."""

from __future__ import annotations

import random
import re
import time

PAWN, KNIGHT, BISHOP, ROOK, QUEEN, KING = range(1, 7)
LETTERS = ".PNBRQKkqrbnp"  # by the number of the piece. A minus counts from the end
NAMES = "", "pawn", "knight", "bishop", "rook", "queen", "king"
WORTH = 0, 100, 325, 340, 500, 975, 20000, 20000, 975, 500, 340, 325, 100
WEIGHT = 0, 0, 1, 1, 2, 4, 0, 0, 4, 2, 1, 1, 0  # how much a piece says about whether the end of the game has come
MATE = 30000
NO = 64  # no square: nothing can be taken in passing
START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq -"


def square(name):
    return ord(name[0]) - 97 + 8 * (int(name[1]) - 1)


def called(sq):
    return "abcdefgh"[sq & 7] + str((sq >> 3) + 1)


# ---- where each piece can go from each square


def _ray(sq, dx, dy, far=8):
    out, x, y = [], (sq & 7) + dx, (sq >> 3) + dy
    while 0 <= x < 8 and 0 <= y < 8 and len(out) < far:
        out.append(x + 8 * y)
        x, y = x + dx, y + dy
    return tuple(out)


_STRAIGHT, _SLANT = ((0, 1), (1, 0), (0, -1), (-1, 0)), ((1, 1), (1, -1), (-1, -1), (-1, 1))
_JUMPS = tuple((x, y) for x in (-2, -1, 1, 2) for y in (-2, -1, 1, 2) if abs(x) != abs(y))
ROOKS = [tuple(r for d in _STRAIGHT if (r := _ray(sq, *d))) for sq in range(64)]
BISHOPS = [tuple(r for d in _SLANT if (r := _ray(sq, *d))) for sq in range(64)]
JUMPS = [tuple(t for d in _JUMPS for t in _ray(sq, *d, 1)) for sq in range(64)]
NEAR = [tuple(t for d in _STRAIGHT + _SLANT for t in _ray(sq, *d, 1)) for sq in range(64)]
# With the finished move behind each place: that saves work where it counts.
_GO = {
    kind: [tuple(tuple((to, sq | to << 6) for to in ray) for ray in rays[sq]) for sq in range(64)]
    for kind, rays in ((BISHOP, BISHOPS), (ROOK, ROOKS), (QUEEN, [ROOKS[sq] + BISHOPS[sq] for sq in range(64)]))
}
_HOP = {
    kind: [tuple((to, sq | to << 6) for to in jumps[sq]) for sq in range(64)]
    for kind, jumps in ((KNIGHT, JUMPS), (KING, NEAR))
}
_HITS = {
    side: [tuple(t for dx in (-1, 1) for t in _ray(sq, dx, side, 1)) for sq in range(64)] for side in (1, -1)
}  # what a pawn there can take
_LINE = [
    bytearray(64) for _ in range(64)
]  # whether two squares lie on one line: only then a piece can be what covers its king
for _sq in range(64):
    for _r in ROOKS[_sq] + BISHOPS[_sq]:
        for _t in _r:
            _LINE[_sq][_t] = 1
_RIGHTS = [0] * 64  # which castling is over once something moves from or to this square
for _name, _bits in dict(a1=2, h1=1, e1=3, a8=8, h8=4, e8=12).items():
    _RIGHTS[square(_name)] = _bits

# ---- what a piece is worth on each square: from the eighth row down to the first, files a to d. The others are their mirror image.
_VALUE = {PAWN: (88, 104), KNIGHT: (335, 295), BISHOP: (352, 312), ROOK: (480, 525), QUEEN: (985, 950), KING: (0, 0)}
_PLACE = {
    PAWN: (
        "0 0 0 0  60 75 70 80  5 20 30 45  -10 5 8 25  -18 -2 6 24  -16 0 0 4  -20 4 -2 -20  0 0 0 0",
        "0 0 0 0  130 125 115 110  75 70 58 50  28 20 10 4  10 6 -2 -5  2 4 -2 0  6 4 4 6  0 0 0 0",
    ),
    KNIGHT: (
        "-120 -60 -30 -30  -45 -20 20 15  -15 22 35 45  -2 10 22 35  -8 5 17 20  -18 0 12 17  -25 -20 -5 2  -70 -20 -25 -15",
        "-55 -35 -20 -20  -28 -10 -8 -2  -18 -5 8 10  -12 4 14 20  -12 2 13 20  -18 -3 2 12  -30 -12 -8 -3  -38 -35 -18 -14",
    ),
    BISHOP: (
        "-20 -10 -25 -25  -15 8 -6 -8  -5 18 25 22  -2 8 18 32  -2 8 14 24  4 16 15 14  8 20 14 5  -15 -5 -12 -14",
        "-12 -10 -8 -6  -6 -3 2 -6  1 0 2 2  -2 6 10 11  -5 3 10 13  -8 -1 6 11  -12 -10 -3 2  -16 -8 -12 -3",
    ),
    ROOK: (
        "25 28 28 35  25 28 45 50  0 18 22 28  -15 -5 8 18  -25 -15 -8 2  -32 -18 -12 -8  -38 -14 -12 -6  -14 -10 4 14",
        "12 10 13 12  10 11 9 6  6 6 5 4  4 4 6 2  3 3 4 2  -3 -1 -4 -2  -5 -5 -1 0  -8 -2 1 0",
    ),
    QUEEN: (
        "-5 8 20 25  -8 -25 0 5  -5 -5 12 18  -20 -18 -10 -8  -12 -15 -8 -8  -10 0 -6 -4  -18 -6 6 4  -10 -14 -8 5",
        "-5 15 20 25  -8 20 30 42  -10 10 25 42  8 25 30 45  -5 22 22 38  -12 -8 12 10  -22 -22 -20 -14  -32 -28 -24 -20",
    ),
    KING: (
        "-60 -50 -60 -70  -60 -50 -60 -70  -60 -50 -60 -70  -60 -50 -60 -70  -50 -40 -55 -65  -25 -20 -35 -45  0 5 -15 -45  12 30 8 -18",
        "-60 -30 -18 -15  -10 15 14 17  8 20 24 18  -5 22 26 28  -15 2 20 25  -18 0 11 20  -25 -8 4 12  -45 -28 -15 -20",
    ),
}
MIDDLE, LATE = (
    [[0] * 64 for _ in range(13)],
    [[0] * 64 for _ in range(13)],
)  # for the middle and for the end of the game, seen from White
for _kind, _tables in _PLACE.items():
    for _out, _base, _table in zip((MIDDLE, LATE), _VALUE[_kind], _tables):
        _cells = [int(v) for v in _table.split()]
        for _sq in range(64):
            _x, _y = _sq & 7, _sq >> 3
            _out[_kind][_sq] = _base + _cells[4 * (7 - _y) + min(_x, 7 - _x)]
            _out[-_kind][_sq ^ 56] = -_out[_kind][_sq]

_dice = random.Random(2203)
_KEYS = [[_dice.getrandbits(62) for _ in range(64)] for _ in range(13)]
_SIDE, _CASTLE, _PASSING = (
    _dice.getrandbits(62),
    [_dice.getrandbits(62) for _ in range(16)],
    [_dice.getrandbits(62) for _ in range(65)],
)


class Game:
    """One position, and how it came about."""

    __slots__ = "b", "side", "castle", "ep", "key", "mg", "eg", "phase", "pawns", "kings", "still", "past"

    def __init__(self, text=START):
        rows, side, castle, passing = (
            (text.split() + ["w", "-", "-"])[:4] if len(text.split()) < 4 else text.split()[:4]
        )
        self.b, self.past, self.still = [0] * 64, [], 0
        self.kings = [0, 0, 0]  # [1] White's, [-1] Black's
        for y, row in zip(range(7, -1, -1), rows.split("/")):
            x = 0
            for c in row:
                if c.isdigit():
                    x += int(c)
                    continue
                n = LETTERS.index(c)
                self.b[x + 8 * y] = p = n if n < 7 else n - 13
                if abs(p) == KING:
                    self.kings[1 if p > 0 else -1] = x + 8 * y
                x += 1
        self.side = 1 if side == "w" else -1
        self.castle = sum(
            bit
            for letter, bit, king, rook in (("K", 1, 4, 7), ("Q", 2, 4, 0), ("k", 4, 60, 63), ("q", 8, 60, 56))
            if letter in castle
            and self.b[king] == (KING if bit < 4 else -KING)
            and self.b[rook] == (ROOK if bit < 4 else -ROOK)
        )
        self.ep = square(passing) if passing != "-" else NO
        self.count()

    def count(self):
        """What is kept up to date with each move, from the beginning."""
        self.key = self.pawns = 0
        self.mg = self.eg = self.phase = 0
        for sq, p in enumerate(self.b):
            if p:
                self.key ^= _KEYS[p][sq]
                self.mg += MIDDLE[p][sq]
                self.eg += LATE[p][sq]
                self.phase += WEIGHT[p]
                if p in (1, -1):
                    self.pawns ^= _KEYS[p][sq]
        self.key ^= _CASTLE[self.castle] ^ _PASSING[self.ep] ^ (_SIDE if self.side < 0 else 0)

    def copy(self):
        other = object.__new__(Game)
        for name in self.__slots__:
            value = getattr(self, name)
            setattr(other, name, list(value) if isinstance(value, list) else value)
        return other

    def rows(self):
        """The board as text, from the eighth row down."""
        return ["".join(LETTERS[self.b[x + 8 * y]] for x in range(8)) for y in range(7, -1, -1)]

    def fen(self):
        rows = "/".join(re.sub(r"\.+", lambda m: str(len(m[0])), row) for row in self.rows())
        return f"{rows} {'w' if self.side > 0 else 'b'} {''.join(c for c, bit in zip('KQkq', (1, 2, 4, 8)) if self.castle & bit) or '-'} {called(self.ep) if self.ep < NO else '-'}"

    # ---- the rules
    def attacked(self, sq, by):
        """Whether the side `by` could take something on this square."""
        b = self.b
        knight, king, pawn, queen, rook, bishop = (2, 6, 1, 5, 4, 3) if by > 0 else (-2, -6, -1, -5, -4, -3)
        for t in JUMPS[sq]:
            if b[t] == knight:
                return True
        for ray in ROOKS[sq]:
            for t in ray:
                if p := b[t]:
                    if p == rook or p == queen or p == king and t == ray[0]:
                        return True
                    break
        for ray in BISHOPS[sq]:
            for t in ray:
                if p := b[t]:
                    if p == bishop or p == queen or p == king and t == ray[0]:
                        return True
                    break
        for t in _HITS[-by][sq]:
            if b[t] == pawn:
                return True
        return False

    def checked(self):
        return self.attacked(self.kings[self.side], -self.side)

    def moves(self, takes=False):
        """All moves, also those that would leave the own king in check: make() refuses them. `takes`: only captures and new queens."""
        b, side, out = self.b, self.side, []
        add = out.append
        ahead = 8 * side
        for sq, p in (
            [one for one in enumerate(b) if one[1] > 0] if side > 0 else [one for one in enumerate(b) if one[1] < 0]
        ):
            kind = p * side
            if kind == 1:
                y = sq >> 3
                last = y == 6 if side > 0 else y == 1
                for to in _HITS[side][sq]:
                    if b[to] * side < 0 or to == self.ep:
                        if last:
                            for new in (5, 2, 4, 3):
                                add(sq | to << 6 | new << 12)
                        else:
                            add(sq | to << 6)
                to = sq + ahead
                if not b[to]:
                    if last:
                        for new in (5,) if takes else (5, 2, 4, 3):
                            add(sq | to << 6 | new << 12)
                    elif not takes:
                        add(sq | to << 6)
                        if y == (1 if side > 0 else 6) and not b[to + ahead]:
                            add(sq | to + ahead << 6)
            elif kind == 2 or kind == 6:
                for to, move in _HOP[kind][sq]:
                    q = b[to] * side
                    if q < 0 or not q and not takes:
                        add(move)
            else:
                for ray in _GO[kind][sq]:
                    for to, move in ray:
                        if q := b[to]:
                            if q * side < 0:
                                add(move)
                            break
                        if not takes:
                            add(move)
        if not takes and self.castle & (3 if side > 0 else 12):
            home = 4 if side > 0 else 60
            if not self.attacked(home, -side):
                if (
                    self.castle & (1 if side > 0 else 4)
                    and not b[home + 1]
                    and not b[home + 2]
                    and not self.attacked(home + 1, -side)
                ):
                    add(home | home + 2 << 6)
                if (
                    self.castle & (2 if side > 0 else 8)
                    and not b[home - 1]
                    and not b[home - 2]
                    and not b[home - 3]
                    and not self.attacked(home - 1, -side)
                ):
                    add(home | home - 2 << 6)
        return out

    def make(self, move, safe=False):
        """Carry a move out. False, and nothing has changed, when it leaves the own king in check. `safe`: that was looked at already."""
        b, side = self.b, self.side
        sq, to, new = move & 63, move >> 6 & 63, move >> 12
        p, got, ep = b[sq], b[to], self.ep
        self.past.append((move, got, self.castle, ep, self.key, self.mg, self.eg, self.phase, self.pawns, self.still))
        keys = _KEYS[p]
        key = self.key ^ _SIDE ^ _PASSING[ep] ^ keys[sq]
        mg, eg = self.mg - MIDDLE[p][sq], self.eg - LATE[p][sq]
        b[sq] = 0
        self.still += 1
        self.ep = NO
        if got:
            key ^= _KEYS[got][to]
            mg -= MIDDLE[got][to]
            eg -= LATE[got][to]
            self.phase -= WEIGHT[got]
            self.still = 0
            if got == -side:
                self.pawns ^= _KEYS[got][to]
        if p == side:
            self.still = 0
            self.pawns ^= keys[sq] ^ keys[to]
            if to == ep:
                at = to - 8 * side
                b[at] = 0
                key ^= _KEYS[-p][at]
                mg -= MIDDLE[-p][at]
                eg -= LATE[-p][at]
                self.pawns ^= _KEYS[-p][at]
            elif to - sq == 16 * side:
                foe = -side
                if (
                    to & 7 and b[to - 1] == foe or to & 7 < 7 and b[to + 1] == foe
                ):  # only when somebody could take it there
                    self.ep = sq + 8 * side
            if new:
                self.pawns ^= keys[to]
                p = new * side
                self.phase += WEIGHT[p]
        elif p == 6 * side:
            self.kings[side] = to
            if to - sq == 2 or sq - to == 2:
                old, now = (to + 1, to - 1) if to > sq else (to - 2, to + 1)
                rook = 4 * side
                b[old], b[now] = 0, rook
                key ^= _KEYS[rook][old] ^ _KEYS[rook][now]
                mg += MIDDLE[rook][now] - MIDDLE[rook][old]
                eg += LATE[rook][now] - LATE[rook][old]
        b[to] = p
        if self.castle and (lost := self.castle & (_RIGHTS[sq] | _RIGHTS[to])):
            key ^= _CASTLE[self.castle] ^ _CASTLE[self.castle ^ lost]
            self.castle ^= lost
        self.key = key ^ _KEYS[p][to] ^ _PASSING[self.ep]
        self.mg, self.eg = mg + MIDDLE[p][to], eg + LATE[p][to]
        self.side = -side
        king = self.kings[side]
        if not safe and self.attacked(king, -side):
            self.back()
            return False
        return True

    def back(self):
        """Take the last move back."""
        move, got, self.castle, self.ep, self.key, self.mg, self.eg, self.phase, self.pawns, self.still = (
            self.past.pop()
        )
        b = self.b
        self.side = side = -self.side
        sq, to = move & 63, move >> 6 & 63
        p = b[to]
        if move >> 12:
            p = side
        b[sq], b[to] = p, got
        if p == 6 * side:
            self.kings[side] = sq
            if to - sq == 2:
                b[to + 1], b[to - 1] = 4 * side, 0
            elif sq - to == 2:
                b[to - 2], b[to + 1] = 4 * side, 0
        elif p == side and to == self.ep:
            b[to - 8 * side] = -side

    def skip(self):
        """The other side moves twice. Only to see how bad that is."""
        self.past.append((0, 0, self.castle, self.ep, self.key, self.mg, self.eg, self.phase, self.pawns, self.still))
        self.key ^= _SIDE ^ _PASSING[self.ep] ^ _PASSING[NO]
        self.ep, self.side, self.still = NO, -self.side, 0

    def unskip(self):
        _, _, self.castle, self.ep, self.key, self.mg, self.eg, self.phase, self.pawns, self.still = self.past.pop()
        self.side = -self.side

    def legal(self):
        """The moves that the rules allow."""
        out = []
        for move in self.moves():
            if self.make(move):
                self.back()
                out.append(move)
        return out

    def over(self):
        """Why nobody can move on: "checkmate", "stalemate", "draw", or ""."""
        if not self.legal():
            return "checkmate" if self.checked() else "stalemate"
        men = sorted(abs(p) for p in self.b if p)
        few = len(men) < 4 and not any(p in (PAWN, ROOK, QUEEN) for p in men)
        return "draw" if few or self.still > 99 or sum(one[4] == self.key for one in self.past) >= 2 else ""

    # ---- moves in words
    def short(self, move):
        """As players write it: Nf3, exd5, O-O, e8=Q+."""
        sq, to, new = move & 63, move >> 6 & 63, move >> 12
        kind = abs(self.b[sq])
        takes = bool(self.b[to]) or kind == PAWN and to == self.ep
        if kind == KING and abs(to - sq) == 2:
            text = "O-O" if to > sq else "O-O-O"
        elif kind == PAWN:
            text = (called(sq)[0] + "x" if takes else "") + called(to) + ("=" + LETTERS[new] if new else "")
        else:
            others = [
                m & 63 for m in self.legal() if m >> 6 & 63 == to and m & 63 != sq and self.b[m & 63] == self.b[sq]
            ]
            which = (
                ""
                if not others
                else called(sq)[0]
                if all(o & 7 != sq & 7 for o in others)
                else called(sq)[1]
                if all(o >> 3 != sq >> 3 for o in others)
                else called(sq)
            )
            text = LETTERS[kind] + which + ("x" if takes else "") + called(to)
        self.make(move, safe=True)
        text += "#" if self.checked() and not self.legal() else "+" if self.checked() else ""
        self.back()
        return text

    def words(self, move):
        """As one says it: knight to f3, pawn takes d5, castles."""
        sq, to, new = move & 63, move >> 6 & 63, move >> 12
        kind = abs(self.b[sq])
        takes = bool(self.b[to]) or kind == PAWN and to == self.ep
        if kind == KING and abs(to - sq) == 2:
            text = "castles " + ("short" if to > sq else "long")
        else:
            text = f"{NAMES[kind]} {'takes' if takes else 'to'} {called(to)}" + (
                f" and becomes a {NAMES[new]}" if new else ""
            )
        ends = self.short(move)[-1]
        return text + (", checkmate" if ends == "#" else ", check" if ends == "+" else "")

    def meant(self, text):
        """The moves that a text can mean: “Nf3”, “g1f3”, “knight to f3”, “castle”, “exd5”, “e8=Q”."""
        said = re.sub(r"[+#!?]|\be\.?p\.?\b", "", str(text)).strip()
        legal = self.legal()
        for move in legal:
            if said.replace("0", "O") == self.short(move).rstrip("+#"):
                return [move]
        low = " ".join(said.lower().replace("-", " ").replace("0", "o").split())
        if re.search(r"\bcastl|^o o\b", low):
            far = bool(re.search(r"o o o|long|queen", low))
            near = bool(re.search(r"short|king ?side|kings side", low)) or low == "o o"
            some = [m for m in legal if abs(self.b[m & 63]) == KING and abs((m >> 6 & 63) - (m & 63)) == 2]
            return [m for m in some if (m >> 6 & 63 < m & 63) == far] if far or near else some
        spots = re.findall(
            r"(?<![a-z])([a-h]) ?([1-8])(?!\d)",
            re.sub(r"\b([nbrqkp])(?=x?[a-h]?[1-8]?x?[a-h][1-8])", r"\1 ", low.replace("x", " ")),
        )
        new = re.search(
            r"(?:=|\bbecomes? an? |\bpromot\w* to an? |\binto an? )\s*(queen|rook|bishop|knight|[qrbn]\b)", low
        )
        rest = low[: new.start()] if new else low
        kind = next((n for n, name in enumerate(NAMES) if n and re.search(rf"\b{name}\b", rest)), 0)
        if not kind and (m := re.match(r"([NBRQKP])(?=[a-h1-8x ])", said)):
            kind = LETTERS.index(m[1])
        some = [m for m in legal if not kind or abs(self.b[m & 63]) == kind]
        if len(spots) > 1:
            some = [
                m for m in some if called(m & 63) == "".join(spots[0]) and called(m >> 6 & 63) == "".join(spots[-1])
            ]
        elif spots:
            some = [m for m in some if called(m >> 6 & 63) == "".join(spots[0])]
            if not kind and re.fullmatch(r"(?:to )?[a-h] ?[1-8]", low):
                some = [m for m in some if abs(self.b[m & 63]) == PAWN] or some
            if m := re.match(r"(?:[NBRQKP]\s*)?([a-h1-8])\s*x?\s*[a-h][1-8]", said):  # Nbd2, exd5
                some = [m_ for m_ in some if m[1] in called(m_ & 63)] or some
            elif m := re.search(r"\b([a-h]) pawn\b", low):
                some = [m_ for m_ in some if called(m_ & 63)[0] == m[1]]
        elif (m := re.search(r"\b(?:takes?|captures?|x)\b(.*)", low)) and (
            prey := next((n for n, name in enumerate(NAMES) if n and name in m[1]), 0)
        ):
            mover = next((n for n, name in enumerate(NAMES) if n and re.search(rf"\b{name}\b", low[: m.start()])), 0)
            some = [
                m_ for m_ in legal if abs(self.b[m_ >> 6 & 63]) == prey and (not mover or abs(self.b[m_ & 63]) == mover)
            ]
        elif not kind:
            return []
        if any(m >> 12 for m in some):
            wanted = LETTERS.index(new[1][0].upper() if new[1] != "knight" else "N") if new else QUEEN
            some = [m for m in some if m >> 12 in (0, wanted)]
        return some


# ---- how it stands
_GOES = 0, 0, 6, 12, 26, 50, 90, 0  # a pawn that nobody can stop any more, by how far it has come
_shapes = {}


def shape(game):
    """What the pawns and the walls before the kings are worth, for the middle and for the end. It is remembered: pawns move seldom."""
    where = game.pawns, game.kings[1], game.kings[-1]
    if found := _shapes.get(where):
        return found
    b, mg, eg = game.b, 0, 0
    pawns = {side: [sq for sq in range(8, 56) if b[sq] == side] for side in (1, -1)}
    for side, some in pawns.items():
        files = [0] * 10
        for sq in some:
            files[(sq & 7) + 1] += 1
        foes = [(sq & 7, sq >> 3) for sq in pawns[-side]]
        for sq in some:
            x, y = sq & 7, sq >> 3
            if files[x + 1] > 1:
                mg, eg = mg - 6 * side, eg - 14 * side
            alone = not files[x] and not files[x + 2]
            if alone:
                mg, eg = mg - 12 * side, eg - 12 * side
            if not any(abs(fx - x) < 2 and (fy - y) * side > 0 for fx, fy in foes):
                far = y if side > 0 else 7 - y
                held = any(b[t] == side for t in _HITS[-side][sq])
                mine, theirs = game.kings[side], game.kings[-side]
                stop = sq + 8 * side
                near = lambda k: max(abs((k & 7) - (stop & 7)), abs((k >> 3) - (stop >> 3)))
                mg += side * (_GOES[far] // 2 + 6 * held)
                eg += side * (
                    _GOES[far] + (8 + far * 3) * held + (near(theirs) * 5 - near(mine) * 2) * max(0, far - 2) // 2
                )
        king = game.kings[side]
        x, y = king & 7, king >> 3
        if y == (0 if side > 0 else 7) or y == (1 if side > 0 else 6):
            for fx in range(max(0, min(x, 6) - 1), min(8, max(x, 1) + 2)):
                wall = [b[fx + 8 * (y + side * n)] == side for n in (1, 2) if 0 <= y + side * n < 8]
                mg += side * (12 if wall and wall[0] else 6 if any(wall) else -14)
    if len(_shapes) > 60000:
        _shapes.clear()
    _shapes[where] = mg, eg
    return mg, eg


def level(game):
    """How good the position is for the side to move, in hundredths of a pawn. Nothing is tried out."""
    mg, eg = game.mg, game.eg
    more, later = shape(game)
    phase = min(24, game.phase)
    value = ((mg + more) * phase + (eg + later) * (24 - phase)) // 24
    if phase < 7 and (
        value > 350 or value < -350
    ):  # nearly won: the other king has to go to the edge, and the own one comes near
        strong = 1 if value > 0 else -1
        mine, lost = game.kings[strong], game.kings[-strong]
        out = max(3 - (lost & 7), (lost & 7) - 4) + max(3 - (lost >> 3), (lost >> 3) - 4)
        apart = abs((mine & 7) - (lost & 7)) + abs((mine >> 3) - (lost >> 3))
        value += strong * (12 * out + 5 * (14 - apart))
    return (value if game.side > 0 else -value) + 10


# ---- thinking
class _Out(Exception):
    pass


class Thought:
    """What came out of it: the move, its worth in hundredths of a pawn for who moves, the line that is expected, how deep it was looked."""

    def __init__(self, move=0, worth=0, line=(), depth=0, others=()):
        self.move, self.worth, self.line, self.depth, self.others = move, worth, list(line), depth, list(others)

    def mate(self):
        """In how many moves it is over. Minus: against who moves. 0: not in sight."""
        far = MATE - abs(self.worth)
        return 0 if far > 200 else (far + 1) // 2 * (1 if self.worth > 0 else -1)


_table = {}


def think(game, seconds=0.8, stop=lambda: False, deepest=60, book=True, avoid=()):
    """Look for the best move. It looks one move further each time, until the time is over. `avoid`: moves that must not be tried."""
    legal = [m for m in game.legal() if m not in avoid]
    if not legal:
        return Thought()
    if book and not avoid and (known := [m for m in opening(game) if m in legal]):
        return Thought(random.choice(known), 20)
    if len(legal) == 1 and book:
        return Thought(legal[0], level(game))
    game = game.copy()
    clock = time.perf_counter
    end, nodes = clock() + seconds, 0
    table = _table
    if len(table) > 400_000:
        table.clear()
    killers, history = [[0, 0] for _ in range(140)], [0] * 8192
    b, past, make, back = game.b, game.past, game.make, game.back
    soon = MATE - 200

    def quiet(alpha, beta, ply):
        """Only what is taken now. A position is judged when nothing hangs any more."""
        nonlocal nodes
        nodes += 1
        if not nodes & 255 and (clock() > end or stop()):
            raise _Out
        best = level(game)
        if best >= beta or ply > 90:
            return best
        base = best + 160
        if best > alpha:
            alpha = best
        side = game.side
        for _, move in sorted(
            [(WORTH[b[m >> 6 & 63]] * 16 - WORTH[b[m & 63]] + (m >> 12) * 900, m) for m in game.moves(True)],
            reverse=True,
        ):
            to = move >> 6 & 63
            prey, own = WORTH[b[to]] or 100, WORTH[b[move & 63]]
            if move >> 12:
                if move >> 12 != 5:
                    continue
                prey += 800
            if base + prey <= alpha:
                continue
            if own > prey + 60 and game.attacked(to, -side):  # it would be lost for less
                continue
            if not make(move):
                continue
            value = -quiet(-beta, -alpha, ply + 1)
            back()
            if value > best:
                best = value
                if value > alpha:
                    alpha = value
                    if value >= beta:
                        break
        return best

    def search(depth, alpha, beta, ply, may_skip=True):
        nonlocal nodes
        nodes += 1
        if not nodes & 255 and (clock() > end or stop()):
            raise _Out
        key, still = game.key, game.still
        if still > 3:  # the same position again is a draw
            if still > 99:
                return 0
            for n in range(4, min(still, len(past)) + 1, 2):
                if past[-n][4] == key:
                    return 0
        side = game.side
        checked = game.attacked(game.kings[side], -side)
        if checked:
            depth += 1
        if depth <= 0:
            return quiet(alpha, beta, ply)
        first, old = 0, table.get(key)
        if old:
            deep, kind, value, first = old
            if deep >= depth:
                if value > soon:
                    value -= ply
                elif value < -soon:
                    value += ply
                if kind == 0 or kind == 1 and value >= beta or kind == 2 and value <= alpha:
                    return value
        wide = beta - alpha > 1
        now = 0 if checked else level(game)
        if not checked and not wide and -soon < beta < soon:
            if depth < 6 and now - 85 * depth >= beta:
                return now
            if (
                may_skip
                and depth > 2
                and now >= beta
                and game.phase > 2
                and any(p * side > 1 and p * side < 6 for p in b)
            ):
                game.skip()
                try:
                    value = -search(depth - 3 - depth // 5 - (now - beta > 200), -beta, 1 - beta, ply + 1, False)
                finally:
                    game.unskip()
                if value >= beta:
                    return beta if value > soon else value
        if not first and depth > 5 and wide:
            depth -= 1  # nothing is known here yet: look less far first
        one, two = killers[ply]
        shift = 0 if side > 0 else 4096
        order = []
        for m in game.moves():
            got = b[m >> 6 & 63]
            order.append(
                (
                    1 << 30
                    if m == first
                    else (1 << 28) + WORTH[got] * 16 - WORTH[b[m & 63]]
                    if got
                    else 1 << 27
                    if m >> 12 == 5
                    else (1 << 26) + 1
                    if m == one
                    else 1 << 26
                    if m == two
                    else history[m & 4095 | shift],
                    m,
                )
            )
        order.sort(reverse=True)
        best, choice, start, tried, silent = -MATE, 0, alpha, 0, []
        for rank, m in order:
            loud = b[m >> 6 & 63] or m >> 12
            if tried and not loud and not checked and best > -soon:
                if (
                    depth < 4
                    and tried > 5 + 5 * depth * depth
                    or depth < 5
                    and now + 90 + 95 * depth <= alpha
                    and rank < 1 << 26
                ):
                    continue  # late, quiet and far from enough
            if not make(m):
                continue
            tried += 1
            if tried == 1:
                value = -search(depth - 1, -beta, -alpha, ply + 1)
            else:
                less = 0
                if depth > 2 and tried > 3 and not loud and not checked:
                    less = 1 + (tried > 9) + (depth > 6 and tried > 16) - (rank >= 1 << 26) - (wide and tried < 9)
                    less = max(0, min(less, depth - 2))
                value = -search(depth - 1 - less, -alpha - 1, -alpha, ply + 1)
                if value > alpha and less:
                    value = -search(depth - 1, -alpha - 1, -alpha, ply + 1)
                if alpha < value < beta:
                    value = -search(depth - 1, -beta, -alpha, ply + 1)
            back()
            if value > best:
                best, choice = value, m
                if value > alpha:
                    alpha = value
                    if value >= beta:
                        if not loud:
                            if one != m:
                                killers[ply] = [m, one]
                            gain = depth * depth
                            history[m & 4095 | shift] += gain
                            for other in silent:
                                history[other & 4095 | shift] -= gain
                        break
            if not loud:
                silent.append(m)
        if not tried:
            return -MATE + ply if checked else 0
        table[key] = (
            depth,
            0 if start < best < beta else 1 if best >= beta else 2,
            best + ply if best > soon else best - ply if best < -soon else best,
            choice or first,
        )
        return best

    result, scores = Thought(legal[0], level(game)), {m: 0 for m in legal}
    began, calm, level_of = clock(), 0, len(past)
    try:
        legal.sort(key=lambda m: (WORTH[b[m >> 6 & 63]], MIDDLE[b[m & 63]][m >> 6 & 63] * game.side), reverse=True)
        for depth in range(1, deepest + 1):
            near = 35 if depth > 3 else MATE
            low, high = max(-MATE, result.worth - near), min(MATE, result.worth + near)
            while True:
                alpha, best, choice = low, -MATE, 0
                for n, m in enumerate(legal):
                    make(m, True)
                    if n == 0:
                        value = -search(depth - 1, -high, -alpha, 1)
                    else:
                        value = -search(depth - 1 - (depth > 3 and n > 8 and not past[-1][1]), -alpha - 1, -alpha, 1)
                        if value > alpha:
                            value = -search(depth - 1, -high, -alpha, 1)
                    back()
                    scores[m] = value
                    if value > best:
                        best, choice = value, m
                        if value > alpha:
                            alpha = value
                            legal.remove(m)
                            legal.insert(0, m)
                            if low < value:  # also when the time ends in the middle of this round
                                result = Thought(m, value, result.line if m == result.move else (), depth)
                            if value >= high:
                                break
                if best <= low and low > -MATE:
                    low = -MATE
                elif best >= high and high < MATE:
                    high = MATE
                else:
                    break
            calm = calm + 1 if result.move == choice else 0
            result = Thought(choice, best, _line(game, choice), depth)
            if abs(best) > soon and MATE - abs(best) <= depth + 1 or clock() - began > seconds * 0.55:
                break  # it is decided, or the next round would not be finished
            if calm > 4 and depth > 5 and clock() - began > seconds * 0.4:
                break
    except _Out:
        while len(past) > level_of:  # in the middle of a line
            back() if past[-1][0] else game.unskip()
    if not result.line:
        result.line = [result.move]
    return result


def _line(game, move, far=6):
    """The moves that both sides are expected to make, as they were found."""
    out, seen = [move], set()
    copy = game.copy()
    copy.make(move, True)
    while (
        len(out) < far and copy.key not in seen and (old := _table.get(copy.key)) and old[3] and old[3] in copy.legal()
    ):
        seen.add(copy.key)
        out.append(old[3])
        copy.make(old[3], True)
    return out


# ---- the first moves, as everybody plays them
_LINES = """e2e4 e7e5 g1f3 b8c6 f1b5 a7a6 b5a4 g8f6 e1g1 f8e7 f1e1 b7b5 a4b3 d7d6
e2e4 e7e5 g1f3 b8c6 f1c4 f8c5 c2c3 g8f6 d2d3 d7d6 e1g1 e8g8
e2e4 e7e5 g1f3 b8c6 f1c4 g8f6 d2d3 f8c5 e1g1 d7d6
e2e4 e7e5 g1f3 b8c6 d2d4 e5d4 f3d4 g8f6 d4c6 b7c6
e2e4 e7e5 g1f3 g8f6 f3e5 d7d6 e5f3 f6e4 d2d4 d6d5
e2e4 e7e5 g1f3 d7d6 d2d4 e5d4 f3d4 g8f6 b1c3 f8e7
e2e4 e7e5 b1c3 g8f6 g1f3 b8c6 f1b5 f8b4
e2e4 e7e5 f2f4 e5f4 g1f3 g7g5
e2e4 e7e5 f1c4 g8f6 d2d3 c7c6
e2e4 c7c5 g1f3 d7d6 d2d4 c5d4 f3d4 g8f6 b1c3 a7a6 c1e3 e7e5 d4b3
e2e4 c7c5 g1f3 b8c6 d2d4 c5d4 f3d4 g8f6 b1c3 d7d6 c1g5 e7e6
e2e4 c7c5 g1f3 e7e6 d2d4 c5d4 f3d4 b8c6 b1c3 d8c7
e2e4 e7e6 d2d4 d7d5 b1c3 g8f6 c1g5 f8e7 e4e5 f6d7
e2e4 e7e6 d2d4 d7d5 e4e5 c7c5 c2c3 b8c6 g1f3 d8b6
e2e4 c7c6 d2d4 d7d5 b1c3 d5e4 c3e4 c8f5 e4g3 f5g6 h2h4 h7h6
e2e4 c7c6 d2d4 d7d5 e4e5 c8f5 g1f3 e7e6 f1e2 c6c5
e2e4 d7d5 e4d5 d8d5 b1c3 d5a5 d2d4 g8f6 g1f3 c7c6
e2e4 d7d6 d2d4 g8f6 b1c3 g7g6 g1f3 f8g7 f1e2 e8g8
e2e4 g7g6 d2d4 f8g7 b1c3 d7d6 g1f3 g8f6
e2e4 g8f6 e4e5 f6d5 d2d4 d7d6 g1f3
e2e4 b8c6 g1f3 e7e5
d2d4 d7d5 c2c4 e7e6 b1c3 g8f6 c1g5 f8e7 e2e3 e8g8 g1f3 h7h6 g5h4 b7b6
d2d4 d7d5 c2c4 c7c6 g1f3 g8f6 b1c3 e7e6 e2e3 b8d7 f1d3 d5c4 d3c4 b7b5
d2d4 d7d5 c2c4 d5c4 g1f3 g8f6 e2e3 e7e6 f1c4 c7c5 e1g1 a7a6
d2d4 g8f6 c2c4 e7e6 b1c3 f8b4 e2e3 e8g8 f1d3 d7d5 g1f3 c7c5
d2d4 g8f6 c2c4 e7e6 g1f3 b7b6 g2g3 c8b7 f1g2 f8e7 e1g1 e8g8
d2d4 g8f6 c2c4 g7g6 b1c3 f8g7 e2e4 d7d6 g1f3 e8g8 f1e2 e7e5 e1g1 b8c6
d2d4 d7d5 g1f3 g8f6 c1f4 c7c5 e2e3 b8c6 c2c3 d8b6
d2d4 d7d5 c1f4 g8f6 e2e3 c7c5 c2c3 b8c6 b1d2 e7e6 g1f3 f8d6
d2d4 e7e6 c2c4 g8f6 b1c3 d7d5
d2d4 f7f5 g2g3 g8f6 f1g2 e7e6 g1f3 f8e7
c2c4 e7e5 b1c3 g8f6 g1f3 b8c6 g2g3 d7d5 c4d5 f6d5
c2c4 g8f6 b1c3 e7e6 e2e4 d7d5
g1f3 d7d5 g2g3 g8f6 f1g2 e7e6 e1g1 f8e7 d2d3 e8g8
g1f3 g8f6 c2c4 g7g6 b1c3 f8g7 e2e4 d7d6 d2d4 e8g8
b2b3 e7e5 c1b2 b8c6 e2e3 d7d5
f2f4 d7d5 g1f3 g8f6 e2e3 g7g6
b1c3 d7d5 e2e4 d5d4 c3e2 e7e5
e2e3 d7d5 d2d4 g8f6 g1f3 e7e6
d2d3 d7d5 g1f3 g8f6 g2g3 c7c5
a2a3 d7d5 d2d4 g8f6
h2h3 e7e5 e2e4 g8f6
g2g3 d7d5 f1g2 g8f6 g1f3 c7c5"""
_book = {}


def opening(game):
    """The moves that are known for this position."""
    if not _book:
        for line in _LINES.splitlines():
            one = Game()
            for word in line.split():
                move = square(word) | square(word[2:]) << 6
                _book.setdefault(one.key, []).append(move)
                one.make(move, True)
    return _book.get(game.key, [])
