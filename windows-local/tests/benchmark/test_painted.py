"""Apps that paint their own controls, such as Blender or a game: the keys, what follows a hover, what the model learns about lines that were left out, and how
long it may think. A pretended window; nothing is pressed.

  python -B tests/benchmark/test_painted.py
"""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ffdrive import eyes, listed, mind, steps
from ffdrive.agent import AGAIN
from ffdrive.listed import BUTTON, MENU

US = 0x04090409


def row(kind, title, x=0, y=0, w=46, h=30):
    return dict(
        kind=kind,
        title=title,
        rect=(x, y, w, h),
        selected=False,
        enabled=True,
        value="",
        above="",
        more=[],
        id="",
        help="",
    )


FRAME = [
    row(MENU, "System"),
    *(row(BUTTON, name, 1780 + 46 * n) for n, name in enumerate(("Minimize", "Maximize", "Close"))),
]


def eye(task="add a cube", rows=FRAME, cls="GHOST_WindowClass", rect=(0, 0, 1920, 1040)):
    """The agent before such a window. What it would do is kept in `done`."""
    one = eyes.Eyes(
        lambda *_, **more: None, lambda: False, ear=eyes.Quiet(), ask=None, confirm=None, apps=(), task=task
    )
    one.done, one.expect = [], 0
    one.t = NS(
        win=NS(hwnd=5, cls=cls, exe="blender.exe", title="Blender", rect=rect),
        rows=rows,
        listing=[],
        view=(b"", 1.0),
        orders=[],
        moved=False,
        still=False,
        agreed="",
        sure=True,
        did=[],
        typed=[],
        whole=True,
    )
    one.hand = lambda point, how: one.done.append(("hover", point)) or True
    one.hit = lambda combo: one.done.append(("press", combo))
    one.before_it = lambda *_: None
    one.strayed = lambda doing: False
    one.effect = lambda before, timeout=1, takes=True: one.done.append(("look",)) or ""
    one.held = lambda act: act()
    one.target = lambda order: (None, order.at)
    return one


class Keys(unittest.TestCase):
    def test_letters_come_from_real_keys(self):
        def codes(text):
            return [
                (key.ki.wVk, key.ki.wScan if key.ki.dwFlags & 4 else 0, key.ki.dwFlags & 2)
                for group in steps.strokes(text, (0x0D,), US)
                for key in group
            ]

        with patch.object(steps.wu.user32, "GetKeyState", return_value=0):
            self.assertEqual(codes("c"), [(0x43, 0, 0), (0x43, 0, 2)])
            self.assertEqual(codes("C"), [(0x10, 0, 0), (0x43, 0, 0), (0x43, 0, 2), (0x10, 0, 2)])
            self.assertEqual([code for code, *_ in codes("2.5")][::2], [0x32, 0xBE, 0x35])
            self.assertEqual(codes("\n"), [(0x0D, 0, 0), (0x0D, 0, 2)])
            self.assertEqual(codes("அ"), [(0, 0x0B85, 0), (0, 0x0B85, 2)], "it is on no key of this keyboard")
        with patch.object(steps.wu.user32, "GetKeyState", return_value=1):
            self.assertEqual(codes("c")[0], (0x10, 0, 0), "caps lock is on")

    def test_the_keys_at_the_side(self):
        for said, want in (
            ("numpad1", "numpad1"),
            ("numpad 1", "numpad1"),
            ("num 7", "numpad7"),
            ("kp_3", "numpad3"),
            ("ctrl+numpad3", "ctrl+numpad3"),
            ("numpad period", "numpadperiod"),
            ("num lock", None),
            ("1", "1"),
        ):
            self.assertEqual(mind.keys(said), want, said)
        self.assertTrue(all(name in steps.VK for name in mind.KEYS))


class Painted(unittest.TestCase):
    def test_which_apps_do(self):
        self.assertTrue(eye().painted())
        self.assertFalse(
            eye(rows=FRAME + [row(BUTTON, f"Button {n}", 100 * n, 400) for n in range(9)]).painted(),
            "it has controls that Windows knows",
        )
        self.assertFalse(eye(cls="Shell_TrayWnd").painted())
        self.assertFalse(eye(rect=(0, 0, 400, 300)).painted(), "a small message")

    def carry(self, one, *lines):
        one.t.orders = listed.parse("\n".join(lines), True)
        out = [one.one(order) for order in one.t.orders]
        return one.done, out

    def test_the_keys_go_where_the_pointer_is(self):
        one = eye()
        done, out = self.carry(one, "hover at 500,300: 3D view", "press shift+a", "press c")
        self.assertEqual((done[0], done[1]), (("hover", (500, 300)), ("press", "shift+a")))
        self.assertEqual(out[:2], [None, None], "the next line follows at once")
        self.assertNotIn(("look",), done[:2])

    def test_a_hover_alone_waits_for_what_opens(self):
        for lines in (["hover at 500,300: a menu"], ["hover at 500,300: a menu", "click at 520,340: Mesh"]):
            one = eye()
            one.t.orders = listed.parse("\n".join(lines), True)
            self.assertEqual(one.one(one.t.orders[0]), AGAIN)
            self.assertIn(("look",), one.done)

    def test_while_the_answer_is_still_being_written(self):
        one = eye()
        one.trouble, one.asks_first, one.sought, one.bare = 0, False, False, ""
        hover = listed.parse("hover at 500,300: 3D view", True)[0]
        self.assertFalse(one.may_begin(hover, True), "the line behind it may be a key")
        self.assertTrue(one.may_begin(hover, False))

    def test_the_model_learns_what_was_left_out(self):
        one = eye()
        one.t.orders = listed.parse(
            "click at 10,20: Add\nhover at 500,300: 3D view\npress shift+a\ntype: cube\nkeep: x\ndone: There.", True
        )
        one.left_out(one.t.orders[0])
        self.assertEqual(
            one.story[-1],
            "Not carried out, because the screen had to be looked at first: hover 3D view; press shift+a; type: cube",
        )
        before = list(one.story)
        one.left_out(one.t.orders[-1])
        self.assertEqual(one.story, before, "nothing is behind it")


class Thinking(unittest.TestCase):
    def test_who_says_more_wants_more(self):
        for task, want in (
            ("add a cube", "low"),
            ("open YouTube Music and play a song", "low"),
            ("open the cheapest kettle that holds more than one litre and comes this week", "medium"),
            ('add a cube\nThen the user said: "now make it bigger"\nThen the user said: "and red"', "low"),
            (
                "add a cube\nYou asked: How large shall it be, and where do you want to have it on this scene?\nThe user answered: two meters",
                "low",
            ),
        ):
            self.assertEqual(eye(task).think(), want, task)

    def test_after_trouble_it_thinks_longer(self):
        one = eye()
        seen = []
        for one.trouble in (0, 2, 4, 6):
            seen.append(one.think())
        self.assertEqual(seen, ["low", "medium", "high", "high"])


if __name__ == "__main__":
    unittest.main()
