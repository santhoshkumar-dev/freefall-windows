"""“Go to Reddit” while Reddit is open: the tab comes to the front, and no second one is opened. A pretended browser: nothing is opened or clicked.

app/brain/python/python.exe -B tests/benchmark/test_open_tabs.py
"""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ffdrive import browser_actions as B, eyes, launcher as L, media, winutil as wu  # noqa: E402

POST = "A riddle for today : r/puzzles"
SITES = {name: site[0] for name, site in L.SITES.items()}


class Browser:
    """`windows`: {number: [[title, website], …]}. The first tab is the one in front."""

    def __init__(self, windows, away=(), late=0, blind=False):
        self.tabs, self.front, self.away, self.late, self.blind = (
            windows,
            dict.fromkeys(windows, 0),
            set(away),
            late,
            blind,
        )
        self.focused, self.opened, self.old = [], [], 0

    def wins(self, exe):
        return [NS(hwnd=n, exe=exe, title="x", pid=1) for n in self.tabs]

    def site_tabs(self, win):
        if win.hwnd in self.away:
            return []
        return [
            (title, (100 * n, 0, 90, 30), n == self.front[win.hwnd], "" if self.blind else host)
            for n, (title, host) in enumerate(self.tabs[win.hwnd])
        ]

    def select(self, win, tab, guard):
        guard()
        self.front[win.hwnd], self.old = tab[1][0] // 100, self.late
        return True

    def address(self, win, focused=False):
        if self.old:  # the address line still shows the last tab for a moment
            self.old -= 1
            return "somewhere.else/x"
        return self.tabs[win.hwnd][self.front[win.hwnd]][1] + "/some/page"

    def focus(self, hwnd, timeout=0):
        self.focused.append(hwnd)
        self.away.discard(hwnd)
        return True

    def go(self, name, task=""):
        one = eyes.Eyes(
            lambda *_, **more: None,
            lambda: False,
            ear=eyes.Quiet(),
            ask=None,
            confirm=None,
            apps=(),
            task=task or f"Go to {name}",
        )
        one.browser, one._guard_fg = lambda: "msedge.exe", lambda hwnd: None
        one.visit = lambda url: self.opened.append(url) or ("a new tab", True)
        url = SITES.get(name, name)
        with (
            patch.object(wu, "windows_of", self.wins),
            patch.object(wu, "focus", self.focus),
            patch.object(wu, "user32", NS(IsIconic=lambda hwnd: hwnd in self.away)),
            patch.object(B, "site_tabs", self.site_tabs),
            patch.object(B, "select_site", self.select),
            patch.object(media, "address", self.address),
        ):
            return one.is_open(url, one.host(url))

    def shown(self, hwnd=1):
        return self.tabs[hwnd][self.front[hwnd]][0]


class Open(unittest.TestCase):
    def test_a_post_on_reddit_has_no_reddit_in_its_title(self):
        one = Browser({1: [["(187) WhatsApp", "web.whatsapp.com"], ["News", "example.org"], [POST, "reddit.com"]]})
        self.assertTrue(one.go("reddit"))
        self.assertEqual(one.shown(), POST)

    def test_the_address_line_is_late(self):
        one = Browser({1: [[POST, "reddit.com"], ["(187) WhatsApp", "web.whatsapp.com"]]}, late=4)
        self.assertTrue(one.go("whatsapp"))
        self.assertEqual(one.shown(), "(187) WhatsApp")

    def test_in_front_already_or_in_another_window(self):
        one = Browser({1: [["News", "example.org"]], 2: [["x", "example.org"], [POST, "reddit.com"]]})
        self.assertTrue(one.go("reddit"))
        self.assertEqual((one.shown(1), one.shown(2), one.focused), ("News", POST, [2]))
        one = Browser({1: [["Reddit", "reddit.com"], [POST, "reddit.com"]]})
        self.assertTrue(one.go("reddit"))
        self.assertEqual(one.shown(), "Reddit", "the one in front stays")

    def test_a_window_that_is_put_away(self):
        one = Browser({1: [["News", "example.org"], [POST, "reddit.com"]]}, away=[1])
        self.assertTrue(one.go("reddit"))
        self.assertEqual(one.shown(), POST)

    def test_any_site_by_its_address(self):
        one = Browser({1: [["News", "example.org"], ["Play", "lichess.org"], ["Moon", "en.wikipedia.org"]]})
        self.assertTrue(one.go("https://lichess.org/"))
        self.assertEqual(one.shown(), "Play")
        self.assertTrue(one.go("wikipedia"))
        self.assertEqual(one.shown(), "Moon")
        self.assertFalse(one.go("https://lichess.org/training"), "a certain page was asked for")

    def test_what_is_not_the_same_site(self):
        one = Browser(
            {
                1: [
                    ["News about Reddit", "example.org"],
                    ["YouTube Music", "music.youtube.com"],
                    ["Google Maps", "google.com"],
                    ["x", "docs.google.com"],
                ]
            }
        )
        for name in ("reddit", "youtube", "google", "github"):
            self.assertFalse(one.go(name), name)
        self.assertEqual(one.focused, [])
        self.assertTrue(one.go("google maps"))

    def test_a_new_tab_is_asked_for(self):
        one = Browser({1: [["News", "example.org"], [POST, "reddit.com"]]})
        self.assertFalse(one.go("reddit", "Open Reddit in a new tab"))

    def test_a_browser_that_tells_no_addresses(self):
        one = Browser({1: [["News", "example.org"], ["(3) WhatsApp", "web.whatsapp.com"]]}, blind=True)
        self.assertTrue(one.go("whatsapp"))
        self.assertFalse(one.go("reddit"))

    def test_the_website_in_a_description(self):
        for text, host in (
            ("web.whatsapp.com", "web.whatsapp.com"),
            ("https://www.reddit.com/r/x", "reddit.com"),
            ("reddit.com - Audio playing", "reddit.com"),
            ("New tab", ""),
            ("", ""),
            (None, ""),
        ):
            self.assertEqual(B.host_in(text), host)


if __name__ == "__main__":
    unittest.main()
