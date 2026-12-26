"""Carrying out a task: look, act, check, find another way. With a made-up window and a made-up model. No desktop, no network.

app/brain/python/python.exe -B tests/benchmark/test_agent.py
"""

import json
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parent)]
from ffdrive import agent as A
from test_listed import BUTTON, CHECK, COMBO, DATA, DOC, EDIT, GROUP, ROW, TAB, TEXT, control


class Typing(unittest.TestCase):
    """How a text gets into a field, with a made-up field."""

    def fill(self, kind, held, text, replace, task):
        did = []

        class Fake(A.Agent):
            def ready(self, win, row):
                return True

            def field(self, win):
                return "AXTextArea", held

            def _guard_fg(self, hwnd):
                pass

            def _chord(self, *keys):
                did.append("all" if keys[-1] == ord("A") else "end")

            def put(self, win, text, newline=()):
                did.append(text)

            def settle(self, win, wanted, timeout=0):
                return wanted

        job = Fake(lambda *a, **k: None, lambda: False, ask=None, confirm=None, apps=(), task=task)
        self.assertTrue(job.fill(SimpleNamespace(hwnd=1), control("Text editor", kind), text, replace))
        return did

    def test_a_field_is_replaced_and_a_document_is_kept(self):
        self.assertEqual(self.fill(EDIT, "Old title", "New title", True, "Change the title"), ["all", "New title"])
        self.assertEqual(
            self.fill(DOC, "This is a draft.", "Checked by Tom", True, "Add a line that says checked by Tom"),
            ["end", "\nChecked by Tom"],
        )
        self.assertEqual(self.fill(EDIT, "One\nTwo", "Three", True, "Write three in it"), ["end", "\nThree"])
        self.assertEqual(
            self.fill(DOC, "This is a draft.", "Hello", True, "Replace the text with hello"), ["all", "Hello"]
        )
        self.assertEqual(self.fill(DOC, "", "Hello", True, "Write hello"), ["Hello"])


class Fronts(unittest.TestCase):
    def test_switching_windows_leaves_no_menu_open_behind(self):
        """Alt on its own opens the menu of the window that is left. Text typed after coming back would land there."""
        from ffdrive import winutil as wu

        sent, fronts = [], iter([False])
        with (
            mock.patch.object(
                wu, "_send", lambda items: sent.extend((i.ki.wVk, bool(i.ki.dwFlags & 2)) for i in items) or True
            ),
            mock.patch.object(
                wu, "user32", mock.MagicMock(**{"IsIconic.return_value": 0, "MapVirtualKeyW.return_value": 0})
            ),
            mock.patch.object(wu, "shell_over", lambda: False),
            mock.patch.object(wu, "_is_front", lambda hwnd: next(fronts, True)),
            mock.patch.object(wu, "cancelled", lambda: False),
        ):
            self.assertTrue(wu.focus(5))
        alt, other = 0x12, sent[1][0]
        self.assertEqual(sent, [(alt, False), (other, False), (other, True), (alt, True)])
        self.assertNotEqual(other, alt)


class Looking(unittest.TestCase):
    """When a window counts as finished, on a clock of its own."""

    def look(self, *frames, first=False):
        clock = SimpleNamespace(now=100.0)

        class Fake(A.Agent):
            def window(self):
                return SimpleNamespace(hwnd=1, title="t", exe="msedge.exe", rect=(0, 0, 1000, 800))

            def read(self, win):
                return frames[min(len(frames) - 1, int((clock.now - 100) / 0.06))]

            def _check(self):
                pass

        job = Fake(lambda *a, **k: None, lambda: False, ask=None, confirm=None, apps=(), task="t")
        fake = SimpleNamespace(monotonic=lambda: clock.now, sleep=lambda s: setattr(clock, "now", clock.now + s))
        with mock.patch.object(A, "time", fake):
            rows = job.look(first)[1]
        return rows, clock.now - 100

    def test_a_page_with_only_text_does_not_wait_for_buttons(self):
        page = [control(f"Line {n}", TEXT, y=100 + 40 * n) for n in range(5)] + [
            control("Notes", TAB, y=10),
            control("Mail", TAB, y=10),
            control("Shop", TAB, y=10),
        ]
        rows, took = self.look(page, first=True)
        self.assertEqual(len(rows), 8)
        self.assertLess(took, 0.6)

    def test_a_page_with_buttons_is_used_as_soon_as_it_holds_still(self):
        self.assertLess(self.look([control(f"B{n}", BUTTON, y=100 + 40 * n) for n in range(4)], first=True)[1], 0.15)

    def test_an_empty_page_behind_many_tabs_gets_time(self):
        tabs = [control(name, TAB, y=10) for name in ("Notes", "Mail", "Shop")]
        page = tabs + [control(f"B{n}", BUTTON, y=100 + 40 * n) for n in range(4)]
        rows, took = self.look(*[tabs] * 15, page, first=True)
        self.assertEqual(len(rows), 7)
        self.assertLess(took, 1.2)


class Windows(unittest.TestCase):
    """The window in front, with a made-up Windows."""

    def job(self, front, **more):
        from ffdrive import window_actions as WA, winutil as wu

        focused = []
        fake = [front]

        def focus(hwnd, timeout=0):
            focused.append(hwnd)
            fake[0] = wu.Window(hwnd, "Chat", "x", 7, "msedge.exe", (0, 0, 900, 600))
            return True

        for one in (
            mock.patch.object(wu, "foreground", lambda: fake[0]),
            mock.patch.object(wu, "focus", focus),
            mock.patch.object(wu, "protected_reason", lambda w: None),
            mock.patch.object(wu, "user32", mock.MagicMock(**{"IsHungAppWindow.return_value": 0})),
            mock.patch.object(WA, "app_windows", lambda own: []),
            mock.patch.object(A.Agent, "_guard_fg", lambda self, hwnd: None),
            mock.patch.object(A.Agent, "_check", lambda self: None),
        ):
            one.start()
            self.addCleanup(one.stop)
        return (
            A.Agent(
                lambda *a, **k: None,
                lambda: False,
                ask=None,
                confirm=None,
                apps=("msedge.exe",),
                task="t",
                ui_pid=99,
                **more,
            ),
            focused,
            wu,
        )

    def test_a_sign_in_page_asks_the_person_and_the_step_waits(self):
        from ffdrive import winutil as wu

        job, _, _ = self.job(
            wu.Window(5, "Sign in to your account", "x", 7, "msedge.exe", (0, 0, 900, 600)),
            memo=dict(story=['type into "Title"'], facts=["Friday"]),
        )
        result = job.work()
        self.assertEqual(
            (result["status"], result["summary"]),
            ("asked", "This page wants you to sign in. Say “log me in”, or do it and say “continue”."),
        )
        self.assertEqual((result["story"], result["facts"]), (['type into "Title"'], ["Friday"]))

    def test_after_a_question_the_window_that_was_worked_in_comes_back(self):
        from ffdrive import winutil as wu

        job, focused, _ = self.job(wu.Window(8, "Freefall", "x", 99, "pythonw.exe", (0, 0, 300, 200)), focus_hwnd=11)
        for name, hwnd in (("Edge", 11), ("Notepad", 12), ("Edge", 11), ("Chat", 13), ("Notepad", 12)):
            job.belongs(SimpleNamespace(exe="msedge.exe", app=name, hwnd=hwnd))
        self.assertEqual(job.window().hwnd, 12)

    def test_a_password_field_is_looked_for_where_something_could_leak(self):
        from ffdrive import uia, winutil as wu

        win = wu.Window(5, "Welcome", "x", 7, "notepad.exe", (0, 0, 900, 600))
        for rows, asks in (
            ([control("Email", EDIT, value="a@example.org")], 1),
            ([control("Sign in", BUTTON)], 1),
            ([control("Next", BUTTON)], 0),
        ):
            job, _, _ = self.job(win)
            with (
                mock.patch.object(uia, "on_screen", lambda *a, **k: list(rows)),
                mock.patch.object(wu, "popups", lambda w: []),
                mock.patch.object(uia, "masks", return_value=[(1, 1, 9, 9)]) as masks,
            ):
                for _ in range(5):
                    read = job.read(win)
                self.assertEqual((masks.call_count, bool(read[0].get("locked"))), (asks, bool(asks)))

    def test_a_dropdown_that_cannot_be_read_is_not_called_set(self):
        from ffdrive import winutil as wu

        job, _, _ = self.job(wu.Window(5, "Form", "x", 7, "msedge.exe", (0, 0, 900, 600)))
        rows = [control("Day", COMBO, value="")]
        for held, good in (("", None), ("Friday", True), ("Monday", False)):
            job.read = lambda win: [dict(rows[0], value=held)]
            job.press_on, job.changed, job.write = lambda *a: True, lambda *a: True, lambda *a: None
            with mock.patch.object(wu, "key_tap", lambda *a: None):
                self.assertIs(job.choose(job.window(), rows[0], "Friday"), good)


class Closing(unittest.TestCase):
    def test_a_dialog_that_closes_while_it_looks_ends_nothing(self):
        """After “No” the dialog is still in front for a moment. What is in front afterwards counts."""
        from ffdrive import names, winutil as wu
        from ffdrive.router import _Unexpected

        dialog, folder = (
            wu.Window(n, title, "CabinetWClass", 7, "explorer.exe", (0, 0, 900, 600))
            for n, title in ((1, "Rename"), (2, "Papers"))
        )
        seen = iter([dialog])
        worker = A.Agent(
            lambda *a, **k: None,
            lambda: False,
            ask=None,
            confirm=None,
            apps=["explorer.exe"],
            task="Rename it",
            ui_pid=99,
        )
        worker.pause = lambda seconds: None
        with (
            mock.patch.object(wu, "foreground", lambda: next(seen, folder)),
            mock.patch.object(wu, "protected_reason", lambda w: None),
            mock.patch.object(wu, "input_desktop", lambda: "Default"),
            mock.patch.object(names, "usable", lambda *a: True),
        ):
            self.assertEqual(worker.window().hwnd, 2)
            flips = iter([dialog, folder] * 99)
            with mock.patch.object(wu, "foreground", lambda: next(flips)), self.assertRaises(_Unexpected):
                worker.window()  # windows that go on and on changing are no place to work in


class Unanswered(unittest.TestCase):
    """An app that does not answer for a moment, as a list that is just closing."""

    def test_the_first_look_may_fail(self):
        from ffdrive import uia, winutil as wu

        rows = [control("Save", 50000)]
        replies = iter([OSError("no answer"), rows])

        def on_screen(*a, **k):
            if isinstance(reply := next(replies), Exception):
                raise reply
            return reply

        worker = A.Agent(lambda *a, **k: None, lambda: False, ask=None, confirm=None, apps=["a.exe"], task="Save it")
        win = wu.Window(1, "A", "a", 1, "a.exe", (0, 0, 900, 700))
        with mock.patch.object(uia, "on_screen", on_screen), mock.patch.object(wu, "popups", lambda w: []):
            self.assertEqual([r["title"] for r in worker.read(win)], ["Save"])

    def test_windows_does_not_wait_twenty_seconds_for_an_app(self):
        import ctypes
        from ffdrive import uia, winutil as wu

        with uia.session(wu.user32.GetDesktopWindow()) as (_, _, engine):
            limit = ctypes.c_uint32()
            uia.call(engine, 62, (ctypes.c_void_p,), ctypes.byref(limit))
        self.assertLessEqual(limit.value, 3000)


class Work(unittest.TestCase):
    """The loop: a small page that reacts, and a model that answers from a script."""

    def setUp(self):
        self.page = dict(
            shown=[
                control("New event", BUTTON, y=100),
                control("Friday", TEXT, y=150),
                control("Search", EDIT, y=190, readonly=False),
                control("Today", BUTTON, y=230),
            ]
        )
        self.did, self.asked, self.questions, self.allow = [], [], [], True
        self.used, self.checks, self.told, self.eyes = [], [], [], []

    def worker(self, *answers, task="Add an event called Dentist on Friday", apps=("msedge.exe",), memo=None):
        case, answers = self, list(answers)

        class Fake(A.Agent):
            def look(self, first=False):
                exe = case.page.get("exe", "msedge.exe")
                return SimpleNamespace(
                    hwnd=case.page.get("hwnd", 1),
                    exe=exe,
                    app=exe[:-4],
                    rect=(0, 0, 1000, 800),
                    title=case.page.get("title", "t"),
                ), list(case.page["shown"])

            def press_on(self, win, row, how="click"):
                case.did.append((how, row["title"]))
                return case.page.get("after", {}).get(row["title"], lambda: True)() is not False

            def press_at(self, win, point, how="click"):
                case.did.append((how, point))
                return True

            def pull(self, win, start, end):
                case.did.append(("drag", start, end))
                return True

            def fill(self, win, row, text, replace):
                case.did.append(("type" if replace else "add", row["title"], text))
                return True

            def choose(self, win, row, option):
                case.did.append(("pick", row["title"], option))
                return True

            def here(self, text):
                case.did.append(("here", text))
                return True

            def hit(self, keys):
                case.did.append(("press", keys))

            def roll(self, win, row, way):
                case.did.append(("scroll", way))

            def mark(self, win, words):
                case.did.append(("select", words))
                return "eggs" in words

            def reveal(self, win, words):
                case.did.append(("find", words))
                return "Prices" if "price" in words else ""

            def text_of(self, win):
                return "All of the page. Opening hours: 9 to 5."

            def shut(self, win):
                case.did.append(("close", win.title))
                return True

            def start(self, name):
                case.did.append(("open", name))
                case.page.pop("opens", lambda: None)()
                case.page["exe"] = {"WhatsApp": "whatsapp.exe", "Outlook": "olk.exe", "Notepad": "notepad.exe"}.get(
                    name, "msedge.exe"
                )
                return case.page["exe"]

            def back(self):
                case.did.append(("back", ""))
                case.page.pop("exe", None)
                return True

            def picture(self, win, rows):
                case.eyes.append(win.app)
                return b"\xff\xd8picture", 0.5

            def changed(self, before, timeout=0):
                return case.page.pop("still", None) is None

            def focused(self, wait=0):
                return case.page.get("cursor", ("", ""))

            def pause(self, seconds):
                pass

            def folder(self):
                return case.page.get("folder", "")

            def others(self, win):
                return []

        def ask(text, use="act", jpeg=None, effort=""):
            case.used.append((use, bool(jpeg), effort))
            if use != "act":
                case.checks.append(text)
                known = case.page.get(use, "all of it -> #1\nyes" if use == "check" else "yes: it is there")
                return known.pop(0) if isinstance(known, list) else known
            case.questions.append(text)
            return answers.pop(0)

        def confirm(what, why):
            case.asked.append(what)
            return case.allow

        return Fake(
            lambda ev, **k: case.told.append((ev, k)),
            lambda: False,
            ask=ask,
            confirm=confirm,
            apps=apps,
            task=task,
            memo=memo,
        )

    def form(self):
        self.page["shown"] = [
            control("Title", EDIT, y=100, readonly=False),
            control("Day", COMBO, y=150, value="Monday"),
            control("Save", BUTTON, y=200),
            control("Cancel", BUTTON, y=240),
        ]

    # ---- what lies over a page
    def cookies(self, **after):
        shown = self.page["shown"]
        self.page["shown"] = [
            *shown,
            control("We use cookies to make this better.", TEXT, y=600),
            *[
                control(name, BUTTON, y=640 + 30 * n)
                for n, name in enumerate(("Accept all", "Reject all", "Manage cookies"))
            ],
        ]
        self.page["after"] = {"Reject all": lambda: self.page.update(shown=shown)} if not after else after

    def test_a_question_about_cookies_is_refused_first(self):
        """It needs neither the person nor the model."""
        self.cookies()
        result = self.worker("click New event\ndone: Created it.").work()
        self.assertEqual(self.did, [("click", "Reject all"), ("click", "New event")])
        self.assertNotIn("Accept all", self.questions[0])
        self.assertEqual((result["status"], result["actions"]), ("done", 1))
        self.assertIn("Reject all", " ".join(result["story"]))

    def test_a_question_about_cookies_that_stays_is_for_the_model(self):
        self.cookies(none=None)
        self.worker("click Manage cookies", "click New event\ndone: Created it.").work()
        self.assertEqual(self.did, [("click", "Reject all"), ("click", "Manage cookies"), ("click", "New event")])

    def test_whoever_talks_about_cookies_decides_himself(self):
        self.cookies()
        self.worker("click Accept all\ndone: Accepted them.", task="Accept the cookies").work()
        self.assertEqual(self.did, [("click", "Accept all")])

    # ---- what cannot be done
    def test_a_page_that_wants_an_account(self):
        """No other way leads around that, so the person hears it at once."""
        for why in (
            "Spotify requires an account to play the song.",
            "Playing the first song requires signing in.",
            "The article is only for subscribers.",
            "The site asks you to log in first.",
            "You need to be signed in to see it.",
            "This needs a paid subscription.",
            "It wants a login.",
        ):
            self.questions.clear()
            result = self.worker(f"stuck: {why}").work()
            self.assertEqual((result["status"], len(self.questions)), ("failed", 1), why)
        for why in (
            "There is no such button.",
            "The list of accounts is empty.",
            "The subscription page did not open.",
        ):
            self.questions.clear()
            self.worker(f"stuck: {why}", "click New event\ndone: Created it.").work()
            self.assertEqual(len(self.questions), 2, why)

    def test_stuck_twice_with_nothing_done_in_between(self):
        pages = [[control(f"Page {n}", TEXT, y=100), control("Next", BUTTON, y=150)] for n in ("one", "two", "three")]
        self.page["shown"] = pages[0]
        self.page["after"] = {"Next": lambda: self.page.update(shown=pages[1])}
        result = self.worker("click Next\nstuck: It is nowhere.", "stuck: It is nowhere.").work()
        self.assertEqual((result["status"], len(self.questions)), ("failed", 2))

    # ---- answers and actions
    def test_a_saved_note_is_known_by_its_window(self):
        for title, known in (("ideas.txt - Notepad", True), ("*ideas.txt - Notepad", False)):
            self.page.update(
                exe="notepad.exe", title=title, shown=[control("Text editor", DOC, y=100, value="tea", readonly=False)]
            )
            self.used.clear()
            self.checks.clear()
            self.page["check"] = "saved -> “%s” is saved\nyes" % title.partition(" - ")[0]
            self.page["still"] = True  # Ctrl+S changes nothing that could be seen in the text
            result = self.worker(
                "press ctrl+s\ndone: Saved it.",
                *["stuck: it does not save"] * 4,
                task="Save this file",
                apps=("notepad.exe",),
            ).work()
            self.assertEqual("is saved, nothing in it is unsaved" in self.checks[0], known, title)
            self.assertEqual(result["status"] == "done", known, (title, result))

    def test_one_answer_may_hold_several_actions(self):
        self.form()
        result = self.worker("type 1: Dentist\npick 2: Friday\nclick 3\ndone: Added Dentist on Friday.").work()
        self.assertEqual(self.did, [("type", "Title", "Dentist"), ("pick", "Day", "Friday"), ("click", "Save")])
        self.assertEqual(
            (result["status"], result["summary"], len(self.questions)), ("done", "Added Dentist on Friday.", 1)
        )

    def test_a_new_view_gives_a_new_list(self):
        self.page["after"] = {"New event": self.form}
        result = self.worker("click 1\ntype 3: Dentist", "type 1: Dentist\nclick 3\ndone: Added it.").work()
        self.assertEqual(
            self.did,
            [("click", "New event"), ("type", "Title", "Dentist"), ("click", "Save")],
            "field 3 of the old list is gone, so nothing was typed there",
        )
        self.assertIn('click "New event"', self.questions[1])
        self.assertEqual(result["status"], "done")

    def test_a_result_is_read_from_the_screen_and_not_guessed(self):
        self.page["shown"] = [
            control(name, BUTTON, y=40 * n) for n, name in enumerate(("Three", "Four", "Multiply by", "Equals"), 1)
        ]
        self.page["after"] = {"Equals": lambda: self.page["shown"].append(control("Display is 1,020", TEXT, y=10))}
        job = self.worker(
            "click Three #1\nclick Four #2\nclick Equals #4\ndone: 34 x 30 = 1,200.",
            "done: It is 1,020.",
            task="Work out 34 times 30",
        )
        self.assertEqual(job.work()["summary"], "It is 1,020.")
        self.assertIn("read the result", self.questions[1])
        self.form()
        self.page.pop("after")
        job = self.worker(
            "type Title #1: Dentist\npick Day #2: 15:00\nclick Save #3\ndone: Created Dentist at 15:00.",
            task="Dentist at 3 PM",
        )
        self.assertEqual(job.work()["status"], "done", "what was typed is known")

    def test_a_context_menu_a_drag_and_marking_words(self):
        self.page["shown"] = [
            control("Report", DATA, y=100),
            control("Archive", DATA, y=200),
            control("Text", DOC, y=300, value="milk eggs"),
        ]
        self.page["cursor"] = ("field", "Text")
        result = self.worker(
            "right Report #1\ndrag Report #1 to Archive #2\nselect: eggs\ntype: bread\ndone: Did it."
        ).work()
        self.assertEqual(
            self.did, [("right", "Report"), ("drag", (200, 115), (200, 215)), ("select", "eggs"), ("here", "bread")]
        )
        self.assertEqual(result["status"], "done")

    def test_a_place_that_is_scrolled_away_is_found_and_the_whole_page_can_be_read(self):
        self.page["read"] = "answer: They are open from 9 to 5.\n- open 9 to 5"
        result = self.worker(
            "find: the price list",
            "read: When are they open?",
            "done: They are open from 9 to 5.",
            task="When is the shop open",
        ).work()
        self.assertEqual(self.did, [("find", "the price list")])
        self.assertIn("Opening hours", self.checks[0])
        self.assertIn("open from 9 to 5", self.questions[2])
        self.assertEqual(result["summary"], "They are open from 9 to 5.")

    def test_a_list_that_loads_more_is_gone_down_until_the_name_is_there(self):
        self.page["shown"] = [control(f"Person {n}", DATA, y=50 + 40 * n) for n in range(12)]
        job = self.worker("find: Zoe Hart", "done: Opened.", task="Open the chat with Zoe Hart")
        plunged = []
        job.plunge = lambda win, row: plunged.append(row["title"])
        job.reveal = lambda win, words: "Zoe Hart" if len(plunged) > 3 else ""
        job.work()
        self.assertEqual(len(plunged), 4)
        with (
            mock.patch("ffdrive.winutil.glide", return_value=True),
            mock.patch("ffdrive.window_actions.wheel") as wheel,
        ):
            A.Agent.plunge(SimpleNamespace(stopped=lambda: False), None, control("Person", ROW))
        self.assertGreater(wheel.call_args[0][0], 0, "down")
        self.assertIn('"Zoe Hart" is on the screen now', self.questions[1])

    def test_closing_a_window(self):
        self.worker("close\ndone: Closed it.", task="Close this window").work()
        self.assertEqual(self.did, [("close", "t")])

    def test_a_sum_is_typed_into_the_calculator_and_nothing_else_is(self):
        self.page.update(
            exe="applicationframehost.exe",
            title="Calculator",
            shown=[control(name, BUTTON, y=40 * n) for n, name in enumerate(("One", "Two", "Plus", "Equals"), 1)],
        )
        self.worker(
            "type: 12+15+19\npress enter",
            "done: It is 46.",
            task="Add up 12, 15 and 19",
            apps=("applicationframehost.exe",),
        ).work()
        self.assertEqual(self.did, [("here", "12+15+19"), ("press", "enter")])
        self.did = []
        self.worker(
            "type: hello", "stuck: no", "stuck: no", task="Say hello", apps=("applicationframehost.exe",)
        ).work()
        self.assertEqual(self.did, [])
        self.page["title"] = "Settings"
        self.worker(
            "type: 12+15", "stuck: no", "stuck: no", task="Add up 12 and 15", apps=("applicationframehost.exe",)
        ).work()
        self.assertEqual(self.did, [])

    def test_typing_where_the_cursor_is(self):
        self.page["cursor"] = ("field", "New folder")
        self.assertEqual(
            self.worker(
                "press ctrl+shift+n\ntype: Invoices\npress enter\ndone: Created it.",
                task="Create a folder called Invoices",
            ).work()["status"],
            "done",
        )
        self.assertEqual(self.did, [("press", "ctrl+shift+n"), ("here", "Invoices"), ("press", "enter")])
        self.page["cursor"], self.did = ("", ""), []
        self.worker("type: Invoices\ndone: Created it.", "stuck: no field", "stuck: no field").work()
        self.assertEqual(self.did, [], "there is no cursor")
        self.assertIn("the cursor is in no field", self.questions[-1])

    # ---- checking
    def test_done_counts_only_after_a_second_look(self):
        self.form()
        self.page["check"] = ["no: Day still says Monday", "Dentist -> field Title\nFriday -> dropdown Day\nyes"]
        result = self.worker(
            "type 1: Dentist\nclick 3\ndone: Added it.", "pick 2: Friday\nclick 3\ndone: Added it on Friday."
        ).work()
        self.assertEqual((result["status"], result["summary"]), ("done", "Added it on Friday."))
        self.assertIn("Day still says Monday", self.questions[1])
        self.assertIn("Added it.", self.checks[0], "the claim is told")
        self.assertIn("dropdown Day", self.checks[0], "and what is on the screen")

    def test_what_cannot_be_confirmed_is_not_called_done(self):
        self.form()
        self.page["check"] = "no: There is no event on Friday"
        result = self.worker(*["click 3\ndone: Added it."] * 9).work()
        self.assertEqual(result["status"], "unverified")
        self.assertIn("There is no event on Friday", result["summary"])
        self.assertLessEqual(len(self.questions), 4)

    def test_the_check_sees_what_the_other_windows_of_the_task_showed(self):
        """The cart is in the shop and the note in Notepad. Whoever sees only one of them doubts the other."""

        def bought():
            self.page["shown"].append(control("Cart: Nova", TEXT, y=300))

        def notepad():
            self.page.update(title="Note", hwnd=2, shown=[control("Text editor", DOC, y=100, value="", readonly=False)])

        self.page.update(after={"New event": bought}, opens=notepad)
        result = self.worker(
            "click New event #1\nopen Notepad",
            "type Text editor #1: Nova\ndone: Bought it and wrote it down.",
            task="Buy the Nova and write its name in Notepad",
        ).work()
        self.assertEqual(result["status"], "done")
        shop, now = self.checks[-1].split("On the screen now:")
        self.assertIn("Cart: Nova", shop, "as it was after the last click there")
        self.assertIn("Text editor", now)

    def test_a_check_may_need_a_picture(self):
        self.form()
        self.page["check"] = ["look", "yes: the drawing shows it"]
        self.assertEqual(self.worker("click 3\ndone: Saved.").work()["status"], "done")
        self.assertEqual(
            [use for use in self.used if use[0] == "check"], [("check", False, "low"), ("check", True, "low")]
        )

    def test_the_verdict_is_the_last_line_of_a_check(self):
        for answer, status in (
            ("milk -> checkbox Milk #3\neggs -> missing\nno: eggs are missing", "unverified"),
            ("Monday -> dropdown Day #2\nClaim -> #3\nyes", "done"),
            ("No answer -> #2\nVerdict: yes = all of it is there", "done"),
        ):
            self.form()
            self.page["check"] = answer
            self.assertEqual(self.worker(*["click Save #3\ndone: Saved."] * 3).work()["status"], status, answer)

    def test_a_proof_names_something_that_is_there(self):
        rows = [
            control("Work", DATA, selected=True),
            control("Paint", A.TAB),
            control("Text editor", DOC, value="Buy the Nova lamp"),
        ]
        for words in ("Paint on the Work list (#15)", "tab Paint", "#2", 'the document says "the nova lamp"'):
            self.assertTrue(A.proof_of(words, rows), words)
        for words in ("item Dentist #2", "shown by the screen", "missing: Paint", "#9", ""):
            self.assertFalse(A.proof_of(words, rows), words)
        self.assertTrue(A.proof_of("checkbox shown, off", rows, what="Paint "))
        self.assertFalse(A.proof_of("missing", rows, what="Paint "))
        self.assertFalse(A.proof_of("shown", rows, what="Dentist"))
        self.assertTrue(A.proof_of("the cart holds Sola X2", [control("Sola X2 4.8 stars", DATA)]))
        self.assertTrue(A.proof_of("Cart: Nova", rows, "button Cart: Nova\ntext 59 dollars"), "seen before")

    def test_an_order_is_not_done_without_doing_anything(self):
        self.page["check"] = "Dentist -> missing\nno: There is no Dentist"
        result = self.worker(*["done: Added Dentist on Friday."] * 4).work()
        self.assertNotEqual(result["status"], "done")
        self.assertTrue(self.checks)

    def test_the_story_says_what_a_click_changed(self):
        self.form()
        self.page["after"] = {"Save": lambda: self.page["shown"].append(control("Title is required", TEXT, y=300))}
        self.worker("click Save #3", "stuck: no title", "stuck: no title").work()
        self.assertIn('click "Save": new: text "Title is required"', self.questions[1])

    def test_a_form_that_refuses_does_not_go_on_for_ever(self):
        self.form()
        self.page["still"] = True
        job = self.worker(*[f"type Title #1: Try {n}\nclick Save #3" for n in range(40)])
        job.changed = lambda before, timeout=0: False
        self.assertEqual(job.work()["status"], "failed")
        self.assertLess(len(self.questions), 9)

    def test_what_loses_or_permits_something_is_asked_for(self):
        for text, button, asks in (
            ("list.txt already exists. Do you want to replace it?", "Yes", True),
            ("Do you want to save changes?", "Don't save", True),
            ("Saved successfully", "OK", False),
            ("This site wants to use your microphone", "Allow this time", True),
            ("We use cookies", "Accept all", False),
            ("", "Uninstall", True),
        ):
            self.asked.clear()
            self.page = dict(shown=[control(text, TEXT, y=100), control(button, BUTTON, y=150)])
            self.worker(
                f"click {button} #2\ndone: Closed it.", *["done: Closed it."] * 3, task="Go on with the letter"
            ).work()
            self.assertEqual(bool(self.asked), asks, button)

    def test_keys_and_drags_that_send_or_delete_are_asked_for(self):
        for answer, cursor, asks in (
            ("press alt+s", ("field", "Body"), True),
            ("press space", ("button", "Send"), True),
            ("press space", ("button", "Play"), False),
            ("drag Today #4 to Recycle Bin #5", ("", ""), True),
        ):
            self.setUp()
            self.page["shown"].append(control("Recycle Bin", DATA, y=300))
            self.page["cursor"], self.allow = cursor, False
            result = self.worker(answer, *["stuck: no"] * 3, task="Go on").work()
            self.assertEqual((bool(self.asked), result["status"] == "blocked"), (asks, asks), answer)

    def test_two_things_with_one_name_can_be_told_apart(self):
        rows = [
            dict(control("Alex Kim", DATA, y=y), above=above) for y, above in ((100, "Sales team"), (200, "Friends"))
        ]
        self.assertIn('[after "Friends"]', A.written(rows))

    def test_an_answer_without_any_action_needs_no_check(self):
        self.assertEqual(self.worker("done: Friday is free.", task="Is Friday free").work()["status"], "done")
        self.assertEqual(self.checks, [])

    def test_done_is_not_believed_when_the_last_click_did_nothing(self):
        self.form()
        self.page["still"] = True
        result = self.worker(
            "click 3\ndone: Saved.", "stuck: Save does not react.", "stuck: Save does not react."
        ).work()
        self.assertIn("nothing on the screen changed", self.questions[1])
        self.assertEqual(result["status"], "failed")

    def test_done_is_not_believed_when_the_answer_says_that_something_is_left(self):
        self.form()
        job = self.worker(
            "type 1: Pens\ndone: Added pens. I can't add paper without the updated controls.",
            "type 1: Paper\ndone: Added both.",
        )
        self.assertEqual(job.work()["summary"], "Added both.")
        self.assertIn("something is left", self.questions[1])
        self.assertEqual(
            self.worker("done: You can't park there on Sundays.").work()["summary"],
            "You can't park there on Sundays.",
            "an answer is an answer",
        )

    # ---- trouble
    def test_after_trouble_it_looks_at_a_picture_and_thinks_longer(self):
        self.form()
        job = self.worker("click Nowhere #9", "click Nothing #8", "click 3\ndone: Saved.")
        self.assertEqual(job.work()["status"], "done")
        self.assertEqual(
            [u for u in self.used if u[0] == "act"],
            [("act", False, "low"), ("act", False, "low"), ("act", True, "medium")],
        )
        self.assertIn("another way", self.questions[2])
        self.assertNotIn("another way", self.questions[1])

    def test_it_does_not_give_up_at_the_first_wall(self):
        result = self.worker("stuck: There is no such button.", "click 1\ndone: Found it.").work()
        self.assertEqual((result["status"], self.did), ("done", [("click", "New event")]))
        self.assertEqual(self.used[1], ("act", True, "medium"))

    def test_when_it_cannot_be_done_the_person_hears_why_and_what_is_left(self):
        self.page["explain"] = (
            "The button New event does not react. You could open the calendar in a new tab and try again."
        )
        result = self.worker("click 1", "stuck: It does not react.", "stuck: Still nothing.").work()
        self.assertEqual((result["status"], result["summary"]), ("failed", self.page["explain"]))
        self.assertIn("Still nothing.", self.checks[-1])

    def test_the_explanation_knows_how_it_is_now_and_not_only_what_was_tried(self):
        self.page["explain"] = "It is on Monday."
        self.page["check"] = "no: the event is on Monday, not Friday"
        self.worker(
            "click New event\ndone: Created it for Friday.", "stuck: It stays on Monday.", "stuck: It stays there."
        ).work()
        self.assertIn("The last check of the result found: the event is on Monday, not Friday", self.checks[-1])
        self.assertIn("On the screen now", self.checks[-1])
        self.assertIn("New event", self.checks[-1].partition("On the screen now")[2])

    def test_it_does_not_go_round_in_circles(self):
        self.page["still"] = True
        result = self.worker(*["click 1"] * 30).work()
        self.assertEqual(result["status"], "failed")
        self.assertLessEqual(len(self.questions), 7)

    # ---- pictures
    def test_a_window_without_names_is_worked_by_picture(self):
        self.page["shown"] = [control("Canvas", GROUP, 0, 0, 1000, 800), control("Untitled", TEXT)]
        self.page["cursor"] = ("", "")
        result = self.worker("click at 100,200: the red circle\ndone: Clicked it.", task="Click the red circle").work()
        self.assertEqual((self.did, result["status"]), ([("click", (200, 400))], "done"))
        self.assertEqual(self.used[0], ("act", True, "low"))

    def test_a_place_in_a_picture_that_is_a_control_is_that_control(self):
        self.form()
        self.page["shown"].append(control("Send", BUTTON, 400, 400, 100, 40))
        self.allow = False
        result = self.worker("look", "click at 220,210: the arrow", task="Press the arrow").work()
        self.assertEqual(
            (self.did, self.asked, result["status"]),
            ([], ['Click "Send". Day: Monday'], "blocked"),
            "what is filled in is told, too",
        )

    def test_no_place_is_clicked_without_a_picture(self):
        self.form()
        self.worker("click at 100,100: Save", "click 3\ndone: Saved.").work()
        self.assertEqual(self.did, [("click", "Save")])
        self.assertIn("no picture", self.questions[1])

    # ---- apps
    def test_the_list_of_an_app_that_came_up_by_itself_is_not_shared(self):
        self.page["exe"] = "bank.exe"
        result = self.worker("click 1\ndone: Opened.", task="Open the event").work()
        self.assertEqual((self.did, result["status"]), ([("back", ""), ("click", "New event")], "done"))
        self.assertNotIn("bank", self.questions[0].split("New event")[1])

    def test_an_app_that_opened_through_a_click_belongs_to_the_task(self):
        self.page["after"] = {"New event": lambda: self.page.update(exe="winword.exe") or True}
        result = self.worker("click 1", "click 4\ndone: Did it.").work()
        self.assertEqual((self.did, result["status"]), ([("click", "New event"), ("click", "Today")], "done"))

    def test_opening_what_the_task_names_or_needs(self):
        self.worker("open WhatsApp", "click 1\ndone: Opened.", task="Open Asha on WhatsApp").work()
        self.assertEqual(self.did, [("open", "WhatsApp"), ("click", "New event")])
        self.assertNotIn("scope", [use for use, _, _ in self.used])
        self.setUp()
        self.worker("open Outlook", "click 1\ndone: Opened.", task="Read my last mail").work()
        self.assertEqual(self.did, [("open", "Outlook"), ("click", "New event")])
        self.assertIn("Read my last mail", self.checks[0])
        self.assertNotIn("New event", self.checks[0], "whoever decides that sees nothing of the page")
        self.setUp()
        self.page["scope"] = "no"
        self.worker("open Outlook", "stuck: No.", "stuck: No.", task="Open the event").work()
        self.assertEqual(self.did, [])
        self.assertIn("does not belong to the task", self.questions[1])

    def test_going_back_to_a_window_of_this_task_needs_no_permission(self):
        job = self.worker("open Notepad", "open Edge", "click 1\ndone: Done.", task="Write the event into notepad")
        job.been = {"Edge": 1}
        job.work()
        self.assertEqual(self.did, [("open", "Notepad"), ("open", "Edge"), ("click", "New event")])
        self.assertNotIn("scope", [use for use, _, _ in self.used])

    # ---- memory within a task
    def test_what_was_kept_is_told_with_every_later_question(self):
        self.page["after"] = {"Plain Calendar": self.form}
        self.page["shown"].append(control("Plain Calendar", TAB, y=20))
        job = self.worker(
            "keep: Lunch, Friday 13:00, Blue Door\nclick Plain Calendar #5",
            "type Title #1: Lunch\ndone: Put it in the calendar.",
            task="Put the lunch from this mail in my calendar",
        )
        self.assertEqual(job.work()["status"], "done")
        self.assertNotIn("You kept", self.questions[0])
        self.assertIn("You kept: Lunch, Friday 13:00, Blue Door", self.questions[1])
        self.assertEqual(self.did, [("click", "Plain Calendar"), ("type", "Title", "Lunch")])

    def test_the_page_that_was_just_left_can_still_be_read(self):
        def turn():
            self.page.update(title="Notes", hwnd=2)
            self.form()

        self.page["after"] = {"New event": turn}
        self.page["shown"].append(control("Meet Tom at noon", TEXT, y=300))
        self.worker("click 1", "type 1: Tom\ndone: Wrote it.").work()
        self.assertNotIn("page before", self.questions[0])
        self.assertIn("Meet Tom at noon", self.questions[1].split("page before")[1])

    def test_a_task_goes_on_where_it_was_interrupted(self):
        self.form()
        self.worker("click 3\ndone: Saved.", memo=dict(story=['type into "Title"'], facts=["Dentist, Friday"])).work()
        self.assertIn('type into "Title"', self.questions[0])
        self.assertIn("You kept: Dentist, Friday", self.questions[0])

    def test_the_person_can_follow_what_is_going_on(self):
        self.form()
        self.worker("now: Writing the title\ntype 1: Dentist\nkeep: Friday", "click 3\ndone: Saved.").work()
        told = [more for ev, more in self.told if ev == "progress"]
        self.assertEqual(told[0]["now"], "Writing the title")
        self.assertEqual((told[-1]["facts"], told[-1]["story"][0]), (["Friday"], 'type into "Title"'))

    # ---- the person decides
    def test_sending_asks_the_person_first(self):
        self.page["shown"] = [
            control("Type a message", EDIT, y=300, readonly=False, value="hi"),
            control("Send", BUTTON, x=400, y=300),
            control("Asha Rao", TEXT),
            control("Back", BUTTON, y=20),
        ]
        result = self.worker("type 1: hi\nclick 2\ndone: Sent.", task='Send "hi" to Asha').work()
        self.assertEqual(
            (self.asked, result["status"], self.did[-1]),
            (['Click "Send". It goes to Asha Rao. Type a message: hi'], "done", ("click", "Send")),
        )
        self.setUp()
        self.page["shown"] = [
            control("Type a message", EDIT, y=300, readonly=False, value="hi"),
            control("Send", BUTTON, x=400, y=300),
            control("Asha Rao", TEXT),
            control("Back", BUTTON, y=20),
        ]
        self.allow = False
        result = self.worker("type 1: hi\nclick 2\ndone: Sent.", task='Send "hi" to Asha').work()
        self.assertEqual((self.did, result["status"]), ([("type", "Type a message", "hi")], "blocked"))

    def test_enter_in_a_message_box_counts_as_sending(self):
        self.page.update(
            shown=[
                control("Type a message", EDIT, y=300, readonly=False, value="hi"),
                control("Asha Rao", TEXT),
                control("Back", BUTTON, y=20),
                control("Call", BUTTON, y=60),
            ],
            cursor=("field", "Type a message"),
        )
        self.worker("press enter\ndone: Sent.", task='Send "hi" to Asha').work()
        self.assertEqual(self.asked, ['Press Enter in "Type a message". It goes to Asha Rao. Type a message: hi'])
        self.setUp()
        self.page["cursor"] = ("field", "Search")
        self.worker("press enter\ndone: Searched.", task="Search for shoes").work()
        self.assertEqual((self.asked, self.did), ([], [("press", "enter")]))

    def test_enter_on_a_button_is_a_click_on_it(self):
        self.page["cursor"] = ("button", "Delete")
        self.allow = False
        self.assertEqual(self.worker("press enter", task="Tidy up").work()["status"], "blocked")
        self.assertEqual(self.asked, ['Press Enter on "Delete"'])
        self.setUp()
        self.page["cursor"] = ("button", "OK")
        self.worker("press enter\ndone: Fine.", task="Close that message").work()
        self.assertEqual((self.asked, self.did), ([], [("press", "enter")]))

    def test_a_question_goes_to_the_person(self):
        result = self.worker("keep: two people\nask: Which Asha, Rao or Iyer?").work()
        self.assertEqual(
            (result["status"], result["summary"], result["facts"]),
            ("asked", "Which Asha, Rao or Iyer?", ["two people"]),
        )

    # ---- nothing goes out twice, to the wrong person or unseen
    CHATS = (
        "Ravi Kumar 9:10 PM the parcel is here",
        "Asha Rao 9:05 PM see you",
        "Asha Rao Work 8:00 PM the slides are ready",
    )

    def chat(self, open_, box="Type a message", chats=CHATS, text="hi", **page):
        self.page.update(
            dict(
                shown=[control(c, DATA, 0, 60 + 50 * n, 360) for n, c in enumerate(chats)]
                + [
                    control(open_, TEXT, 420, 20),
                    control(box, EDIT, 400, 700, 500, readonly=False, value=text),
                    control("Send", BUTTON, 920, 700, 60),
                ],
                cursor=("field", box),
            ),
            **page,
        )

    def test_a_message_does_not_go_to_a_name_with_one_word_more(self):
        self.chat("Asha Rao Work")
        self.page["after"] = {"Asha Rao 9:05 PM see you": lambda: self.chat("Asha Rao")}
        result = self.worker(
            "type Type a message: hi\nclick Send",
            "click Asha Rao 9:05 PM see you\ntype Type a message: hi\nclick Send\ndone: Sent.",
            task='Send "hi" to Asha Rao',
        ).work()
        self.assertEqual(self.asked, ['Click "Send". It goes to Asha Rao. Type a message: hi'])
        self.assertIn('"Asha Rao Work", but the task says "Asha Rao"', self.questions[1])
        self.assertEqual((self.did.count(("click", "Send")), result["status"]), (1, "done"))

    def test_the_other_way_round_and_by_enter(self):
        self.chat("Asha Rao")
        self.worker("press enter", "stuck: no", "stuck: no", task="Tell Asha Rao Work that the slides are fine").work()
        self.assertEqual((self.asked, self.did), ([], []))

    def test_enter_does_not_go_where_the_cursor_went_meanwhile(self):
        self.chat("Asha Rao")
        job = self.worker("press enter", "stuck: no", "stuck: no", task="Tell Asha Rao hi")
        job.confirm = lambda what, why: self.page.update(cursor=("button", "Call")) or True
        job.work()
        self.assertEqual(self.did, [])

    def test_when_only_the_longer_name_exists_the_person_hears_both(self):
        self.chat("Asha Rao Work", chats=("Ravi Kumar 9:10 PM hello", "Asha Rao Work 8:00 PM hello"))
        self.worker("click Send", "click Send\ndone: Sent.", task="Tell Asher Rao hi").work()
        self.assertEqual(
            self.asked, ['Click "Send". This chat is Asha Rao Work, you said Asha Rao. Type a message: hi']
        )

    def test_a_chat_that_says_no_name_of_the_task_is_told(self):
        self.chat("Weekend Trip")
        self.worker("click Send", "click Send\ndone: Sent.", task="Tell Asha Rao hi").work()
        self.assertEqual(
            self.asked, ['Click "Send". This chat is headed Weekend Trip, you said Asha Rao. Type a message: hi']
        )

    def test_a_misheard_name_does_not_go_to_whoever_is_open(self):
        """“No, send it to Noor instead” was heard as NOR, and the chat of the first one was still open."""
        chats = ("Asha Rao 9:05 PM see you", "Noor 9:10 PM ok")
        self.chat("Asha Rao", chats=chats)
        self.page["after"] = {"Noor 9:10 PM ok": lambda: self.chat("Noor", chats=chats)}
        result = self.worker(
            "click Send",
            "click Noor 9:10 PM ok\ntype Type a message: hi\nclick Send\ndone: Sent.",
            task='Send "hi" to NOR in the messaging app.',
        ).work()
        self.assertEqual(self.asked, ['Click "Send". This chat is headed Noor. Type a message: hi'])
        self.assertIn('headed "Asha Rao", but the task says "NOR"', self.questions[1])
        self.assertEqual(result["status"], "done")

    def test_a_save_in_an_app_that_was_silent_is_not_pressed_again(self):
        """It woke up and only moved. The first press had worked, and Save was pressed a second time."""
        self.page["shown"] = [control("Save", BUTTON), control("Not saved", TEXT, y=100)]
        job = self.worker("click Save", "click Save", "done: Saved.", *["stuck: I do not know."] * 4, task="Press Save")
        job.awake = lambda win: time.sleep(1.05) if self.did and not job.slow else None
        moved = iter(range(1, 99))
        self.page["after"] = {
            "Save": lambda: self.page.update(
                shown=[control("Save", BUTTON, y=next(moved)), control("Not saved", TEXT, y=100)]
            )
        }
        job.work()
        self.assertEqual(self.did.count(("click", "Save")), 1)
        self.assertIn("not done a second time", " ".join(self.questions))

    def test_a_slow_save_that_closed_its_window_has_worked(self):
        self.page["shown"] = [control("Save", BUTTON)]
        job = self.worker("click Save", "done: Saved.", *["stuck: I do not know."] * 4, task="Press Save")
        job.awake = lambda win: time.sleep(1.05) if self.did and not job.unsure else None
        self.page["after"] = {
            "Save": lambda: self.page.update(hwnd=99, title="Calendar", shown=[control("Save", BUTTON, y=5)])
        }
        job.work()
        self.assertEqual((job.unsure, sum(job.silent.values())), (set(), 0))

    def test_a_file_that_is_there_already_is_the_persons_decision(self):
        """It clicked on “Compare info” and “Continue” and then looked for the file for a minute."""
        shown = [
            control("Replace the file in the destination", BUTTON),
            control("Skip this file", BUTTON, y=100),
            control("Compare info for both files", BUTTON, y=200),
        ]
        for task, asks in (
            ("Move notes into Archive", True),
            ("Move notes into Archive and replace the old one", False),
            ("Move notes into Archive\nThe user answered: the first one", False),
        ):
            self.setUp()
            self.page.update(shown=shown, exe="explorer.exe")
            result = self.worker(*["stuck: no"] * 5, task=task, apps=("explorer.exe",)).work()
            self.assertEqual(result["summary"] == A.TAKEN, asks, task)

    def test_what_was_cut_and_not_pasted_is_not_moved(self):
        self.page["shown"] = [control("Cut", BUTTON), control("Paste", BUTTON, y=100), control("Archive", ROW, y=200)]
        turn = self.worker(
            "click Cut",
            "double Archive\ndone: Moved it.",
            "click Paste\ndone: Moved it.",
            "done: Moved it.",
            task="Move the file notes into Archive",
        )
        self.assertEqual(turn.work()["status"], "done")
        self.assertIn(("click", "Paste"), self.did)
        self.assertEqual(sum("never pasted" in q for q in self.questions[2:3]), 1)

    def test_a_silent_app_is_looked_at_again_after_it_woke_up(self):
        """Windows had made a picture of it. The news were read from that, and Save was pressed twice."""
        self.page["shown"] = [control("Save", BUTTON), control("Not saved", TEXT, y=100)]
        frames = [
            [control("Save", BUTTON), control("Test (Not Responding)", TEXT, y=5), control("Not saved", TEXT, y=100)],
            [control("Save", BUTTON), control("Saved", TEXT, y=100)],
        ]
        job = self.worker("click Save", "done: Saved.", *["stuck: I do not know."] * 4, task="Press Save")
        job.awake = lambda win: time.sleep(1.05) if self.did and frames else None
        job.pause = lambda seconds: self.page.update(shown=frames.pop()) if frames else None
        self.page["after"] = {"Save": lambda: self.page.update(shown=frames.pop(0))}
        job.work()
        self.assertIn("Saved", self.questions[1].split("Done so far")[1].split("button Save")[0])

    def test_an_app_that_falls_silent_a_moment_after_the_click(self):
        """Right after the click it still answered, so it did not count as slow. It only moved, and Save was pressed again."""
        self.page["shown"] = [control("Save", BUTTON), control("Not saved", TEXT, y=100)]
        job = self.worker("click Save", "click Save", "done: Saved.", *["stuck: I do not know."] * 4, task="Press Save")
        moved = iter(range(1, 99))
        self.page["after"] = {
            "Save": lambda: self.page.update(
                shown=[control("Save", BUTTON, y=next(moved)), control("Not saved", TEXT, y=100)]
            )
        }
        changed = job.changed

        def silent(before, timeout=1.2):
            job.hung = True
            return changed(before, timeout)

        job.changed, job.pause = silent, lambda seconds: None
        job.work()
        self.assertEqual(self.did.count(("click", "Save")), 1)

    def test_a_message_that_lies_over_the_page_is_pointed_out_once(self):
        self.page["shown"] = [control("Add", BUTTON), control("Not now", BUTTON, y=300)]
        self.page["after"] = {"Add": lambda: False}
        self.worker("click Add", "click Add", "click Add", *["stuck: no"] * 4).work()
        self.assertIn("“Not now” is on the screen", self.questions[1])
        self.assertEqual(self.questions[2].count("is on the screen. A message"), 1)
        self.assertNotIn("“Not now” is on the screen", self.questions[0])

    def test_what_a_page_does_not_keep_is_said_and_not_added_for_ever(self):
        self.page["shown"] = [
            control("Add an item", EDIT, y=100, readonly=False, value="Rice"),
            control("Add", BUTTON, x=300, y=100),
            control("Milk", TEXT, y=200),
        ]
        self.page["check"] = "no: Rice is not in the list"
        self.page["explain"] = "The list did not keep the rice."
        turn = "type Add an item: Rice\nclick Add\ndone: Added rice."
        result = self.worker(
            turn,
            turn,
            "stuck: The list does not keep it.",
            "stuck: It is not kept.",
            "stuck: It is not kept.",
            task="Add rice to the list",
        ).work()
        self.assertEqual((self.asked, result["status"]), ([], "failed"))

    def test_a_click_into_a_field_called_add_is_no_adding(self):
        """A banner lay over it, so nothing changed. Then the person was asked whether to add it “again”."""
        self.page["shown"] = [
            control("Add an item", EDIT, y=100, value=""),
            control("Add", BUTTON, x=300, y=100),
            control("Milk", TEXT, y=200),
        ]
        job = self.worker(
            "click Add an item",
            "click Add an item\ntype Add an item: tea\nstuck: no",
            "stuck: no",
            "stuck: no",
            task="Add tea to the list",
        )
        job.changed = lambda before, timeout=0: False
        job.work()
        self.assertEqual((self.asked, job.unsure), ([], set()))
        self.assertNotIn("not done a second time", " ".join(self.questions))

    def test_two_names_that_look_alike_are_two_people(self):
        self.chat("Prakash", chats=("Priya 9:05 PM see you", "Prakash 9:10 PM ok"))
        self.worker("click Send", "click Send\ndone: Sent.", task="Tell Priya hi").work()
        self.assertEqual(self.asked, ['Click "Send". This chat is headed Prakash, you said Priya. Type a message: hi'])

    def test_when_the_window_is_gone_the_person_still_hears_what_was_done(self):
        from ffdrive.router import _Unexpected

        self.page["explain"] = "The message was sent."
        job = self.worker("stuck: It is gone.")

        def gone(*a, **k):
            raise _Unexpected("the window is closed")

        job.look = gone
        self.assertEqual(job.give_up("It is gone.")["summary"], "The message was sent.")

    def test_what_only_shows_something(self):
        for kind, name, shows in (
            (A.LINK, "Resend", False),
            (A.LINK, "Checkout", False),
            (A.LINK, "Unfollow", False),
            (A.LINK, "Details", True),
            (BUTTON, "All off", False),
            (BUTTON, "All mail", True),
            (BUTTON, "Drafts", True),
            (DATA, "Mark Weber 9:05 PM hi", True),
            (DATA, "Order 4711", True),
            (BUTTON, "Archive", False),
        ):
            self.assertEqual(A.looks(control(name, kind)), shows, name)

    def test_an_add_button_is_known_again_when_the_price_above_it_changed(self):
        def shop(price, cart):
            self.page["shown"] = [
                control(f"{price} dollars", TEXT, y=100),
                control("Add to cart", BUTTON, y=140),
                control(f"Cart: {cart}", TEXT, y=300),
            ]

        shop(59, "empty")
        self.page["after"] = {"Add to cart": lambda: shop(159, "lamp")}
        self.page["check"] = "no: it costs 159 dollars"
        self.worker(
            "click Add to cart\ndone: Added the lamp.",
            "click Add to cart\ndone: Removed the lamp.",
            "stuck: It cannot be removed.",
            "stuck: There is no way.",
            task="Put the lamp in the cart if it costs less than 80 dollars",
        ).work()
        self.assertEqual(self.did, [("click", "Add to cart")])

    def test_the_person_hears_whose_chat_it_is_when_the_name_was_misheard(self):
        """They can't look it up quickly, and a yes would send it to whoever is open."""
        self.chat("Noor", chats=("Noor 9:10 PM hello", "Ravi Kumar 8:00 PM hello"))
        self.worker("click Send\ndone: Sent.", task="Send hi to NOR").work()
        self.assertEqual(self.asked, ['Click "Send". This chat is headed Noor. Type a message: hi'])

    def test_an_empty_message_box_is_not_sent(self):
        """After the change to another chat the text is gone. The person would say yes to nothing."""
        self.chat("Asha Rao", text="")
        result = self.worker(
            "click Send\ndone: Sent.", "type Type a message: hi\nclick Send\ndone: Sent.", task="Tell Asha Rao hi"
        ).work()
        self.assertEqual((len(self.asked), self.did.count(("click", "Send")), result["status"]), (1, 1, "done"))
        self.assertIn("is empty", self.questions[1])

    def test_a_picture_without_words_can_be_sent(self):
        self.chat("Asha Rao", text="")
        self.worker("click Send", "click Send\ndone: Sent.", task="Send Asha Rao the picture that is attached").work()
        self.assertEqual(self.asked, ['Click "Send". It goes to Asha Rao. The message box is empty'])

    def test_a_chat_that_changed_while_the_person_was_thinking_gets_nothing(self):
        self.chat("Asha Rao")
        job = self.worker("click Send", "stuck: no", "stuck: no", task="Tell Asha Rao hi")
        job.confirm = lambda what, why: self.chat("Ravi Kumar") or True
        job.work()
        self.assertEqual(self.did, [])

    def test_an_unclear_send_is_not_done_again(self):
        for answer, went in (
            ("click Send", ("click", "Send")),
            ("press enter", ("press", "enter")),
            ("press enter x3", ("press", "enter")),
        ):
            self.setUp()
            self.chat("Asha Rao")
            job = self.worker(*[answer] * 9, task="Tell Asha Rao hi")
            job.changed = lambda before, timeout=0: False
            result = job.work()
            self.assertEqual((self.did, len(self.asked)), ([went], 1), answer)
            self.assertEqual(
                (result["status"], result["summary"]),
                ("unverified", "I'm not sure it went out. Please look before I try again."),
            )

    def test_a_send_that_shows_only_later_counts(self):
        self.chat("Asha Rao")
        job = self.worker("click Send\ndone: Sent.", task="Tell Asha Rao hi")
        job.changed = lambda before, timeout=1.2: timeout > 3
        self.assertEqual((job.work()["status"], self.did), ("done", [("click", "Send")]))

    def test_a_second_send_is_called_one(self):
        """Also in the next try of this task, after a crash or a failure: the person must know that one may be out already."""
        self.chat("Asha Rao")
        self.worker("click Send", "click Send\ndone: Sent.", task="Tell Asha Rao hi").work()
        self.assertEqual([" again" in what for what in self.asked], [False, True])
        story = [more for ev, more in self.told if ev == "progress"][0]["story"]
        self.assertIn("agreed", story[-1], "it is written down before the click")
        self.setUp()
        self.chat("Asha Rao")
        self.worker("click Send\ndone: Sent.", task="Tell Asha Rao hi", memo=dict(story=story, facts=[])).work()
        self.assertIn('Click "Send" again', self.asked[0])

    def test_saving_the_same_twice_is_asked_for(self):
        self.form()
        self.page["after"] = {
            "Save": lambda: (
                self.page.update(shown=[control("New event", BUTTON), control("Friday", TEXT, y=150)]) or True
            ),
            "New event": lambda: self.form(),
        }
        self.page["check"] = ["no: There is no Dentist"] * 9
        self.allow = False
        self.worker(
            "type Title: Dentist\nclick Save\ndone: Added it.",
            "click New event",
            "type Title: Dentist",
            "type Title: Dentist\nclick Save\ndone: Added it.",
            "click Save\ndone: Added it.",
        ).work()
        self.assertEqual(self.did.count(("click", "Save")), 1)
        self.assertEqual(self.asked[:1], ['Click "Save" again. Day: Monday'])

    def silent(self, *answers, exe="msedge.exe", memo=None):
        """A form that is handed in and gives no sign of it. In a second tab the page looks as if it was just opened."""
        self.setUp()
        self.form()
        self.page["exe"] = exe
        self.page["shown"][0] = control("Title", EDIT, y=100, value="Dentist", readonly=False)
        self.page["shown"].append(
            control("Address and search bar", EDIT, y=10, value="127.0.0.1/calendar", readonly=False)
        )
        self.allow = False
        job = self.worker(*answers, "stuck: no", "stuck: no", apps=(exe,), memo=memo)
        job.changed = lambda before, timeout=1.2: timeout < 3 and self.did[-1] != ("click", "Save")
        return job, job.work()

    def test_after_a_silent_save_it_looks_for_itself_before_it_saves_again(self):
        """Some apps save without any sign. The form stays as it is, and a second tab with the same page shows whether the thing is there."""
        self.silent("type Title: Dentist\nclick Save\ndone: Added it.", "click Save")
        self.assertEqual(
            (self.did.count(("click", "Save")), self.did[-2:], self.asked),
            (1, [("press", "alt+d"), ("press", "alt+enter")], []),
        )
        self.assertIn("may have been saved without a sign", self.questions[2])
        self.assertIn("same page in a new tab", self.questions[2])
        self.silent("type Title: Dentist\nclick Save\ndone: Added it.", "click Save", exe="planner.exe")
        self.assertEqual((self.did[-1], self.asked), (("click", "Save"), []), "only a browser has tabs")
        self.assertIn("First look where it would be listed", self.questions[2])

    def test_what_the_app_refuses_is_not_got_round(self):
        """“Rename notes to ideas”, and there was an “ideas”: after one “stuck” it was sent to try again, and renamed that other file to make room."""
        for why, ends in (
            ("A file named Ideas already exists in this location.", True),
            ("Rename is blocked because the file is open in Python.", True),
            ("The name is taken.", True),
            ("I could not find the button.", False),
            ("The document is read-only.", False),
            ("There are two contacts with the same name.", False),
        ):
            self.setUp()
            self.page["shown"] = [control("notes", ROW, y=100), control("ideas", ROW, y=140)]
            result = self.worker(
                f"stuck: {why}", "click ideas", "stuck: no", "stuck: no", task="Rename the file notes to ideas"
            ).work()
            self.assertEqual((result["status"], self.did == []), ("failed", ends), why)

    def test_what_is_not_there_is_not_made_to_be_ticked_off(self):
        """“Tick off buy a boat”: no such line, so it added one, ticked it and said that all was well."""
        for task, typed in (
            ("Tick off “buy a boat” on the work list", 0),
            ("Mark rice as done on the list", 0),
            ("Remove Asha from the group and invite Ravi", 1),
            ("Check whether Friday is free and schedule Dentist there", 1),
            ("Complete the sign-up form", 1),
            ("Check in for my flight", 1),
            ("Add rice to the list", 1),
            ("Tick off bread and add rice", 1),
            ("Check off bread, then write rice on it", 1),
        ):
            self.setUp()
            self.page["shown"] = [
                control("Finish report", CHECK, y=100, toggle=0),
                control("Add an item", EDIT, y=200, readonly=False),
                control("Add", BUTTON, y=200),
            ]
            self.worker(
                "type Add an item: rice",
                "stuck: It is not there.",
                "stuck: It is not there.",
                "stuck: no",
                "stuck: no",
                task=task,
            ).work()
            self.assertEqual(sum(one[0] == "type" for one in self.did), typed, task)

    def test_after_a_failed_check_it_is_not_added_a_second_time(self):
        """The price had changed after the click. To put that right, it clicked “Add to cart” again."""
        for answers, times in (
            (["done: It costs 159, and it is in the cart."], 1),
            (["click Add to cart", "done: Two are in the cart."], 2),
        ):
            self.setUp()
            self.page["shown"] = [control("Nova Lite", TEXT, y=100), control("Add to cart", BUTTON, y=140)]
            self.page["check"] = ["no: it costs 159", "yes", "yes"]
            self.worker(
                "click Add to cart\ndone: Added it.",
                "click Add to cart",
                *answers,
                "stuck: no",
                "stuck: no",
                task="Put Nova Lite in the cart if it costs less than 80",
            ).work()
            self.assertEqual(self.did.count(("click", "Add to cart")), times)

    def test_enter_does_not_send_a_silent_form_a_second_time(self):
        """Click “Save” was held back, so it went to the button with tab and pressed enter: two events."""
        for key in ("enter", "space", "ctrl+enter"):
            self.silent("type Title: Dentist\nclick Save\ndone: Added it.", f"press tab\npress {key}")
            self.assertNotIn(("press", key), self.did)
            self.assertIn("second time", self.questions[2])
        self.silent("type Title: Dentist\nclick Save\ndone: Added it.", "press tab")
        self.assertIn(("press", "tab"), self.did, "looking around stays possible")

    def test_enter_after_a_click_that_only_moved_the_cursor(self):
        """“Add a task” is a button that turns into a field. Nothing was sent by clicking it."""
        self.page.update(
            shown=[
                control("Add a task", BUTTON, y=100),
                *(control(f"Task {n}", ROW, y=140 + 40 * n) for n in range(9)),
            ],
            cursor=("field", "Add a task"),
        )
        job = self.worker(
            "click Add a task",
            "type: milk",
            "press enter",
            "done: Added milk.",
            "stuck: no",
            "stuck: no",
            task="Add milk to my tasks",
        )
        job.changed = lambda before, timeout=1.2: self.did[-1][0] != "click"
        job.work()
        self.assertIn(("press", "enter"), self.did)

    def test_a_calendar_is_not_scrolled_for_years(self):
        self.page["shown"] = [control(f"Day {n}", DATA, x=100 * (n % 7), y=50 + 40 * (n // 7), w=90) for n in range(42)]
        job = self.worker("find: Dentist", "stuck: no", "stuck: no", task="Open the Dentist event")
        job.plunge = lambda *a: self.fail("scrolled")
        job.work()

    def test_a_list_without_the_name_is_scrolled_back(self):
        self.page["shown"] = [control(f"Person {n}", ROW, y=50 + 40 * n) for n in range(12)]
        ways, more = [], [True, True, True, False, False]
        job = self.worker("find: Zoe Hart", "stuck: no", "stuck: no", task="Open the chat with Zoe Hart")
        job.plunge = lambda win, row, way=1: ways.append(way)
        job.reveal = lambda win, words: ""
        job.changed = lambda before, timeout=1.2: more.pop(0) if more else True
        job.work()
        self.assertEqual((len(ways), sum(ways)), (10, 0))

    def test_the_window_that_asks_to_replace_files(self):
        """Right after ctrl+v there was no window in front for a moment, then the one of the Explorer that asks. The task ended there."""
        from ffdrive import winutil as wu

        asks = wu.Window(7, "Replace or Skip Files", "OperationStatusWindow", 5, "explorer.exe", (0, 0, 500, 300))
        for front, waits in (([None, None, asks], 2), ([asks], 0)):
            left, job = (
                list(front),
                A.Agent(lambda *a, **k: None, lambda: False, ask=None, confirm=None, apps=(), task="Move the file"),
            )
            job.pause, job.awake, job._guard_fg = mock.Mock(), lambda win: None, lambda hwnd: None
            with (
                mock.patch.object(wu, "foreground", lambda: left.pop(0) if len(left) > 1 else left[0]),
                mock.patch("ffdrive.window_actions.app_windows", lambda pid: []),
                mock.patch.object(wu, "protected_reason", lambda win: None),
            ):
                self.assertEqual(job.window().hwnd, 7)
            self.assertEqual(job.pause.call_count, waits)

    def test_it_may_open_the_place_where_the_result_shows(self):
        """Every button counted as a switch, so the second look could not open “Drafts”."""
        self.page["shown"] = [
            control("Drafts", BUTTON, y=100),
            control("Archive now", BUTTON, y=140),
            control("Weekly", BUTTON, y=180, togglable=True, toggle=0),
            control("Speichern", BUTTON, y=220),
            control("Undo", BUTTON, y=260),
            control("OK", BUTTON, y=300),
        ]
        self.page["check"] = "unseen: the folder"
        for other in ("Weekly", "Speichern", "OK", "Undo"):
            self.did = []
            self.worker(
                "click Archive now\ndone: Archived it.",
                f"click {other}",
                "click Drafts\ndone: Archived it.",
                task="Archive that mail",
            ).work()
            self.assertEqual([name for _, name in self.did], ["Archive now", "Drafts"], other)

    def test_a_curly_apostrophe_is_the_same_proof(self):
        rows = [control("Reply", EDIT, readonly=False, value="One o'clock works for me.")]
        self.assertTrue(A.proof_of("field: “One o’clock works for me.”", rows, "", "Draft"))
        self.assertFalse(A.proof_of("field: “Two o’clock works for me.”", rows, "", "Draft"))
        self.assertFalse(
            A.proof_of("not there any more", [control("Dentist", ROW)], "", "Dentist"), "it is still listed"
        )

    def test_the_dialog_that_comes_late_is_not_passed_over_for_the_window_before(self):
        from ffdrive import winutil as wu

        old, asks = (
            wu.Window(3, "Papers", "CabinetWClass", 5, "explorer.exe", (0, 0, 900, 600)),
            wu.Window(7, "Replace or Skip Files", "OperationStatusWindow", 5, "explorer.exe", (0, 0, 500, 300)),
        )
        left, job = (
            [None, asks],
            A.Agent(lambda *a, **k: None, lambda: False, ask=None, confirm=None, apps=(), task="Move the file"),
        )
        job.been["Papers"] = 3
        job.pause, job.awake, job._guard_fg = mock.Mock(), lambda win: None, lambda hwnd: None
        with (
            mock.patch.object(wu, "foreground", lambda: left.pop(0) if len(left) > 1 else left[0]),
            mock.patch.object(wu, "focus", lambda *a, **k: left.__setitem__(slice(None), [old])),
            mock.patch.object(wu, "protected_reason", lambda win: None),
        ):
            self.assertEqual(job.window().hwnd, 7)

    def test_two_people_after_a_search_and_after_an_earlier_question(self):
        self.page["shown"] = [
            control(name, DATA, y=100 + 50 * n)
            for n, name in enumerate(("Asha Rao", "Asha Iyer", "Tom Hill", "Tom Reed"))
        ]
        job = self.worker("click Asha Rao", task="Tell Asha hello")
        job.typed["Search"] = "Asha"
        self.assertEqual(job.work()["summary"], "Do you mean Asha Rao or Asha Iyer?")
        answered = "Tell Asha and Tom hello\nYou asked: Do you mean Asha Rao or Asha Iyer?\nThe user answered: Asha Rao"
        self.assertEqual(
            self.worker("click Tom Hill", task=answered).work()["summary"], "Do you mean Tom Hill or Tom Reed?"
        )
        self.worker("click Asha Rao\ndone: Fine.", "yes", task=answered).work()
        self.assertIn(("click", "Asha Rao"), self.did)

    def test_a_list_with_columns_is_scrolled_and_a_month_is_not(self):
        for cells, wide, scrolls in ((3, (60, 200, 90), True), (7, (50,) * 7, False)):
            self.page["shown"] = [
                r
                for n in range(8)
                for r in (
                    control(f"Line {n}", ROW, 0, 50 + 40 * n, 400),
                    *(control(f"c{n} {k}", DATA, 2 + sum(wide[:k]), 50 + 40 * n, wide[k]) for k in range(cells)),
                )
            ]
            job = self.worker("done: x", task="Find Zoe")
            job.t = mock.Mock(rows=self.page["shown"])
            job.look, job.sign, job.changed, job.reveal, job.progress, job._check = (
                lambda: (None, []),
                lambda *a: 0,
                lambda b: False,
                lambda *a: "",
                lambda: None,
                lambda: None,
            )
            job.plunge = mock.Mock()
            job.hunt("Zoe")
            self.assertEqual(job.plunge.called, scrolls, cells)

    def test_what_a_silent_app_did_gets_time_to_show(self):
        self.form()
        waits, clock = [], [100.0]
        job = self.worker("click Cancel", "done: Cancelled.", "stuck: no", "stuck: no")
        job.awake = lambda win: clock.__setitem__(0, clock[0] + 20)
        job.changed = lambda before, timeout=1.2: bool(waits.append(timeout)) or True
        with mock.patch.object(
            A,
            "time",
            SimpleNamespace(
                monotonic=lambda: clock[0], sleep=lambda s: None, time=lambda: clock[0], strftime=A.time.strftime
            ),
        ):
            job.work()
        self.assertGreaterEqual(waits[0], 6)

    def test_where_a_file_was_saved_is_always_said(self):
        """The dialog may suggest another folder than the one that the person thinks of. They have to find it again."""
        for claim, told in (
            ("Saved it as Plan.", "Saved it as Plan. It is in the folder Downloads."),
            ("Saved it as Plan in Downloads.", "Saved it as Plan in Downloads."),
        ):
            self.setUp()
            self.form()
            self.page.update(
                folder="Downloads",
                after={"Save": lambda: self.page.update(folder="", shown=[control("Plan.txt", TAB, y=10)])},
                check="named -> tab Plan.txt\nyes",
            )
            result = self.worker(
                f"type Title: Plan\nclick Save\ndone: {claim}",
                f"done: {claim}",
                f"done: {claim}",
                task="Save this as Plan",
            ).work()
            self.assertEqual((result["status"], result["summary"]), ("done", told))

    def test_the_next_try_knows_what_was_saved_without_a_sign(self):
        self.silent("type Title: Dentist\nclick Save\ndone: Added it.")
        memo = json.loads(json.dumps([more for ev, more in self.told if ev == "progress"][-1]))
        self.assertEqual(memo["silent"], ["Save"])
        self.silent("click Save", memo=memo)
        self.assertEqual(self.did, [("press", "alt+d"), ("press", "alt+enter")])

    def test_while_only_looking_nothing_is_changed(self):
        self.form()
        self.page["shown"] += [
            control("Search", EDIT, y=300, readonly=False),
            control("All day", CHECK, y=340, toggle=0),
        ]
        self.page.update(check="unseen: the calendar", cursor=("field", "Title"))
        for answer in (
            "type Title: Dentist",
            "type: Dentist",
            "press ctrl+s",
            "press ctrl+enter",
            "click Save",
            "drag Save to Cancel",
            "press delete",
            "pick Day: Friday",
            "click All day",
        ):
            self.did = []
            result = self.worker(
                "click Cancel\ndone: Added it.",
                *[answer.replace(" to Cancel", " #3 to Cancel #4").replace("Save #3", "Save #3")] * 6,
            ).work()
            self.assertEqual((self.did, result["status"]), ([("click", "Cancel")], "unverified"), answer)
        self.did = []
        self.worker("click Cancel\ndone: Added it.", "type Search: Dentist\npress ctrl+f\ndone: Added it.").work()
        self.assertIn(("type", "Search", "Dentist"), self.did, "it may search for the result")

    def test_work_that_nobody_can_see_is_not_called_failed(self):
        """“failed” would have the whole step planned and done once more."""
        self.form()
        self.page["check"] = "unseen: elsewhere"
        self.assertEqual(
            self.worker("type Title: Dentist\nclick Save\ndone: Added it.", *["stuck: I cannot see it"] * 4).work()[
                "status"
            ],
            "unverified",
        )

    def test_a_button_is_no_proof_of_what_it_would_do(self):
        for proof, status in (
            ("saved -> button Save #3", "unverified"),
            ("saved -> #3", "unverified"),
            ('saved -> new: text "Saved"', "done"),
            ('saved -> gone: button "Save"', "done"),
        ):
            self.setUp()
            self.form()
            self.page["after"] = (
                {"Save": lambda: self.page["shown"].__setitem__(2, control("Saved", TEXT, y=200))}
                if '"' in proof
                else {}
            )
            self.page["check"] = proof + "\nyes"
            self.assertEqual(
                self.worker("type Title: Dentist\nclick Save\ndone: Saved.", "done: Saved.").work()["status"],
                status,
                proof,
            )

    def test_an_order_that_sounds_like_a_question_is_checked(self):
        for task, asks in (
            ("Read my last mail and answer it with yes", False),
            ("Do the same for Friday", False),
            ("Do I have a meeting on Friday", True),
            ("Read my last mail", True),
            ("Is Friday free", True),
        ):
            self.page["check"], self.checks = "no: nothing was done", []
            result = self.worker(*["done: Did it."] * 4, task=task).work()
            self.assertEqual((result["status"] == "done", not self.checks), (asks, asks), task)

    def test_a_clock_is_no_effect(self):
        self.form()
        self.page["shown"].insert(0, control("10:23", TEXT, 800, 10, 60))
        ticks = iter(range(24, 60))
        self.page["after"] = {
            "Save": lambda: self.page["shown"].__setitem__(0, control(f"10:{next(ticks)}", TEXT, 800, 10, 60)) or True
        }
        job = self.worker("click Save", "stuck: no", "stuck: no")
        job.changed = lambda before, timeout=0: before != job.sign(*job.look())
        job.work()
        self.assertIn('click "Save": nothing on the screen changed', self.questions[1])

    def test_a_button_that_does_nothing_is_not_pressed_for_ever_and_a_slow_one_not_twice(self):
        self.form()
        job = self.worker(*["click Cancel"] * 9)
        job.changed = lambda before, timeout=1.2: False
        self.assertEqual(job.work()["status"], "failed")
        self.assertEqual(self.did, [("click", "Cancel")] * 2)
        self.did = []
        job = self.worker("click Cancel", "click Cancel", "stuck: no", "stuck: no")
        job.changed = lambda before, timeout=1.2: timeout > 3
        job.work()
        self.assertEqual(self.did, [("click", "Cancel")], "the first one worked, only slowly")

    def test_a_page_that_never_loads_ends_the_task(self):
        job, waited = self.worker(*["wait"] * 9), []
        job.changed = lambda before, timeout=1.2: bool(waited.append(timeout))
        self.assertEqual((job.work()["status"], waited, self.did), ("failed", [5, 10, 15, 15], []))

    def test_a_form_that_closed_after_saving_is_not_filled_in_again(self):
        """The window is gone, and what is in front now does not show the result. It looks, and leaves it at that."""
        self.form()
        self.page["after"] = {
            "Save": lambda: (
                self.page.update(
                    hwnd=2,
                    title="Desk",
                    shown=[control("New event", BUTTON), control("Search", EDIT, y=100, readonly=False)],
                )
                or True
            )
        }
        self.page["check"] = "unseen: the calendar"
        result = self.worker(
            "type Title: Dentist\nclick Save\ndone: Added it.", "type Search: Dentist\npress enter\ndone: Added it."
        ).work()
        self.assertEqual((self.did.count(("click", "Save")), result["status"]), (1, "unverified"))

    # ---- what else the person decides
    def ask_about(self, answer, *rows, task="Go on", cursor=("", ""), typed="", **page):
        self.setUp()
        self.allow = False
        self.page.update(dict(shown=list(rows), cursor=cursor), **page)
        self.worker(typed + answer, *["stuck: no"] * 3, task=task).work()
        return self.asked

    def test_buttons_that_cost_or_lose_something(self):
        for name in (
            "Pay now",
            "Book now",
            "Place order",
            "Donate",
            "Empty Trash",
            "Unsubscribe",
            "Leave group",
            "Sign out",
            "Restart now",
            "Clear history",
            "Cancel subscription",
            "Senden",
            "Löschen",
            "Jetzt kaufen",
            "Envoyer",
            "Supprimer",
            "Pagar",
            "Eliminar",
            "Don’t save",
        ):
            self.assertTrue(self.ask_about(f"click {name}", control(name, BUTTON)), name)
        for name in ("Next", "Cancel", "Save", "Search", "Reply", "Comment", "Open", "Block"):
            self.assertFalse(self.ask_about(f"click {name}", control(name, BUTTON)), name)

    def test_a_mail_in_a_list_and_a_field_are_no_orders(self):
        self.assertFalse(
            self.ask_about("click Corner Shop", control("Corner Shop We will send your parcel, please pay later", DATA))
        )
        self.assertFalse(self.ask_about("click Send a message", control("Send a message", EDIT, readonly=False)))
        self.assertFalse(self.ask_about("click How to", control("How to pay your bills online", 50005)))
        self.assertTrue(self.ask_about("click Yes", control("Yes, delete my account and everything", 50005)))
        self.assertTrue(self.ask_about("click Delete this message", control("Delete this message for everyone", 50011)))

    def test_a_comment_button_sends_once_something_is_written(self):
        rows = control("Add a comment", EDIT, readonly=False), control("Comment", BUTTON, y=200)
        self.assertTrue(self.ask_about("click Comment #2", *rows, typed="type Add a comment: Nice\n"))

    def test_yes_is_judged_by_the_question_above_it(self):
        self.assertEqual(
            self.ask_about("click Yes", control("Pay 20 dollars now?", TEXT), control("Yes", BUTTON, y=200)),
            ['Click "Yes" to pay. Pay 20 dollars now?'],
        )
        self.assertTrue(
            self.ask_about(
                "press enter",
                control("list.txt already exists. Do you want to replace it?", TEXT),
                control("Yes", BUTTON, y=200),
                cursor=("button", "Yes"),
            ),
            "Enter as well",
        )
        self.assertTrue(
            self.ask_about(
                "click Yes",
                control("Replace the file in the folder?", TEXT),
                control("Yes", BUTTON, y=200),
                task="Delete the old list and save the new one",
            ),
            "it was asked to delete, not to replace",
        )
        self.assertFalse(
            self.ask_about("click Yes", control("Show hidden files?", TEXT), control("Yes", BUTTON, y=200))
        )

    def test_a_question_that_came_up_meanwhile_is_seen_before_enter(self):
        self.page.update(
            shown=[control("notes.txt", ROW), control("Open", BUTTON, y=200)],
            cursor=("cell", "notes.txt"),
            after={
                "Open": lambda: (
                    self.page.update(
                        shown=[control("Replace the file?", TEXT), control("Yes", BUTTON, y=200)],
                        cursor=("button", "Yes"),
                    )
                    or True
                )
            },
        )
        self.allow = False
        self.worker("click Open\npress enter", *["stuck: no"] * 3, task="Go on").work()
        self.assertEqual(
            (self.asked, ("press", "enter") in self.did), (['Press Enter on "Yes". Replace the file?'], False)
        )

    def test_enter_in_a_form_that_pays_is_paying(self):
        form = control("Amount", EDIT, y=100, readonly=False), control("Pay now", BUTTON, y=200)
        self.assertEqual(
            self.ask_about("press enter", *form, cursor=("field", "Amount")),
            ['Press Enter in "Amount", that presses "Pay now"'],
        )
        self.assertFalse(
            self.ask_about(
                "press enter", control("Search", EDIT, y=100, readonly=False), form[1], cursor=("field", "Search")
            )
        )
        self.assertFalse(
            self.ask_about(
                "press enter",
                control("To", EDIT, y=100, readonly=False),
                control("Send", BUTTON, y=200),
                cursor=("field", "To"),
            )
        )

    def test_deleting_by_key_in_a_mail_app(self):
        job = self.worker(task="Go on")
        job.t = SimpleNamespace(
            win=SimpleNamespace(exe="olk.exe", title="Mail", hwnd=1), rows=[], view=None, moved=False
        )
        self.page["cursor"], self.allow = ("cell", "Lunch"), False
        for combo in ("ctrl+d", "shift+delete", "delete"):
            self.assertEqual(job.enter(combo)["status"], "blocked", combo)
        job.t.win.exe = "msedge.exe"
        self.assertIsNone(job.enter("ctrl+d"), "a bookmark")

    def test_a_drag_to_the_bin_by_picture_is_seen(self):
        rows = (
            control("Report", DATA, 0, 0, 100, 40),
            control("Recycle Bin", DATA, 400, 400, 100, 40),
            control("x", TEXT, y=700),
        )
        self.assertEqual(self.ask_about("look", *rows, eyes=1), [])
        self.setUp()
        self.allow, self.page["shown"] = False, list(rows)[:2]
        self.worker("drag at 20,10 to 210,205: the report", *["stuck: no"] * 3, task="Go on").work()
        self.assertEqual(self.asked, ['Put "Report" into the Recycle Bin'])

    # ---- secrets
    def test_only_the_person_fills_in_codes_in_any_language(self):
        for name in (
            "Verification code",
            "6-digit code",
            "Code",
            "PIN",
            "Security answer",
            "Expiry date",
            "Name on card",
            "Passwort",
            "Bestätigungscode",
            "Mot de passe",
            "Code de vérification",
            "Contraseña",
            "Código",
        ):
            for how in (f"type {name}: 482913", "type: 482913"):
                self.setUp()
                self.page.update(
                    shown=[
                        control(name, EDIT, readonly=False, value="9137"),
                        control("Next", BUTTON, y=400),
                        control("Back", BUTTON, y=440),
                    ],
                    cursor=("field", name),
                )
                self.worker(how, *["stuck: no"] * 3).work()
                self.assertEqual(self.did, [], (name, how))
                self.assertFalse([q for q in self.questions + self.checks if "9137" in q], name)
        self.setUp()
        self.page["shown"] = [control("ZIP code", EDIT, readonly=False), control("Next", BUTTON, y=400)]
        self.worker("type ZIP code: 90210\ndone: Wrote it.", "stuck: no", "stuck: no").work()
        self.assertEqual(self.did, [("type", "ZIP code", "90210")])

    def test_a_code_that_comes_up_is_not_told_and_not_kept(self):
        self.page["after"] = {
            "New event": lambda: (
                self.page["shown"].insert(0, control("Your verification code is 482 913", TEXT, y=20)) or True
            )
        }
        self.worker("click New event", "stuck: no", "stuck: no").work()
        told = str(self.told) + str(self.questions) + str(self.checks)
        self.assertIn("verification code", told)
        self.assertNotIn("482", told)

    def test_a_code_that_is_typed_is_not_written_down(self):
        self.chat("Asha Rao")
        result = self.worker(
            "type: The door code is 482913\nclick Send\nkeep: the door code is 482913\ndone: Sent.",
            task="Tell Asha Rao the thing",
        ).work()
        self.assertIn(("here", "The door code is 482913"), self.did, "what is typed is typed")
        self.assertNotIn(
            "482913", str(self.told) + str(result) + str(self.questions) + str(self.checks) + str(self.asked)
        )

    def test_a_page_that_wants_a_sign_in_waits_for_the_person(self):
        self.page["shown"] = [
            control("Email", EDIT, locked=True, value="a.person@example.org"),
            control("Sign in", BUTTON, y=200, locked=True),
            control("Help", BUTTON, y=240, locked=True),
        ]
        result = self.worker("stuck: I may not do that").work()
        self.assertEqual(
            (result["status"], result["summary"]),
            ("asked", "This page wants you to sign in. Say “log me in”, or do it and say “continue”."),
        )
        self.assertNotIn("a.person", self.questions[0])
        self.assertIn("only for the user", self.questions[0])

    def test_payment_and_code_fields_are_left_to_the_person(self):
        self.page["shown"] = [
            control("Card number", EDIT, readonly=False),
            control("Name", EDIT, y=150, readonly=False),
            control("Next", BUTTON, y=200),
            control("Back", BUTTON, y=240),
        ]
        self.worker(
            "type 1: 42\nclick 3", "stuck: Please enter the card yourself.", "stuck: Please enter the card yourself."
        ).work()
        self.assertEqual(self.did, [])


if __name__ == "__main__":
    unittest.main()
