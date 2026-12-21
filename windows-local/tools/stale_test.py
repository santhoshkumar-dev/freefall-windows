"""Stale-screenshot recovery test (harmless: only the fixture window is clicked).

The scripted planner answers turn 1 after 3 s with a click planned on the first
screenshot; meanwhile the fixture window moves 400 px. Drive must refuse the
stale click (no click lands), replan on a fresh frame, and click the new spot.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from ffdrive import winutil as wu  # noqa: E402

PYW = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Python" / "Python315" / "pythonw.exe"
tmp = Path(tempfile.gettempdir())
log, script = tmp / "ff-stale-fixture.jsonl", tmp / "ff-stale-script.json"
for p in (log, script):
    p.unlink(missing_ok=True)


def events():
    return [json.loads(x) for x in log.read_text("utf8").splitlines() if x.strip()] if log.exists() else []


fx = subprocess.Popen([str(PYW), str(ROOT / "tools" / "fixture.pyw"), str(log)])
while not any(e.get("ready") for e in events()):
    time.sleep(0.2)
cx, cy, cw, ch = next(e for e in events() if e.get("ready"))["canvas"]
w = next(x for x in wu.top_windows() if x.title == "Freefall input test fixture")
W, H = wu.virtual_screen()[2:]


def grid(x, y):
    return round(x * 1000 / W), round(y * 1000 / H)


g1 = grid(cx + 350, cy + 190)
script.write_text(json.dumps([{"delay": 3.0, "text": f"click {g1[0]} {g1[1]}\n"}]), "utf8")
host = subprocess.Popen([str(ROOT / "app/brain/python/python.exe"), "-I", "-B", str(ROOT / "ffdrive/host.py"),
                         "--config", str(ROOT / "fast.toml"), "--mode", "drive", "--no-router", "--focus-hwnd", str(w.hwnd),
                         "--text", "Click the middle of the grid canvas in the test fixture window", "--test-script", str(script),
                         "--max-turns", "4", "--seconds", "60"],
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=open(tmp / 'ff-stale-host.err', 'w'), text=True, cwd=str(ROOT))
time.sleep(1.2)  # the first frame is captured; the "model" is still thinking
import ctypes
from ctypes import wintypes
rc = wintypes.RECT()
wu.user32.GetWindowRect(w.hwnd, ctypes.byref(rc))
wu.user32.SetWindowPos(w.hwnd, 0, rc.left + 400, rc.top + 60, 0, 0, 0x0001 | 0x0004)  # move, keep size
time.sleep(0.5)
cx2, cy2 = cx + 400, cy + 60
g2 = grid(cx2 + 350, cy2 + 190)
script.write_text(json.dumps([{"delay": 3.0, "text": f"click {g1[0]} {g1[1]}\n"},
                              {"delay": 0.5, "text": f"click {g2[0]} {g2[1]}\ndone \"clicked the middle of the canvas\"\n"}]), "utf8")
out = []
for line in host.stdout:
    e = json.loads(line)
    out.append(e)
    if e["ev"] in ("action", "result"):
        print(json.dumps({k: v for k, v in e.items() if k != "t"}))
host.wait()
downs = [e for e in events() if e.get("ev") == "left_down"]
fx.terminate()
stale = [e for e in out if e["ev"] == "action" and e.get("status") == "stale"]
print()
print("stale click refused:", "PASS" if stale else "FAIL")
print("exactly one click landed, at the new position:",
      "PASS" if len(downs) == 1 and abs(downs[0]["at"][0] - 350) <= 3 and abs(downs[0]["at"][1] - 190) <= 3 else "FAIL",
      [d["at"] for d in downs])
res = next((e for e in out if e["ev"] == "result"), {"status": "missing", "summary": (tmp / 'ff-stale-host.err').read_text()[-1500:]})
print("result:", res["status"], "-", res.get("summary"))
