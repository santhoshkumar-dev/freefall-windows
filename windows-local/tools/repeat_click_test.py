"""Repeat-click guard test (harmless: only the fixture window is clicked).
The scripted planner clicks the same canvas spot twice, like a small model toggling play/pause.
The second click must be preceded by an on-screen completion check (no blind repeat)."""
import json, subprocess, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from ffdrive import winutil as wu  # noqa: E402
import os
PYW = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Python" / "Python315" / "pythonw.exe"
tmp = Path(tempfile.gettempdir())
log, script = tmp / "ff-repeat-fixture.jsonl", tmp / "ff-repeat-script.json"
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
g = round((cx + 350) * 1000 / W), round((cy + 190) * 1000 / H)
script.write_text(json.dumps([{"text": f"click {g[0]} {g[1]}\n"}, {"text": f"click {g[0]} {g[1]}\n"},
                              {"text": f"click {g[0]} {g[1]}\n"}]), "utf8")
proc = subprocess.Popen([str(ROOT / "app/brain/python/python.exe"), "-I", "-B", str(ROOT / "ffdrive/host.py"),
                         "--config", str(ROOT / "fast.toml"), "--mode", "drive", "--no-router", "--focus-hwnd", str(w.hwnd),
                         "--text", "Click the middle of the grid canvas in the test fixture window", "--test-script", str(script),
                         "--max-turns", "4", "--seconds", "60", "--max-edge", "1024"],
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, cwd=str(ROOT))
res = None
for line in proc.stdout:
    e = json.loads(line)
    if e["ev"] in ("action", "verify", "result"):
        print(" ", {k: v for k, v in e.items() if k in ("ev", "line", "status", "why", "p", "method", "summary")})
    if e["ev"] == "result":
        res = e
        break
proc.stdin.close()
proc.wait(10)
clicks = [e for e in events() if e.get("ev") == "left_down"]
fx.terminate()
print(f"fixture received {len(clicks)} click(s); result: {res and res['status']}")
