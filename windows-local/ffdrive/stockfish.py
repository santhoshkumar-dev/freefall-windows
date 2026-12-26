"""Stockfish as the thinker at the chess board, when it is there: the strongest chess program that is open (GPL 3, stockfishchess.org).

It runs as a program of its own beside Freefall and is asked by the usual protocol (UCI). It gets positions and nothing else, and has no use for the
internet. Without it, or when it fails, chess.py thinks by itself. tools/get_stockfish.py fetches it.
"""

from __future__ import annotations

import atexit
import os
import queue
import subprocess
import threading
import time
from pathlib import Path

from . import chess

FOLDER = Path(__file__).resolve().parents[1] / "stockfish"
SIGNS = " nbrq"  # what a pawn becomes, by the number of the piece less one
_engine = None
_broken = False


def find():
    """The program, or None."""
    return next((one for one in sorted(FOLDER.glob("**/*.exe")) if one.name.lower().startswith("stockfish")), None)


def written(move):
    """A move as the protocol has it: e2e4, e7e8q."""
    new = move >> 12
    return chess.called(move & 63) + chess.called(move >> 6 & 63) + (SIGNS[new - 1] if new else "")


def position(game):
    """From where it began, with every move since: a position that comes again is a draw, and only who knows the moves can see that."""
    start, moves = game.copy(), [one[0] for one in game.past]
    if not all(moves):
        return f"position fen {game.fen()} {game.still} 1"
    for _ in moves:
        start.back()
    return f"position fen {start.fen()} {start.still} 1" + (" moves " + " ".join(map(written, moves)) if moves else "")


class Engine:
    def __init__(self, command=None):
        command = command or [str(find())]
        self.p = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=0x08000000 | 0x00004000,
        )  # no window, and behind everything that the user does
        try:
            from ffdesk.service_group import ServiceGroup

            self.group = ServiceGroup(self.p)  # Windows ends it with this process
        except (OSError, ImportError):
            self.group = None
        self.lines = queue.SimpleQueue()
        threading.Thread(target=self._read, daemon=True).start()
        self.tell("uci")
        self.until("uciok", 10)
        self.tell(f"setoption name Threads value {max(1, (os.cpu_count() or 2) // 2)}")
        self.tell("setoption name Hash value 256")
        self.tell("isready")
        self.until("readyok", 10)

    def _read(self):
        for line in self.p.stdout:
            self.lines.put(line.strip())
        self.lines.put(None)

    def tell(self, line):
        self.p.stdin.write(line + "\n")
        self.p.stdin.flush()

    def until(self, word, seconds, each=lambda line: None):
        end = time.monotonic() + seconds
        while True:
            try:
                line = self.lines.get(timeout=max(0.01, end - time.monotonic()))
            except queue.Empty:
                raise OSError("Stockfish does not answer") from None
            if line is None:
                raise OSError("Stockfish has ended")
            each(line)
            if line.split(" ", 1)[0] == word:
                return line

    def think(self, game, seconds, stop=lambda: False, avoid=()):
        legal = {written(m): m for m in game.legal() if m not in avoid}
        if not legal:
            return chess.Thought()
        found = dict(worth=0, line=[], depth=0)

        def hear(line):
            words = line.split()
            if (
                words[:1] != ["info"]
                or "score" not in words
                or "pv" not in words
                or "lowerbound" in words
                or "upperbound" in words
            ):
                return
            kind, value = words[words.index("score") + 1], int(words[words.index("score") + 2])
            worth = value if kind == "cp" else chess.MATE - (2 * value - 1) if value > 0 else -chess.MATE - 2 * value
            found.update(worth=worth, depth=int(words[words.index("depth") + 1]), line=words[words.index("pv") + 1 :])

        self.tell(position(game))
        self.tell(f"go movetime {round(seconds * 1000)} searchmoves {' '.join(legal)}")
        done = threading.Event()

        def watch():
            while not done.wait(0.03):
                if stop():
                    return self.tell("stop")

        threading.Thread(target=watch, daemon=True).start()
        try:
            best = self.until("bestmove", seconds + 10, hear).split()[1]
        finally:
            done.set()
        if best not in legal:
            raise OSError("Stockfish wrote a move that is not possible")
        line, copy = [], game.copy()
        for word in [best, *(found["line"][1:6] if found["line"][:1] == [best] else [])]:
            move = {written(m): m for m in copy.legal()}.get(word)
            if move is None:
                break
            line.append(move)
            copy.make(move, True)
        return chess.Thought(legal[best], found["worth"], line, found["depth"])

    def close(self):
        try:
            self.p.kill()
            self.p.wait(3)
            self.p.stdin.close()
        except (OSError, subprocess.TimeoutExpired):
            pass
        if self.group:
            self.group.close()


def think(game, seconds=1.5, stop=lambda: False, own=0.8, **more):
    """The best move: by Stockfish in `seconds`, else by our own program in `own`."""
    global _engine, _broken
    if not _broken and (_engine or find()):
        try:
            if not _engine:
                _engine = Engine()
                atexit.register(_engine.close)
            return _engine.think(game, seconds, stop, more.get("avoid", ()))
        except (OSError, ValueError, IndexError):
            _broken = True
            if _engine:
                _engine.close()
                _engine = None
    return chess.think(game, own, stop=stop, **more)
