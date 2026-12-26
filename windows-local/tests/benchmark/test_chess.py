"""Chess: the rules, moves in words, thinking, and following a game by what is seen. No screen and no model."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ffdrive import chess, chessboard, chesstable, listed, stockfish

MIDDLE = "r1bqk2r/ppp2ppp/2n1pn2/3p4/1b1PP3/2N2N2/PPP2PPP/R1BQKB1R b KQkq -"


def count(game, depth):
    n = 0
    for move in game.moves():
        if game.make(move):
            n += 1 if depth == 1 else count(game, depth - 1)
            game.back()
    return n


def signs(game):
    return "".join(chess.LETTERS[p] for p in game.b)


class Rules(unittest.TestCase):
    def test_as_many_positions_as_everybody_counts(self):
        for fen, *numbers in (
            (chess.START, 20, 400, 8902),
            ("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq -", 48, 2039),
            ("8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - -", 14, 191, 2812),
            ("r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq -", 6, 264, 9467),
            ("rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ -", 44, 1486),
        ):
            game = chess.Game(fen)
            before = game.key, list(game.b), game.mg, game.eg, game.phase, game.pawns
            self.assertEqual([count(game, n + 1) for n in range(len(numbers))], numbers, fen)
            self.assertEqual(
                (game.key, game.b, game.mg, game.eg, game.phase, game.pawns), before, "everything was taken back"
            )

    def test_the_end_of_a_game(self):
        for fen, end in (
            ("rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq -", "checkmate"),
            ("7k/5Q2/6K1/8/8/8/8/8 b - -", "stalemate"),
            ("7k/8/6K1/8/8/8/8/8 b - -", "draw"),
            (chess.START, ""),
        ):
            self.assertEqual(chess.Game(fen).over(), end)

    def test_moves_as_people_say_them(self):
        def meant(fen, text):
            return [chess.called(m & 63) + chess.called(m >> 6 & 63) for m in chess.Game(fen).meant(text)]

        for text, moves in (
            ("Bd6", "b4d6"),
            ("castle", "e8g8"),
            ("O-O", "e8g8"),
            ("dxe4", "d5e4"),
            ("knight takes e4", "f6e4"),
            ("f6-e4", "f6e4"),
            ("bishop takes knight", "b4c3"),
            ("pawn to h5", "h7h5"),
            ("a6", "a7a6"),
            ("knight c6 to e7", "c6e7"),
            ("queen to h4", ""),
            ("Ke4", ""),
        ):
            self.assertEqual(meant(MIDDLE, text), moves.split(), text)
        self.assertEqual(meant("4k3/8/8/8/8/2N3N1/8/4K3 w - -", "knight to e4"), ["c3e4", "g3e4"])
        game = chess.Game(MIDDLE)
        move = game.meant("Bxc3+")[0]
        self.assertEqual((game.short(move), game.words(move)), ("Bxc3+", "bishop takes c3, check"))

    def test_the_known_first_moves_are_allowed(self):
        for line in chess._LINES.splitlines():
            game = chess.Game()
            for word in line.split():
                move = chess.square(word) | chess.square(word[2:]) << 6
                self.assertIn(move, game.legal(), line)
                game.make(move)


class Thinking(unittest.TestCase):
    def test_it_finds_what_wins(self):
        for fen, best in (
            ("6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - -", "Rd8#"),
            ("r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq -", "Qxf7#"),
            ("5rk1/1ppb3p/p1pb4/6q1/3P1p1r/2P1R2P/PP1BQ1P1/5RKN w - -", "Rg3"),
            ("rnbqkb1r/pppp1ppp/8/4P3/6n1/7P/PPPNPPP1/R1BQKBNR b KQkq -", "Ne3"),
            ("7k/p7/1R5K/6r1/6p1/6P1/8/8 w - -", "Rb7"),
        ):
            game = chess.Game(fen)
            before = game.fen()
            self.assertEqual(game.short(chess.think(game, 1.5, book=False).move), best)
            self.assertEqual(game.fen(), before)

    def test_it_can_be_stopped_and_told_what_not_to_do(self):
        game = chess.Game(MIDDLE)
        thought = chess.think(game, 5, stop=lambda: True, book=False)
        self.assertIn(thought.move, game.legal())
        only = game.legal()[0]
        self.assertEqual(chess.think(game, 0.1, avoid=set(game.legal()) - {only}).move, only)
        self.assertEqual(chess.think(chess.Game("7k/5Q2/6K1/8/8/8/8/8 b - -")).move, 0)


class Following(unittest.TestCase):
    def test_the_move_that_was_made(self):
        for fen, text in (
            (MIDDLE, "O-O"),
            (MIDDLE, "dxe4"),
            ("4k3/8/8/3pP3/8/8/8/4K3 w - d6", "exd6"),
            ("8/P6k/8/8/8/8/6pp/K7 w - -", "a8=Q"),
        ):
            game = chess.Game(fen)
            move = game.meant(text)[0]
            after = game.copy()
            after.make(move)
            self.assertEqual(chessboard.follow(game, signs(after)), [move], text)
            self.assertEqual(chessboard.follow(after, signs(after)), [])
            answer = after.legal()[0]
            after.make(answer)
            self.assertEqual(chessboard.follow(game, signs(after), both=True), [move, answer])

    def test_what_no_move_explains(self):
        game = chess.Game()
        self.assertIsNone(chessboard.follow(game, signs(chess.Game(MIDDLE)), both=True))
        self.assertIsNone(chessboard.follow(game, "?" * 64), "that is not the board")
        seen = list(signs(game))
        seen[3] = "?"
        self.assertEqual(chessboard.follow(game, "".join(seen)), [], "the pointer lies over the queen")

    def test_what_the_model_reads(self):
        rows = chess.Game(MIDDLE).rows()
        found = chessboard.rows_in("\n".join(rows) + "\nbottom: white\nturn: black")
        self.assertEqual(found, ("".join(rows), False, -1))
        self.assertIsNone(chessboard.rows_in("I see a chess board."))


FAKE = """
import sys
moves = []
for line in sys.stdin:
    words = line.split()
    if words[0] == "uci": print("uciok")
    elif words[0] == "isready": print("readyok")
    elif words[0] == "position": print("info string", line.strip())
    elif words[0] == "go":
        moves = words[words.index("searchmoves") + 1:]
        if "endless" not in sys.argv: print("info depth 9 score", *sys.argv[1:3], "pv", moves[0]); print("bestmove", sys.argv[3] if len(sys.argv) > 3 else moves[0])
    elif words[0] == "stop": print("bestmove", moves[0])
    sys.stdout.flush()
"""


class Strong(unittest.TestCase):
    """The way to Stockfish, with a stand-in that speaks as it does."""

    def engine(self, *args):
        engine = stockfish.Engine([sys.executable, "-c", FAKE, *args])
        self.addCleanup(engine.close)
        return engine

    def test_the_moves_since_the_beginning_are_told(self):
        game = chess.Game()
        self.assertEqual(
            stockfish.position(game), "position fen rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
        )
        for text in ("e4", "e5", "Nf3"):
            game.make(game.meant(text)[0])
        self.assertTrue(stockfish.position(game).endswith("w KQkq - 0 1 moves e2e4 e7e5 g1f3"))
        self.assertEqual(stockfish.written(chess.Game("8/P6k/8/8/8/8/8/K7 w - -").meant("a8=Q")[0]), "a7a8q")

    def test_its_answer(self):
        game = chess.Game()
        first = self.engine("cp", "35").think(game, 0.1)
        self.assertEqual(
            (first.worth, first.depth, first.move in game.legal(), first.line), (35, 9, True, [first.move])
        )
        self.assertEqual([self.engine("mate", n).think(game, 0.1).mate() for n in ("1", "3", "-2")], [1, 3, -2])
        only = game.legal()[5]
        self.assertEqual(self.engine("cp", "1").think(game, 0.1, avoid=set(game.legal()) - {only}).move, only)

    def test_stop(self):
        self.assertTrue(self.engine("endless").think(chess.Game(), 30, stop=lambda: True).move)

    def test_when_it_fails_our_own_program_thinks(self):
        with self.assertRaises(OSError):
            self.engine("cp", "1", "a1a9").think(chess.Game(), 0.1)
        old = stockfish._engine, stockfish._broken
        self.addCleanup(lambda: (setattr(stockfish, "_engine", old[0]), setattr(stockfish, "_broken", old[1])))
        stockfish._engine, stockfish._broken = self.engine("cp", "1", "a1a9"), False
        self.assertTrue(stockfish.think(chess.Game(), 0.1, own=0.1).move)
        self.assertTrue(stockfish._broken)


def drawn(signs, last=(), more=()):
    """The squares of a board from above, `signs` from a1 to h8: a blot for each piece, another ground for `last`."""
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (640, 640))
    draw = ImageDraw.Draw(image)
    for sq in range(64):
        x, y = sq % 8 * 80, (7 - sq // 8) * 80
        ground = "#739552" if (sq % 8 + sq // 8) % 2 == 0 else "#ebecd0"
        if sq in (*last, *more):
            ground = "#b9ca43" if (sq % 8 + sq // 8) % 2 == 0 else "#f5f682"
        draw.rectangle((x, y, x + 79, y + 79), fill=ground)
        if signs[sq] != ".":
            draw.ellipse((x + 18, y + 14, x + 62, y + 68), fill="#f8f8f8" if signs[sq].isupper() else "#3a3a3a")
    return image


def played(*moves):
    game = chess.Game()
    for text in moves:
        game.make(game.meant(text)[0], True)
    return game


class Turn(unittest.TestCase):
    """26 December 2026: they played White, and the arrows were for Black."""

    def test_the_last_move_that_the_board_shows_tells_whose_turn_it_is(self):
        board = chessboard.Board(0, 0, 640)
        for moves, side in (
            (("e4",), -1),
            (("e4", "d5", "exd5"), -1),
            (("e4", "d5", "exd5", "c6"), 1),
            (("e4", "e5", "Nf3", "Nc6", "Bc4", "Nf6", "O-O"), -1),
        ):
            game = played(*moves)
            move = game.past[-1] if isinstance(game.past[-1], int) else game.past[-1][0]
            self.assertEqual(board.turn(drawn(signs(game), (move & 63, move >> 6 & 63)), signs(game)), side, moves)
        game = played("e4", "d5")
        at = [chess.square(name) for name in ("d7", "d5", "e4", "a2")]
        self.assertEqual(board.turn(drawn(signs(game)), signs(game)), 0, "nothing is marked")
        self.assertEqual(board.turn(drawn(signs(game), at[:2], at[2:]), signs(game)), 0, "too much is marked")
        self.assertEqual(
            board.turn(drawn(signs(game), (at[2], chess.square("a5"))), signs(game)), 0, "no pawn goes like that"
        )
        turned = chessboard.Board(0, 0, 640)
        turned.turned = True
        self.assertEqual(turned.turn(drawn(signs(game)[::-1], [63 - sq for sq in at[:2]]), signs(game)), 1)

    def test_which_side_is_theirs(self):
        for text, side in (
            ("No no I am playing white so you just mark white.", 1),
            ("I am playing white, you are marking black mouse.", 1),
            ("You want to mark only the white moves.", 1),
            ("I'm black, what should I play", -1),
            ("play against black", 1),
            ("my opponent is white", -1),
            ("Next move", 0),
            ("black or white?", 0),
            ("Can you mark me what move should I make?", 0),
            ("he plays black, I have white", 1),
        ):
            self.assertEqual(chesstable.side_of(text), side, text)

    def table(self, game, mine=1, sure=True, coming=()):
        """A table whose board is not looked at. `coming`: the moves that the other side makes while it waits."""
        coming, arrows = list(coming), []
        me = NS(
            _check=lambda: None,
            saying="",
            progress=lambda: None,
            ear=NS(talking=False, words=[]),
            real=lambda: False,
            ink={},
            emit=lambda *_, **k: None,
        )
        one = chesstable.Table(me)
        one.board, one.window, one.game, one.mine, one.sure = (
            chessboard.Board(0, 0, 640),
            (0, 0, 640, 640),
            game,
            mine,
            sure,
        )
        one.sit, one.arrows = lambda: None, arrows
        one.arrow = lambda move: arrows.append((one.game.side, one.game.short(move)))

        def wait():
            if coming:
                one.game.make(one.game.meant(coming.pop(0))[0], True)
                return True
            return False

        one.wait = wait
        return one

    def setUp(self):
        old = stockfish._broken, chesstable.THINK, chesstable.LATER
        stockfish._broken, chesstable.THINK, chesstable.LATER = True, 0.05, 0.2
        self.addCleanup(
            lambda: (
                setattr(stockfish, "_broken", old[0]),
                setattr(chesstable, "THINK", old[1]),
                setattr(chesstable, "LATER", old[2]),
            )
        )

    def test_the_arrow_is_for_their_side(self):
        one = self.table(played("e4", "d5"))
        said = one.show()
        self.assertEqual([side for side, _ in one.arrows], [1])
        self.assertIn("White", said)

    def test_it_waits_for_the_other_side(self):
        one = self.table(played("e4", "d5", "exd5"), coming=["c6"])
        self.assertIn("White", one.show())
        self.assertEqual([side for side, _ in one.arrows], [1])
        one = self.table(played("e4", "d5", "exd5"))
        self.assertIn("turn of Black", one.show())
        self.assertEqual(one.arrows, [], "never an arrow for the other side")

    def test_a_turn_that_was_only_guessed_gives_way(self):
        game = chess.Game(played("e4", "d5", "exd5", "c6").fen().replace(" w ", " b "))
        one = self.table(game, sure=False)
        one.show()
        self.assertEqual([side for side, _ in one.arrows], [1])
        one = self.table(chess.Game(game.fen()), sure=False)
        self.assertTrue(
            one.take_in(signs(played("e4", "d5", "exd5", "c6", "dxc6"))), "the next move shows that the guess was wrong"
        )
        self.assertEqual((one.game.side, one.sure), (-1, True))

    def test_what_they_say_counts(self):
        one = self.table(played("e4", "d5", "exd5"), mine=1)
        one.show(side=-1)
        self.assertEqual(([side for side, _ in one.arrows], one.mine), ([-1], -1))


class Lines(unittest.TestCase):
    def test_what_the_model_can_ask_for(self):
        for line, kind, side, always, move in (
            ("chess play", "play", 0, False, ""),
            ("chess play black", "play", -1, False, ""),
            ("chess show always", "show", 0, True, ""),
            ("chess move Nf3", "move", 0, False, "Nf3"),
            ("chess move pawn takes d5", "move", 0, False, "pawn takes d5"),
            ("chess look", "look", 0, False, ""),
        ):
            order = listed.parse(line, True)[0]
            want = chesstable.wanted(order.text)
            self.assertEqual(
                (order.verb, want.kind, want.side, want.always, want.move), ("chess", kind, side, always, move)
            )
        self.assertIsNone(chesstable.wanted("dance"))


if __name__ == "__main__":
    unittest.main()
