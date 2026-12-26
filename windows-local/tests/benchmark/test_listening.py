"""Listening never ends by itself: whatever happens to the microphone, the worker or the desktop, a person without hands is
heard again. And the words for Freefall itself: sleep, wake up, help, say that again, yes and no.

The window class is real. Microphone, speech worker, task process and model are stand-ins.

  python -B tests/benchmark/test_listening.py
"""

import ctypes
import time
import unittest
from unittest.mock import patch

import test_plan as base
from ffdesk import continuous, runtime
from ffdrive import called, winutil

d, p, v, pump = base.d, base.p, base.v, base.pump


class Mic:
    data, broken = b"\0" * 3200, False

    def __init__(self):
        if Mic.broken:
            raise OSError("no microphone")

    def read(self, last=False):
        return Mic.data

    def close(self):
        pass


class Case(base.Case):
    def setUp(self):
        super().setUp()
        self.more = [
            patch.object(continuous, "Microphone", Mic),
            patch.object(continuous.Continuous, "open", lambda s, proc: None),
            patch.object(continuous.Continuous, "prepare", lambda s: None),
            patch.object(runtime, "release_input", lambda: None),
            patch.object(continuous, "stay_awake", side_effect=lambda on: setattr(Mic, "awake", on)),
            patch.object(v, "back_after", 20),
        ]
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
        pump(0.4, lambda: v.active)
        v.handle(dict(event="ready"))
        return v.active


class Ahead(Case):
    """What is done while the user still speaks."""

    def setUp(self):
        super().setUp()
        host, eyes = patch.object(d, "prepare_host", return_value=True), patch.dict(d.s, eyes=True)
        self.host = host.start()
        eyes.start()
        self.addCleanup(host.stop)
        self.addCleanup(eyes.stop)
        p.model.warm.reset_mock()

    def test_the_screen_is_read_once_and_not_twice(self):
        v.handle(dict(event="hearing"))
        self.host.assert_called_once_with()
        p.model.warm.assert_called_once_with(look=False)
        v.handle(dict(event="nothing"))
        self.host.return_value = False  # a task is running
        v.handle(dict(event="hearing"))
        p.model.warm.assert_called_with(look=True)

    def test_at_the_pause_the_look_is_brought_up_to_date(self):
        v.handle(dict(event="hearing"))
        v.handle(dict(event="partial", text="Click the", paused=False))
        self.assertEqual(self.host.call_count, 1)
        v.handle(dict(event="partial", text="Click the blue one", paused=True))
        v.handle(dict(event="partial", text="Click the blue one.", paused=True))
        self.assertEqual(
            [call.kwargs for call in self.host.call_args_list], [{}, dict(again=True)], "once for each phrase"
        )

    def test_asleep_nothing_is_looked_at(self):
        self.hear("Go to sleep.")
        self.host.reset_mock()
        v.handle(dict(event="hearing"))
        v.handle(dict(event="partial", text="private talk", paused=True))
        self.host.assert_not_called()

    def test_the_log_tells_how_long_the_words_took(self):
        with patch.object(d.journal, "write") as write:
            v.handle(dict(event="hearing"))
            v.handle(dict(event="final", text="Tidy the list please", ms=312))
        line = next(call.args for call in write.call_args_list if call.args[0] == "HEARD")
        self.assertIn("312 ms", line[2])


class Heard(Case):
    def test_only_the_user_turns_it_off(self):
        v.toggle()
        pump(0.1)
        self.assertFalse(v.active)

    def test_it_comes_back_after_the_microphone_was_gone(self):
        Mic.broken, Mic.data = True, b""
        v.last_pcm -= 5
        v.pump()
        self.assertFalse(v.active)
        self.assertEqual(len(self.spoken), 1, "said once, aloud")
        pump(0.15)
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

    def test_the_processor_takes_over_when_the_graphics_card_fails(self):
        v.handle(dict(event="error", text="broken"))
        self.assertTrue(v.active and v.slow)
        self.assertEqual(self.spoken, [], "it goes on, only slower")
        self.assertIn("--processor", v.how())

    def test_a_model_that_loads_for_long_is_not_started_again_and_again(self):
        v.again()
        v.watch.start(80)
        for _ in range(4):
            pump(0.05)
            v.handle(dict(event="loading"))
        self.assertTrue(v.watch.isActive())
        self.assertEqual(v.failures, 0)

    def test_a_worker_that_fails_is_started_again(self):
        v.slow = True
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

    def test_the_pc_stays_awake_as_long_as_it_listens(self):
        self.assertTrue(Mic.awake)
        self.hear("Go to sleep.")
        self.assertTrue(Mic.awake, "else “wake up” is not heard")
        v.toggle()
        self.assertFalse(Mic.awake)

    def test_a_protected_window_can_be_left(self):
        with patch.object(winutil, "protected_reason", return_value="administrator"):
            self.hear("Type hello there.")
            pump(0.1)
            self.assertEqual(self.runs, [])
            self.assertIn("switch to", self.spoken[-1])
            self.hear("Show the desktop.")
            pump(0.1)
            self.assertEqual(len(self.runs), 1)

    def test_a_broken_settings_file(self):
        import tempfile
        from pathlib import Path

        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(runtime, "SETTINGS_FILE", Path(folder) / "desk-settings.json") as file,
        ):
            for speed in (1, 2):
                file.write_text('{"onboarded": true, "speed": %d}' % speed, "utf-8")
                with patch.object(d, "preview", False), patch.dict(d.s, onboarded=True):
                    type(d).save(d)
            file.write_text('{"onb', "utf-8")
            self.assertTrue(runtime.load_settings()["onboarded"])


class TalkingOver(Case):
    """Somebody talks while Freefall does. A loudspeaker brings its own voice back into the microphone, a headset does not."""

    REPLY = "The meeting with Dana Fox is on Thursday at two PM in the small room."

    def over(self, *partials, said=REPLY, echoes=0, clean=0):
        """After which of the looks at the words Freefall is quiet. None: it talks on."""

        def hush():
            v.voice.busy = False

        with (
            patch.object(v.voice, "busy", True),
            patch.object(v.voice, "hush", hush),
            patch.object(v.voice, "said", [(time.monotonic(), said)]),
            patch.object(v, "echoes", echoes),
            patch.object(v, "clean", clean),
        ):
            v.handle(dict(event="hearing"))
            if not v.voice.busy:
                return 0
            for n, text in enumerate(partials, 1):
                v.handle(dict(event="partial", text=text))
                if not v.voice.busy:
                    return n
            return None

    def test_the_first_words_of_somebody_else_are_enough(self):
        self.assertEqual(self.over("Play some"), 1)
        self.assertEqual(self.over("Open", "Open the calendar"), 2)
        self.assertEqual(self.over("Stop"), 1)
        self.assertEqual(self.over("No"), 1)
        self.assertEqual(self.over("Wait a"), 1)

    def test_its_own_voice_out_of_the_loudspeaker_does_not_stop_it(self):
        self.assertIsNone(
            self.over(
                "The",
                "The meeting with",
                "The meeting with Dana Fox is on",
                "The meeting with Dana Fox is on Thursday at two PM in the small room.",
            )
        )
        self.assertIsNone(
            self.over(
                "The meeting with Dan",
                "The meeting with Dana Fogs is",
                "The meeting with Dana Fogs is on Thursday at 2 PM in the",
            )
        )
        self.assertIsNone(self.over("meeting with Diana", echoes=3))
        self.assertIsNone(
            self.over(
                "Playing Viva la V", "Playing Viva La Vida by Cold Play", said="Playing Viva la Vida by Coldplay."
            )
        )

    def test_somebody_talks_into_its_voice(self):
        self.assertEqual(self.over("The meeting with Dana", "The meeting with Dana Fox stop"), 2)
        self.assertEqual(self.over("The meeting with Dana Fox is on open the calendar"), 1)

    def test_with_a_headset_the_first_sound_is_enough(self):
        self.assertEqual(self.over("Play some", clean=2), 0)

    def test_asleep_it_does_not_matter(self):
        v.asleep = True
        self.assertIsNone(self.over("Play some music for me"))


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

    def test_the_name_that_the_user_has_given_it(self):
        self.addCleanup(called.use, "")
        called.use("Ada")
        self.hear("Go to sleep.")
        self.assertIn("Hey Ada", self.spoken[-1])
        for words in ("Ada is my friend.", "Hey you.", "Tell Ada that I am late."):
            self.hear(words)
            self.assertTrue(v.asleep, words)
        self.hear("Hey Eida")
        self.assertFalse(v.asleep)
        self.hear("Go to sleep.")
        self.hear("Hey Ada, open Notepad.")
        self.assertFalse(v.asleep)
        self.assertTrue(self.runs or self.asked)
        self.hear("Go to sleep.")
        self.hear("Freefall, wake up.")
        self.assertFalse(v.asleep)

    def test_stop_listening_behind_other_words(self):
        for words in ("Tata tata tata stop listening.", "Okay bye bye, stop listening"):
            self.hear(words)
            self.assertTrue(v.asleep, words)
            self.hear("Wake up.")
            self.assertFalse(v.asleep)
        for words in ("Tell him to stop listening", "Don't stop listening", "Why did you stop listening"):
            self.hear(words)
            self.assertFalse(v.asleep, words)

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
        pump(0.3, lambda: self.runs)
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
        pump(0.3, lambda: self.runs)
        self.hear("What are you doing?")
        self.assertIn("Tidy the list", self.spoken[-1])

    def test_a_warning_outside_a_task_is_spoken(self):
        with patch.object(d, "say_after", 5):
            d.note("The settings could not be saved.", "err")
            pump(0.05)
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
            pump(0.05)
        self.assertIn("Write the letter", self.spoken[-1])
        self.assertEqual(self.runs, [])


class Confirm(Case):
    def ask(self, summary="Send “I will be late” to Asha", reason=""):
        self.replies = ["do Send it"]
        self.hear("Tell Asha that I will be late, please.")
        pump(0.3, lambda: self.runs)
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


class OnAServer(Case):
    """The speech model may run on a server. What the ear is told then, and when nothing may leave this PC."""

    def flags(self):
        """(letters count now, nothing may leave now), as the ear sees them"""
        v.spell()
        return tuple(ctypes.windll.kernel32.WaitForSingleObject(flag, 0) == 0 for flag in (v.flag, v.shut_in))

    def test_who_listens(self):
        with patch.dict(d.s, ear_server="", ear_far=True):
            self.assertEqual(v.far(), "")
        with patch.dict(d.s, ear_server="https://ear.example.com", ear_far=False):
            with patch.object(continuous.indic_ear, "there", lambda: True):
                self.assertEqual(v.far(), "", "a PC with the speech model listens by itself")
                self.assertNotIn("--server", v.how())
                d.s["ear_far"] = True
                self.assertEqual(v.far(), "https://ear.example.com")
            d.s["ear_far"] = False
            with patch.object(continuous.indic_ear, "there", lambda: False):
                told = v.how()
                self.assertEqual(
                    told[told.index("--server") + 1], "https://ear.example.com", "one without it asks the server"
                )
                self.assertEqual(told[told.index("--here") + 1], v.stay)
                self.assertFalse(v.use_processor())

    def test_the_language_is_found_out_by_itself(self):
        with (
            patch.dict(d.s, ear_server="sarvam", ear_far=True, speech="ta", speech_auto=True),
            patch.object(v, "again"),
        ):
            self.assertIn("--auto", v.how())
            self.hear("Switch to Hindi")
            self.assertEqual((d.s["speech"], d.s["speech_auto"]), ("hi", False))
            self.assertNotIn("--auto", v.how())
            self.hear("Detect my language automatically")
            self.assertTrue(v.any_language())
            d.s["ear_server"] = "https://ear.example.com"
            self.assertFalse(v.any_language(), "the model on a server has to be told")

    def test_when_nothing_may_leave(self):
        self.assertEqual(self.flags(), (False, False))
        with patch.object(v, "asleep", True):
            self.assertEqual(self.flags(), (False, True), "asleep")
        with patch.object(d.private, "on", True), patch.object(d.private, "hidden", True):
            self.assertEqual(self.flags(), (True, True), "a password")
            d.private.hidden = False
            self.assertEqual(self.flags(), (True, False), "a user name is no secret")
        with patch.object(d.plan, "asked", "What is the password for the shop?", create=True):
            self.assertEqual(self.flags(), (True, True), "the AI asks for one")
        with patch.object(d.private, "about_to", lambda: True):
            self.assertEqual(self.flags(), (True, True), "“My password is …”")
        self.assertEqual(self.flags(), (False, False))

    def test_the_ear_knows_it_before_somebody_talks(self):
        with patch.object(v, "asleep", True):
            v.pump()
            self.assertTrue(ctypes.windll.kernel32.WaitForSingleObject(v.shut_in, 0) == 0)
        v.pump()
        self.assertFalse(ctypes.windll.kernel32.WaitForSingleObject(v.shut_in, 0) == 0)

    def test_it_is_not_told_twice_that_something_was_not_understood(self):
        for _ in range(4):
            v.handle(dict(event="hearing"))
            v.handle(dict(event="quiet"))
            v.handle(dict(event="nothing", told=True))
        self.assertEqual(self.spoken, [])

    def test_it_is_changed_by_voice(self):
        with (
            patch.dict(d.s, ear_server="https://ear.example.com", ear_far=False),
            patch.object(continuous.indic_ear, "there", lambda: True),
            patch.object(v, "again") as again,
        ):
            for text, far in (
                ("listen on the server", True),
                ("listen on this PC again", False),
                ("switch to the server", True),
                ("use the speech model on this computer", False),
            ):
                self.hear(text)
                self.assertEqual(d.s["ear_far"], far, text)
            self.assertEqual(again.call_count, 4)


class Television(Case):
    """What is sent to a server costs something. So the television is not listened to for long, and a request is never missed because of that."""

    def setUp(self):
        super().setUp()
        self.kept = patch.dict(d.s, ear_server="sarvam", ear_far=True, rest_after=3, rest_told=9)
        self.kept.start()
        self.addCleanup(self.kept.stop)
        self.clock = 0.0
        real = time.monotonic
        late = patch.object(continuous.time, "monotonic", lambda: real() + self.clock)
        late.start()
        self.addCleanup(late.stop)
        v.meant()
        v.resting = False
        d.plan.clear()
        self.heard = []
        hear = patch.object(d.plan, "hear", lambda text, spoken=False: self.heard.append(text))
        hear.start()
        self.addCleanup(hear.stop)

    def later(self, seconds):
        self.clock += seconds
        v.calm()

    def test_after_three_minutes_only_the_name_counts(self):
        self.later(170)
        self.assertFalse(v.resting)
        self.later(20)
        self.assertTrue(v.resting)
        v.spell()
        self.assertEqual(ctypes.windll.kernel32.WaitForSingleObject(v.shut_in, 0), 0, "nothing leaves the PC now")
        self.hear("And now the weather for tomorrow.")
        self.assertEqual(self.heard, [])
        self.hear("Hey Freefall, open Notepad")
        self.assertEqual(self.heard, ["open Notepad"], "the wish that comes with the name is done at once")
        self.assertFalse(v.resting)
        self.hear("Close it")
        self.assertEqual(self.heard[-1], "Close it")

    def test_four_sentences_for_somebody_else_are_the_television(self):
        self.later(25)
        for n in range(4):
            self.assertFalse(v.resting, n)
            v.meant(False)
            v.calm()
        self.assertTrue(v.resting)

    def test_a_request_in_between_starts_the_time_anew(self):
        self.later(170)
        v.meant()
        self.later(170)
        self.assertFalse(v.resting)

    def test_a_sentence_is_not_cut_in_two(self):
        self.clock += 175
        v.handle(dict(event="hearing"))
        self.later(10)
        self.assertFalse(v.resting, "somebody talks right now")
        v.handle(dict(event="quiet"))
        v.handle(dict(event="final", text="Open my mail"))
        self.assertEqual(self.heard, ["Open my mail"])

    def test_while_something_goes_on_it_listens(self):
        with patch.object(d, "pending_q", ("x", "Which one?")):
            self.later(600)
            self.assertFalse(v.resting, "it waits for an answer")
        self.later(60)
        self.assertFalse(v.resting, "the time counts from when that was over")
        with patch.object(d.writer, "on", True):
            self.later(600)
            self.assertFalse(v.resting, "dictation")

    def test_it_can_be_switched_off_and_costs_nothing_with_the_ear_of_this_pc(self):
        with patch.dict(d.s, rest_after=0):
            self.later(9000)
            self.assertFalse(v.resting)
        with patch.dict(d.s, ear_far=False), patch.object(continuous.indic_ear, "there", lambda: True):
            self.later(9000)
            self.assertFalse(v.resting)

    def test_it_is_told_only_the_first_times(self):
        d.s["rest_told"] = 0
        for _ in range(4):
            self.later(200)
            self.assertTrue(v.resting)
            v.attend()
        self.assertEqual(sum("only listen for my name" in text for text in self.spoken), 2)


if __name__ == "__main__":
    unittest.main()
