"""Sarvam as the ear, with a stand-in for its service: nothing is sent to the real one, and nothing is paid.

  app/brain/python/python.exe -B tests/benchmark/test_sarvam_ear.py
"""
import json
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests/benchmark")]
from websockets.sync.server import serve                                            # noqa: E402
from ffdrive import far_ear as F, indic_ear, local_ear as L, sarvam_ear as S        # noqa: E402
from test_far_ear import Away, tone                                                 # noqa: E402


class Case(unittest.TestCase):
    def setUp(self):
        self.turns, self.asked, self.lines, self.dumb, self.words = [], [], [], False, None
        self.server = serve(self.talk, "127.0.0.1", 0, compression=None)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)
        self.way = f"ws://127.0.0.1:{self.server.socket.getsockname()[1]}/?"

    def talk(self, line):
        self.asked.append({key: value[0] for key, value in parse_qs(urlsplit(line.request.path).query).items()})
        self.lines.append(line)
        if line.request.headers["api-subscription-key"] != "good":
            return line.close(1003, "invalid_subscription_key")
        line.send('{"event": "session.begin"}')
        first = len(self.turns)
        for message in line:
            if isinstance(message, bytes):
                self.turns[-1] += message
                if len(self.turns[-1]) % 4800 == 0:
                    line.send(json.dumps(dict(event="transcript.partial", utterance_idx=len(self.turns) - 1 - first, text="on the way")))
                continue
            event = json.loads(message)["event"]
            if event == "speech_start":
                self.turns.append(bytearray())
            elif event == "speech_end" and not self.dumb:
                line.send(json.dumps(dict(event="transcript.final", utterance_idx=len(self.turns) - 1 - first, text=self.words or f"Phrase of {len(self.turns[-1]) / 16000:.1f} seconds.")))

    def far(self, near=None, key="good", code="ta", hints=lambda: ("Leo",), **more):
        line = S.Line(key, code, hints, self.way)
        self.addCleanup(line.close)
        self.told = []
        return F.Far(line, near or Away(), code, tell=self.told.append, **more)

    def stream(self, far, pcm, upto=None):
        far.begin([pcm[:3200]])
        for at in range(3200, upto or len(pcm), 3200):
            far.more(pcm[at:at + 3200])
        time.sleep(.1)


class Service(Case):
    def test_what_it_is_asked_for(self):
        self.far()
        self.assertEqual({key: self.asked[0][key] for key in ("language_code", "mode", "endpointing", "encoding")}, dict(language_code="ta-IN", mode="codemix", endpointing="manual", encoding="mulaw"))
        self.assertEqual(json.loads(self.asked[0]["keyterms"]), ["Leo"])
        self.assertEqual((S.language("en"), S.language("bho")), ("en-IN", "hi-IN"))

    def test_words_on_the_way_and_the_finished_ones(self):
        far, pcm = self.far(), tone(2)
        self.stream(far, pcm)
        far.rank = lambda: 1
        self.assertEqual(far.read(pcm)[0], "on the way")
        far.rank = lambda: 0
        self.assertEqual(far.read(pcm)[0], "Phrase of 2.0 seconds.")
        self.assertEqual(far.read(pcm)[0], "Phrase of 2.0 seconds.")
        self.assertEqual(len(self.turns), 1, "every second of sound is paid only once")
        self.stream(far, tone(1, 5000))
        self.assertEqual(far.read(tone(1, 5000))[0], "Phrase of 1.0 seconds.")

    def test_a_click_that_nobody_asks_about_is_closed(self):
        far = self.far()
        self.stream(far, tone(.2, 300))
        self.stream(far, tone(1))
        self.assertEqual(far.read(tone(1))[0], "Phrase of 1.0 seconds.")

    def test_a_long_phrase_is_one_piece(self):
        far, pcm = self.far(), tone(35)
        self.assertEqual(far.read(pcm)[0], "Phrase of 35.0 seconds.")

    def test_names_of_the_screen_are_compared_here(self):
        far = self.far(code="en")
        self.words = "Open Ashurao."
        self.assertEqual(far.read(tone(1), ["Asha Rao"])[0], "Open Asha Rao.")
        self.assertNotIn("Asha", str(self.asked))

    def test_passwords_and_sleep_stay_here(self):
        near = Away(spell=("alpha seven", .9), call=("", 0.0))
        far = self.far(near, here=lambda: True)
        far.asked = lambda: True
        self.stream(far, tone(1))
        self.assertEqual(far.read(tone(1))[0], "alpha seven")
        far.asked = lambda: False
        self.assertEqual(far.read(tone(1)), ("", 0.0))
        self.assertEqual(self.turns, [])
        near.answers["call"] = ("hey leo", .9)
        self.words = "Hey Leo."
        self.assertEqual(far.read(tone(1))[0], "Hey Leo.")

    def test_a_key_that_is_not_taken(self):
        with patch.object(F, "BACK", .2):
            far = self.far(Away(call=("stop", .9)), key="bad")
            self.assertTrue(far.line.refused)
            self.assertEqual(far.read(tone(1))[0], "stop")
        self.assertEqual(self.told, [S.REFUSED])

    def test_a_connection_that_breaks_off_is_made_again(self):
        far, pcm = self.far(), tone(1)
        self.stream(far, pcm)
        self.lines[-1].close()
        time.sleep(.1)
        self.assertEqual(far.read(pcm)[0], "Phrase of 1.0 seconds.")

    def test_without_an_answer_the_words_on_the_way_count(self):
        far, pcm = self.far(), tone(1)
        self.dumb = True
        self.stream(far, pcm)
        with patch.object(S, "SLOW", .2):
            self.assertEqual(far.read(pcm)[0], "on the way")


class InTheEar(unittest.TestCase):
    def finals(self, words):
        class Voice:
            def speech(self, frame, now): return any(frame)
            def reset(self): pass

        class Far:
            excuse, settles = "", True
            def begin(self, frames): pass
            def more(self, frame): pass
        events, ranks = [], []
        one = L.Ear(Voice(), lambda event, **fields: events.append((event, fields)), far=Far())

        def write(pcm, names):
            ranks.append(one.rank)
            return words + (" now." if one.rank == 0 else ""), .9
        threading.Thread(target=one.work, args=(write,), daemon=True).start()
        pcm = tone(1) + bytes(3200 * 14)
        for at in range(0, len(pcm), 3200):
            one.feed(pcm[at:at + 3200])
            time.sleep(.01)
        one.rest()
        one.close()
        return [fields["text"] for event, fields in events if event == "final"], ranks

    def test_the_finished_words_count_and_a_known_command_does_not_wait_for_them(self):
        self.assertEqual(self.finals("Tell her that I come tomorrow")[0], ["Tell her that I come tomorrow now."])
        said, ranks = self.finals("Volume up")
        self.assertEqual(said, ["Volume up"])
        self.assertNotIn(0, ranks)


if __name__ == "__main__":
    unittest.main()
