"""Going from one app or window to another: what is open and what it is called, which window is meant, and the way there without the taskbar. Pretended windows.

app/brain/python/python.exe -B tests/benchmark/test_switching.py
"""

import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ffdrive import eyes, launcher, listed, switching, window_actions, winutil, styles
from ffdrive.agent import AGAIN
from ffdrive.listed import BUTTON

SETUP, CHECK = "Freefall Windows voice assistant setup — Claude", "Multi-account session check — Claude"


def window(hwnd, exe, title, cls="Chrome_WidgetWin_1", product="", tool=False, small=False):
    one = winutil.Window(hwnd, title, cls, 100 + hwnd, exe, (0, 0, 1200, 800))
    PRODUCT[one.pid], TOOL[hwnd], SMALL[hwnd] = product, tool, small
    return one


PRODUCT, TOOL, SMALL = {}, {}, {}


class Pretended(unittest.TestCase):
    def setUp(self):
        self.edge = window(11, "msedge.exe", "(11) YouTube and 7 more pages - Personal - Microsoft\u200b Edge")
        self.setup, self.check = window(12, "claude.exe", SETUP), window(13, "claude.exe", CHECK)
        self.resolve = window(14, "resolve.exe", "Project Manager", "Qt652QWindowIcon", "DaVinci Resolve")
        self.tray = window(15, "twinkle tray.exe", "Twinkle Tray Panel", product="Twinkle Tray", tool=True)
        self.chat = window(16, "localsend_app.exe", "LocalSend", "FLUTTER_RUNNER_WIN32_WINDOW", "localsend")
        self.open = [self.edge, self.setup, self.resolve, self.check, self.chat, self.tray]  # the one in front first
        self.focused, self.away = [], []

        def put_away(hwnd):
            self.away.append(hwnd)
            SMALL[hwnd] = True
            self.open.sort(key=lambda w: SMALL.get(w.hwnd, False))
            return True

        def focus(hwnd, timeout=2.0):
            self.focused.append(hwnd)
            self.open.sort(key=lambda w: w.hwnd != hwnd)
            return True

        for where, name, new in (
            (winutil, "top_windows", lambda: list(self.open)),
            (winutil, "foreground", lambda: self.open[0]),
            (winutil, "focus", focus),
            (winutil, "put_away", put_away),
            (winutil, "product", lambda pid: PRODUCT.get(pid, "")),
            (winutil, "is_tool", lambda hwnd: TOOL.get(hwnd, False)),
            (winutil, "is_float", lambda w: False),
            (winutil, "protected_reason", lambda w: None),
            (launcher, "start_apps", lambda refresh=False: {"davinci resolve": "x", "cloud drive": "y"}),
            (launcher, "known_apps", lambda: {"davinci resolve": "x", "cloud drive": "y"}),
            (window_actions, "app_windows", lambda own=0: [w for w in self.open]),
            (winutil, "minimised", lambda hwnd: SMALL.get(hwnd, False)),
        ):
            p = patch.object(where, name, new)
            p.start()
            self.addCleanup(p.stop)


class Nearly(Pretended):
    """An app whose name was heard wrongly."""

    def test_nothing_else_sounds_like_it(self):
        self.open.remove(self.check)
        self.assertEqual(switching.clear("I said go to cloud code."), self.setup.hwnd)
        self.assertIsNone(switching.clear("go to cloud port"))

    def test_the_model_gets_a_hint(self):
        chatgpt = window(20, "chatgpt.exe", "ChatGPT", product="ChatGPT")
        self.open.append(chatgpt)
        self.assertEqual(switching.nearly("Go to Charger PT"), ("Charger PT", "ChatGPT"))
        self.assertEqual(switching.nearly("open flawed code"), ("flawed code", "Claude"))
        for said in (
            "go to chatgpt",
            "go to the first tab",
            "open the mail",
            "what is this",
            "go to weather",
            "scroll down on the chat",
        ):
            self.assertIsNone(switching.nearly(said), said)


class Known(Pretended):
    def test_an_app_that_nobody_has_listed_is_called_as_windows_calls_it(self):
        self.assertEqual(
            [window_actions.display_name(w) for w in self.open],
            ["Microsoft Edge", "Claude", "DaVinci Resolve", "Claude", "LocalSend", "Twinkle Tray"],
        )
        self.assertEqual(
            launcher.windows_called("davinci resolve"), [self.resolve], "it is open, and is not started a second time"
        )

    def test_what_the_model_is_told(self):
        told = switching.told(self.edge)
        self.assertEqual(
            told,
            [
                'Claude with 2 windows: Claude 1 "Freefall Windows voice assistant setup", Claude 2 "Multi-account session check"',
                "DaVinci Resolve",
                "LocalSend",
            ],
            "titles only where they are needed to choose",
        )
        self.open.sort(key=lambda w: w is not self.check)
        self.assertIn(
            'Claude 2 "Multi-account session check" in front',
            switching.told(self.check)[0],
            "the numbers stay, whichever was used last",
        )


class Which(Pretended):
    def find(self, words):
        found = switching.find(words)
        return found.win.hwnd if found.win else [w.hwnd for w in found.several]

    def test_by_number_by_title_and_by_words(self):
        for words, want in (
            ("Claude 1", 12),
            ("Claude 2", 13),
            ("claude 2", 13),
            ("Claude: Multi-account session check", 13),
            ("Freefall Windows voice assistant setup", 12),
            ("freefall windows voice assistance setup", 12),
            ("the second Claude window", 13),
            ("1st cloud window", 12),
            ("DaVinci Resolve", 14),
            ("davinci resolve app", 14),
            ("resolve", 14),
            ("LocalSend", 16),
            ("local send", 16),
            ("Edge", 11),
            ("Blender", []),
            ("window of my dreams", []),
            ("Claude 7", []),
        ):
            self.assertEqual(self.find(words), want, words)

    def test_the_other_one(self):
        self.assertEqual(self.find("Claude"), 12, "the one that was used last")
        winutil.focus(12)
        self.assertEqual(self.find("the other Claude window"), 13)
        self.assertEqual(self.find("another cloud window"), 13)
        self.assertEqual(self.find("Claude"), [12, 13], "one of them is in front already: which one is meant?")
        winutil.focus(13)
        self.assertEqual(self.find("the other Claude window"), 12)

    def test_what_is_so_clear_that_nobody_has_to_be_asked(self):
        for said, want in (
            ("Go to 1st cloud window.", 12),
            ("switch to the other Claude window", None),
            ("Go to this Freefall Windows voice assistant setup.", 12),
            ("Okay, go to DaVinci Resolve", 14),
            ("switch to LocalSend", 14 + 2),
            ("go to history", None),
            ("go to the first link", None),
            ("open the second post", None),
            ("go to google.com", None),
            ("Go to Clark", None),
            ("open Claude and write hello", None),
            ("open a new window", None),
            ("go home", None),
            ("go to youtube", None),
            ("go back to the app before", 12),
            ("Switch to the previous window.", 12),
            ("go back", None),
            ("go to the cloud drive app", None),
            ("close the other Claude window", None),
            ("go to cloud", None),
        ):
            self.assertEqual(switching.clear(said), want, said)
        winutil.focus(12)
        self.assertEqual(switching.clear("switch to the other Claude window"), 13)
        self.assertEqual(switching.clear("not this Claude, the other Claude window"), None, "only what is said plainly")


class Wishes(Pretended):
    """A language that is wanted for good, said in any language: the model understands it, and Freefall keeps it."""

    def eye(self, orders, memo=None, whole=True):
        self.told = []
        one = eyes.Eyes(
            lambda kind, **more: self.told.append((kind, more)),
            lambda: False,
            ear=eyes.Quiet(),
            ask=None,
            confirm=None,
            apps=(),
            task="x",
            memo=memo,
        )
        one.t = NS(orders=orders, whole=whole, did=[], typed=[], listing=[], rows=[], win=self.open[0])
        return one

    def styles(self):
        return [(more["key"], more["value"]) for kind, more in self.told if kind == "style"]

    def test_it_is_kept(self):
        orders = listed.parse("always messages: Tanglish\nalways answers: English\ndone: Okay.", see=True)
        self.assertEqual(
            [(o.verb, o.name) for o in orders], [("always", "messages"), ("always", "answers"), ("done", "")]
        )
        one = self.eye(orders)
        for order in orders[:2]:
            self.assertIsNone(one.on_always(order))
        self.assertEqual(self.styles(), [("types_in", "ta-latn"), ("answers_in", "en")])
        self.assertEqual(one.writes, "ta-latn")

    def test_what_is_no_language_changes_nothing(self):
        orders = listed.parse("always messages: Klingon", see=True)
        one = self.eye(orders)
        self.assertEqual(one.on_always(orders[0]), eyes.AGAIN)
        self.assertEqual((self.styles(), one.writes), ([], ""))

    def test_asked_again_counts_only_for_an_answer(self):
        hint = dict(context=styles.again("Illa, English-la sollu", ["In English-la sollu"], ""))
        self.assertIn("always answers: English", hint["context"])
        for text, kept in (
            ("always answers: English\ndone: Hi.", 1),
            ("always answers: English\ntype: Hi\ndone: Hi.", 0),
        ):
            orders = listed.parse(text, see=True)
            one = self.eye(orders, hint)
            one.on_always(orders[0])
            self.assertEqual(len(self.styles()), kept, text)
        with self.assertRaises(eyes.Later):
            self.eye(orders, hint, whole=False).on_always(orders[0])
        for words, before, answers in (
            ("Scroll down", ["in English"], ""),
            ("English-la sollu", ["open mail"], ""),
            ("English-la sollu", ["in English"], "en"),
        ):
            self.assertEqual(styles.again(words, before, answers), "")

    def test_tamil_letters_are_sent_back_once(self):
        one = self.eye([], dict(writes="ta-latn"))
        self.assertFalse(one.other_letters("Poi thoonga"))
        self.assertTrue(one.other_letters("போய் தூங்கு"))
        self.assertIn("Tanglish", one.story[-1])
        self.assertFalse(one.other_letters("போய் தூங்கு"), "they have named Tamil now: the second time it stays")
        self.assertFalse(self.eye([]).other_letters("போய் தூங்கு"), "nothing is set")


class Going(Pretended):
    """The lines of the model."""

    def eye(self, task="go to the other Claude window", win=None, rows=()):
        one = eyes.Eyes(
            lambda *_, **more: None, lambda: False, ear=eyes.Quiet(), ask=None, confirm=None, apps=(), task=task
        )
        one.t = NS(
            win=win or self.open[0],
            rows=list(rows),
            listing=list(rows),
            view=None,
            orders=[],
            moved=False,
            still=False,
            agreed="",
            sure=True,
            did=[],
            typed=[],
            whole=True,
        )
        one.tapped = []
        one.tap = lambda win, point, how="click", still=None: one.tapped.append(point) or dict(ok=True)
        one.look = lambda first=False: (self.open[0], [])
        one.address = lambda name: ""
        return one

    def carry(self, one, *lines):
        one.t.orders = listed.parse("\n".join(lines), True)
        return [one.one(order) for order in one.t.orders], one.story

    def test_open_with_a_number(self):
        _, story = self.carry(self.eye(), "open Claude 2")
        self.assertEqual((self.focused, "Multi-account session check" in story[-1]), ([13], True))

    def test_open_the_app_that_is_in_front_tells_its_other_windows(self):
        winutil.focus(12)
        self.focused.clear()
        _, story = self.carry(self.eye(), "open Claude")
        self.assertEqual(self.focused, [])
        self.assertIn('Claude 2 "Multi-account session check"', story[-1])

    def test_the_taskbar_is_no_detour(self):
        bar = window(99, "explorer.exe", "Taskbar", "Shell_TrayWnd")
        names = "Task View", "Claude - 2 running windows", "LocalSend - 1 running window", "YouTube Music pinned"
        rows = [
            dict(
                kind=BUTTON,
                title=name,
                rect=(100 * n, 760, 90, 40),
                selected=False,
                enabled=True,
                value="",
                above="",
                more=[],
                id="",
                help="",
            )
            for n, name in enumerate(names)
        ]
        for line in (
            "click Claude - 2 running windows #2",
            "hover Claude - 2 running windows #2",
            "click Task View #1",
        ):
            one = self.eye(win=bar, rows=rows)
            out, story = self.carry(one, line)
            self.assertEqual((out, one.tapped, self.focused), ([AGAIN], [], []), line)
            self.assertIn('Claude 1 "Freefall Windows voice assistant setup"', story[-1])
        one = self.eye(win=bar, rows=rows)
        self.carry(one, "click LocalSend - 1 running window #3")
        self.assertEqual((one.tapped, self.focused), ([], [16]))

    def test_alt_tab_goes_to_the_window_before(self):
        self.carry(self.eye(), "press alt+tab")
        self.assertEqual(self.focused, [12])
        self.carry(self.eye(), "press alt+tab")
        self.assertEqual(self.focused, [12, 11], "and back again, as on the keyboard")

    def test_the_overview_of_windows_is_not_opened(self):
        out, story = self.carry(self.eye(), "press win+tab")
        self.assertEqual((out, self.focused), ([AGAIN], []))
        self.assertIn('Claude 2 "Multi-account session check"', story[-1])

    def test_said_plainly_it_happens_at_once(self):
        self.assertTrue(eyes.begin(0, "window:13", "go to the second Claude window", lambda: False))
        result = eyes.only_that("go to the second Claude window")
        self.assertEqual((self.focused, result["status"]), ([13], "done"))
        self.assertIn("Multi-account session check", result["summary"])


class Away(Pretended):
    def test_what_is_to_be_put_away(self):
        for said, want in (
            ("minimize the cloud", 12),
            ("Minimize Claude.", 12),
            ("minimise the second Claude window", 13),
            ("hide LocalSend", 16),
            ("minimize DaVinci Resolve", 14),
            ("minimize the music to 10%", None),
            ("hide the chat list", None),
            ("minimize everything", None),
            ("minimize Blender", None),
            ("minimize Claude and open Edge", None),
            ("minimize this", None),
            ("hide my messages", None),
        ):
            self.assertEqual(switching.away(said), want, said)
        winutil.put_away(12)
        self.assertEqual(switching.away("minimize the cloud"), 13, "the one that is still there")
        winutil.put_away(13)
        self.assertIsNone(switching.away("minimize the cloud"), "both are away: somebody has to say so")

    def test_at_once(self):
        self.assertTrue(eyes.begin(0, "minimize:12", "minimize the cloud", lambda: False))
        result = eyes.only_that("minimize the cloud")
        self.assertEqual((self.away, self.focused, result["status"]), ([12], [], "done"))
        self.assertIn("minimized", result["summary"])

    def test_the_line_of_the_model(self):
        going = Going("test_open_with_a_number")
        going.open = self.open
        for line, want in (("minimize Claude 2", [13]), ("minimize", [11])):
            self.away.clear()
            one = going.eye()
            out, story = going.carry(one, line)
            self.assertEqual(self.away, want, line)
            self.assertIn("minimized", story[-1])
        out, story = going.carry(going.eye(), "minimize Blender")
        self.assertIn("no open window", story[-1])


class Front(unittest.TestCase):
    """winutil.focus: a window comes to the front, whatever of Windows lies over it."""

    def pretend(self, refuses=0, over=False):
        state = dict(front=1, over=over, tries=0)
        done = []

        def set_front(hwnd):
            state["tries"] += 1
            if not state["over"] and state["tries"] > refuses:
                state["front"] = hwnd
            return True

        def tap(vk, **_):
            done.append(vk)
            if vk == 0x1B:
                state["over"] = False

        user = NS(
            MapVirtualKeyW=lambda *_: 0,
            IsIconic=lambda h: False,
            SetForegroundWindow=set_front,
            BringWindowToTop=lambda h: True,
            ShowWindow=lambda *_: True,
            GetForegroundWindow=lambda: state["front"],
            AttachThreadInput=lambda *_: True,
            GetWindowThreadProcessId=lambda *_: 0,
            SwitchToThisWindow=lambda h, _: set_front(h),
        )
        for name, new in (
            ("user32", user),
            ("_is_front", lambda h: state["front"] == h),
            ("_send", lambda items: True),
            ("key_tap", tap),
            ("shell_over", lambda: state["over"]),
            ("cancelled", lambda: False),
        ):
            p = patch.object(winutil, name, new)
            p.start()
            self.addCleanup(p.stop)
        return done

    def test_it_is_quick(self):
        self.pretend()
        began = time.monotonic()
        self.assertTrue(winutil.focus(7))
        self.assertLess(time.monotonic() - began, 0.06)

    def test_task_view_and_start_are_closed_first(self):
        done = self.pretend(over=True)
        self.assertTrue(winutil.focus(7))
        self.assertEqual(done, [0x1B])

    def test_it_tries_again(self):
        self.pretend(refuses=2)
        self.assertTrue(winutil.focus(7))


if __name__ == "__main__":
    unittest.main()
