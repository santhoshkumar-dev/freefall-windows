"""Two checks for every model: the same useless click is not done again and again, and “done” is compared with what is really there. A pretended window and
a pretended model; nothing is pressed and nothing is sent.

  app/brain/python/python.exe -B tests/benchmark/test_checks.py
"""

import sys
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ffdrive import eyes, listed, uia, winutil
from ffdrive.listed import BUTTON, DOC, EDIT, IMAGE, LINK, MENU as ENTRY, ROW, SLIDER, TAB, TEXT


def row(kind, title, x=0, y=0, **more):
    return dict(
        dict(
            kind=kind,
            title=title,
            rect=(x, y, 120, 30),
            selected=False,
            enabled=True,
            value="",
            above="",
            more=[],
            id="",
            help="",
        ),
        **more,
    )


class Ear:
    def __init__(self):
        self.talking = self.speaking = False
        self.words, self.heard, self.cv = [], 0, threading.Condition()

    def wait(self, s):
        with self.cv:
            self.cv.wait(s)

    def later(self, token, timeout=6):
        return ""

    def taken(self):
        words, self.words = self.words, []
        return words


class World:
    """A browser with some controls and tabs. `act(name)` is what a click there does, `ticks`: a song plays, and its clock goes on whenever somebody looks."""

    def __init__(self, rows, tabs=("Page",), act=lambda world, name: None, ticks=False, moves=False):
        self.rows, self.open, self.act, self.ticks, self.moves = rows, list(tabs), act, ticks, moves
        self.done, self.clock, self.square, self.follows, self.at = [], 0, 0, True, "https://example.com/"
        self.win = NS(
            hwnd=1,
            pid=9,
            exe="msedge.exe",
            title="Page - Edge",
            app="Edge",
            rect=(0, 0, 1000, 800),
            cls="Chrome_WidgetWin_1",
        )

    def seen(self):
        self.clock += self.ticks
        playing = (
            [
                row(TEXT, f"0:{self.clock % 60:02d} / 2:15", 0, 700),
                row(SLIDER, "Seek slider", 200, 700, value=str(self.clock)),
            ]
            if self.ticks
            else []
        )
        return (
            [dict(r) for r in self.rows] + playing + [row(TAB, title, 130 * n, 0) for n, title in enumerate(self.open)]
        )

    def shot(self):
        self.square = (self.square + self.moves) % 9
        image = Image.new("L", eyes.SMALL, 200)
        ImageDraw.Draw(image).rectangle((10 + self.square * 12, 40, 30 + self.square * 12, 70), fill=20)
        return image


class Pretend(eyes.Eyes):
    def window(self, tries=5):
        return self.world.win

    def read(self, win):
        return self.world.seen()

    def windows(self):
        return {1}

    def window_of(self, hwnd):
        return self.world.win if hwnd == 1 else None

    def tabs(self, win):
        assert win.pid and win.exe and win.rect, "whoever reads the tabs needs a whole window"
        return [(title, not n) for n, title in enumerate(self.world.open)]

    def playing(self):
        return ""

    def others(self, win):
        return []

    def awake(self, win):
        pass

    def changed(self, before, timeout=1.2):
        return super().changed(before, min(timeout, 0.15))  # nothing is slow here

    def page_address(self, win):
        return self.world.at

    def follow(self, win, row):
        self.world.done.append(("follow", row["title"]))
        self.world.act(self.world, row["title"])
        return self.world.follows

    def visit(self, url):
        self.world.done.append(("visit", url))
        self.world.rows = [row(TEXT, "Another page")]
        return 'the browser shows "Another page"', True

    def same_there(self, at, reach=20):
        return True

    def refuses(self, win, rows):
        return False

    def strayed(self, doing):
        return False

    def focused(self, wait=0.0):
        return "", ""

    def doubt(self, claim):
        return ""

    def picture(self, win, rows):
        self.size = 1000, 800
        return b"\xff\xd8", 1.0

    def tap(self, win, point, how="click", still=None):
        x, y = point
        hit = next(
            r["title"]
            for r in reversed(self.world.rows)
            if r["rect"][0] <= x < r["rect"][0] + r["rect"][2] and r["rect"][1] <= y < r["rect"][1] + r["rect"][3]
        )
        self.world.done.append(hit)
        self.world.act(self.world, hit)
        return dict(ok=True)


def run(world, task, *answers, last="stuck: nothing more"):
    asked, answers = [], list(answers)

    def ask(text, use="see", jpeg=None, effort="", timeout=90, parts=None):
        asked.append((use, text))
        return "It did not work." if use == "explain" else answers.pop(0) if answers else last

    with patch.object(eyes, "glance", lambda rect: world.shot()):
        one = type("One", (Pretend,), dict(world=world))(
            lambda *_, **more: None,
            lambda: False,
            ear=Ear(),
            ask=ask,
            confirm=lambda *_: True,
            apps=["msedge.exe"],
            task=task,
        )
        result = one.work(40)
    return result, [text for use, text in asked if use == "see"]


BUTTONS = [row(BUTTON, name, 200 * n, 200) for n, name in enumerate(("Avatar", "Search", "Home", "Queue"))]
MENU = [row(LINK, "History", 0, 400), row(LINK, "Settings", 200, 400)]


def toggles(world, name):
    if name == "Avatar":
        world.rows = BUTTONS if len(world.rows) > 4 else BUTTONS + MENU


class Useless(unittest.TestCase):
    def test_the_clock_of_a_song_is_no_effect(self):
        def rows(clock, slide, *more):
            return [
                row(BUTTON, "Avatar"),
                row(TEXT, clock, 0, 700),
                row(SLIDER, "Seek slider", 200, 700, value=slide),
                *more,
            ]

        self.assertTrue(listed.only_a_clock(rows("0:04 / 2:15", "4"), rows("0:05 / 2:15", "5")))
        self.assertFalse(
            listed.only_a_clock(rows("0:04 / 2:15", "4"), rows("0:05 / 2:15", "5", row(LINK, "History", 0, 400)))
        )
        self.assertFalse(
            listed.only_a_clock(rows("0:04 / 2:15", "4"), rows("0:04 / 2:15", "90")),
            "no clock went on, so somebody has moved it",
        )
        two = (
            [row(TEXT, "0:04", 0, 700), row(TEXT, "2:15", 90, 700)],
            [row(TEXT, "0:05", 0, 700), row(TEXT, "2:15", 90, 700)],
        )
        self.assertTrue(listed.only_a_clock(*two), "how far it is, and how long it takes")
        day = [[row(TEXT, f"{hour + later}:00", 0, 60 * hour) for hour in range(8)] for later in (0, 1)]
        self.assertFalse(listed.only_a_clock(*day), "a calendar was scrolled")

    def test_a_click_that_does_nothing_while_a_song_plays(self):
        """“Open Credit”, 26 December 2026: the same menu button again and again, until the user said something else."""
        for moves in (0, 1):
            world = World(BUTTONS, ticks=True, moves=moves)
            result, asked = run(world, "Open Credit", last="click Avatar\nlook")
            self.assertEqual(result["status"], "failed")
            self.assertLessEqual(world.done.count("Avatar"), 3, world.done)
            self.assertLessEqual(len(asked), 6)
            self.assertIn("led nowhere", asked[-1])

    def test_a_menu_that_only_opens_and_closes(self):
        world = World(BUTTONS, act=toggles, ticks=True)
        result, asked = run(world, "Open Credit", last="click Avatar")
        self.assertEqual(result["status"], "failed")
        self.assertLessEqual(len(world.done), 6, "opened and closed, and then the same screens come again")

    def test_another_way_after_the_hint_works(self):
        def act(world, name):
            if name == "Search":
                world.rows = [*BUTTONS, row(TEXT, "Results", 0, 500)]

        world = World(BUTTONS, act=act, ticks=True)
        result, _ = run(
            world, "look for it", "click Avatar", "click Avatar", "click Search", "done: The results are there."
        )
        self.assertEqual((result["status"], world.done), ("done", ["Avatar", "Avatar", "Search"]))
        self.assertNotIn(
            "worked, only slowly",
            "".join(run(World(BUTTONS, ticks=True), "look for it", *["click Avatar"] * 2)[1]),
            "the clock went on, and nothing else",
        )

    def test_what_helps_may_be_done_as_often_as_needed(self):
        def more(world, name):
            world.rows = [r for r in world.rows if r["kind"] != TEXT] + [
                row(TEXT, f"Quantity {len(world.done) + 1}", 0, 500)
            ]

        world = World(
            [row(BUTTON, "Plus"), row(BUTTON, "Minus", 200), row(BUTTON, "Buy", 400), row(TEXT, "Quantity 1", 0, 500)],
            act=more,
            ticks=True,
        )
        result, _ = run(world, "make it eight", *["click Plus"] * 7, "done: The quantity is 8.")
        self.assertEqual((result["status"], len(world.done)), ("done", 7))


def two_pages(world, name):
    """Two tabs. A number on each of them is another one every time."""
    if name in ("Billing", "Ultra-fast"):
        world.done_ = getattr(world, "done_", 0) + 1
        world.win.title = f"{name} - Edge"
        world.rows = PAGES + [
            row(TEXT, f"{name} {what} {world.done_ * n}", 0, 300 + 40 * n)
            for n, what in enumerate(("tokens", "cents", "questions", "hours", "models"), 1)
        ]


PAGES = [row(BUTTON, "Billing"), row(BUTTON, "Ultra-fast", 200), row(BUTTON, "Home", 400), row(BUTTON, "Help", 600)]


class Circles(unittest.TestCase):
    def test_from_one_tab_to_the_other_and_back(self):
        """“Check if caching is working”, 26 December 2026: two tabs in turn, more than fifteen times."""
        for moves in (0, 1):
            world = World(PAGES, act=two_pages, moves=moves)
            result, asked = run(world, "check if caching is working", *["click Billing", "click Ultra-fast"] * 9)
            self.assertEqual(result["status"], "failed")
            self.assertLessEqual(
                len(world.done), 5, world.done
            )  # four until it shows, and one that may be the way to where it reads
            self.assertIn("in circles", asked[-1])

    def test_three_in_turn(self):
        def act(world, name):
            world.win.title = f"{name} - Edge"

        world = World(PAGES, act=act)
        result, _ = run(world, "look around", *["click Billing", "click Ultra-fast", "click Help"] * 6)
        self.assertEqual((result["status"], len(world.done) < 9), ("failed", True))

    def test_whoever_finds_another_way_goes_on(self):
        world = World(PAGES, act=two_pages)
        result, _ = run(
            world,
            "check it",
            "click Billing",
            "click Ultra-fast",
            "click Billing",
            "click Ultra-fast",
            "click Home",
            "done: It works.",
        )
        self.assertEqual(result["status"], "done")

    def test_the_same_two_buttons_on_new_pages_are_work(self):
        def next_post(world, name):
            world.count = getattr(world, "count", 0) + (name == "Next")
            world.rows = [
                row(BUTTON, "Like"),
                row(BUTTON, "Next", 200),
                *(
                    row(TEXT, f"{word} {'abcdefghij'[world.count]}{'klmnopqrst'[world.count]}", 0, 200 + 40 * n)
                    for n, word in enumerate(("Title", "Author", "Text", "Place", "Mood", "End"))
                ),
            ]

        world = World([row(BUTTON, "Like"), row(BUTTON, "Next", 200)], act=next_post)
        result, _ = run(
            world, "like the next six posts", *["click Like", "click Next"] * 6, "done: Six posts are liked."
        )
        self.assertEqual((result["status"], len(world.done)), ("done", 12))

    def test_reading_on_both_is_no_circle(self):
        world = World(PAGES, act=two_pages)
        with patch.object(
            Pretend,
            "on_read",
            lambda self, order: self.story.append(f"read {order.text}: something") or eyes.AGAIN,
            create=True,
        ):
            result, _ = run(
                world,
                "compare them",
                *["click Billing", "read: the price", "click Ultra-fast", "read: the speed"] * 3,
                "done: Both are fine.",
            )
        self.assertEqual(result["status"], "done")


class New(unittest.TestCase):
    """What is said while a task runs."""

    def test_the_words_said_last_are_what_done_is_compared_with(self):
        world = World(PAGES, act=two_pages)
        one = type("One", (Pretend,), dict(world=world))(
            lambda *_, **more: None,
            lambda: False,
            ear=Ear(),
            ask=None,
            confirm=None,
            apps=["msedge.exe"],
            task="Check if caching is working.",
        )
        self.assertEqual(one.words(), "Check if caching is working.")
        one.ear.words = ["Now go to cloud."]
        one.listen()
        one.lately = []  # the model has had them
        self.assertEqual(one.words(), "Now go to cloud.")

    def test_something_new_ends_what_was_before(self):
        world = World(PAGES, act=two_pages)
        one = type("One", (Pretend,), dict(world=world))(
            lambda *_, **more: None,
            lambda: False,
            ear=Ear(),
            ask=None,
            confirm=None,
            apps=["msedge.exe"],
            task="Check if caching is working.",
        )
        one.ear.words = ["Now go to cloud."]
        one.listen()
        self.assertIn("is over", one.story[-1])
        self.assertIn("Now go to cloud.", one.story[-1])
        one.ear.words = []
        size = len(one.story)
        one.listen()
        self.assertEqual(len(one.story), size, "a noise is nothing new")


def closes(keeps):
    def act(world, name):
        if name == "Close other tabs":
            world.open = [title for title in world.open if keeps in title]
            world.win.title = f"{world.open[0]} - Edge"
        elif name == "Reopen":
            world.open = [*world.open, "YouTube Music"]

    return act


class Done(unittest.TestCase):
    TABS = "YouTube Music", "Mail", "News", "New tab"
    MENU = [row(BUTTON, name, 200 * n, 200) for n, name in enumerate(("Close other tabs", "Refresh", "Reopen", "Pin"))]
    CLAIM = "done: All tabs except YouTube Music are closed."

    def test_the_wrong_tabs_were_closed(self):
        """“Close all the tabs other than YouTube”, 26 December 2026: the empty one was left, and the answer said that all was well."""
        for task in (
            "Close all the tabs other than YouTube machine",
            "close every tab except YouTube Music",
            "close the other tabs but keep YouTube open",
        ):
            world = World(self.MENU, self.TABS, closes("New tab"))
            result, asked = run(world, task, "click Close other tabs\n" + self.CLAIM, last=self.CLAIM)
            self.assertNotEqual(result["status"], "done", task)
            self.assertIn("YouTube Music", result["summary"])
            self.assertIn("closed", result["summary"])
            self.assertIn("ctrl+shift+t", asked[1])
            self.assertLessEqual(len(asked), 4)

    def test_it_is_put_right(self):
        world = World(self.MENU, self.TABS, closes("New tab"))
        result, asked = run(
            world,
            "Close all the tabs other than YouTube",
            "click Close other tabs\n" + self.CLAIM,
            "click Reopen",
            "done: Only YouTube Music and an empty tab are open.",
        )
        self.assertEqual((result["status"], len(asked)), ("done", 3))

    def test_the_right_ones_cost_no_question_more(self):
        world = World(self.MENU, self.TABS, closes("YouTube"))
        result, asked = run(
            world, "Close all the tabs other than YouTube", "click Close other tabs\n" + self.CLAIM, self.CLAIM
        )
        self.assertEqual((result["status"], len(asked)), ("done", 2))
        self.assertIn('"Mail"', asked[1])
        self.assertIn(
            "Close all the tabs other than YouTube",
            asked[1].partition("That is carried out")[2],
            "it is compared with the words of the user",
        )

    def test_all_but_the_one_in_front(self):
        world = World(self.MENU, self.TABS, closes("Mail"))
        result, _ = run(
            world, "close all tabs except this one", "click Close other tabs\n" + self.CLAIM, last=self.CLAIM
        )
        self.assertNotEqual(result["status"], "done")
        world = World(self.MENU, self.TABS, closes("YouTube"))
        self.assertEqual(
            run(world, "close all tabs except this one", "click Close other tabs\n" + self.CLAIM, last=self.CLAIM)[0][
                "status"
            ],
            "done",
        )

    def test_what_closes_nothing_is_not_compared(self):
        def act(world, name):
            world.rows = [*self.MENU, row(TEXT, "Fresh news", 0, 500)]

        world = World(self.MENU, self.TABS, act)
        with patch.object(Pretend, "shut_by_it", side_effect=AssertionError("nobody asked for that")):
            result, asked = run(world, "refresh the list", "click Refresh", "done: The list is fresh.")
        self.assertEqual((result["status"], len(asked)), ("done", 2))
        self.assertNotIn("ctrl+shift+t", asked[1])


class Opened(unittest.TestCase):
    def test_a_picture_on_top_is_no_other_page(self):
        """“You are opening an image, you are not opening the post”, 26 December 2026."""

        def picture(world, name):
            world.rows = [*BUTTONS, row(BUTTON, "Close lightbox", 800, 20)]

        def page(world, name):
            world.rows, world.at = [row(TEXT, "All of the post")], "https://example.com/post"

        for act, task, told in (
            (picture, "Go to the 1st post", True),
            (page, "Go to the 1st post", False),
            (picture, "like the picture", False),
        ):
            _, asked = run(World(BUTTONS, act=act), task, "click Queue\ndone: It is open.", "done: It is open.")
            self.assertEqual("The address of the page is still the same" in asked[1], told, task)


class Before(unittest.TestCase):
    """The screen is looked at while the user still speaks. That look counts only when all of it is still so."""

    def setUp(self):
        self.win = NS(hwnd=5, title="Page - Edge", rect=(0, 0, 1000, 800), exe="msedge.exe", app="Edge", pid=9)
        self.front, self.square, self.looks, self.told = self.win, 0, 0, []
        test = self

        class Looker(eyes.Eyes):
            def look(self):
                test.looks += 1
                self.shot, self.loading = test.shot(), False
                return test.win, [row(BUTTON, "Home", 0, 200)]

            def picture(self, win, rows):
                self.size = 1000, 800
                return b"picture", 1.0

        for one in (
            patch.object(eyes, "Eyes", Looker),
            patch.object(eyes, "glance", lambda rect: self.shot()),
            patch.object(eyes, "READY", None),
            patch.object(winutil, "foreground", lambda: self.front),
            patch.object(winutil.user32, "IsHungAppWindow", lambda hwnd: 0),
            patch("ffdrive.names.usable", lambda *_, **__: True),
        ):
            one.start()
            self.addCleanup(one.stop)

    def shot(self):
        image = Image.new("L", eyes.SMALL, 200)
        ImageDraw.Draw(image).rectangle((10 + self.square * 12, 40, 30 + self.square * 12, 70), fill=20)
        return image

    def ready(self):
        """What the task makes of it: (whether it is used, the code in the log)."""
        self.told.clear()
        one = eyes.Eyes(
            lambda kind, **more: self.told.append(more.get("code")),
            lambda: False,
            ear=Ear(),
            ask=None,
            confirm=None,
            apps=(),
            task="Click Home",
        )
        return bool(one.prepared()), self.told[-1]

    def test_the_log_says_why_a_look_was_not_used(self):
        self.assertEqual(self.ready(), (False, "none"))
        eyes.prepare(1)
        self.assertEqual(self.ready(), (True, "used"))
        eyes.prepare(1)
        self.square = 3
        self.assertEqual(self.ready(), (False, "changed"))
        eyes.prepare(1)
        self.front = NS(**{**vars(self.win), "title": "Another page - Edge"})
        self.assertEqual(self.ready(), (False, "window"))

    def test_at_a_pause_it_looks_again_only_when_something_changed(self):
        eyes.prepare(1)
        eyes.prepare(1, again=True)
        self.assertEqual(self.looks, 1, "all of it is still so")
        self.square = 3
        eyes.prepare(1, again=True)
        self.assertEqual((self.looks, self.ready()), (2, (True, "used")))

    def test_at_a_pause_it_looks_when_there_was_no_look_yet(self):
        eyes.prepare(1, again=True)
        self.assertEqual((self.looks, self.ready()), (1, (True, "used")))


class Hidden(unittest.TestCase):
    """“Coimbatore” in a list of cities, 26 December 2026: only its upper edge could be seen, and the click went to the page behind the list, four times."""

    def go(self, scrolls=True, presses=True, over=True):
        city = row(ROW, "Coimbatore", 40, 283)
        world, did = (
            World(
                [row(ROW, "Vijayawada", 40, 151), city, row(BUTTON, "Search", 400, 100), row(BUTTON, "Clear", 600, 100)]
            ),
            [],
        )

        def at(win, x, y):
            hit = next(
                (
                    r
                    for r in world.rows
                    if r["rect"][0] <= x < r["rect"][0] + 120 and r["rect"][1] <= y < r["rect"][1] + 30
                ),
                None,
            )
            if hit and not (over and hit["title"] == "Coimbatore" and hit["rect"][1] > 260):
                return dict(title=hit["title"], kind=hit["kind"], rect=hit["rect"])
            return dict(title="Adverts of buses", kind=50020, rect=(42, 290, 300, 17))

        def into_view(win, kind, title, rect):
            did.append(("scrolled to", title))
            if scrolls:
                city["rect"] = (40, 200, 120, 30)
            return True

        def press(win, kind, title, rect):
            did.append(("pressed", title))
            if presses:
                world.rows = [row(TEXT, "From Coimbatore")]
            return presses

        def act(world, name):
            world.rows = [row(TEXT, f"From {name}")]

        world.act = act
        with patch.object(uia, "at", at), patch.object(uia, "into_view", into_view), patch.object(uia, "press", press):
            result, _ = run(world, "from Coimbatore", "click Coimbatore #2", "done: From Coimbatore is chosen.")
        return result["status"], did, world.done

    def test_it_is_scrolled_to_and_then_clicked(self):
        self.assertEqual(self.go(), ("done", [("scrolled to", "Coimbatore")], ["Coimbatore"]))

    def test_what_still_lies_under_something_is_pressed_itself(self):
        self.assertEqual(
            self.go(scrolls=False), ("done", [("scrolled to", "Coimbatore"), ("pressed", "Coimbatore")], [])
        )

    def test_what_can_be_seen_is_just_clicked(self):
        self.assertEqual(self.go(over=False), ("done", [], ["Coimbatore"]))

    def test_when_nothing_helps_it_is_clicked_as_before(self):
        self.assertEqual(self.go(scrolls=False, presses=False)[2], ["Coimbatore"])

    def test_parts_of_a_control_are_the_control(self):
        one = Pretend.__new__(Pretend)
        button = row(BUTTON, "Send message", 100, 100)
        for title, kind, rect, hidden in (
            ("Send", TEXT, (110, 105, 40, 20), False),
            ("", IMAGE, (104, 104, 20, 20), False),
            ("Send message now", LINK, (0, 0, 900, 300), False),
            ("Advert", TEXT, (0, 90, 900, 60), True),
            ("", DOC, (0, 0, 1000, 800), True),
        ):
            with patch.object(uia, "at", lambda *_: dict(title=title, kind=kind, rect=rect)):
                self.assertEqual(one.hidden(NS(cls="Chrome_WidgetWin_1"), button, (160, 115)), hidden, title)
        for answer in (dict(return_value=None), dict(side_effect=OSError("it does not answer"))):
            with patch.object(uia, "at", **answer):
                self.assertFalse(
                    one.hidden(NS(cls="Chrome_WidgetWin_1"), button, (160, 115)), "nobody knows, so it is as before"
                )


class Phone(unittest.TestCase):
    """A number with nine digits was typed, and “Send OTP” pressed, 26 December 2026."""

    def test_how_many_digits_it_has(self):
        for number, country, there in (
            ("987650012", "IN", 9),
            ("98765 0012", "IN", 9),
            ("9876500123", "IN", 0),
            ("+91 98765 00123", "IN", 0),
            ("919876500123", "IN", 0),
            ("09876500123", "IN", 0),
            ("+91987650012", "IN", 9),
            ("98765001234", "IN", 11),
            ("+4915112345678", "IN", 0),
            ("987650012", "DE", 0),
            ("987650012", "", 0),
            ("5550123", "US", 7),
            ("482913", "IN", 6),
            ("12", "IN", 0),
            ("hello", "IN", 0),
        ):
            self.assertEqual(eyes.wrong_length(number, country), there, (number, country))

    def go(self, text, field="Enter number here", more="Send OTP", country="IN"):
        fields = [
            row(EDIT, field, 0, 100),
            row(BUTTON, more, 200, 100),
            row(BUTTON, "Help", 400, 100),
            row(LINK, "Terms", 600, 100),
        ]
        world = World(fields)
        typed = []
        with (
            patch.object(Pretend, "fill", lambda self, win, r, text, replace: typed.append(text) or True, create=True),
            patch.object(Pretend, "country", lambda self: country, create=True),
        ):
            result, _ = run(
                world,
                "my number is that",
                f"type {field} #1: {text}\nclick {more} #2\ndone: The code is on its way.",
                "done: The code is on its way.",
            )
        return result, typed, world.done

    def test_too_few_digits_are_asked_for(self):
        result, typed, clicked = self.go("987650012")
        self.assertEqual((result["status"], typed, clicked), ("asked", [], []))
        self.assertIn("9 digits", result["summary"])
        self.assertIn("10", result["summary"])
        self.assertNotIn("98765", result["summary"], "the number itself is not repeated in a log")

    def test_all_else_is_typed(self):
        self.assertEqual(self.go("9876500123")[1], ["9876500123"])
        self.assertEqual(
            self.go("987650012", field="Order number", more="Search")[1], ["987650012"], "that is no phone number"
        )
        self.assertEqual(self.go("987650012", country="DE")[1], ["987650012"], "there they have all lengths")


class Links(unittest.TestCase):
    URL = "https://example.com/post/7"
    PAGE = [
        row(LINK, "The first post", 0, 100, value=URL),
        row(LINK, "Unfollow", 200, 100, value="https://example.com/unfollow"),
        row(BUTTON, "Reply", 400, 100),
        row(BUTTON, "Share", 600, 100),
    ]

    def test_a_link_is_followed_and_not_clicked(self):
        def act(world, name):
            world.rows = [row(TEXT, "All of the post")]

        world = World(self.PAGE, act=act)
        self.assertEqual(
            run(world, "open the first post", "click The first post #1", "done: The post is open.")[0]["status"], "done"
        )
        self.assertEqual(world.done, [("follow", "The first post")])

    def test_a_page_that_does_not_react(self):
        """A result of a search, 25 December 2026: “nothing on the screen changed”, and two more questions."""
        world = World(self.PAGE, ticks=True)
        result, asked = run(
            world, "open the first post", "click The first post #1\ndone: The post is open.", "done: The post is open."
        )
        self.assertEqual(
            (result["status"], world.done, len(asked)), ("done", [("follow", "The first post"), ("visit", self.URL)], 2)
        )
        self.assertIn("the address of the link was opened", asked[1])

    def test_when_it_cannot_be_followed_it_is_clicked(self):
        world = World(self.PAGE)
        world.follows = False
        run(world, "open the first post", "click The first post #1", "done: ok")
        self.assertEqual(world.done[:2], [("follow", "The first post"), "The first post"])

    def test_what_does_something_is_a_real_click(self):
        world = World(self.PAGE)
        run(world, "unfollow them", "click Unfollow #2", "click Reply #3")
        self.assertEqual(world.done, ["Unfollow", "Reply"], "its address is never opened by itself")

    def test_the_title_of_a_page_is_no_order(self):
        world = World([row(LINK, "How to delete a post and send it again", 0, 100, value=self.URL), *self.PAGE[1:]])
        one = type("One", (Pretend,), dict(world=world))(
            lambda *_, **more: None,
            lambda: False,
            ear=Ear(),
            ask=None,
            confirm=None,
            apps=["msedge.exe"],
            task="open it",
        )
        one.t = NS(win=world.win, rows=world.rows)
        self.assertFalse(one.risky(world.rows[0]["title"], world.rows[0]))
        self.assertTrue(one.risky("Send", row(BUTTON, "Send")))
        for title in ("Delete this post now", "Buy it now for 5 euros"):
            self.assertEqual(one.leads(world.win, row(LINK, title, value=self.URL)), "", title)

    def test_the_number_of_a_link_in_the_list(self):
        world = World(self.PAGE)
        run(world, "open the first post", "open [link 1]", "done: ok")
        self.assertEqual(world.done, [("visit", self.URL)])


def order(name, n=0, **more):
    return listed.Order("click", n, name=name, **more)


class Names(unittest.TestCase):
    """Which control an answer means."""

    ROWS = [
        row(ROW, "Search or start a new chat"),
        row(ROW, "2 unread messages Asha 😍 4:45 pm See you"),
        row(ROW, "Omar 4:40 pm Asha is here"),
        row(BUTTON, "Don't save"),
        row(BUTTON, "Cancel"),
    ]

    def test_the_line_of_a_chat_says_more_than_the_name(self):
        for n in (2, 0):
            self.assertIs(listed.meant(order("Asha 😍", n), [*self.ROWS[:2], *self.ROWS[3:]]), self.ROWS[1])
        self.assertIs(listed.meant(order("Asha", 2), self.ROWS), self.ROWS[1])
        self.assertIs(listed.meant(order("Asha", 3), self.ROWS), self.ROWS[2])

    def test_a_button_is_not_what_is_only_a_part_of_it(self):
        self.assertIsNone(listed.meant(order("Save", 4), self.ROWS))
        self.assertIsNone(listed.meant(order("Priya", 2), self.ROWS))
        self.assertIsNone(listed.meant(order("sha 4", 2), self.ROWS), "half a word is no name")


class Edges(unittest.TestCase):
    """A menu that hangs over the edge of its window, and the dialogs of the Explorer."""

    def test_the_last_line_of_a_menu_below_the_window(self):
        win = NS(hwnd=1, rect=(100, 100, 900, 700))
        menu = NS(rect=(300, 500, 600, 1000))
        with patch.object(winutil, "popups", lambda front: [menu]):
            self.assertEqual(eyes.Eyes.around(win, (310, 960, 280, 30)), menu.rect)
            self.assertEqual(eyes.Eyes.around(win, (310, 560, 280, 30)), win.rect)
            self.assertEqual(
                eyes.Eyes.around(win, (10, 960, 80, 30)), win.rect, "nothing is there: it stays with the window"
            )

    def test_every_window_of_the_explorer_with_a_title_bar(self):
        def window(cls, title="Extract Archive", exe="explorer.exe"):
            return NS(hwnd=5, cls=cls, title=title, exe=exe)

        with patch.object(winutil.user32, "GetWindowLongW", lambda hwnd, n: 0x14CF0000):
            self.assertTrue(winutil.folder(window("NativeHWNDHost")))
            self.assertTrue(winutil.folder(window("CabinetWClass", "")))
            for no in (
                window("Progman", "Program Manager"),
                window("Shell_TrayWnd", ""),
                window("XamlExplorerHostIslandWindow", "Task View"),
                window("NativeHWNDHost", ""),
                window("NativeHWNDHost", exe="other.exe"),
                None,
            ):
                self.assertFalse(winutil.folder(no))
        with patch.object(winutil.user32, "GetWindowLongW", lambda hwnd, n: -0x80000000):
            self.assertFalse(winutil.folder(window("SomethingWithoutAFrame")))


class Terminal(unittest.TestCase):
    """Commands are typed into a window that has no field."""

    def world(self, text="PS C:\\>", focus="line"):
        world = World([], act=lambda world, name: None)
        world.win = NS(
            hwnd=1,
            pid=9,
            exe="windowsterminal.exe",
            title="Windows PowerShell",
            app="Terminal",
            rect=(0, 0, 1000, 800),
            cls="CASCADIA_HOSTING_WINDOW_CLASS",
        )
        world.text, world.focus = text, focus
        world.seen = lambda: [
            row(TAB, "Windows PowerShell"),
            row(DOC, "command line", 0, 60, value=world.text, console=True),
        ]
        return world

    def go(self, world, task, *answers, last="stuck: nothing more"):
        typed = []

        def put(one, win, text, newline=(0x0D,)):
            typed.append(text)
            world.text += " " + text

        def hit(one, combo):
            typed.append(combo)
            world.text += "\ninstalled fine\nPS C:\\>"

        with (
            patch.multiple(
                Pretend,
                focused=lambda one, wait=0.0: (
                    world.focus,
                    "the command line" if world.focus == "line" else "Windows PowerShell",
                ),
                put=put,
                hit=hit,
                countdown=lambda *a, **k: None,
                press_on=lambda one, win, row_, how="click": (
                    typed.append("click " + row_["title"]) or setattr(world, "focus", "line") or True
                ),
            ),
            patch("ffdrive.uia.console", lambda win: ((0, 60, 900, 600), world.text)),
        ):
            result, asked = run(world, task, *answers, last=last)
        return result, asked, typed

    def test_a_command_is_typed_and_run_and_its_answer_is_seen(self):
        result, asked, typed = self.go(
            self.world(), "install the tool", "type: tool install\npress enter", "done: The tool is installed."
        )
        self.assertEqual((result["status"], typed), ("done", ["tool install", "enter"]))
        self.assertIn("the command is finished", asked[1])
        self.assertIn("installed fine", asked[1])
        self.assertIn("Commands are typed here", asked[0])

    def test_a_tab_has_the_keyboard(self):
        result, asked, typed = self.go(
            self.world(focus="button"),
            "install the tool",
            "type: tool install\npress enter",
            "done: The tool is installed.",
        )
        self.assertEqual(typed, ["click command line", "tool install", "enter"])

    def test_nothing_is_taken_away_that_nobody_spoke_of(self):
        result, asked, typed = self.go(
            self.world(),
            "install the tool",
            "type: Remove-Item -Recurse C:\\data\npress enter",
            "stuck: That would delete something.",
        )
        self.assertEqual(typed, [])
        self.assertIn("the user did not ask for it", asked[-1] if "Remove-Item" in asked[-1] else "".join(asked))
        result, asked, typed = self.go(
            self.world(),
            "delete the folder old in the terminal",
            "type: rmdir old\npress enter",
            "done: The folder is deleted.",
        )
        self.assertEqual(typed, ["rmdir old", "enter"])

    def test_harmless_commands(self):
        for line in (
            "scoop install ripgrep",
            "git status",
            "npm run format",
            "dir",
            "echo model",
            "Get-ChildItem | Format-Table",
            "cd remove",
        ):
            self.assertIsNone(eyes.DESTROYS.search(line), line)
        for line in (
            "rm -rf x",
            "del a.txt",
            "dir; Remove-Item x",
            "format d:",
            "git reset --hard",
            "scoop uninstall x",
            "shutdown /s",
        ):
            self.assertIsNotNone(eyes.DESTROYS.search(line), line)

    def test_the_prompt(self):
        for text in ("PS C:\\Users\\a>", "a@pc:~$", "C:\\>", "~/code ❯", "root#"):
            self.assertIsNotNone(eyes.PROMPT.search(text), text)
        for text in ("Downloading 45", "Continue? [Y/n]", "Password:"):
            self.assertIsNone(eyes.PROMPT.search(text), text)


class Leads(unittest.TestCase):
    """A link whose page comes a moment later. Until then the old one stands there, with the address of the link at its lower edge."""

    def sign(self, *names, title="Projects - Edge", hwnd=1):
        return hwnd, title, tuple((name, TEXT, False, None, None, None, (0, 0, 9, 9)) for name in names)

    def test_what_is_another_page(self):
        old = self.sign("Projects", "Open", "3 resources")
        for same in (
            self.sign("Projects", "Open", "4 resources"),
            self.sign("Projects", "Open", "3 resources", title="Projects - Edge"),
        ):
            self.assertFalse(eyes.Eyes.arrived(old, same))
        for other in (
            self.sign("Settings", "Save"),
            self.sign("Projects", "Open", "3 resources", title="Settings - Edge"),
            self.sign("Projects", "Open", "3 resources", hwnd=2),
            None,
        ):
            self.assertTrue(eyes.Eyes.arrived(old, other))

    def test_the_strip_with_the_address_does_not_count(self):
        link = [row(LINK, "Open settings", 10, 100, value="https://example.com/edit")]
        page, strip, menu = (
            NS(
                hwnd=1,
                exe="msedge.exe",
                cls="Chrome_WidgetWin_1",
                rect=(0, 0, 1000, 800),
                title="Projects - Edge",
                pid=9,
            ),
            NS(hwnd=2, cls="Chrome_WidgetWin_1", rect=(0, 775, 330, 800), title=""),
            NS(hwnd=3, cls="Chrome_WidgetWin_1", rect=(200, 200, 400, 400), title=""),
        )
        shows = {
            1: [row(DOC, "Projects", rect=(0, 0, 1000, 800)), *link],
            2: [row(TEXT, "https://example.com/project/abc/edit", 0, 778)],
            3: [row(TEXT, "example text", 210, 210), row(ENTRY, "Copy", 210, 240)],
        }
        one = Look.__new__(Look)
        one.trouble, one.task, one.ui_pid, one.seals = 0, "x", 0, (None, 0.0, [])
        with (
            patch("ffdrive.uia.on_screen", lambda win, **more: [dict(r) for r in shows[win.hwnd]]),
            patch.object(winutil, "popups", lambda win: [strip, menu]),
            patch.object(winutil, "floats", lambda *a: []),
        ):
            names = [r["title"] for r in one.read(page)]
        self.assertNotIn("https://example.com/project/abc/edit", names)
        self.assertIn("Copy", names)
        self.assertEqual(one.strip, strip.rect)

    def test_it_waits_for_the_page_and_presses_once(self):
        def later(world, name):
            world.comes = time.monotonic() + 0.7

        world = World(
            [row(LINK, "Open settings", 10, 100, value="https://example.com/edit"), row(TEXT, "Projects")], act=later
        )
        plain = world.seen
        world.seen = lambda: (
            [row(TEXT, "Settings of the project"), row(BUTTON, "Delete Project")]
            if getattr(world, "comes", 9e9) < time.monotonic()
            else plain()
        )
        world.comes = 9e9
        with patch.object(Pretend, "changed", eyes.Eyes.changed):
            result, asked = run(
                world, "open the settings of the project", "click Open settings", "done: The settings are open."
            )
        self.assertEqual(result["status"], "done")
        self.assertEqual([one for one in world.done], [("follow", "Open settings")])
        self.assertIn("Delete Project", asked[1])


class Look(eyes.Eyes):
    def __init__(self):
        pass


class Beyond(unittest.TestCase):
    """A button of the browser itself is not in the list."""

    def test_it_is_found_by_its_whole_name(self):
        world = World([row(BUTTON, "New project", 0, 200), row(TEXT, "Projects")])
        pressed = []
        bar = [row(BUTTON, "New Tab", 300, 5), row(BUTTON, "Refresh", 20, 40)]

        def press(one, win, row_, how="click"):
            pressed.append(row_["title"])
            world.rows = [row(TEXT, "A new page")]
            return True

        with (
            patch.object(Pretend, "press_on", press),
            patch("ffdrive.uia.on_screen", lambda win, **more: [dict(r) for r in [*bar, *world.rows]]),
        ):
            result, asked = run(world, "open a new tab", "click New Tab #2", "done: A new tab is open.")
        self.assertEqual((result["status"], pressed), ("done", ["New Tab"]))
        with (
            patch.object(Pretend, "press_on", press),
            patch("ffdrive.uia.on_screen", lambda win, **more: [dict(r) for r in [*bar, *world.rows]]),
        ):
            result, asked = run(world, "press new", "click New #2", "stuck: There is none.")
        self.assertEqual(pressed, ["New Tab"], "half a name is not enough for what nobody has shown to it")


class Doubts(unittest.TestCase):
    """“Done” right after something that did not work."""

    ROWS = [row(BUTTON, "Windows"), row(TEXT, "How to install it")]

    def test_it_is_not_believed_at_once(self):
        with patch("ffdrive.uia.on_screen", lambda win, **more: []):
            result, asked = run(
                World(self.ROWS),
                "open a new tab",
                "click New Tab #2",
                "done: The page is open in a new tab.",
                "stuck: There is no such button.",
            )
        self.assertIn("Not accepted yet. The last thing you tried did not work", asked[2])
        self.assertNotEqual(result["status"], "done")

    def test_who_says_so_a_second_time_is_believed(self):
        with patch("ffdrive.uia.on_screen", lambda win, **more: []):
            result, asked = run(
                World(self.ROWS),
                "show how to install it",
                "click Install #9",
                "done: The page shows how to install it.",
                "done: The page shows how to install it.",
            )
        self.assertEqual((result["status"], len(asked)), ("done", 3))

    def test_who_admits_it_is_not_asked_again(self):
        with patch("ffdrive.uia.on_screen", lambda win, **more: []):
            result, asked = run(
                World(self.ROWS),
                "open a new tab",
                "click New Tab #2",
                "done: That did not work, there is no such button here.",
            )
        self.assertEqual((result["status"], len(asked)), ("done", 2))

    def test_a_deed_that_nobody_did(self):
        result, asked = run(
            World(self.ROWS),
            "mark my first booking",
            "done: Marked your first booking.",
            "done: It is the third line, I have not marked it.",
        )
        self.assertEqual(len(asked), 2)
        self.assertIn("nothing was done since the user said", asked[1])

    def test_an_answer_about_the_past_is_none(self):
        result, asked = run(World(self.ROWS), "did you send it?", "done: Sent at 4:58 pm.")
        self.assertEqual((result["status"], len(asked)), ("done", 1))


CHAT = [
    row(ROW, "Asha 7:01 pm hello"),
    row(ROW, "Omar 6:40 pm ok", 0, 40),
    row(EDIT, "Type a message to Asha", 200, 700),
    row(BUTTON, "Send", 400, 700),
]


class Goes(unittest.TestCase):
    """A message goes out only when somebody asked for that, and never a command that was heard wrongly."""

    def go(self, task, *answers, last="stuck: nothing more"):
        world, sent = World(CHAT), []

        def hit(one, combo):
            if combo == "enter":
                sent.append(dict(one.typed))
                world.rows = [row(ROW, "Asha 7:02 pm " + " ".join(one.typed.values())), *CHAT[1:]]

        def fill(one, win, row_, text, replace):
            return True

        with patch.multiple(
            Pretend,
            focused=lambda one, wait=0.0: ("field", "Type a message to Asha"),
            hit=hit,
            fill=fill,
            countdown=lambda *a, **k: None,
            press_on=lambda one, win, row_, how="click": sent.append("click " + row_["title"]) or True,
            wrong_chat=lambda one: "",
            nothing_to_send=lambda one: "",
        ):
            result, asked = run(world, task, *answers, last=last)
        return result, asked, sent

    def test_words_that_ask_for_nothing_are_never_sent(self):
        for said in ("Cloud கொடுப்போம்", "No no floored coat", "வீட்டுல இருக்கேன்", "Go to the first one"):
            result, asked, sent = self.go(
                said,
                "type Type a message to Asha #3: we will give cloud\npress enter\ndone: Sent it.",
                "done: It is typed. “Send it” sends it.",
            )
            self.assertEqual(sent, [], said)
            self.assertIn("not sent. The user did not ask to send anything", asked[1])
            self.assertEqual(result["status"], "done")

    def test_who_insists_has_to_ask(self):
        again = "type Type a message to Asha #3: we will give cloud\npress enter"
        result, _, sent = self.go("Cloud கொடுப்போம்", again, again, again)
        self.assertEqual((sent, result["status"]), ([], "asked"))
        self.assertIn("Shall I send “we will give cloud”?", result["summary"])

    def test_the_same_in_many_languages(self):
        for said in (
            "tell her I am late",
            "எப்போ வருவ அப்படின்னு கேளு",
            "happy birthday அப்படின்னு சொல்லு",
            "Hi அப்படின்னு message பண்ணு",
            "उससे पूछो कब आओगे",
            "ask about the tickets",
            "reply okay",
            "చెప్పు నేను వస్తా",
        ):
            _, _, sent = self.go(said, "type Type a message to Asha #3: x\npress enter\ndone: Sent.", "done: Sent.")
            self.assertEqual(len(sent), 1, said)

    def test_a_yes_to_that_question(self):
        task = "Cloud கொடுப்போம்\nYou asked: Shall I send “we will give cloud”?\nThe user answered: yes"
        self.assertEqual(len(self.go(task, "press enter\ndone: Sent.", "done: Sent.")[2]), 1)
        self.assertEqual(self.go(task.replace("yes", "no, leave it"), "press enter\ndone: Sent.", "done: ok")[2], [])


class Rolls(unittest.TestCase):
    """“Scroll down a little” was done six times: the “done” behind it was lost, so the model wrote it again."""

    ROWS = [row(ROW, f"App {n}", 0, 40 * n) for n in range(8)]

    def go(self, task, *answers, moves=True):
        world, rolled = World(self.ROWS), []

        def roll(one, win, row_, way):
            rolled.append(way)
            if moves:
                world.rows = [row(ROW, f"App {n + 5 * len(rolled)}", 0, 40 * n) for n in range(8)]

        with patch.object(Pretend, "roll", roll):
            result, asked = run(world, task, *answers)
        return result, asked, rolled

    def test_once_is_enough(self):
        for said in ("scroll down a little", "கீழே கொஞ்சம் scroll பண்ணு", "roll down again", "scroll down on the chat"):
            for answer in ("scroll down\ndone: Scrolled down, now showing App 9.", "scroll down"):
                result, asked, rolled = self.go(said, answer, answer, answer)
                self.assertEqual(
                    (result["status"], result["summary"], len(asked), rolled),
                    ("done", "Scrolled down.", 1, ["down"]),
                    said,
                )

    def test_who_looks_for_something_looks_again(self):
        result, asked, rolled = self.go(
            "scroll down and find App 12", "scroll down\ndone: Found it.", "done: App 12 is here."
        )
        self.assertEqual((len(asked), rolled), (2, ["down"]))

    def test_when_it_did_not_move(self):
        result, asked, _ = self.go("scroll down", "scroll down", "done: It does not go further.", moves=False)
        self.assertEqual(len(asked), 2)
        self.assertIn("this is the end of it", asked[1])


class Sounds(unittest.TestCase):
    """The start page of a site whose name the ear wrote a little wrong."""

    def fits(self, said, url):
        one = Look()
        one.lately, one.task = [], said
        return one.sounds(url)

    def test_start_pages(self):
        for said, url in (
            ("Go to Cloudstar", "https://dash.cloudflare.com"),
            ("Cloud Fair", "https://www.cloudflare.com/"),
            ("Can you open new tab? Go to Spotifly.", "https://spotify.com"),
            ("open git hub", "https://github.com"),
        ):
            self.assertTrue(self.fits(said, url), said)
        for said, url in (
            ("Go to Cloudstar", "https://dash.cloudflare.com/?token=abc"),
            ("Go to Cloudstar", "https://dash.cloudflare.com/sign-up/now"),
            ("open my mail", "https://cloudflare.com"),
            ("read this page", "https://evil-shop.example"),
        ):
            self.assertFalse(self.fits(said, url), said)


class News(unittest.TestCase):
    def test_what_a_message_says_comes_first(self):
        old = [row(TEXT, "Projects")]
        new = [
            row(TEXT, name)
            for name in (
                "/",
                "Project settings",
                "Changes",
                "Name",
                "Description",
                "Error",
                "Project A",
                "has resources defined, please delete the resources first.",
            )
        ]
        self.assertLess(listed.news(old, [*old, *new]).index("please delete the resources first"), 90)


if __name__ == "__main__":
    unittest.main()
