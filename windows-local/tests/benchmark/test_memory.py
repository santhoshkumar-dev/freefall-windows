"""What the user wants kept: facts, own commands and own words. They ask for it, hear what is kept, and can take it back.

The window class is real, the file lies in a temporary folder. Microphone, task process and model are stand-ins.

  python -B tests/benchmark/test_memory.py
"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import test_hooks as H
from ffdesk import continuous
from ffdesk.remember import Remember, yours
from ffdrive import memory

d, p, v, pump = H.d, H.p, H.v, H.pump
OPEN = continuous.Continuous.open  # the tests of the listener replace it


class Ways(unittest.TestCase):
    """In which language Freefall writes is a setting, and no fact about somebody."""

    def test_one_sentence_changes_nothing_for_good(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(memory, "FILE", Path(folder) / "memory.json"):
            for text in (
                "They want replies written in English, not Tanglish.",
                "They want replies written in Tanglish (Tamil in Latin letters).",
                "The user prefers messages in Hinglish",
                "They want answers in Tamil",
            ):
                self.assertEqual(memory.add("fact", text), memory.SETTING, text)
                self.assertEqual(memory.add("learned", text), memory.SETTING, text)
            for text in (
                "Their name is Omar",
                "They speak Tamil",
                "Asha wants messages in English",
                "They like English films",
                "They teach English in a school",
            ):
                self.assertEqual(memory.add("fact", text), "", text)
            self.assertEqual(len(memory.load()["facts"]), 5)

    def test_what_was_kept_before_goes_away(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(memory, "FILE", Path(folder) / "memory.json"):
            memory._write(
                memory.FILE,
                json.dumps(
                    dict(
                        facts=["Their name is Omar", "They want replies written in English, not Tanglish"],
                        commands={},
                        learned=[],
                    )
                ),
            )
            self.assertEqual(memory.tidy(), ["They want replies written in English, not Tanglish"])
            self.assertEqual(memory.load()["facts"], ["Their name is Omar"])
            self.assertEqual(memory.tidy(), [])


class Store(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        at = Path(self.folder.name) / "new"
        for name, file in (("FILE", "memory.json"), ("WORDS", "words.txt")):
            one = patch.object(memory, name, at / file)
            one.start()
            self.addCleanup(one.stop)
        super().setUp()


class Kept(Store):
    def test_what_was_told_is_still_there_after_a_restart(self):
        self.assertEqual(memory.load(), {"facts": [], "commands": {}, "learned": []})
        self.assertEqual(
            [
                memory.add("fact", "my doctor is Dr. Rao"),
                memory.add("command", "Good morning!", "open mail"),
                memory.add("word", "Kaveen"),
            ],
            ["", "", ""],
        )
        self.assertEqual(
            memory.load(), {"facts": ["my doctor is Dr. Rao"], "commands": {"good morning": "open mail"}, "learned": []}
        )
        self.assertEqual(memory.words(), ["Kaveen"])
        self.assertEqual(memory.WORDS.read_text("utf-8").split(), ["Kaveen"], "the ear reads this file")

    def test_the_same_twice_is_kept_once(self):
        for text in ("my doctor is Dr. Rao", "I like tea", "My doctor is Dr Rao."):
            memory.add("fact", text)
        self.assertEqual(memory.load()["facts"], ["I like tea", "My doctor is Dr Rao"])
        memory.add("word", "Kaveen")
        memory.add("word", "kaveen")
        self.assertEqual(len(memory.words()), 1)

    def test_a_damaged_file_loses_nothing(self):
        memory.add("fact", "I like tea")
        for broken in (b"", b'{"facts": ["I li', b"[]", b"\xff\xfe\x00", b'{"facts": 7, "commands": []}'):
            memory.FILE.write_bytes(broken)
            self.assertEqual(memory.load()["facts"], ["I like tea"], broken)
        memory.add("fact", "I like cake")
        self.assertEqual(memory.load()["facts"], ["I like tea", "I like cake"])

    def test_a_file_that_cannot_be_read_is_not_overwritten(self):
        memory.add("fact", "I like tea")
        with patch.object(Path, "read_text", side_effect=PermissionError):
            self.assertEqual(memory.load()["facts"], [])
            self.assertTrue(memory.add("fact", "I like cake"))
        self.assertEqual(memory.load()["facts"], ["I like tea"])

    def test_forgotten_is_forgotten_everywhere_on_the_disk(self):
        memory.add("fact", "my doctor is Dr. Rao")
        memory.add("fact", "I like tea")
        memory.add("word", "Raovani")
        self.assertEqual(memory.drop("my doctor"), ["my doctor is Dr. Rao"])
        memory.drop("the word Raovani")
        for file in memory.FILE.parent.iterdir():
            self.assertNotIn("Rao", file.read_text("utf-8"), file.name)

    def test_only_what_was_named_is_forgotten(self):
        for text in ("my doctor is Dr. Rao", "my dentist is Dr. Mehta", "Kaveen is my brother"):
            memory.add("fact", text)
        memory.add("word", "Kaveen")
        self.assertEqual(memory.drop("my"), [])
        self.assertEqual(memory.drop("the doctor in Delhi"), [])
        self.assertEqual(memory.drop("the word Kaveen"), ["the word Kaveen"])
        self.assertEqual(len(memory.load()["facts"]), 3)
        self.assertEqual(memory.drop("that my dentist is Dr. Mehta"), ["my dentist is Dr. Mehta"])
        self.assertEqual(len(memory.drop("everything")), 2)

    def test_what_the_agent_notes_by_itself(self):
        self.assertEqual(memory.add("learned", "Listens to music on YouTube Music"), "")
        memory.add("fact", "my doctor is Dr. Rao")
        self.assertEqual(memory.add("learned", "My doctor is Dr Rao."), "", "the user has said so already")
        self.assertEqual(
            memory.load(),
            {"facts": ["my doctor is Dr. Rao"], "commands": {}, "learned": ["Listens to music on YouTube Music"]},
        )
        self.assertEqual(memory.known("play something"), ["my doctor is Dr. Rao", "Listens to music on YouTube Music"])
        self.assertTrue(memory.add("learned", "The PIN is 4 8 2 9 1 7"))
        for n in range(80):
            memory.add("learned", f"likes colour {n}")
        self.assertEqual(len(memory.load()["learned"]), memory.MOST_LEARNED)
        few = memory.known("Call my doctor", most=5)
        self.assertEqual((few[0], len(few), few[-1]), ("my doctor is Dr. Rao", 5, "likes colour 79"))
        self.assertEqual(memory.clear([("fact", "likes colour 79")]), ["likes colour 79"])
        self.assertNotIn("likes colour 79", memory.load()["learned"])

    def test_secrets_are_refused(self):
        for text in (
            "my password is tango",
            "my PIN is 4471",
            "the door code is 4471",
            "the door code is four four seven one",
            "the code for the gate is 4 7 1",
            "my card is 4111 1111 1111 1111",
            "my card is four one one one one one one one",
            "my one-time code is 482 913",
        ):
            self.assertTrue(memory.add("fact", text), text)
            self.assertTrue(memory.add("command", "good morning", "type " + text), text)
        self.assertTrue(memory.add("word", "482913"))
        self.assertEqual(memory.load(), {"facts": [], "commands": {}, "learned": []})
        for text in ("my daughter was born in 2011", "I live at 14 Lake Road", "I take two pills at eight"):
            self.assertEqual(memory.add("fact", text), "", text)

    def test_words_with_a_meaning_are_no_name_for_a_command(self):
        for phrase in ("stop", "Yes.", "no", "wait", "continue", "okay", "try again", "undo that", "", "!"):
            self.assertTrue(memory.add("command", phrase, "open mail"), phrase)
        for phrase in ("good morning", "lights", "my mail"):
            self.assertEqual(memory.add("command", phrase, "open mail"), "", phrase)

    def test_a_command_neither_answers_questions_nor_calls_another(self):
        self.assertTrue(memory.add("command", "banana", "yes"))
        self.assertTrue(memory.add("command", "banana", "Send it."))
        self.assertTrue(memory.add("command", "banana", "banana"))
        self.assertEqual(memory.add("command", "good morning", "open mail"), "")
        self.assertTrue(memory.add("command", "banana", "good morning"))

    def test_there_is_a_limit(self):
        self.assertTrue(memory.add("fact", "x " * 300))
        self.assertTrue(memory.add("word", "one two three four five six"))
        for n in range(memory.MOST_WORDS):
            self.assertEqual(memory.add("word", "Na" + chr(97 + n // 26) + chr(97 + n % 26)), "")
        self.assertTrue(memory.add("word", "Ravi"))

    def test_only_what_fits_the_request_is_given(self):
        for text in ("my doctor is Dr. Rao", "my wife is Priya", "I like tea", "my doctor's office opens at nine"):
            memory.add("fact", text)
        self.assertEqual(memory.lines("Open my mail."), [])
        self.assertEqual(
            memory.lines("Book a visit at the doctor's office"),
            ["my doctor's office opens at nine", "my doctor is Dr. Rao"],
        )
        self.assertEqual(
            memory.lines("Write to my doctors"),
            ["my doctor's office opens at nine", "my doctor is Dr. Rao"],
            "the newest first",
        )
        for n in range(20):
            memory.add("fact", f"my doctor said thing {'x' * 90} {n}")
        found = memory.lines("doctor")
        self.assertLessEqual(len(found), 8)
        self.assertLessEqual(sum(map(len, found)), 600)


class Case(Store, H.Case):
    def setUp(self):
        super().setUp()
        if not any(isinstance(ear, Remember) for ear in d.ears):
            d.ears.append(Remember(d))
        for ear in d.ears[1:]:
            ear.stop()


class Facts(Case):
    def test_remember_says_what_it_understood(self):
        self.hear("Remember that my doctor is Dr. Rao.")
        self.assertIn("your doctor is Dr. Rao", self.spoken[-1])
        self.assertIn("internet", self.spoken[-1], "the first time it says where it goes")
        self.hear("Please remember that I'm allergic to nuts.")
        self.assertEqual(self.spoken[-1], "Okay: you're allergic to nuts.")
        self.hear("Freefall, remember my sister is Asha.")
        self.assertEqual(memory.load()["facts"], ["my doctor is Dr. Rao", "I'm allergic to nuts", "my sister is Asha"])
        self.assertEqual((self.asked, self.runs), ([], []))

    def test_other_sentences_with_remember_and_forget_go_to_the_plan(self):
        self.replies = ["none"] * 20
        for text in (
            "Remember to buy milk tomorrow.",
            "I remember that evening.",
            "Do you remember the film?",
            "Remember this page.",
            "Remember that is important.",
            "Add the word milk to the list.",
            "Forget the wiki and open Paint instead.",
            "When I say something at home nobody ever listens to me.",
            "What do you know about black holes?",
        ):
            p.ignored, asked = 0, len(self.asked) + len(self.runs)
            self.say_all(text)
            self.assertEqual(len(self.asked) + len(self.runs), asked + 1, text)
        self.assertEqual(memory.load(), {"facts": [], "commands": {}, "learned": []})

    def say_all(self, text):
        self.hear(text)
        pump(0.3, lambda: not p.thinking)
        pump(0.03)

    def test_a_pause_in_the_middle_is_allowed(self):
        self.hear("Remember that.")
        self.assertTrue(self.spoken[-1].endswith("?"))
        self.hear("My doctor is Dr. Rao.")
        self.assertEqual(memory.load()["facts"], ["My doctor is Dr. Rao"])
        self.hear("When I say good morning.")
        self.hear("Open mail and calendar.")
        self.assertEqual(memory.load()["commands"], {"good morning": "Open mail and calendar"})
        self.hear("Add the word.")
        self.hear("Kaveen.")
        self.assertEqual(memory.words(), ["Kaveen"])

    def test_every_pause_in_one_sentence(self):
        for part in ("When I say", "Good night.", "Go to sleep."):
            self.hear(part)
        self.assertEqual((memory.load()["commands"], v.asleep), ({"good night": "Go to sleep"}, False))

    def test_another_command_instead_of_the_other_half(self):
        memory.add("fact", "I like tea")
        for half in ("Remember that.", "Add the word."):
            self.runs.clear()
            self.hear(half)
            self.hear("Open Paint.")
            self.assertEqual(self.runs, ["Open Paint."])
            self.done()
        self.hear("Remember that.")
        self.hear("Help.")
        self.assertIn("in your own words", self.spoken[-1])
        self.hear("Remember that.")
        self.hear("Forget that I like tea.")
        self.assertEqual((memory.load()["facts"], memory.words()), ([], []))

    def test_stop_ends_the_half_sentence(self):
        for end in ("Stop.", "No."):
            self.hear("Remember that.")
            self.hear(end)
            self.replies = ["none"]
            self.hear("The kettle is on.")
            pump(0.3, lambda: not p.thinking)
        self.assertEqual(memory.load()["facts"], [])

    def test_an_older_answer_to_the_same_is_named(self):
        self.hear("Remember that my doctor is Dr. Rao.")
        self.hear("Remember that my doctor is Dr. Mehta.")
        self.assertIn("your doctor is Dr. Rao", self.spoken[-1])
        self.assertEqual(len(memory.load()["facts"]), 2, "nothing is thrown away unasked")

    def test_a_secret_is_refused_aloud_and_kept_nowhere(self):
        self.hear("Remember that my password is tango seven.")
        self.assertIn("password", self.spoken[-1])
        self.assertNotIn("tango", self.spoken[-1])
        self.assertEqual(memory.load()["facts"], [])
        self.assertEqual(self.asked, [])

    def test_five_at_a_time(self):
        self.hear("What do you know about me?")
        self.assertIn("nothing", self.spoken[-1])
        for n in ("tea", "milk", "bread", "cheese", "soup", "rice"):
            memory.add("fact", f"I like {n}")
        memory.add("command", "good morning", "open mail")
        self.hear("What do you know about me?")
        for n in ("7 things", "You like tea", "You like soup", "read on"):
            self.assertIn(n, self.spoken[-1])
        self.assertNotIn("rice", self.spoken[-1])
        self.hear("Read on.")
        self.assertIn("rice", self.spoken[-1])
        self.assertIn("open mail", self.spoken[-1])
        self.assertNotIn("read on", self.spoken[-1])

    def test_a_question_about_one_thing(self):
        memory.add("fact", "my doctor is Dr. Rao")
        memory.add("fact", "I like tea")
        self.hear("What do you know about my doctor?")
        self.assertEqual(self.spoken[-1], "Your doctor is Dr. Rao.")

    def test_forget_names_what_goes(self):
        memory.add("fact", "my doctor is Dr. Rao")
        self.hear("Forget my doctor.")
        self.assertEqual(self.spoken[-1], "Forgotten: your doctor is Dr. Rao.")
        self.assertEqual(memory.load()["facts"], [])
        self.hear("Forget my doctor.")
        self.assertIn("nothing", self.spoken[-1])

    def test_a_loose_match_is_asked_about(self):
        memory.add("fact", "my doctor's name is Dr. Rao")
        self.hear("Forget my name.")
        self.assertIn("Your doctor's name is Dr. Rao", self.spoken[-1])
        self.assertTrue(self.spoken[-1].endswith("Shall I?"))
        self.hear("No.")
        self.assertEqual(len(memory.load()["facts"]), 1)
        self.hear("Forget everything about my doctor's name.")
        self.assertEqual(memory.load()["facts"], [])

    def test_several_at_once_only_after_a_question(self):
        for text in ("my doctor is Dr. Rao", "my doctor's office opens at nine"):
            memory.add("fact", text)
        self.hear("Forget my doctor.")
        self.assertTrue(self.spoken[-1].endswith("Shall I?"))
        self.assertIn("office opens at nine", self.spoken[-1])
        self.assertEqual(len(memory.load()["facts"]), 2)
        self.hear("Yes.")
        self.assertEqual(memory.load()["facts"], [])

    def test_a_long_question_still_ends_with_the_question(self):
        for n in range(6):
            memory.add("fact", f"my doctor said on day {n} that " + "resting is very important " * 6)
        self.hear("Forget my doctor.")
        self.assertIn("And 3 more", self.spoken[-1])
        self.assertLess(len(self.spoken[-1]), 400, "longer is cut off when it is spoken")

    def test_forgetting_everything_is_asked_first(self):
        memory.add("fact", "I like tea")
        memory.add("word", "Kaveen")
        self.hear("Forget everything.")
        self.assertTrue(self.spoken[-1].endswith("Shall I?"))
        self.assertEqual(len(memory.load()["facts"]), 1)
        self.hear("No.")
        self.assertEqual(len(memory.load()["facts"]), 1)
        self.hear("Forget everything.")
        self.hear("Yes.")
        self.assertEqual(memory.load()["facts"], [])

    def test_what_is_not_known_about_the_user_is_no_question_for_a_model(self):
        self.hear("What do you know about my doctor?")
        self.assertEqual((self.spoken[-1], self.asked), ("I know nothing about that.", []))

    def test_while_a_task_runs_forget_belongs_to_the_task(self):
        memory.add("fact", "I like milk")
        self.say("Open Paint.")
        self.replies = ["drop"]
        self.say_all("Forget the milk.")
        self.assertEqual((len(self.asked), len(memory.load()["facts"])), (1, 1))

    def test_the_planner_gets_what_fits_as_data(self):
        memory.add("fact", "my doctor is Dr. Rao")
        memory.add("fact", "I like tea")
        self.replies = ["say Okay.", "say Okay."]
        self.say("Write a letter for the doctor please.")
        self.assertIn("Dr. Rao", self.asked[0])
        self.assertNotIn("tea", self.asked[0])
        self.assertLess(self.asked[0].index("Dr. Rao"), self.asked[0].index("The user says"))
        self.say("Something about the weather for my mother.")
        self.assertNotIn("Dr. Rao", self.asked[1].split("Earlier")[0])


class Commands(Case):
    def test_an_own_command_does_what_was_saved(self):
        for told in (
            "When I say good morning, open Paint.",
            "When I say “good morning”, please open Paint.",
            "Whenever I say good morning open Paint.",
        ):
            memory.drop("everything")
            self.hear(told)
            self.assertEqual(memory.load()["commands"].get("good morning"), "open Paint", told)
        self.assertIn("good morning", self.spoken[-1])
        self.assertEqual(self.runs, [])
        self.hear("Good morning!")
        self.assertEqual((self.runs, self.asked), (["open Paint"], []))

    def test_it_is_planned_and_asked_about_like_everything_else(self):
        self.hear("When I say good night, send my report to Asha.")
        self.replies = ["do Send the report to Asha"]
        self.hear("Good night.")
        pump(0.3, lambda: self.runs)
        self.assertIn("send my report to Asha", self.asked[0])
        self.assertEqual(len(self.runs), 1)

    def test_it_reaches_freefalls_own_words_too(self):
        self.hear("When I say good night, go to sleep.")
        self.hear("Good night.")
        self.assertTrue(v.asleep)

    def test_it_is_no_answer_to_a_question(self):
        self.hear("When I say banana, open Paint.")
        answers = self.confirm("Send this to Asha")
        self.hear("Banana.")
        self.assertEqual((answers(), self.runs), ([], []))

    def test_phrases_with_a_meaning_are_refused(self):
        for phrase in (
            "stop",
            "help",
            "go to sleep",
            "open Notepad",
            "show numbers",
            "start dictation",
            "seven",
            "click save",
            "forget everything",
            "wake up",
        ):
            self.hear(f"When I say {phrase}, open Paint.")
            self.assertIn("already", self.spoken[-1], phrase)
        self.assertEqual(memory.load()["commands"], {})

    def test_it_can_not_call_itself(self):
        self.hear("When I say party, open Paint.")
        self.hear("When I say music, party.")
        self.assertEqual(list(memory.load()["commands"]), ["party"])
        self.hear("When I say dance, dance.")
        self.assertEqual(list(memory.load()["commands"]), ["party"])

    def test_what_a_name_means_is_a_fact(self):
        self.hear("When I say mum, I mean Asha Rao.")
        self.assertEqual(memory.load(), {"facts": ["When I say mum, I mean Asha Rao"], "commands": {}, "learned": []})
        self.assertEqual(memory.lines("Call mum"), ["When I say mum, I mean Asha Rao"])

    def test_it_can_be_forgotten(self):
        memory.add("fact", "I like tea")
        self.hear("What are my commands?")
        self.assertIn("when I say", self.spoken[-1])
        self.hear("When I say good morning, open Paint.")
        self.hear("What are my commands?")
        self.assertNotIn("tea", self.spoken[-1])
        self.assertIn("open Paint", self.spoken[-1])
        self.hear("Forget the command good morning.")
        self.assertEqual(memory.load()["commands"], {})


class Words(Case):
    def test_a_word_as_it_is_heard_or_spelled(self):
        for text, word in (
            ("Add the word Kaveen.", "Kaveen"),
            ("Add the name Asha Rao.", "Asha Rao"),
            ("Add the word Kaveen to my vocabulary.", "Kaveen"),
            ("Add the word K-A-V-E-E-N.", "Kaveen"),
            ("Add the word kilo alpha victor double echo november.", "Kaveen"),
            ("Add the word Kavin, spelled K, A, V, double E, N.", "Kaveen"),
        ):
            memory.drop("everything")
            self.hear(text)
            self.assertEqual(memory.words(), [word], text)
        self.assertIn("Kaveen", self.spoken[-1])

    def test_a_spelling_that_was_not_understood_is_asked_again(self):
        self.hear("Add the word Kaveen, spelled K A kettle V.")
        self.assertEqual(memory.words(), [])
        self.assertIn("spell", self.spoken[-1])

    def test_the_ear_gets_the_file_and_the_pause(self):
        class Proc:
            def __getattr__(self, name):
                return self

            def connect(self, slot):
                pass

            def __call__(self, *a):
                return self

            def start(self, exe, args):
                self.args = args

        proc = Proc()
        d.s["pause"] = 1.5
        OPEN(v, proc)
        self.assertEqual(proc.args[proc.args.index("--words") + 1], str(memory.WORDS))
        self.assertEqual(proc.args[proc.args.index("--pause") + 1], "1.5")

    def test_another_pause_counts_at_once(self):
        made = []

        def opened(ear, proc):
            made.append(ear.pace())
            ear.paced = ear.pace()

        with patch.object(continuous.Continuous, "open", opened):
            v.pump()
            d.s["pause"] = 2.0
            v.pump()
            v.pump()
        self.assertEqual((made, v.active), ([2.0], True))


class Company(Case):
    def test_with_company_nothing_personal_is_spoken(self):
        memory.add("fact", "my doctor is Dr. Rao")
        memory.add("fact", "my doctor's office opens at nine")
        self.hear("Someone is here.")
        self.assertTrue(d.s["quiet"])
        self.assertIn("you can talk again", self.spoken[-1])
        self.hear("What do you know about me?")
        self.assertEqual(self.spoken[-1], "It is on the screen.")
        self.assertIn("Dr. Rao", " ".join(self.shown))
        self.spoken.clear()
        self.hear("Forget my doctor.")
        self.assertEqual(self.spoken, ["It is on the screen."])
        self.assertRegex(self.shown[-1], r"Dr\. Rao.*Shall I\?$")
        self.hear("Yes.")
        self.assertEqual(memory.load()["facts"], [])
        self.hear("You can talk again.")
        self.assertFalse(d.s["quiet"])
        memory.add("fact", "I like tea")
        self.hear("What do you know about me?")
        self.assertIn("You like tea", self.spoken[-1])


class Muted(Case):
    def test_a_microphone_without_sound_is_told_once(self):
        v.mic.silent = 3.0
        v.pump()
        self.assertEqual(self.spoken, [])
        for v.mic.silent in (11.0, 12.0):
            v.pump()
        self.assertEqual(len(self.spoken), 1)
        self.assertIn("muted", self.spoken[0])
        v.mic.silent = 0.0
        v.pump()
        self.assertIn("hear you again", self.spoken[-1])


class Wording(unittest.TestCase):
    def test_said_back(self):
        for told, back in (
            ("my doctor is Dr. Rao", "your doctor is Dr. Rao"),
            ("I am 40 and I was born in Goa", "you are 40 and you were born in Goa"),
            ("Asha drives me to my office", "Asha drives you to your office"),
            ("the red car is mine", "the red car is yours"),
        ):
            self.assertEqual(yours(told), back)


if __name__ == "__main__":
    unittest.main()
