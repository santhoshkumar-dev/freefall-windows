"""Signing in by voice: what is kept, where it may go, what is said, and that no secret gets anywhere else.

The file is a temporary one. The page is a stand-in for what Windows tells about a browser window; the rules, the task's
own code, the conversation and the window class are real. With the bundled Python, which has no window class, only the
part of the task process is tested.

  python -B tests/benchmark/test_vault.py
"""

import csv
import ctypes
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ffdrive import uia, vault, winutil
from ffdrive.vault import Login

try:
    import test_hooks as H
except ImportError:
    H = None

SITE, SECRET = "https://example.com", "s3cret-Marker"
EDGE = winutil.Window(77, "Sign in", "Chrome_WidgetWin_1", 218, "msedge.exe", (0, 0, 900, 700))


class Node:
    """One thing on the screen."""

    def __init__(
        self,
        kind,
        name="",
        *inside,
        value="",
        hidden=False,
        enabled=True,
        seen=True,
        readonly=False,
        focused=False,
        act=None,
        rect=(10, 10, 200, 30),
    ):
        self.kind, self.name, self.inside, self.value, self.hidden = kind, name, list(inside), value, hidden
        self.enabled, self.seen, self.readonly, self.focused, self.act, self.parent, self.rect = (
            enabled,
            seen,
            readonly,
            focused,
            act,
            None,
            rect,
        )

    def all(self, parent=None):
        self.parent = parent
        yield self
        for one in self.inside:
            yield from one.all(self)


def field(name="", **more):
    return Node(vault.EDIT, name, **more)


def hidden(name="Password", **more):
    return Node(vault.EDIT, name, hidden=True, **more)


def boxes(n=6, name="", gap=12, wide=44, high=48, **more):
    """A field for each digit of a code, side by side. `name` may hold the number of the box. After the third one there may be more space."""
    return [
        Node(
            vault.EDIT,
            name.format(i + 1),
            rect=(100 + i * (wide + gap) + (more.get("half", 0) if i > 2 else 0), 300, wide, high),
            **{k: v for k, v in more.items() if k != "half"},
        )
        for i in range(n)
    ]


def button(name, act=None, **more):
    return Node(vault.BUTTON, name, act=act, **more)


def document(address, *inside, **more):
    return Node(vault.DOCUMENT, "Page", *inside, value=address, **more)


class Page(vault.Page):
    """The real rules on a made-up window."""

    def __init__(self, *inside, win=EDGE, bar="example.com/login", limit=99):
        super().__init__(win)
        self.bar = field("Address and search bar", value=bar)
        self.root, self.done, self.pressed, self.limit, self.looks = (
            Node(50032, "Window", self.bar, *inside),
            [],
            [],
            limit,
            0,
        )

    def show(self, *inside):
        self.root.inside = [self.bar, *inside]

    def search(self, *kinds):
        return [n for n in self.root.all() if n.kind in kinds]

    def above(self, el):
        return el.parent

    def id(self, el):
        return id(el)

    def focus(self, el):
        self.bar.focused = False

    def prop(self, el, number):
        self.looks += 1
        return {
            vault.KIND: el.kind,
            vault.NAME: el.name,
            vault.VALUE: "•" * len(el.value) if el.hidden else el.value,
            vault.PASSWORD: el.hidden,
            vault.ENABLED: el.enabled,
            vault.OFFSCREEN: not el.seen,
            vault.RECT: (0, 0, 900, 700) if el.kind == vault.DOCUMENT else el.rect,
            vault.READONLY: el.readonly,
            vault.KEYBOARD: el.focused,
            vault.PID: self.win.pid,
        }[number]

    def put(self, el, text):
        el.value = text[: self.limit]
        self.done.append((el.name, text))

    def press(self, el):
        self.pressed.append(el.name)
        if el.act:
            el.act()


class Quick(unittest.TestCase):
    """Without waiting, without the real programs, and never with the real file."""

    def setUp(self):
        super().setUp()
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name) / "sub" / "logins.bin"
        self.quick = [
            patch.object(vault, "PATH", self.path),
            patch.object(vault, "TICK", 0.005),
            patch.object(vault, "PATIENCE", 0.15),
            patch.object(vault, "SLOW", 0.02),
            patch.object(vault, "program", lambda pid: r"C:\Program Files\App\app.exe"),
            patch.object(vault, "replaceable", lambda path: False),
        ]
        for one in self.quick:
            one.start()

    def tearDown(self):
        for one in self.quick:
            one.stop()
        self.folder.cleanup()
        super().tearDown()


# ---- what is kept


class Storage(Quick):
    def test_nothing_can_be_read_in_the_file_or_in_a_message_about_it(self):
        one = Login(
            SITE, "work", "asha", SECRET, totp="ABCDEFGH", old="older-Marker", also=["https://login.example.com"]
        )
        self.assertEqual(vault.load(self.path), [])
        vault.save(self.path, [one])
        self.assertEqual(vault.load(self.path), [one])
        raw = self.path.read_bytes()
        for word in (SECRET, "older-Marker", "asha", "example", "ABCDEFGH"):
            self.assertNotIn(word.encode(), raw)
        for word in (SECRET, "older-Marker", "asha", "ABCDEFGH"):
            self.assertNotIn(word, repr([one]))

    def test_a_wrong_passphrase_or_a_damaged_file_changes_nothing(self):
        salt = os.urandom(16)
        key = vault.stretch("kilo papa", salt)
        vault.save(self.path, [Login(SITE, password=SECRET)], key, salt)
        self.assertEqual(vault.locked(self.path), salt)
        self.assertEqual(vault.load(self.path, vault.stretch("Kilo  Papa", salt))[0].password, SECRET)
        for wrong in (b"", vault.stretch("kilo romeo", salt)):
            with self.assertRaises(OSError):
                vault.load(self.path, wrong)
        good = self.path.read_bytes()
        for bad in (good[:-9] + (b"y" if good[-9:-8] == b"x" else b"x") + good[-8:], b"something else entirely", b""):
            self.path.write_bytes(bad)
            with self.assertRaises((OSError, ValueError)) as caught:
                vault.load(self.path, key)
            self.assertNotIn(SECRET, repr(caught.exception))
            self.assertEqual(self.path.read_bytes(), bad)

    def test_a_file_that_is_looked_at_for_a_moment_is_saved_all_the_same(self):
        """The virus scanner opens a new file right away."""
        vault.save(self.path, [Login(SITE, password="old")])
        looking = open(self.path, "rb")
        threading.Timer(0.15, looking.close).start()
        vault.save(self.path, [Login(SITE, password=SECRET)])
        self.assertEqual(vault.load(self.path)[0].password, SECRET)

    def test_a_file_that_stays_closed_is_said(self):
        vault.save(self.path, [Login(SITE, password="old")])
        with open(self.path, "rb"), patch.object(vault.time, "sleep", lambda _: None):
            self.assertRaises(PermissionError, vault.save, self.path, [])

    def test_an_interrupted_save_leaves_the_old_file(self):
        vault.save(self.path, [Login(SITE, password=SECRET)])
        before = self.path.read_bytes()
        with patch.object(vault.os, "replace", side_effect=OSError("power cut")), self.assertRaises(OSError):
            vault.save(self.path, [])
        self.assertEqual(self.path.read_bytes(), before)

    def test_codes_of_an_authenticator(self):
        """RFC 6238, appendix B."""
        from base64 import b32encode

        seed = "1234567890" * 7
        for kind, size, want in (
            ("sha1", 20, ("94287082", "07081804", "14050471", "89005924", "69279037", "65353130")),
            ("sha256", 32, ("46119246", "68084774", "67062674", "91819424", "90698825", "77737706")),
            ("sha512", 64, ("90693936", "25091201", "99943326", "93441116", "38618901", "47863826")),
        ):
            secret = b32encode(seed[:size].encode()).decode()
            for at, code in zip((59, 1111111109, 1111111111, 1234567890, 2000000000, 20000000000), want):
                self.assertEqual(vault.code(secret, at, 8, kind=kind), code)
        self.assertEqual(vault.code("gezd gnbv gy3t qojq gezd gnbv gy3t qojq", 59), "287082")

    def test_made_passwords(self):
        made = [vault.make() for _ in range(500)]
        self.assertEqual(len(set(made)), 500)
        for text in made:
            self.assertEqual(len(text), 20)
            self.assertFalse(set(text) & set("lIO01"), "looks like something else")
            self.assertTrue(all(set(text) & set(one) for one in vault.SETS))
        self.assertTrue(vault.make(12, vault.SETS[:3]).isalnum())

    def test_another_program_can_read_the_export(self):
        one = Login("https://a.example", user='x,"y', password='p"a,b€')
        back = list(csv.DictReader(io.StringIO(vault.export([one]))))[0]
        self.assertEqual((back["url"], back["username"], back["password"]), (one.place, one.user, one.password))


# ---- where something belongs


class Place(unittest.TestCase):
    def test_a_lookalike_is_another_place(self):
        saved = "https://accounts.example.com"
        for same in (
            "https://accounts.example.com/",
            "https://accounts.example.com/login?next=/x#top",
            "HTTPS://Accounts.Example.com:443/login",
        ):
            self.assertEqual(vault.origin(same), saved)
        for other in (
            "http://accounts.example.com/",
            "https://accounts.example.com.evil.test/",
            "https://accounts-example.com/",
            "https://accounts.examp1e.com/",
            "https://accounts.example.co/",
            "https://accounts.example.com@evil.test/",
            "https://accounts.example.com:8443/",
            "https://www.example.com/",
            "https://example.com/",
            "https://xn--ccounts-8fg.example.com/",
            "https://\u0430ccounts.example.com/",
            "https://accounts.example.com./",
            "blob:https://accounts.example.com/1",
            "data:text/html,https://accounts.example.com/",
            "file:///C:/accounts.example.com",
            "about:blank",
            "",
            None,
            "accounts.example.com",
            "https://accounts.example.com\\@evil.test/",
            "https://accounts.example.com%2f.evil.test/",
            "javascript:alert(1)//https://accounts.example.com/",
            "https://accounts.example.com." + "a" * 190,
            "https://[broken",
        ):
            self.assertNotEqual(vault.origin(other), saved, other)
        for address, want in (
            ("http://localhost:8000/login", "http://localhost:8000"),
            ("http://127.0.0.1/", "http://127.0.0.1"),
            ("http://[::1]:5000/", "http://[::1]:5000"),
            ("http://192.168.0.7/", ""),
            ("http://localhost.evil.test/", ""),
            ("http://127.0.0.1.evil.test/", ""),
        ):
            self.assertEqual(vault.origin(address), want)

    def test_what_belongs_to_one_owner(self):
        for address, want in (
            ("https://login.example.com/", "example.com"),
            ("https://login.example.co.uk/", "example.co.uk"),
            ("https://asha.github.io/", "asha.github.io"),
            ("https://accounts.example.com.evil.test/", "evil.test"),
            ("https://co.uk/", ""),
            ("https://10.0.0.1/", ""),
            ("about:blank", ""),
        ):
            self.assertEqual(vault.domain(address), want, address)

    def test_a_program_that_others_can_replace(self):
        with tempfile.TemporaryDirectory() as folder:
            mine = Path(folder) / "own.exe"
            mine.write_bytes(b"")
            self.assertTrue(vault.replaceable(str(mine)))
        self.assertFalse(vault.replaceable(r"C:\Windows\System32\notepad.exe"))
        self.assertEqual(Path(vault.program(os.getpid())), Path(sys.executable).resolve())


class Where(Quick):
    def why(self, *inside, **more):
        return Page(*inside, **more).where()

    def test_refusals(self):
        good = "https://example.com/login"
        self.assertEqual(self.why(document(good, hidden())), (SITE, ""))
        for want, given in (
            ("isn't encrypted", dict(inside=[document("http://example.com/login", hidden())])),
            ("another website", dict(inside=[document(good, document("https://evil.test/", hidden()))])),
            ("another website", dict(inside=[document(good, document("about:srcdoc", hidden()))])),
            ("can't tell which website", dict(inside=[document("file:///C:/login.html", hidden())])),
            ("can't see a website", dict(inside=[])),
            ("address at the top", dict(inside=[document(good, hidden())], bar="other.test/login")),
            (
                "can't tell which app",
                dict(inside=[hidden()], win=winutil.Window(5, "", "", 6, "applicationframehost.exe", (0, 0, 9, 9))),
            ),
        ):
            place, why = self.why(*given.pop("inside"), **given)
            self.assertEqual(place, "")
            self.assertIn(want, why)
        with patch.object(vault, "replaceable", lambda path: True):
            self.assertIn("Other programs could change this app", self.why(document(good, hidden()))[1])

    def test_a_big_foreign_frame_is_not_the_page(self):
        self.assertEqual(
            self.why(document("https://example.com/", document("https://ads.test/", field("Search"))))[0], SITE
        )

    def test_a_page_that_is_still_being_listed(self):
        """A browser that was never asked before lists the user name first and the password a moment later. Sent like that, the form would go out without one."""
        good, times = "https://example.com/login", []
        page = Page(document(good, field("Email")))

        class Opened:
            def __enter__(self):
                return page

            def __exit__(self, *problem):
                pass

        fields = page.fields

        def slowly():
            times.append(1)
            if len(times) > 4:
                page.show(document(good, field("Email"), hidden()))
            return fields()

        page.fields = slowly
        with (
            patch.object(vault, "opened", lambda win: Opened()),
            patch.object(vault, "SLOW", 2),
            patch.object(vault, "TICK", 0.05),
        ):
            seen = vault.look(EDGE)
        self.assertEqual((seen["user"], seen["passwords"]), (True, 1))

    def test_the_address_bar_may_leave_out_www(self):
        self.assertEqual(
            self.why(document("https://www.example.com/", hidden()), bar="example.com")[0], "https://www.example.com"
        )


# ---- filling in


class Fill(Quick):
    good, other = "https://example.com/in", "https://example.com.evil.test/in"

    def fill(self, *inside, what="password", login=None, guard=lambda: True, text="", **more):
        page = Page(*inside, **more)
        login = login or Login(SITE, user="asha", password=SECRET, old="older", also=["https://login.example.com"])
        result = vault.fill(page, login, what, guard, text)
        self.assertNotIn(SECRET, repr(result))
        self.assertEqual(result["status"] == "done", bool(page.done) and "take all" not in result["summary"], result)
        return [text for _, text in page.done], result

    def test_only_the_one_right_field_is_filled(self):
        good, other = self.good, self.other
        for name, inside, more, want in (
            ("right page", [document(good, field("Email"), hidden())], {}, [SECRET]),
            (
                "an added origin, also as a frame",
                [document(good, document("https://login.example.com/x", hidden()))],
                {},
                [SECRET],
            ),
            ("lookalike", [document(other, hidden())], {}, []),
            ("our frame in another page", [document(other, document(good, hidden()))], {}, []),
            ("another frame in our page", [document(good, document(other, hidden()))], {}, []),
            ("not encrypted", [document("http://example.com/", hidden())], {}, []),
            ("a frame without an address", [document(good, document("about:srcdoc", hidden()))], {}, []),
            ("no document", [hidden()], {}, []),
            ("no field", [document(good)], {}, []),
            ("two fields for one password", [document(good, hidden(), hidden())], {}, []),
            ("switched off", [document(good, hidden(enabled=False))], {}, []),
            ("off the screen", [document(good, hidden(seen=False))], {}, []),
            ("read only", [document(good, hidden(readonly=True))], {}, []),
            ("shown in clear", [document(good, field("Password"))], {}, []),
            ("something in the way", [document(good, hidden())], dict(guard=lambda: False), []),
            (
                "no user name saved",
                [document(good, field("Email"), hidden())],
                dict(what="user", login=Login(SITE, password=SECRET)),
                [],
            ),
            (
                "new password twice",
                [document(good, hidden("New password"), hidden("Repeat"))],
                dict(what="new"),
                [SECRET, SECRET],
            ),
            (
                "new password, second field elsewhere",
                [document(good, hidden(), document(other, hidden()))],
                dict(what="new"),
                [],
            ),
            ("new password, one field", [document(good, hidden())], dict(what="new"), []),
            (
                "three fields, the old one",
                [document(good, hidden("One"), hidden("Two"), hidden("Three"))],
                dict(what="old"),
                ["older"],
            ),
            (
                "three fields, the new ones",
                [document(good, hidden("One"), hidden("Two"), hidden("Three"))],
                dict(what="new"),
                [SECRET, SECRET],
            ),
            (
                "code",
                [document(good, field("Search"), field("Verification code"))],
                dict(what="code", text="482913"),
                ["482913"],
            ),
            (
                "no field for a code",
                [document(good, field("Postal code"), field("Promo code"), field("Card security code"))],
                dict(what="code", text="482913"),
                [],
            ),
        ):
            with self.subTest(name):
                self.assertEqual(self.fill(*inside, **more)[0], want)

    def test_a_box_for_each_digit(self):
        good, digits = self.good, list("482913")
        for name, row in (
            ("without names", boxes()),
            ("numbered", boxes(name="Digit {} of 6")),
            ("called code", boxes(name="Verification code, character {}")),
            ("hidden like a password", boxes(hidden=True)),
            ("in two halves", boxes(half=40)),
            ("close together", boxes(gap=0)),
            ("narrow", boxes(wide=30, high=50)),
        ):
            with self.subTest(name):
                done, result = self.fill(
                    document(good, field("Search"), *row, button("Verify")), what="code", text="482913"
                )
                self.assertEqual((done, result["summary"]), (digits, "Filled in."))
        self.assertEqual(self.fill(document(good, *boxes(4)), what="code", text="4829")[0], list("4829"))

    def test_what_is_no_row_of_boxes_for_a_code(self):
        good, column = self.good, [Node(vault.EDIT, "", rect=(100, 100 + 60 * n, 44, 48)) for n in range(6)]
        for name, row in (
            ("three are a date", boxes(3)),
            ("wide ones", boxes(wide=120)),
            ("a card", boxes(4, name="Card number, part {}")),
            ("below each other", column),
            ("too many", boxes(12)),
            ("one of them is in another frame", [*boxes()[:3], document(good, *boxes()[3:])]),
        ):
            with self.subTest(name):
                self.assertEqual(self.fill(document(good, *row), what="code", text="482913")[0], [])

    def test_number_fields_are_fields_too(self):
        """An OTP, 26 December 2026: six boxes that take only digits. Windows calls them spinners, and “I see no field for that here” was the answer."""
        some = [Node(vault.SPIN, "", rect=(100 + 56 * n, 300, 44, 48)) for n in range(6)]
        self.assertEqual(self.fill(document(self.good, *some), what="code", text="482913")[0], list("482913"))
        one = Node(vault.SPIN, "Enter OTP")
        self.assertEqual(self.fill(document(self.good, one), what="code", text="4829")[0], ["4829"])

    def test_boxes_that_take_another_number_of_digits_stay_empty(self):
        done, result = self.fill(document(self.good, *boxes(4)), what="code", text="482913")
        self.assertEqual((done, result["status"], result["seen"]), ([], "blocked", "size"))

    def test_boxes_are_no_password_and_no_user_name(self):
        page = Page(document(self.good, field("Email"), hidden(), *boxes(hidden=True)))
        self.assertEqual(
            [[el.name for el in page.wanted(what)] for what in ("user", "password")], [["Email"], ["Password"]]
        )
        with patch.object(vault, "opened", contextmanager(lambda win: (yield page))):
            seen = vault.look(EDGE)
        self.assertEqual((seen["passwords"], seen["code"], seen["digits"]), (1, True, 6))
        page.show(document(self.good, field("Code")))
        with patch.object(vault, "opened", contextmanager(lambda win: (yield page))):
            self.assertEqual([vault.look(EDGE)[name] for name in ("code", "digits")], [True, 0])

    def test_a_page_that_sends_the_code_by_itself(self):
        """There is no button to press then, and the boxes are gone."""
        page = Page(document(self.good, *boxes()))

        def put(el, text):
            Page.put(page, el, text)
            if len(page.done) == 6:
                page.show(document("https://example.com/home"))

        with patch.object(page, "put", put):
            result = vault.fill(page, Login(SITE), "code", lambda: True, "482913")
        self.assertEqual((result["status"], result["seen"]), ("done", "in"))

    def test_a_program_gets_only_its_own_login(self):
        app = winutil.Window(5, "App", "", 6, "app.exe", (0, 0, 9, 9))
        self.assertEqual(
            self.fill(hidden(), win=app, login=Login(r"C:\Program Files\App\app.exe", password=SECRET))[0], [SECRET]
        )
        self.assertEqual(
            self.fill(hidden(), win=app, login=Login(r"C:\Program Files\Other\app.exe", password=SECRET))[0], []
        )
        self.assertEqual(
            self.fill(
                document(self.good, hidden()), win=app, login=Login(r"C:\Program Files\App\app.exe", password=SECRET)
            )[0],
            [],
            "a web page inside a program",
        )

    def test_the_old_field_is_found_by_its_name(self):
        page = Page(document(self.good, hidden("New password"), hidden("Repeat it"), hidden("Current password")))
        self.assertEqual([el.name for el in page.wanted("old")], ["Current password"])
        self.assertEqual([el.name for el in page.wanted("new")], ["New password", "Repeat it"])

    def test_the_user_name_goes_right_before_the_password_and_never_into_a_search(self):
        page = Page(document(self.good, field("Newsletter"), field("Email"), hidden(), field("Comment")))
        self.assertEqual([el.name for el in page.wanted("user")], ["Email"])
        self.assertEqual(Page(document(self.good, field("Search"), hidden())).wanted("user"), [])
        self.assertEqual(
            Page(document(self.good, field("Email"), document(self.good, hidden()))).wanted("user"),
            [],
            "another document",
        )
        self.assertEqual(
            [el.name for el in Page(document(self.good, field("Search"), field("E-Mail oder Telefon"))).wanted("user")],
            ["E-Mail oder Telefon"],
        )

    def test_a_page_that_changes_in_between_gets_nothing(self):
        calls = []

        class Changing(Page):
            def places(self, el):
                calls.append(el)
                return {SITE} if len(calls) < 2 else {"https://evil.test"}

        page = Changing(document(self.good, hidden()))
        self.assertEqual(vault.fill(page, Login(SITE, password=SECRET), "password", lambda: True)["status"], "blocked")
        self.assertEqual(page.done, [])
        turns = iter([True, False])
        self.assertEqual(self.fill(document(self.good, hidden()), guard=lambda: next(turns))[0], [])

    def test_a_field_that_cuts_it_off_is_no_success(self):
        done, result = self.fill(document(self.good, hidden()), limit=8)
        self.assertEqual((result["status"], result["seen"]), ("failed", "length"))

    def test_an_added_place_is_never_the_empty_one(self):
        self.assertEqual(
            self.fill(document("about:blank", hidden()), login=Login(SITE, password=SECRET, also=[""]))[0], []
        )


class Send(Quick):
    good = "https://example.com/in"

    def send(self, *inside, text="", then=None, had=None, login=None):
        page = Page(document(self.good, *inside))
        for one in page.search(vault.EDIT):
            one.value = one.value or "x" * one.hidden  # filled in before
        if then is not None:
            for one in page.search(vault.BUTTON):
                one.act = lambda: page.show(*then)
        return page, vault.submit(page, login or Login(SITE, password=SECRET), lambda: True, lambda: False, text)

    def test_one_clear_button_is_pressed(self):
        for buttons, want in (
            (["Sign in"], ["Sign in"]),
            (["Sign in with Bank ID", "Log in", "Help"], ["Log in"]),
            (["Anmelden"], ["Anmelden"]),
            (["Log-in"], ["Log-in"]),
            (["Delete account"], []),
            (["Sign in", "Continue"], []),
        ):
            page, result = self.send(hidden(), *map(button, buttons))
            self.assertEqual(page.pressed, want)
            self.assertEqual(result.get("names"), None if want else buttons)

    def test_a_form_without_its_password_is_not_sent(self):
        page = Page(document(self.good, field("Email"), hidden(), button("Sign in")))
        result = vault.submit(page, Login(SITE, password=SECRET), lambda: True, lambda: False)
        self.assertEqual(
            (page.pressed, result["status"], result["summary"]),
            ([], "blocked", "The password field is still empty, so I didn't send it."),
        )

    def test_of_two_with_one_name_the_one_after_the_field(self):
        page, _ = self.send(button("Sign in"), hidden(), button("Sign in"))
        self.assertEqual(page.pressed, ["Sign in"])

    def test_the_button_that_the_person_names(self):
        page, _ = self.send(hidden(), button("Sign in"), button("Continue"), text="Continue")
        self.assertEqual(page.pressed, ["Continue"])

    def test_a_button_of_another_page_is_none(self):
        page = Page(document(self.good, hidden()), document("https://evil.test/", button("Sign in")))
        self.assertEqual(vault.submit(page, Login(SITE), lambda: True, lambda: False)["status"], "blocked")
        self.assertEqual(page.pressed, [])
        page, result = self.send(hidden(), button("Sign in"), login=Login("https://other.example"))
        self.assertEqual((page.pressed, result["status"]), ([], "blocked"))

    def test_what_comes_of_it(self):
        for name, first, then, want in (
            ("in", hidden(), [document("https://example.com/home")], "in"),
            ("in on another part of the site", hidden(), [document("https://app.example.com/home")], "in"),
            ("a code", hidden(), [document("https://example.com/code", field("Verification code"))], "code"),
            ("refused", hidden(), [document(self.good, hidden())], "still"),
            ("elsewhere", hidden(), [document("https://evil.test/")], "elsewhere"),
            ("still loading", hidden(), [document("about:blank")], "still"),
            ("second page", field("Email"), [document("https://example.com/pw", hidden())], "password"),
            (
                "second page of somebody else",
                field("Email"),
                [document("https://login.example.com/pw", hidden())],
                "elsewhere",
            ),
            ("nothing after the name", field("Email"), [document(self.good, field("Email"))], "still"),
            ("after the code", field("Code"), [document("https://example.com/home")], "in"),
        ):
            with self.subTest(name):
                self.assertEqual(self.send(first, button("Continue"), then=then)[1]["seen"], want)


class Task(Quick):
    """What the task process does with an order."""

    def setUp(self):
        super().setUp()
        self.page = Page(document("https://example.com/login", field("Email"), hidden(), button("Sign in")))
        self.front, self.events, self.reason, self.desktop = EDGE, [], None, "Default"
        self.more = [
            patch.object(vault, "opened", lambda win: contextmanager(lambda: (yield self.page))()),
            patch.object(winutil, "foreground", lambda: self.front),
            patch.object(winutil, "protected_reason", lambda win: self.reason),
            patch.object(winutil, "input_desktop", lambda: self.desktop),
            patch.object(winutil, "release_modifiers", lambda: None),
        ]
        for one in self.more:
            one.start()
        self.login = Login(SITE, user="asha", password=SECRET)
        vault.save(self.path, [self.login])

    def tearDown(self):
        for one in self.more:
            one.stop()
        super().tearDown()

    def do(self, what, id=None, stopped=lambda: False, **more):
        hands = vault.Hands(lambda ev, **kw: self.events.append((ev, kw)), stopped, ui_pid=os.getpid())
        result = hands.run("login", "", id=self.login.id if id is None else id, what=what, **more)
        self.assertNotIn(SECRET, repr((result, self.events)))
        return result

    def test_it_fills_and_tells_nothing_about_it(self):
        self.assertEqual([self.do("user")["status"], self.do("password")["status"]], ["done", "done"])
        self.assertEqual(self.page.done, [("Email", "asha"), ("Password", SECRET)])
        self.assertNotIn("asha", repr(self.events))

    def test_in_no_other_window(self):
        for change in (
            dict(front=winutil.Window(1, "", "", os.getpid(), "pythonw.exe", (0, 0, 9, 9))),
            dict(front=None),
            dict(reason="runs as administrator"),
            dict(desktop="Winlogon"),
        ):
            with self.subTest(change), patch.multiple(self, **change):
                self.assertIn(self.do("password")["status"], ("blocked", "failed"))
        self.assertEqual(self.do("password", stopped=lambda: True)["status"], "stopped")
        self.assertEqual(self.page.done, [])

    def test_a_cursor_in_the_address_bar_is_taken_out_first(self):
        self.page.bar.focused = True
        self.assertEqual(self.do("password")["status"], "done")
        self.page.done.clear()
        self.page.bar.focused = True
        with patch.object(Page, "focus", lambda self, el: None):
            self.assertIn("address bar", self.do("password")["summary"])
        self.assertEqual(self.page.done, [])

    def test_unknown_orders_and_logins(self):
        for order in (
            dict(what="everything"),
            dict(what="password", id="ffffffff"),
            dict(what="password", id="", place=SITE),
            dict(what="password", key="00"),
        ):
            self.assertNotEqual(self.do(**order)["status"], "done")
        self.assertEqual(self.page.done, [])

    def test_a_code_needs_no_saved_login_but_the_right_page(self):
        self.page.show(document("https://example.com/code", field("Code")))
        self.assertEqual(self.do("code", id="", place="https://other.test", text="482913")["status"], "blocked")
        self.assertEqual(self.page.done, [])
        self.assertEqual(self.do("code", id="", place=SITE, text="482913")["status"], "done")

    def test_the_code_of_an_authenticator_is_made_here(self):
        self.login.totp = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
        vault.save(self.path, [self.login])
        self.page.show(document("https://example.com/code", field("Code")))
        with patch.object(vault.time, "time", lambda: 45.0):
            self.do("code")
        self.assertEqual(self.page.done, [("Code", "287082")])

    def test_a_page_that_can_not_be_read(self):
        with patch.object(Page, "search", side_effect=OSError(SECRET)):
            self.assertEqual(self.do("password")["status"], "failed")

    def test_looking_tells_no_value(self):
        self.page.root.inside[1].inside[0].value = "asha"
        self.page.root.inside[1].inside[1].value = SECRET
        seen = vault.look(EDGE)
        self.assertEqual(
            (seen["place"], seen["passwords"], seen["user"], seen["filled"], seen["buttons"]),
            (SITE, 1, True, True, ["Sign in"]),
        )
        self.assertNotIn(SECRET, repr(seen))
        self.assertNotIn("asha", repr(seen))


@unittest.skipIf(H, "the task process needs the bundled Python")
class Process(unittest.TestCase):
    """The real task process with a real order. It ends before it looks at a window: nothing is saved under this number."""

    def test_a_secret_does_not_come_out_of_it(self):
        run = (
            "import sys; sys.path.insert(0, '.'); from ffdrive import host, vault; host.arm_hooks = lambda ctl: None; host.wu.release_modifiers = lambda: None; host.RUN_LOG_DIR = host.Path(sys.argv.pop(1))\n"
            "if sys.argv.pop(1) == 'broken': vault.load = lambda path, key: dict()[{0!r}]\n"
            "sys.exit(host.main())"
        )
        for how, status in (("whole", "blocked"), ("broken", "error")):
            with self.subTest(how), tempfile.TemporaryDirectory() as folder:
                order = dict(
                    cmd="step", kind="login", arg="", id="ffffffff", what="code", text=SECRET, key=b"key-Marker".hex()
                )
                args = [
                    sys.executable,
                    "-B",
                    "-c",
                    run.format(SECRET),
                    folder,
                    how,
                    "--text",
                    "sign in",
                    "--mode",
                    "drive",
                    "--step",
                    "--log-runs",
                ]
                with subprocess.Popen(
                    args,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    encoding="utf-8",
                    cwd=Path(__file__).resolve().parents[2],
                    env=dict(os.environ, LOCALAPPDATA=folder, PYTHONUTF8="1"),
                ) as task:
                    task.stdin.write(json.dumps(order) + "\n")
                    task.stdin.flush()
                    out = task.stdout.read()  # the pipe stays open until the task has ended: its end would mean “stop”
                    errors = task.stderr.read()
                result = [one for one in map(json.loads, out.splitlines()) if one["ev"] == "result"]
                self.assertEqual([one["status"] for one in result], [status], errors[-600:])
                logs = [file.read_text("utf-8") for file in Path(folder).rglob("*") if file.is_file()]
                self.assertTrue(logs, "there is a run log")
                for word in (SECRET, "key-Marker", b"key-Marker".hex()):
                    self.assertNotIn(word, out + errors + "".join(logs))


class Real(unittest.TestCase):
    """Two real fields of this test. They hang on a window that is never on the desktop."""

    def test_a_windows_password_field(self):
        user32, ready, own = ctypes.WinDLL("user32"), threading.Event(), {}
        user32.CreateWindowExW.restype = ctypes.c_void_p
        user32.CreateWindowExW.argtypes = [
            ctypes.c_ulong,
            ctypes.c_wchar_p,
            ctypes.c_wchar_p,
            ctypes.c_ulong,
            *[ctypes.c_int] * 4,
            *[ctypes.c_void_p] * 4,
        ]
        user32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_void_p]

        def fields():
            own["thread"] = threading.get_native_id()
            top = user32.CreateWindowExW(0, "Static", "", 0, 0, 0, 300, 100, -3, None, None, None)
            own["fields"] = [
                user32.CreateWindowExW(0, "Edit", "", 0x50000000 | style, 0, 0, 200, 20, top, None, None, None)
                for style in (0, 0x20)
            ]
            ready.set()
            message = ctypes.wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                user32.DispatchMessageW(ctypes.byref(message))

        thread = threading.Thread(target=fields, daemon=True)
        thread.start()
        self.assertTrue(ready.wait(3))
        text = "kT7#pängström€4"
        for handle, secret in zip(own["fields"], (False, True)):
            win = SimpleNamespace(hwnd=handle, pid=os.getpid(), exe="app.exe")
            with vault.opened(win) as page:
                found = page.search(vault.BUTTON, vault.EDIT)
                self.assertEqual((len(found), page.secret(found[0])), (1, secret))
                page.put(found[0], text)
                self.assertEqual(page.check(found, len(text))["status"], "done")
            buffer = ctypes.create_unicode_buffer(99)
            user32.SendMessageW(handle, 0x0D, 99, ctypes.cast(buffer, ctypes.c_void_p))
            self.assertEqual(buffer.value, text)
        user32.PostThreadMessageW(own["thread"], 0x12, 0, 0)
        thread.join(2)


# ---- the conversation

if H:
    from ffdesk import plan as planning, private, runtime

    d, p, v, pump = H.d, H.p, H.v, H.pump

    class Site(Page):
        """A pretend website that knows its password."""

        def __init__(
            self,
            kind="one",
            password=SECRET,
            code="",
            limit=99,
            address="https://example.com/login",
            user="",
            digits=0,
            late=0,
        ):
            super().__init__(limit=limit, bar=address.split("//")[1])
            self.kind, self.password, self.code, self.address, self.user, self.digits, self.late = (
                kind,
                password,
                code,
                address,
                user,
                digits,
                late,
            )
            getattr(self, kind)()

        def values(self):
            return [n.value for n in self.search(vault.EDIT)[1:]]

        def home(self):
            self.show(document(self.address.replace("login", "home"), button("Sign out")))

        def one(self):
            def send():
                (self.asks if self.code else self.home)() if self.values()[-1] == self.password else self.one()

            self.show(document(self.address, field("Email"), hidden(), button("Sign in", send)))

        def two(self):
            def send():
                self.home() if self.values()[-1] == self.password else self.two()

            self.show(
                document(
                    self.address,
                    field("Email"),
                    button("Next", lambda: self.show(document(self.address + "/2", hidden(), button("Sign in", send)))),
                )
            )

        def asks(self):
            def send():
                self.home() if "".join(self.values()[-(self.digits or 1) :]) == self.code else self.asks()

            self.show(
                document(
                    self.address + "/code",
                    *(boxes(self.digits) if self.digits else [field("Verification code")]),
                    *[] if self.late else [button("Verify", send)],
                )
            )

        def put(self, el, text):
            """With `late` the page has no button: it sends the code by itself, that many looks after the last box is full."""
            super().put(el, text)
            if self.late and len(self.values()) == self.digits and all(self.values()):
                threading.Timer(self.late, self.home).start()

        def new(self):
            def send():
                self.password = self.values()[-1]
                self.home()

            self.show(
                document(
                    self.address,
                    field("Email", value=self.user),
                    hidden("Password"),
                    hidden("Repeat password"),
                    button("Create account", send),
                )
            )

        def change(self):
            def send():
                old, new, _ = self.values()
                if old == self.password:
                    self.password = new
                    self.home()
                else:
                    self.change()

            self.show(
                document(
                    self.address,
                    hidden("Current password"),
                    hidden("New password"),
                    hidden("Repeat"),
                    button("Save changes", send),
                )
            )

    class Talk(Quick, H.Case):
        SPELLED = "K7#pQ2-b"

        def setUp(self):
            super().setUp()
            self.site, self.orders, self.results = Site(), [], []
            self.now = [
                patch.object(vault, "opened", lambda win: contextmanager(lambda: (yield self.site))()),
                patch.object(winutil, "foreground", lambda: EDGE),
                patch.object(planning, "front_window", lambda own: EDGE),
                patch.object(winutil, "release_modifiers", lambda: None),
                patch.object(private, "DOCUMENTS", Path(self.folder.name)),
            ]
            for one in self.now:
                one.start()
            d.private = private.Private(d)
            d.ears[:] = [d.own, d.private]

        def tearDown(self):
            d.private.end()
            d.private.clock.stop()
            for one in self.now:
                one.stop()
            super().tearDown()

        def keep(self, *logins, **more):
            vault.save(self.path, list(logins) or [Login(SITE, user="asha", password=SECRET)], **more)

        def kept(self, key=b""):
            return vault.load(self.path, key)

        def talk(self, *phrases):
            """Say these, one after the other, each when Freefall waits for it. -> what it said to the last one"""
            for text in phrases:
                self.spoken.clear()
                self.hear(text)
                self.settle()
            return " ".join(self.spoken)

        def settle(self):
            end = time.monotonic() + 8
            while time.monotonic() < end:
                pump(0.01)
                if d.task:
                    order = {k: x for k, x in self.steps.items() if k not in ("kind", "arg")}
                    self.orders.append(order)
                    result = vault.Hands(
                        lambda *a, **k: self.results.append((a, k)), lambda: False, ui_pid=os.getpid()
                    ).run("login", "", **order)
                    self.results.append(result)
                    host = d.task
                    d.on_event(dict(result, ev="result", generation=d.generation))
                    host.over = True
                    d.on_task_done(0)
                elif d.private.stage or d.own.question or not d.private.talk:
                    return pump(0.03)
            self.fail("the conversation is stuck")

        def clean(self, *markers):
            """None of these got anywhere, whatever the way there."""
            places = dict(
                asked=self.asked,
                runs=self.runs,
                extra=getattr(self, "extra", ""),
                shown=self.shown,
                spoken=self.spoken,
                results=self.results,
                before=list(p.before),
                rows=p.rows(),
                title=p.title,
                told=p.told,
                notes=p.notes,
                result=d.result,
                steps=d.steps,
                last=[d.last_task, getattr(d, "last_request", "")],
                history=getattr(d, "history", []),
                heard=d.own.before,
                said=[list(v.voice.said), v.voice.last, v.voice.rest],
                logs=d.logs.toPlainText(),
                entry=d.entry.text(),
                pill=d.pill.text.text(),
                orders=[{k: x for k, x in one.items() if k not in ("key", "text")} for one in self.orders],
                private=repr(vars(d.private)),
            )
            for marker in markers:
                for name, content in places.items():
                    self.assertNotIn(marker.casefold(), str(content).casefold(), name)

    class SignIn(Talk):
        def test_log_me_in(self):
            for kind in ("one", "two"):
                self.site = Site(kind)
                self.keep()
                said = self.talk("Log me in.")
                self.assertIn("Signing in to example dot com.", said)
                self.assertIn("You're signed in, as far as I can see.", said)
                self.assertEqual([text for _, text in self.site.done], ["asha", SECRET])
                self.clean(SECRET, "asha")

        def test_a_wrong_password(self):
            self.site = Site(password="another")
            self.keep()
            self.assertIn("It may not have accepted it.", self.talk("Sign me in."))
            self.site.password = SECRET
            self.assertIn("signed in", self.talk("Try again."))

        def test_nothing_is_done_in_view_mode(self):
            self.keep()
            with patch.object(d, "mode", return_value="view"):
                self.assertIn("drive mode", self.talk("Log me in."))
            self.assertEqual(self.orders, [])

        def test_after_a_change_that_nobody_confirmed_the_old_one_is_offered(self):
            self.keep(Login(SITE, user="asha", password="newer-one", old=SECRET))
            self.assertTrue(self.talk("Log me in.").endswith("Shall I?"))
            self.assertIn("signed in", self.talk("Yes."))
            self.assertEqual(
                (self.kept()[0].password, self.kept()[0].old),
                (SECRET, "newer-one"),
                "nobody said that the newer one is wrong",
            )
            self.clean(SECRET, "newer-one")

        def test_no_login_for_this_page(self):
            self.assertIn("I have no login for example dot com.", self.talk("Log me in."))
            self.assertEqual(self.orders, [])
            for page, want in (
                ("https://login.example.com/login", "also use it here"),
                ("https://example-login.com/login", "I won't fill it in here."),
                ("https://weather.test/login", "I have no login for weather dot test"),
            ):
                self.keep()
                self.site = Site(address=page)
                self.assertIn(want, self.talk("Log me in."))
                self.assertEqual((self.orders, self.site.done), ([], []))

        def test_also_use_it_here(self):
            self.keep()
            self.site = Site(address="https://login.example.com/login")
            self.talk("Also use it here.")
            self.assertEqual(self.kept()[0].also, ["https://login.example.com"])
            self.assertIn("signed in", self.talk("Log me in."))
            self.site = Site(address="https://example-login.com/login")
            self.talk("Also use it here.")
            self.assertEqual(self.kept()[0].also, ["https://login.example.com"])

        def test_the_browser_knows_it_already(self):
            self.site.search(vault.EDIT)[-1].value = SECRET
            self.assertIn("signed in", self.talk("Log me in."))
            self.assertEqual((self.site.done, self.site.pressed), ([], ["Sign in"]))

        def test_two_logins(self):
            self.keep(Login(SITE, "work", "asha", "wrong"), Login(SITE, "home", "asha2", SECRET))
            self.assertIn('You have two logins here: "work" and "home". Which one?', self.talk("Log me in."))
            self.assertIn("signed in", self.talk("Home, please."))
            self.clean(SECRET, "asha2")

        def test_several_buttons(self):
            def act():
                self.site.home()

            self.site.show(
                document(
                    "https://example.com/login",
                    field("Email"),
                    hidden(),
                    button("Continue", act),
                    button("Sign in", act),
                )
            )
            self.keep()
            self.assertIn("Which button should I press? Continue, or Sign in.", self.talk("Log me in."))
            self.assertIn("signed in", self.talk("The sign in one."))
            self.assertEqual(self.site.pressed, ["Sign in"])

        def test_a_code_is_read_out_in_pairs(self):
            self.site = Site(code="482913")
            self.keep()
            self.assertIn("It wants a code. Read it to me, in pairs.", self.talk("Log me in."))
            self.assertIn("I heard five digits. It should be six.", self.talk("48, 29, 1."))
            said = self.talk("Forty-eight, twenty-nine, thirteen.")
            self.assertIn("Six digits. Filled in.", said)
            self.assertIn("signed in", said)
            self.assertEqual(self.asked, [])
            self.clean("482913", "48, 29", "forty-eight", SECRET)

        def test_a_code_for_a_row_of_boxes(self):
            for late in (0, 0.001, 0.05):
                with self.subTest(late=late):
                    self.site = Site(code="482913", digits=6, late=late)
                    self.keep()
                    self.assertIn("It wants a code.", self.talk("Log me in."))
                    self.assertIn("I heard five digits. It should be six.", self.talk("48, 29, 1."))
                    said = self.talk("48, 29, 13.")
                    self.assertIn("Six digits. Filled in.", said)
                    self.assertIn("signed in", said)
                    self.assertEqual([text for _, text in self.site.done[-6:]], list("482913"))
                    self.clean("482913", "48, 29", SECRET)

        def test_a_code_of_another_length(self):
            self.site = Site("asks", code="4829", digits=4)
            self.assertIn("It wants a code.", self.talk("Read in the code."))
            self.assertIn("I heard six digits. It should be four.", self.talk("48, 29, 13."))
            self.assertIn("Four digits. Filled in.", self.talk("48, 29."))
            self.site = Site(
                "asks", code="48291357"
            )  # one field does not tell how many it takes: the same again counts
            self.talk("Read in the code.")
            self.assertIn("I heard eight digits. It should be six.", self.talk("48, 29, 13, 57."))
            self.assertIn("Eight digits. Filled in.", self.talk("48, 29, 13, 57."))
            self.clean("48291357", "48, 29")

        def test_an_authenticator_in_the_vault_answers_itself(self):
            self.site = Site(code="287082")
            self.keep(Login(SITE, user="asha", password=SECRET, totp="GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"))
            with patch.object(vault.time, "time", lambda: 45.0):
                self.assertIn("signed in", self.talk("Log me in."))
            self.clean("287082", "GEZDGNBV")

        def test_the_code_of_a_message(self):
            self.site.asks()
            message = "From: Example Accounts\nYour verification code is 482 913. It ends in 10 minutes. Order 7731."
            with patch.object(uia, "text", lambda win: message):
                self.assertIn(
                    'A six digit code, from "Example Accounts".', self.talk("Take the code from this message.")
                )
            self.talk("Yes.")
            self.assertIn("Filled in", self.talk("Read in the code."))
            self.assertEqual(self.site.done, [("Verification code", "482913")])
            self.clean("482913", "482 913")
            with patch.object(uia, "text", lambda win: "Lunch at 12? Code of conduct attached. 123456"):
                self.assertIn("I see no code here", self.talk("Take the code from this mail."))

        def test_stop_ends_it_and_forgets(self):
            self.site = Site(code="482913")
            self.keep()
            for word in ("Stop.", "Cancel."):
                self.site.one()
                self.talk("Log me in.")
                self.assertTrue(d.private.on)
                self.assertIn("Stopped", self.talk(word))
                self.assertFalse(d.private.on or d.private.talk)
            self.replies = ["say Hello."]
            self.say("How are you today my friend?")
            self.assertEqual(len(self.asked), 1, "afterwards everything is as before")

        def test_only_whole_phrases_start_it(self):
            for text, want in (
                ("Log me in.", "login"),
                ("Freefall, please sign me in.", "login"),
                ("Save this login.", "save"),
                ("Make a new password.", "make"),
                ("Make a new account password.", "make"),
                ("Change my password here.", "change"),
                ("Export my logins.", "export"),
                ("Lock my logins.", "lock"),
                ("Read in the code.", "code"),
                ("Delete my login for example dot com.", "delete"),
                ("Log me in to the discussion about cats", None),
                ("Click sign in.", None),
                ("Change my mind.", None),
                ("Check my sign-in.", None),
                ("Open the log.", None),
                ("Save the file.", None),
            ):
                got = private.request(text)
                self.assertEqual(got and got[0], want, text)

    class Saving(Talk):
        def test_a_login_that_the_person_has(self):
            self.site.password = self.SPELLED
            self.assertIn("What's the user name?", self.talk("Save a login."))
            said = self.talk("asha at example dot com.")
            self.assertIn("asha at example dot com", said)
            self.assertTrue(said.endswith("Shall I?"))
            self.assertIn("Spell it in groups of four", self.talk("Yes."))
            self.shown.clear()
            self.assertEqual(self.talk("Capital Kilo, seven, hash, papa."), "Four.")
            self.assertEqual(self.talk("Capital Quebec, two, dash, bravo."), "Four. Eight so far.")
            self.assertTrue(self.talk("Done.").endswith("Shall I?"))
            self.assertIn("Eight characters. Saved.", " ".join(self.shown))
            one = self.kept()[0]
            self.assertEqual((one.place, one.user, one.password), (SITE, "asha@example.com", self.SPELLED))
            self.assertIn("signed in", self.talk("Yes."))
            self.clean(self.SPELLED, "K7#p", "Q2-b", "quebec", "bravo")
            self.assertEqual(self.asked, [])

        def test_partial_words_are_not_shown(self):
            self.talk("Save a login.")
            self.shown.clear()
            v.handle(dict(event="partial", text="asha at"))
            self.assertEqual(self.shown, [])

        def test_the_user_name_is_not_shown_and_can_be_corrected(self):
            self.talk("Save a login.", "Usher at example dot com.")
            self.assertIn("a s h a at example dot com", self.talk("No, asha at example dot com."))
            for name in ("asha", "a s h a", "usher"):
                self.assertNotIn(name, " ".join(self.shown).lower())
            self.talk("Yes.", "Kilo, kilo.", "Done.")
            self.assertEqual(self.kept()[0].user, "asha@example.com")

        def test_a_correction_that_is_written_as_an_address_is_taken_at_once(self):
            self.talk("Save a login.", "Usher@example.com.")
            self.assertIn("a s h a at example dot com", self.talk("No, asha@example.com."))

        def test_help_and_wait_are_no_user_names(self):
            self.assertIn("What's the user name?", self.talk("Save a login."))
            for word in ("Help.", "Wait.", "One moment."):
                self.assertIn("What's the user name?", self.talk(word), word)

        def test_the_user_name_is_not_read_out_when_asked(self):
            self.talk("Save a login.", "Don't read it out.")
            self.assertNotIn("asha", self.talk("asha at example dot com."))
            self.assertTrue(d.private.on)

        def test_corrections_while_spelling(self):
            self.talk("Save a login.", "There is none.")
            self.assertIn("Nothing yet", self.talk("Done."))
            self.talk("Kilo, papa.")
            said = self.talk("Kilo, November 3rd, table.")
            self.assertIn("whole group again", said)
            self.assertIn("Two so far", self.talk("How many?"))
            self.assertEqual(self.talk("Romeo, two."), "Two. Four so far.")
            self.assertIn("Two so far", self.talk("Delete the last group."))
            self.talk("Start over.", "Capital alpha, five.")
            self.assertIn("Two characters", self.talk("Mike. Delete the last group.") + self.talk("Done."))
            self.assertEqual(self.kept()[0].password, "A5")

        def test_a_group_and_done_in_one_breath(self):
            self.talk("Save a login.", "There is none.", "Kilo, papa. Done.")
            self.assertEqual(self.kept()[0].password, "kp")

        def test_the_last_two_only_when_nobody_listens(self):
            self.talk("Save a login.", "There is none.", "Kilo, papa, capital romeo, two.")
            self.assertIn("Is anyone listening in?", self.talk("Last two."))
            self.assertNotIn("romeo", self.talk("Yes."))
            self.talk("Last two.")
            self.shown.clear()
            self.assertIn("capital romeo, two", self.talk("No."))
            self.assertNotIn("romeo", str(self.shown).lower())
            self.assertNotIn("romeo", v.voice.last.lower(), "“say that again” does not repeat it")

        def test_cancel_and_silence_keep_nothing(self):
            self.talk("Save a login.", "There is none.", "Kilo, papa, romeo, two.")
            self.talk("Cancel.")
            self.assertEqual(self.kept(), [])
            self.talk("Save a login.", "There is none.", "Kilo, papa, romeo, two.")
            self.spoken.clear()
            d.private.since -= 11
            d.private.wait()
            self.assertIn("Say done or cancel.", self.spoken[-1])
            d.private.since -= 61
            d.private.wait()
            self.assertFalse(d.private.on or d.private.talk)
            self.assertEqual(self.kept(), [])

        def test_the_lock_screen_ends_it(self):
            self.talk("Save a login.", "There is none.", "Kilo, papa, romeo, two.")
            v.up = True
            with patch.object(winutil, "input_desktop", return_value="Winlogon"):
                v.pump()
            self.assertFalse(d.private.on)
            self.assertEqual(self.kept(), [])

        def test_going_to_sleep_works_in_the_middle(self):
            self.talk("Save a login.", "There is none.")
            self.talk("Stop listening.")
            self.assertTrue(v.asleep)
            self.assertFalse(d.private.on)

        def test_what_is_never_kept(self):
            self.assertIn("Windows password", self.talk("Save my Windows password."))
            self.talk("Save a login.", "There is none.", "4 1 1 1 1 1 1 1", "1 1 1 1 1 1 1 1")
            self.assertIn("card number", self.talk("Done."))
            self.assertEqual(self.kept(), [])

        def test_typed_answers_go_the_same_way(self):
            self.talk("Save a login.", "There is none.")
            d.run("Kilo, papa, romeo, two.")
            self.settle()
            self.clean("kilo, papa")
            self.talk("Done.")
            self.assertEqual(self.kept()[0].password, "kpr2")

        def test_a_second_login_gets_a_name_and_the_same_user_a_new_password(self):
            self.keep(Login(SITE, user="asha@example.com", password="first"))
            self.talk("Save a login.", "ravi at example dot com.", "Yes.", "Kilo, papa.")
            self.assertIn("What shall I call", self.talk("Done."))
            self.talk("Home.", "Work.")
            self.assertEqual(
                {(one.name, one.user) for one in self.kept()},
                {("home", "ravi@example.com"), ("work", "asha@example.com")},
            )
            d.own.question = None
            self.talk("Save a login.", "asha at example dot com.", "Yes.", "Romeo, romeo.", "Done.")
            self.assertEqual({(one.name, one.password) for one in self.kept()}, {("home", "kp"), ("work", "rr")})

        def test_an_authenticator_secret(self):
            self.keep()
            self.assertIn("one safeguard less", self.talk("Add an authenticator key."))
            self.talk(
                "Golf echo zulu delta",
                "Golf november bravo victor",
                "Golf yankee three tango",
                "Quebec oscar juliet quebec",
            )
            self.assertIn("Saved", self.talk("Done."))
            self.assertEqual(vault.code(self.kept()[0].totp, 59), vault.code("GEZDGNBVGY3TQOJQ", 59))
            self.talk("Add an authenticator key.", "One, one, one, one.")
            self.assertIn("not the key of an authenticator", self.talk("Done."))

    class Made(Talk):
        def test_a_new_password_is_saved_before_it_is_filled_in(self):
            self.site = Site("new", user="asha@example.com")
            question = self.talk("Make a new password.")
            self.assertTrue(question.endswith("Shall I?"))
            self.assertEqual((self.kept(), self.site.done), ([], []))
            order, real = [], self.site.put
            self.site.put = lambda el, text: (
                order.append([one.password for one in self.kept()] == [text]),
                real(el, text),
            )
            said = self.talk("Yes.")
            self.assertEqual(order, [True, True], "it was on the disk each time")
            self.assertIn("Create account", said)
            self.assertEqual(self.site.pressed, [])
            self.talk("Yes.")
            self.assertEqual((self.site.pressed, self.site.password), (["Create account"], self.kept()[0].password))
            self.assertEqual(self.kept()[0].user, "asha@example.com")
            self.clean(self.site.password)

        def test_nothing_happens_without_a_yes(self):
            self.site = Site("new", user="asha")
            self.talk("Make a new password.", "No.")
            self.assertEqual((self.kept(), self.site.done, self.orders), ([], [], []))

        def test_a_page_that_takes_only_short_ones(self):
            self.site = Site("new", user="asha", limit=12)
            said = self.talk("Make a new password.", "Yes.")
            self.assertIn("The page doesn't take it.", said)
            self.talk("Yes.")
            self.assertTrue(self.kept()[0].password.isalnum())
            self.assertEqual(len(self.kept()), 1)
            d.own.question = None
            self.talk("Make a password with twelve characters.", "Yes.", "Yes.")
            self.assertEqual((len(self.site.password), len(self.kept())), (12, 1))

        def test_it_is_kept_when_the_page_has_no_place_for_it(self):
            self.site = Site("one")
            self.assertIn("The password is saved", self.talk("Make a new password.", "Yes.", "There is none."))
            self.assertEqual((len(self.kept()), self.site.done), (1, []))

        def test_changing_keeps_the_old_one_until_the_person_says_so(self):
            for answer, final in (("Yes.", "new"), ("No.", "old"), ("Stop.", "both")):
                self.site = Site("change")
                self.keep()
                self.assertTrue(self.talk("Change my password here.").endswith("Shall I?"))
                self.assertIn("Save changes", self.talk("Yes."))
                self.assertIn("Did the page accept it?", self.talk("Yes."))
                one = self.kept()[0]
                self.assertEqual((one.password, one.old), (self.site.password, SECRET))
                self.clean(SECRET, one.password)
                self.talk(answer)
                now = self.kept()[0]
                self.assertEqual(
                    (now.password, now.old),
                    dict(new=(one.password, ""), old=(SECRET, ""), both=(one.password, SECRET))[final],
                )

        def test_a_change_that_was_never_sent_is_taken_back(self):
            self.site = Site("one")
            self.keep()
            self.assertIn("The old one still counts", self.talk("Change my password.", "Yes."))
            self.assertEqual((self.kept()[0].password, self.kept()[0].old), (SECRET, ""))

    class Care(Talk):
        def test_deleting_names_the_act(self):
            self.keep(Login(SITE, user="asha", password=SECRET), Login("https://other.test", password="x"))
            self.assertIn("example dot com", self.talk("Delete my login for example dot com."))
            self.talk("Okay.")
            self.assertEqual(len(self.kept()), 2)
            self.talk("Yes, delete it.")
            self.assertEqual([one.place for one in self.kept()], ["https://other.test"])
            self.assertIn("I have no login for", self.talk("Delete my login for something dot org."))

        def test_exporting_names_the_act(self):
            self.keep()
            file = Path(self.folder.name) / "logins.csv"
            said = self.talk("Export my logins.")
            self.assertIn("anyone on this PC can read", said)
            self.assertTrue(said.endswith("Shall I?"))
            self.talk("Yes.")
            self.assertFalse(file.exists())
            self.assertIn("Documents", self.talk("Yes, export them."))
            self.assertIn(SECRET, file.read_text("utf-8"))
            self.clean(SECRET)
            self.talk("Delete the export.")
            self.assertFalse(file.exists())

        def test_a_file_of_the_person_is_not_overwritten(self):
            self.keep()
            file = Path(self.folder.name) / "logins.csv"
            file.write_text("my own list", "utf-8")
            self.talk("Export my logins.", "Yes, export them.")
            self.talk("Delete the export.")
            self.assertEqual(file.read_text("utf-8"), "my own list")

        def test_a_passphrase(self):
            self.keep()
            self.talk("Set a passphrase.")
            self.assertIn("six", self.talk("Kilo papa."))
            self.talk("Kilo, papa, romeo, delta, echo, mike.")
            self.assertIn("not the same", self.talk("Kilo, papa, romeo, delta, echo, golf."))
            self.talk("Kilo, papa, romeo, delta, echo, mike.", "Kilo papa romeo delta echo mike.")
            with self.assertRaises(OSError):
                self.kept()
            self.assertIn("signed in", self.talk("Log me in."), "it was just said")
            self.assertIn("Locked", self.talk("Lock my logins."))
            self.site.one()
            self.assertIn("Say your passphrase.", self.talk("Log me in."))
            self.assertIn("That wasn't it.", self.talk("Kilo papa romeo delta echo golf."))
            self.assertIn("signed in", self.talk("Kilo papa romeo, delta echo Mike."))
            self.clean("kprdem", "kilo", "echo golf", SECRET)
            self.assertNotIn(
                d.private.key.hex(),
                repr([{k: x for k, x in one.items() if k != "key"} for one in self.orders]) + repr(self.results),
            )
            self.talk("Lock my logins.")
            self.talk("Log me in.", "Kilo.", "Kilo.")
            self.assertIn("I'll stop here.", self.talk("Kilo."))
            self.assertFalse(d.private.on)

        def test_the_lock_screen_forgets_the_passphrase(self):
            self.keep()
            words = "Kilo, papa, romeo, delta, echo, mike."
            self.talk("Set a passphrase.", words, words)
            self.assertTrue(d.private.key)
            with patch.object(winutil, "input_desktop", return_value="Winlogon"):
                d.private.wait()
            self.assertFalse(d.private.key)

        def test_a_damaged_file_is_said_and_left_alone(self):
            self.keep()
            self.path.write_bytes(b"something else entirely")
            for text in ("Log me in.", "Save a login."):
                self.assertIn("can't open", self.talk(text))
            self.assertEqual(self.path.read_bytes(), b"something else entirely")

        def test_something_that_breaks_is_told_without_its_words(self):
            self.keep()
            with patch.object(vault, "look", side_effect=ValueError(SECRET)):
                self.assertTrue(self.talk("Log me in."))
            with (
                patch.object(private, "spoken_place", side_effect=KeyError(SECRET)),
                patch.object(private, "record") as kept,
            ):
                self.assertTrue(self.talk("Log me in."))
            self.assertTrue(kept.called)
            self.clean(SECRET)

        def test_no_secret_is_on_a_command_line(self):
            """The real way into a task process, up to the pipe."""
            made = []

            class Proc:
                pid, stdout, stderr = 1, [], []

                def __init__(self, args, **_):
                    made.append(args)
                    self.stdin, self.lines = self, []
                    made.append(self)

                def write(self, line):
                    self.lines.append(line)

                def flush(self):
                    pass

                def poll(self):
                    return None

                def wait(self):
                    return 0

            with (
                patch.object(runtime.sp, "Popen", Proc),
                patch.object(d, "keep_spare", False),
                patch.object(d, "spare", None),
                patch.object(d, "watch_task", lambda *a: None),
                patch.object(runtime, "exclude_from_capture", lambda window: None),
                patch.object(d, "run_host", type(d).run_host.__get__(d)),
            ):
                p.local(
                    "login", private.LABEL, lambda outcome: None, id="abcd1234", what="code", text="482913", key="aa55"
                )
                pump(0.4, lambda: len(made) > 1 and len(made[1].lines) > 1)
                d.task = None
            self.assertNotIn("482913", str(made[0]))
            self.assertNotIn("aa55", str(made[0]))
            self.assertNotIn("482913", made[1].lines[0], "the settings of the task")
            self.assertEqual(json.loads(made[1].lines[1])["text"], "482913")


if __name__ == "__main__":
    unittest.main()
