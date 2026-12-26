"""The small programs that the model writes: what they may do, what they see, and how they end. Everything here is invented, and nothing on the screen is touched.

app/brain/python/python.exe -B tests/benchmark/test_reflex.py
"""

import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ffdrive.program import Halt, Program, Wrong  # noqa: E402


def run(code, seconds=2.0, **given):
    said, end = [], time.monotonic() + seconds

    def alive():
        if time.monotonic() > end:
            raise Halt("its time is up")

    Program(code, dict(print=lambda *a: said.append(" ".join(map(str, a))), **given)).run(alive)
    return said


class Playground(unittest.TestCase):
    """A program can think and use what it is given, and there is no way out of it."""

    def test_it_thinks(self):
        self.assertEqual(
            run(
                "def twice(n):\n    return 2 * n\nseen = set()\nfor k in range(4):\n    seen.add(twice(k))\nprint(sorted(seen), sum(n for n in seen if n > 2), f'{3.14159:.2f}')"
            ),
            ["[0, 2, 4, 6] 10 3.14"],
        )

    def test_what_is_there_may_be_imported(self):
        self.assertEqual(
            run(
                "import time, math\nfrom random import randint\nfrom collections import deque\nimport heapq as hq\nq = deque([1, 2])\nq.appendleft(0)\nh = [3, 1]\nhq.heapify(h)\nprint(math.sqrt(16), randint(5, 5), list(q), hq.heappop(h))"
            ),
            ["4.0 5 [0, 1, 2] 1"],
        )

    def test_no_way_out(self):
        for code in (
            "import os",
            "import subprocess as s",
            "from os import system",
            "open('x')\n",
            "eval('1')",
            "exec('1')",
            "__import__('os')",
            "print.__globals__",
            "().__class__",
            "''.__class__.__mro__",
            "x = [].__len__",
            "(lambda: 0).__code__",
            "'{0.__class__}'.format(1)",
            "'{}'.format_map({})",
            "getattr(1, 'real')",
            "vars()",
            "globals()",
            "type(1)",
            "class A:\n    pass",
            "@print\ndef f():\n    pass",
            "async def f():\n    pass",
            "with print:\n    pass",
            "import numpy",
            "_tick = 1",
            "def f(_tick):\n    pass",
            "__builtins__",
            "x = (n for n in [1])\nx.gi_frame",
            "f = 1\nf.f_globals",
            "try:\n    1/0\nexcept Exception as e:\n    e.__traceback__",
            "import math as _m",
            "from math import *",
            "global __builtins__",
            "print(**{'__a': 1})\n__x",
        ):
            with self.subTest(code=code), self.assertRaises(Wrong):
                run(code)

    def test_every_loop_can_be_ended(self):
        for code in (
            "while True:\n    pass",
            "while 1:\n    try:\n        1/0\n    except:\n        pass",
            "x = [n for n in range(4000000) for m in range(4000000)]",
            "f = lambda n: n if n < 2 else f(n-1) + f(n-2)\nf(60)",
            "def f(n):\n    return n if n < 2 else f(n-1) + f(n-2)\nf(60)",
            "import itertools\nfor n in itertools.count():\n    pass\nwhile True:\n    n = 1",
        ):
            with self.subTest(code=code):
                began = time.monotonic()
                with self.assertRaises(Halt):
                    run(code, 0.15)
                self.assertLess(time.monotonic() - began, 1.5)

    def test_nothing_huge(self):
        for code in (
            "10 ** 10 ** 10",
            "[0] * 10 ** 10",
            "'a' * 10 ** 10",
            "1 << 10 ** 10",
            "list(range(10 ** 12))",
            "x = 2\nx **= 5",
        ):
            with self.subTest(code=code), self.assertRaises(Wrong):
                run(code)

    def test_a_fault_says_where(self):
        for code, words in (
            ("x = 1\ny = [][3]", 'line 2, "y = [][3]": list index out of range'),
            ("a = 1\nb = nothing_here", "line 2"),
            ("def f():\n    return 1 / 0\nf()", "line 2"),
            ("x = (", "line 1"),
            ("d = {}\nd['red']", "'red' is not in it"),
            ("", "nothing to do"),
            ("import time", "nothing to do"),
        ):
            with self.subTest(code=code), self.assertRaises(Wrong) as caught:
                run(code)
            self.assertIn(words, str(caught.exception))

    def test_a_variable_may_be_called_like_a_sense(self):
        spots = lambda box, color="": [box, color]  # noqa: E731
        self.assertEqual(
            run("spots = spots(1)\nfor n in range(2):\n    spots = spots(2, color='red')\nprint(spots)", spots=spots),
            ["[2, 'red']"],
        )
        self.assertEqual(
            run(
                "def pick(color, n=1):\n    return color + str(n)\nprint(pick(color='red', n=2), color(1))",
                color=lambda n: f"c{n}",
            ),
            ["red2 c1"],
        )
        self.assertEqual(run("def spots(n):\n    return n + 1\nprint(spots(1))", spots=spots), ["2"])

    def test_marks_and_edges_do_not_matter(self):
        self.assertEqual(run("```python\n    x = 1\n    if x:\n        print('yes')\n```\n"), ["yes"])


def able():
    from ffdrive import reflex

    return reflex.able()


class Stage:
    """A screen that is only drawn here. `show(t, clicks)` gives the picture at that time; a new one comes every few milliseconds."""

    def __init__(self, show, wide=600, high=400, step=0.004):
        self.show, self.wide, self.high, self.step, self.began, self.did = (
            show,
            wide,
            high,
            step,
            time.perf_counter(),
            [],
        )

    def t(self):
        return time.perf_counter() - self.began

    def grab(self, keep=()):
        import cv2

        time.sleep(self.step)
        return cv2.cvtColor(self.show(self.t(), self.did), cv2.COLOR_BGR2BGRA)

    # the hands of the program do nothing but this
    clicks = keys = 0

    def click(self, x, y, button="left", times=1, hold=0.0):
        self.did.append(("click", round(x), round(y), self.t()))

    def drag(self, way, seconds):
        self.did.append(("drag", [tuple(map(round, one)) for one in way], self.t()))

    def type(self, text):
        self.did.append(("type", text, self.t()))

    def press(self, name):
        self.did.append(("press", name, self.t()))

    def key(self, name, down):
        self.did.append(("down" if down else "up", name, self.t()))

    def move(self, x, y):
        self.did.append(("move", round(x), round(y), self.t()))

    def release(self):
        pass


BLUE, WHITE, GREEN, RED, DEEP = (
    (209, 135, 43),
    (255, 255, 255),
    (106, 219, 75),
    (54, 38, 206),
    (193, 115, 37),
)  # blue, green, red as OpenCV has them


def paper(colour=BLUE, wide=600, high=400):
    import numpy as np

    return np.full((high, wide, 3), colour, np.uint8)


def write(px, text, x, y, size=1.0, colour=WHITE):
    import cv2

    cv2.putText(px, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, size, colour, 2, cv2.LINE_AA)


TILES = [(150 + 110 * (n % 3), 50 + 110 * (n // 3)) for n in range(9)]  # their left top corners, 100 dots wide


def tiles(lit=(), colour=WHITE, label=""):
    import cv2

    px = paper()
    for n, (x, y) in enumerate(TILES):
        cv2.rectangle(px, (x, y), (x + 99, y + 99), colour if n in lit else DEEP, -1)
    if label:
        write(px, label, 20, 30, 0.7)
    return px


@unittest.skipUnless(able(), "numpy, OpenCV, ONNX Runtime or the networks for reading are not there")
class Senses(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from ffdrive import reflex

        reflex.warm()  # as the app does it while nobody waits

    def play(self, code, show, seconds=6, scale=1.0, **size):
        from ffdrive import reflex

        stage = Stage(show, **size)
        result = reflex.play(code, stage, stage, scale=scale, seconds=seconds)
        result.did = stage.did
        self.assertEqual(result.fault, "")
        return result

    def test_colours_have_their_names(self):
        from ffdrive.reflex import Color

        for rgb, right, wrong in (
            ((75, 219, 106), "green", "blue"),
            ((206, 38, 54), "red", "orange"),
            ((43, 135, 209), "blue", "cyan"),
            ((255, 209, 84), "yellow", "green"),
            ((255, 255, 255), "white", "gray"),
            ((20, 20, 24), "black", "blue"),
            ((128, 128, 130), "grey", "white"),
            ((255, 140, 0), "orange", "red"),
            ((139, 69, 19), "brown", "green"),
            ((128, 0, 128), "purple", "blue"),
            ((255, 105, 180), "pink", "white"),
            ((0, 0, 100), "dark blue", "light blue"),
            ((43, 135, 209), "#2b87d1", "#ff0000"),
            ((0, 200, 210), "turquoise", "red"),
        ):
            self.assertTrue(Color(rgb) == right, (rgb, right))
            self.assertTrue(Color(rgb) != wrong, (rgb, wrong))
        self.assertTrue(
            "green" == Color((75, 219, 106))
            and Color((75, 219, 106)) in ("red", "green")
            and Color((1, 2, 3)) == (4, 5, 6)
        )

    def test_it_reacts_at_once(self):
        r = self.play(
            "until(lambda: color(300, 200) == 'green', 5)\nclick(300, 200)",
            lambda t, did: paper(GREEN if t > 0.3 else RED),
        )
        self.assertEqual(r.did[0][:3], ("click", 300, 200))
        self.assertLess(r.did[0][3] - 0.3, 0.05)

    def test_a_question_again_and_again_gets_new_pictures(self):
        r = self.play(
            "while color(300, 200) != 'green':\n    pass\nclick(300, 200)\nprint(now())",
            lambda t, did: paper(GREEN if t > 0.2 else RED),
        )
        self.assertLess(r.did[0][3], 0.28)

    def test_things_stand_out(self):
        def show(t, did):
            import cv2

            px = paper()
            cv2.circle(px, (100, 90), 40, WHITE, 3)
            cv2.circle(px, (100, 90), 20, WHITE, 3)
            cv2.rectangle(px, (300, 60), (380, 120), RED, -1)
            cv2.circle(px, (500, 300), 25, GREEN, -1)
            return px

        r = self.play(
            "for s in spots():\n    print(s.x, s.y, s.w, s.color.name)\nprint(len(spots(None, 'red')), spots(color='green')[0].middle, len(spots((250, 0, 600, 200))), len(spots((0, 200, 300, 400))))",
            show,
        )
        self.assertEqual(
            [
                [abs(int(a) - b) <= 3 for a, b in zip(line.split()[:3], want)]
                for line, want in zip(r.said, ((100, 90, 83), (340, 90, 81), (500, 300, 51)))
            ],
            [[True] * 3] * 3,
        )
        self.assertEqual([line.split()[3] for line in r.said[:3]], ["white", "red", "green"])
        self.assertEqual(r.said[3], "1 (500, 300) 1 0")

    def test_places_are_those_of_the_picture(self):
        def show(t, did):
            import cv2

            px = paper()
            cv2.rectangle(px, (300, 200), (339, 239), WHITE, -1)
            return px

        r = self.play(
            "s = spots()[0]\nclick(s)\nprint(s.x, s.y, color(160, 110) == 'white', color(100, 110) == 'white')\ndrag(s, (50, 50))\nclick([(10, 10), s])",
            show,
            scale=0.5,
        )
        self.assertEqual(
            (r.said, [one[:3] for one in r.did if one[0] == "click"], r.did[1][1]),
            (
                ["160 110 True False"],
                [("click", 320, 220), ("click", 20, 20), ("click", 320, 220)],
                [(320, 220), (100, 100)],
            ),
        )

    def test_it_reads_what_is_in_them(self):
        def show(t, did):
            import cv2

            px = paper()
            for n, (x, y) in enumerate(((40, 40), (200, 60), (420, 50), (60, 250), (300, 240), (480, 260))):
                cv2.rectangle(px, (x, y), (x + 79, y + 79), (234, 177, 107), 2)
                write(px, str((7, 3, 10, 1, 8, 42)[n]), x + (12 if n in (2, 5) else 26), y + 52, 1.3)
            return px

        r = self.play(
            "for s in sorted(spots(), key=lambda s: int(s.text)):\n    click(s)\nprint([s.text for s in spots()])", show
        )
        self.assertEqual(r.said, ["['7', '3', '10', '1', '8', '42']"])
        self.assertEqual(
            [
                [abs(a - b) < 4 for a, b in zip(one[1:3], want)]
                for one, want in zip(r.did, ((100, 290), (240, 100), (80, 80), (340, 280), (460, 90), (520, 300)))
            ],
            [[True] * 2] * 6,
        )

    def test_it_reads_a_field_and_finds_a_button(self):
        def show(t, did):
            import cv2

            px = paper()
            write(px, "Lives 3", 30, 40, 0.8)
            write(px, "humorous", 170, 160, 2)
            for x, name in ((180, "SEEN"), (330, "NEW")):
                cv2.rectangle(px, (x, 250), (x + 110, 295), (84, 209, 255), -1)
                write(px, name, x + 18, 281, 0.8, (30, 30, 30))
            return px

        r = self.play(
            "print(read(100, 90, 560, 190))\nb = find('new')\nprint(b.x, b.y, find('seen').x, find('Submit'))\nprint(read((0, 0, 300, 60)))",
            show,
        )
        self.assertEqual((r.said[0], r.said[2]), ("humorous", "Lives 3"))
        x, y, other, nothing = r.said[1].split()
        self.assertTrue(
            abs(int(x) - 385) < 25 and abs(int(y) - 272) < 12 and abs(int(other) - 235) < 25 and nothing == "None",
            r.said[1],
        )

    def test_only_what_is_new_is_read_again(self):
        """A word changes, the rest of the page stays. The second look costs a fraction of the first one, and sees the same as a fresh one would."""
        words = ["anchor", "basket", "candle", "dragon", "engine", "feather"]

        def show(t, did):
            import cv2

            px = paper()
            n = min(5, len(did))
            write(px, f"Score {n}", 30, 40, 0.8)
            write(px, words[n], 170, 160, 2)
            if n == 4:
                write(px, "one more line", 40, 360, 0.8)
            for x, name in ((180, "SEEN"), (330, "NEW")):
                cv2.rectangle(px, (x, 250), (x + 110, 295), (84, 209, 255), -1)
                write(px, name, x + 18, 281, 0.8, (30, 30, 30))
            return px

        r = self.play(
            "for n in range(6):\n    t = now()\n    a = [s.text for s in texts()]\n    print(round(1000 * (now() - t)), a, find('New').x > 300)\n    click(1, 1)\n    wait(.01)",
            show,
        )
        self.assertEqual(
            [line.split(" ", 1)[1] for line in r.said],
            [
                f"{[f'Score {n}', word, 'SEEN', 'NEW', *(['one more line'] if n == 4 else [])]} True"
                for n, word in enumerate(words)
            ],
        )
        took = [int(line.split()[0]) for line in r.said]
        self.assertLess(sum(took[1:]) / 5, 0.75 * took[0], took)

    def test_a_single_sign(self):
        def show(t, did):
            px = paper()
            write(px, "8", 280, 220, 2)
            return px

        self.assertEqual(self.play("print(read(200, 100, 400, 300))", show).said, ["8"])

    def test_it_waits_for_something_new(self):
        def show(t, did):
            import cv2

            px = paper()
            n = sum(one[0] == "click" and t > one[3] + 0.03 for one in did)  # the page needs a moment after each click
            cv2.circle(px, ((80, 300, 520, 150, 400)[n % 5], (100, 300, 80, 330, 200)[n % 5]), 30, WHITE, -1)
            return px

        r = self.play(
            "for n in range(5):\n    t = until(lambda: spots(), 2)\n    click(t[0])\n    change(seconds=1)\nprint(change(seconds=.1))",
            show,
        )
        self.assertEqual(
            [
                [abs(a - b) < 3 for a, b in zip(one[1:3], want)]
                for one, want in zip(r.did, ((80, 100), (300, 300), (520, 80), (150, 330), (400, 200)))
            ],
            [[True] * 2] * 5,
        )
        self.assertEqual(r.said, ["[]"])
        self.assertLess(r.did[-1][3], 0.6)

    def test_a_pressed_button_is_not_the_answer_yet(self):
        """The button changes its colour at once, and the next word comes three pictures later. Then it is a word that was there before."""
        words = ["anchor", "basket", "anchor", "candle", "basket", "dragon"]

        def show(t, did):
            import cv2

            px, clicks = paper(), [one for one in did if one[0] == "click"]
            n = sum(t > one[3] + 0.045 for one in clicks)
            write(px, words[min(n, 5)], 170, 160, 2)
            pressed = clicks and t < clicks[-1][3] + 0.2
            for x, name in ((180, "SEEN"), (330, "NEW")):
                cv2.rectangle(
                    px,
                    (x, 250),
                    (x + 110, 295),
                    (60, 160, 200) if pressed and x < clicks[-1][1] < x + 110 else (84, 209, 255),
                    -1,
                )
                write(px, name, x + 18, 281, 0.8, (30, 30, 30))
            return px

        r = self.play(
            "seen = set()\nyes, no = find('SEEN'), find('NEW')\nfor n in range(6):\n    word = read(100, 90, 560, 190)\n    click(yes if word in seen else no)\n    print(word, word in seen)\n    seen.add(word)\n    change(1)",
            show,
        )
        self.assertEqual(
            r.said, ["anchor False", "basket False", "anchor True", "candle False", "basket True", "dragon False"]
        )

    def test_a_tile_that_only_changes_itself(self):
        """Here nothing else changes than what was clicked. That counts too, only a tenth of a second later."""
        r = self.play(
            "click(200, 100)\nprint([s.middle for s in change(1)], now() < .5)",
            lambda t, did: tiles([0]) if did and t > did[0][-1] + 0.02 else tiles(),
        )
        self.assertEqual(r.said, ["[(200, 100)] True"])

    def order(self, wanted, show, code="print([s.middle for s in flashes()])", seconds=8):
        r = self.play(code, show, seconds)
        places = eval(r.said[0])
        self.assertEqual(
            [min(range(9), key=lambda n: abs(TILES[n][0] + 50 - x) + abs(TILES[n][1] + 50 - y)) for x, y in places],
            wanted,
            r.said,
        )
        self.assertTrue(
            all(min(abs(TILES[n][0] + 50 - x) + abs(TILES[n][1] + 50 - y) for n in range(9)) < 8 for x, y in places)
        )
        return r

    def test_what_lights_up_in_its_order(self):
        order = [4, 0, 8, 8, 2, 4]

        def show(t, did):
            return tiles(
                [order[int((t - 0.2) / 0.15)]] if 0 <= t - 0.2 < 0.9 and (t - 0.2) % 0.15 < 0.09 else [],
                label="Level 6",
            )

        self.order(order, show)
        self.order(order, show, "print([s.middle for s in flashes((140, 40, 490, 390), count=6)])")

    def test_it_does_not_wait_when_it_knows_how_many(self):
        def show(t, did):
            return tiles([5] if 0.1 < t < 0.2 else [1] if 0.3 < t < 0.4 else [])

        r = self.order([5, 1], show, "print([s.middle for s in flashes(count=2)])")
        self.assertLess(r.seconds, 0.6)

    def test_soft_lights(self):
        order = [3, 7, 0]

        def show(t, did):
            k = (t - 0.1) / 0.3
            if not 0 <= k < 3:
                return tiles()
            bright = max(0.0, 1 - abs(k % 1 - 0.4) * 3)
            return tiles([order[int(k)]], tuple(int(a + (b - a) * bright) for a, b in zip(DEEP, WHITE)))

        self.order(order, show)

    def test_tiles_that_turn_over(self):
        """They become narrow, are as thin as a line for one picture, become wide again, and stay lit for a while. The same on the way back."""
        import math

        def turned(px, n, wide, colour):
            import cv2

            x, y = TILES[n]
            cv2.rectangle(px, (x, y), (x + 99, y + 99), BLUE, -1)
            if wide > 0.04:
                cv2.rectangle(px, (x, y + round(50 - 50 * wide)), (x + 99, y + round(49 + 50 * wide)), colour, -1)

        def show(t, did):
            px, t = tiles(), t - 0.15
            for n in (1, 5, 6):
                if 0 <= t < 0.2:
                    turned(px, n, abs(math.cos(t / 0.2 * math.pi)), WHITE)
                elif 0.2 <= t < 0.6:
                    turned(px, n, 1, WHITE)
                elif 0.6 <= t < 0.8:
                    turned(px, n, abs(math.cos((t - 0.6) / 0.2 * math.pi)), DEEP)
            return px

        self.order([1, 5, 6], show, "print([s.middle for s in flashes(quiet=.2)])")
        self.order([1, 5, 6], show, "print([s.middle for s in flashes(count=3)])")

    def test_many_at_once(self):
        def show(t, did):
            return tiles([0, 4, 5, 7] if 0.2 < t < 0.6 else [], label="Level 4" if t > 0.1 else "Level 3")

        self.order([0, 4, 5, 7], show, "print([s.middle for s in flashes(quiet=.2)])")

    def test_the_last_click_is_no_light(self):
        """The tile that the program has just pressed is still lit when it begins to watch, and the number of the level changes."""

        def show(t, did):
            return tiles(
                [4] if t < 0.1 or 0.5 < t < 0.6 else [2] if 0.3 < t < 0.4 else [],
                label="Level 1" if t < 0.15 else "Level 2",
            )

        self.order([2, 4], show, "print([s.middle for s in flashes((140, 40, 490, 390), count=2)])")
        self.order([2, 4], show, "print([s.middle for s in flashes((140, 40, 490, 390), quiet=.4)])")

    def test_what_its_own_clicks_light_up_does_not_count(self):
        """The game plays an order, the program repeats it with four quick clicks that light up as well, and then the next order comes."""
        first, second = [4, 0, 8, 0], [4, 0, 8, 0, 5]

        def show(t, did):
            own = [
                min(range(9), key=lambda n: abs(TILES[n][0] + 50 - one[1]) + abs(TILES[n][1] + 50 - one[2]))
                for one in did
                if one[0] == "click" and one[3] + 0.02 < t < one[3] + 0.13
            ]
            clicks = [one[3] for one in did if one[0] == "click"]
            order, since = (second, clicks[3] + 0.4) if len(clicks) > 3 else (first, 0.1)
            n, rest = divmod(t - since, 0.15)
            return tiles([*own, *([order[int(n)]] if 0 <= n < len(order) and rest < 0.09 else [])])

        self.order(second, show, "click(flashes(count=4))\nprint([s.middle for s in flashes(count=5)])")

    def test_lights_that_run_into_each_other(self):
        """The next tile lights up while the one before is still fading, tiles come again and again, the own clicks light up in the same way, and the number of the level is another one each time."""
        orders = [[4], [4, 0], [4, 0, 4], [4, 0, 4, 2], [4, 0, 4, 2, 4], [4, 0, 4, 2, 4, 0]]
        step, lit, fade = 0.13, 0.1, 0.08

        def glow(px, n, age):
            import cv2

            if 0 <= age < lit + fade:
                k = 1 if age < lit else 1 - (age - lit) / fade
                x, y = TILES[n]
                cv2.rectangle(
                    px, (x, y), (x + 99, y + 99), tuple(int(a + (b - a) * k) for a, b in zip(DEEP, WHITE)), -1
                )

        def show(t, did):
            clicks, level, since = [one for one in did if one[0] == "click"], 0, 0.15
            while level < 5 and len(clicks) >= sum(range(level + 2)):  # so many are needed for all levels up to here
                level += 1
                since = clicks[sum(range(level + 1)) - 1][3] + 0.3
            px = tiles(label=f"Level {level + 1}")
            if level and since - 0.22 < t < since - 0.1:  # the whole field flashes when a level is done
                import cv2

                px = cv2.add(px, (18, 18, 18, 0))
            for n, one in enumerate(orders[level]):
                glow(px, one, t - since - n * step)
            for one in clicks:
                glow(
                    px,
                    min(range(9), key=lambda n: abs(TILES[n][0] + 50 - one[1]) + abs(TILES[n][1] + 50 - one[2])),
                    t - one[3] - 0.02,
                )
            return px

        r = self.play(
            "for n in range(1, 7):\n    got = flashes((10, 5, 590, 395), count=n)\n    print([s.middle for s in got], round(now(), 2))\n    wait(.02)\n    click(got)",
            show,
            9,
        )
        for line, wanted in zip(r.said, orders):
            self.assertEqual(
                [
                    min(range(9), key=lambda n: abs(TILES[n][0] + 50 - x) + abs(TILES[n][1] + 50 - y))
                    for x, y in eval(line.rpartition("]")[0] + "]")
                ],
                wanted,
                r.said,
            )
        self.assertEqual(len(r.said), 6)
        self.assertLess(
            r.seconds, 6 * (0.3 + 0.2) + 21 * step + 1.2, "it does not wait for anything once it knows the board"
        )

    def test_another_board_comes_first(self):
        """The old board with all its white tiles goes, a new one comes, and only then some of its tiles light up."""

        def show(t, did):
            return tiles(range(9)) if t < 0.1 else tiles([1, 6] if 0.3 < t < 0.5 else [])

        self.order([1, 6], show, "print([s.middle for s in flashes(quiet=.3)])")

    def test_a_new_board_that_lights_up_at_once(self):
        """The old board goes and the new one is lit already: its rest was never seen before. It is the more even one, so nobody waits for seconds."""

        def show(t, did):
            return (
                tiles([0, 1, 2, 3], label="Level 3")
                if t < 0.1
                else tiles([5, 6, 8] if t < 0.7 else [], label="Level 4")
            )

        r = self.play("print([s.middle for s in flashes(quiet=.2)])", show, 8)
        places = [
            min(range(9), key=lambda n: abs(TILES[n][0] + 50 - x) + abs(TILES[n][1] + 50 - y))
            for x, y in eval(r.said[0])
        ]
        self.assertEqual(places, [5, 6, 8], r.said)
        self.assertLess(r.seconds, 1.4)

    def test_a_long_light_is_not_the_rest(self):
        """The tiles stay lit for much longer than it has to be quiet afterwards."""

        def show(t, did):
            return paper((20, 20, 20)) if t < 0.05 else tiles([2, 3, 7] if 0.3 < t < 1.1 else [])

        r = self.order([2, 3, 7], show, "print([s.middle for s in flashes(quiet=.1)])")
        self.assertTrue(1.1 < r.seconds < 1.5, r.seconds)

    def test_nothing_lights_up(self):
        r = self.play("print(flashes(seconds=.3))\nprint(still(quiet=.05))", lambda t, did: tiles())
        self.assertEqual(r.said, ["[]", "True"])
        self.assertLess(r.seconds, 1)

    def test_it_waits_until_all_is_still(self):
        def show(t, did):
            import cv2

            px = paper()
            cv2.circle(px, (int(100 + 400 * min(t, 0.4)), 200), 20, WHITE, -1)
            return px

        r = self.play("still(quiet=.1)\nprint(now())\nprint(still((0, 0, 600, 400), .1, seconds=1))", show)
        self.assertTrue(0.38 < float(r.said[0]) < 0.7, r.said)

    def test_the_hands(self):
        r = self.play(
            "press('space')\npress('left', 2)\nhold('w', .05)\ndown('shift')\nup('shift')\ntype('abc 12')\ndrag(10, 20, 30, 40)\nmove(5, 6)\nwait(.02)",
            lambda t, did: paper(),
        )
        self.assertEqual(
            [one[:2] for one in r.did],
            [
                ("press", "space"),
                ("press", "left"),
                ("press", "left"),
                ("down", "w"),
                ("up", "w"),
                ("down", "shift"),
                ("up", "shift"),
                ("type", "abc 12"),
                ("drag", [(10, 20), (30, 40)]),
                ("move", 5),
            ],
        )
        self.assertTrue(r.did[4][2] - r.did[3][2] >= 0.05)

    def test_how_it_ends(self):
        from ffdrive import reflex

        for code, fault, why, seconds in (
            ("stop('lost at', 7)", "", "lost at 7", 9),
            ("while True:\n    wait(.01)", "", "its time of 0 seconds was over", 0.1),
            ("click(find('Nothing'))", "line 1", "", 9),
            ("spots()[5]", "list index out of range", "", 9),
            ("until(color(1, 1) == 'red')", "until(lambda", "", 9),
            ("read(700, 10, 800, 20)", "outside the window", "", 9),
            ("spots(color='colourful')", "is not known", "", 9),
            ("press('win+r')", "", "", 9),
        ):
            stage = Stage(lambda t, did: paper())
            r = reflex.play(code, stage, stage, seconds=seconds)
            self.assertIn(fault, r.fault, code)
            self.assertEqual(r.why, why, code)
        self.assertRaises(ValueError, reflex.codes, "win+r")
        self.assertRaises(ValueError, reflex.codes, "ctrl+w")
        self.assertEqual(
            (reflex.codes("ArrowLeft"), reflex.codes(" "), reflex.codes("ctrl+shift+a"), reflex.codes("shift")),
            ((0x25,), (0x20,), (0x11, 0x10, 0x41), (0x10,)),
        )

    def test_it_does_not_click_for_nothing(self):
        """The game is over, and on the last page there is something that looks like a target."""
        r = self.play("while True:\n    s = spots()\n    click(s[0])\n    change(.05)", lambda t, did: tiles())
        self.assertEqual((r.why, r.clicks), ("4 clicks at the same place changed nothing", 0))
        self.assertEqual(len(r.did), 4)
        r = self.play(
            "for n in range(9):\n    color(1, 1)\n    click(300, 200)\n    wait(.02)\nprint('all')",
            lambda t, did: tiles(label=str(len(did))),
        )
        self.assertEqual((r.said, len(r.did)), (["all"], 9), "it counts something, so it goes on")

    def test_the_user_ends_it(self):
        from ffdrive import reflex

        class Words(Exception):
            pass

        stage = Stage(lambda t, did: paper())

        def stopped():
            if stage.t() > 0.1:
                raise Words()

        with self.assertRaises(Words):
            reflex.play(
                "while True:\n    try:\n        color(1, 1)\n    except ValueError:\n        pass",
                stage,
                stage,
                stopped=stopped,
            )


if __name__ == "__main__":
    unittest.main()
