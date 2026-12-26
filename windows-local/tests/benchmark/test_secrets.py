"""What somebody says when Freefall has asked for a password or a code stays on this PC: neither the AI nor the log gets it. All of these are made up.

  python -B tests/benchmark/test_secrets.py
"""
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ffdesk import runtime  # noqa: F401
from ffdesk import journal, private
from ffdrive import spelling, spoken

ASK = "Please say the password again for the Example account."


class Answer(unittest.TestCase):
    def test_a_password_however_it_is_said(self):
        for said, want in (("Tiger 77", "Tiger77"), ("T, at the rate, I, G, E, R, 7, 7", "t@iger77"), ("capital T at the rate i g e r seven seven exclamation mark", "T@iger77!"), ("K X dash 4 4 at the rate B T underscore 9 2 1 8", "kx-44@bt_9218"),
                           ("it is blue bird 42", "bluebird42"), ("type Tiger77", "Tiger77"), ("Tiger77 log me in", "Tiger77"), ("the password is Tiger 77", "Tiger77"), ("T@IGER77", "t@iger77"), ("No, it's Tiger 78", "Tiger78"), ("use harbour lights 5", "harbourlights5")):
            found = spoken.answer(said, "password", ASK)
            self.assertTrue(found and found[0].plain, said)
            self.assertEqual((found[0].what, found[0].text), ("password", want), said)

    def test_what_is_clearly_something_else(self):
        for said in ("Sign in with Google", "Google login", "use my Google account", "I don't know it", "I forgot my password", "why do you need that", "open my mail", "cancel that", "go back", "No retry the password.", "wait a moment", "yes", "click on forgot password",
                     "can you use the saved one", "First account", "show me the page", "Google-ல sign in பண்ணு", "இது வேண்டாம்", "password மறந்துட்டேன்", "मुझे नहीं पता", "என்ன password?"):
            self.assertIsNone(spoken.answer(said, "password", ASK), said)

    def test_what_could_not_be_understood_goes_nowhere(self):
        """In the letters of another language nothing can be typed. It is asked for again here, and not given to the AI."""
        for said, asked in (("டி அட் தி ரேட் ஐ", "password"), ("four eight blue nine", "code"), ("482 something 13", "code")):
            found = spoken.answer(said, asked, "Please say the code.")
            self.assertTrue(found, said)
            self.assertEqual(found[0].text, "", said)

    def test_a_code(self):
        self.assertEqual(spoken.answer("four eight two, nine one three", "code", "Please say the code.")[0].text, "482913")
        self.assertIsNone(spoken.answer("I did not get one", "code", "Please say the code."))

    def test_both_in_one_question(self):
        ask = "Please say your Example email address and password."
        self.assertEqual(spoken.wants(ask), "password")
        found = spoken.answer("omar at example dot com, Tiger 77", "password", ask)
        self.assertEqual([(one.what, one.text) for one in found], [("user", "omar@example.com"), ("password", "Tiger77")])
        self.assertEqual([(one.what, one.text) for one in spoken.answer("omar at example dot com", "password", ask)], [("user", "omar@example.com")])
        self.assertEqual(spoken.wants("Please say your email address."), "", "that is no secret")

    def test_at_the_rate(self):
        self.assertEqual(spelling.characters("a at the rate b"), ("a@b", []))


class Desk(unittest.TestCase):
    """The way of the words through the window class."""

    def say(self, text, question=ASK):
        wrote, told, asked = [], [], []
        plan = NS(asked="", heard=(0.0, ""), tell=told.append, understand=lambda text: asked.append(text), seeing=lambda: False)
        d = NS(plan=plan, pending_q=("task", question, 0.0) if question else None, mode=lambda: "drive", question=lambda *a, **k: asked.append(a[0]))
        one = private.Private.__new__(private.Private)
        one.__dict__.update(d=d, begun=("", 0.0), piece=None, fresh=0.0, wrote=0, queue=[], for_task=False)
        one.write = lambda found, **_: wrote.append((found.what, found.text))
        return one.spoken(text), wrote, told, asked

    def test_nothing_of_it_reaches_the_ai(self):
        """26 December 2026: longer than eight words, so it went on as a request, was typed by the AI and stood in the log."""
        for said, want in (("T, at the rate, I, G, E, R, 7, 7, B, C", "t@iger77bc"), ("now capital T at the rate i g e r seven seven", "T@iger77"), ("and then Tiger 77 please", "Tiger77"), ("make it Tiger 77", "Tiger77")):
            taken, wrote, told, asked = self.say(said)
            self.assertEqual((taken, wrote, asked), (True, [("password", want)], []), said)

    def test_what_nobody_can_type_is_asked_for_again_here(self):
        taken, wrote, told, asked = self.say("டி அட் தி ரேட் ஐ")
        self.assertEqual((taken, wrote, asked), (True, [], []))
        self.assertIn("password", told[0])

    def test_other_wishes_still_get_through(self):
        for said in ("Sign in with Google", "I forgot my password", "No retry the password."):
            self.assertFalse(self.say(said)[0], said)
        self.assertFalse(self.say("Open Notepad and write hello", question="")[0])


class Log(unittest.TestCase):
    def setUp(self):
        self.place = tempfile.TemporaryDirectory()
        self.addCleanup(self.place.cleanup)
        self.folder = Path(self.place.name)
        self.log = journal.Journal(NS(s=dict(cloud_provider="groq", cloud_models={}, speech="en")), self.folder, live=True)

    def text(self): return "".join(file.read_text("utf-8") for file in self.folder.glob("*.log"))

    def test_what_the_ai_types_after_such_a_question_is_hidden(self):
        self.log.event(dict(ev="result", status="asked", summary=ASK))
        self.log.answered(dict(use="see", text="In front: Edge"), ("type: harbourlights\ntype Password #3: harbourlights\nclick Confirm #4", {}), None, 1.0)
        self.log.event(dict(ev="progress", story=['type "harbourlights" where the cursor was', 'click "Confirm": it was about to be done']))
        self.assertNotIn("harbourlights", self.text())
        self.assertIn("click Confirm #4", self.text(), "all else stays, or nobody finds a mistake")
        self.assertIn('click "Confirm"', self.text())

    def test_what_looks_like_one_is_always_hidden(self):
        self.log.answered(dict(use="see", text="In front: Edge"), ("type: T@IGER\ntype Search #2: blue shoes", {}), None, 1.0)
        self.log.event(dict(ev="progress", story=['type "T@IGER77" where the cursor was']))
        self.assertNotIn("T@IGER", self.text())
        self.assertIn("blue shoes", self.text())

    def test_after_a_while_typing_is_noted_again(self):
        self.log.event(dict(ev="result", status="asked", summary=ASK))
        self.log.hush = time.monotonic() - 1
        self.log.answered(dict(use="see", text="In front: Edge"), ("type: blue shoes", {}), None, 1.0)
        self.assertIn("blue shoes", self.text())


if __name__ == "__main__":
    unittest.main()
