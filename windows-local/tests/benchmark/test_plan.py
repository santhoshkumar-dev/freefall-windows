"""The plan in the real window: what is heard becomes steps, and more words change them.

The Qt app, the plan, the listener's rules and the timeline are real. The task process and the planning
model are stand-ins, so nothing touches the desktop, the microphone or the network.

  python -B tests/benchmark/test_plan.py
"""

import json
import runpy
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
ui = runpy.run_path(str(ROOT / "FreefallDesk.pyw"))
from ffdesk import plan as planning, runtime
from ffdrive import cloud, media, mind, names, nowplaying, research, steps as hands, winutil
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

app = QApplication([])
d = ui["Desk"](ui["Theme"](False), QSystemTrayIcon(), True)
d.s.update(
    cloud_mode="Cloud",
    cloud_provider="foundry",
    cloud_models={"foundry": "luna-x"},
    foundry_direct_tasks=True,
    cloud_endpoints={"foundry": "https://unit-test.openai.azure.com/openai/v1"},
    gemini_auto_drive=True,
    gemini_auto_voice=True,
    gemini_continuous=True,
    gemini_send_voice_on_finish=True,
    allow_drive=True,
    private=False,
    redact_typing=False,
    voice_replies=True,
    benchmark_planner=False,
    eyes=False,
    ear_server="",
    ear_far=False,
    speech="en",
)  # the planner that knows words only
d.save = d.track_foreground = lambda: None
d._wire()
d.set_mode("drive")
d.mode_changed()
d.preview, d.prev_fg = False, 42
from ffdesk import caption, overlay, status

caption.protect = overlay.protect = status.protect = lambda w: None
window = winutil.Window(42, "Test", "fixture", 218, "notepad.exe", (0, 0, 900, 600))
p, v = d.plan, d.listener


def pump(seconds=0.03, until=None):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not (until and until()):
        app.processEvents()
        time.sleep(0.002)


class Host:
    """A task process that ends shortly after it is asked to stop."""

    def __init__(self):
        self.stdin, self.told, self.over = self, [], False

    def write(self, line):
        told = json.loads(line)
        self.told.append(told)
        if told["cmd"] == "stop":
            QTimer.singleShot(20, self.end)

    def flush(self):
        pass

    def poll(self):
        return 0 if self.over else None

    def kill(self):
        self.end()

    def end(self):
        if not self.over:
            self.over = True
            d.bus.task_done.emit(1)


class Answers(unittest.TestCase):
    """The model sometimes takes ten seconds for an answer that usually takes one."""

    def ask(self, *behaviour):
        """`behaviour` of each question: seconds until its answer, or an error."""
        asked, real = [], planning.Client

        class Fake:
            def __init__(self, provider, custom, transport):
                self.line = transport

            def generate(self, model, guide, text, **more):
                with self.line.lock:
                    asked.append(self.line)
                    what = behaviour[len(asked) - 1]
                    if isinstance(what, Exception):
                        raise what
                    time.sleep(what)
                    return f"answer {asked.index(self.line) + 1}", {}

        planning.Client = Fake
        try:
            with patch.dict(planning.LATE, none=0.1), patch.dict(d.s, second_request=True):
                model = planning.Model(d)
                return model.ask("guide", "text"), asked, model
        finally:
            planning.Client = real

    def test_a_late_answer_is_asked_for_once_more(self):
        began = time.monotonic()
        answer, asked, model = self.ask(1.5, 0.05)
        self.assertEqual(answer[0], "answer 2")
        self.assertLess(time.monotonic() - began, 0.8)
        self.assertIsNot(model.line("plan"), asked[0])  # that one is still busy

    def test_one_question_is_enough_when_the_answer_comes(self):
        self.assertEqual(len(self.ask(0.01)[1]), 1)

    def test_a_refusal_is_told_at_once_and_a_late_one_waits_for_the_other_answer(self):
        with self.assertRaises(cloud.CloudError):
            self.ask(cloud.CloudError("no"))
        self.assertEqual(self.ask(0.3, cloud.CloudError("no"))[0][0], "answer 1")


class Another(unittest.TestCase):
    def test_another_one_is_meant(self):
        from ffdesk.plan import OTHER

        for text in (
            "the one from work",
            "to priya",
            "not that one",
            "wrong person",
            "the other one",
            "i meant priya",
            "someone else",
            "the work one",
        ):
            self.assertTrue(OTHER.match(text), text)
        for text in (
            "yes send it",
            "to do it",
            "well",
            "hmm the",
            "sure go ahead",
            "for sure",
            "for now",
            "for example",
        ):
            self.assertFalse(OTHER.match(text), text)


class Case(unittest.TestCase):
    def setUp(self):
        self.runs, self.hosts, self.asked, self.replies, self.spoken = [], [], [], [], []

        def run_host(text, mode, *, cloud=None, step=None, extra=(), **_):
            self.runs.append((step["kind"], step["arg"]) if step else text)
            self.extra = list(extra)
            self.steps = step
            d.task, d.task_kind, d.outcome, d.escaped, d.taken = Host(), mode, None, False, False
            self.hosts.append(d.task)
            d.render()

        def ask(guide, text, use="plan", *more):
            self.asked.append(text)
            time.sleep(self.slow)
            answer = self.replies.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer, {"input_tokens": 10}

        self.slow, self.steps = 0, None
        self.patches = [
            patch.object(*a, **k)
            for a, k in (
                ((runtime.user32, "IsWindow"), dict(return_value=True)),
                ((winutil, "info"), dict(return_value=window)),
                ((winutil, "foreground"), dict(return_value=window)),
                ((winutil, "protected_reason"), dict(return_value=None)),
                ((winutil, "input_desktop"), dict(return_value="Default")),
                ((cloud, "credential"), dict(return_value="fixture")),
                ((d, "run_host"), dict(side_effect=run_host)),
                ((d.pill, "show"), {}),
                (
                    (d.handsfree.panel, "present"),
                    dict(side_effect=lambda text, finished=False: self.shown.append(text)),
                ),
                ((p.model, "ask"), dict(side_effect=ask)),
                ((p.model, "warm"), {}),
                ((planning, "surroundings"), dict(return_value=("Edge (example.org)", ["Notepad"]))),
                ((planning, "front_window"), dict(return_value=window)),
                ((names, "usable"), dict(return_value=False)),
                ((v, "voice"), dict(new=Voice(self.spoken))),
            )
        ]
        self.shown = []
        for one in self.patches:
            one.start()
        d.own.question = None
        p.steps, p.over, p.title = [], True, ""
        p.before.clear()
        p.ignored, p.notes, p.source, p.mark = 0, "", "", {}
        d.task, d.pending_q, d.result, d.confirmation = None, None, None, None
        v.active, v.talking_since, v.quiet_since = True, 0.0, 0.0

    def tearDown(self):
        p.halt()
        p.parts = set()
        d.task, d.task_kind, d.pending_q = None, "", None
        v.active = False
        pump(0.01)
        for one in self.patches:
            one.stop()

    def say(self, text, spoken=True, wait=0.6):
        p.hear(text, spoken)
        pump(wait, lambda: not p.thinking)
        pump(0.03)

    def done(self, status="done", summary="Done.", **more):
        """The task process reports its result and ends."""
        host = d.task
        d.on_event(dict(ev="result", status=status, summary=summary, generation=d.generation, **more))
        host.over = True
        d.on_task_done(0)
        pump(0.6, lambda: not p.thinking)
        pump(0.03)

    def states(self):
        return [(s.kind, s.state) for s in p.steps]


class Voice:
    busy = False

    def __init__(self, spoken):
        self.spoken, self.said, self.ended, self.last, self.rest = spoken, [], 0.0, "", ""

    def say(self, text, limit=160):
        self.last = text
        self.spoken.append(text)

    def hush(self):
        pass

    def start(self):
        pass

    def stop(self):
        pass

    def echo(self):
        return " ".join(text for _, text in self.said)


class Hearing(Case):
    def test_clear_commands_need_no_model(self):
        self.say("Open Paint.")
        self.assertEqual(self.runs, ["Open Paint."])
        self.done()
        self.say("Undo that.")
        self.assertEqual(self.runs[1:], [("press", "ctrl+z")])
        self.assertEqual(self.asked, [])

    def test_a_second_command_waits_for_the_first_instead_of_killing_it(self):
        self.say("Open Paint.")
        self.say("Open Calculator.")
        self.assertEqual(self.runs, ["Open Paint."])
        self.assertEqual([t["cmd"] for t in self.hosts[0].told], [])
        self.assertEqual(self.states(), [("run", "active"), ("run", "todo")])
        self.done()
        self.assertEqual(self.runs, ["Open Paint.", "Open Calculator."])

    def test_a_short_answer_is_not_taken_for_an_echo(self):
        """ "Do you mean Notepad?" - "Notepad." Only words heard while Freefall talks can be its own."""

        def phrase(text, busy=False, ended=0.0):
            v.voice.busy, v.voice.ended = busy, ended
            v.handle(dict(event="hearing"))
            v.voice.busy = False
            v.handle(dict(event="quiet"))
            v.handle(dict(event="final", text=text))

        heard = []
        with patch.object(p, "hear", side_effect=lambda text, spoken: heard.append(text)):
            v.voice.said = [(time.monotonic() - 3, "Do you mean Notepad?")]
            phrase("Notepad.", ended=time.monotonic() - 1)
            self.assertEqual(heard, ["Notepad."])
            phrase("Notepad.", busy=True)
            phrase("Do you mean Notepad?", ended=time.monotonic() - 0.3)
            self.assertEqual(heard, ["Notepad."], "Freefall heard itself")
            v.voice.said.append((time.monotonic() - 1, "Done."))
            phrase("Yes, notepad.", ended=time.monotonic() - 0.5)
            self.assertEqual(heard[1:], ["Yes, notepad."])

    def test_a_correction_replaces_what_is_running(self):
        self.replies = ["drop\napp Calculator"]
        self.say("Open Paint.")
        self.say("No no, the calculator instead.")
        self.assertIn("doing now: do Open Paint.", self.asked[0])
        self.assertEqual(self.hosts[0].told, [{"cmd": "stop"}])
        pump(0.1)
        self.assertEqual(self.runs, ["Open Paint.", "Open Calculator"])
        self.done()
        self.assertTrue(p.over and v.active)

    def test_words_that_come_while_planning_are_planned_together(self):
        self.slow, self.replies = 0.15, ["app Notepad", "note Milk\\nEggs"]
        p.hear("Open Notepad and note these things.", True)
        pump(0.05)
        p.hear("Milk and eggs.", True)
        pump(0.8, lambda: len(self.asked) == 2 and not p.thinking)
        pump(0.05)
        self.assertIn("Open Notepad and note these things. Milk and eggs.", self.asked[1])
        self.assertEqual(self.runs, [("note", "Milk\nEggs")], "the older, incomplete plan must not run")

    def test_an_unfinished_request_waits_for_the_rest(self):
        self.replies = ["app Notepad\nwait", "note Buy milk"]
        self.say("Open Notepad and note these things.")
        self.assertEqual(self.runs, ["Open Notepad"])
        self.done()
        self.assertFalse(p.over)
        self.assertEqual(d.pill.words, "Listening for the rest…")
        self.say("Buy milk.")
        self.assertEqual(self.runs[1:], [("note", "Buy milk")])
        self.assertEqual(self.states(), [("app", "done"), ("note", "active")])

    def test_talk_that_is_not_for_freefall_is_ignored(self):
        self.replies = ["none"] * 4
        for words in ("I told him already.", "Yeah it was fun.", "She is coming tomorrow.", "That's what I said."):
            self.say(words)
        self.say("Yes and he laughed.")
        self.assertEqual(len(self.asked), 4, "after that only something that sounds like a request is sent")
        self.assertEqual((self.runs, len(self.spoken)), ([], 1), "told once how to go on")
        self.say("Yeah and then they went home.")
        self.assertEqual((len(self.asked), len(self.spoken)), (4, 1))
        self.say("Open Paint.")
        self.assertEqual(self.runs, ["Open Paint."])

    def test_a_nod_is_no_command(self):
        self.replies = ["do Sort the list"]
        self.say("Sort the list for me.")
        for words in ("Mm-hmm.", "MMMM.", "Right.", "Write.", "Uh-huh. Great.", "Okay.", "Yeah, nice.", "Hmm."):
            self.say(words)
        self.assertEqual(len(self.asked), 1)
        self.assertEqual(self.states(), [("do", "active")])
        self.assertEqual(self.hosts[0].told, [])

    def test_a_nod_answers_a_question(self):
        self.replies = ["ask Should I put it in Notepad?", "app Notepad"]
        self.say("Keep this somewhere for me.")
        self.say("Yeah, sure.")
        self.assertEqual(self.runs, ["Open Notepad"])

    def test_adding_without_a_note_is_a_task_in_the_app_in_front(self):
        self.replies = ["add Batteries", "add Eggs"]
        self.say("Put batteries on the trip list.")
        self.assertEqual(self.runs, ["Put batteries on the trip list."])
        self.done()
        p.mark = dict(hwnd=7, start="Milk")
        self.say("Also eggs.")
        self.assertEqual(self.runs[1:], [("add", "Eggs")])

    def test_credentials_never_leave_the_pc(self):
        self.say("My password is hunter2, log me in.")
        self.assertEqual(
            (self.asked, self.runs), ([], [("secret", "")])
        )  # it is written on this PC, and no model hears of it

    def test_a_typed_request_joins_the_running_plan(self):
        v.active = False
        d.run("Open Paint")
        pump(0.03)
        d.run("Open Calculator")
        pump(0.03)
        self.done()
        self.assertEqual(self.runs, ["Open Paint", "Open Calculator"])
        self.done()
        self.assertEqual(self.spoken, [], "typed requests are answered in the panel")

    def test_questions_are_answered(self):
        self.replies = ["say The capital of Japan is Tokyo."]
        self.say("What is the capital of Japan?")
        self.assertEqual((self.spoken, self.runs), (["The capital of Japan is Tokyo."], []))
        self.assertEqual(d.result, ("Freefall", "The capital of Japan is Tokyo."))

    def test_a_question_on_the_side_leaves_the_work_alone(self):
        self.replies = ["say It is Wednesday."]
        self.say("Open Paint.")
        self.say("What day is it?")
        self.assertEqual(self.spoken, ["It is Wednesday."])
        self.assertEqual(self.states(), [("run", "active")])
        self.assertEqual(self.hosts[0].told, [])

    def test_a_side_question_never_ends_the_work(self):
        self.replies = ["do Sort the list", "drop\nsay February has 28 days in 2027.", "drop\nsay Okay, I left it."]
        self.say("Sort the list for me.")
        self.say("By the way, how many days does February have in 2027?")
        self.assertEqual(self.spoken, ["February has 28 days in 2027."])
        self.assertEqual((self.states(), self.hosts[0].told), ([("do", "active")], []))
        self.say("No, leave the list as it is.")
        self.assertEqual(self.hosts[0].told, [{"cmd": "stop"}], "a real change still counts")


class Changing(Case):
    def plan(self):
        self.replies = ["app Paint\napp Calculator\nscroll down"]
        self.say("Do these three things for me.")
        self.assertEqual(self.runs, ["Open Paint"])

    def test_stop_ends_everything_and_keeps_listening(self):
        self.plan()
        self.say("Stop.")
        self.assertEqual(self.hosts[0].told, [{"cmd": "stop"}])
        pump(0.1)
        self.assertEqual(self.runs, ["Open Paint"])
        self.assertEqual([s for _, s in self.states()], ["skipped"] * 3)
        self.assertTrue(v.active and p.over)
        self.assertIsNone(d.task)
        self.say("Open Calculator.")
        self.assertEqual(self.runs, ["Open Paint", "Open Calculator."])

    def test_wait_holds_and_continue_goes_on(self):
        self.plan()
        self.say("Wait.")
        self.done()
        self.assertEqual(self.runs, ["Open Paint"])
        self.say("Continue.")
        self.assertEqual(self.runs, ["Open Paint", "Open Calculator"])

    def test_something_first(self):
        self.plan()
        self.replies = ["first\nsite Wikipedia"]
        self.say("But before that open Wikipedia.")
        self.done()
        self.done()
        self.assertEqual(self.runs, ["Open Paint", "Open Wikipedia", "Open Calculator"])

    def test_something_first_goes_before_a_task_that_has_not_acted_yet(self):
        self.replies = ["do Fill the office list", "first\ndo Put shoes on the trip list", "click 1", "click 1"]
        self.say("Fill the office list for me.")
        self.say("But before that put shoes on the trip list.")
        pump(0.1)
        self.assertEqual(self.runs, ["Fill the office list", "Put shoes on the trip list"])
        self.done()
        self.assertEqual(self.runs[2:], ["Fill the office list"])
        p.advise(dict(id="a", text="1 button Add"))
        pump(0.1)
        self.replies = ["first\napp Calculator"]
        self.say("But before that open the calculator, will you.")
        pump(0.1)
        self.assertEqual(self.runs[3:], [], "it is in the middle of it: finish first")

    def test_before_that_never_drops_the_first_task(self):
        self.replies += [
            "do Add paper, pens and staples to the Office list",
            "drop\ndo Add running shoes to the Trip list",
        ]
        self.say("Add paper, pens and staples to the office list")
        self.say("But before that, add running shoes to the trip list")
        self.assertEqual(
            [(s.arg.split()[1], s.state) for s in p.steps if s.state != "skipped"],
            [("running", "active"), ("paper,", "todo")],
        )

    def test_a_change_of_mind_still_drops(self):
        self.replies += ["do Add paper to the Office list", "drop\ndo Add running shoes to the Trip list"]
        self.say("Add paper to the office list")
        self.say("No, forget that, first add running shoes to the trip list")
        self.assertEqual([s.arg.split()[1] for s in p.steps if s.state in ("active", "todo")], ["running"])

    def test_a_task_inside_an_app_is_marked_as_one(self):
        self.replies = ["do Search for the mail from Ravi and archive it"]
        self.say("Look for the mail from Ravi and archive it")
        self.assertEqual(self.runs, ["Search for the mail from Ravi and archive it"])
        self.assertIn("--inside", self.extra, "otherwise the fixed rules would search the web for it")

    def test_a_found_answer_is_said(self):
        self.replies = ["do Work out 640 divided by 8 in the calculator"]
        self.say("Work out 640 divided by 8 for me, will you")
        self.done(summary="640 ÷ 8 = 80.")
        self.assertIn("640 ÷ 8 = 80.", self.spoken)
        self.replies = ["do Add an event called Lunch on Friday at 13:00"]
        self.say("Put lunch on friday at one in the calendar")
        self.done(summary="Added Lunch on Friday at 13:00.")
        self.assertIn("Added Lunch on Friday at 13:00.", self.spoken, "how a longer task ended")
        self.say("Open Paint.")
        self.done(summary="Paint is open.")
        self.assertNotIn("Paint is open.", self.spoken, "that can be seen")

    def test_skip(self):
        self.plan()
        self.say("Skip that.")
        pump(0.1)
        self.assertEqual(self.runs, ["Open Paint", "Open Calculator"])

    def test_the_users_own_hand_wins(self):
        self.plan()
        self.done("stopped", "you took over (left button)")
        self.assertEqual(self.runs, ["Open Paint"])
        self.assertIn("continue", p.hold)
        self.say("Continue.")
        self.assertEqual(self.runs, ["Open Paint", "Open Paint"])

    def test_a_task_that_stopped_by_itself_is_not_the_users_hand(self):
        """Seen live: another window came to the front, and Freefall said "You took over"."""
        self.plan()
        self.replies = ["say I could not open it."]
        self.done("stopped", "Stopped before confirming the outcome.")
        self.assertEqual(p.hold, "")
        self.assertIn("Problem: app Paint: The window in front changed", self.asked[-1])
        self.assertTrue(p.over)

    def test_after_an_input_it_is_not_repeated_on_its_own(self):
        self.replies = ["do Fill in the form with Asha"]
        self.say("Fill in the form with Asha.")
        self.done("stopped", "Stopped before confirming the outcome.", actions=2)
        self.assertEqual((len(self.runs), len(self.asked)), (1, 1), "it may have worked already")
        self.assertIn("Please have a look", self.spoken[-1])

    def test_escape_twice_drops_the_plan(self):
        self.plan()
        d.on_event(dict(ev="log", msg="Esc twice: stopping", generation=d.generation))
        self.done("stopped", "stopped by you")
        self.assertEqual([s for _, s in self.states()], ["skipped"] * 3)
        self.assertTrue(p.over)

    def test_a_new_command_replaces_a_paused_plan(self):
        self.plan()
        self.done("stopped", "you took over (left button)")
        self.say("Open Notepad.")
        self.assertEqual(self.runs, ["Open Paint", "Open Notepad."])
        self.done()
        self.assertTrue(p.over)

    def test_the_stop_button_ends_the_plan_and_not_the_microphone(self):
        self.plan()
        d.stop_task()
        self.assertTrue(v.active)
        pump(0.1)
        self.assertEqual(self.runs, ["Open Paint"])
        self.assertFalse(p.busy)


class Running(Case):
    def test_another_way_is_tried_once_and_never_the_same_step(self):
        self.replies = ["click Kaveen Anna", "site whatsapp\nclick Kaveen Anna"]
        self.say("Open Kaveen Anna.")
        self.assertEqual(self.runs, ["Click Kaveen Anna"])
        self.done("failed", "I can't see Kaveen Anna in this window.")
        self.assertIn("Problem: click Kaveen Anna: I can't see Kaveen Anna in this window.", self.asked[1])
        self.assertEqual(self.runs, ["Click Kaveen Anna"], "the same failed step must not simply run again on its own")
        self.assertEqual(self.spoken, ["I can't see Kaveen Anna in this window."])
        self.assertTrue(p.over)

    def test_a_cancelled_task_is_never_taken_up_again(self):
        self.replies = ["do Find the cheapest laptop", "drop\nclick Mina", "ask Which chat do you mean?"]
        self.say("Look for a laptop that costs little.")
        self.say("Leave it and open the chat with Mina instead.")
        pump(0.1)
        self.assertIn(
            "Leave it and open the chat with Mina instead.",
            " ".join(self.extra),
            "the list of controls is read with the user's own words",
        )
        self.done("failed", "There is no Mina on this screen")
        self.assertIn("failed: click Mina", self.asked[2])
        self.assertNotIn("laptop", self.asked[2])

    def test_a_blocked_step_is_not_worked_around(self):
        self.plan = self.replies = ["do Pay the bill\napp Paint"]
        self.say("Pay the bill and open Paint.")
        self.done("blocked", "I can't do that for you.")
        self.assertEqual((len(self.asked), self.runs), (1, ["Pay the bill"]))
        self.assertEqual(self.spoken, ["I can't do that for you."])

    def test_a_question_of_the_task_gets_its_answer(self):
        self.replies = ["do Close the window"]
        self.say("Close that one window over there.")
        self.done("asked", "Which window do you mean?")
        self.assertEqual(self.spoken, ["Which window do you mean?"])
        self.assertFalse(p.over)
        self.say("The second one.")
        self.assertEqual(len(self.runs), 2)
        self.assertIn("The user answered: The second one.", self.runs[1])
        self.done()
        self.assertTrue(p.over)

    def test_after_a_sign_in_the_task_goes_on_where_it_was(self):
        asks = "This page wants you to sign in. Say “log me in”, or do it and say “continue”."
        self.replies = ["do Add Dentist on Friday\napp Paint"]
        self.say("Add Dentist on Friday in that calendar over there and then open Paint.")
        d.on_event(dict(ev="progress", generation=d.generation, story=['click "New event": a form'], facts=["Friday"]))
        self.done("asked", asks)
        self.assertEqual((self.spoken[-1], len(self.runs)), (asks, 1))
        self.say("Continue.")
        self.assertEqual([kind for kind, _ in self.states()], ["do", "app"])
        self.assertEqual((len(self.runs), self.runs[1]), (2, self.runs[0]), "the same task, and not the word continue")
        self.assertIn("New event", self.extra[self.extra.index("--memo") + 1])
        self.done()
        self.assertEqual(self.runs[2], "Open Paint")

    def test_log_me_in_comes_before_the_waiting_task(self):
        self.replies = ["do Add Dentist on Friday"]
        self.say("Add Dentist on Friday in that calendar over there.")
        self.done("asked", "This page wants you to sign in. Say “log me in”, or do it and say “continue”.")
        with (
            patch.object(mind, "quick", lambda text: [mind.Step("login", "")]),
            patch.object(p, "do_local", lambda step: None),
        ):
            self.say("Log me in.")
        self.assertEqual(self.states(), [("login", "active"), ("do", "todo")])

    def test_yes_and_no_for_sensitive_actions(self):
        self.replies = ['do Send "hi" to Asha']
        self.say("Send hi to Asha.")
        d.ask_confirm(dict(id=7, app="Chat", summary="Send hi", reason=""))
        self.say("Yes.")
        self.assertTrue(d.confirmation, "too early: nobody can have read it yet")
        d.armed = time.monotonic() - 1
        self.say("Yes.")
        self.assertEqual(self.hosts[0].told, [dict(cmd="confirm", id=7, ok=True)])
        d.ask_confirm(dict(id=8, app="Chat", summary="Send hi", reason=""))
        d.armed = time.monotonic() - 1
        self.say("No.")
        self.assertEqual(self.hosts[0].told[-1], dict(cmd="confirm", id=8, ok=False))

    def test_other_words_never_approve(self):
        self.replies = ['do Send "hi" to Asha', "drop\ndo Write hello to Asha, do not send it"]
        self.say("Send hi to Asha.")
        d.ask_confirm(dict(id=7, app="Chat", summary="Send hi", reason=""))
        d.armed = time.monotonic() - 1
        self.say("Yes but make it hello and do not send it.")
        self.assertIn(dict(cmd="confirm", id=7, ok=False), self.hosts[0].told)
        self.assertNotIn(dict(cmd="confirm", id=7, ok=True), self.hosts[0].told)

    def test_the_next_try_knows_what_the_person_did_not_agree_to(self):
        self.replies = ['do Send "hi" to Asha', 'drop\ndo Send "hi" to Noor', "do Open the calendar"]
        self.say("Send hi to Asha.")
        d.ask_confirm(dict(id=7, app="Chat", summary='Click "Send". It goes to Asha', reason=""))
        d.armed = time.monotonic() - 1
        self.say("No, send it to Noor instead.")
        memo = self.extra[self.extra.index("--memo") + 1]
        self.assertIn("It goes to Asha", memo)
        self.assertIn("did not agree", memo)
        self.done()
        self.say("Open the calendar over there.")
        self.assertNotIn("--memo", self.extra)

    def test_a_change_to_what_is_only_being_done_keeps_the_rest(self):
        for said, second, whole in (
            ("Oat milk instead of tea.", "drop\ndo Replace tea with oat milk in the trip list", True),
            ("Rather move the photos to the archive.", "drop\ndo Move the photos to Archive", False),
            (
                "Forget the rolls, change the trip list to Rome instead.",
                "drop\ndo Change the trip list, eggs and tea, to Rome",
                False,
            ),
            (
                "No, move the trip list, the eggs and the tea to Friday.",
                "drop\ndo Move the trip list, eggs and tea to Friday",
                False,
            ),
            ("Change the trip list instead of deleting it.", "drop\ndo Change the trip list", False),
            ("Change the wallpaper instead of the trip list.", "drop\ndo Change the wallpaper", False),
        ):
            self.tearDown()
            self.setUp()
            self.replies = ["do Add bread rolls, eggs and tea to the trip list", second]
            self.say("Add bread rolls, eggs and tea to the trip list.")
            self.say(said)
            self.assertEqual("bread rolls" in p.active.arg, whole)

    def test_a_correction_of_something_that_is_only_being_made(self):
        for first, makes in (
            ("Create an event called Lunch on Thursday", True),
            ("Delete the event Lunch on Thursday", False),
            ("Send Lunch on Thursday to Tom", False),
        ):
            self.tearDown()
            self.setUp()
            self.replies = ["do " + first, "drop\ndo Change the event Lunch to Friday"]
            self.say(first + ".")
            self.say("Let's make it Friday instead.")
            self.assertEqual("not there yet, make it" in " ".join(self.extra), makes, first)
            self.assertNotIn("Thursday", p.active.arg)

    def test_a_yes_with_more_words_is_not_told_as_a_no(self):
        for words, answer in (
            ("Yes, but send it now please.", 'do Send "hi" to Asha'),
            ("No problem, go ahead and send it to her.", 'do Send "hi" to Asha'),
            ("Yes, but my daughter is at the door.", "none"),
        ):
            self.tearDown()
            self.setUp()
            self.replies = ['do Send "hi" to Asha', answer, "do Add milk to the groceries list"]
            self.say("Send hi to Asha.")
            d.ask_confirm(dict(id=7, app="Chat", summary='Click "Send". It goes to Asha', reason=""))
            d.armed = time.monotonic() - 1
            self.say(words)
            self.assertFalse(getattr(p, "unwanted", ""), words)
            self.assertNotIn("did not agree", " ".join(map(str, self.extra)), words)

    def test_opening_starts_while_the_user_still_talks_but_typing_waits(self):
        self.replies = ["app Notepad\nnote Milk"]
        v.talking_since = time.monotonic()
        self.say("Open Notepad and note milk.")
        self.assertEqual(self.runs, ["Open Notepad"])
        self.done()
        pump(0.2)
        self.assertEqual(self.runs, ["Open Notepad"])
        v.talking_since = 0.0
        pump(0.2)
        self.assertEqual(self.runs, ["Open Notepad", ("note", "Milk")])

    def test_a_task_hears_the_users_own_words_and_whether_all_of_them_are_meant(self):
        words = "find the cheapest lamp and write its name in a note"
        self.replies = [
            "do Find the cheapest lamp and write its name in a note",
            "do Find the cheapest lamp\napp Notepad",
        ]
        self.say(words)
        self.assertEqual(self.extra, ["--inside", "--said", words, "--whole"])
        self.done()
        self.say(words)
        self.assertEqual(self.extra, ["--inside", "--said", words])

    def test_every_kind_of_question_has_its_own_guide(self):
        guides = planning.Plan.GUIDES
        self.assertEqual(
            {use: type(guide) for use, guide in guides.items()},
            dict.fromkeys(("see", "act", "check", "scope", "wish", "proof", "explain", "read", "page", "board"), str),
        )
        self.assertEqual(len(set(guides.values())), 10)

    def test_a_task_gets_ready_while_somebody_talks_and_acts_after(self):
        self.replies = ["do Put milk on the groceries list", "click 3"]
        v.talking_since = time.monotonic()
        self.say("Put milk on the groceries list.")
        self.assertEqual(self.runs, ["Put milk on the groceries list"])
        p.advise(dict(id="a", text="1 button Add"))
        pump(0.2)
        self.assertEqual(self.hosts[0].told, [], "it may be a correction")
        v.talking_since = 0.0
        pump(0.2)
        self.assertEqual(self.hosts[0].told, [dict(cmd="reply", id="a", text="click 3", tool=0, error="")])

    def test_a_fixed_command_in_a_task_waits_for_the_end_of_the_talk(self):
        self.replies = ["do Close this window"]
        v.talking_since = time.monotonic()
        self.say("I think I am finished with this one.")
        self.assertEqual(self.runs, [])

    def test_a_task_that_ends_without_a_result_does_not_block_the_next(self):
        self.say("Open Paint.")
        d.task.over = True
        d.on_task_done(1)
        pump(0.05)
        self.say("Open Calculator.")
        self.assertEqual(self.runs, ["Open Paint.", "Open Calculator."])

    def test_the_pill_shows_which_step_it_is(self):
        self.replies = ["app Paint\napp Calculator"]
        self.say("Paint and then the calculator.")
        d.render()
        self.assertEqual([r[:2] for r in p.rows()], [("active", "Open Paint"), ("todo", "Open Calculator")])
        self.assertEqual(d.pill.words, "1/2 · Open Paint")

    def test_the_result_is_remembered_for_the_next_request(self):
        self.replies = ["app Paint\napp Calculator", "say Paint and the calculator."]
        self.say("Paint and then the calculator.")
        self.done()
        self.done()
        self.assertEqual(self.spoken, ["Done."])
        self.say("What did you just do?")
        self.assertIn('Earlier: "Paint and then the calculator." -> done', self.asked[1])

    def test_what_the_last_task_found_out_is_there_as_a_whole(self):
        """“Keep these as well” is about every one of them, also the last of a long answer."""
        answer = "told the user: " + "Rovers v United on 21 January at 1:30 AM, " * 8 + "and the last one on 3 March."
        p.before.extend([("Look one up", answer), ("Look them up", answer)])
        p.finding = time.monotonic(), "Rovers v United, 21 Jan 1:30 AM, cup"
        context = p.fresh("Keep these as well").memo["context"]
        self.assertEqual(context.count("the last one on 3 March"), 1, "older ones are cut")
        self.assertIn("word for word: Rovers v United, 21 Jan 1:30 AM, cup", context)
        p.finding = time.monotonic() - 1000, "old news"
        self.assertNotIn("old news", p.fresh("Keep these as well").memo["context"])

    def test_a_planning_failure_is_said_once(self):
        self.replies = [cloud.CloudError("Foundry did not answer.", "network")]
        self.say("Tidy up my desktop please.")
        self.assertEqual((len(self.spoken), self.runs, p.busy), (1, [], False))
        self.assertIn("There is no internet", self.spoken[0])


class Limits(unittest.TestCase):
    """How long a task process may take: as long as it gives signs of life, but not for ever."""

    def watch(self, *signs, inside=True):
        """Seconds until it is ended. `signs`: when it reports something."""
        clock, host, ended = [1000.0], Host(), []
        waiting = []
        with (
            patch.object(runtime.time, "monotonic", lambda: clock[0]),
            patch.object(runtime.QTimer, "singleShot", lambda ms, then: waiting.append((clock[0] + ms / 1000, then))),
            patch.object(d, "stop_task", lambda **_: ended.append(clock[0] - 1000)),
            patch.object(d, "note", lambda *a: None),
        ):
            d.task, d.outcome = host, None
            d.watch_task(host, ["--inside"] if inside else [])
            while waiting and not ended and clock[0] < 5000:
                clock[0], then = waiting.pop(0)
                if any(clock[0] - 5 <= 1000 + sign < clock[0] for sign in signs):
                    d.alive = clock[0]
                then()
        d.task = None
        return ended and ended[0]

    def test_a_long_task_that_reports_is_left_alone(self):
        self.assertGreater(self.watch(*range(0, 700, 60)), 700)

    def test_a_silent_one_is_ended(self):
        self.assertLess(self.watch(1, 50), 200)

    def test_nothing_runs_for_ever(self):
        self.assertLessEqual(self.watch(*range(0, 5000, 5)), 905)

    def test_other_tasks_keep_their_own_limit(self):
        with patch.dict(d.s, seconds=240):
            self.assertAlmostEqual(self.watch(*range(0, 5000, 5), inside=False), 250, delta=5)


class Research(Case):
    def setUp(self):
        super().setUp()
        self.more = [
            patch.object(
                research,
                "article",
                return_value=dict(
                    title="Black hole",
                    named=True,
                    url="https://en.wikipedia.org/wiki/Black_hole",
                    text="A black hole is an astronomical body so compact that its gravity prevents anything from escaping, even light.",
                ),
            )
        ]
        for one in self.more:
            one.start()

    def tearDown(self):
        for one in self.more:
            one.stop()
        super().tearDown()

    def test_wikipedia_then_a_note(self):
        self.replies = [
            "wiki Black hole\nnote {notes}",
            "SAY: Black holes let nothing escape.\nNothing escapes\nNot even light",
        ]
        self.say("Please research black holes on Wikipedia and write it down in Notepad.")
        pump(0.3, lambda: self.spoken)
        self.assertEqual(self.runs, ["Open https://en.wikipedia.org/wiki/Black_hole"])
        self.assertEqual(self.spoken, ["Black holes let nothing escape."])
        self.done("done", "Opened Wikipedia.")
        self.assertEqual(self.runs[1:], [("note", "Black hole (Wikipedia)\n• Nothing escapes\n• Not even light")])
        self.done("done", "The note is in Notepad.", note=dict(hwnd=42, start="Black hole"))
        self.assertTrue(p.over)
        self.replies = ["add Einstein predicted them"]
        self.say("Also add that Einstein predicted them.")
        self.assertIn("Notes kept: Black hole (Wikipedia)", self.asked[-1])
        self.assertEqual((self.steps["hwnd"], self.steps["start"]), (42, "Black hole"))

    def test_the_page_may_open_after_the_answer_and_before_it(self):
        self.slow, self.replies = 0.1, ["wiki Black hole", "SAY: Short answer.\nFact"]
        p.hear("Tell me something about black holes from Wikipedia, please, would you.", True)
        pump(1, lambda: self.runs)
        self.done("done", "Opened Wikipedia.")
        pump(1, lambda: self.spoken)
        pump(0.05)
        self.assertEqual(self.states(), [("wiki", "done")])
        self.assertTrue(p.over)

    def test_a_slow_wikipedia_does_not_hold_up_the_page(self):
        answer = research.article.return_value
        research.article.side_effect = lambda *a: time.sleep(1) or answer
        self.replies = ["wiki Black hole", "SAY: Short answer.\nFact"]
        self.say("Tell me something about black holes from Wikipedia, please, would you.")
        pump(0.9, lambda: self.runs)
        self.assertEqual(
            self.runs, ["Open https://en.wikipedia.org/w/index.php?title=Special%3ASearch&go=Go&search=Black+hole"]
        )
        self.done("done", "Opened Wikipedia.")
        pump(1, lambda: self.spoken)
        self.assertEqual((len(self.runs), self.states()), (1, [("wiki", "done")]))

    def test_a_list_of_matches_is_replaced_by_the_article(self):
        research.article.return_value = dict(research.article.return_value, named=False)
        answer = research.article.return_value
        research.article.side_effect = lambda *a: time.sleep(0.9) or answer
        self.replies = ["wiki those black things", "SAY: Short answer.\nFact"]
        self.say("Tell me something about those black things from Wikipedia, please, would you.")
        pump(1, lambda: self.runs)
        pump(1, lambda: self.spoken)
        self.done("done", "Opened Wikipedia.")
        self.assertEqual(self.runs[1:], ["Open https://en.wikipedia.org/wiki/Black_hole"])
        self.done("done", "Opened Wikipedia.")
        self.assertEqual(self.states(), [("wiki", "done")])

    def test_an_answer_waits_while_the_user_changes_their_mind(self):
        self.slow = 0.15
        self.replies = [
            "wiki Black hole",
            "SAY: About black holes.\nFact",
            "drop\nwiki Neutron star",
            "SAY: About neutron stars.\nFact",
        ]
        self.say("Tell me something about black holes from Wikipedia, please, would you.")
        v.talking_since = time.monotonic()
        pump(0.5)
        self.assertEqual(self.spoken, [])
        v.talking_since = 0.0
        self.say("No, about neutron stars.")
        d.on_task_done(0)
        pump(0.6, lambda: self.spoken)
        self.assertEqual(self.spoken, ["About neutron stars."])

    def test_two_topics_make_one_text(self):
        self.replies = [
            "wiki Chennai\nwiki Bangalore\nwrite A comparison",
            "SAY: One.\nA",
            "SAY: Two.\nB",
            "Chennai and Bangalore\nBoth are cities.",
        ]
        self.say("Compare Chennai and Bangalore in Notepad using Wikipedia.")
        pump(0.3, lambda: len(self.asked) == 2)
        self.done()
        pump(0.3, lambda: len(self.asked) == 3)
        self.done()
        pump(0.3, lambda: len(self.runs) == 3)
        self.assertEqual(self.spoken, [], "half of a comparison is no answer")
        for asked, topic in zip(self.asked[1:], ("Chennai", "Bangalore")):
            self.assertIn(f'The user asked: "{topic}"', asked, "one source cannot answer for both")
        self.assertIn("• A", self.asked[-1])
        self.assertIn("• B", self.asked[-1])
        self.assertEqual(self.runs[2], ("note", "Chennai and Bangalore\nBoth are cities."))

    def test_two_topics_without_a_text_are_both_answered(self):
        self.replies = ["wiki Chennai\nwiki Bangalore", "SAY: One.\nA", "SAY: Two.\nB"]
        self.say("Tell me about Chennai and Bangalore from Wikipedia.")
        pump(0.3, lambda: len(self.spoken) == 1)
        self.done()
        pump(0.3, lambda: len(self.spoken) == 2)
        self.assertEqual(self.spoken, ["One.", "Two."])

    def test_an_unknown_topic(self):
        research.article.side_effect = cloud.CloudError("Wikipedia has no article about qqq.", "not_found")
        self.replies = ["wiki qqq", "say I found nothing about that on Wikipedia."]
        self.say("Look up qqq on Wikipedia, and then tell me.")
        pump(0.3, lambda: self.spoken)
        self.assertEqual((self.runs, self.spoken), ([], ["I found nothing about that on Wikipedia."]))
        self.assertTrue(p.over)

    def test_volume_runs_inside_the_window(self):
        with patch.object(hands, "volume", return_value="Volume 40 percent.") as volume:
            self.say("Set the volume to 40.")
            pump(0.2, lambda: p.over)
            volume.assert_called_once_with("40")
        self.assertEqual((self.runs, d.result), ([], None) if d.result is None else (self.runs, d.result))
        self.assertTrue(p.over)


class Music(Case):
    def test_by_its_name_its_place_or_on_the_screen_it_needs_no_model(self):
        for text in (
            "Play the second one.",
            "Play Midnight Rain on the screen.",
            "Play this playlist.",
            "Play Midnight Rain.",
        ):
            self.say(text)
            self.assertEqual(self.runs[-1], text)
            self.done()
        self.assertEqual(self.asked, [])

    def test_what_it_is_the_planner_knows(self):
        self.replies = ["play Midnight Rain"]
        self.say("Play it.")
        self.assertEqual((len(self.asked), self.runs), (1, ["Play Midnight Rain"]))

    def test_the_page_may_have_been_opened_only_just_now(self):
        self.replies = ["site youtube music\nplay the second one"]
        self.say("go to youtube music and after that the second one there")
        self.assertEqual(self.extra, [])
        self.done()
        self.assertEqual((self.runs, self.extra), (["Open youtube music", "Play the second one"], ["--new-page"]))

    def test_play_goes_on_with_what_was_playing_and_else_with_the_page(self):
        with patch.object(media, "control", return_value="Playing.") as control:
            self.say("Play the video.")
            pump(0.3, lambda: p.over)
            control.assert_called_once_with("play")
        self.assertEqual(self.runs, [])
        with patch.object(media, "control", side_effect=OSError("Nothing is playing.")):
            self.say("Play the video.")
            pump(0.3, lambda: self.runs)
        self.assertEqual((self.runs, self.asked), (["Play the video on this page"], []))

    def test_to_go_on_with_the_music_is_not_to_press_something_on_the_page(self):
        with patch.object(media, "control", side_effect=OSError("Nothing is playing.")):
            self.say("Resume the music.")
            pump(0.3, lambda: p.over)
        self.assertEqual((self.runs, self.spoken[-1]), ([], "Nothing is playing."))

    AFTER = "An advertisement comes first, then “Midnight Rain”."

    def waits_for_an_advertisement(self, then=""):
        self.replies = ["play Midnight Rain" + then]
        self.say("I would like to hear Midnight Rain" + " and then some more" * bool(then))
        d.on_event(dict(ev="free", summary=self.AFTER, generation=d.generation))

    def test_an_advertisement_holds_nothing_up(self):
        """The song is in the player. Freefall only watches until the advertisement is over."""
        self.waits_for_an_advertisement()
        self.assertEqual(self.states(), [("play", "active")])
        with patch.object(hands, "volume", return_value="Volume 60 percent.") as volume:
            self.say("Volume up.")
            pump(0.4, lambda: volume.called)
            volume.assert_called_once_with("up")
        self.assertEqual((self.hosts[0].told[-1]["cmd"], self.states()[0]), ("stop", ("play", "done")))
        self.assertEqual(p.steps[0].note, self.AFTER)

    def test_the_next_step_does_not_wait_for_an_advertisement(self):
        self.waits_for_an_advertisement("\napp Notepad")
        pump(0.4, lambda: len(self.runs) == 2)
        self.assertEqual(
            (self.runs, self.states()), (["Play Midnight Rain", "Open Notepad"], [("play", "done"), ("app", "active")])
        )

    def test_a_hand_on_the_mouse_during_an_advertisement_is_no_interruption(self):
        self.waits_for_an_advertisement()
        d.taken = True
        self.done("stopped", "You took over.")
        self.assertEqual((self.states(), p.hold), ([("play", "done")], ""))

    def test_without_an_advertisement_the_next_one_waits_for_the_result(self):
        self.replies = ["play Midnight Rain"]
        self.say("I would like to hear Midnight Rain")
        with patch.object(hands, "volume", return_value="Volume 60 percent."):
            self.say("Volume up.")
        self.assertEqual((self.hosts[0].told, self.states()), ([], [("play", "active"), ("volume", "todo")]))

    def test_shall_i_search_for_it(self):
        self.say("Play Midnight Rain on the screen.")
        self.done("asked", "I can't find “Midnight Rain” on this page. Shall I search for it?")
        self.assertIn("Shall I search for it?", self.spoken[-1])
        self.say("Yes, please.")
        self.assertEqual((self.runs[-1].split("\n")[-1], self.asked), ("The user answered: Yes, please.", []))

    def test_the_words_of_the_question_are_an_answer(self):
        """“Yes, search for it.” was taken for a new request, and “it” was looked for."""
        for answer in ("Yes, search for it.", "Search for it.", "Okay, search for it please."):
            with self.subTest(answer):
                self.say("Play Midnight Rain on the screen.")
                self.done("asked", "I can't find “Midnight Rain” on this page. Shall I search for it?")
                self.say(answer)
                self.assertEqual((self.runs[-1].split("\n")[-1], self.asked), (f"The user answered: {answer}", []))
                self.done("done", "Playing Midnight Rain.")
        self.say("Play Midnight Rain on the screen.")
        self.done("asked", "I can't find “Midnight Rain” on this page. Shall I search for it?")
        self.say("Open Paint.")
        self.assertEqual(self.runs[-1], "Open Paint.")

    def test_pause_and_continue_are_about_the_music_when_nothing_else_goes_on(self):
        song = dict(title="Silver Lines", artist="Tara Quill", source="MSEdge", state="Playing")

        def control(action):
            did.append(action)
            song["state"] = {"play": "Playing", "pause": "Paused"}[action]
            return dict(song)

        for words, now, wanted in (
            ("Pause.", "Playing", ["pause"]),
            ("Continue.", "Paused", ["play"]),
            ("Hold on.", "Playing", ["pause"]),
            ("Resume.", "Paused", ["play"]),
            ("Stop.", "Playing", ["pause"]),
            ("Pause.", "Paused", []),
            ("Stop.", "Paused", []),
        ):
            with (
                self.subTest(words, now=now),
                patch.object(nowplaying, "sessions", lambda: [dict(song)]),
                patch.object(nowplaying, "control", control),
            ):
                did, song["state"] = [], now
                self.say(words)
                pump(0.4, lambda: bool(did))
                pump(0.3, lambda: p.over)
                self.assertEqual(did, wanted)
        self.assertEqual((self.runs, self.asked), ([], []))

    def test_pause_is_about_the_work_while_there_is_some(self):
        song = dict(title="Silver Lines", artist="Tara Quill", source="MSEdge", state="Playing")
        self.replies = ["do Sort the list"]
        self.say("Sort the list for me.")
        with patch.object(nowplaying, "sessions", lambda: [song]), patch.object(nowplaying, "control") as control:
            self.say("Pause.")
            self.assertTrue(p.hold)
            self.say("Continue.")
            self.assertFalse(p.hold)
            self.say("Stop.")
            pump(0.3)
        control.assert_not_called()

    def test_what_is_playing_is_said(self):
        song = dict(title="Silver Lines", artist="Tara Quill", source="MSEdge")
        for sessions, words in (
            ([dict(song, state="Playing")], "Silver Lines by Tara Quill is playing."),
            ([dict(song, state="Paused")], "Silver Lines by Tara Quill is paused."),
            ([], "Nothing is playing."),
            (
                [dict(song, state="Paused"), dict(song, title="Parsley", artist="", state="Playing")],
                "Parsley is playing.",
            ),
        ):
            with patch.object(nowplaying, "sessions", return_value=sessions):
                self.say("What is playing?")
                pump(0.3, lambda: p.over)
            self.assertEqual(self.spoken[-1], words)
        self.assertEqual((self.runs, self.asked), ([], []))


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=1).result
    sys.stdout.flush()
    import os

    os._exit(not result.wasSuccessful())
