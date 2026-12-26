"""Read-only observer for public pages: prints address, title and text; saves a window picture."""

import json
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from freefall._win32 import ensure_dpi_aware

ensure_dpi_aware()
import mss
import mss.tools
from ffdrive import media, parity, winutil

w = winutil.info(int(sys.argv[1]))
address = media.address(w) or ""
l, t, r, b = w.rect
rows, end = [], time.monotonic() + 12
while time.monotonic() < end:  # the browser fills in its page tree only after the first request
    rows = parity.scan(w, timeout=4) or rows
    if sum(len(e["title"]) for e in rows if e["rect"][1] > t + 130) > 300:
        break
    time.sleep(0.5)
with mss.MSS() as s:
    shot = s.grab(dict(left=max(0, l), top=max(0, t), width=r - max(0, l), height=b - max(0, t)))
    Path(sys.argv[2]).write_bytes(mss.tools.to_png(shot.rgb, shot.size))
print(
    json.dumps(
        dict(
            address=address,
            host=urlsplit(address if "://" in address else "https://" + address).hostname or "",
            title=w.title,
            text=" ".join(e["title"] for e in rows if e["title"]),
            tabs=sum(e["role"] == "AXTab" for e in rows),
        )
    )
)
