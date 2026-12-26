"""Local, non-injecting regression tests. Run under the bundled interpreter."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import unittest
from PIL import Image
from freefall.commands import parse_line
from freefall.elements import parse_table
from ffdrive import uia, parity, host


class Engine(unittest.TestCase):
    def test_frame_gate(self):
        gate = parity.FrameGate()
        img = Image.new("L", (256, 160), 0)
        self.assertTrue(gate.check(img, 0)[1])
        img.putpixel((18, 25), 6)
        self.assertFalse(gate.check(img, 0.5)[0])
        self.assertEqual(gate.check(img, 1.0)[:2], (True, False))
        img.putpixel((18, 25), 7)
        self.assertTrue(gate.check(img, 1.1)[1])
        self.assertEqual(gate.dirty, (18, 25, 19, 26))
        self.assertTrue(gate.check(img.resize((512, 320)), 1.2)[1])

    def test_redact(self):
        img = Image.new("RGB", (1024, 768), "white")
        parity.redact(img, (-1024, 0, 0, 768), [(-1000, 25, 80, 25)])
        self.assertEqual(img.getpixel((24, 25)), (0, 0, 0))
        self.assertEqual(img.getpixel((110, 25)), (255, 255, 255))

    def test_elements(self):
        items = [
            dict(role="AXButton", title="Search", rect=(-500, 100, 100, 30), enabled=True),
            dict(role="AXTextField", title="Query", rect=(-700, 60, 150, 40), enabled=True),
            dict(role="AXButton", title="Other", rect=(100, 120, 40, 50), enabled=True),
        ]
        rows, refs, truncated = uia.numbered(items, (-1000, 0, 0, 800), 500, 400)
        table = parse_table(dict(table="test", frame_seq=1, frame=[500, 400], elements=rows))
        self.assertEqual(len(table), 2)
        self.assertEqual(table.get(1)["x"], 150)
        self.assertEqual(parse_line('type #1 "Jev"', elements=table).verb, "el_type")
        self.assertEqual(parse_line("press #2", elements=table).verb, "el_press")
        self.assertEqual(parse_line("focus #1", elements=table).verb, "el_focus")
        self.assertFalse(uia.same(refs[1], dict(refs[1], title="Changed")))
        self.assertFalse(uia.same(refs[1], dict(refs[1], rect=(-698, 60, 150, 40))))
        self.assertTrue(uia.same(refs[1], dict(refs[1], rect=(-699, 60, 150, 40))))
        self.assertEqual(len(uia.numbered(items * 100, (-1000, 0, 0, 800), 500, 400)[0]), 150)

    def test_scope(self):
        self.assertNotIn("claude.exe", host.task_scope("open Notepad"))
        self.assertIn("claude.exe", host.task_scope("Open Claude"))

    def test_background_mask(self):
        parts = parity.visible_parts((0, 0, 10, 10), [(2, 2, 4, 5)])
        self.assertEqual(sum(w * h for x, y, w, h in parts), 94)


if __name__ == "__main__":
    unittest.main(verbosity=2)
