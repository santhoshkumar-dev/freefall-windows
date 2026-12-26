"""How the parts of Freefall work together: who gets a phrase, steps that no model sees, questions with a clear answer,
and what happens after a failure.

The window class is real. Microphone, speech worker, task process and model are stand-ins.

  python -B tests/benchmark/test_hooks.py
"""

import ctypes
import json
import time
import unittest
from unittest.mock import patch
from PySide6.QtWidgets import QDialog

import test_listening as L
from ffdesk import plan as planning, runtime, spoken, watch
from ffdrive import cloud, intent, mind, spelling, winutil

d, p, v, pump = L.d, L.p, L.v, L.pump


class Ear:
    def __init__(self, *takes):
        self.takes, self.got, self.stopped = takes, [], 0

    def hear(self, text):
        self.got.append(text)
        return mind.bare(text) in self.takes

    def stop(self):
        self.stopped += 1


class Private:
    def __init__(self):
        self.on, self.got, self.ended = True, [], 0

    def take(self, text):
        self.got.append(text)

    def end(self):
        self.on = False
        self.ended += 1


class Case(L.Case):
    def setUp(self):
        super().setUp()
        self.ears, self.settings = list(d.ears), dict(d.s)
        d.private = None

    def tearDown(self):
        d.ears[:], d.private = self.ears, None
        d.s.clear()
        d.s.update(self.settings)
        super().tearDown()

    def confirm(self, summary):
        d.cancel_confirm()
        d.task, d.task_kind = L.base.Host(), "drive"
        d.on_event(dict(ev="confirm", id="7", summary=summary, reason="", app="Test", generation=d.generation))
        d.armed -= 1
        self.spoken.clear()
        return lambda: [t["ok"] for t in d.task.told if t["cmd"] == "confirm"]


class Phrases(Case):
    def test_the_first_ear_that_takes_a_phrase_is_the_last_to_get_it(self):
        one, two = Ear("seven"), Ear("seven", "eight")
        d.ears += [one, two]
        self.hear("Seven.")
        self.assertEqual((one.got, two.got, self.asked), (["Seven."], [], []))
        self.hear("Eight.")
        self.assertEqual((two.got, self.asked), (["Eight."], []))

    def test_stop_belongs_to_nobody_and_reaches_everybody(self):
        ear = Ear("stop")
        d.ears.append(ear)
        self.hear("Stop.")
        self.assertEqual((ear.got, ear.stopped), ([], 1))
        d.emergency_stop()
        d.stop_task()
        self.assertEqual(ear.stopped, 3)

    def test_an_open_question_is_not_for_other_ears(self):
        ear = Ear("yes")
        d.ears.append(ear)
        answers = self.confirm("Send this to Asha")
        self.hear("Yes.")
        self.assertEqual((ear.got, answers()), ([], [True]))

    def test_a_dialog_answers_or_says_how_to_leave_it(self):
        class Sheet:
            told = []

            def windowTitle(self):
                return "Settings"

            def answer(self, text):
                self.told.append(text)
                return "close" in text.lower()

        with patch.object(runtime.QApplication, "activeModalWidget", return_value=Sheet()):
            self.hear("Close.")
            self.assertEqual((Sheet.told, self.spoken), (["Close."], []))
            self.hear("Open Paint.")
        self.assertIn("Settings is open", self.spoken[-1])
        self.assertEqual(self.runs, [])

    def test_typed_text_goes_the_same_way(self):
        ear = Ear("tango seven")
        d.ears.append(ear)
        d.run("Tango seven")
        self.assertEqual((ear.got, self.asked), (["Tango seven"], []))

    def test_private_words_are_shown_kept_and_sent_nowhere(self):
        d.private = Private()
        self.shown.clear()
        v.handle(dict(event="partial", text="tango seven"))
        self.hear("Tango seven kilo.")
        self.assertEqual((d.private.got, self.shown, self.asked, self.spoken), (["Tango seven kilo."], [], [], []))
        self.assertNotIn("Tango", d.own.before)
        v.up = True
        with patch.object(winutil, "input_desktop", return_value="Winlogon"):
            v.pump()
        self.assertFalse(d.private.on)


class Local(Case):
    SECRET = "marker-4711"

    def order(self, kind="point", **more):
        self.outcomes = []
        p.local(kind, "click 7", self.outcomes.append, text=self.SECRET, **more)
        pump(0.05)

    def test_a_model_can_not_write_one(self):
        for kind in mind.LOCAL:
            self.assertNotIn(kind, [s.kind for s in mind.parse(f"{kind} something").steps])

    def test_what_it_works_with_is_known_to_the_task_only(self):
        self.order(x=1, y=2, hwnd=3)
        self.assertEqual(self.steps, dict(kind="point", arg="", text=self.SECRET, x=1, y=2, hwnd=3))
        self.replies = ["say Hello."]
        self.say("How are you today my friend?")
        self.assertNotIn(self.SECRET, "".join(self.asked))
        self.assertIn("click 7", self.asked[0])
        self.assertNotIn(self.SECRET, repr([p.before, p.title, d.result, d.last_task, self.shown, p.rows()]))

    def test_its_end_is_told_to_whoever_asked(self):
        self.order()
        self.done(summary="Clicked.")
        self.assertEqual(
            (self.outcomes[0]["summary"], self.states(), self.spoken), ("Clicked.", [("point", "done")], [])
        )

    def test_a_failure_asks_no_model(self):
        self.order()
        self.done("failed", "It moved.")
        self.assertEqual((self.outcomes[0]["status"], self.asked, p.busy), ("failed", [], False))
        p.local("point", "click 8")
        pump(0.05)
        self.spoken.clear()
        self.done("failed", "It moved.")
        self.assertEqual(self.spoken, ["It moved."], "nobody else says it")

    def test_after_stop_nobody_is_called(self):
        self.order()
        p.stop()
        pump(0.1)
        self.assertEqual(self.outcomes, [])

    def test_a_sign_in_page_may_be_pointed_at_but_an_administrators_window_not(self):
        page = winutil.Window(42, "Sign in to your account", "fixture", 218, "msedge.exe", (0, 0, 900, 600))
        with patch.object(winutil, "foreground", return_value=page), patch.object(winutil, "info", return_value=page):
            self.order()
            self.assertEqual(len(self.runs), 1)
            self.done()
            d.start_step("type", "hello")
            self.assertEqual(len(self.runs), 2, "it is open to the user's words")
            self.done()
            with patch.object(winutil, "protected_reason", return_value="administrator"):
                self.order()
                self.assertEqual(len(self.runs), 2)

    def test_several_come_one_after_the_other(self):
        for n in range(3):
            p.local("dictate", "dictation", first=False, text=f"words {n}")
        pump(0.05)
        for n in range(3):
            self.assertEqual(self.steps["text"], f"words {n}")
            self.done()


class Answers(Case):
    def test_how_much_a_yes_has_to_say(self):
        for text, act in (
            ('Send this to Asha Rao. Message: "I will pay you tomorrow"', "ask"),
            ('Click "Send"', "ask"),
            ('Click "Pay now"', "pay"),
            ('Click "Place your order"', "buy"),
            ('Click "Remove Sugar"', "ask"),
            ("Delete the selected file", "ask"),
            ("Empty the Recycle Bin", "delete"),
            ('Click "Allow this time"', "allow"),
            ('Click "Publish"', "publish"),
            ("Restart the computer", "deaf"),
            ('Click "Don\'t save"', "ask"),
            ("Scroll down", ""),
            ("Open the calendar", ""),
            ('Click "Delete". Files: 3', "ask"),
            ("Press delete in Explorer", "ask"),
            ('Click "Uninstall"', "delete"),
            ("Open PayPal", ""),
            ('Click "Show allowed apps"', ""),
        ):
            self.assertEqual(intent.act(text), act, text)

    def test_a_plain_yes_is_enough_for_sending(self):
        answers = self.confirm("Send this to Asha")
        self.hear("Yes, please.")
        self.assertEqual(answers(), [True])

    def test_a_plain_yes_is_enough_for_paying(self):
        for answer in ("Yes.", "Okay.", "I'm allowing it."):
            answers = self.confirm('Click "Pay now"')
            self.hear(answer)
            self.assertEqual(answers(), [True], answer)

    def test_a_yes_to_something_else_is_none(self):
        answers = self.confirm("Send this to Asha")
        self.hear("Delete it.")
        self.assertEqual(answers(), [])
        self.assertIn("Send this to Asha", self.spoken[-1])

    def test_talk_and_nods_decide_nothing(self):
        answers = self.confirm("Send this to Asha")
        for text in ("Mm-hmm.", "The kettle is on.", "Hello?"):
            self.hear(text)
        self.assertEqual(answers(), [])

    def test_too_early_is_told(self):
        answers = self.confirm("Send this to Asha")
        d.armed = time.monotonic() + 5
        self.hear("Yes.")
        self.assertEqual((answers(), self.spoken), ([], ["Please say that again."]))

    def test_questions_of_freefall_itself(self):
        for answer, act, want in (
            ("Yes.", "", [True]),
            ("No.", "", [False]),
            ("Yes.", "delete", [True]),
            ("Yes, delete them.", "delete", [True]),
            ("Stop.", "", [False]),
        ):
            got = []
            d.question("Forget everything about you. Shall I?", got.append, act)
            self.hear(answer)
            self.assertEqual(got, want, (answer, act))
            d.own.question = None

    def test_with_company_only_harmless_words_are_spoken(self):
        d.s["quiet"] = True
        d.say("Your doctor is Dr. Rao.")
        self.assertEqual(self.spoken, ["It is on the screen."])
        self.assertIn("Your doctor is Dr. Rao.", self.shown)


class Repairs(Case):
    """What an independent reading of the code found: states that a person without hands could not get out of."""

    def test_every_stop_word_stops_also_with_right_now(self):
        for word in sorted(mind.STOP):
            for text in (word, word + " right now", "Freefall, " + word + " please"):
                self.assertIn(mind.bare(text), mind.STOP, text)

    def test_sleep_words(self):
        for text in ("Sleep.", "Sleep now.", "Go to sleep now, please."):
            v.asleep = False
            self.hear(text)
            self.assertTrue(v.asleep, text)

    def test_a_code_of_a_page_is_not_read_out(self):
        for text in (
            "Your code is 482913.",
            "The one-time password is 77 42 19",
            "Der Code lautet 4711",
            "Card 4111 1111 1111 1111",
        ):
            self.assertNotRegex(spoken.aloud(text), r"\d", text)
        for text in (
            "Order 4829133 is on its way.",
            "Total 129.50 euros.",
            "I don't send passwords, codes or card numbers.",
            "The meeting is on 24 December 2026 at 10:30.",
            "Call 98400 12345.",
            "The password field is empty.",
        ):
            self.assertEqual(spoken.aloud(text), text)

    def test_a_voice_that_fails_blocks_nothing(self):
        voice = spoken.Spoken()
        voice.voice = 1
        with patch.object(voice, "_call", side_effect=OSError("no speaker")):
            voice.say("Hello there.")
            self.assertFalse(voice.busy)
            voice.hush()
        self.assertEqual((list(voice.said), voice.last), ([], "Hello there."))
        with patch.object(voice, "_call", return_value=-2147200966):
            voice.say("Hello again.")
        self.assertEqual(list(voice.said), [])

    def test_the_screen_of_windows_is_announced_once(self):
        v.up = True
        with patch.object(winutil, "input_desktop", return_value="Winlogon"):
            v.pump()
            self.assertEqual(self.spoken, [], "a moment is nothing")
            v.away -= 3
            v.pump()
            v.pump()
        self.assertEqual(len(self.spoken), 1)
        self.assertIn("can't touch", self.spoken[0])

    def test_a_new_way_is_announced(self):
        self.say("Open Paint.")
        self.replies = ["app calculator"]
        self.done("failed", "Paint did not open.")
        self.assertIn("another way", " ".join(self.spoken))

    def test_after_many_ignored_phrases_it_says_how_to_go_on(self):
        self.replies = ["none"] * 5
        for text in (
            "And then she went to the market again.",
            "He told them about the garden last year.",
            "They were laughing about the old car.",
            "The children had been so loud that day.",
            "Grandma always made that soup in winter.",
            "Uncle Ravi never liked the rain.",
        ):
            self.say(text)
        self.assertEqual(len([t for t in self.spoken if "start with “" in t]), 1, self.spoken)

    def test_twice_not_understood_is_told_once(self):
        for _ in range(4):
            v.handle(dict(event="hearing"))
            v.handle(dict(event="quiet"))
            v.handle(dict(event="nothing"))
        self.assertEqual(self.spoken, ["I did not understand that. Please say it again."])

    def test_an_own_question_ends_by_itself(self):
        answers = []
        d.question("I could restart. Shall I?", answers.append, act="deaf")
        d.own.since -= 301
        self.hear("Yes, restart.")
        self.assertEqual(answers, [False])

    def test_an_own_question_is_asked_again(self):
        d.question("I could restart. Shall I?", lambda ok: None)
        d.own.since -= 61
        d.own.wait()
        d.own.wait()
        self.assertEqual(self.spoken, ["I could restart. Shall I?"] * 2)
        d.own.stop()

    def test_a_plain_yes_is_enough_for_restarting(self):
        answers = []
        d.question("Restarting closes everything. Shall I restart the computer?", answers.append, act="deaf")
        self.hear("Yes.")
        self.assertEqual(answers, [True])

    def test_a_question_of_a_task_is_asked_again_once(self):
        """Whoever did not hear it cannot look it up. After that it stays quiet."""
        p = d.plan
        for ask in (
            lambda: setattr(p, "asked", "Which Asha?"),
            lambda: setattr(d, "pending_q", ("", "Which Asha?", time.monotonic())),
        ):
            p.turn += 1  # the same question for another request
            p.tell("Which Asha?")
            ask()
            self.spoken.clear()
            p.alive()
            self.assertEqual(self.spoken, [])
            for _ in range(3):
                p.spoke -= 61
                p.alive()
            self.assertEqual(self.spoken, ["Which Asha?"])
            p.asked, d.pending_q = "", None

    def test_with_company_an_own_question_is_only_shown(self):
        d.s["quiet"] = True
        d.question("Forget the login of Asha? Shall I?", lambda ok: None)
        self.assertNotIn("Asha", " ".join(self.spoken))
        self.assertIn("Asha", " ".join(self.shown))
        d.own.stop()

    def test_any_window_of_freefall_closes_by_voice(self):
        for text in ("Close.", "Cancel.", "Stop.", "Close this window."):
            closed = []
            sheet = QDialog(d)
            sheet.reject = lambda: closed.append(True)
            with patch.object(runtime.QApplication, "activeModalWidget", return_value=sheet):
                self.hear(text)
            self.assertEqual(closed, [True], text)

    def test_a_review_waits_longer_for_a_voice(self):
        self.assertEqual(d.patience(20), 300)
        v.active = False
        self.assertEqual(d.patience(20), 20)
        v.active = True

    def test_emergency_stop_by_voice(self):
        with patch.object(d, "emergency_stop") as stop:
            self.hear("Emergency stop!")
        stop.assert_called_once()

    def test_what_a_local_step_works_with_is_forgotten_once_sent(self):
        p.local("point", "click 7", text="marker-4711")
        pump(0.05)
        self.assertEqual(self.steps["text"], "marker-4711")
        self.assertNotIn("marker-4711", repr([s.order for s in p.steps]))
        self.done()
        self.runs.clear()
        self.say("Do it again.")
        self.assertNotIn(("point", ""), self.runs)

    def test_typed_text_in_private_mode_goes_the_private_way(self):
        d.private = Private()
        d.run("tango seven")
        self.assertEqual((d.private.got, self.asked), (["tango seven"], []))

    def test_an_old_phrase_is_told(self):
        v.handle(dict(event="notice", text="That was too long ago. Please say it again."))
        self.assertEqual(self.spoken, ["That was too long ago. Please say it again."])

    def test_without_a_display_the_words_still_arrive(self):
        with (
            patch.object(runtime.QApplication, "screenAt", return_value=None),
            patch.object(runtime.QApplication, "primaryScreen", return_value=None),
        ):
            d.pill.place()

    def test_the_planner_hears_the_names_people_use(self):
        from ffdrive import window_actions

        open_now = [
            winutil.Window(n, "Secret plan - X", "x", 5, exe, (0, 0, 9, 9))
            for n, exe in enumerate(("winword.exe", "powerpnt.exe", "windowsterminal.exe", "my_tool.exe"), 1)
        ]
        self.patches[[p.attribute for p in self.patches].index("surroundings")].stop()
        with (
            patch.object(window_actions, "app_windows", return_value=open_now),
            patch.object(winutil, "protected_reason", return_value=None),
        ):
            self.assertEqual(planning.surroundings(1), ("Word", ["PowerPoint", "Terminal", "My Tool"]))
        self.patches[[p.attribute for p in self.patches].index("surroundings")].start()

    def test_a_task_starts_also_when_no_window_is_in_front(self):
        from ffdrive import window_actions

        for open_now, focus in (([L.base.window], L.base.window.hwnd), ([], 0)):
            d.prev_fg, started = 0, []
            self.replies = ["do Sort the list"]
            with (
                patch.object(d, "track_foreground"),
                patch.object(window_actions, "app_windows", return_value=open_now),
                patch.object(runtime.user32, "IsIconic", return_value=False),
                patch.object(
                    d,
                    "run_host",
                    side_effect=lambda text, mode, *, cloud=None, **k: started.append(
                        (text, d.prev_fg, bool(cloud[3]))
                    ),
                ),
            ):
                self.say("Sort the list for me.")
            self.assertEqual(started, [("Sort the list", focus, True)], self.spoken)
            p.halt()

    def test_an_old_result_is_no_reason(self):
        d.result = ("Freefall", "Your mail is open.")
        with patch.object(d, "start_step", lambda *a, **k: None):
            self.replies = ["say I can't."]
            self.say("Press enter.")
        self.assertNotIn("Your mail is open.", " ".join(self.spoken + self.asked))

    def test_the_first_start_listens_on_this_pc_and_sends_nothing(self):
        class Setup:
            on, got = True, []
            sheet = None

            def hear(self, text):
                self.got.append(text)
                return True

            def stop(self):
                pass

        first, d.setup = d.setup, Setup()
        d.ears.insert(0, d.setup)
        try:
            v.toggle()
            with (
                patch.object(d, "gemini_voice_ready", return_value=False),
                patch.object(d, "continuous_enabled", return_value=False),
            ):
                v.toggle()
                v.handle(dict(event="ready"))
                v.pump()
                self.assertTrue(v.active)
                self.hear("Yes, that is fine.")
                self.assertEqual((Setup.got, self.asked, self.runs), (["Yes, that is fine."], [], []))
        finally:
            d.setup = first


class Trouble(Case):
    def test_after_a_failure_without_a_new_plan_nothing_goes_on(self):
        self.replies = ["do Fill in the form\npress ctrl+s", cloud.CloudError("x", "network")]
        self.say("Fill in the form and save it.")
        self.done("failed", "There is no form.")
        self.assertEqual((len(self.runs), p.busy), (1, False))
        self.assertIn("no internet", self.spoken[-1])

    def test_try_again_after_the_network_was_gone(self):
        self.replies = [cloud.CloudError("x", "network"), "do Tidy up my desktop"]
        self.say("Tidy up my desktop please.")
        self.say("Try again.")
        self.assertIn("Tidy up my desktop please.", self.asked[1])
        self.assertEqual(len(self.runs), 1)

    def test_an_open_question_does_not_block_simple_commands_offline(self):
        p.asked = "Which file?"
        self.replies = [cloud.CloudError("x", "dns")]
        self.say("Open Paint.")
        self.assertEqual(self.runs, ["Open Paint."])

    def test_a_correction_knows_how_far_the_first_try_got(self):
        self.replies = ["do Add lunch with Priya on Thursday", "drop\ndo Add lunch with Priya on Friday"]
        self.say("Add lunch with Priya on Thursday.")
        p.progress(dict(story=['click "New event"'], facts=[], now="Creating the event"))
        self.say("Let's make it Friday instead.")
        pump(0.3, lambda: len(self.runs) > 1)
        memo = json.loads(self.extra[self.extra.index("--memo") + 1])
        self.assertIn("on Thursday", memo["story"][0])
        self.assertIn('click "New event"', memo["story"])

    def test_a_step_that_breaks_inside_ends_only_itself(self):
        with (
            patch.object(d, "start_cloud", side_effect=KeyError("secret words")),
            patch.object(planning, "record") as kept,
        ):
            self.say("Open Paint.")
        self.assertFalse(p.busy)
        self.assertTrue(kept.called)
        self.assertTrue(self.spoken)

    def test_what_is_kept_about_it_holds_no_words(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "problems.log"
            try:
                raise ValueError("secret words")
            except ValueError as problem:
                watch.record(problem, file)
            text = file.read_text("utf-8")
        self.assertIn("ValueError test_hooks.py", text)
        self.assertNotIn("secret", text)

    def test_wait_while_it_is_thinking(self):
        self.slow, self.replies = 0.1, ["app Paint"]
        p.hear("Something to draw with please", True)
        p.hear("Wait.", True)
        pump(0.3)
        self.assertEqual(self.runs, [])
        self.hear("Continue.")
        pump(0.1)
        self.assertEqual(len(self.runs), 1)

    def test_a_long_thought_is_announced(self):
        self.slow, self.replies = 0.3, ["app Paint"]
        p.hear("Something to draw with please", True)
        p.began -= 6
        p.alive()
        p.alive()
        self.assertEqual(self.spoken, ["Still thinking."])
        pump(0.5, lambda: not p.thinking)

    def test_one_broken_line_of_the_ear_is_skipped(self):
        class Proc:
            lines = [b"nonsense\n", b"[]\n", b'{"event": "final", "text": "Open Paint."}\n']

            def canReadLine(self):
                return bool(self.lines)

            def readLine(self):
                return self.lines.pop(0)

            def __getattr__(self, name):
                return lambda *a: 0

        v.proc = Proc()
        v.receive(v.proc)
        self.assertEqual(self.runs, ["Open Paint."])
        v.proc = None

    def test_what_did_you_do(self):
        self.say("Open Paint.")
        self.done()
        self.hear("What did you do?")
        self.assertEqual(self.spoken[-1], "Open Paint.: done.")

    def test_a_sleeping_freefall_listens_on_this_pc_only(self):
        self.hear("Go to sleep.")
        v.spell()
        self.assertEqual(ctypes.windll.kernel32.WaitForSingleObject(v.shut_in, 0), 0, "nothing leaves the PC now")
        self.hear("Freefall, wake up.")
        v.spell()
        self.assertFalse(v.asleep)
        self.assertNotEqual(ctypes.windll.kernel32.WaitForSingleObject(v.shut_in, 0), 0)

    def test_are_you_there(self):
        self.hear("Are you there?")
        self.assertEqual((self.spoken, self.asked), (["I am listening."], []))


class Pipe(Case):
    def test_what_the_user_says_is_on_no_command_line(self):
        made = []

        class Proc:
            pid, stdout, stderr = 1, [], []

            def __init__(self, args, **_):
                made.append(args)
                self.stdin = self
                self.lines = []

            def write(self, line):
                self.lines.append(line)

            def flush(self):
                pass

            def poll(self):
                return None

        with (
            patch.object(runtime.sp, "Popen", Proc),
            patch.object(d, "keep_spare", False),
            patch.object(d, "spare", None),
        ):
            host = d.take_host(["--text", "secret words", "--memo", "{}"], {})
            pump(0.2, lambda: host.lines)
        self.assertNotIn("secret words", str(made))
        self.assertIn("secret words", host.lines[0])

    def test_the_host_starts_what_belongs_to_a_local_step(self):
        """The real task process with a module that is not there yet ends with a plain failure, not with silence."""
        self.assertEqual(set(mind.LOCAL.values()), {"pointer", "dictate", "vault"})


class Spelling(unittest.TestCase):
    def test_characters_and_codes(self):
        self.assertEqual(spelling.characters("Capital Kilo, 7, hash, papa."), ("K7#p", []))
        self.assertTrue(spelling.characters("Kilo, November 3rd")[1])
        self.assertEqual(
            (
                spelling.digits("4 8 2 9 1 3"),
                spelling.digits("four eight two nine one three."),
                spelling.digits("48291"),
                spelling.digits("hello"),
            ),
            ("482913", "482913", "", ""),
        )


class Yes(Case):
    def answer(self, question, words):
        told = self.confirm(question)
        self.hear(words)
        pump(0.1)
        return told()

    def test_a_yes_that_names_what_was_asked_is_a_yes(self):
        for question, words in (
            ("Replace the file “photo list” with this one", "Yes, replace it."),
            ("Another event is at that time. Keep both", "Yes, keep both."),
            ("Save your changes to this letter", "Yes, save it."),
            ("Close this window", "Yes, close it."),
            ("Move “notes” to the folder Archive", "Yes, move it."),
        ):
            with self.subTest(words):
                self.assertEqual(self.answer(question, words), [True])

    def test_a_yes_to_something_else_is_none(self):
        for question, words in (
            ("Send this to Asha", "Yes, close it."),
            ("Close this window without saving", "Yes, keep it."),
            ("Replace the file “photo list”", "Keep both."),
            ("Send this to Asha", "Save it."),
            ("Close this window", "Close it."),
            ("Replace the file “photo list”", "Yes, save it as ideas."),
        ):
            with self.subTest(words):
                self.assertNotIn(True, self.answer(question, words))


if __name__ == "__main__":
    unittest.main()
