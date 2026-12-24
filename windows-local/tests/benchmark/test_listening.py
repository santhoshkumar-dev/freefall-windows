"""Listening never ends by itself: whatever happens to the microphone, the worker or the desktop, a person without hands is
heard again. And the words for Freefall itself: sleep, wake up, help, say that again, yes and no.

The window class is real. Microphone, speech worker, task process and model are stand-ins.

  python -B tests/benchmark/test_listening.py
"""
import time
import unittest
from unittest.mock import patch

import test_plan as base
from ffdesk import continuous, runtime
from ffdrive import winutil

d, p, v, pump = base.d, base.p, base.v, base.pump


class Mic:
    data, broken = b"\0" * 3200, False

    def __init__(self):
        if Mic.broken:
            raise OSError("no microphone")

    def read(self, last=False): return Mic.data
    def close(self): pass


class Case(base.Case):
    def setUp(self):
        super().setUp()
        self.more = [patch.object(continuous, "Microphone", Mic), patch.object(continuous.Continuous, "open", lambda s, proc: None),
                     patch.object(continuous.Continuous, "prepare", lambda s: None), patch.object(runtime, "release_input", lambda: None),
                     patch.object(continuous, "stay_awake", side_effect=lambda on: setattr(Mic, "awake", on)), patch.object(v, "back_after", 20), patch.object(d, "emergency_unavailable", False, create=True)]
        for one in self.more:
            one.start()
        Mic.data, Mic.broken = b"\0" * 3200, False
        v.active = v.wanted = v.asleep = False
        v.toggle()
        v.handle(dict(event="ready"))
        self.spoken.clear()

    def tearDown(self):
        if v.wanted:
            v.toggle()
        for one in self.more:
            one.stop()
        super().tearDown()

    def hear(self, text):
        v.handle(dict(event="hearing"))
        v.handle(dict(event="quiet"))
        v.handle(dict(event="final", text=text))

    def back(self):
        pump(.4, lambda: v.active)
        v.handle(dict(event="ready"))
        return v.active


class Heard(Case):
    def test_only_the_user_turns_it_off(self):
        v.toggle()
        pump(.1)
        self.assertFalse(v.active)

    def test_it_comes_back_after_the_microphone_was_gone(self):
        Mic.broken, Mic.data = True, b""
        v.last_pcm -= 5
        v.pump()
        self.assertFalse(v.active)
        self.assertEqual(len(self.spoken), 1, "said once, aloud")
        pump(.15)
        self.assertEqual(len(self.spoken), 1, "not at every try")
        Mic.broken, Mic.data = False, b"\0" * 3200
        self.assertTrue(self.back())
        self.assertIn("listening again", self.spoken[-1])

    def test_a_microphone_that_is_not_ready_at_login(self):
        v.toggle()
        Mic.broken = True
        v.toggle()
        self.assertFalse(v.active)
        Mic.broken = False
        self.assertTrue(self.back())

    def test_a_worker_that_fails_is_started_again(self):
        v.small = True
        v.handle(dict(event="error", text="broken"))
        self.assertFalse(v.active)
        self.assertTrue(self.spoken)
        self.assertTrue(self.back())

    def test_a_worker_that_hangs_is_noticed(self):
        v.handle(dict(event="hearing"))
        v.handle(dict(event="quiet"))
        self.assertTrue(v.watch.isActive())
        v.handle(dict(event="nothing"))
        self.assertFalse(v.watch.isActive())

    def test_a_locked_screen_hears_nothing_and_ends_nothing(self):
        v.up, v.proc = True, None
        with patch.object(winutil, "input_desktop", return_value="Winlogon"):
            v.sound += b"\1" * 100
            v.pump()
            self.assertEqual(bytes(v.sound), b"")
        self.assertTrue(v.active)

    def test_stop_buttons_end_the_task_and_not_the_listening(self):
        d.stop_task()
        self.assertTrue(v.active)
        d.emergency_stop()
        self.assertTrue(v.active)

    def test_a_dialog_ends_nothing(self):
        with patch("ffdesk.pages.History") as shown:
            d.open_history()
        shown.assert_called()
        self.assertTrue(v.active)


    def test_the_pc_stays_awake_as_long_as_it_listens(self):
        self.assertTrue(Mic.awake)
        self.hear("Go to sleep.")
        self.assertTrue(Mic.awake, "else “wake up” is not heard")
        v.toggle()
        self.assertFalse(Mic.awake)

    def test_another_program_with_the_emergency_shortcut_does_not_lock_the_user_out(self):
        with patch.object(d, "emergency_unavailable", True):
            self.assertTrue(p.enabled())
            v.toggle()
            self.assertFalse(d.can_run(), "without voice nothing could stop a task")
            v.toggle()

    def test_a_protected_window_can_be_left(self):
        with patch.object(winutil, "protected_reason", return_value="administrator"):
            self.hear("Type hello there.")
            pump(.1)
            self.assertEqual(self.runs, [])
            self.assertIn("switch to", self.spoken[-1])
            self.hear("Show the desktop.")
            pump(.1)
            self.assertEqual(len(self.runs), 1)

    def test_a_broken_settings_file(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder, patch.object(runtime, "SETTINGS_FILE", Path(folder) / "desk-settings.json") as file:
            for speed in (1, 2):
                file.write_text('{"onboarded": true, "speed": %d}' % speed, "utf-8")
                with patch.object(d, "preview", False), patch.dict(d.s, onboarded=True):
                    type(d).save(d)
            file.write_text('{"onb', "utf-8")
            self.assertTrue(runtime.load_settings()["onboarded"])


class Sleep(Case):
    def test_sleep_and_wake(self):
        for words in ("Stop listening.", "Freefall, go to sleep.", "Mute the mic."):
            with self.subTest(words):
                self.hear(words)
                self.assertTrue(v.asleep)
                self.assertIn("wake up", self.spoken[-1])
                self.hear("Open Notepad.")
                self.assertEqual((self.runs, self.asked), ([], []))
                self.hear("Freefall, wake up.")
                self.assertFalse(v.asleep)

    def test_the_name_wakes_and_carries_the_request(self):
        self.hear("Go to sleep.")
        self.hear("Freefall, open Notepad.")
        self.assertFalse(v.asleep)
        self.assertTrue(self.runs or self.asked)

    def test_talk_about_other_things_does_not_wake(self):
        self.hear("Go to sleep.")
        for words in ("Wake up the kids at seven.", "I had a free fall dream.", "Start the car."):
            self.hear(words)
            self.assertTrue(v.asleep, words)

    def test_asleep_it_shows_nothing_and_connects_to_nothing(self):
        self.hear("Go to sleep.")
        self.shown.clear()
        p.model.warm.reset_mock()
        v.handle(dict(event="hearing"))
        v.handle(dict(event="partial", text="private talk"))
        v.handle(dict(event="final", text="private talk"))
        self.assertEqual(self.shown, [])
        p.model.warm.assert_not_called()

    def test_stop_works_asleep(self):
        self.replies = ["do Tidy the list"]
        self.hear("Tidy the list, please, all of it.")
        pump(.3, lambda: self.runs)
        self.hear("Go to sleep.")
        self.hear("Stop.")
        self.assertIn("stop", [t["cmd"] for t in self.hosts[-1].told])

    def test_a_break_while_asleep_does_not_wake(self):
        self.hear("Go to sleep.")
        v.end("gone")
        self.assertTrue(self.back())
        self.assertTrue(v.asleep)


class Itself(Case):
    def test_say_that_again(self):
        p.tell("The meeting is at nine.")
        for words in ("Say that again.", "What did you say?", "Pardon?"):
            self.hear(words)
            self.assertEqual(self.spoken[-1], "The meeting is at nine.")
        self.assertEqual(self.asked, [])

    def test_help_needs_no_model(self):
        self.hear("What can I say?")
        self.assertIn("open", self.spoken[-1].lower())
        self.assertEqual(self.asked, [])

    def test_what_are_you_doing(self):
        self.hear("What are you doing?")
        self.assertIn("nothing", self.spoken[-1].lower())
        self.replies = ["do Tidy the list"]
        self.hear("Tidy the list, please, all of it.")
        pump(.3, lambda: self.runs)
        self.hear("What are you doing?")
        self.assertIn("Tidy the list", self.spoken[-1])

    def test_a_warning_outside_a_task_is_spoken(self):
        with patch.object(d, "say_after", 5):
            d.note("The settings could not be saved.", "err")
            pump(.05)
        self.assertIn("The settings could not be saved.", self.spoken)


    def test_modes(self):
        self.hear("View mode.")
        self.assertFalse(p.enabled())
        self.back()
        self.hear("Freefall, drive mode.")
        self.assertTrue(p.enabled())
        self.back()

    def test_closing_is_asked_for_and_restarting_is_not(self):
        with patch.object(d, "quit") as quit_, patch.object(d, "restart") as restart:
            self.hear("Close Freefall.")
            self.assertIn("Shall I", self.spoken[-1])
            self.hear("Hmm.")
            quit_.assert_not_called()
            self.hear("No.")
            self.hear("Yes.")
            quit_.assert_not_called()
            self.hear("Close Freefall.")
            self.hear("Yes, please.")
            quit_.assert_called_once()
            restart.assert_not_called()

    def test_after_a_crash_it_says_what_was_interrupted(self):
        with patch.object(d, "say_after", 5):
            d.back_again("Write the letter")
            pump(.05)
        self.assertIn("Write the letter", self.spoken[-1])
        self.assertEqual(self.runs, [])


class Confirm(Case):
    def ask(self, summary="Send “I will be late” to Asha", reason=""):
        self.replies = ["do Send it"]
        self.hear("Tell Asha that I will be late, please.")
        pump(.3, lambda: self.runs)
        d.ask_confirm(dict(id="1", summary=summary, reason=reason, app="Chat"))
        d.armed = 0
        self.spoken_question = self.spoken[-1]
        return self.hosts[-1]

    def answer(self, words):
        d.confirmation, d.task = None, None
        p.halt()
        host = self.ask()
        self.hear(words)
        return next((t["ok"] for t in host.told if t["cmd"] == "confirm"), None)

    def test_it_says_what_it_is_about(self):
        self.ask()
        self.assertIn("I will be late", self.spoken_question)
        self.assertIn("Asha", self.spoken_question)

    def test_yes(self):
        for words in ("Yes.", "Yes, that's right.", "Correct.", "Yes, it is.", "Looks good, send it.", "Of course."):
            with self.subTest(words):
                self.assertIs(self.answer(words), True)

    def test_no(self):
        for words in ("No.", "No, that's wrong.", "Not now.", "Don't do that.", "Wrong."):
            with self.subTest(words):
                self.assertIs(self.answer(words), False)

    def test_a_yes_with_a_change_is_no_yes(self):
        self.replies = []
        for words in ("Yes, but to Priya.", "Yes if it is cheap.", "Yes or no?"):
            with self.subTest(words):
                self.assertIsNot(self.answer(words), True)

    def test_unclear_words_ask_again_and_decide_nothing(self):
        for words in ("Hmm, the weather.", "What does it say?", "Wait."):
            with self.subTest(words):
                self.assertIsNone(self.answer(words))
                self.assertRegex(self.spoken[-1], "Shall I|your answer")

    def test_silence_is_no_answer_for_minutes(self):
        self.ask()
        self.assertGreater(d.deadline - time.monotonic(), 200)

    def test_own_words_do_not_approve(self):
        self.ask()
        v.handle(dict(event="hearing"))
        v.voice.said.append((time.monotonic(), "Shall I? Yes or no."))
        v.handle(dict(event="final", text="Yes or no."))
        self.assertIsNotNone(d.confirmation)


if __name__ == "__main__":
    unittest.main()
