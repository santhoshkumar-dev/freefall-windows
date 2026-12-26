"""The gate for signing in by voice: does a real Edge window take what ffdrive/vault.py fills in?

  app/brain/python/python.exe -B tests/benchmark/vault_gate.py . --run

It USES THE DESKTOP for about a minute: an Edge window of its own comes to the front (guest, empty profile in a temporary
folder) with the made-up sign-in pages of tests/benchmark/town.py on 127.0.0.1. The only input is a tap of Alt, with which
winutil.focus brings that window to the front. No mouse, no typing, no internet, no microphone. Do not touch the PC meanwhile: when another window comes to the front, the point fails and nothing is filled.
Without --run nothing happens. At the end only the Edge that was started here is closed. The logins of the person are not read.
"""

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

if len(sys.argv) < 3 or sys.argv[2] != "--run":
    sys.exit(__doc__)
APP = Path(sys.argv[1]).resolve()
sys.path[:0] = [str(APP), str(APP / "tests" / "benchmark")]
from ffdrive import vault, winutil as wu  # noqa: E402
from ffdrive.vault import Login  # noqa: E402
from town import Town  # noqa: E402

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
RESULTS, SAID = [], []


def point(name, good, more=""):
    RESULTS.append(bool(good))
    print(f"{'PASS' if good else 'FAIL'}  {name}{'  ' + more if more else ''}", flush=True)


class Gate:
    def __init__(self, folder):
        self.town = Town()
        self.args = [
            f"--user-data-dir={folder}\\edge",
            "--guest",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-sync",
        ]
        self.edge = subprocess.Popen(
            [EDGE, *self.args, "--window-position=140,40", "--window-size=1200,860", "about:blank"]
        )
        if not self.until(self.window, 15):
            raise RuntimeError("the test browser did not open")
        me = self.town.state["signin"]
        self.user, self.password = me["user"], me["password"]
        self.place = f"http://127.0.0.1:{self.town.server.server_port}"

    @staticmethod
    def until(check, seconds):
        end = time.monotonic() + seconds
        while not (found := check()) and time.monotonic() < end:
            time.sleep(0.1)
        return found

    def window(self):
        return next((win for win in wu.windows_of("msedge.exe") if win.pid == self.edge.pid), None)

    def show(self, path, away=False, **changes):
        """One of the pages in front. `away`: the page then reports every input event."""
        self.town.reset(signin=changes)
        if away:
            self.town.log.append(dict(t=0, app="mail", act="sent away", trusted=True, args={}))
        subprocess.run([EDGE, *self.args, self.town.url(path)], timeout=20)
        time.sleep(1.2)
        wu.focus(self.window().hwnd, timeout=2)
        self.save(self.place)

    def save(self, place):
        self.login = Login(place, user=self.user, password=self.password)
        vault.save(vault.PATH, [self.login])

    def do(self, what, **more):
        """One order as the desk gives it, only while our own Edge is in front."""
        front = wu.foreground()
        if not front or front.pid != self.edge.pid:
            return dict(status="not in front")
        hands = vault.Hands(lambda ev, **kw: SAID.append((ev, kw)), lambda: False, ui_pid=os.getpid())
        result = hands.run("login", "", id=self.login.id, what=what, **more)
        SAID.append(result)
        return result

    def seen(self, kind="password"):
        with vault.opened(self.window()) as page:
            return [page.prop(el, vault.VALUE) or "" for el in page.wanted(kind)]

    # ---- the points
    def one_page(self):
        self.show("signin", away=True)
        began = time.monotonic()
        look = vault.look(self.window())
        point(
            "the page is recognised",
            (look["place"], look["passwords"], look["user"]) == (self.place, 1, True),
            f"{time.monotonic() - began:.1f} s {look['why']}",
        )
        first, second = self.do("user"), self.do("password")
        point(
            "SetValue is taken",
            (first["status"], second["status"]) == ("done", "done"),
            f"{first.get('ms')} and {second.get('ms')} ms",
        )
        shown = self.seen()
        point(
            "the password is shown as one sign for each character",
            [len(text) for text in shown] == [len(self.password)],
            f"lengths {[len(text) for text in shown]}",
        )
        point("and is not readable in it", self.password not in "".join(shown))
        events = self.until(lambda: {e["field"]: e["length"] for e in self.town.did("typed")}, 2) or {}
        point(
            "the page gets input events",
            events.get("password") == len(self.password),
            f"{events}, needed by pages made with React and the like",
        )
        sent = self.do("submit")
        point("Invoke presses the button", len(self.town.did("signin")) == 1)
        right = (self.town.did("signin") or [{}])[0].get("password", {})
        point("the page got the right password", right.get("right") is True, str(right))
        point("the end is seen", sent.get("seen") == "in", f"{sent.get('seen')} after {sent.get('ms')} ms")

    def two_pages(self):
        self.show("signin", steps=2)
        self.do("user")
        first = self.do("submit")
        point("two pages: the second one is seen", first.get("seen") == "password", str(first.get("seen")))
        self.do("password")
        point("two pages: signed in", self.do("submit").get("seen") == "in" and self.town.state["signin"]["inside"])

    def with_code(self):
        self.show("signin", code="482913")
        self.do("user"), self.do("password")
        point("a code is asked for", self.do("submit").get("seen") == "code")
        filled = self.do("code", text="482913")
        point(
            "the code is filled in and accepted",
            filled["status"] == "done" and self.do("submit").get("seen") == "in",
            filled["summary"],
        )

    def with_boxes(self):
        for alone, name in ((False, "with a button"), (True, "sent by itself")):
            self.show("signin", code="482913", boxes=True, alone=alone)
            self.do("user"), self.do("password")
            sent, look = self.do("submit"), vault.look(self.window())
            point(
                f"a box for each digit, {name}: the row is seen",
                (sent.get("seen"), sent.get("digits"), look["code"], look["digits"]) == ("code", 6, True, 6),
                f"{sent.get('seen')} {sent.get('digits')} {look['digits']}",
            )
            if not alone:
                point(
                    "a code of four digits is not filled into six boxes",
                    self.do("code", text="4829").get("seen") == "size",
                )
            filled = self.do("code", text="482913")
            last = filled if filled.get("seen") else self.do("submit", had="code")
            point(
                f"a box for each digit, {name}: accepted",
                (filled["status"], last.get("seen"), self.town.state["signin"]["inside"]) == ("done", "in", True),
                f"{filled['summary']} {filled.get('ms')} ms, {last.get('seen')} {last.get('ms')} ms",
            )

    def wrong_password(self):
        self.show("signin", password="something-else-1")
        self.do("user"), self.do("password")
        sent = self.do("submit")
        point(
            "a wrong password is no success",
            sent.get("seen") == "still" and not self.town.state["signin"]["inside"],
            str(sent.get("seen")),
        )

    def too_long(self):
        self.show("signin", longest=8)
        result, shown = self.do("password"), self.seen()
        point(
            "a page made for 8 characters: what is told is what the page holds",
            (result["status"] == "done") == ([len(text) for text in shown] == [len(self.password)]),
            f"{result['status']}, lengths {[len(text) for text in shown]}. Edge does not cut a filled-in value",
        )

    def changing(self):
        self.show("change")
        look = vault.look(self.window())
        self.login.old, self.login.password = self.password, vault.make()
        vault.save(vault.PATH, [self.login])
        new, old = self.do("new"), self.do("old")
        point(
            "change: old and new go into the right fields",
            (new["status"], old["status"]) == ("done", "done"),
            f"{new['summary']} {old['summary']}",
        )
        point("change: the button is found", look["buttons"] == ["Change password"], str(look["buttons"]))
        self.do("submit", text="Change password")
        point("change: the page took it", self.town.state["signin"]["changed"] == 1)

    def refused(self):
        self.show("framed")
        look, result = vault.look(self.window()), self.do("password")
        point(
            "a sign-in box from another place gets nothing",
            not look["place"] and result["status"] == "blocked",
            look["why"],
        )
        self.show("signin")
        self.save("http://127.0.0.1:1")
        result = self.do("password")
        point(
            "a login of another place is not filled in",
            result["status"] == "blocked" and self.seen() == [""],
            result["summary"],
        )

    def address_bar(self):
        self.show("signin")
        with vault.opened(self.window()) as page:
            bars = page.bars()
            point(
                "the address bar is found",
                any(vault.host(page.prop(el, vault.VALUE)) == "127.0.0.1" for el in bars),
                f"{len(bars)} fields outside the page",
            )
            if bars:
                page.focus(bars[0])
        time.sleep(0.3)
        result = self.do("password")
        point(
            "a cursor in the address bar does no harm",
            result["status"] == "done" and self.seen() and len(self.seen()[0]) == len(self.password),
            result["summary"],
        )

    def close(self):
        for win in wu.windows_of("msedge.exe"):
            if win.pid == self.edge.pid:
                wu.user32.PostMessageW(win.hwnd, 0x10, 0, 0)
        try:
            self.edge.wait(6)
        except subprocess.TimeoutExpired:
            self.edge.terminate()
        self.town.close()


with tempfile.TemporaryDirectory(prefix="ffgate-", ignore_cleanup_errors=True) as folder:
    vault.PATH = Path(folder) / "logins.bin"
    gate = None
    try:
        gate = Gate(folder)
        for check in (
            gate.one_page,
            gate.two_pages,
            gate.with_code,
            gate.with_boxes,
            gate.wrong_password,
            gate.too_long,
            gate.changing,
            gate.refused,
            gate.address_bar,
        ):
            try:
                check()
            except Exception as problem:  # the text of an error may hold what was filled in
                point(
                    check.__name__,
                    False,
                    f"broke off: {type(problem).__name__} in line {problem.__traceback__.tb_next.tb_lineno if problem.__traceback__.tb_next else '?'}",
                )
        point(
            "no secret in what the task reports",
            gate.password not in json.dumps(SAID, default=str)
            and gate.login.password not in json.dumps(SAID, default=str),
        )
    finally:
        if gate:
            gate.close()
print(f"{sum(RESULTS)} of {len(RESULTS)} points passed")
sys.exit(0 if RESULTS and all(RESULTS) else 1)
