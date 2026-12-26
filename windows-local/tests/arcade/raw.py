"""How quick the reflexes are on this screen, without any model: programs written by hand play the games of the arcade in a guest window of Edge.

  app/brain/python/python.exe -B tests/arcade/raw.py [game ...] [goal=N]

The window is opened for this and closed again. Whoever touches the mouse or the keyboard ends it: the programs work in the window in front only.
"""

import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(Path(__file__).parent)]
from arcade import GAMES, Hall  # noqa: E402

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PLAY = dict(
    look="""
print("start", find("Start"), color(690, 480), len(spots()))
click(find("Start"))
for n in range(12):
    wait(.4)
    print(round(now(), 1), color(690, 480), color(690, 300), read((200, 300, 1180, 700)))
""",
    reaction="""
click(find("Start"))
for n in range(5):
    until(lambda: color(690, 480) == "green", 8)
    click(690, 480)
    wait(.25)
    click(690, 480)
    wait(.05)
""",
    aim="""
field = (6, 146, 1360, 886)
t = spots((300, 600, 1100, 800))[-1]
for n in range(31):
    click(t)
    change(field, 1)
    found = [s for s in spots(field) if s.w > 60]
    if not found:
        break
    t = found[0]
""",
    sequence="""
click(find("Start"))
for level in range(1, 13):
    order = flashes((400, 200, 1000, 800), count=level)
    print(level, len(order))
    wait(.25)
    click(order)
""",
    numbers="""
click(find("Start"))
for n in range(12):
    wait(.25)
    number = read((100, 300, 1280, 560), digits=True).split("\\n")[0]
    print(number)
    until(lambda: find("Submit"), 9)
    type(number.replace(" ", ""))
    press("enter")
    b = until(lambda: find("Next"), 1)
    if b:
        click(b)
""",
    visual="""
click(find("Start"))
for n in range(12):
    click(flashes((350, 180, 1050, 880), quiet=.12))
    wait(.2)
""",
    chimp="""
click(find("Start"))
while True:
    wait(.25)
    click(sorted([s for s in spots() if s.text.isdigit()], key=lambda s: int(s.text)))
    b = until(lambda: find("Continue") or find("Try again"), 2)
    if not b or b.text == "Try again":
        break
    click(b)
""",
    verbal="""
click(find("Start"))
wait(.1)
yes, no = find("Seen"), find("New")
seen = set()
for n in range(80):
    word = read((200, 380, 1180, 500))
    if not word.isalpha():
        print(word)
        break
    click(yes if word in seen else no)
    seen.add(word)
    change((200, 380, 1180, 500), .4)
""",
)


def window(pid, seconds=15):
    from ffdrive import winutil as wu

    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if win := next((one for one in wu.windows_of("msedge.exe") if one.pid == pid), None):
            return win
        time.sleep(0.05)
    raise RuntimeError("the test browser did not open")


def page_of(win):
    """The part of a browser window in which its page is."""
    from ffdrive import uia

    l, t = win.rect[:2]
    for _ in range(40):  # a browser lists its page only after it was asked for it once
        if boxes := [e["rect"] for e in uia.on_screen(win) if e["kind"] == 50030]:
            break
        time.sleep(0.1)
    x, y, a, b = max(boxes, key=lambda one: one[2] * one[3])
    return x - l, y - t, x - l + a, y - t + b


def main(names, goal=0):
    from ffdrive import reflex, winutil as wu

    ctypes_aware = wu.user32.SetProcessDpiAwarenessContext
    ctypes_aware(-4)
    reflex.warm()
    hall = Hall()
    with tempfile.TemporaryDirectory(prefix="ffarcade-", ignore_cleanup_errors=True) as folder:
        args = [
            EDGE,
            f"--user-data-dir={folder}\\edge",
            "--guest",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-sync",
        ]
        more = dict(goal=goal) if goal else {}
        edge = subprocess.Popen(
            [*args, "--window-position=140,40", "--window-size=1380,900", hall.url(names[0], **more)]
        )
        try:
            for n, name in enumerate(names):
                if n:
                    subprocess.run(
                        [
                            *args,
                            "--new-window",
                            "--window-position=140,40",
                            "--window-size=1380,900",
                            hall.url(name, **more),
                        ],
                        timeout=20,
                    )
                end = time.monotonic() + 15
                while not hall.last(name, "open") and time.monotonic() < end:
                    time.sleep(0.05)
                time.sleep(0.8)
                front = wu.foreground()
                win = front if front and front.pid == edge.pid else window(edge.pid)
                wu.focus(win.hwnd, timeout=2)
                win = wu.info(win.hwnd)
                time.sleep(0.3)
                screen = reflex.Screen(win.rect)
                if "-v" in sys.argv:
                    import cv2

                    print(
                        win.rect,
                        page_of(win),
                        cv2.imwrite(str(ROOT / "backups" / "reflex" / f"seen-{name}.png"), screen.grab()[:, :, :3]),
                    )
                try:
                    r = reflex.play(
                        PLAY["look" if "-v" in sys.argv else name],
                        screen,
                        reflex.Fingers(win),
                        page_of(win),
                        seconds=next((float(one[8:]) for one in sys.argv if one.startswith("seconds=")), 150),
                    )
                finally:
                    screen.close()
                time.sleep(0.5)
                over = hall.last(name, "over") or {}
                rounds = [
                    one
                    for one in hall.notes
                    if one["game"] == name and one["kind"] in ("round", "misses", "wrong", "early", "beside")
                ]
                print(
                    f"{name:9} {over.get('words', 'not finished'):28} {'good' if over.get('good') else '-':5} {over.get('seconds', 0):6} s   program {r.seconds:.1f} s, {r.clicks} clicks, {r.looks} looks  {r.fault}{r.why}  {[one.get('ms') for one in rounds if one.get('ms')] or ''} "
                    f"{[{k: v for k, v in one.items() if k not in ('game', 'when')} for one in rounds if one['kind'] in ('misses', 'wrong', 'early', 'beside') or one.get('right') is False or one.get('good') is False][:4] or ''} {r.said[:12]}",
                    flush=True,
                )
        finally:
            for win in wu.top_windows():
                if win.pid == edge.pid:
                    wu.user32.PostMessageW(win.hwnd, 0x10, 0, 0)
            try:
                edge.wait(6)
            except subprocess.TimeoutExpired:
                edge.terminate()


if __name__ == "__main__":
    words = [one for one in sys.argv[1:] if "=" not in one and one != "-v"]
    main(
        words or [name for name in GAMES if name in PLAY],
        next((int(one[5:]) for one in sys.argv[1:] if one.startswith("goal=")), 0),
    )
