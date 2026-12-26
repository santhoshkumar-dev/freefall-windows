"""Offline checks for ffdrive.window_actions: parsing and window resolution on MOCKED windows.
No input is sent and no real window is touched. Run from the project root:
    app\\brain\\python\\python.exe -I -B -X utf8 tools\\desktop_test.py
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "app" / "brain" / "python" / "Lib" / "site-packages"))

from ffdrive import window_actions as WA  # noqa: E402
from ffdrive import router as R  # noqa: E402
from ffdrive.winutil import Window  # noqa: E402

fails = 0


def check(name, got, want):
    global fails
    ok = got == want
    fails += not ok
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"\n   got  {got!r}\n   want {want!r}"))


def kinds(text, router=None):
    items = WA.plan(text, router)
    return (
        None
        if items is None
        else [(i.kind, i.target, i.arg) if isinstance(i, WA.Op) else ("plan", i.kind) for i in items]
    )


# --- parsing (requests from logs/runs and common variations)
check("minimize misheard", kinds("Can you minimize this strategy, PT?"), [("minimize", "this strategy, pt", "")])
check("close named tab", kinds("Okay, can you close this Gmail tab?"), [("close_tab", "browser", "gmail")])
check(
    "chain tab + window",
    kinds("Can you close this Gmail tab and then maximize the Edge browser?"),
    [("close_tab", "browser", "gmail"), ("maximize", "the edge browser", "")],
)
check("scroll", kinds("Can you scroll down?"), [("scroll", "", "down")])
check("minimize this tab", kinds("Can you minimize this tab?"), [("minimize", "this browser", "")])
check("close app", kinds("close Microsoft Edge"), [("close", "microsoft edge", "")])
check("switch previous", kinds("switch back"), [("focus", "the previous app", "")])
check("site is not a window", kinds("can you just go to google.com"), None)
check("song is not desktop", kinds("play rock and roll"), None)
check("show desktop", kinds("show me the desktop"), [("minimize_all", "", "")])
check("move monitor", kinds("move this window to the other monitor"), [("move", "this", "other")])
check("mixed chain", kinds("open notepad and maximize it", R.parse), [("plan", "open_app"), ("maximize", "it", "")])
check("router lead-in", (R.parse("Can you just go to google.com?") or R.Plan("none")).kind, "open_site")

# --- unclear requests
check("greeting", WA.unclear("Hello.")[0], "done")
check("stray word", WA.unclear("React.")[0], "asked")
check("real request", WA.unclear("open notepad"), None)

# --- continuation of a question
items, override = WA.continuation(
    'minimize this strategy pt\nYou asked: Do you mean "ChatGPT"? Say yes, or name the window.\nThe user answered: yes'
)
check("yes uses the suggested name", override, "ChatGPT")
items, override = WA.continuation(
    'close strategy pt\nYou asked: Do you mean "ChatGPT"? Say yes, or name the window.\nThe user answered: no'
)
check("no cancels", items, [])

# --- resolution on mocked windows (no real desktop)
mock = [
    Window(1, "ChatGPT", "Chrome_WidgetWin_1", 10, "chatgpt.exe", (0, 0, 800, 600)),
    Window(
        2,
        "Inbox - me - Gmail and 3 more pages - Personal - Microsoft\u200b Edge",
        "Chrome_WidgetWin_1",
        11,
        "msedge.exe",
        (0, 0, 800, 600),
    ),
    Window(3, "Untitled - Notepad", "Notepad", 12, "notepad.exe", (0, 0, 800, 600)),
    Window(4, "Claude", "Chrome_WidgetWin_1", 13, "claude.exe", (0, 0, 800, 600)),
]


class MockDesk(WA.Desktop):
    def windows(self):
        return list(mock)

    def current(self):
        return mock[0]


d = MockDesk()
check("misheard ChatGPT", d.resolve("this strategy pt").win.hwnd, 1)
check("spaced name", d.resolve("chat gpt").win.hwnd, 1)
check("edge browser", d.resolve("the edge browser").win.hwnd, 2)
check("page name", d.resolve("gmail").win.hwnd, 2)
check("previous app", d.resolve("the previous app").win.hwnd, 2)
check("current", d.resolve("this window").win.hwnd, 1)
r = d.resolve("zebra spreadsheet", strict=True)
check("unknown asks", (r.win, bool(r.ask)), (None, True))

print(f"\n{'all passed' if not fails else str(fails) + ' failed'}")
sys.exit(1 if fails else 0)
