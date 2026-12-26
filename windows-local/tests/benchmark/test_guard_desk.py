"""The guard as the user hears it: secrets, closed windows, "shut down the computer", an app that asks before it closes.

The window class, the plan and the listener are real. Microphone, task process and model are stand-ins.

  python -B tests/benchmark/test_guard_desk.py
"""

import time
import unittest
from unittest.mock import patch

import test_listening as base
from ffdrive import winutil

d, p, v, pump = base.d, base.p, base.v, base.pump


class Guard(base.Case):
    def setUp(self):
        super().setUp()
        p.heard = 0.0, ""

    def told(self, text, wait=0.6):
        """What is said after this phrase."""
        self.spoken.clear()
        self.hear(text)
        pump(wait, lambda: self.spoken and not p.thinking or self.runs)
        pump(0.03)
        return " ".join(self.spoken)

    def stays(self, text):
        """It is written on this PC, and no model hears of it."""
        d.private.piece = None
        self.told(text)
        self.assertEqual((self.runs, self.asked), ([("secret", "")], []))

    def test_a_password_reaches_nobody(self):
        self.stays("My password is zebra.")

    def test_letters_reach_nobody(self):
        self.stays("Kilo, X-ray, Bravo, Tango.")

    def test_a_card_reaches_nobody(self):
        self.stays("4111 1111 1111 1111")

    def test_a_code_reaches_nobody(self):
        self.stays("The code is 4821.")

    def test_a_pause_does_not_let_it_slip_out(self):
        for text in ("My password is", "Zebra."):
            self.told(text)
        self.assertEqual((self.runs, [a for a in self.asked if "ebra" in a]), ([("secret", "")], []))

    def test_after_half_a_minute_a_word_is_a_word(self):
        self.told("My password is")
        d.private.begun = d.private.begun[0], time.monotonic() - 31
        self.replies = ["say Hello."]
        self.told("Zebra.")
        self.assertEqual(len(self.asked), 1)

    def test_ordinary_requests_are_worked_on(self):
        for text in ("Open my bank.", "How do I reset my password?", "Call 98765 43210."):
            with self.subTest(text):
                self.asked.clear()
                self.replies = ["say Fine."]
                self.assertEqual(self.told(text), "Fine.")
                self.assertEqual(len(self.asked), 1)

    def test_an_administrators_window_can_be_left_and_nothing_else(self):
        with patch.object(winutil, "protected_reason", return_value="runs as administrator"):
            for text in ("Type hello there.", "Scroll down.", "Press Enter."):
                with self.subTest(text):
                    self.assertIn("This window runs as administrator. My clicks don't arrive there.", self.told(text))
                    self.assertEqual(self.runs, [])
                    p.halt()
            for text in ("Switch to Notepad.", "Show the desktop.", "Minimize this window."):
                with self.subTest(text):
                    self.told(text)
                    self.assertEqual(len(self.runs), 1)
                    self.done()
                    self.runs.clear()

    def test_on_a_sign_in_page_windows_still_scrolls_and_goes_back(self):
        page = winutil.Window(42, "Sign in - Example", "fixture", 218, "msedge.exe", (0, 0, 900, 600))
        with patch.object(winutil, "foreground", return_value=page), patch.object(winutil, "info", return_value=page):
            for text in ("Scroll down.", "Go back.", "Close this tab."):
                with self.subTest(text):
                    self.told(text)
                    self.assertEqual(len(self.runs), 1)
                    self.done()
                    self.runs.clear()
            self.replies = ["do Read this page"]
            self.told("Tell me what is written on this page here.")
            self.assertEqual(self.runs, ["Read this page"])

    def test_shutting_down_needs_a_yes(self):
        said = self.told("Shut down the computer.")
        self.assertRegex(said, r"can't hear you.* Shall I\?")
        self.assertEqual((self.runs, self.asked), ([], []))
        self.replies = ["do Shut down the computer"]
        self.told("Yes.")
        self.assertEqual(self.runs, ["Shut down the computer"])

    def test_a_no_leaves_the_computer_on(self):
        for text in ("Restart the computer.", "Turn off the Wi-Fi."):
            self.assertIn("Shall I?", self.told(text))
            self.assertEqual(self.told("No."), "Okay, I won't.")
        self.assertEqual((self.runs, self.asked), ([], []))

    def test_the_question_of_an_app_gets_its_answer(self):
        question = "Notepad asks: Do you want to save changes to a.txt? Say “Save”, “Don't save” or “leave it open”."
        for answer in ("Save it.", "Don't save.", "Leave it open."):
            with self.subTest(answer):
                self.told("Close Notepad.")
                self.done("asked", question)
                self.assertEqual(self.spoken[-1], question)
                self.told(answer)
                self.assertEqual(self.runs[1:], [f"Close Notepad.\nYou asked: {question}\nThe user answered: {answer}"])
                self.done()
                self.runs.clear()
        self.assertEqual(self.asked, [])

    def test_several_things_with_one_name_get_numbers(self):
        rows = [dict(title="Reply", kind=50000, rect=(100, 100 * n, 80, 20), hwnd=42) for n in (1, 2, 3)]
        with patch.object(d.reach, "draw"), patch.object(d.reach, "watch"):
            self.replies = ["do Click Reply under his comment\napp Paint"]
            self.told("Answer the comment over there and after that go to Paint.")
            self.assertEqual(len(self.runs), 1)
            self.done("many", "I see “Reply” 3 times. Which one do you mean?", rows=rows)
            self.assertEqual(
                self.spoken[-1],
                "I see “Reply” 3 times. Which one do you mean? Say its number. After that, say “continue”.",
            )
            self.assertEqual([row["y"] for row in d.reach.found], [110, 210, 310])
            self.assertEqual(len(self.runs), 1, "nothing goes on before one was chosen")
            self.told("Continue.")
            self.assertEqual(len(self.runs), 2)


if __name__ == "__main__":
    unittest.main()
