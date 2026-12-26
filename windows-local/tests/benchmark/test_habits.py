"""Muscle memory, and the way of a program through the agent: what is kept, when it runs without a question, what the model is told, and what ends it. An invented window; nothing is pressed.

app/brain/python/python.exe -B tests/benchmark/test_habits.py
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parent)]
from PIL import Image, ImageDraw  # noqa: E402
from ffdrive import eyes, habits, listed, reflex  # noqa: E402
from ffdrive.agent import AGAIN  # noqa: E402
from ffdrive.listed import BUTTON, TEXT  # noqa: E402

SIZE = 1366, 893


def shot(number=0, other=False):
    """The window in small and grey."""
    one = Image.new("L", eyes.SMALL, 20)
    pen = ImageDraw.Draw(one)
    pen.rectangle((60, 40, 100, 60), fill=200)
    pen.rectangle((5, 5, 8, 9), fill=20 + 10 * number)  # a number in the corner
    if other:
        pen.rectangle((10, 20, 150, 90), fill=120)
    return one


class Own(unittest.TestCase):
    """Each test has a memory of its own."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.set = patch.dict(os.environ, {"FFBENCH_HABITS": str(Path(self.folder.name) / "habits.json")})
        self.set.start()

    def tearDown(self):
        self.set.stop()
        self.folder.cleanup()

    def keep(self, place="msedge.exe|moles", words="Play this for me", code="click(1, 2)", size=SIZE, took=2.0):
        return habits.keep(place, words, "hit the moles", code, 0, (0.9, 0.9), size, shot(), took)


class Memory(Own):
    def test_the_same_page_and_the_same_wish(self):
        self.keep()
        for words, place, size, picture, why in (
            ("Play this for me", "msedge.exe|moles", SIZE, shot(), ""),
            ("play it again please", "msedge.exe|moles", SIZE, shot(7), ""),
            ("Can you do that once more?", "msedge.exe|moles", SIZE, shot(), ""),
            ("What does this page say?", "msedge.exe|moles", SIZE, shot(), "words"),
            ("play some music", "msedge.exe|moles", SIZE, shot(), "words"),
            ("play this", "msedge.exe|other", SIZE, shot(), "new"),
            ("play this", "msedge.exe|moles", (800, 600), shot(), "size"),
            ("play this", "msedge.exe|moles", SIZE, shot(other=True), "looks"),
        ):
            found, reason = habits.at_once(place, words, size, picture)
            self.assertEqual((bool(found), reason.split(" ")[0]), (not why, why), words)

    def test_a_sentence_that_was_said_then_counts_too(self):
        self.keep(words="Whack all of them")
        self.assertTrue(habits.at_once("msedge.exe|moles", "whack all of them", SIZE, shot())[0])

    def test_what_fails_does_not_begin_by_itself(self):
        one = self.keep()
        habits.went(one, False)
        self.assertEqual(habits.at_once("msedge.exe|moles", "play this", SIZE, shot()), (None, "failed"))
        self.assertEqual(len(habits.known("msedge.exe|moles")), 1)
        habits.went(one, True)
        self.assertTrue(habits.at_once("msedge.exe|moles", "play this", SIZE, shot())[0])
        habits.went(one, False)
        habits.went(one, False)
        self.assertEqual(habits.known("msedge.exe|moles"), [])

    def test_a_better_one_takes_its_place(self):
        self.keep()
        self.keep(code="click(3, 4)", words="beat this")
        (known,) = habits.known("msedge.exe|moles")
        self.assertEqual(
            (known["code"], known["runs"], known["words"]), ("click(3, 4)", 2, ["beat this", "play this for me"])
        )

    def test_what_took_several_tries_is_told(self):
        habits.remember(
            "msedge.exe|moles", [("click(1, 1)", "it broke off"), ("click(2, 2)", "3 clicks, then it ended")]
        )
        self.assertIn("click(1, 1)\n-> it broke off", habits.tale("msedge.exe|moles"))
        self.assertEqual(habits.known("msedge.exe|moles"), [])
        self.keep()
        self.assertEqual(habits.tale("msedge.exe|moles"), "", "now there is one for all of it")

    def test_no_secrets_and_not_for_ever(self):
        self.assertIsNone(self.keep(code='type("password: hunter2")'))
        for n in range(habits.MOST + 9):
            self.keep(place=f"msedge.exe|{'x' * (n + 1)}")
        self.assertEqual(len(habits.load()), habits.MOST)
        self.assertEqual(habits.clear(), habits.MOST)
        self.assertEqual(habits.load(), [])


ROWS = [
    dict(kind=kind, title=title, rect=rect, selected=False, enabled=True, value="", above="", more=[], id="", help="")
    for kind, title, rect in (
        (TEXT, "Moles", (20, 20, 100, 30)),
        (BUTTON, "Play", (300, 300, 80, 40)),
        (BUTTON, "Buy now", (500, 300, 80, 40)),
    )
]


@unittest.skipUnless(reflex.able(), "what the reflexes need is not there")
class Way(Own):
    """`fast:` through the agent."""

    def eye(self, task="Play this for me", words=(), clicks=0):
        self.told = []
        one = eyes.Eyes(
            lambda ev, **more: self.told.append((ev, more)),
            lambda: False,
            ear=NS(talking=False, speaking=False, words=list(words), heard=0),
            ask=None,
            confirm=None,
            apps=(),
            task=task,
        )
        win = NS(
            hwnd=5,
            cls="Chrome_WidgetWin_1",
            exe="msedge.exe",
            title="Moles",
            rect=(100, 50, 100 + SIZE[0], 50 + SIZE[1]),
            pid=1,
        )
        one.t, one.expect = (
            NS(
                win=win,
                rows=ROWS,
                listing=ROWS,
                view=None,
                orders=[],
                moved=False,
                still=False,
                agreed="",
                sure=True,
                did=[],
                typed=[],
                whole=True,
            ),
            5,
        )
        one.shot, one.turns = shot(), 1
        one._guard_fg = one.before_it = one.clear_way = lambda *_: None
        one.strayed = lambda doing: False
        return one, win

    def run_(self, one, text, play=None):
        """Carries the lines out. `play`: what the program does with its hands, in the place of the screen."""
        hands = NS(clicks=0, keys=0, at=(400, 300), done=[], release=lambda: None)
        hands.click = lambda x, y, button="left", times=1, hold=0: (
            hands.done.append((round(x), round(y))),
            setattr(hands, "clicks", hands.clicks + 1),
        )
        hands.type = lambda text: hands.done.append(text)

        class Glass:
            wide, high = SIZE

            def __init__(self, rect):
                pass

            def close(self):
                pass

            def grab(self, keep=()):
                import numpy as np

                return np.zeros((SIZE[1], SIZE[0], 4), np.uint8)

        with (
            patch.object(reflex, "Screen", Glass),
            patch.object(
                reflex,
                "Fingers",
                lambda win, shown, aside, painted, careful: setattr(hands, "careful", careful) or hands,
            ),
        ):
            one.t.orders = listed.parse(text, True)
            out = [one.one(order) for order in one.t.orders]
        self.hands = hands
        return out

    PROGRAM = "fast: hit them\nclick(10, 20)\nprint('all hit')\nend"

    def test_it_runs_and_tells(self):
        one, _ = self.eye()
        self.assertEqual(self.run_(one, self.PROGRAM), [AGAIN])
        self.assertEqual(self.hands.done, [(10, 20)])
        self.assertRegex(
            one.story[-1], r"^fast hit them: 1 click in 0\.\d seconds, then it ended\. It printed: all hit$"
        )
        self.assertIn(one.sight_of(one.t.win), one.sights, "the next question has a picture")

    def test_a_fault_is_told_with_its_line(self):
        one, _ = self.eye()
        self.run_(one, "fast: hit them\nclick(10, 20)\nx = [][1]\nend")
        self.assertIn('it broke off, line 2, "x = [][1]": list index out of range. Before that 1 click', one.story[-1])
        self.assertEqual(one.trouble, 1)

    def test_what_pays_is_no_matter_for_a_program(self):
        one, _ = self.eye()
        self.run_(one, self.PROGRAM)
        self.assertIn("Buy now", self.hands.careful(540, 320))
        self.assertEqual(self.hands.careful(340, 320), "")
        one, _ = self.eye(task="buy this now")
        self.run_(one, self.PROGRAM)
        self.assertIsNone(self.hands.careful, "the user wants that")

    def test_nothing_is_typed_beside_a_password(self):
        one, _ = self.eye()
        one.t.rows = [*ROWS, dict(ROWS[0], sealed=True, filled=False)]
        self.run_(one, "fast: x\ntype('abc')\nend")
        self.assertEqual(self.hands.done, [])
        self.assertIn("password field", one.story[-1])

    def test_words_of_the_user_end_it(self):
        one, _ = self.eye()
        one.ear.words = ["stop that"]
        with self.assertRaises(eyes.Heard):
            self.run_(one, "fast: x\nwhile True:\n    wait(.01)\nend")
        self.assertIn("because the user said something", one.story[-1])

    def done(self, one):
        one.learn_move(dict(status="done", summary="All hit"))

    def test_it_is_learned_and_runs_by_heart(self):
        one, win = self.eye()
        self.assertFalse(one.by_heart(win, ROWS))
        self.run_(one, self.PROGRAM)
        self.done(one)
        again, win = self.eye("Play it again")
        with patch.object(again, "one", lambda order: self.run_(again, "") or setattr(again, "ran", order)):
            self.assertTrue(again.by_heart(win, ROWS))
        self.assertEqual((again.ran.text, again.ran.look["scale"]), ("click(10, 20)\nprint('all hit')\n", (1.0, 1.0)))
        asked, win = self.eye("What is this?")
        self.assertFalse(asked.by_heart(win, ROWS))
        self.assertEqual(len(asked.moves_known(win)), 1, "the model is told of it")

    def test_the_click_before_belongs_to_it(self):
        one, win = self.eye()
        one.by_heart(win, ROWS)
        one.on_click = lambda order: (one.did(), setattr(one, "mine", (440, 370)))[1]
        self.run_(one, "click Play #2\n" + self.PROGRAM)
        self.done(one)
        self.assertTrue(
            habits.known(one.sight_of(win))[0]["code"].startswith(
                "click(340, 320)\nchange(seconds=2)\nstill(seconds=2)\nclick(10, 20)"
            )
        )

    def test_what_is_not_all_of_it_is_not_learned(self):
        one, win = self.eye()  # something else had to be done after it
        one.by_heart(win, ROWS)
        self.run_(one, self.PROGRAM)
        one.did()
        self.done(one)
        self.assertEqual(habits.load(), [])
        one, win = self.eye()  # something else than clicks came before
        one.by_heart(win, ROWS)
        one.on_press = lambda order: one.did()
        self.run_(one, "press f5\n" + self.PROGRAM)
        self.done(one)
        self.assertEqual(habits.load(), [])
        one, win = self.eye()  # it did not work out
        one.by_heart(win, ROWS)
        self.run_(one, self.PROGRAM)
        one.learn_move(dict(status="failed", summary=""))
        self.assertEqual(habits.load(), [])

    def test_two_programs_become_advice(self):
        one, win = self.eye()
        one.by_heart(win, ROWS)
        self.run_(one, "fast: a\nclick(1, 1)\nx = [][0]\nend\n" + self.PROGRAM)
        self.done(one)
        self.assertIn("click(1, 1)", habits.tale(one.sight_of(win)))
        self.assertEqual(habits.known(one.sight_of(win)), [])

    def test_again_by_number(self):
        one, win = self.eye()
        one.by_heart(win, ROWS)
        self.run_(one, self.PROGRAM)
        self.done(one)
        other, _ = self.eye("hit all of the moles, quick")
        self.run_(other, "fast again 1")
        self.assertEqual(self.hands.done, [(10, 20)])
        self.assertIn("ran again from memory", other.story[-1])
        self.run_(other, "fast again 3")
        self.assertIn("no such program", other.story[-1])


@unittest.skipUnless(reflex.able(), "what the reflexes need is not there")
class Loading(unittest.TestCase):
    def test_nothing_stands_still_while_the_task_waits_for_the_desk(self):
        """numpy looks at the standard input while it is loaded. With a thread that waits there for the next line it once hung until that line came, or for ever."""
        import subprocess

        code = (
            f"import sys, threading, time; sys.path.insert(0, r'{Path(__file__).resolve().parents[2]}'); from ffdrive import host, reading; host.own_line(); got = []; "
            "threading.Thread(target=lambda: got.append(sys.stdin.readline()), daemon=True).start(); time.sleep(.3); reading.load(); sys.__stdout__.write('loaded\\n'); sys.__stdout__.flush(); "
            "[time.sleep(.05) for _ in range(100) if not got]; sys.__stdout__.write(got[0]); sys.__stdout__.flush()"
        )
        process = subprocess.Popen(
            [sys.executable, "-I", "-B", "-c", code],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            creationflags=0x08000000,
        )
        watch = __import__("threading").Timer(25, process.kill)
        watch.start()
        try:
            self.assertEqual(process.stdout.readline(), "loaded\n")
            process.stdin.write("a line of the desk\n")
            process.stdin.flush()
            self.assertEqual(process.stdout.readline(), "a line of the desk\n")
        finally:
            watch.cancel()
            process.kill()
            process.communicate()


class Lines(unittest.TestCase):
    def test_the_answer(self):
        now, fast, done = listed.parse(
            "now: Moles\nfast 60: hit them\nwhile True:\n    if done:\n        break\n\n    x = 1\nend\ndone: All hit",
            True,
        )
        self.assertEqual(
            (fast.verb, fast.name, fast.text, fast.look),
            (
                "fast",
                "hit them",
                "while True:\n    if done:\n        break\n\n    x = 1\n",
                dict(closed=True, seconds=60),
            ),
        )
        self.assertEqual(done.text, "All hit")
        self.assertEqual(
            [one.look["closed"] for one in listed.parse("fast: a\nclick(1, 1)", True)],
            [False],
            "it is still being written",
        )
        self.assertEqual(
            [one.verb for one in listed.parse("fast: a\nclick(1, 1)\ndone: yes", True)],
            ["fast", "done"],
            "the end was forgotten",
        )
        self.assertEqual(listed.parse("fast again 2", True)[0].look["again"], 2)
        self.assertNotIn(
            "fast", [one.verb for one in listed.parse("fast: a\nclick(1, 1)\nend")], "only the model that sees"
        )

    def test_the_guide(self):
        for guide in (listed.SEE, listed.TALK):
            self.assertNotIn("Fast programs", guide)
            with_it = listed.quick(guide)
            self.assertEqual((with_it.count("\nfast: WHAT = "), with_it.count("\nFast programs\n")), (1, 1))
            for name in "color spots read texts find until change flashes still wait click double right move drag press hold down up type scroll print stop now".split():
                self.assertIn(
                    name + "(",
                    with_it.partition("\nFast programs\n")[2].replace("double, right, move, ", "double( right( move( "),
                    name,
                )


if __name__ == "__main__":
    unittest.main()
