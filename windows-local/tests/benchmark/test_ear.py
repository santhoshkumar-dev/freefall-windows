"""Nothing said may be lost: the voice worker with a fake microphone, a fake detector and a fake Google.

  app/brain/python/python.exe -B tests/benchmark/test_ear.py
"""
import asyncio
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ffdrive import live_session as L

VOICE, QUIET = b"\1" * L.FRAME, bytes(L.FRAME)


class Detector:
    def speech(self, frame, active): return frame[:1] == b"\1"
    def reset(self): pass


class Closed(Exception):
    pass


class Google:
    """Records what it is sent. `reply` decides what comes back after a phrase ends."""

    def __init__(self, reply=None):
        self.sent, self.out, self.phrases, self.reply = [], asyncio.Queue(), 0, reply or (lambda n: [])
        self.out.put_nowait({"setupComplete": {}})

    async def send(self, data):
        message = json.loads(data)
        if "setup" in message:
            self.setup = message["setup"]
            return
        kind = next(iter(message["realtimeInput"]))
        self.sent.append(kind)
        if kind == "activityEnd":
            self.phrases += 1
            for item in self.reply(self.phrases):
                self.out.put_nowait(item)

    async def recv(self):
        item = await self.out.get()
        if isinstance(item, Exception):
            raise item
        return json.dumps(item)


def words(text): return {"serverContent": {"inputTranscription": {"text": text}}}


class EarTest(unittest.TestCase):
    def run_session(self, script, *googles, words_wait=.15, idle=9):
        """`script(ear)` feeds frames. Each Google is one connection. Returns the events."""
        events = []

        async def go():
            ear = L.Ear(Detector(), lambda kind, **more: events.append((kind, more.get("text"))))
            feeding = asyncio.create_task(script(ear))
            for google in googles:
                try:
                    await asyncio.wait_for(L.session(google, ear, ear.notify), .45)
                except (Closed, asyncio.TimeoutError):
                    pass
            await feeding
            self.ear = ear
        with patch.object(L, "WORDS", words_wait), patch.object(L, "IDLE", idle):
            asyncio.run(go())
        return events

    @staticmethod
    async def say(ear, frames=4):
        for frame in [VOICE] * frames + [QUIET] * L.PAUSE:
            ear.feed(frame)
            await asyncio.sleep(0)

    def finals(self, events): return [text for kind, text in events if kind == "final"]

    def test_words_are_passed_on_at_once(self):
        """The model may stay silent or answer much later. The command must not wait for that."""
        google = Google(lambda n: [words("Open Edge.")])
        events = self.run_session(self.say, google)
        self.assertEqual(self.finals(events), ["Open Edge."])
        self.assertEqual(google.sent[0], "activityStart")
        self.assertEqual(google.sent.count("activityEnd"), 1)
        self.assertTrue(google.setup["realtimeInputConfig"]["automaticActivityDetection"]["disabled"])
        self.assertNotIn("activityHandling", google.setup["realtimeInputConfig"], "without interruption Google drops speech")
        self.assertLess(events.index(("hearing", None)), events.index(("quiet", None)))

    def test_the_first_sound_of_a_word_is_kept(self):
        async def script(ear):
            for _ in range(20):
                ear.feed(QUIET)
            await self.say(ear)
        google = Google(lambda n: [words("Stop.")])
        self.run_session(script, google)
        self.assertEqual(google.sent.count("audio"), L.LEAD - 1 + 4 + L.PAUSE)

    def test_interrupting_the_reply_loses_nothing(self):
        said = ["Open Edge.", "Open Kaveen Anna.", "Stop."]

        async def script(ear):
            for _ in said:
                await self.say(ear)
        google = Google(lambda n: [words(said[n - 1]), {"serverContent": {"interrupted": True}}, {"serverContent": {"turnComplete": True}}])
        self.assertEqual(self.finals(self.run_session(script, google)), said)

    def test_the_next_phrase_waits_for_the_words_of_the_last(self):
        async def script(ear):
            await self.say(ear)
            await self.say(ear)
        google = Google(lambda n: [])

        async def late(ear):
            await script(ear)
            await asyncio.sleep(.05)
            self.assertEqual(google.sent.count("activityStart"), 1)
            google.out.put_nowait(words("first"))
            await asyncio.sleep(.05)
            self.assertEqual(google.sent.count("activityStart"), 2)
            google.out.put_nowait(words("second"))
        self.assertEqual(self.finals(self.run_session(late, google, words_wait=.3)), ["first", "second"])

    def test_a_dropped_connection_repeats_the_phrase(self):
        async def script(ear):
            for _ in range(3):
                ear.feed(VOICE)
                await asyncio.sleep(.01)
            first.out.put_nowait(Closed())
            await asyncio.sleep(.02)
            await self.say(ear, 2)
        first, second = Google(), Google(lambda n: [words("Open Notepad.")])
        events = self.run_session(script, first, second)
        self.assertEqual(self.finals(events), ["Open Notepad."])
        self.assertEqual(second.sent.count("audio"), 1 + 2 + 2 + L.PAUSE, "the second connection gets the whole phrase")

    def test_words_lost_with_the_connection_are_asked_for_again(self):
        first = Google(lambda n: [Closed()])
        second = Google(lambda n: [words("Scroll down.")])
        self.assertEqual(self.finals(self.run_session(self.say, first, second)), ["Scroll down."])

    def test_a_goodbye_from_google_loses_nothing(self):
        first, second = Google(lambda n: [{"goAway": {"timeLeft": "10s"}}]), Google(lambda n: [words("New tab.")])
        self.assertEqual(self.finals(self.run_session(self.say, first, second)), ["New tab."])

    def test_noise_does_not_block_the_next_command(self):
        async def script(ear):
            await self.say(ear, 1)
            await self.say(ear)
        google = Google(lambda n: [] if n == 1 else [words("Go back.")])
        events = self.run_session(script, google)
        self.assertEqual(self.finals(events), ["Go back."])
        self.assertIn(("nothing", None), events)

    def test_late_words_still_count(self):
        google = Google()

        async def script(ear):
            await self.say(ear)
            await asyncio.sleep(.25)
            google.out.put_nowait(words("Open Paint."))
        self.assertEqual(self.finals(self.run_session(script, google)), ["Open Paint."])

    def test_an_old_command_is_not_run_after_a_long_outage(self):
        async def script(ear):
            await self.say(ear)
            ear.todo[0].ended -= L.LATE + 1
            await self.say(ear)
        google = Google(lambda n: [words("Close the tab.")])

        async def main(ear):
            await script(ear)
        events = []

        async def go():
            ear = L.Ear(Detector(), lambda kind, **more: events.append((kind, more.get("text"))))
            await main(ear)
            try:
                await asyncio.wait_for(L.session(google, ear, ear.notify), .3)
            except asyncio.TimeoutError:
                pass
        asyncio.run(go())
        self.assertEqual(google.phrases, 1)
        self.assertTrue(any(kind == "notice" for kind, _ in events))

    def test_a_silent_line_is_kept_open(self):
        async def script(ear):
            await asyncio.sleep(.2)
        google = Google()
        self.run_session(script, google, idle=.05)
        self.assertGreaterEqual(google.sent.count("audio"), 2)
        self.assertNotIn("activityStart", google.sent)

    def test_a_very_long_phrase_is_split_not_dropped(self):
        async def script(ear):
            await self.say(ear, 25)
        google = Google(lambda n: [words(f"part {n}")])
        with patch.object(L, "LONGEST", 10):
            events = self.run_session(script, google)
        self.assertEqual(self.finals(events), ["part 1", "part 2", "part 3"])


class Muted(unittest.TestCase):
    def test_how_long_there_was_no_sound_at_all(self):
        from ffdesk import live_voice as V
        buffers = []

        def block(data):
            buffers.append(V.c.create_string_buffer(data, len(data)))
            return V.Header(V.c.addressof(buffers[-1]), len(data), len(data), None, 1)
        mic = V.Microphone.__new__(V.Microphone)
        mic.handle, mic.silent, mic.enqueue = None, 0.0, lambda header: None
        mic.queue = [block(bytes(3200)) for _ in range(30)]
        mic.read()
        self.assertAlmostEqual(mic.silent, 3.0)
        mic.queue = [block(bytes(3200)) for _ in range(80)]
        mic.read()
        self.assertAlmostEqual(mic.silent, 11.0)
        self.assertEqual(bytes(mic.read()), b"")
        self.assertAlmostEqual(mic.silent, 11.0, msg="nothing delivered says nothing")
        mic.queue = [block(bytes(3000) + b"\1" + bytes(199))]
        mic.read()
        self.assertEqual(mic.silent, 0.0, "a quiet room is never quite silent")


if __name__ == "__main__":
    unittest.main()
