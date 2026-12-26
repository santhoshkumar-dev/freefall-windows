"""The ear on a server, with a stand-in for the speech model: what goes there, what never does, and what happens when it is away.

app/brain/python/python.exe -B tests/benchmark/test_far_ear.py
"""

import array
import asyncio
import hashlib
import http.client
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "server")]
import ear  # noqa: E402
from ffdrive import called, far_ear as F, indic_ear, local_ear as L, windows_ear as W  # noqa: E402

KEY = "made-up-key"


def tone(seconds, level=8000):
    return array.array("h", (level if n // 40 % 2 else -level for n in range(int(seconds * 16000)))).tobytes()


class Model:
    """Instead of the speech model: it tells how much it has heard, takes as long as it is told to, and can be stopped."""

    def __init__(self):
        self.heard, self.slow, self.halt, self.words = [], 0.0, threading.Event(), None

    def load(self):
        def listen(sound, language, begins=""):
            self.halt.clear()
            self.heard.append((len(sound), language, begins))
            if self.halt.wait(self.slow):
                return None, "one two three four"
            words = self.words or f"{len(sound) / 16000:.1f} seconds in {language}"
            return words, words

        return listen, self.halt.set


class Away:
    """This PC without a speech model: only what Windows brings along."""

    def __init__(self, **heard):
        self.answers, self.asked = heard, []

    def whole(self):
        return None

    def heard(self, kind, pcm):
        self.asked.append(kind)
        return self.answers.get(kind, ("", 0.0))

    def close(self):
        pass


class Case(unittest.TestCase):
    def setUp(self):
        self.model, self.folder = Model(), tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        (Path(self.folder.name) / "keys.json").write_text(
            json.dumps({hashlib.sha256(KEY.encode()).hexdigest(): "somebody"})
        )
        self.port, self.server = 0, None
        self.start()
        self.addCleanup(self.stop)

    def start(self):
        ready = threading.Event()

        def run():
            async def serve():
                self.server = ear.Server(ear.Engine(self.model.load), ear.Keys(self.folder.name), ("en", "ta"))
                self.over = asyncio.Event()
                self.loop = asyncio.get_running_loop()
                async with self.server.serve("127.0.0.1", self.port) as door:
                    self.port = door.sockets[0].getsockname()[1]
                    ready.set()
                    await self.over.wait()

            asyncio.run(serve())

        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()
        self.assertTrue(ready.wait(5))

    def stop(self):
        if self.thread.is_alive():
            self.loop.call_soon_threadsafe(self.over.set)
            self.thread.join(5)

    def line(self, key=KEY):
        one = F.Line(f"http://127.0.0.1:{self.port}", key)
        self.addCleanup(one.close)
        one.back(3)
        return one

    def far(self, near=None, **more):
        self.told = []
        return F.Far(self.line(), near or Away(), "ta", tell=self.told.append, **more)

    def get(self, path, **headers):
        door = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        door.request("GET", path, headers=headers)
        answer = door.getresponse()
        return answer.status, answer.read().decode()


class Server(Case):
    def test_only_who_has_a_key_comes_in(self):
        self.assertEqual(self.get("/hear")[0], 401)
        self.assertEqual(self.get("/hear", Authorization="Bearer wrong")[0], 401)
        self.assertEqual(self.get("/hear", Authorization=KEY)[0], 401)
        self.assertEqual(self.get("/health")[0], 200)
        self.assertIn("Built with Indic-Transcribe-Flex", self.get("/")[1], "its license wants this")
        self.assertEqual(self.get("/keys/keys.json")[0], 404)
        other = self.line("wrong")
        self.assertFalse(other.up)
        self.assertTrue(other.refused)

    def test_a_key_can_be_taken_away(self):
        self.assertTrue(self.line().up)
        file = Path(self.folder.name) / "keys.json"
        when = file.stat().st_mtime_ns
        file.write_text("{}   ")
        os.utime(file, ns=(when, when))  # within the same tick of the clock
        self.assertFalse(self.line().up)

    def test_sound_arrives_as_it_was(self):
        sound = array.array("h", [0, 5, -5, 100, -100, 1000, -1000, 12000, -12000, 32767, -32768])
        back = [ear.LOUD[one] * 32768 for one in F.small(sound.tobytes())]
        for was, now in zip(sound, back):
            self.assertLessEqual(abs(was - now), max(8, abs(was) * 0.04), (was, now))

    def test_the_words_that_are_known_are_given_as_the_beginning(self):
        self.assertEqual(ear.sure("please open the chat with um"), "please open the chat")
        self.assertEqual(ear.sure("open the chat"), "", "one word is too little to go by")
        self.model.words = "please open the chat with um"
        line, pcm = self.line(), tone(3)
        line.look(pcm[:64000], 0, 32000, "en", 2)
        line.look(pcm, 0, 48000, "en", 0)
        line.look(pcm, 0, 48000, "ta", 0)
        self.assertEqual(
            [begins for *_, begins in self.model.heard],
            ["", "please open the chat", ""],
            "in another language they are others",
        )

    def test_silence_before_the_first_word_is_left_out(self):
        line = self.line()
        line.look(bytes(25600) + tone(2), 0, 44800, "en", 0)
        self.assertAlmostEqual(self.model.heard[0][0] / 16000, 2.2, delta=0.05)
        line.look(tone(0.3), 0, 4800, "en", 0)
        self.assertEqual(self.model.heard[1][0], 16000, "a very short one gets silence behind it")

    def test_what_is_over_goes_before_a_glance_at_half_a_sentence(self):
        self.model.slow = 5
        one, other, took = self.line(), self.line(), []
        glance = threading.Thread(target=lambda: took.append(one.look(tone(1), 0, 16000, "en", 2)))
        glance.start()
        time.sleep(0.3)
        self.model.slow = 0
        since = time.monotonic()
        self.assertEqual(other.look(tone(2), 0, 32000, "ta", 0), "2.0 seconds in ta")
        self.assertLess(time.monotonic() - since, 1)
        glance.join(2)
        self.assertEqual(took, [""])

    def test_nothing_is_written_down(self):
        with patch("builtins.print") as shown:
            self.model.words = "my secret plan"
            self.line().look(tone(1), 0, 16000, "en", 0)
            line = self.server.engine.report()
        self.assertNotIn("secret", str(shown.mock_calls) + line)


class Client(Case):
    def test_the_sound_goes_there_while_somebody_talks(self):
        far, pcm = self.far(), tone(2)
        far.begin([pcm[:3200], pcm[3200:6400]])
        for at in range(6400, len(pcm), 3200):
            far.more(pcm[at : at + 3200])
        with patch.object(far.line, "_new", side_effect=AssertionError("it is there already")):
            self.assertEqual(far.read(pcm), ("2.0 seconds in ta", indic_ear.SURE))

    def test_names_are_compared_here(self):
        far = self.far()
        self.model.words = "open Ashurao"
        self.assertEqual(far.read(tone(1), ["Asha Rao"])[0], "open Asha Rao")

    def test_a_password_never_goes_there(self):
        near, here = Away(spell=("capital mike alpha seven", 0.9)), [True]
        far, pcm = self.far(near, here=lambda: here[0]), tone(2)
        far.asked = lambda: True
        far.begin([pcm[:16000]])
        far.more(pcm[16000:])
        self.assertEqual(far.read(pcm)[0], "capital mike alpha seven")
        near.answers["spell"] = ("capital mike alpha seven", 0.1)
        self.assertEqual(far.read(pcm)[0], "")
        self.assertEqual(far.excuse, F.UNSURE)
        near.answers["spell"] = ("capital nine alpha", 0.95)
        self.assertEqual(far.read(pcm)[0], "", "behind “capital” stands a letter")
        time.sleep(0.2)
        self.assertEqual((self.model.heard, far.line.phrase), ([], 0), "neither its sound nor a question about it")
        here[0] = False

    def test_a_secret_that_is_asked_for_in_the_middle_of_a_phrase_stops_the_sound(self):
        here = [False]
        far, pcm = self.far(here=lambda: here[0]), tone(1)
        far.begin([pcm[:3200]])
        here[0] = True
        far.more(pcm[3200:6400])
        self.assertEqual(sum(map(len, far.line.sent.values())), 3200)

    def test_while_it_sleeps_only_its_name_is_let_through(self):
        near = Away(call=("", 0.0))
        far, pcm = self.far(near, here=lambda: True), tone(2)
        far.begin([pcm])
        self.assertEqual(far.read(pcm), ("", 0.0))
        near.answers["call"] = ("hey ada", 0.2)
        self.assertEqual(far.read(pcm), ("", 0.0), "that was somebody else")
        self.assertEqual(self.model.heard, [])
        near.answers["call"] = ("hey ada ...", 0.8)
        self.model.words = "Hey Ada, open my mail."
        self.assertEqual(far.read(pcm)[0], "Hey Ada, open my mail.")
        near.answers["call"] = ("stop", 0.9)
        self.assertEqual(far.read(pcm)[0], "stop")
        self.assertEqual(len(self.model.heard), 1, "“stop” needs no server")

    def test_the_server_goes_away_and_comes_back(self):
        near = Away(call=("stop", 0.9))
        far, pcm = self.far(near), tone(1)
        self.assertEqual(far.read(pcm)[0], "1.0 seconds in ta")
        self.stop()
        with patch.object(F, "BACK", 0.2):
            self.assertEqual(far.read(pcm)[0], "stop", "that has to work always")
            near.answers["call"] = ("hey leo", 0.4)
            self.assertEqual(far.read(pcm), ("", 0.0))
        self.assertEqual(self.told, [F.AWAY], "it is told once")
        self.start()
        self.assertTrue(far.line.back(5))
        self.assertEqual(far.read(pcm)[0], "1.0 seconds in ta")
        self.assertEqual(self.told, [F.AWAY, F.AGAIN])

    def test_the_speech_model_of_this_pc_takes_over_when_there_is_one(self):
        class Whole:
            latin = ""

            def read(self, pcm, names):
                return "Open my mail.", 0.9

        near = Away()
        near.whole = Whole
        far = self.far(near)
        self.stop()
        with patch.object(F, "BACK", 0.2):
            self.assertEqual(far.read(tone(1))[0], "Open my mail.")
        self.assertEqual(self.told, [F.AWAY_HERE])


class InTheEar(unittest.TestCase):
    def test_it_gets_each_piece_of_sound_and_learns_how_far_somebody_is(self):
        class Voice:
            def speech(self, frame, now):
                return any(frame)

            def reset(self):
                pass

        class Far:
            excuse = ""

            def __init__(self):
                self.sound, self.ranks = b"", []

            def begin(self, frames):
                self.sound = b"".join(frames)

            def more(self, frame):
                self.sound += frame

        far, events = Far(), []
        one = L.Ear(Voice(), lambda event, **fields: events.append((event, fields)), far=far)
        seen = []

        def write(pcm, names):
            seen.append((one.rank, len(pcm)))
            return "Open the mail", 0.9

        thread = threading.Thread(target=one.work, args=(write,), daemon=True)
        thread.start()
        pcm = bytes(3200 * 3) + tone(1) + bytes(3200 * 8)
        for at in range(0, len(pcm), 3200):
            one.feed(pcm[at : at + 3200])
            time.sleep(0.01)
        one.rest()
        self.assertTrue(far.sound.startswith(bytes(3200 * 3) + tone(1)))
        self.assertIn(1, [rank for rank, _ in seen], "a pause")
        self.assertIn("final", [event for event, _ in events])
        far.excuse = "Please say it slowly."
        with patch.object(L, "meant", lambda *_: False):
            for at in range(0, len(pcm), 3200):
                one.feed(pcm[at : at + 3200])
                time.sleep(0.01)
            one.rest()
        self.assertIn(("nothing", dict(told=True)), events)
        self.assertIn(("notice", dict(text="Please say it slowly.")), events)
        one.close()


class Quiet(unittest.TestCase):
    """A voice that is much quieter than the user's stays on the PC: nobody pays for a television in the next room."""

    def test_a_far_away_voice_is_not_sent(self):
        class Voice:
            def speech(self, frame, now):
                return any(frame)

            def reset(self):
                pass

        class Far:
            excuse, apart = "", False

            def __init__(self):
                self.begun, self.seen = 0, []

            def begin(self, frames):
                self.begun += 1

            def more(self, frame):
                pass

        far, mine = Far(), [False]
        one = L.Ear(Voice(), lambda event, **fields: None, far=far)
        one.owned = lambda: mine[0]
        threading.Thread(
            target=one.work,
            args=(lambda pcm, names: (far.seen.append(far.apart), ("Open the mail", 0.9))[1],),
            daemon=True,
        ).start()

        def say(level):
            pcm = tone(1, level) + bytes(3200 * 8)
            for at in range(0, len(pcm), 3200):
                one.feed(pcm[at : at + 3200])
                time.sleep(0.004)
            one.rest()

        say(900)
        self.assertEqual(far.begun, 1, "nobody knows yet how loud the user is")
        mine[0] = True
        for _ in range(4):
            say(8000)
        self.assertEqual(far.begun, 5)
        mine[0] = False
        far.seen.clear()
        say(900)
        self.assertEqual((far.begun, set(far.seen)), (5, {True}), "that was the television")
        say(5000)
        self.assertEqual(far.begun, 6, "the user, a little quieter")
        one.close()


class Beginning(unittest.TestCase):
    def test_its_other_name_is_known_when_the_recogniser_of_windows_starts(self):
        seen = []

        def distant(options, spoken, emit):
            seen.append((called.name, options["--server"]))
            raise OSError("that is enough")

        with (
            patch.object(L, "distant", distant),
            patch.object(sys, "argv", ["ear", "0", "--called", "Leo", "--server", "https://ear.example.com"]),
            patch.object(called, "name", ""),
            tempfile.TemporaryFile("w+", encoding="utf-8") as out,
            patch.object(sys, "stdout", out),
        ):
            L.main()
        self.assertEqual(seen, [("Leo", "https://ear.example.com")])


class Windows(unittest.TestCase):
    def test_what_it_listens_for(self):
        with patch.object(called, "name", "Leo"):
            rules = W.rules()
        self.assertIn("<item>leo</item>", rules["call"][0])
        self.assertIn("<item>freefall</item>", rules["call"][0])
        self.assertTrue(any("<item>stop</item>" in rule for rule in rules["call"]))
        self.assertNotRegex(rules["spell"][0], r"<item>\w</item>", "single letters sound too much alike")

    def test_a_character_that_cannot_be_is_not_typed(self):
        for text in ("capital mike alpha seven", "double three", "bravo at sign two done"):
            self.assertTrue(F.spelled(text), text)
        for text in ("capital nine alpha", "alpha capital", "double at sign"):
            self.assertFalse(F.spelled(text), text)


if __name__ == "__main__":
    unittest.main()
