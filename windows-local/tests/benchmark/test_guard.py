"""What may leave the PC, and commands that could shut somebody out.

No network, no input, no real windows. All names, codes and card numbers are invented or public test numbers.
Run: app\\brain\\python\\python.exe -B tests\\benchmark\\test_guard.py
"""

import io
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError, URLError

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from ffdrive import cloud, foundry, intent, mind, names, onpage, router, window_actions as WA, winutil as wu  # noqa: E402
from test_everyday import BUTTON, EDGE1, EDIT, LINK, NOTE1, OTHER, PAGE, TEXT, Screen, item, window  # noqa: E402

SECRET = """
Kilo, X-ray, Bravo, Tango
kilo seven bravo hash
Type Kilo X-ray Bravo Tango
capital K, small x, seven, B, dollar sign
K, X, B, T
S as in Sam, O as in Oscar, M as in Mike, R as in Ravi
Alpha Bravo plus seven Tango
four eight two nine one three
4 8 2 9
4, 8, 2, 9, 1, 3
Type four eight two nine one three
The number is four eight two nine one three
double four eight two nine
four oh two nine
forty-eight, twenty-nine, thirteen
482913
482 913.
482,913
48, 29, 13
It's 482913
Enter 482913
4829
mein Passwort ist Sommer
Mein Passwort lautet Sommer2024
Das Kennwort für die Bank ist Sommer
Passwort: Sommer
mon mot de passe est soleil
mi contraseña es sol
mi contrasena es girasol
la clave es girasol
my password is hunter2
My password is zebra.
my password is correct horse battery staple
my password is old horse
the pass word is zebra
my password for the bank is zebra
the wifi password at home is blue whale
The password was zebra
my password: zebra
password zebra
type password zebra
Enter the password hunter2 and press Enter
log in with bob and hunter2
log in as bob hunter2
My username is bob and my password zebra
Sommer2024 is my password
zebra is the password
use zebra as my password
Type zebra in the password field
Put the blue whale into the password box
set my password to zebra
Change my password for Gmail to Sommer2024
Is Sommer2024 a good password?
How do I log in, my password is zebra
my password is
my passphrase is the quick brown fox
my secret is zebra
use the access token zebra
My api key is foo
the api key is AbC123
my pin is 4821
PIN 4821
pin number is 4 8 2 1
my pin is four eight two one
the code is 4821
The code they sent me is 482913
the code I got from the bank is 482 913
code: 4821
OTP 482913
OTP is 482913
the verification code is 48 29 13
Der Code ist 4821
el código es 4821
le code est 4821
4821 is the code
482913, that's my code
use 482913 as the verification code
Enter 4821 for the pin
type 4821 in the code field
enter 4821 to unlock
Use 123456 to continue
unlock it with 4821
change my pin to 4821
the CVV is 123
security code 123
4111 1111 1111 1111
card 4111 1111 1111 1111
Pay with 4111111111111111, expiry 12 27, code 123
four one one one one one one one one one one one one one one one
my card is 4111 1111 1111 1112
American Express 3782 822463 10005
my social security number is 123 45 6789
sk-abcdefghijklmnop1234
Paste AbCdEfGhIjKlMnOpQrStUvWx0123456789
The key is s0mm#r!24x
the password for Gmail should be zebra99
log in with 4821
my security answer is zebra
My password's zebra
fill in the password with zebra
Username bob, password zebra
the PIN's 4821
one time password 482913
mon mot de passe c'est soleil
my new password is going to be zebra
My password is not zebra, it's tiger
""".strip().splitlines()

ORDINARY = """
Call 98765 43210
Call +91 98765 43210
Call nine eight seven six five four three two one zero
Text Asha at 98765 43210 that I am late
Ravi's number is 98765 43210
Text the code to 98765 43210
Order number 123456
Track order 403-1234567-1234567
Where is my parcel, tracking number 9400 1234 5678 9012 3456 78
Order number four eight two nine one three
Flight 1 2 3 4
Invoice 482913 is not paid
Calculate 125000 plus 348000
What is 2 + 3 + 4 + 5
what is one plus two plus three plus four
Solve x plus two equals five
348 times 27
What is 15 percent of 24999?
Transfer 25,000 rupees to savings
Remind me at 10 30 45
Remind me on 24 12 2026 at 10 30
Set an alarm for 6:45
Meet me on 2026-12-24 at 18:30
Research the revolt of 1857 on Wikipedia
what happened in 1066
1857
2026
1500
12
10:30
Is 5000 steps a day enough
Print pages 1, 2, 3, 4
Read chapters two and three and four and five
Select rows 4 5 6 7
Open my bank
Check my bank balance
my bank account
bank details
Show the payment details
my credit card is lost
pay with my debit card
Pay with the card ending in 4242
Open the password manager
How do I reset my password?
How do I change my password when my phone is lost?
I forgot my password
Click forgot password
click Forgot password?
Change my password
Change my password to a stronger one
Reset my password and go to settings
My password is wrong
my password is not working
my password is too short
the password is incorrect, what now
What is my password?
Tell me what my password is
where is the password field
Put the cursor in the password field
Click the password field
What if the password is entered twice
the password must be at least 8 characters
Show saved passwords
Use Bitwarden for my passwords
What is a passphrase
What is a strong password
search for password managers
Look up how password hashing works
Read the article "How to choose a password"
Wie ändere ich mein Passwort?
Mein Passwort ist falsch
Wo ist mein Passwort?
Où est mon mot de passe ?
my password expired yesterday and I cannot log in
this is the password page
Send the password reset link to Ravi
what is a token in AI
How do I get an API key?
search for The Secret Garden
the secret is to practise every day
pin this tab
Pin the 2024 report to the top
Pin 2024 report to the start menu
What is the PIN for?
My zip code is 90210
The postal code is 560001
the area code is 0711
Error code 1603, what is that
use promo code 20241224
Open Visual Studio Code and open file 1234
The code is 2000 lines long
Write code that prints 1000 numbers
review the code from 2024
log in with Google
Log in as Ravi Kumar
Sign in with my Google account and open the calendar
tell me about the World Bank
Drag the orange card into Done
Select the leftmost card
Find a 4 star hotel in India
Find a 4 star hotel, 2 nights in Lima in November
Book a hotel in Quebec for Mike and Victor
Fly Delta to Lima in November
What does NASA stand for
Open the PDF of the FAQ in HTML
Write to ravi2@example.com about the B737
Open Windows11 settings
Open example.com/a-long-page-name-with-2024-in-the-middle-of-it
Search for iPhone 15 and Samsung S24 under 50000 rupees
type hello
My password changed
count one two three four five
Why is my password not accepted
the password is on the desk
My password is written on a paper
Passwort vergessen
Ask Mike, Oscar, Victor and Juliet to join
I need my password to log in
Kilo
Lima
yes
""".strip().splitlines()


class WhatMayLeave(unittest.TestCase):
    def test_secrets_stay_on_the_pc(self):
        for text in SECRET:
            with self.subTest(text=text):
                self.assertTrue(cloud.withheld(text))
                self.assertFalse(cloud.permits_text(text))

    def test_ordinary_requests_go_through(self):
        for text in ORDINARY:
            with self.subTest(text=text):
                self.assertEqual(cloud.withheld(text), "")
                self.assertTrue(cloud.permits_text(text))

    def test_politeness_and_case_change_nothing(self):
        for text in SECRET:
            for form in ("Freefall, " + text, text.upper(), text.rstrip(".?") + ", please."):
                if text.startswith(("sk-", "Paste")) and form.isupper():
                    continue
                with self.subTest(text=form):
                    self.assertTrue(cloud.withheld(form))

    def test_a_secret_after_a_pause_is_still_one(self):
        """A pause ends a phrase, so the second half arrives alone."""
        for before, text in (
            ("My password is", "zebra"),
            ("My password is.", "The blue whale."),
            ("the code is", "48 29"),
            ("Kilo. X-ray.", "Bravo. Tango."),
            ("Kilo, X-ray, Bravo, Tango", "seven, hash"),
            ("4 8", "2 9"),
            ("48", "29"),
            ("4111 1111", "1111 1111"),
        ):
            with self.subTest(text=text):
                self.assertTrue(cloud.withheld(text, before))
        for before, text in (
            ("My password is", "Open Notepad"),
            ("My password is zebra", "scroll down"),
            ("my password is", "What time is it?"),
            ("Kilo, X-ray, Bravo, Tango", "Open the mail"),
            ("Open Notepad", "zebra"),
            ("Order number 123456", "1857"),
            ("My password is wrong", "7"),
            ("Open Notepad", "12"),
            ("", "zebra"),
        ):
            with self.subTest(text=text):
                self.assertEqual(cloud.withheld(text, before), "")

    def test_a_time_of_day_is_not_spelled_out(self):
        for text in (
            "Fill in the form with the name Mirasha, two people, on Wednesday at 2:30 p.m.",
            "Create an event at 10:15 a.m.",
            "Dentist at 2:30 P.M. in room 4 B",
            "Fly to L.A. at 6:20 a.m.",
            "From 9 a.m. to 5 p.m.",
            "Dentist at 2.30 p.m. today",
            "Meet Tom at 2 30 p.m.",
            "A table for two, 7:30 p.m. I hope",
            "Remind me at 9 a.m., 1 p.m. and 5 p.m.",
            "Set alarms for 7 a.m., 8 a.m. and 9 a.m.",
            "Remind me at 8 a.m., 8 p.m.",
            "Is 2:30 p.m., 3 p.m. or 4 p.m. free?",
        ):
            self.assertEqual(cloud.withheld(text), "", text)
        for text in (
            "h u n t e r 2",
            "p m 4 7 k",
            "a m 2 3 0 p m x",
            "It is k 4 r 9 x at 2:30 p.m.",
            "My login is B 7 A. M. Q 2",
            "K 7 P.M. 4 X",
            "1 2 3 4 P.M.",
            "k 12:34 b 9",
            "kilo 7 p.m. bravo 4 x",
            "My login is B 7 P.M. capital Q 2",
            "The word is K dash 4 P.M. dash 9",
            "capital mike 7 P.M. capital romeo 4",
            "capital K 4 P.M. capital B 9",
            "B 7 A.M. double 4 Q",
            "T 22 4 P.M. 37 B",
            "K 7 P.M. exclamation mark 4",
        ):
            self.assertTrue(cloud.withheld(text), text)

    def test_the_reason_is_said_and_never_the_secret(self):
        said = {
            kind: cloud.withheld(text)
            for kind, text in dict(
                password="my password is zebra",
                code="the code is 4821",
                spelled="Kilo, X-ray, Bravo, Tango",
                card="4111 1111 1111 1111",
                long="hello " * 900,
            ).items()
        }
        self.assertEqual(len(set(said.values())), 5, said)
        self.assertIn("password", said["password"])
        self.assertIn("card", said["card"])
        self.assertIn("long", said["long"])
        for text in said.values():
            self.assertNotRegex(text, r"zebra|4821|4111|Kilo|\b(?:yes|no)\b")
            self.assertEqual(cloud.withheld(text), "", "Freefall must be able to say its own sentence")
        self.assertTrue(cloud.withheld(""), "nothing is not a request")

    def test_a_long_text_is_looked_at_quickly(self):
        start = time.perf_counter()
        for text in (
            "password " * 440,
            "4 " * 1990,
            "a" * 3990,
            "code is my " * 360,
            "enter " * 660,
            "my password is not " * 200,
        ):
            cloud.withheld(text)
        self.assertLess(time.perf_counter() - start, 1.5)


ADMIN = window(20, "taskmgr.exe", "Task Manager", "TaskManagerWindow")
SHELL = window(21, "windowsterminal.exe", "PowerShell", "CASCADIA")
VAULT = window(22, "bitwarden.exe", "Bitwarden")
SIGN_IN = window(23, "msedge.exe", "Sign in to your account - Microsoft Edge")
OWN = wu.Window(30, "Freefall", "Qt", 77, "pythonw.exe", (0, 0, 400, 300))


class Pretend(Screen):
    """The pretend desktop, with everything window control asks of Windows."""

    def __init__(self, *windows, hung=(), dialog=None, rows=None, **more):
        super().__init__(*windows, **more)
        self.hung, self.dialog, self.rows, self.said, self.opened = set(hung), dialog, rows or {}, [], []

    def __enter__(self):
        super().__enter__()
        user32 = wu.user32
        user32.IsWindowVisible, user32.GetWindow = user32.IsWindow, lambda h, how: 0
        user32.IsHungAppWindow = lambda h: h in self.hung
        user32.SendMessageTimeoutW = lambda h, *rest: h not in self.hung
        user32.ShowWindow = user32.ShowWindowAsync = lambda h, how: (
            self.minimized.add(h) if how == WA.SW_MINIMIZE and h != ADMIN.hwnd else None
        )
        user32.PostMessageW = self.message
        user32.GetAsyncKeyState, user32.GetClassNameW = lambda key: 0, lambda *a: 0
        more = [
            patch.object(wu, "is_elevated", lambda pid: pid == ADMIN.pid),
            patch.object(wu, "popups", lambda front: []),
            patch.object(wu, "shell_open", self.open),
            patch.object(names, "visible", lambda w: list(self.rows.get(w.hwnd, ()))),
            patch.object(WA, "_wait", lambda cond, *_: bool(cond())),
        ]
        for one in more:
            one.start()
        self.patches = more[::-1] + self.patches
        return self

    def message(self, hwnd, message, *_):
        self.said.append(hwnd)
        if self.dialog:
            self.dialog(self, hwnd)
        else:
            self.order = [w for w in self.order if w.hwnd != hwnd]

    def open(self, target, *_):
        self.opened.append(target)
        self.order.insert(0, window(40, "applicationframehost.exe", "Settings", "ApplicationFrameWindow"))
        return True


def run(text, own=0, focus=0):
    return WA.Runner(lambda *a, **k: None, lambda: False, ui_pid=own, focus_hwnd=focus).run(
        WA.plan(text, router.parse) or WA.continuation(text)[0], plan_runner=lambda p: dict(status="done", summary="")
    )


LEAVING = (
    "Switch to Notepad",
    "Show the desktop",
    "Minimize this window",
    "Minimize everything",
    "Open Edge",
    "Open Gmail",
    "switch back",
    "go to the previous window",
    "Close this window",
    "Open a new tab",
    "Search for cheap flights",
    "Wi-Fi settings",
    "Can you please switch to Notepad?",
    "Open Notepad and maximize it",
)
STAYING = (
    "type hello",
    "click OK",
    "scroll down",
    "press enter",
    "go back",
    "Maximize this window",
    "maximize this and open Edge",
    "read this page",
    "click Allow",
    "write hello and open Notepad",
    "select everything",
    "what does it say",
    "undo that",
    "Snap this to the left",
)


VIDEO = window(24, "msedge.exe", "How to tie a tie - YouTube - Microsoft Edge")
NOTE = window(25, "notepad.exe", "Untitled - Notepad", "Notepad")


class WholeScreen(unittest.TestCase):
    """A video that fills the screen, and the way back."""

    def run_(self, text, front, video=True, large=False, answers=(27,)):
        """`answers`: the keys that end it. -> (what came of it, the keys, how the window was changed)"""
        now, keys, shown = dict(large=large), [], []

        def full(win, *a, **k):
            if not video:
                return None
            now["large"] = True
            return True, "The video fills the screen."

        def pressed(self, w, *vks):
            keys.append(vks)
            if vks[0] in answers:
                now["large"] = False

        with (
            Pretend(front) as screen,
            patch.object(onpage, "full", full),
            patch.object(onpage, "_fills", lambda win: now["large"]),
            patch.object(WA.Runner, "_keys_to", pressed),
        ):
            wu.user32.ShowWindow = lambda h, how: shown.append(how)
            wu.user32.IsZoomed = lambda h: WA.SW_MAXIMIZE in shown[-1:]
            return run(text), keys, shown

    def test_the_video_and_not_the_window(self):
        for text in ("Full screen.", "Make the video full screen."):
            result, _, shown = self.run_(text, VIDEO)
            self.assertEqual((result["status"], result["summary"], shown), ("done", "The video fills the screen.", []))

    def test_without_a_video_it_is_the_window(self):
        for front in (NOTE, VIDEO):
            result, _, shown = self.run_("Full screen.", front, video=False)
            self.assertEqual((result["status"], shown), ("done", [WA.SW_MAXIMIZE]))
            self.assertIn("Maximized", result["summary"])

    def test_a_video_that_is_not_there(self):
        result, _, shown = self.run_("Make the video full screen.", VIDEO, video=False)
        self.assertEqual((result["status"], shown), ("unverified", []))
        self.assertIn("no button for full screen", result["summary"])

    def test_out_of_it_again(self):
        result, keys, _ = self.run_("Leave full screen.", VIDEO, large=True)
        self.assertEqual((result["status"], keys), ("done", [(27,)]))
        result, keys, _ = self.run_("Exit full screen, please.", VIDEO, large=True, answers=(0x7A,))
        self.assertEqual((result["status"], keys), ("done", [(27,), (0x7A,)]), "that was the browser itself")
        result, keys, _ = self.run_("Leave full screen.", VIDEO, large=True, answers=())
        self.assertEqual(result["status"], "unverified")

    def test_nothing_fills_the_screen(self):
        result, keys, shown = self.run_("Leave full screen.", VIDEO)
        self.assertEqual(
            (result["status"], result["summary"], keys, shown), ("done", "Nothing fills the screen now.", [], [])
        )


class WaysOut(unittest.TestCase):
    """An administrator's window, a command window, a safe for passwords: nothing is done in there, but nobody is locked in."""

    def test_what_leads_away_and_what_does_not(self):
        for text in LEAVING:
            with self.subTest(text=text):
                self.assertTrue(WA.leaves(text))
        for text in STAYING:
            with self.subTest(text=text):
                self.assertFalse(WA.leaves(text))

    def test_on_a_sign_in_page_windows_may_do_what_needs_no_look_at_it(self):
        for text in LEAVING + ("scroll down", "go back", "Maximize this window", "close the tab"):
            with self.subTest(text=text):
                self.assertTrue(WA.local(text))
        for text in ("type hello", "click OK", "press enter", "read this page", "fill in my name"):
            with self.subTest(text=text):
                self.assertFalse(WA.local(text))

    def test_the_reason_is_plain_and_tells_the_way_out(self):
        with Pretend(ADMIN):
            said = {w.exe: WA.barrier(w) for w in (ADMIN, SHELL, VAULT, SIGN_IN)}
        self.assertIn("This window runs as administrator. My clicks don't arrive there.", said["taskmgr.exe"])
        self.assertEqual(len(set(said.values())), 4)
        for text in said.values():
            self.assertRegex(text, "“switch to” and an app")
            self.assertNotRegex(text, r"UIPI|UAC|\.exe|bypass")

    def test_leaving_works_from_every_closed_window(self):
        for blocked in (ADMIN, SHELL, VAULT, SIGN_IN):
            with self.subTest(blocked.exe), Pretend(blocked, NOTE1, OTHER) as screen:
                self.assertEqual((run("Switch to Notepad")["status"], screen.order[0].hwnd), ("done", 3))

    def test_show_the_desktop_with_an_administrators_window(self):
        with Pretend(ADMIN, NOTE1, OTHER) as screen:
            result = run("Show the desktop")
            self.assertTrue({3, 9} <= screen.minimized)
            self.assertIn("administrator", result["summary"])
        with Pretend(SHELL, NOTE1) as screen:
            self.assertEqual((run("Show the desktop")["status"], screen.minimized), ("done", {21, 3}))

    def test_nothing_else_happens_in_a_closed_window(self):
        for blocked in (ADMIN, SHELL, VAULT):
            for text in ("Close this window", "scroll down"):
                with self.subTest((blocked.exe, text)), Pretend(blocked, NOTE1) as screen:
                    result = run(text)
                    self.assertNotEqual(result["status"], "done")
                    self.assertEqual((screen.said, screen.minimized, screen.log), ([], set(), []))

    def test_a_sign_in_page_can_be_closed_by_the_user_but_not_by_the_model(self):
        with Pretend(SIGN_IN, NOTE1) as screen:
            self.assertEqual((run("Close this window")["status"], screen.said), ("done", [23]))
        with Pretend(SIGN_IN, NOTE1) as screen:
            result = WA.planner_action("close this window", "close it", lambda *a, **k: None, lambda: False)
            self.assertNotEqual(result["status"], "done")
            self.assertEqual(screen.said, [])

    def test_where_names_may_be_clicked_stays_as_strict_as_it_is(self):
        """The model's agent, the ear and the plan ask the same question. A looser answer would show them a sign-in page."""
        chat_app = window(24, "claude.exe", "Claude")
        with Pretend(NOTE1):
            for closed in (
                ADMIN,
                SHELL,
                VAULT,
                SIGN_IN,
                OWN,
                chat_app,
                window(5, "explorer.exe", "Music"),
                window(25, "msedge.exe", "Enter payment details"),
                window(26, "consent.exe", "User Account Control"),
                None,
            ):
                self.assertFalse(names.usable(closed, ui_pid=OWN.pid), closed)
            self.assertTrue(names.usable(NOTE1, ui_pid=OWN.pid))
            self.assertTrue(names.usable(chat_app, named_apps=("claude.exe",)))


class Deaf(unittest.TestCase):
    """After these nobody can hear the user any more, and somebody else has to help."""

    def test_it_is_asked_by_name(self):
        for text, word in (
            ("Shut down the computer", "shut down"),
            ("shut the PC down", "shut down"),
            ("Turn off the computer", "shut down"),
            ("switch off my laptop", "shut down"),
            ("power off", "shut down"),
            ("Restart the computer", "restart"),
            ("reboot", "restart"),
            ("please restart", "restart"),
            ("Restart Windows now", "restart"),
            ("Sign out of Windows", "sign out"),
            ("sign out", "sign out"),
            ("log off", "sign out"),
            ("Put the computer to sleep", "sleep"),
            ("hibernate", "sleep"),
            ("Lock the computer", "lock"),
            ("Turn off the Wi-Fi", "turn off"),
            ("turn the wifi off", "turn off"),
            ("Disable Bluetooth", "turn off"),
            ("disconnect from the wifi", "turn off"),
            ("Turn on airplane mode", "turn on"),
            ("Can you shut down the computer?", "shut down"),
        ):
            with self.subTest(text=text):
                self.assertIsNone(WA.parse(text), "that is no window")
                name, question = WA.deaf(text)
                self.assertEqual(name, word)
                self.assertRegex(question, "Shall I\\?")
                self.assertTrue(question.endswith("Shall I?"))
                self.assertNotRegex(question, r"\b(?:yes|no)\b")
                self.assertTrue(intent.named(mind.bare(f"yes, {word}"), word))
                self.assertFalse(intent.named("yes", word))

    def test_other_requests_with_these_words(self):
        for text in (
            "How do I shut down the computer?",
            "Search for restart the computer",
            "restart the router",
            "Restart Freefall",
            "sign out of Gmail",
            "Turn on the Wi-Fi",
            "turn off airplane mode",
            "close this window",
            "Shut down Notepad",
            "restart the video",
            "Turn off the lights",
            "lock this note",
            "turn off the sound",
            "Why does the computer restart?",
            "write shut down the computer",
            "sleep",
            "go to sleep",
            "Log out of Facebook",
            "turn off captions",
            "Open the sleep settings",
        ):
            with self.subTest(text=text):
                self.assertIsNone(WA.deaf(text))

    def test_an_app_is_still_closed(self):
        self.assertEqual([(o.kind, o.target) for o in WA.parse("Shut down Notepad")], [("close", "notepad")])
        for text in ("close the computer", "exit Windows"):
            self.assertIsNone(WA.parse(text), "the window in front was closed for this")


class Closing(unittest.TestCase):
    def test_freefalls_own_window_in_front_protects_the_one_behind(self):
        for text in ("Close this window", "close it", "close the current window", "close this app", "quit this"):
            with self.subTest(text=text), Pretend(OWN, NOTE1, OTHER) as screen:
                result = run(text, own=OWN.pid, focus=3)
                self.assertEqual((result["status"], screen.said), ("blocked", []))
                self.assertIn("“close Notepad”", result["summary"])

    def test_a_name_still_closes_what_it_names(self):
        with Pretend(OWN, NOTE1, OTHER) as screen:
            self.assertEqual((run("close Notepad", own=OWN.pid)["status"], screen.said), ("done", [3]))

    def test_a_document_that_is_called_like_freefall(self):
        """It was left out, so “close this window” closed the one behind it."""
        paper = window(7, "notepad.exe", "Freefall ideas.txt - Notepad", "Notepad")
        with Pretend(paper, OTHER) as screen:
            self.assertEqual((run("Close this window", own=OWN.pid)["status"], screen.said), ("done", [7]))

    # New Notepad asks inside its own window, older programs in a second one.
    ASKS = [
        item("Do you want to save changes to a.txt?", TEXT, (300, 300, 300, 20)),
        item("Save", BUTTON, (300, 350, 80, 30)),
        item("Don't save", BUTTON, (400, 350, 80, 30)),
        item("Cancel", BUTTON, (500, 350, 80, 30)),
    ]
    MENU = [
        item("File", BUTTON, (0, 0, 50, 20)),
        item("Close", BUTTON, (850, 0, 40, 20)),
        item("hello", EDIT, (0, 30, 900, 600)),
    ]

    def inside(self, screen, hwnd):
        screen.rows[hwnd] = self.MENU + self.ASKS

    def beside(self, screen, hwnd):
        screen.order.insert(0, wu.Window(8, "Notepad", "#32770", 1003, "notepad.exe", (300, 300, 600, 400)))
        screen.rows[8] = [item("Close", BUTTON, (850, 0, 40, 20)), *self.ASKS]

    def test_a_question_of_the_app_is_read_out(self):
        for dialog in (self.inside, self.beside):
            with self.subTest(dialog.__name__), Pretend(NOTE1, OTHER, rows={3: self.MENU}, dialog=dialog):
                result = run("Close Notepad")
                self.assertEqual(result["status"], "asked")
                self.assertEqual(
                    result["summary"],
                    "Notepad asks: Do you want to save changes to a.txt? Say “Save”, “Don't save” or “leave it open”.",
                )

    def test_the_answer_presses_that_button_and_nothing_else(self):
        for said, button in (
            ("Save", "Save"),
            ("save it please", "Save"),
            ("Don't save.", "Don't save"),
            ("do not save it", "Don't save"),
            ("discard it", "Don't save"),
            ("leave it open", "Cancel"),
            ("go back", "Cancel"),
            ("no, keep it open", "Cancel"),
        ):
            for dialog in (self.inside, self.beside):
                with (
                    self.subTest((said, dialog.__name__)),
                    Pretend(NOTE1, OTHER, rows={3: self.MENU}, dialog=dialog) as screen,
                ):
                    question = run("Close Notepad")["summary"]
                    self.assertTrue(WA.answered(said, question))
                    pressed = []

                    def press(name, *_, pick, **more):
                        pressed.append(pick(screen.rows[screen.order[0].hwnd], (0, 0, 900, 700))["title"])
                        screen.rows[3] = self.MENU
                        screen.order = [w for w in screen.order if w.hwnd != 8 and (w.hwnd != 3 or button == "Cancel")]
                        return dict(status="done", summary="")

                    with patch.object(names, "click", press):
                        result = run(f"Close Notepad\nYou asked: {question}\nThe user answered: {said}")
                    self.assertEqual((pressed, result["status"], screen.said), ([button], "done", [3]))

    def test_a_window_that_waits_behind_its_question_is_not_the_one_to_press_in(self):
        """Some programs list the question in the window behind it too. That one cannot come to the front."""
        with Pretend(NOTE1, OTHER, rows={3: self.MENU}, dialog=self.beside) as screen:
            question, pressed = run("Close Notepad")["summary"], []
            screen.rows[3] = self.MENU + self.ASKS
            box = screen.order.pop(0)

            def press(name, *_, pick, **more):
                pressed.append(pick(screen.rows[8], (0, 0, 900, 700))["title"])
                screen.order.clear()
                return dict(status="done", summary="")

            with (
                patch.object(names, "click", press),
                patch.object(wu, "popups", lambda front: [box]),
                patch.object(wu, "focus", lambda hwnd, timeout=0: hwnd == 8),
            ):
                result = run(f"Close Notepad\nYou asked: {question}\nThe user answered: Save")
            self.assertEqual((pressed, result["status"]), (["Save"], "done"))

    def test_the_last_of_two_questions_counts(self):
        text = "Close Notepad\nYou asked: Which window do you mean? Please give a distinctive title.\nThe user answered: a.txt"
        self.assertEqual(WA.continuation(text)[1], "a.txt")
        chain, _ = WA.continuation(
            text + "\nYou asked: Notepad asks: Save? Say “Save” or “leave it open”.\nThe user answered: save"
        )
        self.assertEqual([(o.kind, o.target, o.arg) for o in chain], [("answer", "Notepad", "Save")])

    def test_what_comes_after_the_closing_still_happens(self):
        chain, _ = WA.continuation(
            "Close Notepad and open Edge\nYou asked: Notepad asks: Save? Say “Save” or “leave it open”.\nThe user answered: save",
            router.parse,
        )
        self.assertEqual([o.kind for o in chain], ["answer", "open_app"])

    def test_an_unclear_answer_presses_nothing(self):
        question = "Notepad asks: Do you want to save changes to a.txt? Say “Save”, “Don't save” or “leave it open”."
        for said in ("What time is it?", "open Edge", "maybe", "never save it that way", "yes"):
            with self.subTest(said):
                self.assertEqual(WA.answered(said, question), "")
                self.assertIsNone(
                    WA.continuation(f"Close Notepad\nYou asked: {question}\nThe user answered: {said}")[0]
                )

    def test_buttons_called_yes_and_no_are_not_read_out(self):
        """The answer would be taken for the echo of the question."""

        def old(screen, hwnd):
            screen.order.insert(0, wu.Window(8, "Editor", "#32770", 1003, "notepad.exe", (300, 300, 600, 400)))
            screen.rows[8] = [
                item("Save changes?", TEXT, (300, 300, 300, 20)),
                *(item(t, BUTTON, (300, 350 + n, 80, 30)) for n, t in enumerate(("Yes", "No", "Cancel"))),
            ]

        with Pretend(NOTE1, OTHER, dialog=old):
            question = run("Close Notepad")["summary"]
        self.assertNotRegex(question, r"(?i)\b(?:yes|no)\b")
        self.assertEqual(
            [WA.answered(t, question) for t in ("yes", "Yes, please.", "no", "leave it open")],
            ["Yes", "Yes", "No", "Cancel"],
        )

    def test_a_secret_in_the_question_is_not_read_out(self):
        self.assertTrue(cloud.withheld("The password is zebra"))

        def tells(screen, hwnd):
            screen.rows[hwnd] = [item("The password is zebra", TEXT, (300, 300, 300, 20)), *self.ASKS[1:]]

        with Pretend(NOTE1, OTHER, dialog=tells):
            result = run("Close Notepad")
            self.assertNotIn("zebra", result["summary"])
            self.assertEqual(result["status"], "asked")

    def test_an_app_that_hangs_is_left_alone(self):
        for text in ("Close Notepad", "Maximize Notepad", "Switch to Notepad"):
            with self.subTest(text=text), Pretend(OTHER, NOTE1, hung=(3,)) as screen:
                result = run(text)
                self.assertNotEqual(result["status"], "done")
                self.assertIn("Notepad does not answer", result["summary"])
                self.assertEqual((screen.said, screen.log), ([], []))
        with Pretend(NOTE1, OTHER, hung=(3,)) as screen:
            self.assertEqual(
                (run("Minimize this window")["status"], screen.minimized),
                ("done", {3}),
                "it may still be moved out of the way",
            )


class Keys(unittest.TestCase):
    """A key that hangs, or an elbow on the keyboard, must not end every shortcut for good."""

    def press(self, up_after):
        """A key is down until Freefall lets go of it or `up_after` seconds have passed. -> what was pressed, how long it took, was it let go"""
        state, sent, clock = dict(down=True, freed=False), [], [0.0]

        def let_go():
            state.update(down=up_after < 0, freed=True)

        def sleep(seconds):
            clock[0] += seconds
            state["down"] = state["down"] and not 0 < up_after <= clock[0]

        with Pretend(EDGE1):
            wu.user32.GetAsyncKeyState = lambda key: 0x8000 if state["down"] and key == 0x11 else 0
            with (
                patch.object(wu, "release_modifiers", let_go),
                patch.object(WA, "combo", lambda *k: sent.append(k)),
                patch.object(WA, "time", SimpleNamespace(monotonic=lambda: clock[0], sleep=sleep)),
            ):
                WA.Runner(lambda *a, **k: None, lambda: self.touched and clock[0] > 0.5)._keys_to(EDGE1, 1, 2)
        return sent, clock[0], state["freed"]

    touched = False

    def test_a_stuck_key_is_let_go_after_two_seconds(self):
        sent, took, freed = self.press(99)
        self.assertEqual((sent, freed), ([(1, 2)], True))
        self.assertTrue(1.9 <= took <= 2.5, took)

    def test_a_key_that_comes_up_by_itself_is_waited_for(self):
        sent, took, freed = self.press(0.5)
        self.assertEqual((sent, freed), ([(1, 2)], False))
        self.assertLess(took, 1)

    def test_a_real_key_press_ends_it(self):
        """The hook of the task process reports it as a stop."""
        with patch.object(Keys, "touched", True), self.assertRaises(WA.Stop):
            self.press(99)

    def test_a_key_that_stays_down(self):
        with self.assertRaisesRegex(RuntimeError, "key"):
            self.press(-1)


class TakingOver(unittest.TestCase):
    """The person's hand on the keyboard ends a task. A key that does not exist, sent by some other program, is nobody's hand."""

    def test_only_an_empty_key_of_a_program_is_left_out(self):
        from freefall.act import interrupt_win as hook

        wu.ignore_empty_keys()
        wu.ignore_empty_keys()  # each task asks for it
        DOWN, INJECTED = 0x100, 0x10
        for name, code, flags, counts in (
            ("the empty key of a program", 0xB9, INJECTED, False),
            ("another one", 0xE8, INJECTED, False),
            ("the same from a real keyboard", 0xB9, 0, True),
            ("a letter", 0x41, 0, True),
            ("a letter from an aid, such as a screen keyboard", 0x41, INJECTED, True),
            ("Esc", 0x1B, 0, True),
            ("Esc from an aid", 0x1B, INJECTED, True),
            ("the key of a brand", 0xFF, 0, True),
            ("a game controller", 0xC3, INJECTED, True),
        ):
            got = hook.key_event(DOWN, hook.KBDLLHOOKSTRUCT(code, 0, flags, 0, 0))
            self.assertEqual(got, ("key_down", code, False) if counts else None, name)

    def test_both_kinds_of_task_ask_for_it(self):
        text = (Path(__file__).resolve().parents[2] / "ffdrive" / "host.py").read_text("utf-8")
        self.assertEqual(text.count("import UserInputMonitor"), text.count("wu.ignore_empty_keys()"))


class Pages(unittest.TestCase):
    """The way back to the internet must not need the internet."""

    def test_the_page_opens_without_a_model(self):
        for text, page in (
            ("Turn on the Wi-Fi", "network-wifi"),
            ("turn the wifi on", "network-wifi"),
            ("Wi-Fi settings", "network-wifi"),
            ("open the WiFi settings", "network-wifi"),
            ("connect to the wifi", "network-wifi"),
            ("Bluetooth settings", "bluetooth"),
            ("enable Bluetooth", "bluetooth"),
            ("sound settings", "sound"),
            ("Can you open the sound settings, please?", "sound"),
            ("open settings for Bluetooth", "bluetooth"),
            ("network settings", "network"),
            ("turn off airplane mode", "network-airplanemode"),
            ("display settings", "display"),
        ):
            with self.subTest(text=text), Pretend(NOTE1) as screen:
                result = run(text)
                self.assertEqual((result["status"], screen.opened), ("done", ["ms-settings:" + page]))
                self.assertIn("“show numbers”", result["summary"])

    def test_what_to_say_next(self):
        with Pretend(NOTE1):
            self.assertIn("“click Wi-Fi”", run("Turn on the Wi-Fi")["summary"])

    def test_it_says_so_when_no_page_came_up(self):
        with Pretend(NOTE1), patch.object(wu, "shell_open", lambda *a: False):
            self.assertNotEqual(run("Wi-Fi settings")["status"], "done")

    def test_other_settings_are_none_of_these(self):
        for text in (
            "open settings",
            "open the settings of Chrome",
            "YouTube settings",
            "how do I turn on the Wi-Fi",
            "search for wifi settings",
            "turn off the Wi-Fi",
            "turn on the sound",
        ):
            with self.subTest(text=text):
                self.assertFalse([o for o in WA.parse(text) or [] if o.kind == "settings"])


class SameNames(unittest.TestCase):
    def click(self, rows, name, moved=0.5, told=None, **more):
        clicked = []

        def click(emit, stopped, *, point, **_):
            clicked.append(point)
            return dict(ok=True)

        from ffdrive import ground

        after = [*rows, item(name, 50020, (10, 5, 100, 20))]
        with (
            Pretend(EDGE1, rows={1: rows}) as screen,
            patch.object(wu, "monitor_rect_for", lambda h: PAGE),
            patch.object(names, "_picture", lambda r: None),
            patch.object(names, "_moved", lambda *a: moved),
            patch.object(ground, "grounded_click", click),
        ):

            def emit(ev, **k):
                if told is None:
                    screen.rows.update({1: after})
                else:
                    told.append((ev, k))

            result = names.click(name, emit, lambda: False, wait=0, **more)
        return result, clicked

    def test_two_people_with_the_same_first_name(self):
        """“Open the chat with Asha” opened Asha Rao, although Asha Rao Work was there too."""
        rows = [
            item(name, 50029, (10, y, 300, 50))
            for name, y in (("Asha Rao see you", 100), ("Asha Rao Work the slides", 160), ("Ravi", 220))
        ]
        result, clicked = self.click(rows, "Asha")
        self.assertEqual((result["status"], len(result.get("rows", ())), clicked), ("many", 2, []))
        self.assertIn("Several names begin with “Asha”", result["summary"])
        self.assertEqual(self.click(rows, "Ravi")[0]["status"], "done")
        links = [
            item(name, 50005, (10, y, 300, 20))
            for name, y in (("Wikipedia, the free encyclopedia", 100), ("Wikipedia German", 160))
        ]
        self.assertNotEqual(self.click(links, "Wikipedia")[0]["status"], "many", "the first of a list of results")

    def test_names_that_go_on_after_a_sign(self):
        def rows(*names):
            return [item(name, 50029, (10, 100 + 60 * n, 300, 50)) for n, name in enumerate(names)]

        for said, there in (
            ("Asha", ("Asha (Work)", "Asha (Home)")),
            ("Invoice", ("Invoice 2025.pdf", "Invoice 2026.pdf")),
            ("Asher", ("Asha Rao", "Asha Rao Work")),
        ):
            self.assertEqual(self.click(rows(*there), said)[0]["status"], "many", said)
        self.assertEqual(self.click(rows("Asha 9:05 PM see you", "Asha (Work)"), "Asha")[0]["status"], "done")
        self.assertEqual(self.click(rows("Standup 10:30", "Standup 14:00"), "Standup")[0]["status"], "many")
        self.assertEqual(self.click(rows("Asha Rao", "Tom Rao"), "Rao")[0]["status"], "many")
        texts = [
            item(name, TEXT, (20, 105 + 60 * n, 200, 20)) for n, name in enumerate(("Kaveen Anna", "Kaveen Kumar"))
        ]
        self.assertEqual(self.click(rows("Kaveen Anna", "Kaveen Kumar") + texts, "Kavin")[0]["status"], "many")

    def test_a_question_that_comes_up(self):
        from ffdrive.names import question

        cancel = item("Cancel", BUTTON, (10, 10, 60, 20))
        ask = item("Discard changes?", TEXT, (300, 300, 200, 20))
        self.assertIn(
            "Discard changes?",
            question(
                [cancel],
                [cancel, ask, item("Discard", BUTTON, (300, 340, 60, 20)), item("Cancel", BUTTON, (380, 340, 60, 20))],
            ),
        )
        self.assertIn(
            "Save changes?",
            question(
                [],
                [
                    item("Save changes? They will be lost.", TEXT, (300, 300, 200, 20)),
                    item("Save", LINK, (300, 340, 60, 20)),
                    item("Leave", LINK, (380, 340, 60, 20)),
                ],
            ),
        )
        self.assertEqual(
            "",
            question(
                [],
                [
                    item("Are you coming tonight?", TEXT, (300, 300, 200, 20)),
                    item("Voice call", BUTTON, (300, 10, 60, 20)),
                    item("Video call", BUTTON, (380, 10, 60, 20)),
                ],
            ),
        )

    def test_marina_is_not_mary_ann(self):
        for said, there in (("Marina", "Mary Ann Smith"), ("Martin", "Marie Tan"), ("Daniela", "Dan Ali")):
            self.assertEqual(self.click([item(there, 50029, (10, 100, 300, 50))], said), (None, []), said)

    def test_the_picture_of_a_silent_app_is_waited_out(self):
        """Windows puts a “Ghost” window in its place. Right after the app is back that one is still in front, and nothing on it changes."""
        silent, ghost = [True] * 2, ["Ghost"] * 3
        with (
            patch.object(wu, "answers", lambda hwnd, ms=300: not (silent and silent.pop())),
            patch.object(wu, "_class", lambda hwnd: ghost.pop() if ghost else "Qt"),
            patch.object(wu.time, "sleep", lambda s: None),
        ):
            self.assertTrue(wu.wait_for_app(1, lambda: False, lambda: None))
            self.assertEqual(ghost, [])
            ghost[:] = ["Ghost"]
            self.assertTrue(wu.wait_for_app(1, lambda: False, lambda: None))
            self.assertEqual(ghost, ["Ghost"], "one that was never silent is not waited for")

    def test_an_app_that_does_not_answer_is_waited_for(self):
        """While it saves something big, nothing on the screen changes. That is no reason to say that nothing happened, and none to click again."""
        rows, told = [item("Save", BUTTON, (600, 100, 80, 30))], []
        silent = [True] * 6

        def answers(hwnd, ms=300):
            if silent:
                silent.pop()
                return False
            rows.append(item("Save", 50020, (10, 5, 100, 20)))
            return True

        with patch.object(wu, "answers", answers):
            result, clicked = self.click(rows, "Save", moved=0, told=told)
        self.assertEqual((result["status"], len(clicked)), ("done", 1), result)
        self.assertEqual(
            [k["now"] for ev, k in told if ev == "progress"], ["Waiting for Microsoft Edge, it does not answer"]
        )

    def test_an_app_that_never_answers_again(self):
        with patch.object(wu, "answers", lambda hwnd, ms=300: False), patch.object(wu, "HANGS", 0.5):
            result, clicked = self.click([item("Save", BUTTON, (600, 100, 80, 30))], "Save", told=[])
        self.assertEqual((result["status"], len(clicked)), ("unverified", 1))
        self.assertIn("does not answer", result["summary"])
        self.assertNotIn("nothing on the screen changed", result["summary"])

    def test_two_equal_names_are_a_question(self):
        rows = [item("Reply", BUTTON, (600, y, 80, 30)) for y in (100, 300, 500)]
        result, clicked = self.click(rows, "Reply")
        self.assertEqual((result["status"], clicked), ("many", []))
        self.assertEqual([r["rect"] for r in result["rows"]], [r["rect"] for r in rows])
        self.assertTrue(all({"title", "kind", "rect", "hwnd"} <= set(r) for r in result["rows"]))
        self.assertRegex(result["summary"], r"“Reply” 3 times.*\?$")

    def test_one_thing_with_two_parts_is_clicked(self):
        """A button and the word in it, or a chat's row and the name in the row, are one thing."""
        for rows in (
            [item("Reply", BUTTON, (600, 100, 80, 30)), item("Reply", TEXT, (610, 105, 50, 20))],
            [item("Mars", LINK, (100, 100, 200, 100)), item("Mars", LINK, (120, 120, 60, 20))],
            [item("Reply", BUTTON, (600, 100, 80, 30)), item("Reply", TEXT, (100, 600, 50, 20))],
            [item("Reply", BUTTON, (600, 100, 80, 30)), item("Reply", BUTTON, (600, 300, 80, 30), enabled=False)],
            [item("Reply", BUTTON, (600, 100, 80, 30)), item("Reply to all", BUTTON, (600, 300, 80, 30))],
        ):
            result, clicked = self.click(rows, rows[0]["title"])
            self.assertEqual((result["status"], len(clicked)), ("done", 1), rows)

    def test_doors_are_not_opened_by_name_alone(self):
        """These keep their own question: they let something in, cost money or lose work."""
        for name in (
            "Allow",
            "Install",
            "Run anyway",
            "Subscribe",
            "Sign out",
            "Don't save",
            "Send",
            "Delete",
            "Accept",
        ):
            with self.subTest(name):
                self.assertEqual(self.click([item(name, BUTTON, (600, 100, 80, 30))], name), (None, []))


class Access(unittest.TestCase):
    GONE = "My access to the planner is gone. Somebody has to set it up again on this PC. Opening, scrolling and typing still work."

    def setUp(self):
        foundry.forget()
        self.addCleanup(foundry.forget)

    def error(self, call):
        with self.assertRaises(cloud.CloudError) as caught:
            call()
        self.assertNotRegex(str(caught.exception), r"(?i)\.env|AZURE|tenant|hush")
        return caught.exception

    def signing_in(self, answer):
        """The sign-in, answered by `answer`: bytes or an error."""

        class Opener:
            def open(self, request, timeout):
                if isinstance(answer, Exception):
                    raise answer
                return io.BytesIO(answer)

        values = dict(
            tenant="t",
            client="c",
            secret="hush",
            base="https://unit-test.openai.azure.com/openai/v1",
            model="m",
            endpoint="",
        )
        with (
            patch.object(foundry, "config", return_value=values),
            patch.object(foundry, "build_opener", lambda *a: Opener()),
        ):
            return foundry.token("x")

    def test_a_broken_setup_is_told_in_plain_words(self):
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "a.env"
            for text in (
                None,
                "AZURE_CLIENT_ID=a\n",
                "AZURE_TENANT_ID=x\nAZURE_CLIENT_ID=a\nAZURE_CLIENT_SECRET=hush\nAZURE_OPENAI_ENDPOINT=e\nAZURE_OPENAI_DEPLOYMENT_LUNA=l\n",
            ):
                if text:
                    file.write_text(text, "utf-8")
                error = self.error(lambda: foundry.config(file))
                self.assertEqual((str(error), error.code), (self.GONE, "no_key"))
                self.assertRegex(error.detail, r"\.env|AZURE", "whoever sets it up needs the exact reason")
                self.assertNotIn("hush", error.detail)

    def test_a_refused_sign_in_and_no_internet_are_not_the_same(self):
        refused = self.error(lambda: self.signing_in(HTTPError("u", 401, "no", {}, io.BytesIO(b"{}"))))
        self.assertEqual((str(refused), refused.code), (self.GONE, "no_key"))
        for problem in (URLError("down"), TimeoutError(), ConnectionResetError()):
            away = self.error(lambda: self.signing_in(problem))
            self.assertEqual(away.code, "network")
            self.assertNotIn("gone", str(away))

    def test_a_busy_sign_in_and_a_strange_answer_pass_by(self):
        """Nothing has to be set up again for these. The plan asks once more, or says that the network wants something."""
        for status in (429, 500, 503):
            self.assertEqual(
                self.error(lambda: self.signing_in(HTTPError("u", status, "busy", {}, None))).code, "overloaded"
            )
        for answer in (
            b"<html>Please sign in to the hotel Wi-Fi</html>",
            b"[]",
            HTTPError("u", 302, "elsewhere", {}, None),
        ):
            self.assertEqual(self.error(lambda: self.signing_in(answer)).code, "bad_json")

    def test_the_model_refusing_the_key(self):
        for status in (401, 403):
            error = cloud.refusal(status)
            self.assertEqual((str(error), error.http), (self.GONE, status))
        self.assertNotEqual(cloud.refusal(400).code, cloud.refusal(401).code)


if __name__ == "__main__":
    unittest.main()
