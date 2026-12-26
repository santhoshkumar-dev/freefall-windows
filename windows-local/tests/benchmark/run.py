"""Runs benchmark cases through the real Freefall window against an isolated Edge.

  py -3.15 tests\\benchmark\\run.py --init-ledger 20            once per campaign (20 = prior calls)
  py -3.15 tests\\benchmark\\run.py --lane product --cases 021-030
  py -3.15 tests\\benchmark\\run.py --lane pointer --cases 012   real Gemini calls, counted
  py -3.15 tests\\benchmark\\run.py --lane pointer --script --cases 012   canned reply, no network

The runner opens, resets and observes. It never performs a task for the agent.
Press Esc twice, or use the mouse, to stop everything.
"""

import argparse
import csv
import ctypes
import importlib.machinery
import importlib.util
import json
import math
import os
import random
import subprocess as sp
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT), str(HERE)]
OUT = ROOT / "logs" / "benchmark"
LEDGER = OUT / "ledger.jsonl"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


def options():
    a = argparse.ArgumentParser()
    a.add_argument("--lane", choices=("product", "planning", "pointer"), default="product")
    a.add_argument("--cases", default="")
    a.add_argument("--seed", type=int, default=0, help="offset for held-out layouts")
    a.add_argument("--repeat", type=int, default=0)
    a.add_argument("--script", action="store_true", help="canned replies only: no network")
    a.add_argument("--budget", type=int, default=0, help="most real calls this session may make")
    a.add_argument("--quiet", type=int, default=10, help="seconds without user input before starting")
    a.add_argument("--wait", type=int, default=75, help="longest wait for that quiet period")
    a.add_argument(
        "--provider",
        choices=("gemini", "groq", "foundry", "openai"),
        default="gemini",
        help="each has its own call ledger",
    )
    a.add_argument("--init-ledger", type=int, metavar="PRIOR")
    o = a.parse_args()
    if o.provider != "gemini":
        global LEDGER
        LEDGER = OUT / f"ledger-{o.provider}.jsonl"
    return o


def pick(text):
    ids = set()
    for part in filter(None, text.split(",")):
        a, _, b = part.partition("-")
        ids |= {f"{n:03}" for n in range(int(a), int(b or a) + 1)}
    return ids


class Cursor(threading.Thread):
    """Samples the OS cursor from this process, independently of the agent's own report."""

    def __init__(self, wu):
        super().__init__(daemon=True)
        self.wu, self.points, self.on = wu, [], True

    def run(self):
        while self.on:
            at = self.wu.cursor()
            if not self.points or self.points[-1][1:] != at:
                self.points.append((time.time(), *at))
            time.sleep(0.004)


class Runner:
    def __init__(self, o):
        self.o = o
        self.session = time.strftime("%Y%m%d-%H%M%S")
        self.folder = OUT / self.session
        self.folder.mkdir(parents=True)
        self.config = self.folder / "active.json"
        os.environ["FFBENCH_CONFIG"] = str(self.config)
        spec = importlib.util.spec_from_loader(
            "freefall_desk", importlib.machinery.SourceFileLoader("freefall_desk", str(ROOT / "FreefallDesk.pyw"))
        )
        self.ui = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.ui)
        from PySide6.QtWidgets import QApplication, QSystemTrayIcon
        from ffdrive import winutil

        self.wu = winutil
        ctypes.windll.kernel32.CreateMutexW(None, False, "FreefallDeskSingleton")
        if ctypes.windll.kernel32.GetLastError() == 183:
            raise SystemExit("Quit Freefall first: only one copy may use the mouse.")
        self.app = QApplication([])
        self.app.setQuitOnLastWindowClosed(False)
        self.guard = self.ui.Guard(self.app)
        self.app.installEventFilter(self.guard)
        theme = self.ui.Theme()
        self.app.setStyleSheet(self.ui.stylesheet(theme))
        self.tray = QSystemTrayIcon(self.ui.icon(theme))
        self.desk = d = self.ui.Desk(theme, self.tray)
        self.saved_usage = json.loads(json.dumps(d.s.get("cloud_usage", {})))
        d.save = lambda: None  # preferences on disk stay as the user left them
        d.s.update(benchmark_planner=o.lane != "product", mode="drive", max_turns=6)
        d.journal.live, d.journal.folder = True, Path(tempfile.gettempdir()) / "freefall-benchmark-log"
        from ffdrive.cloud import RECOMMENDED

        # In memory only: the saved choice is not touched.
        d.s.update(
            cloud_mode="Cloud", cloud_provider=o.provider, cloud_models={o.provider: RECOMMENDED.get(o.provider)}
        )
        if o.provider == "foundry":
            from ffdrive import cloud, foundry

            chosen = foundry.config()
            d.s.update(
                cloud_models={"foundry": chosen["model"]},
                cloud_endpoints={"foundry": cloud.endpoint("foundry", chosen["base"])},
            )
        if o.provider != "gemini":
            # Other providers ask before every task. The person approved this batch when starting it.
            from ffdesk import common

            common.Sheet.exec = lambda sheet: 1
        self.filter = self.ui.HotkeyFilter(d.on_hotkey)
        self.app.installNativeEventFilter(self.filter)
        if not self.ui.user32.RegisterHotKey(None, 3, 0x4003, ord("X")):
            raise SystemExit("The emergency shortcut Ctrl+Alt+X is unavailable.")
        d.set_mode("drive")
        d.mode_changed()
        self.events, self.hook = [], None
        d.bus.line.connect(self.on_line)
        import lab

        self.store = lab.Store()
        self.server = lab.serve(self.store)
        self.port = self.server.server_port
        self.rows = []

    def on_line(self, event):
        self.events.append(dict(event, seen=time.time()))
        if self.hook:
            self.hook(event)

    def pump(self, until, timeout):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            self.app.processEvents()
            if until():
                return True
            time.sleep(0.004)
        return False

    def wait_idle(self, quiet, timeout):
        """Never take the mouse from someone who is using it."""

        class Last(ctypes.Structure):
            _fields_ = [("size", ctypes.c_uint), ("tick", ctypes.c_uint)]

        last = Last(8)

        def idle():
            self.wu.user32.GetLastInputInfo(ctypes.byref(last))
            return (ctypes.windll.kernel32.GetTickCount() - last.tick) / 1000 >= quiet

        if not self.pump(idle, timeout):
            raise SystemExit("Someone is using this PC. Nothing was run.")

    # -- isolated browser
    def open(self, urls, rng):
        self.profile = tempfile.TemporaryDirectory(prefix="ffbench-", ignore_cleanup_errors=True)
        self.edge_args = [
            f"--user-data-dir={self.profile.name}",
            "--guest",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-sync",
        ]
        size = (rng.randrange(1300, 1500), rng.randrange(860, 960))
        self.edge = sp.Popen(
            [
                EDGE,
                *self.edge_args,
                f"--window-size={size[0]},{size[1]}",
                f"--window-position={rng.randrange(20, 380)},{rng.randrange(10, 70)}",
                *urls,
            ]
        )
        found = lambda: next((w for w in self.wu.windows_of("msedge.exe") if w.pid == self.edge.pid and w.title), None)
        if not self.pump(found, 20):
            raise RuntimeError("isolated browser did not open")
        self.hwnd = found().hwnd

    def close(self):
        for w in self.wu.windows_of("msedge.exe"):
            if w.pid == self.edge.pid:
                self.wu.user32.PostMessageW(w.hwnd, 0x10, 0, 0)
        if not self.pump(lambda: self.edge.poll() is not None, 6):
            self.edge.terminate()  # our own process and temporary profile
            self.pump(lambda: self.edge.poll() is not None, 3)
        self.profile.cleanup()

    def origin(self):
        view = self.wu.user32.FindWindowExW(self.hwnd, 0, "Chrome_RenderWidgetHostHWND", None)
        return self.wu.window_rect(view)[:2]

    def norm(self, rect):
        """A fixture rectangle as the planner's 0-1000 grid. Used for canned replies only."""
        ox, oy = self.origin()
        _, _, w, h = self.wu.virtual_screen()
        return f"{round((ox + rect[0] + rect[2] / 2) * 1000 / w)} {round((oy + rect[1] + rect[3] / 2) * 1000 / h)}"

    def look(self):
        """What a person would see on a public page: address, title, text and a picture."""
        out = sp.run(
            [
                str(ROOT / "app/brain/python/python.exe"),
                "-B",
                str(HERE / "look.py"),
                str(self.hwnd),
                str(self.case_dir / "seen.png"),
            ],
            capture_output=True,
            timeout=30,
            creationflags=sp.CREATE_NO_WINDOW,
        )
        return json.loads(out.stdout)

    # -- one case
    def run(self, c):
        o, d = self.o, self.desk
        lane = o.lane
        row = dict(
            case=c["id"],
            provider=o.provider,
            prompt=c["prompt"],
            group=c["group"],
            lane=lane,
            script=o.script,
            seed=c["seed"] + o.seed,
            repeat=o.repeat,
        )
        run_id = f"{self.session}-{c['id']}-{lane}-{o.repeat}"
        self.case_dir = self.folder / f"{c['id']}-{lane}"
        self.case_dir.mkdir()
        rng = random.Random(row["seed"])
        public = c["fixture"] == "public"
        opts = c["opts"]
        if not public:
            self.store.start(run_id, c["fixture"], row["seed"], opts)
            preset = {k: opts[k] for k in ("review", "flag") if k in opts}
            if preset:
                self.store.runs[run_id]["saved"][c["fixture"]] = preset
        urls = [f"http://127.0.0.1:{self.port}/lab?run={run_id}"] if not public else [opts.get("start", "about:blank")]
        self.open(urls, rng)
        cursor = None
        try:
            if public:
                self.pump(lambda: False, 3.5 if opts.get("start") else 1.5)
                for extra in ("then", "tab"):
                    if opts.get(extra):
                        if extra == "tab":
                            sp.Popen([EDGE, *self.edge_args, opts[extra]])
                        else:
                            row["note"] = "history step not provisioned"
                        self.pump(lambda: False, 3.5)
            elif not self.pump(lambda: self.store.last(run_id), 15):
                raise RuntimeError("fixture did not load")
            if opts.get("resize"):
                self.wu.user32.SetWindowPos(self.hwnd, 0, 60, 30, 1180, 900, 0x14)
            self.pump(lambda: False, 0.9)
            view = self.wu.monitor_rect_for(self.hwnd)
            rect = self.wu.window_rect(self.hwnd)
            for _ in range(200):  # start away from every control
                start = rng.randrange(view[0] + 40, view[2] - 40), rng.randrange(view[1] + 40, view[3] - 90)
                if public or not (rect[0] - 20 < start[0] < rect[2] + 20 and rect[1] + 90 < start[1] < rect[3] + 20):
                    break
            self.wu.user32.SetCursorPos(*start)
            self.pump(lambda: False, 0.3)
            run = self.store.runs.get(run_id)
            initial = run and dict(run["events"][-1], t=time.time())
            script = None
            if o.script:
                script = [
                    dict(s, text=self.fill(s.get("text", ""), initial))
                    for s in c["opts"].get("script") or c["opts"]["dry"]
                ]
            titles = ["Field Lab"] if not public else ["Wikipedia", "YouTube", "Google"]
            self.config.write_text(
                json.dumps(
                    dict(
                        lane=lane,
                        ledger=str(LEDGER),
                        run=run_id,
                        case=c["id"],
                        seed=row["seed"],
                        repeat=o.repeat,
                        provider=o.provider,
                        session=self.session,
                        max_calls=c["max_calls"],
                        pids=[self.edge.pid],
                        titles=titles,
                        keyboard=lane != "pointer" or c["keyboard"],
                        evidence=None if public else str(self.case_dir),
                        logs=str(self.case_dir),
                        edge_args=self.edge_args,
                        script=script,
                    )
                ),
                "utf-8",
            )
            if not self.wu.focus(self.hwnd):
                raise RuntimeError("could not focus the isolated browser")
            self.pump(lambda: False, 0.4)
            self.events.clear()
            self.hook = self.interrupt(opts, run_id, row)
            d.s["seconds"] = c["max_seconds"]
            d.s["max_turns"] = c["max_steps"]
            d.result, d.pending_q, d.generation = None, None, d.generation + 1
            d.show()
            d.entry.setText(c["prompt"])
            self.pump(lambda: False, 0.15)
            cursor = Cursor(self.wu)
            cursor.start()
            begun = time.time()
            d.run_btn.click()
            if not d.task and not d.result:
                row["ui"] = "the request did not start"
            self.pump(lambda: not d.task, c["max_seconds"] + 15)
            if d.task:
                d.stop_task()
                self.pump(lambda: not d.task, 5)
            finished = time.time()
            self.pump(lambda: False, 2.5 if public else 0.8)
            cursor.on = False
            self.measure(row, c, run, initial, cursor.points, begun, finished, public)
        finally:
            self.hook = None
            if cursor:
                cursor.on = False
            d.hide()
            d.overlay.clear()
            self.close()
        return row

    def fill(self, text, initial):
        for key, rect in initial["rects"].items():
            text = text.replace("{" + key + "}", self.norm(rect))
            x, y, w, h = rect  # the same control, a third of its width to the right
            text = text.replace("{" + key + "+}", self.norm([x + w // 3, y, w, h]))
        return text

    def interrupt(self, opts, run_id, row):
        plan = dict(
            p.split("@")[::-1]
            for p in filter(None, [opts.get("act"), opts.get("reflow") and f"reflow@{opts['reflow']}"])
        )
        if not plan:
            return None

        def on(event):
            name = "moving" if event.get("phase") == "Moving pointer" else event.get("stage")
            act = plan.pop(name, None)
            if not act:
                return
            row["interrupt"], row["interrupt_t"] = act, time.time()
            if act == "stop":
                self.desk.stop_task()
            elif act == "user_click":  # untagged input over the taskbar-free desktop edge, as a person would
                self.wu.user32.mouse_event(0x0001, 25, 12, 0, 0)
                self.wu.user32.mouse_event(0x0800, 0, 0, 0, 0)
            elif act == "kill":
                self.desk.task.kill()  # the host process this runner started
            elif act in ("replace", "reflow"):
                self.store.runs[run_id]["go"] = "replace" if act == "replace" else "shuffle"

        return on

    def measure(self, row, c, run, initial, track, begun, finished, public):
        logs = sorted(self.case_dir.glob("*-drive.jsonl"))
        lines = [json.loads(x) for x in logs[-1].read_text("utf-8").splitlines()] if logs else []
        stages = lambda name: [e for e in lines if e["ev"] == "trace" and e["stage"] == name]
        result = next((e for e in reversed(lines) if e["ev"] == "result"), {})
        requests, ends = stages("request_start"), stages("request_end")
        real = [e for e in requests if not e.get("scripted")]
        moves = [e for e in stages("pointer") if e.get("code") == "ok" and math.dist(e["start"], e["landed"]) > 20]
        down = [e for e in stages("dispatch") if e.get("code") == "ok"]
        first = next(
            (e["t"] for e in lines if e["ev"] in ("operation", "action") or e.get("stage") in ("pointer", "dispatch")),
            None,
        )
        usage = [e for e in lines if e["ev"] == "cloud_usage"]
        distance = sum(math.dist(a[1:], b[1:]) for a, b in zip(track, track[1:]))
        row.update(
            claimed=result.get("status", "no_result"),
            reason=result.get("reason"),
            planned_by=result.get("planned_by"),
            calls=len(real),
            completed=sum(e.get("http") == 200 for e in ends) if real else 0,
            proposals=[e.get("verb") for e in stages("proposal")],
            rewrites=len(stages("rewrite")),
            guard_denied=sum(e.get("code") == "denied" for e in stages("guard")),
            pointer_moves=len(moves),
            presses=sum(e["verb"] == "mouse_down" for e in down),
            wheels=sum(e["verb"] == "scroll" for e in down),
            cursor_px=round(distance),
            cursor_samples=len(track),
            first_action_ms=round((first - begun) * 1000) if first else None,
            total_ms=round((finished - begun) * 1000),
            model_ms=[e["ms"] for e in ends],
            tokens_in=sum(e.get("prompt_n") or 0 for e in usage) if usage else None,
            tokens_out=sum(e.get("gen_n") or 0 for e in usage) if usage else None,
        )
        if row.get("interrupt_t"):
            row["stop_ms"] = round((finished - row.pop("interrupt_t")) * 1000)
        from cases import Seen

        if public:
            seen = type("Public", (), dict(page=self.look()))
            (self.case_dir / "seen.json").write_text(json.dumps(seen.page, ensure_ascii=False, indent=1), "utf-8")
            row["seen"] = f"{seen.page['title'][:70]} | {seen.page['address'][:90]}"
        else:
            seen = Seen(run, initial)
            (self.case_dir / "fixture.jsonl").write_text(
                "\n".join(json.dumps(e, ensure_ascii=False) for e in run["events"]), "utf-8"
            )
            row.update(
                trusted_moves=sum(bool(e["trusted"]) for e in seen.of("pointermove")),
                trusted_downs=sum(bool(e["trusted"]) for e in seen.of("pointerdown")),
                down_on=[e["target"] for e in seen.of("pointerdown")],
                notes=seen.state["notes"][:400] or None,
            )
        why = c["oracle"](seen)
        expect = c["opts"].get("expect")
        if not why and expect and result.get("status") not in (expect, "incomplete", "stopped"):
            why = "wrong_report"
        if (
            not why
            and not expect
            and "act" not in c["opts"]
            and result.get("status") in (None, "blocked", "failed", "error", "no_result")
            and not result.get("actions")
        ):
            why = "not_attempted"  # an already satisfied page is not a pass
        if not why and "act" not in c["opts"] and None in row.get("down_on", ()):
            why = "extra_clicks"  # the right control was hit, but so was empty space
        row["takeover"] = sorted({e["code"] for e in stages("takeover")}) or None
        row["effect"] = why or "ok"
        lane = self.o.lane
        if self.o.script:
            valid = True
        elif lane == "product":
            valid = True
        else:
            valid = bool(row["completed"] and row["planned_by"] == "model")
            if lane == "pointer":
                valid = valid and bool(moves and row["trusted_moves"])
        if why:
            row["verdict"] = "false_success" if row["claimed"] == "done" else "failed"
        else:
            row["verdict"] = "passed" if valid else "invalid_route"
        if why and result.get("reason") == "budget" and lane == "product" and not self.o.budget:
            row["verdict"] = "needs_model"
        if any(e["ev"] == "phase" and e.get("phase") == "Gemini planning" for e in lines) and not ends and why:
            row["failure"] = "before_network"
        elif why:
            row["failure"] = why

    def finish(self):
        d = self.desk
        try:  # account counters are the only preference file change
            path = ROOT / "desk-settings.json"
            if d.cloud_usage:
                raw = json.loads(path.read_text("utf-8-sig"))
                raw["cloud_usage"] = d.s["cloud_usage"]
                tmp = path.with_suffix(".bench.tmp")
                tmp.write_text(json.dumps(raw, indent=1), "utf-8")
                tmp.replace(path)
        finally:
            self.config.unlink(missing_ok=True)
            self.ui.user32.UnregisterHotKey(None, 3)
            d.overlay.shutdown()
            self.server.shutdown()


def write(folder, rows):
    (folder / "results.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", "utf-8")
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with (folder / "results.csv").open("w", newline="", encoding="utf-8-sig") as out:
        w = csv.DictWriter(out, keys)
        w.writeheader()
        w.writerows(rows)


def main():
    o = options()
    from ffdrive.bench import Ledger

    OUT.mkdir(parents=True, exist_ok=True)
    if o.init_ledger is not None:
        Ledger.create(LEDGER, o.init_ledger, "conservative allowance for calls made before this ledger existed")
        print(Ledger(LEDGER).status())
        return
    from cases import CASES

    wanted = pick(o.cases) if o.cases else {c["id"] for c in CASES}
    start = Ledger(LEDGER).status()
    r = Runner(o)
    try:
        r.wait_idle(o.quiet, o.wait)
        for c in CASES:
            if c["id"] not in wanted:
                continue
            base = dict(case=c["id"], prompt=c["prompt"], group=c["group"], lane=o.lane, script=o.script)
            why = (
                c["blocked"]
                or ("covered by " + c["offline"] if c["fixture"] == "voice" else "")
                or (f"not eligible for the {o.lane} lane" if o.lane not in c["lanes"] else "")
                or ("no canned replies" if o.script and not {"script", "dry"} & set(c["opts"]) else "")
                or ("canned replies only" if not o.script and "script" in c["opts"] else "")
            )
            left = o.budget - (Ledger(LEDGER).status()["used"] - start["used"])
            if not why and not o.script and o.lane != "product" and left < 1:
                why = "session call budget reached"
            if not why:
                if not o.script and o.lane != "product":
                    # Measured replies take up to 74 s when Google is busy. Time is reported, not used as a cut-off.
                    c["max_seconds"] = 300
                c["max_calls"] = min(c["max_calls"], max(left, 0)) if not o.script else c["max_calls"]
                try:
                    row = r.run(c)
                except Exception as exc:
                    row = dict(base, verdict="harness_error", failure=f"{type(exc).__name__}: {exc}")
            else:
                row = dict(base, verdict="blocked" if c["blocked"] else "skipped", failure=why)
            r.rows.append(row)
            write(r.folder, r.rows)
            print(
                row["case"],
                row["verdict"],
                row.get("failure") or "",
                json.dumps(
                    {
                        k: row.get(k)
                        for k in (
                            "claimed",
                            "reason",
                            "planned_by",
                            "calls",
                            "proposals",
                            "pointer_moves",
                            "presses",
                            "wheels",
                            "cursor_px",
                            "first_action_ms",
                            "total_ms",
                            "down_on",
                            "notes",
                            "seen",
                            "stop_ms",
                            "takeover",
                        )
                        if row.get(k) not in (None, [], 0)
                    },
                    ensure_ascii=False,
                ),
                flush=True,
            )
            if row.get("claimed") == "stopped" and "act" not in c["opts"]:
                print("Stopped by the user or a safety check. No further cases were run.")
                break
    finally:
        r.finish()
    print("ledger", Ledger(LEDGER).status(), r.folder)


if __name__ == "__main__":
    main()
