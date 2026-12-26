"""The microphone without the sound of the loudspeaker. Pretended ways to it; nothing is recorded.

python -B tests/benchmark/test_microphone.py
"""

import array
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ffdesk import microphone as M


def tone(level, frames=1):
    return array.array("h", [level, -level] * (M.CHUNK // 4) * frames).tobytes()


class Way:
    off = False

    def __init__(self, category):
        self.category, self.coming, self.closed = category, bytearray(), False
        WAYS[category] = self

    def read(self):
        out, self.coming = self.coming, bytearray()
        return out

    def muted(self):
        return Way.off

    def close(self):
        self.closed = True


class Old:
    silent = 3.0

    def read(self, last=False):
        return bytearray(b"old")

    def close(self):
        pass


WAYS = {}


class Sound(unittest.TestCase):
    def setUp(self):
        self.now, self.plays = 100.0, False
        p = patch.object(M.time, "monotonic", lambda: self.now)
        p.start()
        self.addCleanup(p.stop)
        Way.off = False
        self.mic = M.Microphone(streams=Way, loud=lambda: self.plays, plain=Old)

    def hear(self, usual, cleaned, after=0.3):
        self.now += after
        WAYS[M.ORDINARY].coming += usual
        WAYS[M.SPEECH].coming += cleaned
        return bytes(self.mic.read())

    def test_in_a_quiet_room_nothing_is_changed(self):
        self.assertEqual(self.hear(tone(1000, 3), tone(900, 3)), tone(1000, 3))

    def test_while_something_plays_the_cleaned_one_counts(self):
        self.plays = True
        self.assertEqual(self.hear(tone(5000), tone(700)), tone(700))
        self.plays = False
        self.assertEqual(
            self.hear(tone(5000), tone(700), 0.5), tone(700), "a pause between two songs, or the end of the echo"
        )
        self.assertEqual(self.hear(tone(800), tone(700), 2), tone(800))

    def test_the_voice_stays_as_loud_as_it_was(self):
        for _ in range(5):
            self.hear(tone(1000), tone(4000))  # Windows makes it louder
        self.plays = True
        self.assertEqual(self.hear(tone(9000), tone(4000)), tone(1000))
        self.assertEqual(max(array.array("h", self.hear(tone(9000), tone(32000)))), 8000)

    def test_only_whole_frames_of_both(self):
        self.assertEqual(self.hear(tone(1000, 2) + b"1234", tone(900)), tone(1000))
        self.assertEqual(self.hear(b"", tone(900)), tone(1000))
        self.assertEqual(len(self.mic.sound), 4)

    def test_one_way_that_stops_makes_nobody_deaf(self):
        self.assertEqual(len(self.hear(tone(1000, 8), b"")), 8 * M.CHUNK)

    def test_silence_is_no_muted_microphone(self):
        for _ in range(40):
            self.hear(bytes(M.CHUNK), bytes(M.CHUNK))
        self.assertEqual(self.mic.silent, 0)
        Way.off = True
        for _ in range(11):
            self.hear(bytes(M.CHUNK * 10), bytes(M.CHUNK * 10), 1.1)
        self.assertGreater(self.mic.silent, 10)

    def test_a_pc_that_cannot_do_it_listens_as_before(self):
        def none(category):
            raise OSError("no echo cancellation")

        mic = M.Microphone(streams=none, plain=Old)
        self.assertEqual((bytes(mic.read()), mic.silent, mic.cleaning), (b"old", 3.0, False))
        self.plays, self.mic.clean = True, False
        self.assertEqual(self.hear(tone(5000), tone(700)), tone(5000), "it is switched off in the settings")

    def test_both_are_closed(self):
        self.mic.close()
        self.assertTrue(all(way.closed for way in WAYS.values()))


class Muted(unittest.TestCase):
    def test_how_long_there_was_no_sound_at_all(self):
        buffers = []

        def block(data):
            buffers.append(M.c.create_string_buffer(data, len(data)))
            return M._Header(M.c.addressof(buffers[-1]), len(data), len(data), None, 1)

        mic = M.Plain.__new__(M.Plain)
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
