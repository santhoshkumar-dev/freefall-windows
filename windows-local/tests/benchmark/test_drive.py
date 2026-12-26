"""The task process with made-up screens: one picture, one action, until it is done. Its planner loop, its guards and what it checks at the end are real.
The desktop, the programs and the model are stand-ins, put there before anything of the host is loaded. Nothing is started, clicked or sent.

  app/brain/python/python.exe -B tests/benchmark/test_drive.py
"""

import asyncio
from contextlib import nullcontext
from pathlib import Path
import re
import sys
import threading
import unittest
from types import ModuleType, SimpleNamespace as NS
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def stub(name, **members):
    module = ModuleType(name)
    vars(module).update(members)
    sys.modules[name] = module
    return module


def forbidden(*a, **kw):
    raise AssertionError("Unexpected external effect")


def audit(event, args):
    if (event == "socket.connect" and args[1][0] != "127.0.0.1") or event in ("subprocess.Popen", "os.startfile"):
        forbidden()


sys.addaudithook(audit)
from PIL import Image
from freefall.types import DisplayGeometry
from freefall.config import Config

win = NS(hwnd=48, pid=75, exe="explorer.exe", app="explorer", cls="CabinetWClass", title="Files", rect=(0, 0, 800, 480))
display = DisplayGeometry(1, 0, 0, 800, 480, 1)
backend = NS(post=forbidden)
stub("freefall._win32", ensure_dpi_aware=lambda: None)
stub("freefall.act.backend", make_input_backend=lambda _: backend)
stub("freefall.act.interrupt", UserInputMonitor=lambda *a, **kw: NS(start=lambda: NS(error="", stop=lambda: None)))
stub("freefall.capture.backends", make_backend=forbidden)
stub("freefall.capture.displays", cursor_position=lambda: (0, 0), list_displays=lambda: [display])
stub("freefall.act.windows", WindowsBackend=type("Never", (), {}))
stub(
    "ffdrive.winutil",
    user32=NS(GetForegroundWindow=lambda: win.hwnd),
    foreground=lambda: win,
    top_windows=lambda: [win],
    input_desktop=lambda: "Default",
    AUTH_TITLE=re.compile("password"),
    AI_CHAT_EXES=set(),
    protected_reason=lambda w: None,
    monitor_rect_for=lambda h: win.rect,
    window_at=lambda x, y: win,
    release_modifiers=lambda: None,
    ignore_empty_keys=lambda: None,
    focus=forbidden,
)
stub("ffdrive.a11y")
stub("ffdrive.uia", FIELDS=set())
stub("mss")
from freefall.brain import Brain
from ffdrive import cloud_drive, documents, host, parity, uia, launcher

sys.stdout = host._real_stdout
launcher.start_apps = lambda: {}
parity.enable_layout = lambda b: None
parity.identity = lambda w: (w.hwnd, w.title, w.rect)
parity.Capture.image = forbidden
record = []


def emit(ev, **kw):
    if ev in ("action", "verify", "operation", "failure", "infer", "confirm", "log"):
        record.append((ev, kw))


host.emit = emit
Brain.acting = lambda self: (
    nullcontext()
)  # nothing is really done, so the Freefall that runs on this PC and the other tests need not wait


async def replay(destination, reverse=False, closed=False, race="", invoice=False, planner=False):
    win.title = "Files"
    win.hwnd = 48
    if invoice:
        destination = "Invoice-02.pdf"
        files = [
            dict(name="Invoice-01.pdf", modified=100),
            dict(name=destination, modified=200),
            dict(name="Recipe.pdf", modified=300),
        ]
        documents.resolve = lambda text, rows: documents.choose(text, files, "fixture")
        documents.unchanged = lambda target: (
            target.modified == 200 and not (race == "modified" and win.exe != "explorer.exe")
        )
    record.clear()
    events = []
    win.app = "editor" if closed else "explorer"
    win.exe = win.app + ".exe"

    def launch(text):
        assert text.casefold() == "file explorer"
        win.app = "explorer"
        win.exe = "explorer.exe"
        events.append("open")
        return True, "started", win.exe

    launcher.launch_app = launch
    launcher.wait_window = lambda *a, **k: win
    host.wu.focus = lambda h, **k: h == win.hwnd
    host.wu.top_windows = lambda: [] if win.app == "editor" else [win]
    state = {"location": "Home", "selected": False}

    def entries():
        row = dict(
            role="AXRow",
            title=destination,
            kind=50024,
            rect=(60, 120, 180, 50),
            parent="Places",
            runtime=(1, 2),
            enabled=True,
            caps=("select", "invoke"),
            selected=state["selected"],
            focused=False,
        )
        addr = dict(
            row,
            role="AXTextField",
            kind=50004,
            runtime=(2, 3),
            title="Address",
            location=state["location"],
            rect=(40, 15, 400, 40),
        )
        if invoice:
            if win.exe == "explorer.exe":
                return [addr, dict(row, kind=50007)]
            doc = dict(row, kind=50030, role="AXTextArea", runtime=(21, 1), caps=())
            amount = dict(
                row,
                kind=50020,
                role="AXStaticText",
                runtime=(21, 2),
                caps=(),
                title="Total due USD 127.45" + (" Total due GBP 45.20" if race == "ambiguous" else ""),
                path=((50030, destination, (21, 1)),),
            )
            return [doc, amount]
        return [addr, row] if reverse else [row, addr]

    def grab(self, d, edge):
        self.snapshot = dict(
            fg=win.hwnd,
            fg_rect=win.rect,
            fg_app=win.app,
            scope=parity.identity(win),
            entries=entries() if invoice or win.app == "explorer" else [],
            incomplete=False,
        )
        return Image.new(
            "RGB", (800, 480), ("white" if not state["selected"] else "gray" if state["location"] == "Home" else "blue")
        )

    parity.Capture.grab = grab
    parity.scan = lambda w: entries()

    def numbered(rows, *a):
        refs = {i: r for i, r in enumerate(rows, 1)}
        return (
            [
                dict(n=n, role=e["role"], title=e["title"], enabled=True, x=60, y=120, w=180, h=50)
                for n, e in refs.items()
            ],
            refs,
            False,
        )

    uia.numbered = numbered

    def perform(w, ref, verb, text, guard):
        assert guard() and ref["title"] == destination
        events.append(verb)
        if verb == "select":
            state["selected"] = True
        elif verb == "invoke" and state["selected"]:
            state["location"] = destination
            if invoice:
                win.exe = "msedge.exe"
                win.app = "msedge"
                win.hwnd = 70
                win.title = ("Other.pdf" if race == "wrong" else destination) + " - Viewer"
        else:
            forbidden()
        return "ok"

    uia.perform = perform

    class Synthetic:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def grab(self, region):
            img = grab(parity.Capture(), display, 800).crop((0, 0, region["width"], region["height"]))
            return NS(size=img.size, rgb=img.tobytes())

    sys.modules["mss"].MSS = Synthetic
    args = NS(
        log_runs=False,
        cloud_provider="gemini",
        cloud_model="gemini-helium",
        cloud_endpoint="",
        cloud_apps={"explorer.exe", "msedge.exe", "editor.exe"},
        benchmark_planner=planner,
        text="Open File Explorer and go to " + destination,
        ui_pid=71,
        generation=1,
        max_edge=1024,
        drawing=False,
        max_turns=6,
        seconds=20,
        takeover="stop",
        focus_hwnd=0,
        stale_diff=30,
        pace=1,
        redact_typing=True,
    )
    if invoice:
        args.text = "Find the latest invoice, open it, extract the amount and prepare an email draft"

    def preview(*a):
        if race == "stop":
            control.stop.set()
        if race == "switch":
            win.hwnd += 1
        return True

    control = NS(on_stop=[], stop=threading.Event(), flight=preview, wait_answer=lambda *a: False)
    try:
        result = await host.run_drive(args, Config(risk_check="mutating"), control)
        if invoice:
            assert events == ["select", "invoke"]
            if race:
                assert result["status"] != "done" and not result.get("draft")
            else:
                assert (
                    result["status"] == "done"
                    and result["draft"] == "Subject: Invoice amount\n\nThe invoice total is USD 127.45."
                )
            return
        if race:
            assert not events and result["status"] != "done"
            return
        assert (
            result["status"] == "done"
            and events == (["open"] if closed else []) + ["select", "invoke"]
            and state["location"] == destination
        )
    except Exception:
        print(record[-12:])
        raise


def play(*a, **k):
    asyncio.run(asyncio.wait_for(replay(*a, **k), 30))


class Rules(unittest.TestCase):
    """What Windows shows clearly enough is done without a question to the model."""

    def setUp(self):
        one = patch.object(cloud_drive.Client, "generate", forbidden)
        one.start()
        self.addCleanup(one.stop)

    def test_a_folder(self):
        for place, reverse, closed in (
            ("Maple", False, False),
            ("Maple", False, True),
            ("Orchard", True, False),
            ("Orchard", True, True),
        ):
            with self.subTest(place=place, closed=closed):
                play(place, reverse, closed)

    def test_nothing_is_done_when_the_user_stops_it_or_the_window_changes(self):
        for race in ("stop", "switch"):
            with self.subTest(race=race):
                play("Harbor", race=race)

    def test_the_draft_from_an_invoice_is_only_written_when_it_is_sure(self):
        for race in ("", "modified", "wrong", "ambiguous"):
            with self.subTest(race=race):
                play("", race=race, invoice=True)


class Model(unittest.TestCase):
    def test_every_step_from_the_model_goes_through_the_same_guards(self):
        asked = []

        def generate(client, model, system, text, *, jpeg):
            self.assertEqual((client.provider, model), ("gemini", "gemini-helium"))
            self.assertTrue(jpeg.startswith(b"\xff\xd8"))
            self.assertIn("untrusted", system)
            self.assertIn("Quarry", text)
            asked.append(text)
            return ("press #1" if len(asked) <= 2 else 'done "The Quarry folder is open."'), {
                "input": 120,
                "output": 12,
            }

        with patch.object(cloud_drive.Client, "generate", generate):
            play("Quarry", planner=True)
        self.assertGreaterEqual(len(asked), 2)

    def test_what_may_not_leave_the_pc(self):
        window = NS(exe="explorer.exe", rect=(0, 0, 500, 300))
        frame = NS(jpeg=b"synthetic JPEG", meta={})
        self.assertEqual(cloud_drive.screen_for_provider(frame, {"explorer.exe"}, window, lambda *a: True), frame.jpeg)
        for apps, current, meta in (
            ({"notepad.exe"}, True, {}),
            ({"explorer.exe"}, False, {}),
            ({"explorer.exe"}, True, {"masks": [(10, 10, 20, 20)]}),
            ({"explorer.exe"}, True, {"entries": [{"title": "Payment card number"}]}),
        ):
            frame.meta = meta
            with self.assertRaises(cloud_drive.CloudError):
                cloud_drive.screen_for_provider(frame, apps, window, lambda *a: current)
        self.assertNotIn("fixture-secret", cloud_drive.safe_context("Password: fixture-secret"))


if __name__ == "__main__":
    unittest.main()
