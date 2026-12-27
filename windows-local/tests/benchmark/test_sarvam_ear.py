"""Sarvam as the ear, with a stand-in for its service: nothing is sent to the real one, and nothing is paid.

app/brain/python/python.exe -B tests/benchmark/test_sarvam_ear.py
"""

import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests/benchmark")]
from websockets.sync.server import serve  # noqa: E402
from ffdrive import far_ear as F, local_ear as L, sarvam_ear as S  # noqa: E402
from test_far_ear import Away, tone  # noqa: E402


class Case(unittest.TestCase):
    def setUp(self):
        self.turns, self.asked, self.lines, self.dumb, self.words = [], [], [], False, None
        self.live = "on the way"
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
                    line.send(
                        json.dumps(
                            dict(event="transcript.partial", utterance_idx=len(self.turns) - 1 - first, text=self.live)
                        )
                    )
                continue
            event = json.loads(message)["event"]
            if event == "speech_start":
                self.turns.append(bytearray())
            elif event == "speech_end" and not self.dumb:
                line.send(
                    json.dumps(
                        dict(
                            event="transcript.final",
                            utterance_idx=len(self.turns) - 1 - first,
                            text=(self.words(len(self.turns[-1]) // 1600) if callable(self.words) else self.words)
                            or f"Phrase of {len(self.turns[-1]) / 16000:.1f} seconds.",
                        )
                    )
                )

    def far(self, near=None, key="good", code="ta", hints=lambda: ("Leo",), **more):
        line = S.Line(key, code, hints, self.way)
        self.addCleanup(line.close)
        self.told = []
        return F.Far(line, near or Away(), code, tell=self.told.append, **more)

    def stream(self, far, pcm, upto=None):
        far.begin([pcm[:3200]])
        for at in range(3200, upto or len(pcm), 3200):
            far.more(pcm[at : at + 3200])
        time.sleep(0.1)


class Service(Case):
    def test_what_it_is_asked_for(self):
        self.far()
        self.assertEqual(
            {key: self.asked[0][key] for key in ("language_code", "mode", "endpointing", "encoding")},
            dict(language_code="ta-IN", mode="codemix", endpointing="manual", encoding="mulaw"),
        )
        self.assertEqual(json.loads(self.asked[0]["keyterms"]), ["Leo"])
        self.assertEqual((S.language("en"), S.language("bho"), S.language("auto")), ("en-IN", "hi-IN", "auto"))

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
        self.stream(far, tone(0.2, 300))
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
        near = Away(spell=("alpha seven", 0.9), call=("", 0.0))
        far = self.far(near, here=lambda: True)
        far.asked = lambda: True
        self.stream(far, tone(1))
        self.assertEqual(far.read(tone(1))[0], "alpha seven")
        far.asked = lambda: False
        self.assertEqual(far.read(tone(1)), ("", 0.0))
        self.assertEqual(self.turns, [])
        near.answers["call"] = ("hey leo", 0.9)
        self.words = "Hey Leo."
        self.assertEqual(far.read(tone(1))[0], "Hey Leo.")

    def test_a_key_that_is_not_taken(self):
        with patch.object(F, "BACK", 0.2):
            far = self.far(Away(call=("stop", 0.9)), key="bad")
            self.assertTrue(far.line.refused)
            self.assertEqual(far.read(tone(1))[0], "stop")
        self.assertEqual(self.told, [f"{S.REFUSED} Meanwhile I only know my name and “stop”."])

    def test_a_connection_that_breaks_off_is_made_again(self):
        far, pcm = self.far(), tone(1)
        self.stream(far, pcm)
        self.lines[-1].close()
        time.sleep(0.1)
        self.assertEqual(far.read(pcm)[0], "Phrase of 1.0 seconds.")

    def test_without_an_answer_the_words_on_the_way_count(self):
        far, pcm = self.far(), tone(1)
        self.dumb = True
        self.stream(far, pcm)
        with patch.object(S, "SLOW", 0.2):
            self.assertEqual(far.read(pcm)[0], "on the way")


class Voice:
    """A pause detector that hears a voice in every sound that is not silence."""

    def speech(self, frame, now):
        return any(frame)

    def reset(self):
        pass


class Ahead(Case):
    """The finished words are asked for at the first short pause, not only when the phrase is over."""

    def hear(self, *script, pause=L.PAUSE, here=lambda: False, writes=0.0, near=None):
        """`script`: so many frames of voice (above 0) and of silence (below 0). -> [(event, fields, frames fed so far)]"""
        events, self.fed = [], 0
        far = self.far(near, code="auto", hints=lambda: (), here=here)
        self.assertTrue(far.line.back(3))
        one = L.Ear(Voice(), lambda event, **fields: events.append((event, fields, self.fed)), pause=pause, far=far)
        far.rank, one.writes = lambda: one.rank, writes
        threading.Thread(target=one.work, args=(far.read,), daemon=True).start()
        for count in script:
            for frame in range(abs(count)):
                one.feed(tone(0.1, 440) if count > 0 else bytes(L.FRAME))
                time.sleep(0.02)  # the words on the way arrive
                one.rest()
                self.fed += 1
        one.rest()
        one.close()
        return events

    def final(self, events):
        """(its words, how many frames of silence had gone by)"""
        return [(fields["text"], at) for event, fields, at in events if event == "final"]

    def test_the_finished_words_are_there_before_the_pause_is_over(self):
        self.words = "Tell her that I come tomorrow."
        events = self.hear(10, -14)
        self.assertEqual(self.final(events), [("Tell her that I come tomorrow.", 10 + L.ENOUGH - 1)])
        self.assertEqual(
            [len(turn) // 1600 for turn in self.turns], [10 + L.LOOK], "the silence after it costs nothing"
        )

    def test_who_goes_on_after_a_short_pause_is_heard_as_one_sentence(self):
        self.words = lambda frames: "Open YouTube." if frames < 15 else "Open YouTube and look for the moon."
        events = self.hear(8, -3, 8, -14)
        self.assertEqual([text for text, _ in self.final(events)], ["Open YouTube and look for the moon."])
        self.assertEqual([len(turn) // 1600 for turn in self.turns], [8 + L.LOOK, 8 + 3 + 8 + L.LOOK])

    def test_a_full_stop_of_the_service_does_not_end_half_a_sentence(self):
        for words in ("Open YouTube Music and play.", "Write a mail to.", "Search for."):
            self.words = words
            self.assertEqual(self.final(self.hear(8, -16)), [(words, 8 + L.WAIT - 1)], words)

    def test_a_known_command_counts_as_soon_as_its_words_are_finished(self):
        self.live, self.words = "scroll", "Scroll down."
        self.assertEqual(self.final(self.hear(8, -14)), [("Scroll down.", 8 + L.LOOK - 1)])

    def test_a_known_command_is_asked_for_even_earlier(self):
        self.live, self.words = "Scroll down", "Scroll down."
        self.assertEqual(self.final(self.hear(8, -14)), [("Scroll down.", 8 + L.LOOK - 1)])
        self.assertEqual([len(turn) // 1600 for turn in self.turns], [8 + 1])

    def test_what_closes_something_gets_a_moment_more(self):
        self.live = self.words = "Close this."
        self.assertEqual(self.final(self.hear(8, -14)), [("Close this.", 8 + L.ENOUGH - 1)], "“close this … tab”")

    def test_the_words_on_the_way_are_told_at_the_pause(self):
        self.live, self.words = "Open YouTube", "Open YouTube Music."
        told = [fields["text"] for event, fields, _ in self.hear(8, -14) if event == "partial" and fields["paused"]]
        self.assertEqual(
            told, ["Open YouTube", "Open YouTube Music."], "an app may be opened before the finished words are there"
        )

    def test_stop_waits_for_nothing(self):
        self.live, self.dumb = "Stop", True
        with patch.object(S, "SLOW", 0.4):
            self.assertEqual(self.final(self.hear(8, -14)), [("Stop", 8 + L.LOOK - 1)])

    def test_somebody_who_pauses_often_is_not_paid_for_again_and_again(self):
        self.words = "Tell her that I come tomorrow."
        self.hear(6, -3, 6, -3, 6, -3, 6, -14)
        self.assertLessEqual(len(self.turns), 1 + L.AHEAD)

    def test_a_long_phrase_and_a_dictated_one_are_sent_once(self):
        self.words = "Tell her that I come tomorrow."
        self.hear(L.SOON + 5, -3, 6, -14)
        self.assertEqual(len(self.turns), 1)
        self.turns.clear()
        self.hear(8, -3, 8, -14, writes=time.monotonic() + 60)
        self.assertEqual(len(self.turns), 1)

    def test_who_set_a_longer_pause_gets_it(self):
        self.words = "Tell her that I come tomorrow."
        self.assertEqual(self.final(self.hear(8, -14, pause=10))[0][1], 8 + 10 - 1)
        self.assertEqual(len(self.turns), 1)

    def test_what_stays_on_this_pc_is_not_asked_for(self):
        self.hear(8, -14, here=lambda: True, near=Away(call=("", 0.0)))
        self.assertEqual(self.turns, [])

    def test_a_service_that_does_not_answer_ahead_changes_nothing(self):
        self.live, self.dumb = "Tell her that I come tomorrow", True
        with patch.object(S, "SLOW", 0.2):
            self.assertEqual([text for text, _ in self.final(self.hear(8, -14))], ["Tell her that I come tomorrow"])

    def test_how_long_it_took_is_told(self):
        self.words = "Tell her that I come tomorrow."
        fields = next(fields for event, fields, _ in self.hear(8, -14) if event == "final")
        self.assertGreater(fields["ms"], 20)
        self.assertLess(fields["ms"], 3000)


class Hints(unittest.TestCase):
    def test_no_name_of_freefall_is_a_hint(self):
        """With “Freefall” as a hint every unclear short command became “Freefall.”: “pause it” with music under it."""
        lines = []
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(S, "Line", lambda key, code, hints, *way: lines.append(hints())),
            patch.object(F, "Far", lambda *_: None),
            patch.object(F, "Near", lambda *_: None),
            patch("ffdrive.cloud.credential", lambda *_: "key"),
            patch.object(L.called, "name", "Nova"),
        ):
            words = Path(folder) / "words.txt"
            words.write_text("Meera\nThirumalai\n", "utf-8")
            L.distant({"--server": "sarvam"}, "ta", None)
            L.distant({"--server": "sarvam", "--words": str(words)}, "ta", None)
        self.assertEqual(lines, [[], ["Thirumalai", "Meera"]])


class InTheEar(unittest.TestCase):
    def finals(self, words):
        class Voice:
            def speech(self, frame, now):
                return any(frame)

            def reset(self):
                pass

        class Far:
            excuse, settles = "", True

            def begin(self, frames):
                pass

            def more(self, frame):
                pass

            def so_far(self):
                return ""

            def settle(self):
                return False

        events, ranks = [], []
        one = L.Ear(Voice(), lambda event, **fields: events.append((event, fields)), far=Far())

        def write(pcm, names):
            ranks.append(one.rank)
            return words + (" now." if one.rank == 0 else ""), 0.9

        threading.Thread(target=one.work, args=(write,), daemon=True).start()
        pcm = tone(1) + bytes(3200 * 14)
        for at in range(0, len(pcm), 3200):
            one.feed(pcm[at : at + 3200])
            time.sleep(0.01)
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
