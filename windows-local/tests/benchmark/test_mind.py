"""Spoken requests to steps: the fixed commands, the reading of the model's lines, and the guard. No network.

app/brain/python/python.exe -B tests/benchmark/test_mind.py
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ffdrive import mind
from ffdrive.mind import Step


def flat(steps):
    return [(s.kind, s.arg) for s in steps]


class Reading(unittest.TestCase):
    def read(self, text, said=""):
        return flat(mind.parse(text, said).steps)

    def test_one_step_per_line(self):
        reply = mind.parse("drop\nwiki Neutron star\nnote {notes}")
        self.assertTrue(reply.drop)
        self.assertEqual(flat(reply.steps), [("wiki", "Neutron star"), ("note", "{notes}")])

    def test_a_note_over_several_lines_stays_one_note(self):
        want = [("note", "Buy milk\nCall the plumber\nPay the rent")]
        self.assertEqual(self.read("note Buy milk\\nCall the plumber\\nPay the rent"), want)
        self.assertEqual(self.read("note Buy milk\nCall the plumber\nPay the rent"), want)
        self.assertEqual(
            self.read("note Shopping:\n- Milk\n- Read the label\n- Play cards"),
            [("note", "Shopping:\n- Milk\n- Read the label\n- Play cards")],
        )
        self.assertEqual(self.read("add Eggs\nAdd bread"), [("add", "Eggs\nbread")])
        self.assertEqual(
            self.read("note Dear team,\n\nThe report is ready.\n\nThanks\nwindow maximize"),
            [("note", "Dear team,\n\nThe report is ready.\n\nThanks"), ("window", "maximize")],
        )

    def test_listed_or_joined_lines(self):
        self.assertEqual(self.read("1. app Edge\n2) tab new"), [("app", "Edge"), ("tab", "new")])
        self.assertEqual(self.read("app Notepad / wait"), [("app", "Notepad")])
        self.assertTrue(mind.parse("app Notepad / wait").wait)
        self.assertEqual(self.read("search google: laptops / tablets"), [("search", "google: laptops / tablets")])
        self.assertEqual(self.read("web QUESTION: history of Chennai"), [("web", "history of Chennai")])

    def test_unknown_lines_are_never_run(self):
        self.assertEqual(
            self.read("app Notepad\npowershell rm -rf /\nscroll sideways\npress win+r\nvolume loud"),
            [("app", "Notepad")],
        )
        self.assertEqual(
            self.read("I could not understand that request."), [("say", "I could not understand that request.")]
        )
        self.assertTrue(mind.parse("none").ignore)

    def test_keys(self):
        for text, want in (
            ("enter", "enter"),
            ("the Enter key", "enter"),
            ("Ctrl + S", "ctrl+s"),
            ("control s", "ctrl+s"),
            ("control and z", "ctrl+z"),
            ("page down", "pagedown"),
            ("ctrl++", "ctrl+plus"),
            ("f5", "f5"),
            ("alt+f4", None),
            ("win+r", None),
            ("ctrl+alt+delete", None),
            ("ctrl+w", None),
            ("the button", None),
            ("shift tab", "shift+tab"),
            ("control shift right arrow", "ctrl+shift+right"),
            ("arrow down", "down"),
            ("alt down", "alt+down"),
            ("windows d", "win+d"),
            ("f twelve", "f12"),
            ("control one", "ctrl+1"),
            ("shift+delete", None),
            ("control comma", "ctrl+comma"),
            ("down five times", "down x5"),
            ("shift right 3 times", "shift+right x3"),
            ("tab twice", "tab x2"),
            ("down 500 times", None),
            ("windows shift s", "win+shift+s"),
            ("windows l", None),
            ("hello", None),
            ("s", "s"),
        ):
            self.assertEqual(mind.keys(text), want, text)

    def test_the_users_own_words_may_press_more_than_the_model(self):
        for text, want in (
            ("alt f4", "alt+f4"),
            ("control w", "ctrl+w"),
            ("shift delete", "shift+delete"),
            ("windows p", "win+p"),
            ("windows r", None),
            ("windows x", None),
            ("windows l", None),
            ("control alt x", None),
            ("control alt delete", None),
        ):
            self.assertEqual(mind.keys(text, own=True), want, text)
        self.assertEqual(flat(mind.quick("press control w")), [("press", "ctrl+w")])
        self.assertEqual(flat(mind.quick("press the down arrow five times")), [("press", "down x5")])
        self.assertEqual(self.read("press ctrl+w"), [])


class Guard(unittest.TestCase):
    """Sending, paying and deleting must reach the path that asks first."""

    def test_enter_the_user_did_not_ask_for(self):
        got = mind.parse("click Kaveen Anna\ntype hello\npress enter", "message hello to Kaveen Anna").steps
        self.assertEqual(flat(got), [("do", "message hello to Kaveen Anna")])
        got = mind.parse("app Notepad\ntype hello\npress enter", "open notepad type hello and press enter").steps
        self.assertEqual(flat(got)[-1], ("press", "enter"))

    def test_a_message_is_not_typed_twice(self):
        got = mind.parse(
            'click Kaveen Anna\ntype I will be late\ndo Send "I will be late" to Kaveen Anna',
            "tell kaveen anna i will be late",
        ).steps
        self.assertEqual(flat(got), [("click", "Kaveen Anna"), ("do", 'Send "I will be late" to Kaveen Anna')])

    def test_what_only_a_task_can_see_is_looked_up(self):
        for reply, said, looks in (
            (
                "say I can’t tell from the current window. Which travel mug do you mean?",
                "What does the travel mug cost?",
                True,
            ),
            ("ask I cannot see your screen, what is it?", "What does this page say?", True),
            ("say A mug costs about ten euros.", "What does a mug cost?", False),
            ("say I can't help with that.", "Tell me something about the page", False),
            ("say I can't see the screen.", "Hello there", False),
        ):
            self.assertEqual([s.kind for s in mind.look(mind.parse(reply, said), said).steps] == ["do"], looks, reply)

    def test_the_work_in_an_app_is_not_left_out(self):
        for reply, said, more in (
            (
                "app Calculator",
                "Add up 120, 45, and 19 in the calculator.",
                ["Add up 120, 45, and 19 in the calculator."],
            ),
            ("app Calculator", "Open the calculator.", []),
            ("app Notepad", "Open Notepad. Tomorrow it will be sunny in the south.", []),
            ("app Notepad", "Don't write that, open Notepad instead.", []),
            ("app Notepad\nnote milk", "Open Notepad and write milk and eggs", []),
            ("app Notepad\nwait", "Open Notepad and write a note about", []),
            ("window Settings", "Move over to the Settings", []),
            ("window close\nwindow maximize", "Close this window and set the next one to full screen", []),
            ("app Notepad", "Open Notepad, I want to write a letter to my mum", []),
            ("app Notepad", "Open Notepad and I will write him the message later", []),
        ):
            got = mind.rest(mind.parse(reply, said), said).steps
            self.assertEqual([s.arg for s in got if s.kind == "do"], more, said)

    def test_a_radio_is_not_handed_on(self):
        for said, task, kept in (
            (
                "Add pasta to the groceries list. Rain in the north and wind at the coast.",
                "Add pasta to the groceries list",
                "Add pasta to the groceries list.",
            ),
            (
                "Create an event called Lunch. It is on Friday at noon.",
                "Create an event called Lunch on Friday at noon",
                None,
            ),
            ("Add milk. Also add bread please.", "Add milk", None),
            ("Write to Asha. The parcel is here now.", "Write to Asha that the parcel is here", None),
            ("Add tea to the list. Not on Groceries.", "Add tea to the list", None),
            (
                "Delete the old files in Downloads. Everything except the photos.",
                "Delete the old files in Downloads",
                None,
            ),
            ("Send the report to Tom. The one from work.", "Send the report to Tom", None),
            ("Print the report. Only the first page please.", "Print the report", None),
            ("Look for headphones. Nothing over thirty euros please.", "Look for headphones", None),
            ("Clear my downloads. The tax papers have to stay there.", "Clear my downloads", None),
            ("Empty the shopping list. Keep the milk on it.", "Empty the shopping list", None),
            (
                "Move the old mails to the archive. Those from my bank should stay.",
                "Move the old mails to the archive",
                None,
            ),
            ("Book a table for tonight. We are four people.", "Book a table for tonight", None),
        ):
            self.assertEqual(mind.own(said, task), kept or said, said)

    def test_nobody_said_not_to_send_it(self):
        task = "do Open the chat with Asha and write “I am late.” Do not send it."
        self.assertEqual(
            mind.sending(mind.parse(task).steps, "Open the chat with Asha and write that I am late.")[0].arg,
            "Open the chat with Asha and write “I am late.”",
        )
        for whole in (
            'do Send "Don\'t send the file today" to Asha',
            "do Tell Asha: don't send the file",
            'do Send "Please do not send it." to Asha',
        ):
            self.assertEqual(
                "do " + mind.sending(mind.parse(whole).steps, "Tell Asha she must not send the file")[0].arg, whole
            )
            self.assertEqual("do " + mind.sending(mind.parse(whole).steps, "Tell Asha to keep the file")[0].arg, whole)
        for said in (
            "Write to Asha that I am late but don't send it",
            "Write a draft to Asha that I am late",
            "Write to Asha that I am late, let me check it first",
            "Schreib Asha, aber schick es nicht ab",
        ):
            self.assertIn("Do not send it", mind.sending(mind.parse(task).steps, said)[0].arg)

    def test_sensitive_buttons(self):
        for known, kept in (
            ("Open the chat with Mina instead.", 1),
            ("Open WhatsApp and then Mina", 2),
            ("open whats app and mina", 2),
            ("Open What's App and open Mina", 2),
            ("Open what’s up and Mina", 2),
            ("Open Mina on whats", 2),
            ("Open whatsup, Mina", 2),
            ("Open Mina\nOpen windows: WhatsApp", 2),
        ):
            self.assertEqual(len(mind.unasked(mind.parse("site whatsapp\nclick Mina").steps, known)), kept, known)
        self.assertEqual(len(mind.unasked(mind.parse("site youtube\nclick Mina").steps, "Open Mina")), 2)
        got = mind.parse("site whatsapp\nclick Send", "open whatsapp and send it").steps
        self.assertEqual(flat(got), [("site", "whatsapp"), ("do", "open whatsapp and send it")])
        got = mind.parse("press delete", "get rid of this file").steps
        self.assertEqual(flat(got), [("do", "get rid of this file")])


class Quick(unittest.TestCase):
    def test_plain_commands_need_no_model(self):
        for said, want in (
            ("Undo that.", ("press", "ctrl+z")),
            ("please copy this", ("press", "ctrl+c")),
            ("select all", ("press", "ctrl+a")),
            ("Press enter", ("press", "enter")),
            ("press control s please", ("press", "ctrl+s")),
            ("refresh the page", ("press", "f5")),
            ("volume up", ("volume", "up")),
            ("set the volume to 40 percent", ("volume", "40")),
            ("mute", ("volume", "mute")),
            ("pause the music", ("media", "pause")),
            ("next song", ("media", "next")),
            ("type hello world", ("type", "hello world")),
            ("Please research about black holes on the Wikipedia.", ("wiki", "black holes")),
            ("tell me about Chennai from wikipedia", ("wiki", "Chennai")),
            ("read about Mars on wikipedia", ("wiki", "Mars")),
            ("What is playing?", ("media", "what")),
            ("What's playing right now?", ("media", "what")),
            ("What song is this?", ("media", "what")),
            ("Which song is playing", ("media", "what")),
            ("What is this song called?", ("media", "what")),
            ("What's the name of this song?", ("media", "what")),
            ("Who is singing this?", ("media", "what")),
            ("What am I listening to?", ("media", "what")),
            ("skip this song", ("media", "next")),
            ("Next song please", ("media", "next")),
            ("play the video", ("media", "play")),
            ("pause the video", ("media", "pause")),
            ("Play.", ("media", "play")),
            ("Go on with the music.", ("media", "play")),
            ("Carry on with the song", ("media", "play")),
            ("Keep playing", ("media", "play")),
            ("Start the music again", ("media", "play")),
            ("Turn off the music", ("media", "pause")),
            ("Skip the song", ("media", "next")),
            ("Skip to the next song", ("media", "next")),
            ("Go to the next track", ("media", "next")),
            ("Go back to the previous song", ("media", "previous")),
        ):
            got = mind.quick(said)
            self.assertIsNotNone(got, said)
            self.assertEqual(flat(got), [want], said)

    def test_anything_else_is_left_to_the_model(self):
        for said in (
            "write a poem about rain",
            "type hello and press enter",
            "press the send button",
            "pause",
            "copy the first line to notepad",
            "research black holes on wikipedia and note the main points",
            "write down buy milk",
            "volume of a sphere",
            "undo the last three changes in the settings",
            "write this in notepad",
            "next",
            "what song did Tara Quill write",
            "what is this",
            "what is playing at the cinema",
            "play it again",
            "play a game",
            "go on with the report",
            "go to the next page",
        ):
            self.assertIsNone(mind.quick(said), said)


class Bare(unittest.TestCase):
    def test_it_is_to_stop_however_they_say_it(self):
        for said in (
            "Okay fine stop.",
            "Okay okay enough",
            "No no stop",
            "that is enough",
            "wait stop",
            "ஸ்டாப்",
            "போதும்",
            "Stop stop it please",
        ):
            self.assertIn(mind.bare(said), mind.STOP, said)
        for said in (
            "Don't stop",
            "stop the music",
            "stop there",
            "Good enough",
            "enough of this song",
            "stop listening",
            "scroll down okay stop",
            "when should I stop",
        ):
            self.assertNotIn(mind.bare(said), mind.STOP, said)

    def test_as_the_ear_writes_it(self):
        """All of these are from the user's own log."""
        for said, want in (
            ("Set volume 270%.", ("volume", "70")),
            ("volume 250", ("volume", "50")),
            ("set volume to 70", ("volume", "70")),
            ("Pass this song", ("media", "pause")),
            ("I said pass the song.", ("media", "pause")),
            ("Post YouTube", ("media", "pause")),
            *(
                (said, ("run", "open new tab"))
                for said in (
                    "Open UTAB",
                    "Open your tap",
                    "Open your tablet.",
                    "Open Newton",
                    "OpenAI Utah",
                    "Can you open new tab?",
                )
            ),
        ):
            self.assertEqual([(step.kind, step.arg) for step in mind.obvious(said) or ()], [want], said)
        for said in ("pass the salt", "post the video on Instagram", "open the tap water", "pass me the file"):
            self.assertIsNone(mind.obvious(said), said)

    def test_all_tabs_but_one(self):
        from ffdrive.window_actions import plan

        for said, keep in (
            ("Just close all the tab except YouTube Music.", "youtube music"),
            ("Keep only YouTube music and then remove all the tests.", "youtube music"),
            ("YouTube music மட்டும் வச்சுட்டு எல்லா tab-ஐயும் remove பண்ணிடு", "youtube music"),
            ("close all other tabs", ""),
            ("close all tabs except this one", ""),
            ("Gmail தவிர எல்லா tab-உம் close பண்ணு", "gmail"),
        ):
            self.assertEqual([(op.kind, op.arg) for op in plan(said) or ()], [("close_others", keep)], said)
            self.assertTrue(mind.obvious(said), said)
        for said in (
            "close all tabs",
            "close all tabs except mail and calendar",
            "keep the light on and close the door",
            "delete all pages but the first one",
        ):
            self.assertFalse([op for op in plan(said) or () if op.kind == "close_others"], said)

    def test_roll_is_how_scroll_is_heard(self):
        for said, where in (
            ("Roll down", "scroll down"),
            ("roll up", "scroll up"),
            ("Wait wait scroll down.", "scroll down."),
            ("Role down a little", "scroll down a little"),
        ):
            self.assertEqual([step.arg for step in mind.obvious(said) or ()], [where], said)
        for said in ("roll the dice", "Rolls Royce", "enroll me", "what is the role of the president"):
            self.assertIsNone(mind.obvious(said), said)

    def test_a_word_that_is_called_out_again_and_again_is_that_word(self):
        for said, word in (
            ("Stop. Stop. Stop.", "stop"),
            ("Stop stop stop stop!", "stop"),
            ("No, no, no.", "no"),
            ("Yes, yes, yes!", "yes"),
            ("Wait, wait, wait.", "wait"),
            ("Stop it! Stop it!", "stop it"),
            ("Freefall, stop, stop, stop.", "stop"),
        ):
            self.assertEqual(mind.bare(said), word)

    def test_a_name_that_is_a_repetition_stays(self):
        for said, words in (
            ("Naatu Naatu", "naatu naatu"),
            ("Play Yeah Yeah Yeah", "play yeah yeah yeah"),
            ("No stop", "no stop"),
            ("Go back. Go back.", "go back go back"),
        ):
            self.assertEqual(mind.bare(said), words)


class Openings(unittest.TestCase):
    """What is opened while the rest of the sentence is still being said."""

    def setUp(self):
        from ffdrive import launcher

        old, launcher._start_apps = launcher._start_apps, {"settings": "x", "paint 3d": "x"}
        self.addCleanup(setattr, launcher, "_start_apps", old)

    def test_a_name_counts_once_it_cannot_become_another_one(self):
        for said, paused, over, want in (
            ("Open YouTube", False, False, ""),
            ("Open YouTube", True, False, ""),
            ("Open YouTube", False, True, "youtube"),
            ("Open YouTube Music and.", False, False, "youtube music"),
            ("Open Excel", False, False, ""),
            ("Open Excel", True, False, "excel"),
            ("Open Paint", True, False, ""),
            ("Can you open Notepad, write", False, False, "notepad"),
        ):
            self.assertEqual(mind.opening(said, over, paused), want, (said, paused, over))

    def test_nothing_else_opens_anything(self):
        for said in (
            "Don't open YouTube and",
            "I will open YouTube and then",
            "Open the chat with Asha and",
            "Open PowerShell and",
            "Open the browser and",
            "Open YouTube on my phone and",
            "",
        ):
            self.assertEqual(mind.opening(said, True, True), "", said)

    def test_whether_that_is_all(self):
        self.assertTrue(mind.only_opens("open YouTube please"))
        self.assertFalse(mind.only_opens("Open YouTube and play a song"))


class Commands(unittest.TestCase):
    def test_steps_as_ordinary_requests(self):
        for step, want in (
            (("app", "Notepad"), "Open Notepad"),
            (("search", "youtube: lofi beats"), "Search youtube for lofi beats"),
            (("search", "amazon: headphones"), "Search google for headphones amazon"),
            (("search", "laptops"), "Search google for laptops"),
            (("scroll", "bottom"), "Scroll to the bottom"),
            (("window", "minimize"), "Minimize this window"),
            (("window", "close Notepad"), "Close Notepad"),
            (("window", "Notepad"), "Switch to Notepad"),
            (("window", "snap left"), "Snap this window to the left"),
            (("window", "desktop"), "Show desktop"),
            (("tab", "next"), "Next tab"),
            (("tab", "WhatsApp"), "Switch to the WhatsApp tab"),
            (("tab", "back"), "Go back"),
            (("click", "Kaveen Anna"), "Click Kaveen Anna"),
            (("do", "Send hi to Asha"), "Send hi to Asha"),
        ):
            self.assertEqual(mind.command(Step(*step)), want)
        self.assertIsNone(mind.command(Step("tab", "reload")))
        self.assertIsNone(mind.command(Step("note", "x")))

    def test_the_context_holds_no_note_text_in_full(self):
        text = mind.context("add eggs", plan=[Step("note", "secret " * 100, "done")], front="Notepad", now="now")
        self.assertLess(len(text), 400)


if __name__ == "__main__":
    unittest.main()
