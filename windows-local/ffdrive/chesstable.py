"""Sitting at a chess board on the screen: it reads the position, follows the game, makes moves with the hands of the agent, and looks after each one
whether it really happened. chess.py thinks, chessboard.py sees. The model only says what is wanted: play, make this move, show the best one.

Nothing here knows a website. Between two tasks the desk keeps what is known (`note`), so a game that goes on is not read anew."""

from __future__ import annotations

import re
import time
from types import SimpleNamespace

from . import chess, chessboard, stockfish

THINK = 0.8  # seconds for a move of our own program
STRONG = 1.5  # and of Stockfish
ARROW, INK = "chess-move", "#2f9e57"
TRIED = 1.1  # seconds until a move that was made has to show on the board
UNSURE = 2.5  # seconds that a board may look like nothing that is possible, before somebody has to look at it
LATER = 90.0  # seconds that an arrow waits for the move of the other side
SIDES = {1: "White", -1: "Black"}
MATERIAL = 0, 1, 3, 3, 5, 9, 0


class Lost(Exception):
    """It cannot go on alone. The text says why, for the model."""


class Table:
    def __init__(self, me, note=None):
        self.me, self.board, self.game, self.mine = me, None, None, 0
        self.sure = True  # it is known whose turn it is, and not only guessed
        self.window = None  # the place of the window that the board was found in
        self.refused = set()  # moves that the board did not take, in this position
        self.last = None  # the picture in small, to see whether something moved
        note = note or {}
        if note.get("fen"):
            self.game, self.sure = chess.Game(note["fen"]), note.get("sure", True)
            self.known = chessboard.Board(0, 0, 160)
            self.known.turned, self.mine = bool(note.get("turned")), note.get("mine") or 0
            self.known.looks = {
                sign: [(a, b, int(c, 16)) for a, b, c in some] for sign, some in (note.get("looks") or {}).items()
            }
        else:
            self.known = None

    def note(self):
        """What the next task should know."""
        if not self.game or not self.board:
            return None
        return dict(
            fen=self.game.fen(),
            turned=self.board.turned,
            mine=self.mine,
            sure=self.sure,
            looks={
                sign: [(round(a, 3), round(b, 1), f"{c:x}") for a, b, c in some]
                for sign, some in self.board.looks.items()
            },
        )

    # ---- seeing
    def shot(self, rect):
        from .ground import grab

        return grab(rect).convert("RGB")

    def on_screen(self):
        """The rectangle of the board on the screen."""
        l, t, r, b = self.board.box
        x, y = self.window[:2]
        return x + l, y + t, x + r, y + b

    def sit(self):
        """Find the board in the window in front, and read what stands on it."""
        me = self.me
        win = me.window()
        self.win = win
        if (
            self.board
            and self.window == win.rect
            and chessboard.checkered(self.shot(self.on_screen()), chessboard.Board(0, 0, self.board.side))
        ):
            return self.read()
        old = self.board or self.known
        found = chessboard.find(self.shot(win.rect))
        if not found:
            raise Lost(
                "there is no chess board in this window that I can see whole. Open a game, close what lies over the board, or scroll to it"
            )
        if old:
            found.looks, found.turned = old.looks, old.turned
        self.board, self.window = found, win.rect
        self.read()

    def cells(self):
        return self.board.cells(self.shot(self.on_screen()))

    def seen(self, cells):
        """64 signs from a1 to h8."""
        signs = self.board.read(cells)
        out = [""] * 64
        for n, sign in enumerate(signs):
            out[self.board.square(n)] = sign
        return "".join(out)

    def calm(self, most=1.5):
        """The board, once nothing slides over it any more."""
        end, last = time.monotonic() + most, None
        while True:
            self.me._check()
            now = self.cells()
            if (
                last
                and all(abs(a[0] - b[0]) < 0.03 and (a[2] ^ b[2]).bit_count() < 24 for a, b in zip(last, now))
                or time.monotonic() > end
            ):
                return now
            last = now
            time.sleep(0.05)

    def read(self):
        """Bring the game to what stands there: the moves since the last look, a new game, or a position read by the model."""
        cells = self.calm()
        if self.board.start(cells):
            if not self.game or self.game.past or self.game.fen() != chess.START:
                self.begin(chess.Game())
            self.mine = -1 if self.board.turned else 1
            return
        if self.board.looks and self.game and self.take_in(self.seen(cells)):
            return
        if game := self.board.begun(cells):
            self.begin(game)
            self.mine = -1 if self.board.turned else 1
            return
        if self.board.looks:
            signs = self.seen(cells)
            if "?" not in signs and self.settle(signs, seen=self.marked(signs)):
                return
        self.ask(cells)

    def marked(self, signs):
        return self.board.turn(self.shot(self.on_screen()), signs)

    def take_in(self, signs):
        """Whether these signs follow from the game as it is known: the same, one or two moves more, or some moves back."""
        moves = chessboard.follow(self.game, signs, both=True)
        if moves is None and not self.sure and (other := self.other_way()):  # it was the turn of the other one
            if moves := chessboard.follow(other, signs, both=True):
                self.game = other
            else:
                moves = None
        if moves is None:
            back = self.game.copy()
            for _ in range(min(8, len(back.past))):
                back.back()
                if chessboard.follow(back, signs) == []:
                    self.begin(back)
                    return True
            return False
        for move in moves:
            self.game.make(move, True)
            self.refused.clear()
        self.sure = self.sure or bool(moves)
        return True

    def other_way(self):
        """The same position with the other side to move. None when that cannot be: its king could be taken."""
        rows, side, *rest = self.game.fen().split()
        if self.game.attacked(self.game.kings[self.game.side], -self.game.side):
            return None
        return chess.Game(" ".join([rows, "b" if side == "w" else "w", *rest[:1], "-"]))

    def begin(self, game):
        self.game, self.sure = game, True
        self.refused.clear()

    def settle(self, signs, turn=0, seen=0):
        """A position without a history. False when no game can stand like this. Whose turn it is: `seen` on the board itself, or `turn`, which the model only believes."""
        if signs.count("K") != 1 or signs.count("k") != 1 or any(sign in "Pp" for sign in signs[:8] + signs[56:]):
            return False
        rows = "/".join(signs[8 * y : 8 * y + 8].replace(".", "1") for y in range(7, -1, -1))
        mine = self.mine or (-1 if self.board.turned else 1)
        game = chess.Game(f"{rows} w KQkq -")
        threatened = [side for side in (1, -1) if game.attacked(game.kings[side], -side)]
        if len(threatened) == 2:
            return False
        side = threatened[0] if threatened else seen or turn or mine
        self.begin(chess.Game(f"{rows} {'w' if side > 0 else 'b'} KQkq -"))
        self.sure = bool(threatened or seen)
        self.mine = mine
        return True

    def ask(self, cells):
        """In the middle of a game the model reads the board, once. From then on every piece is known by its look."""
        import io
        from PIL import Image

        me, data = self.me, io.BytesIO()
        self.shot(self.on_screen()).resize((768, 768), Image.LANCZOS).save(data, "JPEG", quality=80)
        me.emit("trace", stage="chess", code="read")
        for effort in ("low", "medium"):
            found = chessboard.rows_in(me.ask("Which board is this?", use="board", jpeg=data.getvalue(), effort=effort))
            me._check()
            if not found:
                continue
            self.board.turned = found[1]
            signs, _ = self.board.agreed(cells, found[0])
            out = [""] * 64
            for n, sign in enumerate(signs):
                out[self.board.square(n)] = sign
            self.mine = 0
            if self.settle("".join(out), found[2], self.marked("".join(out))):
                self.board.looks = {}
                self.board.learn(cells, signs)
                return
        raise Lost("I could not read this board for sure")

    def moved(self):
        """Whether anything is different there since the last time. Cheap: it is asked many times a second."""
        from .eyes import differs, glance

        now, was = glance(self.on_screen()), self.last
        self.last = now
        return was is None or differs(was, now)

    # ---- moving
    def at(self, sq):
        x, y = self.board.place(sq)
        return self.window[0] + x, self.window[1] + y

    def touch(self, sq):
        """One click on a square."""
        me = self.me
        good = me.held(lambda: me.tap(self.win, self.at(sq))["ok"])
        me._check()
        return good

    def shows(self, game, most, left):
        """Wait until the board shows this position, or what the other side has answered already. The moves of the answer, or None.
        `left`: the square that the piece came from. It has to be seen empty, or taken by the answer."""
        end = time.monotonic() + most
        while True:
            self.me._check()
            signs = self.seen(self.cells())
            moves = chessboard.follow(game, signs)
            if moves is not None and (signs[left] == "." or moves) or time.monotonic() > end:
                return moves if moves is not None and signs[left] != "?" else None
            time.sleep(0.05)

    def make(self, move):
        """Carry out a move on the screen, and see whether it is there. False when the board does not take it."""
        me, sq, to = self.me, move & 63, move >> 6 & 63
        after = self.game.copy()
        words = self.game.words(move)
        after.make(move, True)
        me.saying = words[:1].upper() + words[1:]
        me.progress()
        for way in ("click", "drag"):
            if way == "click":
                if not self.touch(sq) or not self.touch(to):
                    raise Lost("something lies over the board, or another window came to the front")
            elif not me.held(lambda: me.pull(self.win, self.at(sq), self.at(to))):
                raise Lost("something lies over the board, or another window came to the front")
            answer = self.shows(after, 0.45 if move >> 12 else TRIED, sq)
            if answer is None and move >> 12:  # which piece shall it be? The queen is offered on the same square
                self.touch(to)
                answer = self.shows(after, TRIED, sq)
            if answer is not None:
                self.game.make(move, True)
                for one in answer:
                    self.game.make(one, True)
                self.refused.clear()
                me.did()
                me.good += 1
                return True
        self.refused.add(move)
        return False

    # ---- what the model asks for
    def play(self, side=0):
        """Play until the game is over, or until somebody has to look. -> a line for the story"""
        me = self.me
        self.sit()
        if side:
            self.mine = side
        made, waits, began, patience = 0, time.monotonic(), time.monotonic(), 25
        while True:
            me._check()
            if end := self.game.over():
                return self.ending(end)
            if self.game.side != self.mine:
                if self.wait():
                    waits = time.monotonic()
                    continue
                if time.monotonic() - waits > patience:
                    return f"{self.count(made)}It is the turn of {SIDES[self.game.side]}, and nothing has moved for {patience} seconds. Look whether the game is over or something has to be pressed. Else write chess play again"
                continue
            thought = stockfish.think(self.game, STRONG, stop=self.busy, own=THINK, avoid=self.refused)
            me._check()
            if not thought.move:
                return f"{self.count(made)}The board takes no move now. Look why: a message, the end of the game, or the time is over"
            if self.make(thought.move):
                made, waits = made + 1, time.monotonic()
                me.emit("trace", stage="chess", code="move", ms=round((time.monotonic() - began) * 1000))
                began = time.monotonic()
                continue
            if len(self.refused) > 2:
                return f"{self.count(made)}The board did not take my moves. Look why: it is not your turn, a message lies over it, or the game is over"
            self.sit()  # what really stands there?

    def busy(self):
        ear = self.me.ear
        return self.me.real() or ear.talking or bool(ear.words)

    def wait(self):
        """The other side has the move. True once something has happened there."""
        for _ in range(12):
            if self.moved():
                since = time.monotonic()
                while True:
                    self.me._check()
                    cells = self.calm()
                    if self.board.start(cells):
                        self.begin(chess.Game())
                        self.mine = -1 if self.board.turned else 1
                        return True
                    before, signs = self.game.key, self.seen(cells)
                    if self.take_in(signs):
                        return self.game.key != before
                    if time.monotonic() - since > (
                        0.3 if signs.count("?") > 12 else UNSURE
                    ):  # hardly anything there is known: the board is not in this place any more
                        self.sit()  # it stands somewhere else now, or it is another position
                        return True
            self.me._check()
            time.sleep(0.06)
        if time.monotonic() - getattr(self, "beat", 0) > 20:
            self.beat = time.monotonic()
            self.me.progress()  # a sign of life: a long think of the other side is no hanging program
        return False

    @staticmethod
    def count(made):
        return f"{made} move{'s' * (made > 1)} made. " if made else ""

    def ending(self, end):
        won = -self.game.side
        return "The game is over: " + (
            f"checkmate, {SIDES[won]} has won. {'That is the user' if won == self.mine else 'The user has lost'}"
            if end == "checkmate"
            else {"stalemate": "stalemate, a draw", "draw": "a draw"}[end]
        )

    def move(self, text):
        """Make the move that the user says. -> (a line for the story, whether it is done)"""
        self.sit()
        game = self.game
        some = game.meant(text)
        if not some and game.side != self.mine:  # it may have been taken for the other one's turn
            other = chess.Game(
                " ".join([game.fen().split()[0], "w" if game.side < 0 else "b", *game.fen().split()[2:3], "-"])
            )
            if some := other.meant(text):
                game = self.game = other
        if not some:
            piece = next((kind for kind, name in enumerate(chess.NAMES) if name and name in text.lower()), 0) or (
                chess.LETTERS.index(text.strip()[0]) if text.strip()[:1] in "NBRQK" else 0
            )
            ways = [game.short(m) for m in game.legal() if not piece or abs(game.b[m & 63]) == piece]
            return f"“{text}” is not possible now. " + (
                ("Possible is: " + ", ".join(ways[:24])) if ways else "That piece cannot move"
            ), False
        if len({m & 63 for m in some}) > 1 or len(some) > 1:
            return f"“{text}” can mean several moves: " + ", ".join(
                f"{game.words(m)} from {chess.called(m & 63)}" for m in some[:6]
            ) + ". Ask which one, or write it with the square it comes from", False
        words = game.words(some[0])
        if not self.make(some[0]):
            return (
                f"{words}: the board did not take it. Look why: it is not their turn, or something lies over the board",
                False,
            )
        end = self.game.over()
        return f"{words}: made, and seen on the board" + (". " + self.ending(end) if end else ""), True

    def show(self, always=False, side=0):
        """An arrow for the best move of the user, over the board. While the other side has the move it waits for that. `always`: again for each turn, as long as they play.
        `side`: which one is theirs, when they have said it. -> a line for the story"""
        me = self.me
        self.sit()
        if side:
            self.mine = side
        if self.game.side != self.mine and not self.sure and (other := self.other_way()):
            self.game = other  # nobody knows for sure whose turn it is, and they ask for their move
        until = time.monotonic() + LATER
        me.ear.board = self.on_screen()  # they make their moves with the mouse. A click there does not end the task
        try:
            while True:
                me._check()
                if end := self.game.over():
                    self.clear()
                    return self.ending(end)
                if self.game.side == self.mine:
                    thought = stockfish.think(self.game, STRONG, stop=self.busy, own=THINK * 1.3)
                    me._check()
                    words = self.game.words(thought.move)
                    self.arrow(thought.move)
                    me.saying = "Best: " + words
                    me.progress()
                    if not always:
                        return f"An arrow shows the best move for the user, who is {SIDES[self.mine]}: {words}. {self.stand(thought)}. That is all that “chess show” does: write done and name this move"
                else:
                    if not always and time.monotonic() > until:
                        return f"It is still the turn of {SIDES[self.game.side]}, so there is no arrow yet. The user is {SIDES[self.mine]}"
                    me.saying = f"{SIDES[self.game.side]} has the move. Your arrow comes after it"
                    me.progress()
                key, mine = self.game.key, self.mine
                while (
                    self.game.key == key
                    and self.mine == mine
                    and (always or self.game.side == self.mine or time.monotonic() < until)
                ):
                    self.wait()
                    me._check()
                self.clear()
                if side:
                    self.mine = side
        finally:
            me.ear.board = None

    def arrow(self, move):
        start, end = self.at(move & 63), self.at(move >> 6 & 63)
        self.me.draws(
            ARROW,
            dict(
                kind="arrow",
                points=[start, end],
                width=max(4, round(self.board.side / 8 * 0.075)),
                filled=False,
                color=INK,
            ),
        )

    def clear(self):
        if self.me.ink.pop(ARROW, None):
            self.me.emit("ink", do="erase", name=ARROW)

    def stand(self, thought):
        """Who is ahead, in words."""
        side, worth = self.game.side, thought.worth
        if far := thought.mate():
            return f"{SIDES[side if far > 0 else -side]} can force checkmate in {abs(far)}"
        ahead = SIDES[side if worth > 0 else -side]
        return (
            "It is about even"
            if abs(worth) < 60
            else f"{ahead} is a little ahead"
            if abs(worth) < 160
            else f"{ahead} is clearly ahead"
            if abs(worth) < 450
            else f"{ahead} is winning"
        )

    def tell(self):
        """The position and what can be said about it, for a question of the user."""
        self.sit()
        game = self.game
        if end := game.over():
            return f"{self.ending(end)}. Position: {game.fen()}"
        best, avoid = [], []
        for n in range(3):
            thought = stockfish.think(
                game, STRONG if not n else 0.5, stop=self.busy, own=THINK if not n else 0.35, book=False, avoid=avoid
            )
            self.me._check()
            if not thought.move:
                break
            line, copy = [], game.copy()
            for m in thought.line[:4]:
                line.append(copy.short(m))
                copy.make(m, True)
            best.append(f"{game.words(thought.move)} ({' '.join(line)}; {self.stand(thought)})")
            avoid.append(thought.move)
        points = {side: sum(MATERIAL[abs(p)] for p in game.b if p * side > 0) for side in (1, -1)}
        return (
            f"Position: {game.fen()}. The user is {SIDES[self.mine]}, and it is the turn of {SIDES[game.side]}. Pieces in points: White {points[1]}, Black {points[-1]}. "
            f"The best moves now, best first, with what may follow: " + "; ".join(best)
        )


def side_of(text):
    """Which side is theirs, by their own words: 1 White, -1 Black, 0 when they do not say it."""
    text = " ".join(text.lower().split())
    sides, other = (
        {"white": 1, "black": -1},
        r"\b(?:against|versus|vs|opponent\w*|enemy|he|she|they|computer|bot)\b(?:(?!\b(?:i|i'm|my|me)\b)[^.,;!?]){0,25}?\b(white|black)\b",
    )
    if own := re.findall(
        r"\b(?:i|i'm|i’m|my|me|we)\b(?:(?!\b(?:against|versus|opponent\w*)\b)[^.,;!?]){0,25}?\b(white|black)\b", text
    ):
        return sides[own[-1]]
    if theirs := re.findall(other, text):
        return -sides[theirs[-1]]
    said = set(re.findall(r"\b(white|black)\b", text))
    return sides[said.pop()] if len(said) == 1 else 0


def wanted(text):
    """What a line “chess …” asks for: SimpleNamespace(kind, side, always, move). None when it says nothing that is known."""
    words = " ".join(text.split())
    low = words.lower().strip(" .")
    kind, _, rest = low.partition(" ")
    side = -1 if "black" in rest else 1 if "white" in rest else 0
    if kind == "play":
        return SimpleNamespace(kind="play", side=side, always=False, move="")
    if kind in ("show", "best", "hint"):
        return SimpleNamespace(
            kind="show", side=side, always=bool({"always", "again", "each", "every"} & set(rest.split())), move=""
        )
    if kind in ("look", "read", "tell"):
        return SimpleNamespace(kind="look", side=side, always=False, move="")
    if kind == "move" and rest:
        return SimpleNamespace(kind="move", side=0, always=False, move=words.partition(" ")[2].strip(" .:"))
    return None
