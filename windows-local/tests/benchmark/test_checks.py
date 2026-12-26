"""Two checks for every model: the same useless click is not done again and again, and “done” is compared with what is really there. A pretended window and
a pretended model; nothing is pressed and nothing is sent.

  app/brain/python/python.exe -B tests/benchmark/test_checks.py
"""
import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ffdrive import eyes, listed, uia
from ffdrive.listed import BUTTON, DOC, EDIT, IMAGE, LINK, ROW, SLIDER, TAB, TEXT


def row(kind, title, x=0, y=0, **more):
    return dict(dict(kind=kind, title=title, rect=(x, y, 120, 30), selected=False, enabled=True, value="", above="", more=[], id="", help=""), **more)


class Ear:
    def __init__(self):
        self.talking = self.speaking = False
        self.words, self.heard, self.cv = [], 0, threading.Condition()

    def wait(self, s):
        with self.cv:
            self.cv.wait(s)

    def later(self, token, timeout=6): return ""

    def taken(self):
        words, self.words = self.words, []
        return words


class World:
    """A browser with some controls and tabs. `act(name)` is what a click there does, `ticks`: a song plays, and its clock goes on whenever somebody looks."""

    def __init__(self, rows, tabs=("Page",), act=lambda world, name: None, ticks=False, moves=False):
        self.rows, self.open, self.act, self.ticks, self.moves = rows, list(tabs), act, ticks, moves
        self.done, self.clock, self.square, self.follows, self.at = [], 0, 0, True, "https://example.com/"
        self.win = NS(hwnd=1, pid=9, exe="msedge.exe", title="Page - Edge", app="Edge", rect=(0, 0, 1000, 800), cls="Chrome_WidgetWin_1")

    def seen(self):
        self.clock += self.ticks
        playing = [row(TEXT, f"0:{self.clock % 60:02d} / 2:15", 0, 700), row(SLIDER, "Seek slider", 200, 700, value=str(self.clock))] if self.ticks else []
        return [dict(r) for r in self.rows] + playing + [row(TAB, title, 130 * n, 0) for n, title in enumerate(self.open)]

    def shot(self):
        self.square = (self.square + self.moves) % 9
        image = Image.new("L", eyes.SMALL, 200)
        ImageDraw.Draw(image).rectangle((10 + self.square * 12, 40, 30 + self.square * 12, 70), fill=20)
        return image


class Pretend(eyes.Eyes):
    def window(self, tries=5): return self.world.win
    def read(self, win): return self.world.seen()
    def windows(self): return {1}
    def window_of(self, hwnd): return self.world.win if hwnd == 1 else None

    def tabs(self, win):
        assert win.pid and win.exe and win.rect, "whoever reads the tabs needs a whole window"
        return [(title, not n) for n, title in enumerate(self.world.open)]
    def playing(self): return ""
    def others(self, win): return []
    def awake(self, win): pass
    def changed(self, before, timeout=1.2): return super().changed(before, min(timeout, .15))        # nothing is slow here

    def page_address(self, win): return self.world.at

    def follow(self, win, row):
        self.world.done.append(("follow", row["title"]))
        self.world.act(self.world, row["title"])
        return self.world.follows

    def visit(self, url):
        self.world.done.append(("visit", url))
        self.world.rows = [row(TEXT, "Another page")]
        return 'the browser shows "Another page"', True
    def same_there(self, at, reach=20): return True
    def refuses(self, win, rows): return False
    def strayed(self, doing): return False
    def focused(self, wait=0.0): return "", ""
    def doubt(self, claim): return ""

    def picture(self, win, rows):
        self.size = 1000, 800
        return b"\xff\xd8", 1.0

    def tap(self, win, point, how="click", still=None):
        x, y = point
        hit = next(r["title"] for r in reversed(self.world.rows) if r["rect"][0] <= x < r["rect"][0] + r["rect"][2] and r["rect"][1] <= y < r["rect"][1] + r["rect"][3])
        self.world.done.append(hit)
        self.world.act(self.world, hit)
        return dict(ok=True)


def run(world, task, *answers, last="stuck: nothing more"):
    asked, answers = [], list(answers)

    def ask(text, use="see", jpeg=None, effort="", timeout=90, parts=None):
        asked.append((use, text))
        return "It did not work." if use == "explain" else answers.pop(0) if answers else last
    with patch.object(eyes, "glance", lambda rect: world.shot()):
        one = type("One", (Pretend,), dict(world=world))(lambda *_, **more: None, lambda: False, ear=Ear(), ask=ask, confirm=lambda *_: True, apps=["msedge.exe"], task=task)
        result = one.work(40)
    return result, [text for use, text in asked if use == "see"]


BUTTONS = [row(BUTTON, name, 200 * n, 200) for n, name in enumerate(("Avatar", "Search", "Home", "Queue"))]
MENU = [row(LINK, "History", 0, 400), row(LINK, "Settings", 200, 400)]


def toggles(world, name):
    if name == "Avatar":
        world.rows = BUTTONS if len(world.rows) > 4 else BUTTONS + MENU


class Useless(unittest.TestCase):
    def test_the_clock_of_a_song_is_no_effect(self):
        def rows(clock, slide, *more): return [row(BUTTON, "Avatar"), row(TEXT, clock, 0, 700), row(SLIDER, "Seek slider", 200, 700, value=slide), *more]
        self.assertTrue(listed.only_a_clock(rows("0:04 / 2:15", "4"), rows("0:05 / 2:15", "5")))
        self.assertFalse(listed.only_a_clock(rows("0:04 / 2:15", "4"), rows("0:05 / 2:15", "5", row(LINK, "History", 0, 400))))
        self.assertFalse(listed.only_a_clock(rows("0:04 / 2:15", "4"), rows("0:04 / 2:15", "90")), "no clock went on, so somebody has moved it")
        two = [row(TEXT, "0:04", 0, 700), row(TEXT, "2:15", 90, 700)], [row(TEXT, "0:05", 0, 700), row(TEXT, "2:15", 90, 700)]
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
        result, _ = run(world, "look for it", "click Avatar", "click Avatar", "click Search", "done: The results are there.")
        self.assertEqual((result["status"], world.done), ("done", ["Avatar", "Avatar", "Search"]))
        self.assertNotIn("worked, only slowly", "".join(run(World(BUTTONS, ticks=True), "look for it", *["click Avatar"] * 2)[1]), "the clock went on, and nothing else")

    def test_what_helps_may_be_done_as_often_as_needed(self):
        def more(world, name):
            world.rows = [r for r in world.rows if r["kind"] != TEXT] + [row(TEXT, f"Quantity {len(world.done) + 1}", 0, 500)]
        world = World([row(BUTTON, "Plus"), row(BUTTON, "Minus", 200), row(BUTTON, "Buy", 400), row(TEXT, "Quantity 1", 0, 500)], act=more, ticks=True)
        result, _ = run(world, "make it eight", *["click Plus"] * 7, "done: The quantity is 8.")
        self.assertEqual((result["status"], len(world.done)), ("done", 7))


def two_pages(world, name):
    """Two tabs. A number on each of them is another one every time."""
    if name in ("Billing", "Ultra-fast"):
        world.done_ = getattr(world, "done_", 0) + 1
        world.win.title = f"{name} - Edge"
        world.rows = PAGES + [row(TEXT, f"{name} {what} {world.done_ * n}", 0, 300 + 40 * n) for n, what in enumerate(("tokens", "cents", "questions", "hours", "models"), 1)]


PAGES = [row(BUTTON, "Billing"), row(BUTTON, "Ultra-fast", 200), row(BUTTON, "Home", 400), row(BUTTON, "Help", 600)]


class Circles(unittest.TestCase):
    def test_from_one_tab_to_the_other_and_back(self):
        """“Check if caching is working”, 26 December 2026: two tabs in turn, more than fifteen times."""
        for moves in (0, 1):
            world = World(PAGES, act=two_pages, moves=moves)
            result, asked = run(world, "check if caching is working", *["click Billing", "click Ultra-fast"] * 9)
            self.assertEqual(result["status"], "failed")
            self.assertLessEqual(len(world.done), 5, world.done)       # four until it shows, and one that may be the way to where it reads
            self.assertIn("in circles", asked[-1])

    def test_three_in_turn(self):
        def act(world, name): world.win.title = f"{name} - Edge"
        world = World(PAGES, act=act)
        result, _ = run(world, "look around", *["click Billing", "click Ultra-fast", "click Help"] * 6)
        self.assertEqual((result["status"], len(world.done) < 9), ("failed", True))

    def test_whoever_finds_another_way_goes_on(self):
        world = World(PAGES, act=two_pages)
        result, _ = run(world, "check it", "click Billing", "click Ultra-fast", "click Billing", "click Ultra-fast", "click Home", "done: It works.")
        self.assertEqual(result["status"], "done")

    def test_the_same_two_buttons_on_new_pages_are_work(self):
        def next_post(world, name):
            world.count = getattr(world, "count", 0) + (name == "Next")
            world.rows = [row(BUTTON, "Like"), row(BUTTON, "Next", 200), *(row(TEXT, f"{word} {'abcdefghij'[world.count]}{'klmnopqrst'[world.count]}", 0, 200 + 40 * n) for n, word in enumerate(("Title", "Author", "Text", "Place", "Mood", "End")))]
        world = World([row(BUTTON, "Like"), row(BUTTON, "Next", 200)], act=next_post)
        result, _ = run(world, "like the next six posts", *["click Like", "click Next"] * 6, "done: Six posts are liked.")
        self.assertEqual((result["status"], len(world.done)), ("done", 12))

    def test_reading_on_both_is_no_circle(self):
        world = World(PAGES, act=two_pages)
        with patch.object(Pretend, "on_read", lambda self, order: self.story.append(f"read {order.text}: something") or eyes.AGAIN, create=True):
            result, _ = run(world, "compare them", *["click Billing", "read: the price", "click Ultra-fast", "read: the speed"] * 3, "done: Both are fine.")
        self.assertEqual(result["status"], "done")


class New(unittest.TestCase):
    """What is said while a task runs."""

    def test_the_words_said_last_are_what_done_is_compared_with(self):
        world = World(PAGES, act=two_pages)
        one = type("One", (Pretend,), dict(world=world))(lambda *_, **more: None, lambda: False, ear=Ear(), ask=None, confirm=None, apps=["msedge.exe"], task="Check if caching is working.")
        self.assertEqual(one.words(), "Check if caching is working.")
        one.ear.words = ["Now go to cloud."]
        one.listen()
        one.lately = []                 # the model has had them
        self.assertEqual(one.words(), "Now go to cloud.")

    def test_something_new_ends_what_was_before(self):
        world = World(PAGES, act=two_pages)
        one = type("One", (Pretend,), dict(world=world))(lambda *_, **more: None, lambda: False, ear=Ear(), ask=None, confirm=None, apps=["msedge.exe"], task="Check if caching is working.")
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
        for task in ("Close all the tabs other than YouTube machine", "close every tab except YouTube Music", "close the other tabs but keep YouTube open"):
            world = World(self.MENU, self.TABS, closes("New tab"))
            result, asked = run(world, task, "click Close other tabs\n" + self.CLAIM, last=self.CLAIM)
            self.assertNotEqual(result["status"], "done", task)
            self.assertIn("YouTube Music", result["summary"])
            self.assertIn("closed", result["summary"])
            self.assertIn("ctrl+shift+t", asked[1])
            self.assertLessEqual(len(asked), 4)

    def test_it_is_put_right(self):
        world = World(self.MENU, self.TABS, closes("New tab"))
        result, asked = run(world, "Close all the tabs other than YouTube", "click Close other tabs\n" + self.CLAIM, "click Reopen", "done: Only YouTube Music and an empty tab are open.")
        self.assertEqual((result["status"], len(asked)), ("done", 3))

    def test_the_right_ones_cost_no_question_more(self):
        world = World(self.MENU, self.TABS, closes("YouTube"))
        result, asked = run(world, "Close all the tabs other than YouTube", "click Close other tabs\n" + self.CLAIM, self.CLAIM)
        self.assertEqual((result["status"], len(asked)), ("done", 2))
        self.assertIn('"Mail"', asked[1])
        self.assertIn("Close all the tabs other than YouTube", asked[1].partition("That is carried out")[2], "it is compared with the words of the user")

    def test_all_but_the_one_in_front(self):
        world = World(self.MENU, self.TABS, closes("Mail"))
        result, _ = run(world, "close all tabs except this one", "click Close other tabs\n" + self.CLAIM, last=self.CLAIM)
        self.assertNotEqual(result["status"], "done")
        world = World(self.MENU, self.TABS, closes("YouTube"))
        self.assertEqual(run(world, "close all tabs except this one", "click Close other tabs\n" + self.CLAIM, last=self.CLAIM)[0]["status"], "done")

    def test_what_closes_nothing_is_not_compared(self):
        def act(world, name): world.rows = [*self.MENU, row(TEXT, "Fresh news", 0, 500)]
        world = World(self.MENU, self.TABS, act)
        with patch.object(Pretend, "shut_by_it", side_effect=AssertionError("nobody asked for that")):
            result, asked = run(world, "refresh the list", "click Refresh", "done: The list is fresh.")
        self.assertEqual((result["status"], len(asked)), ("done", 2))
        self.assertNotIn("ctrl+shift+t", asked[1])


class Opened(unittest.TestCase):
    def test_a_picture_on_top_is_no_other_page(self):
        """“You are opening an image, you are not opening the post”, 26 December 2026."""
        def picture(world, name): world.rows = [*BUTTONS, row(BUTTON, "Close lightbox", 800, 20)]

        def page(world, name): world.rows, world.at = [row(TEXT, "All of the post")], "https://example.com/post"
        for act, task, told in ((picture, "Go to the 1st post", True), (page, "Go to the 1st post", False), (picture, "like the picture", False)):
            _, asked = run(World(BUTTONS, act=act), task, "click Queue\ndone: It is open.", "done: It is open.")
            self.assertEqual("The address of the page is still the same" in asked[1], told, task)


class Hidden(unittest.TestCase):
    """“Coimbatore” in a list of cities, 26 December 2026: only its upper edge could be seen, and the click went to the page behind the list, four times."""

    def go(self, scrolls=True, presses=True, over=True):
        city = row(ROW, "Coimbatore", 40, 283)
        world, did = World([row(ROW, "Vijayawada", 40, 151), city, row(BUTTON, "Search", 400, 100), row(BUTTON, "Clear", 600, 100)]), []

        def at(win, x, y):
            hit = next((r for r in world.rows if r["rect"][0] <= x < r["rect"][0] + 120 and r["rect"][1] <= y < r["rect"][1] + 30), None)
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
        self.assertEqual(self.go(scrolls=False), ("done", [("scrolled to", "Coimbatore"), ("pressed", "Coimbatore")], []))

    def test_what_can_be_seen_is_just_clicked(self):
        self.assertEqual(self.go(over=False), ("done", [], ["Coimbatore"]))

    def test_when_nothing_helps_it_is_clicked_as_before(self):
        self.assertEqual(self.go(scrolls=False, presses=False)[2], ["Coimbatore"])

    def test_parts_of_a_control_are_the_control(self):
        one = Pretend.__new__(Pretend)
        button = row(BUTTON, "Send message", 100, 100)
        for title, kind, rect, hidden in (("Send", TEXT, (110, 105, 40, 20), False), ("", IMAGE, (104, 104, 20, 20), False), ("Send message now", LINK, (0, 0, 900, 300), False), ("Advert", TEXT, (0, 90, 900, 60), True), ("", DOC, (0, 0, 1000, 800), True)):
            with patch.object(uia, "at", lambda *_: dict(title=title, kind=kind, rect=rect)):
                self.assertEqual(one.hidden(NS(cls="Chrome_WidgetWin_1"), button, (160, 115)), hidden, title)
        for answer in (dict(return_value=None), dict(side_effect=OSError("it does not answer"))):
            with patch.object(uia, "at", **answer):
                self.assertFalse(one.hidden(NS(cls="Chrome_WidgetWin_1"), button, (160, 115)), "nobody knows, so it is as before")


class Phone(unittest.TestCase):
    """A number with nine digits was typed, and “Send OTP” pressed, 26 December 2026."""

    def test_how_many_digits_it_has(self):
        for number, country, there in (("987650012", "IN", 9), ("98765 0012", "IN", 9), ("9876500123", "IN", 0), ("+91 98765 00123", "IN", 0), ("919876500123", "IN", 0), ("09876500123", "IN", 0), ("+91987650012", "IN", 9), ("98765001234", "IN", 11),
                                       ("+4915112345678", "IN", 0), ("987650012", "DE", 0), ("987650012", "", 0), ("5550123", "US", 7), ("482913", "IN", 6), ("12", "IN", 0), ("hello", "IN", 0)):
            self.assertEqual(eyes.wrong_length(number, country), there, (number, country))

    def go(self, text, field="Enter number here", more="Send OTP", country="IN"):
        fields = [row(EDIT, field, 0, 100), row(BUTTON, more, 200, 100), row(BUTTON, "Help", 400, 100), row(LINK, "Terms", 600, 100)]
        world = World(fields)
        typed = []
        with patch.object(Pretend, "fill", lambda self, win, r, text, replace: typed.append(text) or True, create=True), patch.object(Pretend, "country", lambda self: country, create=True):
            result, _ = run(world, "my number is that", f"type {field} #1: {text}\nclick {more} #2\ndone: The code is on its way.", "done: The code is on its way.")
        return result, typed, world.done

    def test_too_few_digits_are_asked_for(self):
        result, typed, clicked = self.go("987650012")
        self.assertEqual((result["status"], typed, clicked), ("asked", [], []))
        self.assertIn("9 digits", result["summary"])
        self.assertIn("10", result["summary"])
        self.assertNotIn("98765", result["summary"], "the number itself is not repeated in a log")

    def test_all_else_is_typed(self):
        self.assertEqual(self.go("9876500123")[1], ["9876500123"])
        self.assertEqual(self.go("987650012", field="Order number", more="Search")[1], ["987650012"], "that is no phone number")
        self.assertEqual(self.go("987650012", country="DE")[1], ["987650012"], "there they have all lengths")


class Links(unittest.TestCase):
    URL = "https://example.com/post/7"
    PAGE = [row(LINK, "The first post", 0, 100, value=URL), row(LINK, "Unfollow", 200, 100, value="https://example.com/unfollow"), row(BUTTON, "Reply", 400, 100), row(BUTTON, "Share", 600, 100)]

    def test_a_link_is_followed_and_not_clicked(self):
        def act(world, name): world.rows = [row(TEXT, "All of the post")]
        world = World(self.PAGE, act=act)
        self.assertEqual(run(world, "open the first post", "click The first post #1", "done: The post is open.")[0]["status"], "done")
        self.assertEqual(world.done, [("follow", "The first post")])

    def test_a_page_that_does_not_react(self):
        """A result of a search, 25 December 2026: “nothing on the screen changed”, and two more questions."""
        world = World(self.PAGE, ticks=True)
        result, asked = run(world, "open the first post", "click The first post #1\ndone: The post is open.", "done: The post is open.")
        self.assertEqual((result["status"], world.done, len(asked)), ("done", [("follow", "The first post"), ("visit", self.URL)], 2))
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
        one = type("One", (Pretend,), dict(world=world))(lambda *_, **more: None, lambda: False, ear=Ear(), ask=None, confirm=None, apps=["msedge.exe"], task="open it")
        one.t = NS(win=world.win, rows=world.rows)
        self.assertFalse(one.risky(world.rows[0]["title"], world.rows[0]))
        self.assertTrue(one.risky("Send", row(BUTTON, "Send")))
        for title in ("Delete this post now", "Buy it now for 5 euros"):
            self.assertEqual(one.leads(world.win, row(LINK, title, value=self.URL)), "", title)

    def test_the_number_of_a_link_in_the_list(self):
        world = World(self.PAGE)
        run(world, "open the first post", "open [link 1]", "done: ok")
        self.assertEqual(world.done, [("visit", self.URL)])


if __name__ == "__main__":
    unittest.main()
