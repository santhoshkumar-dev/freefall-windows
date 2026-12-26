"""Explicit benchmark mode. Inactive unless FFBENCH_CONFIG names a config file.

Ordinary use never imports a limit from here: with the variable unset, load()
returns None and no window filter, call counter or evidence capture exists.
With it set, every problem fails closed (no config, no ledger, no budget = no call).
"""

from __future__ import annotations

import json
import msvcrt
import os
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

ENV = "FFBENCH_CONFIG"
CEILING = 150
LANES = ("product", "planning", "pointer")


class BenchError(RuntimeError):
    """Safe to show. The benchmark refuses to continue."""


class Ledger:
    """Append-only JSONL shared by every process of the campaign. A call is
    counted before it is sent and is never given back."""

    def __init__(self, path):
        self.path = Path(path)

    @staticmethod
    def create(path, prior: int, note: str, limit: int = CEILING):
        if not 0 <= prior <= limit <= CEILING:
            raise BenchError("Invalid call budget.")
        with Path(path).open("x", encoding="utf-8") as out:
            out.write(json.dumps(dict(kind="open", limit=limit, prior=prior, note=note, t=time.time())) + "\n")
        return Ledger(path)

    @contextmanager
    def _locked(self):
        if not self.path.is_file():
            raise BenchError("The benchmark call ledger is missing.")
        with open(str(self.path) + ".lock", "a+b") as lock:
            end = time.monotonic() + 15
            while True:
                try:
                    lock.seek(0)
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if time.monotonic() > end:
                        raise BenchError("The benchmark call ledger is busy.") from None
                    time.sleep(0.01)
            try:
                yield
            finally:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)

    def _rows(self):
        try:
            rows = [json.loads(line) for line in self.path.read_text("utf-8").splitlines()]
            head = rows[0]
            if (
                head["kind"] != "open"
                or type(head["limit"]) is not int
                or type(head["prior"]) is not int
                or not 0 <= head["prior"] <= head["limit"] <= CEILING
                or any(r["kind"] not in ("attempt", "outcome") for r in rows[1:])
            ):
                raise ValueError
            return rows
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            raise BenchError("The benchmark call ledger is unreadable.") from None

    def _append(self, row):
        with self.path.open("a", encoding="utf-8") as out:
            out.write(json.dumps(row) + "\n")
            out.flush()
            os.fsync(out.fileno())

    def status(self):
        with self._locked():
            rows = self._rows()
        used = rows[0]["prior"] + sum(r["kind"] == "attempt" for r in rows)
        return dict(limit=rows[0]["limit"], prior=rows[0]["prior"], used=used, remaining=rows[0]["limit"] - used)

    def reserve(self, *, run="", run_limit=None, reserve=0, **info):
        with self._locked():
            rows = self._rows()
            attempts = [r for r in rows if r["kind"] == "attempt"]
            if rows[0]["prior"] + len(attempts) + reserve >= rows[0]["limit"]:
                raise BenchError("The benchmark call budget is used up.")
            if run_limit is not None and sum(r.get("run") == run for r in attempts) >= run_limit:
                raise BenchError("This benchmark case used all its calls.")
            token = uuid.uuid4().hex
            self._append(dict(kind="attempt", id=token, run=run, t=time.time(), pid=os.getpid(), **info))
            return token

    def outcome(self, token, **info):
        with self._locked():
            self._append(dict(kind="outcome", id=token, t=time.time(), **info))


class Config:
    def __init__(self, raw):
        self.lane = raw["lane"]
        self.ledger = Ledger(raw["ledger"])
        self.run = raw["run"]
        self.case, self.seed, self.repeat, self.session = (raw[k] for k in ("case", "seed", "repeat", "session"))
        self.max_calls = raw["max_calls"]
        self.provider = raw.get("provider", "gemini")
        self.reserve_calls = raw.get("reserve_calls", 0)
        self.pids = set(raw["pids"])
        self.titles = tuple(raw["titles"])
        self.hidden = set(raw.get("hidden", ()))  # the person's own windows, when the test uses several apps
        self.keyboard = raw.get("keyboard") is True
        # Where this run's log goes, and the isolated browser profile for shortcut launches.
        self.logs = Path(raw["logs"]) if raw.get("logs") else None
        self.edge_args = [str(a) for a in raw.get("edge_args", ())]
        # Canned replies: real UI, guards and pointer, but no network and no model.
        self.script = raw.get("script")
        self.evidence = Path(raw["evidence"]) if raw.get("evidence") else None
        if (
            self.lane not in LANES
            or type(self.max_calls) is not int
            or self.max_calls < 0
            or not self.run
            or not self.titles
            or not all(self.titles)
        ):
            raise ValueError
        self.turn = 0

    def play(self, *request):
        """The scripted stand-in for the provider. Used only when `script` is set."""
        from .cloud import CloudError

        step = self.script.pop(0) if self.script else dict(text='done "script finished"')
        time.sleep(step.get("delay", 0))
        if step.get("error"):
            raise CloudError("Scripted provider failure.", step["error"], step.get("http"))
        return dict(candidates=[dict(finishReason="STOP", content=dict(parts=[dict(text=step["text"])]))])

    def ids(self):
        return dict(
            case=self.case, seed=self.seed, repeat=self.repeat, session=self.session, lane=self.lane, run=self.run
        )

    def window_allowed(self, win):
        """The foreground must be the runner's own process and carry a fixture title, or be no window of the person's."""
        if self.hidden:
            return bool(win and win.hwnd not in self.hidden)
        return bool(win and win.pid in self.pids and any(t in win.title for t in self.titles))

    def save(self, name, data):
        """Evidence is only kept when the runner marks the case as synthetic."""
        if self.evidence:
            self.evidence.mkdir(parents=True, exist_ok=True)
            (self.evidence / name).write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))


_loaded = {}


def load():
    path = os.environ.get(ENV)
    if not path:
        return None
    if path not in _loaded:
        try:
            _loaded[path] = Config(json.loads(Path(path).read_text("utf-8")))
        except (OSError, ValueError, KeyError, TypeError):
            raise BenchError("The benchmark configuration is missing or invalid.") from None
    return _loaded[path]
