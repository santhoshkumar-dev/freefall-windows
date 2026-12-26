"""Drive input self-test against tools/fixture.pyw (harmless: only the fixture window receives input).

Runs the same path Drive uses: freefall Executor + WindowsBackend (SendInput, tagged),
ffdrive.winutil.glide for visible movement, and the Esc/takeover hook. Prints PASS/FAIL per check.
Usage (bundled python): python -I -B tools/input_selftest.py
"""

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from freefall._win32 import ensure_dpi_aware  # noqa: E402

ensure_dpi_aware()
from freefall.act.backend import make_input_backend  # noqa: E402
from freefall.act.executor import Executor  # noqa: E402
from freefall.act.interrupt import UserInputMonitor  # noqa: E402
from freefall.clock import SessionClock  # noqa: E402
from freefall.safety import KillSwitch  # noqa: E402
from freefall.types import DisplayGeometry, Frame  # noqa: E402
from freefall.commands import Command  # noqa: E402

from ffdrive import winutil as wu  # noqa: E402

PYW = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Python" / "Python315" / "pythonw.exe"
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}", flush=True)


def events(path):
    out = []
    for line in Path(path).read_text("utf8").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


async def main():
    log = Path(tempfile.gettempdir()) / f"ff-fixture-{os.getpid()}.jsonl"
    fx = subprocess.Popen([str(PYW), str(ROOT / "tools" / "fixture.pyw"), str(log)])
    for _ in range(50):
        time.sleep(0.2)
        if log.exists() and any(e.get("ready") for e in events(log)):
            break
    info = next(e for e in events(log) if e.get("ready"))
    cx, cy, cw, ch = info["canvas"]
    ex, ey, ew, eh = info["entry"]
    print("fixture canvas", info["canvas"], "entry", info["entry"])
    w = next(x for x in wu.top_windows() if x.title == "Freefall input test fixture")
    check("fixture comes to front", wu.focus(w.hwnd, 3.0))

    clock = SessionClock()
    ks = KillSwitch()
    user_events = []
    mon = UserInputMonitor(ks, on_user_input=lambda k, c=None, at=None: user_events.append(k)).start()
    check("Esc/takeover hook running", mon.error is None, mon.error or "")
    ex_ = Executor(make_input_backend(True), clock, ks, live=True)
    vw, vh = wu.virtual_screen()[2:]
    left, top = wu.virtual_screen()[:2]
    frame = Frame(
        jpeg=b"",
        width=vw,
        height=vh,
        t=0.0,
        display=DisplayGeometry(0, float(left), float(top), float(vw), float(vh), 1.0),
    )

    def px(x, y):  # global physical px -> frame px (identity here)
        return x - left, y - top

    async def run(verb, raw, **args):
        if verb in ("click", "double", "move", "scroll") or verb == "drag":
            gx, gy = (args.get("x"), args.get("y")) if "x" in args else (args["x1"], args["y1"])
            wu.glide(gx + left, gy + top)
        r = await ex_.execute(Command(verb, args, raw), frame)
        await asyncio.sleep(0.25)
        return r

    def since(t0, ev):
        return [e for e in events(log) if e.get("ev") == ev and e["t"] >= t0]

    # glide + left click
    tx, ty = px(cx + 200, cy + 150)
    t0 = time.time()
    r = await run("click", f"click {tx} {ty}", x=tx, y=ty, button="left", count=1)
    downs = since(t0, "left_down")
    check(
        "glide then left click lands on target",
        r.error is None and downs and abs(downs[0]["at"][0] - 200) <= 2 and abs(downs[0]["at"][1] - 150) <= 2,
        f"got {downs[0]['at'] if downs else None}",
    )
    moves = since(t0 - 1, "move")
    check("cursor moved visibly (many intermediate points)", len(moves) >= 5, f"{len(moves)} move events")

    # right click
    tx, ty = px(cx + 400, cy + 100)
    t0 = time.time()
    await run("click", f"click {tx} {ty} right", x=tx, y=ty, button="right", count=1)
    rd = since(t0, "right_down")
    check("right click", bool(rd) and abs(rd[0]["at"][0] - 400) <= 2, f"{rd[0]['at'] if rd else None}")

    # double click
    tx, ty = px(cx + 300, cy + 250)
    t0 = time.time()
    await run("double", f"double {tx} {ty}", x=tx, y=ty)
    check("double click", bool(since(t0, "double")))

    # drag
    x1, y1 = px(cx + 100, cy + 300)
    x2, y2 = px(cx + 500, cy + 320)
    t0 = time.time()
    await run("drag", f"drag {x1} {y1} {x2} {y2}", x1=x1, y1=y1, x2=x2, y2=y2)
    dr = since(t0, "drag")
    up = since(t0, "left_up")
    check(
        "click and drag",
        len(dr) >= 3 and up and abs(up[-1]["at"][0] - 500) <= 3,
        f"{len(dr)} drag points, up {up[-1]['at'] if up else None}",
    )

    # scroll
    tx, ty = px(cx + 350, cy + 190)
    t0 = time.time()
    await run("scroll", f"scroll {tx} {ty} 0 300", x=tx, y=ty, dx=0, dy=300)
    wh = since(t0, "wheel")
    check("scroll down", bool(wh) and wh[0]["delta"] < 0, f"{[e['delta'] for e in wh]}")

    # typing into the entry
    tx, ty = px(ex + ew // 2, ey + eh // 2)
    await run("click", f"click {tx} {ty}", x=tx, y=ty, button="left", count=1)
    await run("type", 'type "Hello World 123"', text="Hello World 123")
    txt = [e for e in events(log) if e.get("ev") == "text"][-1]["text"]
    check("typing", txt == "Hello World 123", repr(txt))
    await run("press", "press backspace", keys=["delete"])
    txt = [e for e in events(log) if e.get("ev") == "text"][-1]["text"]
    check("backspace", txt == "Hello World 12", repr(txt))
    await run("press", "press ctrl+a", keys=["control", "a"])
    await run("press", "press ctrl+c", keys=["control", "c"])
    await run("press", "press end", keys=["end"])
    await run("press", "press ctrl+v", keys=["control", "v"])
    await asyncio.sleep(0.3)
    txt = [e for e in events(log) if e.get("ev") == "text"][-1]["text"]
    check("ctrl+a, ctrl+c, ctrl+v", txt == "Hello World 12Hello World 12", repr(txt))
    t0 = time.time()
    for k in ("tab", "escape", "return"):
        await run("press", f"press {k}", keys=[k])
    keys = [e["keysym"] for e in events(log) if e.get("ev") == "key" and e["t"] >= t0]
    check("tab, escape, return reach the app", {"Tab"} <= set(keys) or {"Escape", "Return"} & set(keys), str(keys))

    check("our own input never counted as user takeover", user_events == [], f"user events: {user_events[:5]}")
    check(
        "no keys or buttons left held",
        not any(wu.user32.GetAsyncKeyState(v) & 0x8000 for v in (0x10, 0x11, 0x12, 0x01, 0x02)),
    )

    # Emergency stop: a long type line, then an untagged Esc Esc (as a user would press) mid-way.
    tx, ty = px(ex + ew // 2, ey + eh // 2)
    await run("click", f"click {tx} {ty}", x=tx, y=ty, button="left", count=1)
    await run("press", "press ctrl+a", keys=["control", "a"])
    await run("press", "press backspace", keys=["delete"])

    def user_esc_twice():
        time.sleep(0.6)
        for _ in range(2):
            for up in (False, True):
                i = wu._INPUT()
                i.type = 1
                i.ki = wu._KI(0x1B, 1, 2 if up else 0, 0, 0)  # dwExtraInfo 0 = looks like the user
                wu._send([i])
            time.sleep(0.12)

    import threading

    threading.Thread(target=user_esc_twice, daemon=True).start()
    t0 = time.time()
    r = await ex_.execute(Command("type", {"text": "x" * 200}, 'type "x..."'), frame)
    dt = time.time() - t0
    await asyncio.sleep(0.4)
    txt = [e for e in events(log) if e.get("ev") == "text"][-1]["text"]
    check(
        "Esc twice stops typing mid-line",
        ks.stopped and len(txt) < 200 and r.error,
        f"stopped={ks.stopped} reason={ks.reason!r} typed {len(txt)}/200 in {dt:.1f}s, error={r.error!r}",
    )
    ex_.release_all()
    check("released after stop", not any(wu.user32.GetAsyncKeyState(v) & 0x8000 for v in (0x10, 0x11, 0x12, 0x01)))
    mon.stop()
    fx.terminate()
    print(f"\n{sum(results)}/{len(results)} checks passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
