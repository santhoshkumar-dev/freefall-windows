"""The log of what Freefall does: what is in it, what never is, and that it can be switched off.

python -B tests/benchmark/test_journal.py
"""

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ffdesk import journal
from ffdrive.cloud import CloudError


class Log(unittest.TestCase):
    def setUp(self):
        self.place = tempfile.TemporaryDirectory()
        self.addCleanup(self.place.cleanup)
        self.folder = Path(self.place.name) / "activity"
        self.desk = NS(
            s=dict(cloud_provider="groq", cloud_models={"groq": "some-model"}, speech="ta"),
            listener=NS(far=lambda: "", any_language=lambda: False),
        )
        self.log = journal.Journal(self.desk, self.folder, live=True)

    def text(self):
        return (
            "".join(file.read_text("utf-8") for file in sorted(self.folder.glob("*.log")))
            if self.folder.exists()
            else ""
        )

    def kinds(self):
        return [line.split()[1] for line in self.text().splitlines()]

    def test_a_task_from_the_words_to_the_end(self):
        self.log.begin()
        self.log.heard("add a cube")
        self.log.event(dict(ev="start"))
        self.log.answered(
            dict(
                use="see",
                effort="low",
                image="x",
                text='The user says: "add a cube"\nIn front: Blender, window "Unsaved"\nmore',
            ),
            ("now: Add a cube\nhover at 500,300: 3D view\npress shift+a", dict(input=7000, cached=5700, output=30)),
            None,
            1.24,
        )
        self.log.event(dict(ev="progress", story=['hover "3D view": the pointer is there', "press shift+a: pressed"]))
        self.log.event(
            dict(
                ev="progress",
                story=[
                    'hover "3D view": the pointer is there',
                    "press shift+a: pressed",
                    "press enter: the picture changed",
                ],
            )
        )
        self.log.event(dict(ev="result", status="done", summary="A cube is there.", total_ms=4300, calls=2))
        text = self.text()
        self.assertEqual(self.kinds(), ["START", "HEARD", "LOOKS", "MODEL", "DID", "DID", "DID", "END"])
        for part in (
            "Freefall · groq · some-model · ear: Tamil",
            "add a cube",
            'Blender, window "Unsaved"',
            "may think: low",
            "1.2 s (in 7000, of it read again 5700, out 30): now: Add a cube / hover at 500,300: 3D view / press shift+a",
            "done after 4.3 s, 2 questions: A cube is there.",
        ):
            self.assertIn(part, text)

    def test_what_a_long_task_did_is_noted_once(self):
        lines = [f"click Next #{n}: a new page" for n in range(60)]
        self.log.event(dict(ev="start"))
        for n in range(1, 61):
            some = lines[:n]
            self.log.event(
                dict(ev="progress", story=[line for k, line in enumerate(some[:-20]) if k % 2][-20:] + some[-20:])
            )  # older lines drop out
        done = [line for line in self.text().splitlines() if "DID" in line]
        self.assertEqual([line.partition("DID     ")[2] for line in done], lines)
        self.log.event(dict(ev="start"))
        self.log.event(dict(ev="progress", story=[lines[-1]]))
        self.assertEqual(self.text().count(lines[-1]), 2, "the next task may do the same")

    def test_a_line_that_is_told_in_another_way_is_no_new_story(self):
        """26 December 2026: “it was about to be done” became “the picture changed”, and all lines before it were noted once more, fourteen times."""
        lines = [f'click "Number {n}": ok' for n in range(9)]
        self.log.event(dict(ev="progress", story=[*lines, 'click "Delete": it was about to be done']))
        self.log.event(dict(ev="progress", story=[*lines, 'click "Delete": another page is there', 'click "Next": ok']))
        self.log.event(
            dict(ev="progress", story=[*lines[4:], 'click "Delete": another page is there', 'click "Next": ok', "done"])
        )
        text = self.text()
        self.assertEqual([text.count(line) for line in lines], [1] * 9)
        self.assertEqual(
            [text.count(word) for word in ("about to be done", "another page is there", '"Next"')], [1, 1, 1]
        )

    def test_a_phrase_is_noted_once(self):
        self.log.heard("Click on payments", by="Reach")
        self.log.heard("Click on payments")
        self.assertEqual(self.text().count("Click on payments"), 1)

    def test_no_password_and_no_code(self):
        for said in (
            "my password is tiger77",
            "மேலே என் password வந்து tiger77",
            "मेरा password है tiger77",
            "the code is 482913",
            "S0mmer!tiger77",
            "K, X, B, T, seven, seven",
            "sk-tiger77tiger77tiger77tiger77",
        ):
            self.log.heard(said)
            self.log.write("SAYS", said)
            self.log.answered(
                dict(use="see", text=said), (f"now: Sign in\ntype Password #4: tiger77\nsay: {said}", {}), None, 1
            )
            self.log.event(dict(ev="progress", story=[f'click "Next": new: text "{said}"']))
            self.log.event(dict(ev="result", status="done", summary=said))
        self.log.event(dict(ev="progress", story=['new: text "Your verification code is 482913"']))
        text = self.text()
        self.assertIn("[kept private]", text)
        self.assertNotIn("482913", text)
        self.assertEqual(
            [line for line in text.splitlines() if "tiger77" in line and "type Password #4" not in line], []
        )

    def test_a_field_for_a_password_in_an_answer(self):
        self.log.answered(
            dict(use="see", text=""),
            ("type Password #4: tiger77\ntype PIN #5: 4821\ntype Message #6: see you at 5", {}),
            None,
            1,
        )
        self.assertNotRegex(self.text(), "tiger77|4821")
        self.assertIn("see you at 5", self.text())

    def test_what_is_dictated_is_only_counted(self):
        self.log.heard("dear Asha I will be late today", by="Dictation")
        self.assertIn("(7 words, for the text that is being written)", self.text())
        self.assertNotIn("Asha", self.text())

    def test_switched_off_nothing_is_written(self):
        for change in (dict(activity_log=False), dict(private=True)):
            with patch.dict(self.desk.s, change):
                self.log.heard("hello")
        self.log.live = False
        self.log.heard("hello")
        self.assertEqual(self.text(), "")

    def test_errors_and_odd_things_never_stop_anything(self):
        self.log.answered(dict(use="see"), None, CloudError("No internet.", "network"), 3)
        self.log.event({})
        self.log.event(dict(ev="progress"))
        self.log.event(dict(ev="failure", failure="ValueError", path="eyes.py:10"))
        self.log.write("SAYS", None)
        self.log.write("SAYS", "x" * 9000)
        self.assertIn("network", self.text())
        self.assertLess(max(map(len, self.text().splitlines())), 1700)
        self.log.folder = Path(self.place.name) / "file"
        self.log.folder.write_text("in the way", "utf-8")
        self.log.write("SAYS", "still fine")

    def test_old_days_go_and_all_of_it_can_be_deleted(self):
        self.folder.mkdir()
        for n in range(60):
            (self.folder / f"2020-01-{n:02d}.log").write_text("old", "utf-8")
        self.log.write("SAYS", "new")
        self.assertEqual(len(list(self.folder.glob("*.log"))), journal.DAYS)
        (self.folder / "mine.txt").write_text("not a log", "utf-8")
        with patch.object(journal, "RUNS", Path(self.place.name) / "runs"):
            self.log.clear()
        self.assertEqual([file.name for file in self.folder.iterdir()], ["mine.txt"])


if __name__ == "__main__":
    unittest.main()
