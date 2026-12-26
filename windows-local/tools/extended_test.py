"""Offline checks for Edge and deterministic routes."""

import sys, unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ffdrive import router as r, uia, media


class Routes(unittest.TestCase):
    def test_download(self):
        self.assertEqual(r.parse("download https://example.org/sample.csv").text, "download")
        for url in ["file:///test", "http://example.org/a", "https://127.0.0.1/a", "https://localhost/a"]:
            self.assertIsNone(r.parse("download " + url))

    def test_native_dialog(self):
        row = dict(title="What do you want to do with test.csv?", role="AXRow", layer="dialog")
        with patch.object(
            uia, "inspect", side_effect=[([], [row], False), ([], [dict(row, layer="document")], False), TimeoutError()]
        ):
            self.assertEqual(r.download_prompts(None), {row["title"]})
            self.assertFalse(r.download_prompts(None))
            self.assertIsNone(r.download_prompts(None))

    def test_arithmetic(self):
        for op in "+-*":
            self.assertEqual(r.parse("Compute 123 " + op + " 4").text, "123" + op + "4")
        self.assertIsNone(r.parse("calculate 1+2 and send the result"))

    def test_conflicting_sessions(self):
        rows = [dict(title="Example", artist="Voice", state=x) for x in ("Paused", "Playing")]
        self.assertEqual(media.status(rows, "Example"), "Ambiguous")
        self.assertEqual(media.status(rows, "Other"), "Unrelated")
        self.assertEqual(media.status(None, "Example"), "Unavailable")

    def test_question(self):
        plan = r.parse("Calculate")
        self.assertEqual(plan.kind, "clarify")
        context = "Calculate\nYou asked: " + plan.text + "\nThe user answered: "
        self.assertEqual(r.parse(context + "41 + 7").text, "41+7")
        self.assertIsNone(r.parse(context + "41 + 7 and send it"))

    def test_wrong_search(self):
        with patch.object(media, "address", return_value="https://music.youtube.com/search?q=old"):
            self.assertFalse(media.loaded(None, "https://music.youtube.com/search?q=new"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
