"""Writing by voice: what is written for what is heard, finding words again, correcting and spelling them.

The text field is a stand-in that behaves like a small editor. With the desktop's Python the real window class takes
part too: the microphone, the task process and the model are stand-ins there.

  python -B tests/benchmark/test_dictation.py
"""

import sys
import time
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    import test_listening as L
except ImportError:  # the Python of the task process has no window library
    L = None
from ffdrive import dictate, winutil

WRITTEN = [  # what stands before the cursor, what the ear wrote, what is added
    ("", "Hello.", "Hello"),
    ("", "Dear Asha comma", "Dear Asha,"),
    ("", "Hello, comma, how are you, question mark.", "Hello, how are you?"),
    ("", "Hello comma how are you question mark", "Hello, how are you?"),
    ("", "I am here period see you soon", "I am here. See you soon"),
    ("", "I will be late today.", "I will be late today."),
    ("", "i will be late today.", "I will be late today."),
    ("I will come", "Tomorrow.", " tomorrow."),
    ("I will come.", "Tomorrow is fine.", " Tomorrow is fine."),
    ("I will come. ", "tomorrow is fine.", "Tomorrow is fine."),
    ("I will come ", "Tomorrow.", "tomorrow."),
    ("I met", "Asha Rao yesterday.", " Asha Rao yesterday."),
    ("I met", "Meier.", " Meier."),  # one of the user's own words
    ("Then", "I went home.", " I went home."),
    ("Then", "I'm going.", " I'm going."),
    ("See you on", "Friday.", " Friday."),
    ("It works with", "USB sticks.", " USB sticks."),
    ("I like it", "comma but not now", ", but not now"),
    ("Is it you", "question mark", "?"),
    ("Is it you", "Question mark.", "?"),
    ("Hello", "full stop", "."),
    ("Hello", "New line.", "\n"),
    ("Hello", "new paragraph", "\n\n"),
    ("Hello\n", "how are you doing?", "How are you doing?"),
    ("", "Dear Asha, new line, how are you?", "Dear Asha,\nHow are you?"),
    ("", "Milk, new line, eggs, new line, bread.", "Milk\nEggs\nBread"),
    ("", "Milk. New line. Eggs.", "Milk\nEggs"),
    ("", "I am fine now. New line. See you soon.", "I am fine now.\nSee you soon."),
    ("", "Kind regards, new line, Asha", "Kind regards,\nAsha"),
    ("", "It is done new paragraph next point", "It is done\n\nNext point"),
    ("", "the word comma is short", "The word comma is short"),
    ("", "We have a new line of shoes.", "We have a new line of shoes."),
    ("", "It was a long period of time.", "It was a long period of time."),
    ("", "The question mark is missing.", "The question mark is missing."),
    ("", "literal comma", "Comma"),
    ("I met", "capital meyer", " Meyer"),
    ("", "The capital of Japan is Tokyo.", "The capital of Japan is Tokyo."),
    ("this is", "all caps urgent", " URGENT"),
    ("He said", "open quote hello close quote", ' "hello"'),
    ('He said "', "Hello there my friend", "Hello there my friend"),
    ("It costs", "five percent sign more", " five% more"),
    ("Look", "open bracket see below close bracket", " (see below)"),
    ("", "My mail is asha at sign example dot com", "My mail is asha@example.com"),
    ("", "asha@example.com", "asha@example.com"),
    ("", "It is well hyphen known", "It is well-known"),
    ("", "Two things colon milk and eggs", "Two things: milk and eggs"),
    ("", "This is it semicolon that is all", "This is it; that is all"),
    ("", "Great exclamation mark", "Great!"),
    ("", "Great! See you.", "Great! See you."),
    ("Call", "nine eight seven six five.", " 98765."),
    ("Room", "numeral seven", " 7"),
    ("It is", "three point five metres", " 3.5 metres"),
    ("", "One of them is here now.", "One of them is here now."),
    ("(", "See below", "See below"),
    ("and/", "or", "or"),
    ("Hello", "", ""),
    ("", "Wait dash I know", "Wait - I know"),
    ("Hello,", "How are you?", " how are you?"),
    ("Is it?", "yes it is", " Yes it is"),
    ("The end…", "or is it?", " Or is it?"),
    ("", "Über uns steht der Himmel.", "Über uns steht der Himmel."),
    ("x", "  spaces   between  words ", " spaces between words"),
    ("", "Hashtag freefall is nice", "#freefall is nice"),
]
TYPED = [
    ("", "open settings", "open settings"),
    ("", "berlin.", "berlin"),
    ("", "Are you coming?", "Are you coming?"),
    ("I am", "Late.", " Late"),
    ("", "I am late. Start without me.", "I am late. Start without me."),
    ("Dear", "Asha comma", " Asha,"),
]
FOUND = [  # the text, the words, the places as they stand there
    ("say hello to all", "hello", ["hello"]),
    ("Say Hello to all", "hello.", ["Hello"]),
    ("hello, hello and Hello", "hello", ["hello", "hello", "Hello"]),
    ("say hello", "goodbye", []),
    ("", "hello", []),
    ("say hello", "", []),
    ("Othello said", "hello", []),
    ("Mr Meier is here", "Meyer", ["Meier"]),
    ("It's good", "its", ["It's"]),
    ("I don’t know", "don't", ["don’t"]),
    ("Good morning, Asha", "good morning asha", ["Good morning, Asha"]),
    ("a note book here", "notebook", ["note book"]),
    ("a notebook here", "note book", ["notebook"]),
    ("I have 3 cats", "three", ["3"]),
    ("over there now", "their", ["there"]),
    ("the car", "cat", []),
    ("first line\nsecond line", "second line", ["second line"]),
    ("one\ntwo", "one two", ["one\ntwo"]),
    ("well-known facts", "well known", ["well-known"]),
    ("Die Straße ist lang", "straße", ["Straße"]),
    ("Meier and Meyer", "Meyer", ["Meyer"]),
]


class Text(unittest.TestCase):
    def test_what_is_written(self):
        self.assertGreaterEqual(len(WRITTEN), 60)
        for before, heard, want in WRITTEN:
            with self.subTest(heard, before=before):
                self.assertEqual(dictate.written(heard, before, names=("Meier",)), want)

    def test_type_writes_the_words_as_they_were_said(self):
        for before, heard, want in TYPED:
            with self.subTest(heard, before=before):
                self.assertEqual(dictate.written(heard, before, typed=True), want)

    def test_words_are_found_again(self):
        self.assertGreaterEqual(len(FOUND), 20)
        for text, words, want in FOUND:
            with self.subTest(words, text=text):
                self.assertEqual([text[a:b] for a, b in dictate.find(text, words)], want)

    def test_a_long_text_does_not_take_long(self):
        text = "The quick brown fox jumps over the lazy dog number 17. " * 3500 + "Meier"
        began = time.monotonic()
        self.assertEqual([text[a:b] for a, b in dictate.find(text, "Meyer")], ["Meier"])
        self.assertLess(time.monotonic() - began, 3)


class Field:
    """A text field: what stands in it, where the cursor is, and what undo takes back."""

    def __init__(self, text="", at=None, chosen="", lines=True, kind="field"):
        self.text, self.lines, self.kind = text, lines, kind
        self.start = text.index(chosen) if chosen else len(text) if at is None else at
        self.end = self.start + len(chosen)
        self.old, self.new, self.broken, self.deaf, self.taps = [], [], "", False, []

    def place(self, win, size=400, whole=False):
        if self.kind == "secret":
            return dictate.SECRET
        if self.kind == "none":
            return None
        if self.kind == "unread":
            return SimpleNamespace(text=self.text, before=None, chosen="", after="", lines=self.lines)
        return SimpleNamespace(
            text=self.text if whole else "",
            before=self.text[: self.start] if whole else self.text[max(0, self.start - size) : self.start],
            chosen=self.text[self.start : self.end],
            after=self.text[self.end : self.end + 1],
            lines=self.lines,
        )

    def choose(self, win, first, last):
        def spot(words, nth):
            at = -1
            for _ in range(nth + 1):
                at = self.text.index(words, at + 1)
            return at

        self.start, self.end = spot(*first), spot(*last) + len(last[0])
        return True

    def change(self, words):
        self.old.append((self.text, self.start))
        self.text = self.text[: self.start] + words + self.text[self.end :]
        self.start = self.end = self.start + len(words)

    def put(self, win, text, newline=()):
        self.newline = newline
        if not self.deaf:
            self.change(self.broken or text)

    def tap(self, win, *codes, times=1):
        self.taps.append(codes)
        for _ in range(times):
            if codes == (0x08,):
                if self.start == self.end:
                    self.start -= 1
                self.change("")
            elif codes == (0x11, 0x5A) and self.old:
                self.new.append((self.text, self.start))
                self.text, self.start = self.old.pop()
                self.end = self.start
            elif codes == (0x11, 0x59) and self.new:
                self.text, self.start = self.new.pop()
                self.end = self.start
            elif codes == (0x11, 0x23):
                self.start = self.end = len(self.text)
            elif codes == (0x11, 0x41):
                self.start, self.end = 0, len(self.text)


class Hands(unittest.TestCase):
    exe = "msedge.exe"

    def use(self, *args, **more):
        self.field, self.events = Field(*args, **more), []
        win = winutil.Window(42, "Test", "fixture", 218, self.exe, (0, 0, 900, 600))
        for one in (
            patch.object(dictate, "place", self.field.place),
            patch.object(dictate, "choose", self.field.choose),
            patch.object(dictate, "PATIENCE", 0.02),
            patch.object(dictate.Hands, "front", lambda hands: win),
            patch.object(dictate.Hands, "put", lambda hands, *a: self.field.put(*a)),
            patch.object(dictate.Hands, "tap", lambda hands, *a, **k: self.field.tap(*a, **k)),
            patch.object(winutil, "input_desktop", return_value="Default"),
            patch.object(dictate, "own_words", lambda: ["Meier"]),
        ):
            one.start()
            self.addCleanup(one.stop)
        self.hands = dictate.Hands(lambda ev, **kw: self.events.append((ev, kw)), lambda: False)
        self.hands.word = lambda name: None

    def write(self, *text, **more):
        return self.hands.run("dictate", "", text=list(text), **more)

    def edit(self, act, *words, **more):
        return self.hands.run("edit", "", act=act, **dict(zip("ab", words)), **more)

    def test_several_phrases_become_one_text(self):
        self.use("Dear Asha,\n")
        out = self.write("I will come", "Tomorrow.", "Is that okay?")
        self.assertEqual((self.field.text, out["status"]), ("Dear Asha,\nI will come tomorrow. Is that okay?", "done"))

    def live(self, *told, **more):
        """Words that come while they are being said: texts, the last one is all of the phrase. "|" at the end: they pause. -> what stood there after each"""
        seen, left = (
            [],
            [*(dict(text=t.rstrip("|"), paused=t.endswith("|")) for t in told[:-1]), dict(text=told[-1], final=True)],
        )

        def word(name):
            seen.append(self.field.text)
            return left.pop(0) if left else None

        self.hands.word = word
        return self.hands.run("dictate", "", text=[], live=True, **more), seen[1:]

    def test_words_appear_while_they_are_said(self):
        self.use("Dear Asha,\n")
        out, seen = self.live(
            "I will.",
            "I will come to.",
            "I will come to Morrow at.",
            "I will come tomorrow at nine.|",
            "I will come tomorrow at nine because.",
            "I will come tomorrow at nine because I can.",
        )
        self.assertEqual(
            [one.split("\n")[1] for one in seen],
            [
                "I",
                "I will come",
                "I will come to Morrow",
                "I will come tomorrow at nine",
                "I will come tomorrow at nine",
            ],
        )
        self.assertEqual(
            (self.field.text, out["status"]), ("Dear Asha,\nI will come tomorrow at nine because I can.", "done")
        )
        self.assertEqual(self.edit("scratch", n=out["n"], sum=out["sum"])["status"], "done")
        self.assertEqual(self.field.text, "Dear Asha,\n")

    def test_the_end_is_the_same_as_written_at_once(self):
        for before, heard, want in WRITTEN + [(b, h, w) for b, h, w in TYPED]:
            how = "typed" if (before, heard, want) in TYPED else "heard"
            self.use(before)
            words = heard.split()
            self.live(*(" ".join(words[:n]) for n in range(1, len(words) + 1)), heard, how=how)
            self.assertEqual(self.field.text, before + want, heard)

    def test_marks_and_commands_do_not_flash_up(self):
        self.use()
        _, seen = self.live(
            "Dear Asha new.",
            "Dear Asha new line.",
            "Dear Asha new line how are.",
            "Dear Asha new line how are you stop.|",
            "Dear Asha, new line, how are you?",
        )
        self.assertEqual(seen, ["Dear Asha", "Dear Asha", "Dear Asha\nHow", "Dear Asha\nHow are you"])

    def test_what_was_no_text_after_all_is_taken_back(self):
        self.use("Hello.")
        out, seen = self.live("send it to.", "")
        self.assertEqual(
            (seen, self.field.text, out["status"], out["empty"]), (["Hello. Send it"], "Hello.", "done", True)
        )

    def test_what_the_app_has_changed_is_not_erased(self):
        self.use("")
        left = [dict(text="teh cat sat"), None, dict(text="the dog", final=True)]

        def word(name):
            if left[0] is None:
                self.field.text, self.field.start, self.field.end = "The cat", 7, 7  # its own correction
            return left.pop(0)

        self.hands.word = word
        out = self.hands.run("dictate", "", text=[], live=True)
        self.assertEqual((self.field.text, out["status"]), ("The cat", "unverified"))

    def test_a_field_that_cannot_be_read_gets_the_words_at_the_end(self):
        self.use("Hello", kind="unread")
        out, seen = self.live("my dear.", "my dear friend.")
        self.assertEqual((seen, self.field.text), (["Hello"], "Hello my dear friend."))

    def test_a_password_field_stays_empty_while_somebody_speaks(self):
        self.use(kind="secret")
        out, _ = self.live("hello there.", "hello there you.")
        self.assertEqual((out["reason"], self.field.text), ("secret", ""))

    def test_an_ear_that_falls_silent(self):
        self.use()
        with patch.object(dictate, "SILENT", 0.05):
            self.hands.word = lambda name, left=[dict(text="good morning to")]: left.pop() if left else None
            self.assertEqual(
                (self.hands.run("dictate", "", text=[], live=True)["status"], self.field.text),
                ("done", "Good morning to"),
            )

    def test_nothing_that_was_written_is_in_a_report(self):
        self.use("Marker words stand here")
        out = [
            self.write("Secret marker"),
            self.edit("replace", "marker", "beacon"),
            self.edit("select", "beacon"),
            self.edit("replace", "nowhere", "marker"),
        ]
        self.assertNotRegex(repr(out + self.events).lower(), "marker|beacon|nowhere")

    def test_only_into_a_text_field(self):
        self.use(kind="none")
        out = self.write("Hello")
        self.assertEqual((out["status"], out["reason"], self.field.text), ("failed", "no_field", ""))
        self.assertIn("not in a text field", out["summary"])

    def test_into_the_field_that_was_named(self):
        def box(title, y, kind=50004):
            return dict(title=title, kind=kind, enabled=True, rect=(100, y, 300, 30), selected=False)

        rows = [box("Address and search bar", 10), box("Title", 100), box("My note", 200), box("Save", 300, 50000)]
        for place, there, lands in (
            ("my note", rows, "My note"),
            ("the title", rows, "Title"),
            ("the note", rows[:1] + rows[2:3], "My note"),
            ("my diary", rows, None),
            ("my document", [box("Text editor", 100)], "Text editor"),
        ):
            self.use("", kind="none")
            got = []

            def click(name, *_, pick, **more):
                self.field.kind = "field"
                hit = pick(there, (0, 0, 900, 600))
                got.append(hit and hit["title"])
                return hit and dict(status="done", summary="")

            with patch("ffdrive.names.click", click):
                out = self.hands.run("dictate", "", text=[], place=place)
            self.assertEqual((got, out["status"]), ([lands], "done" if lands else "failed"), place)
        self.assertIn(
            "“my diary”",
            out["summary"] if not lands else self.hands.run("dictate", "", text=[], place="my diary")["summary"],
        )

    def test_the_field_with_the_cursor_is_the_note(self):
        self.use("Tea")
        with patch("ffdrive.names.click", side_effect=AssertionError("nothing to click")):
            self.assertEqual(self.hands.run("dictate", "", text=[], place="my note")["status"], "done")

    def test_the_cursor_in_a_search_field_is_not_in_the_note(self):
        self.use("")
        there = self.field.place
        with (
            patch.object(
                dictate, "place", lambda *a, **k: SimpleNamespace(**vars(there(*a, **k)), name="Search notes")
            ),
            patch("ffdrive.names.click", lambda *a, **k: None),
        ):
            self.assertEqual(self.hands.run("dictate", "", text=["Buy milk"], place="my note")["status"], "failed")
        self.assertEqual(self.field.text, "")

    def test_a_search_field_is_no_note(self):
        rows = [
            dict(title=title, kind=50004, enabled=True, rect=(100, y, 300, 30), selected=False)
            for title, y in (("Search notes", 10), ("Body", 100))
        ]
        self.use("", kind="none")
        got = []

        def click(name, *_, pick, **more):
            self.field.kind = "field"
            got.append(pick(rows, (0, 0, 900, 600)))
            return dict(status="done", summary="")

        with patch("ffdrive.names.click", click):
            self.hands.run("dictate", "", text=[], place="my notes")
        self.assertEqual(got[0]["title"], "Body")

    def test_never_into_a_password_field(self):
        self.use(kind="secret")
        for out in (
            self.write("Hello"),
            self.edit("undo"),
            self.edit("replace", "a", "b"),
            self.write("tango", how="spelled"),
        ):
            self.assertEqual((out["status"], out["reason"], self.field.text), ("failed", "secret", ""))
            self.assertIn("“my password is”", out["summary"])

    def test_a_new_line_never_sends(self):
        self.use("Hello")
        self.write("new line")
        self.assertEqual((self.field.text, self.field.newline), ("Hello\n", (0x10, 0x0D)))
        self.use("Hello", lines=False)  # Enter in a field with one line sends a form
        self.assertEqual((self.write("new line")["reason"], self.field.text), ("one_line", "Hello"))
        self.write("Dear Asha, new line, how are you?")
        self.assertNotIn("\n", self.field.text)

    def test_in_the_middle_of_a_text(self):
        self.use("I home", at=2)
        self.write("go")
        self.assertEqual(self.field.text, "I go home")

    def test_over_a_selection(self):
        self.use("I like tea a lot", chosen="tea")
        self.write("coffee")
        self.assertEqual(self.field.text, "I like coffee a lot")

    def test_a_field_that_can_not_be_read(self):
        self.use("Hello", kind="unread")
        self.assertEqual((self.write("Asha")["status"], self.field.text), ("done", "Hello Asha"))
        out = self.edit("replace", "hello", "bye")
        self.assertEqual((out["reason"], self.field.text), ("unreadable", "Hello Asha"))

    def test_words_that_did_not_arrive_are_not_called_written(self):
        self.use("Hello")
        self.field.deaf = True
        self.assertNotEqual(self.write("my friend and neighbour")["status"], "done")

    def test_scratch_takes_back_the_last_phrase_only_where_it_stands(self):
        self.use("Dear Asha,")
        out = self.write("I am late.")
        mark = dict(n=out["n"], sum=out["sum"])
        self.assertEqual(self.edit("scratch", **mark)["status"], "done")
        self.assertEqual(self.field.text, "Dear Asha,")
        out = self.edit("scratch", **mark)
        self.assertEqual((out["status"], out["reason"], self.field.text), ("failed", "moved", "Dear Asha,"))
        self.write("I am late.")
        self.field.start = self.field.end = 3
        self.assertEqual((self.edit("scratch", **mark)["reason"], self.field.text), ("moved", "Dear Asha, I am late."))

    def test_replace_once(self):
        self.use("Hello, how are you? I said hallo.")
        self.assertEqual(self.edit("replace", "how", "where")["status"], "done")
        self.assertEqual(self.field.text, "Hello, where are you? I said hallo.")
        self.assertEqual(self.field.start, len(self.field.text), "writing goes on at the end")
        self.edit("replace", "hello", "good morning")
        self.assertEqual(self.field.text, "Good morning, where are you? I said hallo.")

    def test_replace_when_there_are_several(self):
        self.use("tea and tea and tea")
        out = self.edit("replace", "tea", "milk")
        self.assertEqual((out["reason"], out["count"], self.field.text), ("many", 3, "tea and tea and tea"))
        self.edit("replace", "tea", "milk", which=2)
        self.assertEqual(self.field.text, "tea and milk and tea")
        self.edit("replace", "tea", "juice", which="last")
        self.assertEqual(self.field.text, "tea and milk and juice")
        self.use("tea and tea and tea")
        self.edit("replace", "tea", "iced tea", which="all")
        self.assertEqual(self.field.text, "iced tea and iced tea and iced tea")

    def test_what_is_not_there_changes_nothing(self):
        self.use("tea and milk")
        out = self.edit("replace", "water", "juice")
        self.assertEqual((out["reason"], self.field.text, self.field.taps), ("none", "tea and milk", []))

    def test_a_similar_word_is_told(self):
        self.use("Mr Meier is here")
        self.assertTrue(self.edit("replace", "Meyer", "Maier")["alike"])
        self.use("Mr Meier is here")
        self.assertFalse(self.edit("replace", "Meier", "Maier").get("alike"))

    def test_a_change_that_went_wrong_is_taken_back(self):
        self.use("tea and milk")
        self.field.broken = "te"
        out = self.edit("replace", "milk", "juice")
        self.assertEqual((out["status"], self.field.text), ("failed", "tea and milk"))
        self.assertIn("took it back", out["summary"])

    def test_and_it_is_not_claimed_when_undo_did_not_help(self):
        self.use("tea and milk")
        self.field.broken = "te"
        real = self.field.tap
        self.field.tap = lambda win, *codes, times=1: None if codes == (0x11, 0x5A) else real(win, *codes, times=times)
        out = self.edit("replace", "milk", "juice")
        self.assertEqual(out["status"], "failed")
        self.assertNotIn("took it back", out["summary"])

    def test_select(self):
        self.use("Tea and milk and bread")
        self.edit("select", "milk")
        self.assertEqual(self.field.place(0, whole=True).chosen, "milk")
        self.edit("range", "tea", "milk")
        self.assertEqual(self.field.place(0, whole=True).chosen, "Tea and milk")
        self.edit("delete")
        self.assertEqual(self.field.text, " and bread")

    def test_delete_a_word(self):
        self.use("Tea and cold milk.")
        self.edit("delete", "milk")
        self.assertEqual(self.field.text, "Tea and cold.")
        self.edit("delete", "tea")
        self.assertEqual(self.field.text, "and cold.")

    def test_nothing_is_deleted_without_knowing_what(self):
        self.use("Tea and milk")
        self.assertEqual((self.edit("delete")["status"], self.field.text), ("failed", "Tea and milk"))

    def test_undo_and_redo(self):
        self.use("Tea")
        self.write("and milk")
        self.assertEqual((self.edit("undo")["status"], self.field.text), ("done", "Tea"))
        self.assertEqual((self.edit("redo")["status"], self.field.text), ("done", "Tea and milk"))
        self.field.old.clear()
        self.assertEqual(self.edit("undo")["reason"], "same")

    def test_a_spelled_word(self):
        self.use("I met Mr Meyer today")
        self.edit("select", "Meyer")
        self.write("meier", how="spelled", like=True)
        self.assertEqual(self.field.text, "I met Mr Meier today")
        self.use("the code")
        self.write("K7.", how="spelled")
        self.write("x", how="glue")
        self.assertEqual(self.field.text, "the code K7.x")

    def test_the_last_word_and_the_last_phrase(self):
        self.use("Mr Meier met Meier")
        self.edit("word")
        self.assertEqual((self.field.start, self.field.end), (13, 18))
        self.use("Dear Asha.")
        out = self.write("See you.")
        self.edit("phrase", n=out["n"], sum=out["sum"])
        self.assertEqual(self.field.place(0, whole=True).chosen, "See you.")

    def test_a_very_long_text_is_left_alone(self):
        self.use("tea " * 10)
        with patch.object(dictate, "LIMIT", 20):
            self.assertEqual((self.edit("replace", "tea", "milk", which="all")["reason"]), "unreadable")
            self.assertEqual(self.write("and more of it")["status"], "done")

    def test_another_window_in_front_ends_it(self):
        self.use("Hello")

        def away(*_):
            raise dictate._Unexpected("the window in front changed while I was typing, so I stopped")

        with patch.object(dictate.Hands, "put", away):
            self.assertEqual(self.write("my friend")["status"], "failed")

    def test_a_sign_in_page_may_be_written_on_but_no_protected_window(self):
        self.use()
        page = winutil.Window(42, "Sign in to your account", "fixture", 218, "msedge.exe", (0, 0, 900, 600))
        with (
            patch.object(winutil, "foreground", return_value=page),
            patch.object(winutil, "protected_reason", return_value=None) as why,
        ):
            self.hands._guard_fg(42)
            why.return_value = "administrator"
            with self.assertRaises(dictate._Unexpected):
                self.hands._guard_fg(42)
            why.return_value = None
            with (
                patch.object(winutil, "input_desktop", return_value="Winlogon"),
                self.assertRaises(dictate._Unexpected),
            ):
                self.hands._guard_fg(42)


class Automation:
    """Text ranges as Windows UI Automation has them: (method number, arguments), every pointer to be given back once."""

    def __init__(self, text, start, end, secret=False, kind=50004, about="multiline=true"):
        self.text, self.kept, self.open = text, {}, set()
        self.props = {
            30019: secret,
            30005: "",
            30003: kind,
            30010: True,
            30043: True,
            30046: False,
            30002: 1,
            30020: 0,
            30102: about,
            30045: text,
        }
        self.cursor = [start, end]

    def new(self, what):
        self.kept[len(self.kept) + 1] = what
        self.open.add(len(self.kept))
        return len(self.kept)

    def get(self, ptr):
        return self.kept[getattr(ptr, "value", ptr)]

    def interface(self, ptr, number, types=(), *args):
        what = self.get(ptr)
        if what == "engine":
            return self.new({8: "field"}[number])
        if what == "pattern":
            return self.new({5: "found", 7: [0, len(self.text)]}[number])
        if what == "found":
            return self.new({4: self.cursor}[number])
        if number == 3:
            return self.new(list(what))
        assert number == 8
        words, backward, fold = args
        at = self.text.find(raw_words(words), *what)
        return self.new([at, at + len(raw_words(words))]) if at >= 0 else None

    def call(self, ptr, number, types=(), *args):
        what = self.get(ptr)
        if what == "found" and number == 3:
            args[0]._obj.value = 1
        elif number == 15:
            what[args[0]] = self.get(args[1])[args[2]]
            what[1 - args[0]] = (max if args[0] == 0 else min)(what)
        elif number == 14:
            what[args[0]] = max(0, min(len(self.text), what[args[0]] + args[2]))
        elif number == 16:
            self.cursor = list(what)
        else:
            {19: None}[number]

    def release(self, ptr):
        if ptr and getattr(ptr, "value", ptr):
            self.open.remove(getattr(ptr, "value", ptr))


def raw_words(raw):
    import ctypes

    return ctypes.wstring_at(raw.value)


class Reading(unittest.TestCase):
    """The calls to Windows, against a stand-in with the same numbers and the same rules."""

    def use(self, *args, **more):
        from contextlib import contextmanager
        from ffdrive import uia

        one = Automation(*args, **more)

        @contextmanager
        def session(hwnd):
            yield 0, 0, one.new("engine")

        for name, stand_in in (
            ("session", session),
            ("interface", one.interface),
            ("call", one.call),
            ("release", one.release),
            ("within", lambda *_: True),
            ("prop", lambda el, number, cached=False: one.props[number]),
            ("_text_pattern", lambda el: one.new("pattern")),
        ):
            place = patch.object(uia, name, stand_in)
            place.start()
            self.addCleanup(place.stop)
        place = patch.object(dictate, "_read", lambda part, limit=-1: one.text[slice(*one.get(part))])
        place.start()
        self.addCleanup(place.stop)
        self.uia, self.win = one, winutil.Window(42, "Test", "fixture", 1, "notepad.exe", (0, 0, 9, 9))

    def tearDown(self):
        self.assertLessEqual({self.uia.kept[n] for n in self.uia.open}, {"engine"}, "everything else is given back")

    def test_around_the_cursor(self):
        self.use("Dear Asha, how are you?", 5, 9)
        spot = dictate.place(self.win, size=3)
        self.assertEqual((spot.before, spot.chosen, spot.after, spot.lines), ("ar ", "Asha", ",", True))
        spot = dictate.place(self.win, whole=True)
        self.assertEqual((spot.before, spot.chosen, spot.text), ("Dear ", "Asha", "Dear Asha, how are you?"))

    def test_password_and_page(self):
        self.use("secret words", 0, 0, secret=True)
        self.assertEqual(dictate.place(self.win), dictate.SECRET)
        self.assertFalse(dictate.choose(self.win, ("secret", 0), ("secret", 0)))
        self.uia.props.update({30019: False, 30046: True})
        self.assertIsNone(dictate.place(self.win), "a text that is only for reading")

    def test_one_line(self):
        self.use("berlin", 6, 6, about="")
        self.assertFalse(dictate.place(self.win).lines)

    def test_selecting(self):
        self.use("tea and tea and milk", 0, 0)
        self.assertTrue(dictate.choose(self.win, ("tea", 1), ("tea", 1)))
        self.assertEqual(self.uia.cursor, [8, 11])
        self.assertTrue(dictate.choose(self.win, ("tea", 0), ("milk", 0)))
        self.assertEqual(self.uia.cursor, [0, 20])
        self.assertFalse(dictate.choose(self.win, ("tea", 2), ("tea", 2)))


if L:
    from ffdesk import dictation
    from ffdrive import mind

    d, p, v, pump = L.d, L.p, L.v, L.pump

    class Case(L.Case, Hands):
        """The whole way: a phrase is heard, the step runs in the stand-in field, its report comes back."""

        def setUp(self):
            super().setUp()
            self.use("")
            self.ears, self.settings = list(d.ears), dict(d.s)
            self.ear = next(
                (ear for ear in d.ears if isinstance(ear, dictation.Dictation)), None
            ) or dictation.Dictation(d)
            d.ears[:] = [d.own, self.ear]
            d.private = None
            self.ear.__init__(d)
            d.set_mode("drive")
            self.memory = types.ModuleType("ffdrive.memory")
            self.memory.kept = ["Meier", "Mayr", "Asha"]
            self.memory.words = lambda: list(self.memory.kept)
            self.memory.add = lambda kind, *values: self.memory.kept.append(values[0]) or ""
            # Not patch.dict: at its end it would also forget every module that was imported meanwhile.
            before, sys.modules["ffdrive.memory"] = sys.modules.get("ffdrive.memory"), self.memory
            self.addCleanup(
                lambda: (
                    sys.modules.__setitem__("ffdrive.memory", before) if before else sys.modules.pop("ffdrive.memory")
                )
            )
            one = patch.object(sys.modules["ffdrive"], "memory", self.memory, create=True)
            one.start()
            self.addCleanup(one.stop)

        def tearDown(self):
            d.ears[:] = self.ears
            d.s.clear()
            d.s.update(self.settings)
            super().tearDown()

        def work(self):
            """Let the stand-in for the task process do what it was asked."""
            for _ in range(12):
                if not d.task or not self.steps:
                    return
                order = dict(self.steps)
                if order["kind"] not in mind.LOCAL:
                    return
                self.orders.append(dict(order))
                self.outcome = self.hands.run(order.pop("kind"), order.pop("arg"), **order)
                self.outcome.pop("ms", 0)
                self.done(**self.outcome)

        orders = []

        def tell(self, *phrases):
            for text in phrases:
                self.spoken.clear()
                self.orders.clear()
                self.hear(text)
                self.work()

        # the tests of the field alone do not run again here
        for name in [name for name in vars(Hands) if name.startswith("test")]:
            locals()[name] = None
        del name

    class Typing(Case):
        def test_type_writes_and_starts_nothing(self):
            self.tell("Type open settings.")
            self.assertEqual((self.field.text, self.asked, len(self.runs)), ("open settings", [], 1))

        def test_write_this_into_a_field_is_dictation_there(self):
            """A pause after it must not send half of the text away."""
            for text, place in (
                ("Write this into my note.", "my note"),
                ("Please write this down.", ""),
                ("Take this down in the message box", "the message box"),
            ):
                self.assertTrue(self.ear.hear(text), text)
                self.assertEqual((self.ear.on, self.steps.get("place", "")), (True, place), text)
                self.ear.stop()
                d.stop_task()
                d.plan.stop()
                pump(0.05)
            for text in (
                "Write this into my note: buy milk.",
                "Write a letter to Asha.",
                "Write this week's plan into my note",
            ):
                self.assertFalse(self.ear.hear(text), text)

        def test_type_a_letter_is_a_task(self):
            for text in (
                "Type a letter to my landlord about the heating.",
                "Type hello and press enter.",
                "Type my password.",
            ):
                self.assertFalse(self.ear.hear(text), text)

        def test_type_tells_when_there_is_no_field(self):
            self.field.kind = "none"
            with patch("ffdrive.names.click", return_value=None):
                self.tell("Type hello.")
            self.assertIn("The cursor is not in a text field.", self.spoken[-1])
            self.assertEqual((self.asked, len(self.spoken)), ([], 1))

        def test_everyday_words_are_left_to_the_others(self):
            for text in (
                "Open Paint.",
                "Undo that.",
                "Delete that.",
                "Correct that.",
                "Scroll down.",
                "Write a poem.",
                "Seven.",
                "Yes.",
                "Dictate",
            ):
                self.assertFalse(self.ear.hear(text), text)

        def test_select_something_that_is_no_text(self):
            """“Select Germany” may mean a word of the text or a thing on screen: first the text, then the usual way."""
            self.field.text = "I live in France"
            self.replies = ["click Germany"]
            self.tell("Select Germany.")
            self.assertEqual(self.runs[1:], ["Click Germany"])
            self.assertEqual(self.spoken, [])
            self.done()
            self.tell("Select France.")
            self.assertEqual(self.field.place(0, whole=True).chosen, "France")

        def test_a_paused_task_does_not_go_on_by_itself(self):
            self.tell("Open Paint.")
            self.replies = []
            p.steps.append(mind.Step("run", "Open Calculator", said="x"))
            self.tell("Wait.")
            self.done()
            self.tell("Type hello.")
            self.assertEqual(self.runs, ["Open Paint."])
            self.assertIn("“continue”", self.spoken[-1])

    class Writing(Case):
        def start(self, *args, **more):
            if args or more:
                self.field.__init__(*args, **more)
            self.tell("Start dictation.")
            self.assertTrue(self.ear.on)

        def test_everything_is_written(self):
            self.start()
            self.assertIn("“stop dictation”", self.spoken[-1])
            self.tell(
                "Dear Asha comma new line", "Open the settings and send it.", "What are you doing?", "Help.", "Yes."
            )
            self.assertEqual(
                self.field.text, "Dear Asha,\nOpen the settings and send it. What are you doing? Help. Yes."
            )
            self.assertEqual((self.asked, self.spoken), ([], []))
            self.tell("Stop dictation.")
            self.assertFalse(self.ear.on)
            self.assertIn("Dictation is off", self.spoken[-1])

        def test_dictated_words_reach_no_model_and_no_history(self):
            self.start()
            self.tell(
                "My marker is four seven one one.",
                "Replace marker with beacon.",
                "Correct nowhere marker.",
                "Stop dictation.",
            )
            self.replies = ["say Hello."]
            self.say("How are you today my friend?")
            self.assertEqual(len(self.asked), 1)
            kept = repr(
                [
                    self.asked,
                    list(p.before),
                    p.title,
                    p.rows(),
                    d.result,
                    d.last_task,
                    d.plan.doing(),
                    [s.note for s in p.steps],
                ]
            ).lower()
            self.assertNotRegex(kept, "marker|beacon|4711")
            self.assertLessEqual(kept.count("dictation"), 3, "the history has room for more than this")

        def test_start_and_words_and_end_in_one_breath(self):
            self.tell("Start dictation. I am late today.")
            self.assertEqual(self.field.text, "I am late today.")
            self.tell("See you tomorrow. Stop dictation.")
            self.assertEqual((self.field.text, self.ear.on), ("I am late today. See you tomorrow.", False))

        def test_phrases_that_come_fast_are_one_step(self):
            self.start()
            for text in ("I will come", "Tomorrow.", "Is that okay?"):
                self.hear(text)
            self.orders.clear()
            self.work()
            self.assertEqual([o["text"] for o in self.orders], [["I will come"], ["Tomorrow.", "Is that okay?"]])
            self.assertEqual(self.field.text, "I will come tomorrow. Is that okay?")

        def test_stop_ends_it(self):
            for word in ("Stop.", "Cancel."):
                self.start()
                self.hear("Something")
                self.tell(word)
                self.assertFalse(self.ear.on)
                self.assertEqual(self.ear.waiting, [])
                pump(0.1)

        def test_sleep_ends_it_too(self):
            self.start()
            self.hear("Go to sleep.")
            self.assertTrue(v.asleep)
            self.hear("Freefall, wake up.")
            self.assertFalse(self.ear.on)

        def test_a_command_in_between_starts_with_the_name(self):
            self.start()
            self.tell("Freefall, open Paint.")
            self.assertEqual(self.runs[-1], "Freefall, open Paint.")
            self.done()
            self.assertEqual((self.field.text, self.ear.on), ("", True))
            self.tell("Freefall, what can I say?")
            self.assertIn("For example", self.spoken[-1])

        def test_the_pill_says_so(self):
            v.poll.stop()  # the stand-in for the microphone has no worker
            self.start()
            self.tell("Hello my dear friend.")
            pump(0.1)
            self.assertIn("Dictation", d.pill.text.text())
            self.tell("Stop dictation.")
            pump(0.1)
            self.assertNotIn("Dictation", d.pill.text.text())

        def test_without_a_field_it_does_not_begin(self):
            for kind, words in (("none", "“click”"), ("secret", "“my password is”")):
                self.field.__init__(kind=kind)
                self.tell("Start dictation.")
                self.assertFalse(self.ear.on)
                self.assertIn(words, self.spoken[-1])
                self.assertEqual(len(self.spoken), 1)

        def test_when_the_field_goes_away_it_ends_aloud(self):
            self.start()
            self.field.kind = "none"
            self.tell("These words are lost.")
            self.assertFalse(self.ear.on)
            self.assertIn("Dictation is off", self.spoken[-1])

        def test_scratch_that(self):
            self.start("Dear Asha,")
            self.tell("I am late today.", "Really late today.", "Scratch that.")
            self.assertEqual(self.field.text, "Dear Asha, I am late today.")
            self.tell("Scratch that.")
            self.assertEqual(self.field.text, "Dear Asha,")
            self.tell("Scratch that.")
            self.assertEqual(self.field.text, "Dear Asha,")
            self.assertTrue(self.spoken)

        def test_scratch_that_said_in_the_same_breath(self):
            self.start("Dear Asha,")
            self.tell("I am late today. Scratch that.")
            self.assertEqual(self.field.text, "Dear Asha,")

        def test_undo_and_redo(self):
            self.start("Dear Asha,")
            self.tell("I am late.", "Undo that.")
            self.assertEqual((self.field.text, self.asked), ("Dear Asha,", []))
            self.tell("Redo that.")
            self.assertEqual(self.field.text, "Dear Asha, I am late.")

        def test_only_in_drive_mode(self):
            with patch.object(p, "enabled", return_value=False):
                self.tell("Start dictation.")
            self.assertFalse(self.ear.on)
            self.assertIn("“drive mode”", self.spoken[-1])

        def test_a_step_that_was_skipped_does_not_block_the_next(self):
            self.start()
            self.hear("One two three.")
            p.skip()
            pump(0.1)
            self.tell("Hello my dear friend.")
            self.assertIn("Hello my dear friend.", self.field.text)

        def test_after_somebody_touched_the_keyboard_continue_goes_on(self):
            self.start("Dear Asha,")
            self.hear("These words are lost.")
            d.taken = True
            self.done("stopped", "Stopped.")
            self.assertIn("took over", self.spoken[-1])
            self.tell("Continue.", "I am late today.")
            self.assertEqual((self.field.text, p.hold), ("Dear Asha, I am late today.", ""))

        def test_and_a_single_order_is_asked_for_again(self):
            self.hear("Type hello.")
            d.taken = True
            self.done("stopped", "Stopped.")
            self.tell("Continue.")
            self.assertEqual((self.field.text, p.hold, self.spoken), ("", "", ["Please say it once more."]))
            self.tell("Type hello.")
            self.assertEqual(self.field.text, "hello")

        def test_a_task_that_waits_can_go_on(self):
            self.start()
            self.tell("Freefall, wait.")
            p.hold = "Paused."
            self.tell("Continue.")
            self.assertEqual((self.field.text, p.hold), ("", ""))

        def test_the_answer_to_a_task_is_not_dictated(self):
            self.start()
            with patch.object(d, "pending_q", ("x", "Which file?", time.monotonic())):
                self.assertFalse(self.ear.hear("The second one."))
            p.asked = "Which file?"
            self.assertFalse(self.ear.hear("The second one."))
            p.asked = ""
            self.assertEqual(self.field.text, "")

        def test_a_question_that_was_left_open_does_not_eat_the_first_words(self):
            p.asked = "Which file?"
            self.start()
            self.tell("Hello my dear friend.")
            self.assertEqual(self.field.text, "Hello my dear friend.")

        def test_a_field_that_can_not_be_checked_is_told_once(self):
            self.start("Dear Asha,")
            self.field.deaf = True
            told = []
            for text in ("I am late today.", "Please start without me."):
                self.tell(text)
                told += self.spoken
            self.assertEqual((len(told), self.ear.on), (1, True))

        def test_questions_of_freefall_come_first(self):
            self.start()
            got = []
            d.question("I can keep that word. Shall I?", got.append)
            self.hear("Yes.")
            self.assertEqual((got, self.field.text), ([True], ""))

    class Correcting(Case):
        def test_replace(self):
            for start in (False, True):
                self.field.__init__("Say hello to all")
                if start:
                    self.tell("Start dictation.")
                self.tell("Replace hello with good morning.")
                self.assertEqual((self.field.text, self.asked), ("Say good morning to all", []))
                self.assertEqual(self.spoken, ["Replaced."])

        def test_which_one(self):
            for answer, want in (
                ("The last one.", "tea and milk"),
                ("First.", "milk and tea"),
                ("All.", "milk and milk"),
                ("Two.", "tea and milk"),
                ("Neither.", "tea and tea"),
            ):
                self.field.__init__("tea and tea")
                self.tell("Replace tea with milk.")
                self.assertIn("2 times. First, last or all?", self.spoken[-1])
                self.tell(answer)
                self.assertEqual(self.field.text.lower(), want, answer)

        def test_not_there(self):
            self.field.__init__("tea and milk")
            self.tell("Start dictation.", "Replace water with juice.")
            self.assertEqual((self.spoken, self.field.text), (["I can't find “water”."], "tea and milk"))

        def test_a_sentence_that_only_begins_like_a_command(self):
            self.tell("Start dictation.")
            for text in (
                "Select the best of them and tell me which one you would take for the summer.",
                "Correct me if I am wrong about all of this.",
                "Delete that file when you are at home please.",
            ):
                self.field.__init__("")
                self.tell(text)
                self.assertEqual(self.field.text, text)

        def test_correct_heard_with_a_comma(self):
            self.assertEqual(dictation.wish("Correct, Meyer.", "correct meyer")[:2], ("correct", "Meyer"))
            for text in (
                "Correct, go on.",
                "Correct, that is right.",
                "Correct, the second one is meant.",
                "Correct, send it.",
            ):
                self.assertIsNone(dictation.wish(text, text.lower().strip(".")), text)

        def test_correct_as_an_answer_is_no_edit(self):
            self.replies = ["none"]
            for question, orders in (("", 1), ("Do you mean Tom or Thomas?", 0)):
                self.field.__init__("I met Thomas today")
                d.plan.asked = question
                self.tell("Correct, Thomas.")
                self.assertEqual(len(self.orders), orders, question)

        def test_correct_with_other_spellings(self):
            self.field.__init__("I met Mr Meyer today")
            self.tell("Correct Meyer.")
            self.assertRegex(self.spoken[-1], r"1: Meier\. 2: Mayr\..*spell")
            self.tell("One.")
            self.assertEqual(self.field.text, "I met Mr Meier today")

        def test_correct_by_spelling(self):
            self.field.__init__("I met Mr Meyer today")
            self.tell("Correct Meyer.", "Spell it.")
            self.tell("Capital mike, alpha, something, romeo.")
            self.assertIn("alpha", self.spoken[-1])
            self.assertEqual(self.field.text, "I met Mr Meyer today")
            self.tell("Mike, alpha, india, echo, romeo.")
            self.assertEqual(self.field.text, "I met Mr Maier today")

        def test_the_new_word_is_offered_to_the_vocabulary(self):
            self.field.__init__("I met Mr Meyer today")
            self.tell("Correct Meyer.", "Spell it.", "Mike, alpha, india, echo, romeo.")
            self.ear.offer_word()
            self.assertTrue(self.spoken[-1].endswith("Shall I?"))
            self.tell("Yes.")
            self.assertIn("Maier", self.memory.kept)

        def test_without_a_vocabulary(self):
            del self.memory.words
            self.field.__init__("I met Mr Meyer today")
            self.tell("Correct Meyer.")
            self.assertIn("Spell it", self.spoken[-1])
            self.tell("Mike, alpha, india, echo, romeo.")
            self.assertEqual(self.field.text, "I met Mr Maier today")
            self.ear.offer_word()
            self.assertIsNone(d.own.question)

        def test_correct_that_while_dictating(self):
            self.field.__init__("Dear Asha,")
            self.tell("Start dictation.", "I am light today.", "Correct that.", "I am late today.")
            self.assertEqual(self.field.text, "Dear Asha, I am late today.")

        def test_spell_that_takes_the_last_word(self):
            self.tell("Start dictation.", "I met Mr Meyer", "Spell that.", "Mike, alpha, india.", "Echo, romeo.")
            self.assertEqual(self.field.text, "I met Mr Maier")
            self.tell("Yesterday at noon.")
            self.assertEqual(self.field.text, "I met Mr Maier yesterday at noon.")

        def test_spell_at_once(self):
            self.field.__init__("The code is")
            self.tell("Spell capital kilo seven papa.")
            self.assertEqual((self.field.text, self.asked), ("The code is K7p", []))

        def test_an_answer_that_is_none_is_a_new_request(self):
            self.field.__init__("tea and tea")
            self.tell("Replace tea with milk.", "Open Paint.")
            self.assertEqual(self.runs[-1], "Open Paint.")
            self.done()
            self.tell("Start dictation.", "Replace tea with milk.", "There is more to say here today.")
            self.assertIn("there is more to say here today.", self.field.text)

        def test_a_word_said_again_keeps_its_place(self):
            self.field.__init__("I met Mr Meyer in India")
            self.tell("Start dictation.", "Correct India.", "Indiana.")
            self.assertEqual(self.field.text, "I met Mr Meyer in Indiana")
            self.tell("Correct Indiana.", "India.")
            self.assertEqual(self.field.text, "I met Mr Meyer in India")
            self.tell("Correct Meyer.", "One.", "He is well.")
            self.assertEqual(self.field.text, "I met Mr Meier in India he is well.", "writing goes on at the end")

        def test_an_old_question_is_forgotten(self):
            self.field.__init__("tea and tea")
            self.tell("Replace tea with milk.")
            self.ear.asked -= 100
            self.assertFalse(self.ear.hear("Two."))

        def test_with_company_no_word_is_spoken(self):
            d.s["quiet"] = True
            self.field.__init__("I met Mr Meyer today")
            self.tell("Correct Meyer.")
            self.assertEqual(self.spoken, ["It is on the screen."])


if __name__ == "__main__":
    unittest.main()
