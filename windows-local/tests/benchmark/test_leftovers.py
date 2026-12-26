"""What a cut-off task leaves behind is removed, and nothing else."""

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ffdrive.leftovers import tidy


class Leftovers(unittest.TestCase):
    def test_only_old_stores_go(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            for name, file, hours in (
                ("ffdrive-old", "tasks.sqlite", 3),
                ("ffdrive-new", "tasks.sqlite", 0),
                ("ffdrive-else", "letter.txt", 3),
                ("other", "tasks.sqlite", 3),
            ):
                (root / name).mkdir()
                (root / name / file).write_text("x")
                for path in (root / name / file, root / name):
                    os.utime(path, (time.time() - hours * 3600,) * 2)
            self.assertEqual(tidy(root), 1)
            self.assertEqual(sorted(p.name for p in root.iterdir()), ["ffdrive-else", "ffdrive-new", "other"])


if __name__ == "__main__":
    unittest.main()
