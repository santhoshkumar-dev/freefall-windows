"""Reaching what has no name: numbers, the grid, dragging, scrolling on and held keys.

The window class, the badges and the plan are real. The desktop, the controls, the pointer and the task process are stand-ins.
With the Python of the task process, which has no window library, only the part for the pointer runs.

  python -B tests/benchmark/test_reach.py
"""

import importlib.util
import os
import sys
import time
import unittest
from collections import deque
from pathlib import Path
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"  # numbers and grids of a test never show up on a real desktop
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(Path(__file__).parent)]
from ffdrive import names, pointer, uia, winutil as wu

BUTTON, CHECK, EDIT, LINK, IMAGE, ROW, TAB, TEXT = 50000, 50002, 50004, 50005, 50006, 50007, 50019, 50020
FRONT = wu.Window(42, "Test", "fixture", 218, "notepad.exe", (0, 0, 900, 600))


def control(title, x, y, w=80, h=24, kind=BUTTON, enabled=True):
    return dict(title=title, kind=kind, rect=(x, y, w, h), enabled=enabled, selected=False)


class Pointer(unittest.TestCase):
    """What the task process does with the mouse."""

    def setUp(self):
        self.sent, self.cursor, self.rows, self.down, self.stop = [], (5, 5), [control("Save", 100, 100)], set(), False
        self.at = lambda x, y: FRONT
        self.pages = []

        def glide(x, y, **_):
            self.cursor = (x, y)
            self.sent.append(("move", x, y))
            return not self.stop

        def send(items):
            for i in items:
                key = ("key", i.ki.wVk) if i.type == wu.INPUT_KEYBOARD else ("mouse", i.mi.dwFlags, i.mi.mouseData)
                self.sent.append(
                    key + (("up" if i.ki.dwFlags & 2 else "down"),) if i.type == wu.INPUT_KEYBOARD else key
                )
            return True

        user32 = type(
            "User32",
            (),
            dict(MapVirtualKeyW=lambda s, *a: 0, SendInput=lambda s, n, items, size: send(list(items)) and n),
        )()
        self.patches = [
            patch.object(*a, **k)
            for a, k in (
                ((wu, "glide"), dict(side_effect=glide)),
                ((wu, "_send"), dict(side_effect=send)),
                ((wu, "input_desktop"), dict(return_value="Default")),
                ((wu, "window_at"), dict(side_effect=lambda x, y: self.at(x, y))),
                ((wu, "protected_reason"), dict(return_value=None)),
                ((wu, "release_modifiers"), {}),
                ((wu, "cursor"), dict(side_effect=lambda: self.cursor)),
                ((wu, "user32"), dict(new=user32)),
                ((uia, "on_screen"), dict(side_effect=lambda win: self.rows)),
                ((pointer, "PACES"), dict(new=(0.02, 0.01, 0.005))),
                ((pointer, "TICK"), dict(new=0.002)),
                ((pointer, "ASKS"), dict(new=0.03)),
                ((wu, "foreground"), dict(side_effect=lambda: FRONT)),
            )
        ]
        for one in self.patches:
            one.start()
        self.hands = pointer.Hands(lambda *a, **k: None, lambda: self.stop, ui_pid=99)
        self.words = deque()
        self.hands.word = lambda name: self.words.popleft() if self.words else None
        self.place = dict(x=140, y=112, hwnd=42)
        self.seven = dict(self.place, title="Save", role=BUTTON, rect=[100, 100, 80, 24])

    def tearDown(self):
        for one in self.patches:
            one.stop()

    def clicks(self):
        return [s for s in self.sent if s[0] == "mouse"]

    def test_it_clicks_where_it_was_told(self):
        for how, flags in (("click", [2, 4]), ("double", [2, 4, 2, 4]), ("right", [8, 16]), ("move", [])):
            self.sent.clear()
            self.assertEqual(self.hands.run("point", "", how=how, **self.seven)["status"], "done", how)
            self.assertEqual(self.sent[0], ("move", 140, 112))
            self.assertEqual([f for _, f, _ in self.clicks()], flags, how)

    def test_a_question_that_the_click_brings_up_is_read_out(self):
        """“One.” opened “Discard your draft?”, and all that was said was nothing."""
        dialog = [
            control("Discard your draft?", 200, 200, kind=TEXT),
            control("Discard", 200, 240),
            control("Stay", 300, 240),
        ]
        for more, said in (
            (dialog, "Clicked. It asks: “Discard your draft?” You can say Discard or Stay."),
            (dialog[:2], "Clicked."),
            (dialog[1:], "Clicked."),
            (
                [control("Delete it?", 200, 200, kind=TEXT), control("Yes", 200, 240), control("No", 300, 240)],
                "Clicked. It asks: “Delete it?”",
            ),
        ):
            first = [control("Save", 100, 100)]
            with patch.object(
                uia,
                "on_screen",
                side_effect=lambda win: first + (more if any(s[0] == "mouse" for s in self.sent) else []),
            ):
                self.sent.clear()
                got = self.hands.run("point", "", **self.seven)
            self.assertEqual((got["summary"], bool(got.get("say"))), (said, "asks" in said))

    def test_a_held_key_is_down_for_the_click_only(self):
        self.hands.run("point", "", hold=["ctrl", "shift"], **self.seven)
        self.assertEqual(
            self.sent[1:],
            [
                ("key", 17, "down"),
                ("key", 16, "down"),
                ("mouse", 2, 0),
                ("mouse", 4, 0),
                ("key", 16, "up"),
                ("key", 17, "up"),
            ],
        )

    def test_nothing_is_clicked_when_the_control_went_away(self):
        self.rows = [control("Save", 100, 300), control("Delete", 100, 100)]
        got = self.hands.run("point", "", **self.seven)
        self.assertEqual((got["status"], self.clicks()), ("failed", []))
        self.assertEqual(got["summary"], "It moved. Say “show numbers” again.")

    def test_nothing_is_clicked_in_another_window(self):
        other = wu.Window(7, "Other", "fixture", 300, "other.exe", (0, 0, 900, 600))
        for there in (other, None, wu.Window(42, "Freefall", "fixture", 99, "python.exe", (0, 0, 9, 9))):
            self.at = lambda x, y: there
            got = self.hands.run("point", "", **self.place)
            self.assertEqual((got["status"], self.sent), ("failed", []))

    def test_protected_windows_and_screens_are_left_alone(self):
        with patch.object(wu, "protected_reason", return_value="administrator"):
            self.assertIn("protected", self.hands.run("point", "", **self.place)["summary"])
        with patch.object(wu, "input_desktop", return_value="Winlogon"):
            self.assertEqual(self.hands.run("point", "", **self.place)["status"], "failed")
        self.assertEqual(self.clicks(), [])

    def test_a_window_with_a_sign_in_title_may_be_clicked(self):
        self.at = lambda x, y: wu.Window(42, "Sign in to your account", "fixture", 218, "msedge.exe", (0, 0, 900, 600))
        self.assertEqual(self.hands.run("point", "", **self.place)["status"], "done")

    def test_drag_holds_the_button_from_one_place_to_the_other(self):
        end = dict(x=600, y=400, hwnd=42)
        self.assertEqual(self.hands.run("drag", "", start=self.place, end=end)["status"], "done")
        self.assertEqual(
            (self.sent[0], self.sent[1][:2], self.sent[-2], self.sent[-1][:2]),
            (("move", 140, 112), ("mouse", 2), ("move", 600, 400), ("mouse", 4)),
        )

    def test_a_drag_that_ends_over_the_wrong_window_is_taken_back(self):
        end = dict(x=600, y=400, hwnd=42)
        calls = []

        def at(x, y):
            calls.append((x, y))
            return (
                FRONT
                if calls.count((600, 400)) < 2 or x < 500
                else wu.Window(7, "Other", "f", 300, "other.exe", (0, 0, 9, 9))
            )

        self.at = at
        got = self.hands.run("drag", "", start=self.place, end=end)
        self.assertEqual(got["status"], "failed")
        self.assertEqual(self.sent[-3:], [("key", 27, "down"), ("key", 27, "up"), ("mouse", 4, 0)])

    def test_the_button_is_let_go_when_the_drag_is_stopped(self):
        def glide(x, y, **_):
            self.stop = ("mouse", 2, 0) in self.sent
            return not self.stop

        with patch.object(wu, "glide", side_effect=glide):
            self.assertEqual(
                self.hands.run("drag", "", start=self.place, end=dict(x=600, y=400, hwnd=42))["status"], "stopped"
            )
        self.assertEqual(self.sent[-1], ("mouse", 4, 0))

    def test_a_file_that_did_not_move_is_told(self):
        got = self.hands.run("drag", "", start=self.seven, end=dict(x=600, y=400, hwnd=42))
        self.assertIn("still", got["summary"])
        self.assertTrue(got["say"])

    # ---- scrolling on
    def roll(self, pages, way="down", words=()):
        """`pages`: what the window looks like, one after another. The last one stays."""
        self.words = deque(words)
        pages = deque(pages)
        with (
            patch.object(pointer, "picture", side_effect=lambda win: pages.popleft() if len(pages) > 1 else pages[0]),
            patch.object(pointer, "same", side_effect=lambda a, b: a == b),
        ):
            got = self.hands.run("roll", "", way=way, x=450, y=300, hwnd=42)
        return got, [120 if s[2] < 2**31 else -120 for s in self.sent if s[:2] == ("mouse", 0x800)]

    def test_it_scrolls_to_the_end_of_the_page_and_says_so(self):
        got, wheel = self.roll(range(8))
        self.assertEqual((got["status"], got["say"]), ("done", True))
        self.assertIn("end", got["summary"])
        self.assertGreaterEqual(len(wheel), 7)
        self.assertEqual(set(wheel), {-120})
        self.assertEqual(self.sent[0], ("move", 450, 300))

    def test_a_page_that_does_not_move_is_told(self):
        got, wheel = self.roll([1])
        self.assertIn("Nothing moves", got["summary"])
        self.assertLess(len(wheel), 6)

    def test_words_change_it_while_it_runs(self):
        got, wheel = self.roll(
            range(1000), words=[dict(text="up"), None, None, None, None, None, None, None, None, dict(text="stop")]
        )
        self.assertEqual((got["status"], got.get("say", False)), ("done", False))
        self.assertIn(120, wheel)
        slow = self.time([dict(text="slower")] + [None] * 12 + [dict(text="stop")])
        fast = self.time([dict(text="faster")] + [None] * 12 + [dict(text="stop")])
        self.assertGreater(fast, slow, "more turns of the wheel in the same time")

    def time(self, words):
        self.sent.clear()
        return len(self.roll(range(1000), words=words)[1])

    def test_a_pause_holds_it(self):
        got, wheel = self.roll(range(1000), words=[dict(text="hold")] + [None] * 60 + [dict(text="stop")])
        self.assertEqual(len(wheel), 1)

    def test_it_ends_after_two_minutes_and_with_another_window(self):
        with patch.object(pointer, "LIMIT", 0.05):
            got, _ = self.roll(range(100000))
        self.assertIn("Say “start scrolling”", got["summary"])
        self.at = lambda x, y: (
            FRONT if len(self.sent) < 4 else wu.Window(7, "Other", "f", 300, "other.exe", (0, 0, 9, 9))
        )
        self.sent.clear()
        self.assertEqual(self.roll(range(1000))[0]["status"], "failed")

    def test_a_blinking_cursor_is_no_movement(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("no PIL in this Python")
        page = Image.new("L", (900, 600), 255)
        page.paste(0, (100, 100, 300, 120))
        blink, moved = page.copy(), Image.new("L", (900, 600), 255)
        blink.paste(0, (400, 300, 402, 318))
        moved.paste(0, (100, 60, 300, 80))
        self.assertTrue(pointer.same(page, page.copy()) and pointer.same(page, blink))
        self.assertFalse(pointer.same(page, moved) or pointer.same(page, page.resize((800, 600))))

    def test_stop_stops_it(self):
        began = time.monotonic()
        with patch.object(self.hands, "word", side_effect=lambda name: setattr(self, "stop", True)):
            self.assertEqual(self.roll(range(1000))[0]["status"], "stopped")
        self.assertLess(time.monotonic() - began, 0.5)


if importlib.util.find_spec("PySide6") is None:
    unittest.main()
import test_hooks as H
from ffdesk import overlay, reach
from PySide6.QtGui import QImage

d, p, v, pump = H.d, H.p, H.v, H.pump
SCREEN = ((0, 0, 1920, 1080), 1.0)


def touches(a, b):
    """How many pixels of rectangle a lie in b."""
    return max(0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])) * max(
        0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    )


class Case(H.Case):
    def setUp(self):
        super().setUp()
        self.front, self.popups, self.controls = FRONT, [], {42: []}
        self.monitors = [SCREEN]
        self.at = lambda x, y: self.front

        def on_screen(win, *_, **__):
            rows = self.controls[win.hwnd]
            if isinstance(rows, Exception):
                raise rows
            return rows

        self.reach = next(ear for ear in d.ears if isinstance(ear, reach.Reach))
        self.world = [
            patch.object(*a, **k)
            for a, k in (
                ((uia, "on_screen"), dict(side_effect=on_screen)),
                ((wu, "window_at"), dict(side_effect=lambda x, y: self.at(x, y))),
                ((wu, "popups"), dict(side_effect=lambda win: self.popups)),
                ((wu, "foreground"), dict(side_effect=lambda: self.front)),
                ((wu, "virtual_screen"), dict(return_value=(0, 0, 4000, 2000))),
                ((wu, "window_rect"), dict(side_effect=lambda hwnd: self.front.rect)),
                ((overlay, "protect"), {}),
                ((reach, "on_view"), dict(return_value=True)),
                ((names, "usable"), dict(return_value=True)),
                (
                    (reach, "monitors"),
                    dict(side_effect=lambda: [(*m, H.L.base.app.primaryScreen()) for m in self.monitors]),
                ),
            )
        ]
        for one in self.world:
            one.start()

    def tearDown(self):
        self.reach.stop()
        for one in self.world:
            one.stop()
        super().tearDown()

    def buttons(self, *titles, **more):
        self.controls[42] = [control(title, 100, 40 + 40 * n, **more) for n, title in enumerate(titles)]

    def tell(self, text, until=None):
        """Say it, and give the thread that reads the window a moment."""
        self.spoken.clear()
        self.hear(text)
        pump(0.5, until or (lambda: not self.reach.looking))
        pump(0.03)

    def tags(self):
        return {tag.text: tag for board in self.reach.boards for tag in board.tags}

    def clicked(self):
        order = self.steps or {}
        return (order.get("how"), order.get("title")) if order.get("kind") == "point" else None


class Numbers(Case):
    def test_everything_that_can_be_pressed_gets_a_number_from_top_to_bottom(self):
        self.controls[42] = [
            control("Close", 860, 4, 30, 24),
            control("", 10, 5, 24, 24),
            control("Some text", 10, 60, kind=TEXT),
            control("Open", 100, 300),
            control("Name", 100, 200, kind=EDIT),
            control("", 10, 400, 24, 24, IMAGE),
            control("Off", 300, 300, enabled=False),
            control("", 100, 240, kind=EDIT, enabled=False),
        ]
        self.tell("Show numbers.")
        self.assertEqual(sorted(self.tags(), key=int), ["1", "2", "3", "4", "5", "6"])
        for n, title in ((2, "Close"), (3, "Name"), (5, "Open")):
            self.tell("Show numbers")
            self.tell(f"{n}.")
            self.assertEqual(self.clicked(), ("click", title))
            self.done()
        self.assertEqual(self.asked, [])

    def test_the_number_is_clicked_in_every_way_it_may_be_said(self):
        self.front = wu.Window(42, "Test", "fixture", 218, "notepad.exe", (0, 0, 900, 1080))
        self.buttons(*"abcdefghijklmnopqrstuvwxyz")
        for said, want in (
            ("Seven.", ("click", "g")),
            ("7", ("click", "g")),
            ("Number seven", ("click", "g")),
            ("Click seven.", ("click", "g")),
            ("Click on number 7.", ("click", "g")),
            ("Right-click seven.", ("right", "g")),
            ("Double click 7", ("double", "g")),
            ("To.", ("click", "b")),
            ("Two", ("click", "b")),
            ("Too", ("click", "b")),
            ("For.", ("click", "d")),
            ("Four", ("click", "d")),
            ("Won.", ("click", "a")),
            ("Eight, please.", ("click", "h")),
            ("Twenty-one.", ("click", "u")),
            ("Twenty one", ("click", "u")),
            ("Choose twelve", ("click", "l")),
        ):
            self.tell("Show numbers")
            self.steps = None
            self.tell(said)
            self.assertEqual(self.clicked(), want, said)
            self.assertEqual(self.reach.boards, [], "the numbers are gone")
            self.done()
        self.assertEqual(self.asked, [])

    def several_songs(self):
        """Freefall has asked which song is meant."""
        self.runs.clear()
        self.hear("Play Silver Lines")
        self.done(
            "many",
            "I see it 3 times. Which one do you mean?",
            rows=[
                dict(control(f"Play Silver Lines {n}", 100, 40 * n), request=f"Play number {n + 3} on this page")
                for n in (1, 2, 3)
            ],
        )
        self.assertEqual(sorted(self.tags()), ["1", "2", "3"])

    def test_a_song_with_a_number_is_played_and_not_only_clicked(self):
        for said, want in (
            ("Two", 5),
            ("Number two.", 5),
            ("Play number two.", 5),
            ("The second one.", 5),
            ("Play the second one", 5),
            ("The first", 4),
            ("Play three", 6),
            ("The last one, please.", 6),
            ("I mean the third one", 6),
        ):
            self.several_songs()
            self.tell(said)
            self.assertEqual(self.runs[1:], [f"Play number {want} on this page"], said)
            self.assertEqual(self.tags(), {}, said)
            self.done()
        self.assertEqual(self.asked, [])

    def test_numbers_do_not_wait_for_an_advertisement(self):
        self.buttons("a", "b")
        self.hear("Play Midnight Rain")
        d.on_event(dict(ev="free", summary="An advertisement comes first.", generation=d.generation))
        self.tell("Show numbers", until=self.tags)
        self.assertEqual(sorted(self.tags()), ["1", "2"])

    def test_a_name_with_a_number_in_it_is_not_one_of_the_numbers(self):
        self.several_songs()
        for text in ("Play 2048", "Open the first email", "Play the second one from the last album"):
            self.assertFalse(self.reach.hear(text), text)

    def test_right_click_waits_for_its_number(self):
        self.buttons("a", "b")
        self.tell("Show numbers")
        self.tell("Right click.")
        self.tell("Two")
        self.assertEqual(self.clicked(), ("right", "b"))

    def test_nothing_is_taken_while_no_numbers_are_there(self):
        for text in (
            "Two.",
            "Seven",
            "For",
            "Mark",
            "Click",
            "Drag",
            "Faster",
            "Slower",
            "More numbers",
            "Undo that",
            "Go back",
        ):
            self.assertFalse(self.reach.hear(text), text)

    def test_talk_is_not_a_number(self):
        self.buttons("a", "b", "c")
        self.tell("Show numbers")
        for text in (
            "Seven people came to dinner",
            "What time is it",
            "One of them is broken",
            "Open Paint",
            "One and two",
        ):
            self.assertFalse(self.reach.hear(text), text)

    def test_a_number_that_is_not_there(self):
        self.buttons("a", "b")
        self.tell("Show numbers")
        self.tell("Nine")
        self.assertEqual((self.runs, len(self.tags())), ([], 2))
        self.assertIn("no such number", self.spoken[-1])

    def test_hide_and_stop(self):
        for word in ("Hide numbers.", "Stop."):
            self.buttons("a")
            self.tell("Show numbers")
            self.assertTrue(self.tags())
            self.tell(word)
            self.assertEqual(self.reach.boards, [], word)

    def test_they_go_when_the_window_changes_and_a_number_said_then_clicks_nothing(self):
        for change in (dict(hwnd=77), dict(rect=(50, 0, 950, 600))):
            self.front = FRONT
            self.buttons("a", "b")
            self.tell("Show numbers")
            self.front = wu.Window(**{**FRONT.__dict__, **change})
            pump(0.6, lambda: not self.reach.boards)
            self.assertEqual(self.reach.boards, [])
            self.tell("Two")
            self.assertEqual((self.runs, self.asked), ([], []))
            self.assertIn("show numbers", self.spoken[-1])

    def test_they_go_when_something_else_is_done(self):
        self.buttons("a", "b")
        self.tell("Show numbers")
        self.say("Scroll down.")
        pump(0.6, lambda: not self.reach.boards)
        self.assertEqual(self.reach.boards, [])

    def test_the_click_knows_what_to_look_for(self):
        self.buttons("Save", "Open")
        self.tell("Show numbers")
        self.tell("Two")
        self.assertEqual(
            {key: self.steps[key] for key in ("x", "y", "hwnd", "title", "role", "rect")},
            dict(x=140, y=92, hwnd=42, title="Open", role=BUTTON, rect=(100, 80, 80, 24)),
        )

    def test_a_failed_click_is_told(self):
        self.buttons("Save")
        self.tell("Show numbers")
        self.tell("One")
        self.spoken.clear()
        self.done("failed", "It moved. Say “show numbers” again.")
        self.assertEqual((self.spoken, self.asked), (["It moved. Say “show numbers” again."], []))

    def test_page_text_is_in_no_label(self):
        self.buttons("marker-4711")
        self.tell("Show numbers")
        self.tell("One")
        self.assertNotIn("4711", repr([p.rows(), p.title, p.before, d.last_task]))

    def test_a_dangerous_one_is_asked_about_first(self):
        for title, answer, clicks in (
            ("Send", "Yes.", True),
            ("Send", "No.", False),
            ("Pay now", "Yes, pay it.", True),
            ("Delete", "Stop.", False),
        ):
            self.buttons(title)
            self.steps = None
            self.tell("Show numbers")
            self.tell("One")
            self.assertIsNone(self.steps, title)
            self.assertIn(title, self.spoken[-1])
            self.assertIn("Shall I?", self.spoken[-1])
            time.sleep(0.02)  # nobody answers in the same moment in which it is asked
            self.tell(answer)
            self.assertEqual(self.clicked() is not None, clicks, (title, answer))
            if clicks:
                self.done()
        pump(0.2)  # “Stop.” ends what is still being looked at
        self.buttons("Pay now")
        self.steps = None
        self.tell("Show numbers")
        self.tell("One")
        time.sleep(0.02)
        self.tell("Yes.")
        self.assertIsNotNone(self.steps, "a simple yes is enough")

    def test_a_chat_that_mentions_money_is_just_opened(self):
        self.buttons("Asha Rao, I will pay you tomorrow", kind=ROW)
        self.tell("Show numbers")
        self.tell("One")
        self.assertEqual(self.clicked()[0], "click")

    def test_a_menu_that_is_open_comes_too(self):
        menu = wu.Window(43, "", "#32768", 218, "notepad.exe", (300, 100, 500, 300))
        self.buttons("Edit", "Covered")
        self.controls[42].append(control("Under the menu", 320, 110, 100, 20))
        self.popups, self.controls[43] = [menu], [control("Copy", 300, 100, 200, 30)]
        self.at = lambda x, y: menu if x >= 300 else self.front
        self.tell("Show numbers")
        self.assertEqual(len(self.tags()), 3, "what the menu covers cannot be clicked")
        self.tell("Three")
        self.assertEqual((self.clicked(), self.steps["hwnd"]), (("click", "Copy"), 43))

    def test_numbers_on_the_taskbar(self):
        bar = wu.Window(50, "", "Shell_TrayWnd", 4, "explorer.exe", (0, 1040, 1920, 1080))
        self.controls[50] = [control("Start", 0, 1040, 48, 40), control("Edge", 48, 1040, 48, 40)]
        self.at = lambda x, y: bar if y > 1000 else self.front
        with patch.object(reach, "taskbar", return_value=bar):
            self.tell("Show numbers on the taskbar.")
        self.tell("Two")
        self.assertEqual((self.clicked(), self.steps["hwnd"]), (("click", "Edge"), 50))

    def test_a_window_without_controls_or_without_an_answer(self):
        for rows in ([], OSError("no tree")):
            self.controls[42] = rows
            self.tell("Show numbers")
            self.assertEqual(self.spoken, ["I can't see any controls here. Try “show grid”."])
        with (
            patch.object(uia, "on_screen", side_effect=lambda win: time.sleep(0.4) or []),
            patch.object(reach, "PATIENCE", 0.1),
        ):
            self.hear("Show numbers")
            pump(0.25)
        self.assertIn("does not answer", self.spoken[-1])

    def test_windows_that_must_not_be_touched(self):
        self.buttons("Run")
        with (
            patch.object(wu, "protected_reason", return_value="shell"),
            patch.object(wu, "is_elevated", return_value=True),
        ):
            self.tell("Show numbers")
        self.assertEqual(self.reach.boards, [])
        self.assertIn("administrator", self.spoken[-1])

    def test_in_view_mode_it_says_how_to_go_on(self):
        self.buttons("Run")
        with patch.object(d, "mode", return_value="view"):
            for text in ("Show numbers", "Show grid", "Start scrolling down", "Hold shift"):
                self.tell(text)
                self.assertEqual((self.reach.boards, self.reach.held, self.runs, self.asked), ([], [], [], []), text)
                self.assertIn("drive mode", self.spoken[-1])
        self.tell("Show numbers")
        with patch.object(d, "mode", return_value="view"):
            self.tell("One")
        self.assertEqual(self.runs, [], "switched while the numbers were there")

    def test_more_than_fit_on_one_page(self):
        self.controls[42] = [
            control(f"c{row}.{column}", 5 + 60 * column, 5 + 25 * row, 50, 18)
            for row in range(20)
            for column in range(10)
        ]
        self.tell("Show numbers")
        self.assertEqual(len(self.tags()), 150)
        self.assertIn("more numbers", self.spoken[-1])
        self.tell("More numbers")
        self.assertEqual(len(self.tags()), 50)
        self.tell("One")
        self.assertEqual(self.clicked(), ("click", "c15.0"))

    def test_what_does_the_same_twice_gets_one_number(self):
        row = control("Asha Rao, hello", 10, 100, 300, 60, ROW)
        self.controls[42] = [
            row,
            control("Asha Rao", 60, 105, 80, 20, LINK),
            control("", 12, 105, 40, 40, IMAGE),
            control("Menu", 280, 110, 24, 24),
            control("Tab one", 10, 10, 120, 30, TAB),
            control("Close tab", 105, 15, 20, 20),
            control("Save", 400, 10, 80, 30),
            control("Save", 402, 12, 76, 26, LINK),
        ]
        self.tell("Show numbers")
        self.assertEqual(
            sorted(t["title"] for t in self.reach.shown), ["Asha Rao, hello", "Close tab", "Menu", "Save", "Tab one"]
        )

    def test_an_icon_in_a_document_keeps_its_number(self):
        self.controls[42] = [control("Text", 0, 40, 900, 500, 50030), control("", 100, 100, 32, 32, IMAGE)]
        self.tell("Show numbers")
        self.assertEqual(len(self.tags()), 2)

    def test_plain_list_marks_of_a_web_page_get_none(self):
        self.front = wu.Window(42, "Page", "Chrome_WidgetWin_1", 218, "msedge.exe", (0, 0, 900, 600))
        self.controls[42] = [
            control("", 10, 10, 400, 30, ROW),
            control("News", 20, 12, 60, 20, LINK),
            control("", 10, 60, 400, 30, ROW),
        ]
        self.tell("Show numbers")
        self.assertEqual([t["title"] for t in self.reach.shown], ["News"])

    def test_again(self):
        self.buttons("Next")
        self.tell("Show numbers")
        self.tell("One")
        self.done()
        self.steps = None
        self.tell("Again.")
        self.assertEqual(self.clicked(), ("click", "Next"))

    def test_a_paused_task_stays_paused(self):
        self.say("Open Paint.")
        self.say("Open Notepad.")
        self.hear("Wait.")
        self.done()
        self.assertTrue(p.hold)
        runs = len(self.runs)
        self.buttons("Next")
        self.tell("Show numbers")
        self.tell("One")
        self.assertEqual(self.clicked(), ("click", "Next"))
        self.done()
        self.assertEqual(len(self.runs), runs + 1, "the rest waits for “continue”")
        self.assertTrue(p.hold)


class Names(Case):
    def test_several_with_that_name_get_numbers_just_they(self):
        self.buttons("Save", "Open", "Save", "Save")
        self.tell("Click Save.")
        self.assertEqual((len(self.tags()), self.runs), (3, []))
        self.assertIn("Which number", self.spoken[-1])
        self.tell("Two")
        self.assertEqual((self.clicked(), self.steps["y"]), (("click", "Save"), 132))

    def test_right_and_double_click_by_name_also_by_a_part_of_it(self):
        self.buttons("Open", "voice test", "My photos.txt")
        for said, want in (
            ("Right click voice test.", ("right", "voice test")),
            ("Double-click photos", ("double", "My photos.txt")),
        ):
            self.tell(said)
            self.assertEqual(self.clicked(), want)
            self.done()
        self.buttons("a voice test", "the voice test")
        self.tell("Right click voice test")
        self.tell("Two")
        self.assertEqual(self.clicked(), ("right", "the voice test"))

    def test_a_plain_click_on_one_thing_goes_the_way_it_always_went(self):
        self.buttons("Open", "Bold")
        self.tell("Click Bold.", lambda: self.runs)
        self.assertEqual(self.runs, ["Click Bold."])

    def test_what_has_no_such_name_is_left_to_the_plan(self):
        self.buttons("Open")
        self.replies = ["say I can't see that."]
        self.tell("Right click the blue thing", lambda: self.asked)
        self.assertEqual(len(self.asked), 1)

    def test_a_busy_plan_gets_the_words_in_their_order(self):
        self.buttons("Save", "Save")
        self.say("Open Paint.")
        self.assertFalse(self.reach.hear("Click Save"))

    def test_numbers_for_rows_that_somebody_else_found(self):
        self.reach.show([control("Close", 10, 10), control("Close", 300, 10)])
        self.assertEqual(len(self.tags()), 2)
        self.tell("Two")
        self.assertEqual((self.clicked(), self.steps["x"], self.steps["hwnd"]), (("click", "Close"), 340, 42))


class Alike(Case):
    def test_hiding_what_is_not_there(self):
        self.tell("Hide numbers.")
        self.assertEqual((self.asked, self.spoken), ([], ["There are no numbers on the screen."]))

    def test_a_name_with_a_small_word_in_it(self):
        self.buttons("Add to cart", "Add to cart", "Add to cart", "Pay")
        self.tell("Click add to cart.")
        pump(0.4, lambda: self.tags())
        self.assertEqual(len(self.tags()), 3)
        self.assertEqual(self.spoken, ["I see several. Which number?"])

    def test_a_mistake_in_the_search_is_told(self):
        """An error there left the person without a word."""
        self.buttons("Save")
        with patch.object(reach, "called", side_effect=KeyError("x")), patch.object(reach, "record"):
            self.tell("Click save.")
            pump(0.4, lambda: self.spoken)
        self.assertEqual(self.spoken, ["That did not work. Please say it again."])


class Grid(Case):
    def test_digits_as_the_ear_writes_them(self):
        for word, n in (("hate", "8"), ("ate", "8"), ("free", "3"), ("fife", "5"), ("won", "1")):
            self.assertEqual(reach.digits(word), n)
        self.assertFalse(reach.digits("nein"), "it may be a German no")

    def setUp(self):
        super().setUp()
        self.controls[42] = [control("Text", 0, 40, 900, 500, 50030)]

    def middle(self):
        """Where a click would go now."""
        self.tell("Click")
        where = self.steps["x"], self.steps["y"]
        self.done()
        return where

    def test_words_that_were_heard_as_one(self):
        self.tell("Showgrid.")
        self.assertIsNotNone(self.reach.area)
        self.tell("Hidegrid.")
        self.assertIsNone(self.reach.area)
        self.buttons("a")
        self.tell("Shownumbers.")
        self.assertEqual(len(self.tags()), 1)
        self.assertEqual(self.asked, [])

    def test_the_fields_lie_like_on_a_phone_and_leave_no_gap(self):
        whole = (0, 0, 1920, 1080)
        self.assertEqual(
            [reach.cell(whole, str(n)) for n in (1, 3, 5, 9)],
            [(0, 0, 640, 360), (1280, 0, 1920, 360), (640, 360, 1280, 720), (1280, 720, 1920, 1080)],
        )
        self.assertEqual(reach.cell(whole, ""), whole)
        for area in (whole, (-2560, -200, 0, 1240), (1920, 0, 5360, 1441)):
            for digits in ("", "5", "19", "991"):
                outer = reach.cell(area, digits)
                fields = [reach.cell(area, digits + str(n)) for n in range(1, 10)]
                self.assertEqual(
                    sum((r - l) * (b - t) for l, t, r, b in fields), (outer[2] - outer[0]) * (outer[3] - outer[1])
                )
                self.assertEqual((fields[0][:2], fields[8][2:]), (outer[:2], outer[2:]))

    def test_digits_go_deeper_and_undo_goes_back(self):
        self.tell("Mouse grid.")
        self.assertEqual(sorted(self.tags()), list("123456789"))
        for said in ("Five.", "Three"):
            self.tell(said)
        self.tell("Undo that.")
        self.assertEqual(self.middle(), (960, 540))
        self.assertEqual((self.reach.boards, self.asked), ([], []))

    def test_several_digits_at_once(self):
        want = tuple((a + b) // 2 for a, b in zip(reach.cell(SCREEN[0], "53")[:2], reach.cell(SCREEN[0], "53")[2:]))
        for said in (
            ["Mouse grid five three"],
            ["Show grid", "Five three."],
            ["Show the grid.", "53"],
            ["Mouse-grid 5, 3"],
            ["Grid", "Fifty-three"],
        ):
            for words in said:
                self.tell(words)
            self.assertEqual(self.middle(), want, said)

    def test_click_double_and_right(self):
        for said, how in (
            ("Click.", "click"),
            ("Double click", "double"),
            ("Right-click.", "right"),
            ("Move the mouse there", "move"),
        ):
            self.tell("Show grid")
            self.tell(said)
            self.assertEqual(self.steps["how"], how)
            self.done()
        self.tell("Show grid")
        self.tell("Click five")
        self.assertEqual((self.steps["x"], self.steps["y"]), (960, 540))

    def test_it_ends_where_it_gets_too_small_to_see(self):
        self.tell("Show grid")
        for _ in range(9):
            self.tell("Five")
        l, t, r, b = self.reach.field()
        self.assertGreaterEqual(b - t, 8)
        self.assertIn("Say “click”", self.spoken[-1])

    def test_a_field_that_does_not_exist(self):
        self.tell("Show grid")
        self.tell("Ten")
        self.assertEqual(self.reach.field(), SCREEN[0])
        self.assertIn("no such field", self.spoken[-1])

    def test_other_monitors(self):
        self.monitors = [((-2560, 0, 0, 1440), 1.5), SCREEN]
        self.tell("Show grid")
        self.assertEqual(self.reach.field(), SCREEN[0], "where the window in front is")
        for said, field in (
            ("Grid on screen one", (-2560, 0, 0, 1440)),
            ("Show the grid on the second screen", SCREEN[0]),
            ("Show grid on the other screen", (-2560, 0, 0, 1440)),
        ):
            self.tell(said)
            self.assertEqual(self.reach.field(), field, said)
        self.tell("Grid on screen three")
        self.assertIn("2 screens", self.spoken[-1])

    def test_a_click_on_a_pay_button_is_asked_about_too(self):
        self.front = wu.Window(42, "Shop", "fixture", 218, "notepad.exe", (0, 0, 1920, 1080))
        self.controls[42] = [control("Pay now", 800, 500, 300, 80)]
        self.tell("Show grid")
        self.tell("Click five")
        self.assertIsNone(self.steps)
        self.assertIn("Pay now", self.spoken[-1])
        self.tell("Yes, pay")
        self.assertEqual(
            [self.steps[key] for key in ("how", "x", "title")],
            ["click", 960, "Pay now"],
            "it is looked for once more before the click",
        )

    def test_hide_and_stop(self):
        for word in ("Hide grid", "Hide the grid", "Close the grid", "Stop"):
            self.tell("Show grid")
            self.tell(word)
            self.assertEqual(self.reach.boards, [], word)


class Drag(Case):
    def ends(self):
        return [(self.steps[end]["x"], self.steps[end]["y"]) for end in ("start", "end")]

    def test_by_name(self):
        self.controls[42] = [
            control("voice test.txt", 10, 100, 100, 100, ROW),
            control("Documents", 300, 100, 100, 100, ROW),
        ]
        self.tell("Drag voice test to Documents.")
        self.assertEqual((self.steps["kind"], self.ends()), ("drag", [(60, 150), (350, 150)]))

    def test_a_row_of_the_file_list_is_taken_by_its_name(self):
        self.front = wu.Window(42, "Files", "CabinetWClass", 218, "explorer.exe", (0, 0, 900, 600))
        self.controls[42] = [
            control("voice test.txt", 200, 100, 600, 24, ROW),
            control("Documents", 200, 124, 600, 24, ROW),
        ]
        self.tell("Drag voice test to Documents")
        self.assertLess(self.ends()[0][0], 260, "further right only a frame would be drawn")

    def test_with_numbers(self):
        self.buttons("a", "b", "c")
        for said in ("Drag one to three", "Drag 1 to 3", "Drag number one to number three."):
            self.tell("Show numbers")
            self.tell(said)
            self.assertEqual(self.ends(), [(140, 52), (140, 132)], said)
            self.done()
        self.tell("Show numbers")
        self.tell("Drag two to two")
        self.assertEqual(self.ends()[0], self.ends()[1])

    def test_what_it_cannot_find_gets_numbers(self):
        self.buttons("a", "voice test")
        self.tell("Drag voice test to Documents")
        self.assertEqual((len(self.tags()), self.runs), (2, []))
        self.assertIn("Documents", self.spoken[-1])

    def test_with_the_grid(self):
        self.controls[42] = [control("Text", 0, 40, 900, 500, 50030)]
        self.tell("Mouse grid one")
        self.tell("Mark")
        self.assertEqual(self.reach.field(), SCREEN[0], "it starts again for the second place")
        self.tell("Nine")
        self.tell("Drag")
        self.assertEqual((self.steps["kind"], self.ends()), ("drag", [(320, 180), (1600, 900)]))
        self.done()
        self.tell("Show grid")
        self.tell("Drag")
        self.assertIn("“mark”", self.spoken[-1])

    def test_with_the_grid_in_a_window_that_lists_nothing(self):
        self.controls[42] = []
        for text in ("Mouse grid one", "Mark", "Nine", "Drag"):
            self.tell(text)
        self.assertEqual((self.steps["kind"], self.ends()), ("drag", [(320, 180), (1600, 900)]))

    def test_from_a_number_to_a_place_in_the_grid(self):
        self.buttons("a", "b")
        self.tell("Show numbers")
        self.tell("Mark two")
        self.tell("Mouse grid nine")
        self.tell("Drag here")
        self.assertEqual(self.ends(), [(140, 92), (1600, 900)])

    def test_the_bin_is_asked_about(self):
        self.controls[42] = [
            control("voice test.txt", 10, 100, 100, 100, ROW),
            control("Recycle Bin", 300, 100, 100, 100, ROW),
        ]
        self.tell("Drag voice test to Recycle Bin")
        self.assertIsNone(self.steps)
        self.assertIn("Shall I?", self.spoken[-1])
        self.tell("Yes")
        self.assertEqual(self.steps["kind"], "drag")

    def test_moving_a_window_stays_what_it_was(self):
        self.assertFalse(self.reach.hear("Drag Notepad to the other monitor"))


class Rolling(Case):
    def told(self):
        return [t["text"] for t in d.task.told if t["cmd"] == "reply"]

    def test_words_while_it_runs(self):
        self.tell("Start scrolling down.")
        self.assertEqual(
            (self.steps["kind"], self.steps["way"], self.steps["x"], self.steps["y"]), ("roll", "down", 450, 300)
        )
        for said in ("Faster.", "Slower", "Slow down", "Wait.", "Continue", "Start scrolling up"):
            self.tell(said)
        self.assertEqual(self.told(), ["faster", "slower", "slower", "hold", "go", "up"])
        self.assertEqual(self.asked, [])
        self.tell("Stop scrolling.")
        self.assertEqual(self.told()[-1], "stop")

    def test_stop(self):
        self.tell("Start scrolling")
        task = d.task
        self.tell("Stop.")
        self.assertIn(dict(cmd="stop"), task.told)
        self.assertFalse(self.reach.rolling)
        pump(1.2)
        self.assertNotIn("Stopping…", self.spoken, "“Stopped.” is enough")

    def test_another_command_ends_it_and_is_done(self):
        self.tell("Start scrolling down")
        self.tell("Open Paint.")
        self.assertEqual(self.told(), ["stop"])
        self.done()
        self.assertEqual(self.runs[-1], "Open Paint.")

    def test_talk_in_the_room_does_not_end_it(self):
        self.tell("Start scrolling down")
        self.replies = ["none"]
        self.tell("The kettle is on.")
        self.assertEqual(self.told(), [])

    def test_the_end_of_the_page_is_said(self):
        self.tell("Start scrolling down")
        self.done(summary="This is the end.", say=True)
        self.assertEqual(self.spoken, ["This is the end."])

    def test_numbers_after_scrolling(self):
        self.buttons("a")
        self.tell("Start scrolling down")
        self.hear("Show numbers")
        self.done()
        pump(0.6, lambda: self.tags())
        self.assertEqual(len(self.tags()), 1)


class Held(Case):
    def test_it_is_remembered_and_added_to_keys(self):
        self.tell("Hold shift.")
        self.assertEqual(self.runs, [], "nothing is pressed")
        self.assertIn("Shift", self.pill())
        self.tell("Press right three times.")
        self.assertEqual(self.runs[-1], ("press", "shift+right x3"))
        self.done()
        self.tell("Release shift.")
        self.assertEqual(self.pill(), "")
        self.assertFalse(self.reach.hear("Press right three times"))

    def pill(self):
        """The keys that the pill shows as held."""
        return d.pill.held if d.pill.held and d.pill.words.startswith(d.pill.held) else ""

    def test_and_to_clicks(self):
        self.buttons("Bold", "Italic", "Underline")
        self.tell("Hold down the control key")
        for said in ("One", "Three"):
            self.tell("Show numbers")
            self.tell(said)
            self.assertEqual(self.steps["hold"], ["ctrl"])
            self.done()
        self.tell("Click italic")
        self.assertEqual((self.clicked(), self.steps["hold"]), (("click", "Italic"), ["ctrl"]))

    def test_a_held_shift_does_not_delete_for_good_unasked(self):
        self.tell("Hold shift")
        self.tell("Press delete")
        self.assertEqual(self.runs, [])
        self.assertIn("for good", self.spoken[-1])
        self.tell("No")
        self.assertEqual(self.runs, [])
        self.tell("Press delete")
        self.tell("Yes, delete")
        self.assertEqual(self.runs[-1], ("press", "shift+delete"))

    def test_two_at_once(self):
        self.tell("Hold control and shift")
        self.tell("Press end")
        self.assertEqual(self.runs[-1], ("press", "ctrl+shift+end"))
        self.done()
        self.tell("Release control")
        self.tell("Press end")
        self.assertEqual(self.runs[-1], ("press", "shift+end"))
        self.done()
        self.tell("Release everything")
        self.assertEqual(self.reach.held, [])

    def test_stop_and_time_end_it(self):
        self.tell("Hold shift")
        self.hear("Stop")
        self.assertEqual((self.reach.held, self.pill()), ([], ""))
        with patch.object(reach, "HELD", 0.05):
            self.tell("Hold alt")
            pump(0.15)
        self.assertEqual(self.reach.held, [])
        self.assertIn("released", self.spoken[-1])

    def test_forbidden_keys_stay_forbidden(self):
        self.tell("Hold the windows key")
        self.tell("Press R")
        self.assertEqual(self.runs, [])
        self.assertIn("must not", self.spoken[-1])

    def test_a_mode_that_is_on_goes_first(self):
        writing = H.Ear("status", "hold shift")
        writing.on = True
        d.ears.append(writing)
        self.tell("Hold shift")
        self.assertEqual((writing.got, self.reach.held), (["Hold shift"], []), "somebody dictates these words")
        d.ears.remove(writing)

    def test_wait_words_are_not_keys(self):
        for text in ("Hold on", "Hold it", "Hold the meeting on Friday", "Release the notes"):
            self.assertFalse(self.reach.hear(text), text)


class Look(Case):
    """What the user sees: big enough, in high contrast, next to the thing and not on top of it."""

    def check(self, rects, area, scale):
        tags = reach.places(rects, area, scale)
        for n, (tag, rect) in enumerate(zip(tags, rects)):
            self.assertGreaterEqual(tag[0], area[0]), self.assertGreaterEqual(tag[1], area[1])
            self.assertLessEqual(tag[0] + tag[2], area[2]), self.assertLessEqual(tag[1] + tag[3], area[3])
            self.assertLessEqual(touches(tag, rect), 0.5 * rect[2] * rect[3], (scale, rect, tag))
            self.assertGreaterEqual(tag[3], 11 * 96 / 72 * scale, "11 points and more")
        for n, tag in enumerate(tags):
            self.assertFalse(any(touches(tag, other) for other in tags[:n]), (scale, tag))

    def test_places_on_every_scaling(self):
        for scale in (1, 1.5, 2):
            area = -1920, 100, round(-1920 + 1920 * scale), round(100 + 1080 * scale)
            l, t, r, b = area
            s = lambda n: round(n * scale)
            self.check([(l + s(40 * n), t, s(32), s(32)) for n in range(40)], area, scale)  # a toolbar at the edge
            self.check([(l, t + s(24 * n), s(300), s(22)) for n in range(40)], area, scale)  # a list
            self.check(
                [
                    (l, t, s(16), s(16)),
                    (r - s(16), t, s(16), s(16)),
                    (l, b - s(16), s(16), s(16)),
                    (r - s(16), b - s(16), s(16), s(16)),
                ],
                area,
                scale,
            )
            self.check([(l + 10, t + 10, r - l - 20, b - t - 20)], area, scale)  # one big field

    def paint(self, board, scale, ground):
        w, h = (board.area[2] - board.area[0], board.area[3] - board.area[1])
        image = QImage(w, h, QImage.Format_ARGB32)
        image.fill(ground)
        image.setDevicePixelRatio(scale)
        board.resize(round(w / scale), round(h / scale))
        board.render(image)
        return image

    def test_what_is_painted_is_in_the_right_place_and_stands_out(self):
        for scale in (1.0, 1.5, 2.0):
            self.monitors = [((0, 0, 1920, 1080), scale)]
            self.controls[42] = [control("a", 300, 200, 90, 40), control("b", 600, 400, 30, 30)]
            self.tell("Show numbers")
            for ground in ("white", "black"):
                image = self.paint(self.reach.boards[0], scale, ground)
                for tag in self.tags().values():
                    x, y, w, h = (round(n) for n in tag.rect)
                    light = [
                        image.pixelColor(i, j).lightnessF()
                        for i in range(x + 1, x + w - 1)
                        for j in range(y + 1, y + h - 1)
                    ]
                    self.assertGreater(max(light) - min(light), 0.45, (scale, ground))
                    self.assertGreater(sum(n < 0.2 for n in light), 10, "digits")
                self.assertEqual(image.pixelColor(900, 900).name(), image.pixelColor(1500, 900).name())
            self.tell("Hide numbers")

    def test_a_small_field_of_the_grid_is_left_free(self):
        self.tell("Mouse grid five five five five")
        self.assertEqual(sorted(self.tags()), list("123456789"), "the digits stand beside it")
        l, t, r, b = self.reach.field()
        for tag in self.tags().values():
            self.assertEqual(touches(tag.rect, (l, t, r - l, b - t)), 0)
        image = self.paint(self.reach.boards[0], 1.0, "white")
        self.assertEqual(image.pixelColor((l + r) // 2, (t + b) // 2).name(), "#ffffff")

    def test_the_mouse_goes_through_and_no_picture_shows_it(self):
        self.buttons("a")
        self.tell("Show numbers")
        board = self.reach.boards[0]
        flags = board.windowFlags()
        for flag in (
            reach.Qt.WindowTransparentForInput,
            reach.Qt.WindowDoesNotAcceptFocus,
            reach.Qt.WindowStaysOnTopHint,
        ):
            self.assertTrue(flags & flag)
        self.assertTrue(overlay.protect.called)
        self.tell("Hide numbers")
        with patch.object(overlay, "protect", side_effect=RuntimeError):
            self.tell("Show numbers")
        self.assertEqual(self.reach.boards, [])
        self.assertTrue(self.spoken)

    def test_it_does_not_take_long(self):
        rects = [(5 + 60 * (n % 30), 5 + 30 * (n // 30), 50, 18) for n in range(150)]
        began = time.perf_counter()
        reach.places(rects, SCREEN[0], 1)
        self.assertLess(time.perf_counter() - began, 0.5)


if __name__ == "__main__":
    unittest.main()
