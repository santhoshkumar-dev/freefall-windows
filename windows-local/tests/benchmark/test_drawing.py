"""Drawing: marks that fit to what is in the list, a frame and its label, and the pen for paint programs. Nothing is shown and nothing is pressed.

app/brain/python/python.exe -B tests/benchmark/test_drawing.py
"""

import math
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parent)]
from ffdrive import eyes, listed, reflex, strokes
from ffdrive.listed import BUTTON, ROW
from test_checks import Pretend, World, row, run
from test_reflex import Stage

SETTINGS = [
    row(ROW, "Personalization"),
    row(BUTTON, "Background", rect=(330, 400, 640, 60)),
    row(BUTTON, "Colors", rect=(330, 470, 640, 60)),
    row(BUTTON, "Back", rect=(10, 10, 40, 40)),
]


def draw(*answers, task="mark it", rows=SETTINGS, view=(b"\xff\xd8", 1.0)):
    """What is drawn after these answers of the model: {name: how}, and all questions."""
    world, seen = World(rows), {}

    def ink(one, name, spec):
        spec["name"] = name
        one.ink[name] = seen[name] = spec
        one.good += 1

    with (
        patch.multiple(
            Pretend,
            draws=ink,
            contrast=lambda *a: "white",
            ground=lambda one, win: (0, 0, 1000, 800),
            picture=lambda one, win, rows: setattr(one, "size", (1000, 800)) or view,
        ),
        patch.object(eyes, "TELLS", 0),
    ):
        result, asked = run(world, task, *answers)
    return seen, result, asked


class Marks(unittest.TestCase):
    """26 December 2026, in the settings of Windows: the user asked four times for a box and never saw one."""

    def test_a_frame_and_its_words_with_the_same_name(self):
        seen, result, asked = draw("draw box1 box: #2\nwrite box1 at #2: Click here\ndone: Marked the Background row.")
        self.assertEqual((result["status"], len(asked)), ("done", 1), "to draw is to do something")
        self.assertEqual({name: one["kind"] for name, one in seen.items()}, {"box1": "box", "box1-words": "text"})
        frame, words = seen["box1"], seen["box1-words"]
        self.assertEqual((frame["x"], frame["y"]), (650, 430), "exactly around the control")
        self.assertTrue(640 < frame["w"] < 670 and 60 < frame["h"] < 80)
        self.assertTrue(abs(words["y"] - 430) > 30 or words["x"] > 990, "the words do not lie on what is marked")

    def test_an_arrow_and_its_words(self):
        seen, *_ = draw("draw mark arrow: #4\nwrite mark at #4: back\ndone: Marked.")
        tail, tip = seen["mark"]["points"]
        self.assertLess(math.dist(tip, (30, 30)), 40, "at its edge")
        self.assertGreater(math.dist(tail, tip), 60)
        self.assertLess(
            math.dist((seen["mark-words"]["x"], seen["mark-words"]["y"]), tail),
            110,
            "at the end of the arrow, and not on it",
        )

    def test_a_ring_around_something_long_is_an_oval(self):
        seen, *_ = draw("draw ring circle: #2\ndone: ok")
        xs, ys = zip(*seen["ring"]["points"])
        self.assertTrue(min(xs) < 330 and max(xs) > 970 and min(ys) < 400 and max(ys) > 460)
        self.assertEqual(draw("draw ring circle: #4\ndone: ok")[0]["ring"]["kind"], "circle")

    def test_the_words_can_be_changed_later(self):
        seen, *_ = draw("draw box1 box: #2\nwrite box1 at #2: here", "write box1: there\ndone: ok")
        self.assertEqual((seen["box1-words"]["text"], seen["box1"]["kind"]), ("there", "box"))

    def test_places_without_a_picture_are_not_drawn(self):
        world = World(SETTINGS)
        with (
            patch.multiple(Pretend, contrast=lambda *a: "white", ground=lambda one, win: (0, 0, 1000, 800)),
            patch.object(Pretend, "must_see", lambda *a: False),
        ):
            result, asked = run(world, "highlight it", "draw box1 box: 300,300 to 900,400\ndone: Marked.", "stuck: x")
        self.assertIn("you had no picture", asked[1])

    def test_a_number_that_is_not_there(self):
        seen, _, asked = draw("draw box1 box: #44\ndone: Marked.")
        self.assertEqual(seen, {})
        self.assertIn("there is no #44", asked[1])


class Pen(unittest.TestCase):
    def test_every_letter_stays_on_its_line(self):
        for one, (wide, lines) in strokes.LETTERS.items():
            self.assertTrue(lines and all(len(line) > 1 for line in lines), one)
            for x, y in (at for line in lines for at in line):
                self.assertTrue(-0.7 <= x <= wide + 0.7 and -0.6 <= y <= 11.5, (one, x, y))
        self.assertTrue(set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.,:!?-+=/()") <= set(strokes.LETTERS))

    def test_words_are_in_the_middle(self):
        for text in ("XII", "Hello", "3", "two\nlines"):
            xs, ys = zip(*(at for line in strokes.letters(500, 300, text, 40) for at in line))
            self.assertAlmostEqual((min(xs) + max(xs)) / 2, 500, delta=4, msg=text)
            self.assertAlmostEqual((min(ys) + max(ys)) / 2, 300, delta=14, msg=text)
        with self.assertRaises(ValueError) as caught:
            strokes.letters(0, 0, "வணக்கம்")
        self.assertIn("text tool", str(caught.exception))

    def test_a_program_that_draws(self):
        stage = Stage(lambda t: __import__("numpy").full((800, 1000, 4), 255, "uint8"))
        code = "x, y, r = 500, 400, 100\ndraw_circle(x, y, r)\nfor n in range(1, 13):\n    a = math.radians(30 * n - 90)\n    draw_text(x + 80 * math.cos(a), y + 80 * math.sin(a), str(n), 14)\ndraw_line(x, y, x, y - 50)\ndraw_box(10, 10, 60, 40)\ndraw_arc(300, 300, 50, 0, 90)\ndraw_path([(1, 1), (9, 9), (20, 4)])"
        done = reflex.play(code, stage, stage, (0, 0, 1000, 800), 1.0, 9)
        self.assertEqual((done.fault, done.why), ("", ""))
        lines = [one[1] for one in stage.did if one[0] == "drag"]
        ring = lines[0]
        self.assertTrue(all(abs(math.dist(at, (500, 400)) - 100) < 2 for at in ring) and len(ring) > 30)
        self.assertEqual(lines[-3][0], lines[-3][4], "a box is closed")
        self.assertEqual(lines[-1], [(1, 1), (9, 9), (20, 4)])

    def test_what_the_model_is_told(self):
        guide = listed.quick(listed.TALK)
        for name in ("draw_circle", "draw_line", "draw_text", "draw_box", "draw_arc", "draw_path"):
            self.assertIn(name, guide)
            self.assertTrue(callable(getattr(reflex.Reflex, name)))


class Lines(unittest.TestCase):
    def test_what_an_answer_says(self):
        for line, want in (
            ("draw box1 box: #34", ("draw", 34)),
            ("draw box1 box around #34", ("draw", 34)),
            ("draw a circle: Background #34", ("draw", 34)),
            ("write box1 at #34: here", ("write", 34)),
            ("write Search #12: hello", ("type", 12)),
            ("draw m box: 1,2 to 30,40", ("draw", 0)),
            ("scroll to the top", ("scroll", 0)),
            ("scroll Chats #12 to the bottom", ("scroll", 12)),
            ("close other tabs", ("others", 0)),
            ("close tab", ("tab", 0)),
        ):
            (one,) = listed.parse(line, True)
            self.assertEqual((one.verb, one.n), want, line)
        self.assertEqual(
            [(one.text, one.look) for one in listed.parse("scroll at 200,400 to the top\nscroll down 20", True)],
            [("up", dict(all=True)), ("down", dict(notches=20))],
        )


if __name__ == "__main__":
    unittest.main()
