"""Free checks for everyday requests: which window, which name on screen, what may be shared.

No network, no input, no real windows. Names and messages here are invented.
Run: app\\brain\\python\\python.exe -B tests\\benchmark\\test_everyday.py
"""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from ffdrive import cloud, cloud_drive, names, router, window_actions as WA, winutil as wu  # noqa: E402


def window(hwnd, exe, title, cls="Chrome_WidgetWin_1"):
    return wu.Window(hwnd, title, cls, 1000 + hwnd, exe, (0, 0, 900, 700))


EDGE1, EDGE2 = window(1, "msedge.exe", "Weather - Microsoft Edge"), window(2, "msedge.exe", "Maps - Microsoft Edge")
NOTE1, NOTE2 = (
    window(3, "notepad.exe", "a.txt - Notepad", "Notepad"),
    window(4, "notepad.exe", "b.txt - Notepad", "Notepad"),
)
FILES1, FILES2 = window(5, "explorer.exe", "Music", "CabinetWClass"), window(6, "explorer.exe", "Work", "CabinetWClass")
OTHER = window(9, "paint.exe", "Untitled - Paint", "Paint")


class Screen:
    """A pretend desktop: windows in front-to-back order. Focusing one brings it to the front."""

    def __init__(self, *windows, minimized=()):
        self.order, self.minimized, self.log = list(windows), set(minimized), []

    def focus(self, hwnd, timeout=0):
        self.order.sort(key=lambda w: w.hwnd != hwnd)
        self.minimized.discard(hwnd)
        self.log.append(hwnd)
        return True

    def __enter__(self):
        front = lambda: next((w for w in self.order if w.hwnd not in self.minimized), None)
        user32 = SimpleNamespace(
            GetForegroundWindow=lambda: front().hwnd if front() else 0,
            IsIconic=lambda h: h in self.minimized,
            GetAncestor=lambda h, how: h,
            GetWindowLongW=lambda h, n: 0,
            IsWindow=lambda h: any(w.hwnd == h for w in self.order),
            IsZoomed=lambda h: False,
            IsHungAppWindow=lambda h: False,
        )
        self.patches = [
            patch.object(wu, "top_windows", lambda: list(self.order)),
            patch.object(wu, "foreground", front),
            patch.object(wu, "focus", self.focus),
            patch.object(wu, "user32", user32),
            patch.object(WA, "user32", user32),
            patch.object(wu, "input_desktop", lambda: "Default"),
            patch.object(wu, "is_elevated", lambda pid: False),
            patch.object(wu, "info", lambda h: next((w for w in self.order if w.hwnd == h), None)),
            patch.object(wu, "shell_open", lambda *a: self.fail("started a second copy")),
        ]
        for p in self.patches:
            p.start()
        return self

    def __exit__(self, *_):
        for p in self.patches:
            p.stop()

    def fail(self, why):
        raise AssertionError(why)


def routed(text):
    plan = router.parse(text)
    return router.Router(lambda *a, **k: None, lambda: False, drive=True).run(plan)


def windowed(text):
    """The order the Drive host uses: window control first, then the router."""
    chain = WA.plan(text, router.parse)
    return WA.Runner(lambda *a, **k: None, lambda: False).run(chain) if chain else routed(text)


class InFront(unittest.TestCase):
    """A small video that always stays on top is not what somebody works in."""

    def order(self, foreground, *windows, owner={}):
        with (
            patch.object(wu, "top_windows", lambda: list(windows)),
            patch.object(wu.user32, "GetForegroundWindow", lambda: foreground),
            patch.object(wu.user32, "GetAncestor", lambda hwnd, how: owner.get(hwnd, hwnd) if how == 3 else hwnd),
        ):
            return [w.hwnd for w in WA.app_windows()]

    def test_the_window_that_has_the_keyboard_comes_first(self):
        self.assertEqual(self.order(3, EDGE1, NOTE1, EDGE2), [3, 1, 2])

    def test_a_dialog_belongs_to_its_window(self):
        self.assertEqual(self.order(77, EDGE1, NOTE1, owner={77: 3}), [3, 1])

    def test_otherwise_the_order_stays(self):
        self.assertEqual(self.order(0, EDGE1, NOTE1), [1, 3])
        self.assertEqual(self.order(55, EDGE1, NOTE1), [1, 3])


class WhichWindow(unittest.TestCase):
    """2026-12-23: "open Edge" did nothing because two Edge windows were open behind another app."""

    def test_open_brings_the_last_used_window_forward(self):
        for text, windows, wanted in (
            ("Open Edge", (OTHER, EDGE2, EDGE1), 2),
            ("open the browser", (OTHER, EDGE1, EDGE2), 1),
            ("Open Notepad", (OTHER, NOTE2, NOTE1), 4),
            ("open file explorer", (OTHER, FILES1, FILES2), 5),
        ):
            with Screen(*windows) as screen:
                result = routed(text)
                self.assertEqual((result["status"], screen.order[0].hwnd), ("done", wanted), (text, result))

    def test_open_restores_a_minimized_window(self):
        with Screen(OTHER, EDGE1, EDGE2, minimized=(1, 2)) as screen:
            self.assertEqual(routed("Open Edge")["status"], "done")
            self.assertNotIn(1, screen.minimized)

    def test_open_prefers_a_visible_window_to_a_minimized_one(self):
        with Screen(OTHER, EDGE1, EDGE2, minimized=(1,)) as screen:
            self.assertEqual((routed("Open Edge")["status"], screen.order[0].hwnd), ("done", 2))

    def test_open_keeps_the_window_that_is_already_in_front(self):
        with Screen(EDGE2, EDGE1) as screen:
            self.assertEqual((routed("Open Edge")["status"], screen.order[0].hwnd), ("done", 2))

    def test_a_sign_in_window_is_not_chosen_when_another_is_open(self):
        with Screen(OTHER, window(7, "msedge.exe", "Sign in - Microsoft Edge"), EDGE1) as screen:
            self.assertEqual((routed("Open Edge")["status"], screen.order[0].hwnd), ("done", 1))

    def test_switching_does_not_ask_which_window(self):
        for text in ("switch to edge", "go back to edge", "switch to notepad"):
            with Screen(OTHER, EDGE1, EDGE2, NOTE1, NOTE2) as screen:
                result = windowed(text)
                self.assertEqual(
                    (result["status"], screen.order[0].hwnd), ("done", 3 if "note" in text else 1), (text, result)
                )

    def test_closing_still_asks_when_it_is_unclear(self):
        with Screen(OTHER, NOTE1, NOTE2):
            self.assertEqual(windowed("close notepad")["status"], "asked")
        with Screen(OTHER, EDGE1, EDGE2):
            self.assertEqual(windowed("close the tab")["status"], "asked")

    def test_different_apps_with_the_same_name_still_ask(self):
        with Screen(OTHER, window(7, "alpha.exe", "Planner"), window(8, "beta.exe", "Planner")):
            self.assertEqual(windowed("minimize planner")["status"], "asked")


class Menus(unittest.TestCase):
    """A menu is a window of its own. A click in it belongs to the app that opened it, and to no other."""

    def test_which_windows_belong_to_the_app_in_front(self):
        front = wu.Window(10, "Papers", "CabinetWClass", 5, "explorer.exe", (0, 0, 800, 600))

        def part(under, owner=0, style=0):
            with patch.object(wu, "user32") as system:
                system.GetWindow.return_value, system.GetWindowLongW.return_value = owner, style
                system.GetAncestor.side_effect = lambda hwnd, _: hwnd
                return wu.part_of(under, front)

        popup, bar = -0x80000000, 0x00C00000
        menu = wu.Window(11, "", "Popup", 5, "explorer.exe", (100, 100, 300, 400))
        self.assertTrue(part(front))
        self.assertTrue(part(menu, style=popup))
        self.assertTrue(part(menu, owner=10))
        self.assertFalse(part(menu, owner=99), "the menu of another window")
        self.assertFalse(part(wu.Window(12, "Other", "CabinetWClass", 5, "explorer.exe", (0, 0, 500, 500)), style=bar))
        self.assertFalse(part(wu.Window(13, "", "Popup", 6, "other.exe", (0, 0, 500, 500)), style=popup), "another app")
        self.assertFalse(part(None))


class Sums(unittest.TestCase):
    """A sum in the calculator needs no model, however the signs are said or written."""

    def test_sums_as_people_say_them(self):
        for text, wanted in (
            ("Calculate 348 × 27 in Calculator", "348*27"),
            ("Calculate 348 x 27 and show the result", "348*27"),
            ("Open the calculator and work out 348 x 27.", "348*27"),
            ("Work out 640 divided by 8", "640/8"),
            ("Calculate 1,250 plus 75", "1250+75"),
            ("compute 12.5 times 4 on the calculator", "12.5*4"),
            ("calculate 71 minus 36", "71-36"),
            ("Use the calculator to work out 640 ÷ 8", "640/8"),
            ("Multiply 12 by 9 in the calculator", None),
            ("calculate 12 + 5", "12+5"),
        ):
            plan = router.parse(text)
            self.assertEqual(plan.text if plan and plan.kind == "calculate" else None, wanted, text)
        for text in (
            "calculate 1+2 and send the result",
            "Work out 20 minutes a day",
            "What is 348 times 27",
            "Calculate 2 + 3 × 4",
            "Work out the total of the invoice",
            "Calculate 5 / 0",
        ):
            plan = router.parse(text)
            self.assertFalse(plan and plan.kind == "calculate", text)

    def test_the_display_is_read_as_a_number(self):
        for shown, text, right in (
            ("Display is 9,396", "348*27", True),
            ("Display is −4", "3-7", True),
            ("Display is 0.3333333333333333", "1/3", True),
            ("Display is 9,395", "348*27", False),
            ("Display is 348", "348*27", False),
            ("Display is 0", "348*27", False),
            ("", "1+1", False),
        ):
            self.assertEqual(router.shows(shown, text), right, (shown, text))

    def test_a_search_of_the_web_can_be_told_from_one_in_an_app(self):
        for text, web in (
            ("Search for Ravi's email about lunch", True),
            (
                "Search for Ravi's email about lunch, extract the event details, and create a calendar event from them.",
                False,
            ),
            ("Look up the price of the headphones", True),
            ("Search google for shoes", False),
            ("Search youtube for lofi", False),
            ("Open Edge", False),
        ):
            self.assertEqual(router.web_search(router.parse(text)), web, text)
        self.assertFalse(router.web_search(None))


class Sharing(unittest.TestCase):
    """2026-12-23: a chat list was refused outright because one row held a phone number and a time.
    A secret is now hidden from the shared picture and text. Everything around it stays usable."""

    WINDOW = SimpleNamespace(exe="msedge.exe", rect=(100, 50, 1000, 750))

    def share(self, entries, masks=(), display=True):
        import io
        from PIL import Image

        size = (1000, 750) if display else (900, 700)
        data = io.BytesIO()
        Image.new("RGB", size, "white").save(data, "JPEG")
        frame = SimpleNamespace(
            jpeg=data.getvalue(), width=size[0], height=size[1], meta=dict(entries=entries, masks=masks)
        )
        if display:
            frame.display = SimpleNamespace(x=0, y=0, width_pt=2000, height_pt=1500)  # a screen shown at half size
        shared = cloud_drive.screen_for_provider(frame, {"msedge.exe"}, self.WINDOW, lambda *a: True)
        return Image.open(io.BytesIO(shared)).convert("L")

    @staticmethod
    def row(n, title, role="AXRow", x=120, w=300):
        return dict(title=title, role=role, rect=(x, 100 + 60 * n, w, 50))

    def dark(self, picture, entry, display=True):
        x, y, w, h = entry["rect"]
        at = ((x + w // 2) // 2, (y + h // 2) // 2) if display else (x + w // 2 - 100, y + h // 2 - 50)
        return picture.getpixel(at) < 40

    def test_a_phone_number_and_a_time_are_not_a_card(self):
        for text in ("+91 98765 43210 10:42 PM", "Asha Rao, 98765 43210, 22:15, see you", "Order 2026 12 23 10 42 15"):
            self.assertFalse(cloud_drive.secret(text), text)

    def test_real_secrets_are_still_recognised(self):
        for text in (
            "4111 1111 1111 1111",
            "4111-1111-1111-1111 exp 09/29",
            "3782 822463 10005",
            "12345678901234",
            "123-45-6789",
            "the wifi password is sunflower",
            "sk-abcdefghijklmnop",
            "Your one-time code is 118822",
            "Account number",
        ):
            self.assertTrue(cloud_drive.secret(text), text)

    def test_a_secret_row_is_hidden_and_the_rest_is_shared(self):
        rows = [
            self.row(0, "Asha Rao 10:42 PM see you"),
            self.row(1, "Ravi Kumar the wifi password is sunflower"),
            self.row(2, "Meena +91 98765 43210 10:42"),
        ]
        for display in (True, False):
            picture = self.share(rows, display=display)
            self.assertEqual([self.dark(picture, r, display) for r in rows], [False, True, False])

    def test_a_label_hides_the_value_beside_and_below_it(self):
        label, value, below = (
            self.row(0, "API key", "AXStaticText", w=100),
            self.row(0, "zebra-41", "AXStaticText", 260, 120),
            self.row(1, "zebra-42", "AXTextField", 120, 200),
        )
        far = self.row(5, "Help", "AXLink")
        picture = self.share([label, value, below, far])
        self.assertEqual([self.dark(picture, e) for e in (label, value, below, far)], [True, True, True, False])

    def test_what_cannot_be_hidden_is_still_refused(self):
        page = dict(title="Your recovery code", role="AXTextArea", rect=(100, 80, 890, 660))
        for entries, masks, code in (
            ([page], (), "sensitive_text"),
            ([dict(title="Card number")], (), "sensitive_text"),
            ([], [(200, 200, 100, 20)], "protected_field"),
        ):
            with self.assertRaises(cloud.CloudError) as caught:
                self.share(entries, masks)
            self.assertEqual(caught.exception.code, code)

    def test_only_the_secret_part_of_the_context_is_dropped(self):
        text = cloud_drive.safe_context(
            "Task: open Meena\n#1 'Asha' select | #2 'password is sunflower' | #3 'Meena' select"
        )
        self.assertIn("Meena' select", text)
        self.assertIn("Task: open Meena", text)
        self.assertNotIn("sunflower", text)

    def test_ordinary_requests_are_not_mistaken_for_secrets(self):
        for text in (
            "Research the revolt of 1857 on Wikipedia",
            "tell me about the World Bank",
            "what happened in 1066",
            "pin this tab",
            "search for The Secret Garden",
            "what is a token in AI",
            "is 5000 steps a day enough",
            "my bank account",
        ):
            self.assertTrue(cloud.permits_text(text), text)
        for text in (
            "my pin is 4821",
            "the code is 4821",
            "enter 4821 to unlock",
            "log in with bob and hunter2",
            "my secret is zebra",
            "use the access token zebra",
            "Use 123456 to continue",
        ):
            self.assertFalse(cloud.permits_text(text), text)


TEXT, ROW, LINK, BUTTON, EDIT, TAB, DOC = 50020, 50007, 50005, 50000, 50004, 50019, 50030
PAGE = (0, 0, 1200, 900)


def item(title, kind, rect, **more):
    return dict(title=title, kind=kind, rect=rect, selected=False, enabled=True) | more


def chat(name, y, message="see you", time="10:42 PM"):
    """One conversation row, as a browser reports it: the row reads out everything inside it."""
    return [
        item(f"{name} {time} {message}", ROW, (60, y, 400, 70)),
        item(name, TEXT, (130, y + 10, 120, 20)),
        item(time, TEXT, (390, y + 10, 60, 18)),
        item(message, TEXT, (130, y + 38, 200, 18)),
    ]


class NamesOnScreen(unittest.TestCase):
    """2026-12-23: "open Kaveen Anna" had no way to reach a visible chat by its name. Invented names below."""

    def test_which_requests_name_something_on_screen(self):
        for text, name, what in (
            ("Open Asha Rao", "Asha Rao", ""),
            ("click on Asha Rao.", "Asha Rao", ""),
            ("open Asha Rao's chat", "Asha Rao", "chat"),
            ("Open the chat with Asha Rao please", "Asha Rao", "chat"),
            ("can you open Asha Rao's conversation", "Asha Rao", "chat"),
            ("message Asha Rao", None, ""),
            ("click the Settings button", "Settings", "button"),
            ("tap the References link", "References", "link"),
            ("click on the search box", "search", "field"),
            ("select the Unread tab", "Unread", "tab"),
            ("open the group Weekend Trip", "Weekend Trip", "chat"),
            ("click add to cart", "add to cart", "exact"),
            ("Click Save and close.", "Save and close", "exact"),
            ("open Asha Rao and say hello", None, ""),
            ("click the second link", None, ""),
            ("open it", None, ""),
            ("open that one", None, ""),
            ("click here", None, ""),
            ("click on Asha Rao then type hello", "Asha Rao then type hello", "exact"),
            ("what is Asha Rao doing", None, ""),
        ):
            self.assertEqual(names.request(text), (name, what) if name else None, text)

    def best(self, entries, name, what=""):
        found = names.choose(entries, name, PAGE, what)
        return found and (found["title"], found["rect"][1])

    def test_a_button_with_a_small_word_in_its_name(self):
        """“Click add to cart” was taken for a task with two parts. Only the very same name counts, else it is one."""
        rows = [item("Add to cart", BUTTON, (100, 100 + 100 * n, 90, 30)) for n in range(3)] + [
            item("Add to cart later", BUTTON, (100, 500, 90, 30)),
            item("Asha Rao", BUTTON, (100, 600, 90, 30)),
        ]
        self.assertEqual(len(names.equals(rows, "add to cart", PAGE, "exact")), 3)

    def test_a_group_that_begins_with_the_name_is_not_taken_for_the_person(self):
        for other in ("Tom yesterday hi", "Tom Monday hi", "Tom Dec 20 hi", "Tom last Friday hi", "Tom 9:58 PM hi"):
            rows = [
                dict(title=title, kind=sorted(names.ROWS)[0], rect=(10, 60 * n + 10, 200, 40), enabled=True)
                for n, title in enumerate(("Tom, Ana, Leo", other))
            ]
            self.assertEqual(len(names.equals(rows, "Tom", PAGE)), 2, other)
        for name in ("add to cart and pay", "Asha Rao then type hello", "add to card"):
            self.assertIsNone(self.best(rows, name, "exact"), name)

    def test_a_contact_is_found_by_name(self):
        rows = (
            [item("WhatsApp", DOC, PAGE)]
            + chat("Asha Rao", 200)
            + chat("Asha Rao Work", 280)
            + chat("Ravi", 360, "Asha Rao is late")
        )
        self.assertEqual(self.best(rows, "asha rao"), ("Asha Rao", 210))
        self.assertEqual(self.best(rows, "Asha Rao Work"), ("Asha Rao Work", 290))
        self.assertEqual(self.best(rows, "ravi"), ("Ravi", 370))
        self.assertIsNone(self.best(rows, "Meena"))

    def test_the_open_chats_heading_is_not_mistaken_for_the_list(self):
        rows = [item("Asha Rao", BUTTON, (520, 20, 300, 60)), item("Asha Rao", TEXT, (580, 30, 100, 20))] + chat(
            "Asha Rao", 400
        )
        self.assertEqual(self.best(rows, "Asha Rao"), ("Asha Rao", 410))

    def test_a_row_that_only_reads_out_the_name_is_enough(self):
        rows = [
            item("Asha Rao, 2 unread messages, 10:42 PM", ROW, (60, 200, 400, 70)),
            item("Ravi 09:00", ROW, (60, 280, 400, 70)),
        ]
        self.assertEqual(self.best(rows, "Asha Rao"), ("Asha Rao, 2 unread messages, 10:42 PM", 200))

    def test_a_slightly_misheard_name_still_matches(self):
        rows = chat("Kaveen Kumar", 200) + chat("Asha Rao", 280) + chat("Noor", 360)
        self.assertEqual(self.best(rows, "Kavin Kumar"), ("Kaveen Kumar", 210))
        self.assertEqual(self.best(rows, "Aasha Rao"), ("Asha Rao", 290))
        self.assertIsNone(self.best(rows, "Nadia"))
        self.assertIsNone(self.best(rows, "Kumar Sanu"))
        # Seen live: with Ravi Kumar's chat open, "Kavin Kumar" clicked Ravi's heading.
        rows = [item("Ravi Kumar", BUTTON, (520, 20, 300, 60))] + chat("Ravi Kumar", 200) + chat("Kaveen Kumar", 280)
        self.assertEqual(self.best(rows, "Kavin Kumar"), ("Kaveen Kumar", 290))
        rows = [item("Ravi Kumar", BUTTON, (520, 20, 300, 60))] + [r for r in rows if r["kind"] == ROW]
        self.assertEqual(self.best(rows, "Kavin Kumar"), ("Kaveen Kumar 10:42 PM see you", 280))
        self.assertIsNone(self.best(chat("Ravi Kumar", 200) + chat("Rana Kumar", 280), "Kavin Kumar"))

    def test_a_misheard_name_goes_to_the_only_close_one(self):
        rows = chat("Kaveen Kumar", 200) + chat("Kaveen Anna", 280) + chat("Asha Rao", 360) + chat("Asha Rao Work", 440)
        for said, meant in (
            ("Kaveen Enna", "Kaveen Anna"),
            ("Kavin Ana", "Kaveen Anna"),
            ("Kaveen Kumaar", "Kaveen Kumar"),
            ("Asha Row", "Asha Rao"),
            ("Asher Rao", "Asha Rao"),
        ):
            self.assertEqual((self.best(rows, said) or [None])[0], meant, said)
        for said in ("Kaveen", "Kaveen Reddy", "Meenakshi Sundaram", "Usha Rani", "Settings"):
            found = self.best(rows, said)
            self.assertTrue(found is None or found[0].startswith(said), (said, found))
        both = chat("Rohan Mehta", 200) + chat("Rohan Mehra", 280)
        self.assertIsNone(self.best(both, "Rohan Mehda"), "two names are equally close: do not guess")

    def test_common_spellings_of_one_sound(self):
        for said, saved in (
            ("Kavin Anna", "Kaveen Anna"),
            ("Meena", "Mina"),
            ("Sara Khan", "Sarah Khan"),
            ("Karthik", "Kartik"),
            ("Vicky", "Wiki"),
            ("Lakshmi", "Laxmi"),
            ("Philip", "Filip"),
            ("Jon", "John"),
            ("Sreenivas", "Srinivas"),
        ):
            self.assertTrue(names.sounds_like(said, saved), (said, saved))
        for said, saved in (
            ("Kavin", "Ravi"),
            ("Kaveen", "Nithin"),
            ("Anna", "Amma"),
            ("Raj", "Ram"),
            ("Notes", "Notices"),
            ("Save", "Safe mode off"),
            ("Asha", "Usha"),
            ("Copy", "Cut"),
            ("Close", "Clone"),
        ):
            self.assertFalse(names.sounds_like(said, saved), (said, saved))

    def test_the_kind_that_was_named_wins(self):
        rows = [
            item("Search", BUTTON, (700, 40, 60, 30)),
            item("Search Wikipedia", EDIT, (300, 40, 380, 30)),
            item("Settings", LINK, (900, 40, 80, 20)),
            item("Settings", TAB, (300, 120, 80, 30)),
        ]
        self.assertEqual(self.best(rows, "search", "field"), ("Search Wikipedia", 40))
        self.assertEqual(self.best(rows, "Search", "button"), ("Search", 40))
        self.assertEqual(self.best(rows, "settings", "tab"), ("Settings", 120))

    def test_the_place_for_writing_is_found(self):
        find = item("Search or start new chat", EDIT, (60, 120, 380, 36))
        box, bar = (
            item("Type a message", EDIT, (520, 740, 600, 40)),
            item("Address and search bar", EDIT, (200, 45, 900, 30)),
        )

        def place(*rows):
            return (names.writing_place(list(rows), PAGE) or {}).get("title")

        self.assertEqual(place(bar, find, box), "Type a message")
        self.assertEqual(place(bar, item("", EDIT, (300, 400, 500, 200))), "", "a single field needs no name")
        self.assertIsNone(place(bar, find), "a search box is not a place for writing")
        self.assertIsNone(
            place(item("First name", EDIT, (300, 300, 300, 30)), item("Last name", EDIT, (300, 360, 300, 30))),
            "two fields: do not guess",
        )
        self.assertIsNone(place(item("Type a message", EDIT, (520, 740, 600, 40), enabled=False)))
        self.assertEqual(
            place(
                item("To", EDIT, (300, 200, 500, 30)),
                item("Subject", EDIT, (300, 240, 500, 30)),
                item("Message body", EDIT, (300, 290, 700, 300)),
            ),
            "Message body",
        )

    def test_the_first_link_in_reading_order_is_used(self):
        rows = [
            item("Mars", LINK, (400, 500, 40, 18)),
            item("Mars", LINK, (420, 300, 40, 18)),
            item("Mars rover", LINK, (10, 100, 80, 18)),
        ]
        self.assertEqual(self.best(rows, "Mars"), ("Mars", 300))

    def test_hidden_disabled_and_outside_items_are_never_chosen(self):
        rows = [
            item("Asha Rao", ROW, (60, 200, 0, 0)),
            item("Asha Rao", ROW, (60, 1200, 400, 70)),
            item("Asha Rao", BUTTON, (60, 300, 100, 30), enabled=False),
            item("Asha Rao", DOC, PAGE),
        ]
        self.assertIsNone(self.best(rows, "Asha Rao"))


if __name__ == "__main__":
    unittest.main()
