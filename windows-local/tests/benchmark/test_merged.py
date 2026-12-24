"""All listeners together: sign-in, dictation, numbers, settings and memory in one Freefall, while a task runs, waits or asks.

The window class and every listener are real. The desktop, the page, the task process and the model are stand-ins.

  python -B tests/benchmark/test_merged.py
"""
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import test_reach as R
from ffdesk import caption, common, continuous, pages, private, runtime, setup, signin
from ffdrive import media, memory, steps, vault

d, p, v, pump = R.d, R.p, R.v, R.pump
PRIVATE, SECRET = d.private, "zebra-Marker"
SIGN_IN = "This page wants you to sign in. Say “log me in”, or do it and say “continue”."


class Case(R.Case):
    def setUp(self):
        super().setUp()
        d.private = PRIVATE
        self.folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)       # a thread or the virus scanner may still look at a file in it
        here = Path(self.folder.name)
        self.page = dict(place="https://example.com", why="", passwords=1, user=True, code=False, filled=False, buttons=["Sign in"])
        self.more_fakes = [patch.object(*a, **k) for a, k in (
            ((memory, "FILE", here / "memory.json"), {}), ((memory, "WORDS", here / "words.txt"), {}), ((vault, "PATH", here / "logins.bin"), {}), ((private, "DOCUMENTS", here), {}),
            ((vault, "look"), dict(side_effect=lambda win: self.page)), ((steps, "volume"), dict(return_value="")), ((media, "control"), dict(return_value="")),
            ((common, "protect"), {}), ((caption, "protect"), {}), ((pages, "update"), dict(side_effect=lambda desk, key, value: desk.s.__setitem__(key, value))),
            ((signin, "start"), dict(return_value="off")), ((signin, "check"), dict(return_value=[])), ((continuous.Continuous, "again"), {}), ((d, "restart"), {}), ((d, "quit"), {}),
            ((setup, "SETTLE", 0), {}), ((common, "SETTLE", 0), {}), ((runtime.sp, "Popen"), dict(side_effect=OSError)), ((v.voice, "tune"), dict(create=True)), ((d, "open_settings"), {}), ((d, "open_history"), {}))]
        for one in self.more_fakes:
            one.start()
        self.kept, p.heard = dict(d.s), (0.0, "")
        d.s["quiet"] = False

    def tearDown(self):
        d.end_modes()
        d.setup.reset()
        d.s.update(self.kept)
        v.asleep = False
        for one in reversed(self.more_fakes):
            one.stop()
        self.folder.cleanup()
        super().tearDown()

    def go(self, *phrases):
        for text in phrases:
            self.hear(text)
            pump(.5, lambda: not p.thinking and not self.reach.looking)
            pump(.05)

    def login(self, **more):
        vault.save(vault.PATH, [vault.Login("https://example.com", user="asha", password=SECRET, **more)])

    def kinds(self):
        return [step[0] if isinstance(step, tuple) else "do" for step in self.runs]

    def signed_in(self):
        """The steps of a sign-in that works."""
        for seen in ("", "", "in"):
            self.done(seen=seen)


class SignIn(Case):
    def test_what_the_planner_answers_during_a_sign_in_waits(self):
        """It would click around on the page while the fields are being filled."""
        self.login()
        self.replies = ["do Order the milk"]
        self.hear("Order the milk on that page.")
        self.assertTrue(p.thinking)
        self.hear("Log me in.")
        pump(.6, lambda: not p.thinking)
        self.assertNotIn("do", self.kinds())
        self.assertTrue(p.hold)

    def late_answer(self, answer=None):
        """The model answers only after `self.gate` is set."""
        self.gate, real = [], p.model.ask

        def ask(*a, **k):
            end = time.monotonic() + 4
            while not self.gate and time.monotonic() < end:
                time.sleep(.02)
            if answer:
                raise answer
            return real(*a, **k)
        return patch.object(p.model, "ask", ask)

    def test_the_sign_in_does_not_wait_for_the_planner(self):
        for problem in (None, OSError("x")):
            self.login()
            self.runs.clear()
            self.replies = ["do Order the milk"]
            with self.late_answer(problem):
                self.hear("Order the milk on that page.")
                self.hear("Log me in.")
                pump(.6, lambda: "login" in self.kinds())
                self.assertEqual(self.kinds(), ["login"], problem)
                self.gate.append(1)
                pump(1, lambda: not p.thinking)
            d.private.end()
            self.go("Stop.")

    def test_a_question_from_before_the_sign_in_is_asked_again(self):
        self.login()
        self.replies = ["do Order the milk"]
        self.go("Order the milk on that page.")
        self.done("asked", "Which milk do you want?")
        self.go("Log me in.")
        self.signed_in()
        self.assertIn("Which milk do you want?", self.spoken[-1])
        self.assertNotIn("continue", self.spoken[-1])

    def test_no_question_of_the_task_while_a_secret_is_said(self):
        self.replies = ["do Order the milk"]
        self.go("Order the milk on that page.")
        self.done("asked", "Which milk do you want?")
        self.go("Save a login.")
        self.assertTrue(d.private.on)
        self.spoken.clear()
        p.spoke = time.monotonic() - 61
        p.alive()
        self.assertEqual(self.spoken, [])
        d.private.end()

    def test_what_did_you_hear_never_reads_a_secret(self):
        self.go("View mode.")
        self.go("My password is zebra tango nine.")
        self.go("What did you hear?")
        self.assertNotIn("zebra", " ".join(self.spoken))
        d.mode_btns["drive"].setChecked(True)
        d.mode_changed()

    def test_a_click_in_the_grid_that_cannot_be_looked_up_is_asked(self):
        for seen in (OSError("no answer"), []):
            self.controls[42] = seen
            self.runs.clear()
            self.go("Show grid.", "Five.", "Click.")
            self.assertEqual(self.kinds(), [], seen)
            self.assertTrue(d.own.question)
            self.go("Stop.")

    def test_another_request_ends_a_strong_question(self):
        """“Turn up the volume” was taken for a half answer to “Shut down the computer?”."""
        done = []
        d.question("Shut down the computer. Shall I? Then please name it: shut down", lambda yes: done.append(yes), act="deaf")
        self.go("Turn up the volume.")
        self.assertIsNone(d.own.question)
        self.assertNotIn(True, done)

    def test_skipping_is_told(self):
        self.replies = ["do Order the milk"]
        self.go("Order the milk on that page.")
        self.spoken.clear()
        self.go("Skip that.")
        self.assertIn("Skipped", " ".join(self.spoken + self.shown))

    def test_a_question_about_the_world_reaches_the_model(self):
        for text in ("What do you know about US politics?", "What do you know about my next meeting?", "What do you know about our solar system?"):
            self.asked.clear()
            self.replies = ["say A lot."]
            self.go(text)
            self.assertEqual(len(self.asked), 1, text)

    def test_log_me_in_works_while_the_task_waits_for_it(self):
        self.login()
        self.replies = ["do Order the milk"]
        self.go("Order the milk on that page.")
        self.done("asked", SIGN_IN)
        self.go("Log me in.")
        self.assertEqual(self.kinds(), ["do", "login"])
        self.signed_in()
        self.assertEqual(self.kinds(), ["do"] + ["login"] * 3)
        self.assertIn("continue", self.spoken[-1])
        self.go("Continue.")
        self.assertEqual(self.kinds()[4:], ["do"], "the task goes on where it was")

    def test_a_paused_task_does_not_work_on_a_half_filled_page(self):
        self.login()
        for wait in (["Wait."], []):
            self.runs.clear()
            self.replies = ["do Order the milk"]
            self.go("Order the milk on that page.", *wait, "Log me in.")
            pump(.1)
            self.signed_in()
            self.assertEqual(self.kinds(), ["do"] + ["login"] * 3, wait)
            self.go("Continue.")
            self.assertEqual(self.kinds()[4:], ["do"])
            self.go("Stop.")

    def test_a_number_works_while_a_task_waits_for_an_answer(self):
        self.buttons("Close", "Open")
        self.replies = ["do Order the milk"]
        self.go("Order the milk on that page.")
        self.done("asked", SIGN_IN)
        self.go("Show numbers.", "Two.")
        self.assertEqual(self.kinds(), ["do", "point"])
        self.done()
        self.go("Continue.")
        self.assertEqual(self.kinds(), ["do", "point", "do"])


    def test_whoever_takes_the_mouse_during_a_sign_in_is_heard_afterwards(self):
        self.login()
        self.page.update(code=True, passwords=0)
        self.buttons("Close", "Open")
        for phrases in (["I have a code.", "48 29 13."], ["Show numbers.", "Two."]):
            self.runs.clear()
            self.go(*phrases)
            d.taken = True
            self.done("stopped", "Stopped: you took over the mouse.")
            d.taken = False
            self.assertIn("took over", self.spoken[-1])
            self.go("Open Paint.")
            self.assertEqual(self.runs[1:], ["Open Paint."])
            self.go("Stop.")


class Stop(Case):
    def test_emergency_stop_works_everywhere(self):
        def asks():
            self.replies = ["do Send it"]
            self.go("Send that letter to Asha now.")
            self.confirm("Send this to Asha")
        for state in (lambda: self.go("Save a login."), lambda: self.go("Start dictation."), lambda: self.go("Go to sleep."), lambda: self.go("View mode."), asks, lambda: None):
            state()
            v.active = True
            with patch.object(d, "emergency_stop", wraps=d.emergency_stop) as stop:
                self.go("Emergency stop!")
            stop.assert_called_once()
            self.assertEqual((d.private.on, any(getattr(ear, "on", False) for ear in d.ears), d.confirmation), (False, False, None))
            v.asleep = False
            d.mode_btns["drive"].setChecked(True)
            d.mode_changed()


    def test_after_a_stopped_set_up_freefall_still_works(self):
        d.s["onboarded"] = True
        for end in ("Stop.", "No."):
            self.runs.clear()
            self.go("Set up hands-free.", end, "Open Notepad.")
            self.assertEqual(self.runs, ["Open Notepad."], end)
            self.go("Stop.")
        self.go("Set up hands-free.")
        self.replies = ["do Sort the list"]
        self.go("Sort the list over there by date.")
        self.assertEqual(self.kinds()[1:], ["do"], "something else was wanted")

    def test_a_first_start_keeps_every_word_to_itself_after_stop(self):
        d.s["onboarded"] = False
        d.setup.on = True
        d.setup.ask_to_send()
        self.go("Stop.", "Tidy up the list over there.")
        self.assertEqual((self.asked, self.runs), ([], []))


class Answers(Case):
    def test_no_answers_the_question_and_not_the_numbers(self):
        self.buttons("Close", "Open")
        self.replies = ["ask Shall I use the blue one?", "none"]
        self.go("Show numbers.", "Colour the sky on that page for me.", "No.")
        self.assertEqual(len(self.asked), 2)
        self.go("Stop.", "Show numbers.", "No.")
        self.assertEqual((len(self.asked), self.reach.boards), (2, []))

    def test_what_cannot_be_looked_up_in_time_is_not_just_clicked(self):
        with patch.object(R.reach, "PATIENCE", .02), patch.object(R.reach.Reach, "under", staticmethod(lambda spot: time.sleep(.2))):
            for answer, runs in (("No.", 0), ("Yes.", 1)):
                self.go("Show grid.", "Five.", "Click.")
                self.assertEqual(self.runs, [])
                self.assertIn("Shall I?", self.spoken[-1])
                self.go(answer)
                self.assertEqual(len(self.runs), runs)


    def test_a_number_is_a_click_when_numbers_were_asked_for_and_text_when_dictation_was(self):
        self.buttons("Close", "Open")
        self.go("Start dictation.")
        self.done()
        self.go("Freefall, show numbers.", "Two.")
        self.assertEqual(self.clicked(), ("click", "Open"))
        self.done()
        self.go("Two.")
        self.assertEqual(self.steps["kind"], "dictate")
        self.go("Stop.", "Show numbers.", "Start dictation.")
        self.done()
        self.go("Two.")
        self.assertEqual(self.steps["kind"], "dictate")


class Words(Case):
    def test_an_own_command_cannot_take_a_phrase_that_another_listener_gets_first(self):
        for phrase in ("sign me in", "lock my logins", "export my logins", "I have a code", "bigger captions", "slower voice", "show my history", "show me how it works", "hands free mode"):
            self.go(f"When I say {phrase}, open Notepad.")
            self.assertIn("already means something", self.spoken[-1], phrase)

    def test_the_list_names_every_part(self):
        for word in ("start dictation", "show numbers", "show grid", "log me in", "save a login", "remember that", "when I say"):
            self.assertIn(word, " ".join(setup.LIST))


class Secrets(Case):
    def test_what_was_withheld_is_not_said_aloud_later(self):
        self.go("My password is zebra crossing.", "What did you hear?")
        self.assertNotIn("zebra", " ".join(self.spoken))
        self.go("My password is", "zebra crossing", "What did you hear?")
        self.assertNotIn("zebra", " ".join(self.spoken))

    def test_what_was_withheld_never_stands_on_the_panel(self):
        """Somebody may look over the shoulder, and a password is read in a moment. It counts from the first words on."""
        v = d.listener
        self.shown.clear()
        for event, text in (("partial", "My password is zebra"), ("partial", "My password is zebra crossing"), ("final", "My password is zebra crossing."),
                            ("partial", "tango seven"), ("final", "Tango seven.")):
            v.handle(dict(event=event, text=text))
        self.assertNotRegex(" ".join(self.shown).casefold(), "zebra|tango")
        self.assertIn("secret", " ".join(self.shown))


if __name__ == "__main__":
    unittest.main()
