"""Another name for Freefall: “Hey Ada”. How it is heard, what is no call, and that everything else goes on working with it.

python -B tests/benchmark/test_called.py
"""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ffdesk import runtime, setup  # noqa: F401
from ffdesk import own
from ffdrive import called, local_ear, mind


class Case(unittest.TestCase):
    def setUp(self):
        self.addCleanup(called.use, "")

    def calls(self, name, *some):
        called.use(name)
        self.assertEqual(called.name, name)
        for said, rest in some:
            self.assertEqual(called.call(said), rest, f"{name}: {said}")


class Heard(Case):
    def test_as_both_ears_write_them(self):
        """These are what the two speech models made of the names, read out by two voices."""
        self.calls(
            "Ada",
            ("Hey Ada open notepad", "open notepad"),
            ("Hey, Eida!", ""),
            ("Hey Ada, open Notepad.", "open Notepad."),
            ("Ada", ""),
        )
        self.calls(
            "Skyle",
            ("Hey Skye", ""),
            ("Hey Skyle.", ""),
            ("Hey Skyler, open YouTube", "open YouTube"),
            ("Hey Kyle", ""),
        )
        self.calls("Nova", ("Hanova", ""), ("Hey Nova open notepad.", "open notepad."))
        self.calls("Maya", ("Himayath", ""), ("Hey Maya", ""))
        self.calls("Zara", ("Hey Zora", ""), ("Hey Zorah, Open Notepad.", "Open Notepad."))
        self.calls("Luna", ("Okay Luna, stop", "stop"), ("Luna stop", "stop"))

    def test_in_the_letters_of_another_language(self):
        self.assertEqual(
            [called.letters(word) for word in ("லூனா", "लूना", "നോവ", "அடா", "José")],
            ["luna", "luna", "nova", "ata", "jose"],
            "Tamil writes d and t with one letter",
        )
        self.calls("Luna", ("லூனா", ""), ("ஹே லூனா mail open பண்ணு", "mail open பண்ணு"), ("हे लूना खोलो", "खोलो"))
        self.calls("அம்மு", ("ஹே அம்மு", ""), ("Hey Ammu, open mail", "open mail"))

    def test_what_is_no_call(self):
        self.calls(
            "Luna",
            ("Luna called me yesterday", None),
            ("I saw Luna", None),
            ("Hey you", None),
            ("Hello everybody", None),
            ("open Luna's chat", None),
            ("", None),
        )
        self.calls("Ada", ("Ada is my friend", None), ("அடா என்ன பண்ற", None), ("Add a note", None), ("Hey dad", None))
        self.calls("Leo", ("Leo movie songs", None), ("Hey let me see", None))
        self.calls("Nova", ("Have a look", None), ("How are you", None), ("Hey no", None))

    def test_its_own_name_always_works(self):
        for name in ("", "Ada"):
            self.calls(name, ("Hey Freefall, open mail", "open mail"), ("Free fall stop", "stop"), ("Freefall", ""))
        self.calls("", ("Hey Ada", None))

    def test_the_rest_of_the_program_knows_only_freefall(self):
        called.use("Ada")
        self.assertEqual(called.plain("Hey Ada, open Notepad"), "Freefall, open Notepad")
        self.assertEqual(called.plain("Hey Ada"), "Freefall")
        for same in ("Open Notepad", "Freefall, open Notepad", "Hey Freefall open mail", "Tell Ada that I am late"):
            self.assertEqual(called.plain(same), same)
        self.assertEqual(mind.bare(called.plain("Ada, stop!")), "stop")
        self.assertEqual(own.called(called.plain("Hey Ada, open Notepad")), "open Notepad")
        self.assertEqual(own.exact("Close Ada"), "close freefall")
        called.use("")
        self.assertEqual(called.plain("Hey Ada, open Notepad"), "Hey Ada, open Notepad")
        self.assertEqual(own.exact("Close Ada"), "close ada")

    def test_from_the_other_end_of_the_room(self):
        ear = local_ear.Ear(None, None)
        ear.usual.extend((local_ear.time.monotonic(), 4000.0) for _ in range(5))

        def faint(text):
            return ear.faint(NS(text=text, level=150.0))

        self.assertTrue(faint("open the mail"))
        self.assertFalse(faint("Freefall, open the mail"))
        self.assertTrue(faint("Hey Ada, open the mail"))
        called.use("Ada")
        self.assertFalse(faint("Hey Ada, open the mail"))


class Chosen(Case):
    def test_what_can_be_a_name(self):
        for good in (*called.EASY, "Chitti", "Miss Luna", "அம்மு", "Zoë", "Freefall", ""):
            self.assertEqual(called.problem(good), "", good)
        for bad in ("Okay", "Stop", "Yes", "Al", "R2D2", "My very best friend", "Open", "Hey", "a@b"):
            self.assertTrue(called.problem(bad), bad)
        called.use("Stop")
        self.assertEqual(called.now(), "Freefall", "a file of settings may hold anything")

    def test_said_aloud(self):
        for said, want in (
            ("I want to call you Nova", "Nova"),
            ("Can I call you Ada?", "Ada"),
            ("your name is luna from now on", "Luna"),
            ("Change your name to Skyle", "Skyle"),
            ("I will call you Max", "Max"),
            ("Okay from now on I will call you miss luna", "Miss Luna"),
            ("your name is Freefall again", ""),
            ("Can I call you by your old name", ""),
            ("I'll call you later", None),
            ("what is your name", None),
            ("call me boss", None),
            ("call Asha", None),
            ("I call you back", None),
            ("your name is what", None),
        ):
            self.assertEqual(called.wish(said), want, said)

    def test_the_setting_changes(self):
        told, changed = [], {}
        d = NS(
            s={},
            preview=None,
            own=NS(question=None),
            pending_q=None,
            plan=NS(asked=""),
            save=lambda: None,
            listener=NS(far=lambda: "", paid=False),
        )
        one = setup.Setup.__new__(setup.Setup)
        one.d, one.old, one.tell = d, None, lambda text, *_: told.append(text)
        from ffdesk import settings

        with patch.object(settings, "update", lambda d, key, value: changed.__setitem__(key, value)):
            for said, key, value in (
                ("I want to call you Nova", "called", "Nova"),
                ("talk to me like a friend", "tone", "friendly"),
                ("Your name is Freefall again", "called", ""),
                ("talk normally again", "tone", ""),
            ):
                self.assertTrue(one.hear(said), said)
                self.assertEqual(changed[key], value, said)
            changed.clear()
            self.assertTrue(one.hear("I want to call you okay"))
        self.assertEqual(changed, {})
        self.assertIn("Hey Nova", told[0])
        self.assertIn("everyday word", told[-1])

    def test_the_model_knows_it(self):
        self.assertEqual(called.told(), "")
        called.use("Ada")
        self.assertIn("The user calls you Ada", called.told())


if __name__ == "__main__":
    unittest.main()
