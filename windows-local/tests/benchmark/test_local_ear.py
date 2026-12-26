"""The ear on this PC, with a fake microphone, a fake pause detector and a fake speech model. No sound is played or recorded.

Only `Noise` uses the real pause detector and the real model. It is left out where they are not installed. What is made
of the answers of the model is in test_tamil.py and test_likeness.py.

  app/brain/python/python.exe -B tests/benchmark/test_local_ear.py
"""

import array
import io
import json
import math
import random
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ffdesk import silero
from ffdrive import local_ear as L

VOICE, QUIET = b"\1\20" * (L.FRAME // 2), bytes(L.FRAME)
LOW = b"\1\2" * (L.FRAME // 2)  # an eighth as loud


class Detector:
    def speech(self, frame, active):
        return frame[:1] == b"\1"

    def reset(self):
        pass


class Ears(unittest.TestCase):
    def run_ear(self, script, *answers, slow=0.0, names=lambda: (), pause=L.PAUSE):
        """`script` is a list of frames; a function gets the ear. Returns [(event, text, frames fed so far)]."""
        answers, events, self.jobs, self.fed = list(answers), [], [], 0

        def write(pcm, hints):
            self.jobs.append((len(pcm) // L.FRAME, hints))
            time.sleep(slow)
            return (answers.pop(0) if len(answers) > 1 else answers[0]) if answers else ("Open Paint.", 0.9)

        ear = L.Ear(Detector(), lambda kind, **more: events.append((kind, more.get("text"), self.fed)), names, pause)
        writer = threading.Thread(target=ear.work, args=(write,), daemon=True)
        writer.start()
        for frame in script:
            if isinstance(frame, bytes):
                ear.feed(frame)
                self.fed += 1
                ear.rest()  # let the writer finish, as it does between two real frames
            else:
                frame(ear)
        ear.close()
        writer.join(3)
        return events

    @staticmethod
    def phrase(voice=4, quiet=L.PAUSE):
        return [VOICE] * voice + [QUIET] * quiet

    def finals(self, events):
        return [text for kind, text, _ in events if kind == "final"]

    def test_the_words_are_ready_when_the_phrase_is_over(self):
        events = self.run_ear([QUIET] * 5 + self.phrase() + [QUIET] * 5)
        self.assertEqual(self.finals(events), ["Open Paint."])
        order = [kind for kind, *_ in events if kind != "partial"]
        self.assertEqual(order, ["hearing", "quiet", "final"])
        self.assertEqual(
            next(at for kind, _, at in events if kind == "final"),
            5 + 4 + L.PAUSE - 1,
            "with the last quiet frame, not later",
        )
        self.assertEqual(len(self.jobs), 1, "read once, at the first short pause")

    def test_stop_does_not_wait_for_the_end_of_the_phrase(self):
        for word in ("Stop.", "Wait!", "Cancel that.", "Stop. Stop. Stop."):
            events = self.run_ear(self.phrase(4, 9), (word, 0.9))
            self.assertEqual(len(self.finals(events)), 1, word)
            self.assertLess(next(at for kind, _, at in events if kind == "final"), 4 + L.PAUSE - 1, word)

    def test_what_follows_a_quick_stop_is_a_phrase_of_its_own(self):
        events = self.run_ear([VOICE] * 4 + [QUIET] * 3 + self.phrase(9), ("Stop.", 0.9), ("Open Edge.", 0.9))
        self.assertEqual(self.finals(events), ["Stop.", "Open Edge."])

    def test_a_command_that_every_screen_knows_ends_sooner(self):
        for words, quiet in (
            ("Scroll down.", L.SURE),
            ("Go back.", L.SURE),
            ("Close this tab.", L.PAUSE),
            ("Open Notepad.", L.PAUSE),
            ("Open the second video.", L.PAUSE),
        ):
            events = self.run_ear(self.phrase(6, 9), (words, 0.9))
            self.assertEqual(next(at for kind, _, at in events if kind == "final"), 6 + quiet - 1, words)

    def test_a_short_pause_inside_a_sentence_does_not_cut_it(self):
        events = self.run_ear(
            [VOICE] * 4 + [QUIET] * 3 + self.phrase(4), ("Open Notepad.", 0.9), ("Open Notepad and note milk.", 0.9)
        )
        self.assertEqual(self.finals(events), ["Open Notepad and note milk."])

    def test_an_unfinished_sentence_gets_more_time(self):
        events = self.run_ear(
            [VOICE] * 4 + [QUIET] * (L.PAUSE + 3) + self.phrase(4),
            ("Open Notepad and", 0.9),
            ("Open Notepad and note milk.", 0.9),
        )
        self.assertEqual(self.finals(events), ["Open Notepad and note milk."])
        self.assertEqual(
            self.finals(self.run_ear(self.phrase(6, L.WAIT), ("Open Notepad and", 0.9))), ["Open Notepad and"]
        )

    def test_two_commands_in_a_row_keep_their_order_when_writing_is_slow(self):
        script = [VOICE] * 6 + [QUIET] * L.PAUSE + [VOICE] * 6 + [QUIET] * L.PAUSE
        events, answers = [], [("one", 0.9), ("two", 0.9)]

        def write(pcm, hints):
            time.sleep(0.05)
            return answers.pop(0) if answers else ("more", 0.9)

        ear = L.Ear(Detector(), lambda kind, **more: events.append((kind, more.get("text"))))
        for frame in script:  # all the sound is there before the writer has started
            ear.feed(frame)
        writer = threading.Thread(target=ear.work, args=(write,), daemon=True)
        writer.start()
        ear.rest()
        ear.close()
        writer.join(3)
        self.assertEqual([t for k, t in events if k == "final"], ["one", "two"])

    def test_noise_is_not_a_command(self):
        for noise in (("", 0), (". . .", 0.7), ("Open Edge.", 0.2)):
            events = self.run_ear(self.phrase(4), noise)
            self.assertEqual(self.finals(events), [], noise)
            self.assertIn("nothing", [kind for kind, *_ in events], noise)
        self.assertEqual(self.finals(self.run_ear([VOICE] + [QUIET] * 8)), [], "a click")
        self.assertEqual(self.jobs, [])

    def test_a_voice_in_the_background_is_not_the_user(self):
        far = [LOW] * 8 + [QUIET] * L.PAUSE
        events = self.run_ear(
            self.phrase() + far + self.phrase(), ("Add salt.", 0.9), ("Open the door.", 0.9), ("Now eggs.", 0.9)
        )
        self.assertEqual(self.finals(events), ["Add salt.", "Now eggs."])
        self.assertIn("faint", [kind for kind, *_ in events])

    def test_a_quiet_user_is_still_heard(self):
        far = [LOW] * 8 + [QUIET] * L.PAUSE
        self.assertEqual(
            self.finals(self.run_ear(far, ("Open Paint.", 0.9))), ["Open Paint."], "nobody louder was there"
        )
        self.assertEqual(
            self.finals(self.run_ear(self.phrase() + far, ("Add salt.", 0.9), ("Freefall, open Paint.", 0.9))),
            ["Add salt.", "Freefall, open Paint."],
        )
        self.assertEqual(
            self.finals(self.run_ear(self.phrase() + far, ("Add salt.", 0.9), ("Stop.", 0.9))), ["Add salt.", "Stop."]
        )

    @staticmethod
    def later(seconds):
        """The user said nothing for so long."""

        def shift(ear):
            loud = [(at - seconds, level) for at, level in ear.usual]
            ear.usual.clear()
            ear.usual.extend(loud)

        return shift

    def test_a_weak_voice_is_not_locked_out_after_a_loud_one(self):
        far = [LOW] * 8 + [QUIET] * L.PAUSE
        two = ("Add salt.", 0.9), ("Open Paint.", 0.9)
        self.assertEqual(self.finals(self.run_ear(self.phrase() + [self.later(3)] + far, *two)), ["Add salt."])
        self.assertEqual(
            self.finals(self.run_ear(self.phrase() + [self.later(20)] + far, *two)), ["Add salt.", "Open Paint."]
        )

    def test_a_longer_pause_for_somebody_who_speaks_slowly(self):
        slow = [VOICE] * 4 + [QUIET] * 12 + [VOICE] * 4
        answers = ("Write to Asha.", 0.9), ("Write to Asha that I am late.", 0.9)
        self.assertEqual(
            self.finals(self.run_ear(slow + [QUIET] * 15, *answers, pause=15)), ["Write to Asha that I am late."]
        )
        self.assertEqual(
            len(self.finals(self.run_ear(slow + [QUIET] * 15, *answers))), 2, "without it the sentence is cut"
        )
        self.assertEqual(
            self.finals(
                self.run_ear(
                    [VOICE] * 4 + [QUIET] * 18 + self.phrase(4, 15),
                    ("Write to", 0.9),
                    ("Write to Asha.", 0.9),
                    pause=15,
                )
            ),
            ["Write to Asha."],
        )
        events = self.run_ear(self.phrase(4, 9), ("Stop.", 0.9), pause=40)
        self.assertEqual(self.finals(events), ["Stop."], "stop never waits")

    def test_which_pauses_can_be_set(self):
        for given, frames in (
            ("1.5", 15),
            ("0", L.PAUSE),
            ("", L.PAUSE),
            ("much", L.PAUSE),
            ("nan", L.PAUSE),
            ("0.1", 5),
            ("60", 40),
        ):
            self.assertEqual(L.frames_of(given), frames, given)

    def test_words_are_shown_while_somebody_is_still_talking(self):
        events = self.run_ear(
            [VOICE] * (L.PEEK * 2 + 3) + [QUIET] * L.PAUSE,
            ("Please research", 0.9),
            ("Please research black", 0.9),
            ("Please research black holes.", 0.9),
        )
        self.assertEqual([t for k, t, _ in events if k == "partial"][:2], ["Please research", "Please research black"])
        self.assertEqual(self.finals(events), ["Please research black holes."])

    def test_the_first_words_are_read_after_half_a_second(self):
        events = self.run_ear(
            [VOICE] * 15 + [QUIET] * L.PAUSE,
            ("Please", 0.9),
            ("Please research", 0.9),
            ("Please research black holes.", 0.9),
        )
        self.assertEqual(
            [(text, at) for kind, text, at in events if kind == "partial"][:2], [("Please", 6), ("Please research", 11)]
        )

    def test_a_slow_ear_looks_less_often(self):
        """What is read while somebody talks on must not keep the end of the phrase waiting."""
        ear = L.Ear(Detector(), lambda *a, **k: None)
        phrase = L.Phrase([VOICE])
        phrase.voiced = 9
        ear.todo.append(phrase)
        for took, frames, looks in ((0.2, 5, False), (0.2, 7, True), (1.0, 20, False), (1.0, 31, True)):
            with self.subTest(took=took, frames=frames):
                ear.took, phrase.frames = took, [VOICE] * (1 + frames)
                self.assertEqual(ear.job() is phrase, looks)

    def test_a_very_long_phrase_goes_on_as_the_next_one(self):
        events = self.run_ear([VOICE] * (L.LONGEST + 20) + [QUIET] * L.PAUSE)
        self.assertEqual(len(self.finals(events)), 2)
        self.assertLessEqual(max(n for n, _ in self.jobs), L.LONGEST + L.LEAD)

    def test_a_long_phrase_is_cut_where_somebody_breathes(self):
        breath = [QUIET] * 3
        events = self.run_ear([VOICE] * 100 + breath + [VOICE] * 120 + breath + [VOICE] * 30 + [QUIET] * L.PAUSE)
        self.assertEqual(
            [at for kind, _, at in events if kind == "quiet"], [100 + 3 + 120 + 1, 100 + 3 + 120 + 3 + 30 + L.PAUSE - 1]
        )
        self.assertEqual(len(self.finals(events)), 2)

    def test_names_on_screen_are_read_when_somebody_starts_to_talk(self):
        self.run_ear(self.phrase(), names=lambda: ["Asha Rao", "Ravi"])
        self.assertEqual(["Asha Rao", "Ravi"], self.jobs[0][1])

    def test_the_last_look_always_knows_the_names(self):
        """However long the phrase is: a look while somebody still talks may cover all of it, but it is only for show."""
        for frames in range(2, 3 * L.PEEK):
            events = self.run_ear(self.phrase(frames), names=lambda: ["Asha Rao"])
            self.assertEqual((self.jobs[-1][1], len(self.finals(events))), (["Asha Rao"], 1), f"{frames} frames")

    def test_a_page_that_tells_its_names_only_when_asked_twice(self):
        answers = [["Guest profile"], ["Guest profile", "Asha Rao", "Noor"]]
        self.run_ear(
            [VOICE] * 6 + [lambda ear: time.sleep(L.ONCE_MORE + 0.1)] + [QUIET] * L.PAUSE,
            names=lambda: answers.pop(0) if len(answers) > 1 else answers[0],
        )
        self.assertIn("Noor", self.jobs[-1][1])

    def test_a_look_at_half_a_sentence_does_not_take_time_for_names(self):
        self.run_ear([VOICE] * (L.PEEK * 2 + 3) + [QUIET] * L.PAUSE, names=lambda: ["Asha Rao"])
        *half, whole = [list(names) for _, names in self.jobs]
        self.assertEqual((set(map(tuple, half)), whole), ({()}, ["Asha Rao"]))

    def test_a_closed_microphone_drops_the_phrase(self):
        self.assertEqual(self.finals(self.run_ear([VOICE] * 6)), [])


class Worker(unittest.TestCase):
    """The whole worker process, with a stand-in for the models."""

    def run_main(self, read, *args, make=None, frames=[VOICE] * 6 + [QUIET] * 9):
        class Model:
            def __init__(model, slow, language):
                model.read, self.slow = read, slow

            def close(model):
                pass

        with tempfile.TemporaryFile("w+", encoding="utf-8") as out:

            class Slow(io.BytesIO):
                def read(self, size):
                    time.sleep(0.01)
                    return super().read(size)

            stdin = SimpleNamespace(buffer=Slow(b"".join(frames)))
            with (
                patch.object(L.indic_ear, "Indic", make or Model),
                patch.object(silero, "Silero", Detector),
                patch.object(sys, "argv", ["ear", "0", *args]),
                patch.object(sys, "stdin", stdin),
                patch.object(sys, "stdout", out),
            ):
                L.main()
            out.seek(0)
            return [json.loads(line) for line in out]

    def test_a_model_that_loads_for_long_says_that_it_is_still_at_it(self):
        class Late:
            def __init__(self, slow, language):
                time.sleep(0.35)

            def close(self):
                pass

        with patch.object(L, "BEAT", 0.1):
            events = [event["event"] for event in self.run_main(None, make=Late, frames=[QUIET])]
        self.assertGreaterEqual(events.count("loading"), 2)
        self.assertEqual(events[-1], "ready", "and nothing after that")

    def test_with_the_processor_when_the_graphics_card_failed(self):
        for args, slow in ((("--words", "x"), False), (("--words", "x", "--processor"), True)):
            self.run_main(lambda pcm, names: ("", 0), *args)
            self.assertEqual(self.slow, slow)

    def test_one_ear_for_every_language(self):
        """What was only for Tamil and the others until 26 December 2026 is the ear for English too."""
        made = []

        class Indic:
            def __init__(self, slow, language):
                made.append(language)

            def read(self, pcm, names):
                return "Open Notepad", 0.9

            def close(self):
                pass

        for language in ("en", "ta"):
            with (
                tempfile.TemporaryFile("w+", encoding="utf-8") as out,
                patch.object(L.indic_ear, "there", lambda: True),
                patch.object(L.indic_ear, "Indic", Indic),
                patch.object(silero, "Silero", Detector),
                patch.object(sys, "argv", ["ear", "0", "--language", language]),
                patch.object(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(VOICE * 6))),
                patch.object(sys, "stdout", out),
            ):
                L.main()
                out.seek(0)
                self.assertIn("ready", out.read())
        self.assertEqual(made, ["en", "ta"])

    def test_whatever_goes_wrong_is_told(self):
        def broken(pcm, names):
            raise KeyError("private words")

        event = self.run_main(broken)[-1]
        self.assertEqual((event["event"], event["why"]), ("error", "local"))
        self.assertNotIn("private", event["text"])

    def test_a_missing_model_is_told_in_plain_words(self):
        with tempfile.TemporaryDirectory() as empty, patch.object(L.indic_ear, "ROOT", Path(empty)):
            events = self.run_main(None, make=L.indic_ear.Indic)
        self.assertEqual([event["event"] for event in events if event["event"] != "loading"], ["error"])
        self.assertEqual(
            events[-1]["text"], "The speech model is missing. Somebody has to run tools\\get_languages.py once."
        )

    def test_a_code_read_out_arrives(self):
        final = next(one for one in self.run_main(lambda pcm, names: ("482 913.", 0.9)) if one["event"] == "final")
        self.assertEqual(final["text"], "482 913.")
        self.assertGreaterEqual(final["ms"], 0, "how long after the voice")

    def test_the_length_of_the_pause_comes_with_the_start(self):
        frames = [VOICE] * 6 + [QUIET] * 9 + [VOICE] * 6 + [QUIET] * 25
        for args, phrases in (((), 2), (("--pause", "2"), 1)):
            events = self.run_main(lambda pcm, names: ("Open Paint tomorrow.", 0.9), *args, frames=frames)
            self.assertEqual(len([e for e in events if e["event"] == "final"]), phrases, args)


class Hints(unittest.TestCase):
    def test_own_words_count_from_the_next_phrase_on(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "words.txt"
            self.assertEqual(L.own_words(str(file)), [])
            self.assertEqual(L.own_words(""), [])
            file.write_text("Kaveen\n\nAsha Rao\n", "utf-8")
            self.assertEqual(L.own_words(str(file)), ["Kaveen", "Asha Rao"])
            file.write_text("\n".join(f"word{n}" for n in range(90)), "utf-8")
            self.assertEqual(L.own_words(str(file))[-1], "word89")
            self.assertLessEqual(len(L.own_words(str(file))), 60)
            file.write_bytes(b"\xff\xfe\x00")
            self.assertEqual(L.own_words(str(file)), [])


@unittest.skipUnless(
    all(path.exists() for path in (*L.indic_ear.files(), silero.FOLDER / "whisper.dll", silero.MODEL)),
    "the speech model is not installed",
)
class Noise(unittest.TestCase):
    def sound(self, seconds):
        """A room without a voice: a fan, hiss, mains hum, typing, a door, a squeaking chair, a phone that rings."""
        chance, out, low = random.Random(7), array.array("h"), 0.0
        for n in range(seconds * 16000):
            t = n / 16000
            white = chance.gauss(0, 1)
            low = 0.985 * low + white
            part = int(t / 10) % 6
            value = 60 * low + 90 * white + 150 * math.sin(2 * math.pi * 50 * t)
            if part == 1 and n % 2300 < 90:
                value += 9000 * math.exp(-(n % 2300) / 18) * white
            elif part == 2:
                value += 350 * low
            elif part == 3 and n % 48000 < 3000:
                value += 14000 * math.exp(-(n % 48000) / 700) * math.sin(2 * math.pi * 85 * t)
            elif part == 4 and n % 32000 < 5000:
                value += 5000 * math.sin(2 * math.pi * (900 + 400 * math.sin(9 * t)) * t)
            elif part == 5 and n % 32000 < 16000:
                value += 4000 * math.sin(2 * math.pi * (440 if int(t * 20) % 2 else 480) * t)
            out.append(max(-32768, min(32767, int(value))))
        return out.tobytes()

    @classmethod
    def setUpClass(cls):
        cls.model = L.indic_ear.Indic(False, "en")
        cls.addClassCleanup(cls.model.close)

    def test_two_minutes_of_noise_are_no_command(self):
        """The pause detector keeps most of it out."""
        events, pcm = [], self.sound(120)
        ear = L.Ear(
            silero.Silero(),
            lambda kind, **more: events.append((kind, more.get("text"))),
            lambda: ["Asha Rao", "Settings", "Library"],
        )
        writer = threading.Thread(target=ear.work, args=(self.model.read,), daemon=True)
        writer.start()
        for at in range(0, len(pcm), L.FRAME):
            ear.feed(pcm[at : at + L.FRAME])
            ear.rest(30)
        ear.close()
        writer.join(5)
        self.assertEqual([event for event in events if event[0] == "final"], [])

    def test_noise_that_reaches_the_model_is_nothing_either(self):
        pcm = self.sound(60)
        for at in range(0, 60, 5):
            self.assertEqual(
                self.model.read(pcm[at * 32000 : (at + 2) * 32000], ["Asha Rao", "Settings", "Library"]),
                ("", 0.0),
                f"second {at}",
            )


class Words(unittest.TestCase):
    def test_numbers_are_words_too(self):
        for text, sure, meant in (
            ("482 913.", 0.9, True),
            ("4 8 2 9", 0.4, True),
            ("7.", 0.9, True),
            ("12", 0.8, True),
            ("7.", 0.4, False),
            ("...", 0.9, False),
            ("", 0.9, False),
        ):
            self.assertEqual(L.meant(text, sure), meant, (text, sure))

    def test_which_sentences_are_unfinished(self):
        for text in ("Open Notepad and", "Research the", "Write milk, eggs,", "Send it to", "Open Notepad and then"):
            self.assertTrue(L.unfinished(text), text)
        for text in ("Open Notepad.", "Stop.", "Turn it on.", "What is it for?", "Log in.", "Go on."):
            self.assertFalse(L.unfinished(text), text)

    def test_only_names_are_taken_from_the_screen(self):
        rows = [
            dict(title=t, kind=k)
            for t, k in (
                ("Asha Rao, 2 unread messages, 10:42 PM", 50007),
                ("Kaveen Anna 10:05 PM did you eat", 50029),
                ("Settings", 50000),
                ("12:45", 50020),
                ("https://example.org/a?b=c", 50005),
                ("The whole long paragraph of a page that nobody would ever call by its name", 50005),
                ("Settings", 50005),
                ("", 50000),
                ("PIN 4471", 50000),
                ("Minimize", 50000),
            )
        ]
        self.assertEqual(L.names_of(rows), ["Asha Rao", "Kaveen Anna", "Settings"])

    def test_titles_of_songs_and_films_are_names_too(self):
        rows = [
            dict(title=t, kind=50000)
            for t in (
                "Play Kitna Pyaara Tujhe Rabne Banaya",
                "Kitna Pyaara Tujhe Rabne Banaya",
                "Play Blinding Lights by Omar Vey",
                "Play",
                "Play all",
                "Next",
                "Play Viva la Vida - Coldplay - 4 minutes, 2 seconds",
                "Hymn for the Weekend (Official Video)",
            )
        ]
        self.assertEqual(
            L.names_of(rows),
            [
                "Kitna Pyaara Tujhe Rabne Banaya",
                "Blinding Lights",
                "Omar Vey",
                "Play all",
                "Next",
                "Viva la Vida",
                "Hymn for the Weekend",
            ],
        )

    def test_a_name_with_a_number_is_offered_without_it(self):
        """Numbers are never offered: they are heard, or they are wrong."""
        rows = [dict(title=t, kind=50005) for t in ("90s Tollywood Romance", "Hot Top 50", "4711", "2 unread")]
        self.assertEqual(L.names_of(rows), ["Tollywood Romance", "Hot Top", "unread"])

    def test_songs_on_the_page_come_under_their_own_names(self):
        """Some pages glue the number of plays and the singer to the title."""
        area, link = (0, 0, 1000, 800), "https://gaana.com/song/tu-mil-jaaye"
        rows = [
            dict(
                title="1kTu Mil JaayeOmar-Vey",
                kind=50005,
                rect=(100, 100, 400, 60),
                enabled=True,
                selected=False,
                value=link,
            ),
            dict(title="Tu Mil Jaaye", kind=50005, rect=(160, 105, 90, 20), enabled=True, selected=False, value=link),
            dict(title="Search", kind=50000, rect=(10, 10, 60, 20), enabled=True, selected=False, value=""),
        ]
        self.assertEqual(L.names_on(rows, area)[0], "Tu Mil Jaaye")
        self.assertIn("Search", L.names_on(rows, area))

    def test_a_chat_is_named_in_front_of_its_last_message(self):
        rows = [
            dict(title="Meena Iyer can you please call me back when you are home again tonight", kind=50007),
            dict(title="Noor ok", kind=50007),
        ]
        self.assertTrue(L.names_of(rows)[0].startswith("Meena Iyer"))
        self.assertEqual(L.names_of(rows)[1], "Noor ok")

    def test_a_long_list_keeps_its_end(self):
        rows = [
            dict(title="Name " + "".join(chr(97 + int(c)) for c in str(n)) + " Song", kind=50000) for n in range(200)
        ]
        self.assertEqual(len(L.names_of(rows)), 200)


if __name__ == "__main__":
    unittest.main()
