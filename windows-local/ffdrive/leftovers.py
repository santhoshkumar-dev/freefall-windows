"""A task that is cut off cannot tidy up. Its small store holds the words of the request, so the next one removes it."""

from __future__ import annotations

import shutil
import tempfile
import time
from pathlib import Path


def tidy(folder=None, age=3600.0):
    """Removes stores of tasks that are over for long. Anything that holds another file is left alone."""
    gone = 0
    for old in Path(folder or tempfile.gettempdir()).glob("ffdrive-*"):
        try:
            files = list(old.iterdir())
            if (
                any(not f.is_file() or not f.name.startswith("tasks.sqlite") for f in files)
                or time.time() - max(f.stat().st_mtime for f in (old, *files)) < age
            ):
                continue
            shutil.rmtree(old)
            gone += 1
        except OSError:
            pass  # in use, or not ours to remove
    return gone
