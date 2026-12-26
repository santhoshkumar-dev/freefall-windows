"""The watcher that starts Freefall again after a crash or a hang.

python -B tests/benchmark/test_watch.py
"""

import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from ffdesk import watch

APP = r"""
import os, sys, time
log, *lives = sys.argv[1:]
n = len(open(log).readlines()) if os.path.exists(log) else 0
open(log, "a").write(repr(os.environ.get("FREEFALL_WAS")) + "\n")
life = lives[min(n, len(lives) - 1)]
if life != "mute": os.write(1, b"alive\ndoing Write the letter\n")
if life == "hang": time.sleep(60)
if life == "long":
    for _ in range(12): time.sleep(.1); os.write(1, b"alive\n")
    sys.exit(0)
sys.exit(dict(quit=0, crash=3, again=77, mute=4)[life])
"""


class Watch(unittest.TestCase):
    def lives(self, *lives):
        with tempfile.TemporaryDirectory() as folder:
            app, log = Path(folder) / "app.py", Path(folder) / "log.txt"
            app.write_text(APP, "utf-8")
            began = time.monotonic()
            code = watch.keep([sys.executable, "-S", str(app), str(log), *lives], beat=0.2, missed=4, pause=0.01)
            return code, log.read_text().split("\n")[:-1], time.monotonic() - began

    def test_closed_by_the_user_it_stays_closed(self):
        self.assertEqual(self.lives("quit")[:2], (0, ["None"]))

    def test_after_a_crash_it_knows_what_was_interrupted(self):
        self.assertEqual(self.lives("crash", "quit")[:2], (0, ["None", "'Write the letter'"]))

    def test_restart_on_request_is_no_crash(self):
        self.assertEqual(self.lives("again", "quit")[:2], (0, ["None", "None"]))

    def test_a_hang_is_ended(self):
        code, starts, took = self.lives("hang", "quit")
        self.assertEqual((code, len(starts)), (0, 2))
        self.assertLess(took, 5)

    def test_a_long_life_is_no_hang(self):
        self.assertEqual(self.lives("long")[1], ["None"])

    def test_after_many_crashes_it_waits_longer_but_goes_on(self):
        with unittest.mock.patch.object(watch, "LONG", 0.05):
            code, starts, _ = self.lives(*["crash"] * (watch.TRIES + 3), "quit")
        self.assertEqual((code, len(starts)), (0, watch.TRIES + 4))

    def test_one_that_never_starts_is_not_tried_again(self):
        self.assertEqual(self.lives("mute")[:2], (4, ["None"]))


if __name__ == "__main__":
    unittest.main()
