"""Deterministic command router: explicit requests that need no visual reasoning.

Parses a small, fixed grammar ("open Gmail in Edge", "open Notepad and type Hello",
"switch to Edge", "new tab", "search YouTube for lofi") into steps and runs them
with validated launch targets plus visible keyboard input, then VERIFIES the result
from window state (titles, Notepad's text) instead of trusting the input API.
Anything it does not fully understand returns None and goes to the vision model.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from . import launcher as L
from . import winutil as wu

VK_CONTROL, VK_RETURN, VK_ESCAPE = 0x11, 0x0D, 0x1B
SKIP_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}

_OPEN = r"(?:open|launch|start|run|go to|goto|navigate to|bring up|show me|show|visit|load|pull up)"
_IN = r"(?:in|on|with|using|via|inside)"
# Spoken lead-ins ("okay, can you just go to google.com") never change what is asked.
_POLITE = re.compile(
    r"^(?:(?:please|can you|could you|would you|will you|just|now|so|well|fine|alright|all right|"
    r"go ahead and|i want you to|i need you to|let's|hey|hi|hello|ok|okay|freefall|free fall)[\s,.!]+)+",
    re.I,
)


@dataclass
class Plan:
    kind: str  # "open_site" | "open_app" | "switch" | "new_tab" | "app_type" | "search"
    app: str = ""
    url: str = ""
    keywords: tuple[str, ...] = ()
    text: str = ""
    label: str = ""
    steps: list[str] = field(default_factory=list)
    then: str = ""  # left for the vision planner after this plan ran (e.g. click play on a result)
    play: str = ""  # a query whose top search result is clicked and verified after this plan ran


def download_prompts(win):
    """Only native Edge download dialogs count. Never press their buttons."""
    from . import uia

    try:
        items = uia.inspect(win, table=True, documents=True)[1]
    except (OSError, ValueError):
        return None
    return {
        e["title"]
        for e in items
        if e["role"] == "AXRow" and e["layer"] == "dialog" and e["title"].startswith("What do you want to do with ")
    }


_CALC_QUESTION = "Which two numbers and operation should I calculate?"
_NUMBER = r"(-?[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]{1,6})?|-?[0-9]{1,9}(?:\.[0-9]{1,6})?)"
_SIGNS = {
    "+": "+",
    "plus": "+",
    "-": "-",
    "−": "-",
    "–": "-",
    "minus": "-",
    "*": "*",
    "x": "*",
    "×": "*",
    "times": "*",
    "multiplied by": "*",
    "into": "*",
    "/": "/",
    "÷": "/",
    "divided by": "/",
}
_SUM = re.compile(
    r"(?:open (?:the )?calculator (?:and|to) |use (?:the )?calculator to )?(?:calculate|compute|evaluate|work out)\s+(?:(?:what|how much) is )?"
    + _NUMBER
    + r"\s*("
    + "|".join(map(re.escape, sorted(_SIGNS, key=len, reverse=True)))
    + r")\s*"
    + _NUMBER
    + r"(?: (?:in|on|with|using) (?:the )?calculator)?(?:,? and (?:show|tell|give) me the (?:result|answer)|,? and show the (?:result|answer))?",
    re.I,
)


def shows(title, text):
    """The calculator's display holds the result of a sum such as 348*27."""
    found = re.fullmatch(r"Display is ([-−]?[\d,]+(?:\.\d+)?(?:e[+-]\d+)?)", title or "", re.I)
    a, sign, b = re.fullmatch(r"(-?[\d.]+)([+*/-])(-?[\d.]+)", text).groups()
    a, b = float(a), float(b)
    wanted = a + b if sign == "+" else a - b if sign == "-" else a * b if sign == "*" else a / b
    return bool(found) and abs(float(found[1].replace(",", "").replace("−", "-")) - wanted) <= 1e-9 * max(
        1, abs(wanted)
    )


def web_search(plan):
    """A search of the whole web, not of a site or app that was named."""
    return bool(plan and plan.kind == "search" and "context_search" in plan.steps)


_CALC_REQUEST = r"(?:open calculator and )?(?:calculate|compute|evaluate)(?: in calculator)?"
_SEARCH_REQUEST = r"search (?:on )?(" + "|".join(map(re.escape, L.SEARCH)) + r")(?: for)?"


def search_question(engine: str) -> str:
    return f"What should I search for on {engine.title()}?"


def polite_tail(text: str) -> str:
    """Drop one closing "please" or "thanks". "Play Please Please Please" keeps its title."""
    m = re.fullmatch(r"(.+?)(?:,\s*|\s+)(please|thanks|thank you)\s*[?.!]*", text, re.I | re.S)
    if not m or re.search(r"\bplease$", m[1], re.I) or re.search(r"[\"']", text[m.end(1) :]) or "\n" in text:
        return text
    return m[1].rstrip(" ,")


_REASONS = (
    ("esc", r"\besc\b"),
    ("user_input", r"you took over"),
    ("panel", r"from the panel|panel closed"),
    ("scan_incomplete", r"scan was incomplete"),
    ("screen_changing", r"screen changed three times"),
    ("app_not_allowed", r"not an allowed app"),
    ("foreground_changed", r"window in front changed|changed to|target changed|lost focus"),
    ("window_not_front", r"not in front|did not come to the front|come to the front|in front"),
    ("not_installed", r"not installed|not found|could not find|no installed"),
    ("launch_failed", r"could not (?:open|start|launch)"),
    ("page_unconfirmed", r"never confirmed|did not confirm|cannot confirm its address"),
    ("page_empty", r"no readable content"),
    ("scroll_unchanged", r"scroll position did not change|did not move"),
    ("scroll_unconfirmed", r"verify scrolling"),
    ("protected", r"protected|secure|credential|password"),
    ("no_window", r"no window appeared"),
    ("unconfirmed", r"could not (?:independently )?confirm|could not verify"),
)


def reason_code(summary: str) -> str:
    """A fixed category for logs. Summaries can name apps or pages, so they are never logged."""
    return next((code for code, why in _REASONS if re.search(why, summary or "", re.I)), "other")


# A second command behind what is searched for: "... and play the first one", "... , then read it", "... . Note it".
_ALSO = re.compile(
    r"(?i)\bthen\b|(?:[.;!?,]\s+|\band\s+)(?:also\s+|please\s+)?(?:go|navigate|switch|scroll|delete|remove|click|press|choose|pick|select|open|launch|start|close|play|watch|pause|stop|read|tell|say|show|give|explain|"
    r"summari[sz]e|translate|compare|check|sort|filter|find|search|note|write|type|add|put|copy|save|take|make|create|prepare|draft|send|share|print|download|buy|order|book)\s+\S"
)


def parse(task: str) -> Plan | None:
    t = _POLITE.sub("", task.strip()).strip().rstrip(".!")
    t = polite_tail(t)
    if re.match(
        r"(?i)^(?:open|launch|start|switch|search|look up|go to|show|find|calculate|compute|play)\b", t
    ) and not re.search(r"(?i)\b(?:type|write|enter)\b|https?://", t):
        t = t.rstrip("?").strip()
        t = re.sub(r"^open\s+for\s+", "open ", t, flags=re.I)
    if re.fullmatch(_CALC_REQUEST, t, re.I):
        return Plan("clarify", label="Ask for the calculation", text=_CALC_QUESTION)
    followup = re.fullmatch(
        _CALC_REQUEST
        + r"\nYou asked: "
        + re.escape(_CALC_QUESTION)
        + r"\nThe user answered: ([0-9]{1,6} *[+*-] *[0-9]{1,6})",
        t,
        re.I,
    )
    if followup:
        t = "calculate " + followup[1]
    original, separator, continuation = t.partition("\nYou asked: ")
    search = re.fullmatch(_SEARCH_REQUEST, original.rstrip("?.! "), re.I)
    if search:
        engine = search[1].lower()
        question = search_question(engine)
        if not separator:
            return Plan("clarify", label=f"Ask for the {engine} search topic", text=question)
        prompt, answered, topic = continuation.partition("\nThe user answered: ")
        if answered and prompt == question and 0 < len(topic.strip()) <= 300 and topic.isprintable():
            url = L.search_url(engine, topic.strip())
            if url:
                return Plan("search", app="edge", url=url, label=f"Search {engine}")
    if not t or len(t) > 300 or "\n" in t:
        return None
    if re.search(
        r"\b(?:and then|then|and) (?:go to|navigate|switch|delete|click|send|download|open|launch|close|prepare|draft|summari[sz]e)\b",
        t,
        re.I,
    ):
        return None
    from . import browser_actions

    operations = browser_actions.intent(t)
    if operations:
        return Plan("browser", label=" · ".join(op.title() for op, _, _ in operations), text=t)
    low = t.lower()
    pending_file = re.fullmatch(
        r"save pending edge download ([\w][\w.()-]{0,140}\.(?:zip|txt|csv|pdf|png|jpg|json))", t, re.I
    )
    if pending_file:
        return Plan("save_pending", app="edge", text=pending_file[1], label="Save named Edge download")

    song_search = re.fullmatch(r"(?:find|search for) songs? (?:on youtube music )?matching (.+)", t, re.I)
    if song_search:
        query = song_search[1]
        return Plan(
            "search",
            app="edge",
            url=L.search_url("youtube music", query),
            label="Find matching songs on YouTube Music",
            text=query,
            steps=["songs"],
        )

    mail = re.fullmatch(r"send (?:the )?gmail draft to myself with subject (.{1,90})", t, re.I)
    if mail and mail[1].isprintable():
        return Plan("selfmail", app="edge", text=mail[1], label="Review Gmail draft to yourself")

    control = re.fullmatch(r"(pause|resume) (?:media |audio )?playback(?: in (?:microsoft )?edge)?", low)
    if control:
        return Plan("transport", app="edge", text=control[1], label=control[1].title() + " Edge playback")

    download = re.fullmatch(r"download\s+(?:the\s+file\s+)?(https://\S+)", t, re.I)
    if download and L.valid_https(download[1]):
        return Plan("open_site", app="edge", url=download[1], label="Open download URL in Edge", text="download")

    arithmetic = _SUM.fullmatch(low)
    if arithmetic:
        a, sign, b = arithmetic[1].replace(",", ""), _SIGNS[arithmetic[2]], arithmetic[3].replace(",", "")
        if sign != "/" or float(b):
            return Plan("calculate", app="calculator", text=a + sign + b, label="Calculate in Windows Calculator")

    # "open notepad and type hello world"
    m = re.fullmatch(
        _OPEN + r"\s+(?:a\s+new\s+)?(notepad|wordpad)(?:\s+window)?\s*(?:,|and|then)\s+(?:type|write|enter)\s+(.+)",
        t,
        re.I,
    )
    if m:
        text = m.group(2).strip()
        if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
            text = text[1:-1]
        if 0 < len(text) <= 500:
            return Plan("app_type", app=m.group(1).lower(), text=text, label=f"Open {m.group(1)} and type text")

    # "search youtube for lofi" / "search for cats on google"
    m = (
        re.fullmatch(
            r"search\s+(google|youtube music|youtube|bing|wikipedia)\s+for\s+(.+?)(?:\s+"
            + _IN
            + r"\s+(edge|chrome|firefox))?",
            t,
            re.I,
        )
        or None
    )
    if m and not _ALSO.search(m.group(2)):
        url = L.search_url(m.group(1), m.group(2))
        if url:
            return Plan(
                "search", app=(m.group(3) or "edge").lower(), url=url, keywords=(), label=f"Search {m.group(1)}"
            )
    m = re.fullmatch(
        r"(?:search|look\s+up)\s+(?:for\s+)?(.+?)\s+on\s+(google|youtube music|youtube|bing|wikipedia)(?:\s+"
        + _IN
        + r"\s+(edge|chrome|firefox))?",
        t,
        re.I,
    )
    if m and not _ALSO.search(m.group(1)):
        url = L.search_url(m.group(2), m.group(1))
        if url:
            return Plan("search", app=(m.group(3) or "edge").lower(), url=url, label=f"Search {m.group(2)}")

    generic = re.fullmatch(r"(?:search(?: the web)? for|look up|google)\s+(.+)", t, re.I)
    if generic and not _ALSO.search(generic[1]):
        query = generic[1]
        return Plan(
            "search",
            app="edge",
            url=L.search_url("google", query),
            text=query,
            label="Searching the web",
            steps=["context_search"],
        )

    # new tab
    m = re.fullmatch(
        r"(?:open|create|make|add)\s+(?:a\s+)?new\s+(?:browser\s+)?tab(?:\s+"
        + _IN
        + r"\s+(edge|chrome|firefox|the browser|my browser))?",
        t,
        re.I,
    )
    if m:
        app = (m.group(1) or "edge").lower().replace("the browser", "edge").replace("my browser", "edge")
        return Plan("new_tab", app=app, label="New browser tab")

    # switch to X
    m = re.fullmatch(r"(?:switch|go back|change|return)\s+to\s+(.+)|(?:focus|activate)\s+(.+)", t, re.I)
    if m:
        name = (m.group(1) or m.group(2)).strip()
        if L.normalize(name) in L.APPS and L.resolve_app(name):
            return Plan("switch", app=name, label=f"Switch to {L.normalize(name)}")
        return None

    # "play starboy", "open youtube music and play starboy": its search page. What is said to be on the screen is never searched for.
    from . import onpage

    if (wish := onpage.wish(t)) or re.match(r"play\b", t, re.I):
        return onpage.looking(wish) if wish else None

    # "open youtube and search for lofi" / "find lofi on yt music [in edge]" -> its search page
    _SITE = r"(?:the\s+)?(youtube music|yt music|ytmusic|youtube|yt)"
    # "in edge", "on the edge browser", or just "... yt music edge"
    _BROWSER = r"(?:\s+(?:" + _IN + r"\s+)?(?:the\s+|my\s+)?(?:edge|microsoft edge|browser)(?:\s+browser)?)?"
    m = re.fullmatch(
        _OPEN
        + r"\s+"
        + _SITE
        + _BROWSER
        + r"\s*,?\s+(?:and|then|and then)\s+(search for|search|find)\s+(.+?)"
        + _BROWSER,
        t,
        re.I,
    ) or re.fullmatch(r"(search for|search|find)\s+(.+?)\s+(?:on|in|using)\s+" + _SITE + _BROWSER, t, re.I)
    if m:
        g = m.groups()
        site, verb, query = (
            (g[0], g[1], g[2])
            if g[0].lower() in ("youtube music", "yt music", "ytmusic", "youtube", "yt")
            else (g[2], g[0], g[1])
        )
        query = re.sub(r"\s+(?:song|track|music|video|album)$", "", query.strip(), flags=re.I)
        url = L.search_url(site, query)
        if url and query and not _ALSO.search(query):
            return Plan("search", app="edge", url=url, label=f'{verb.title()} "{query}" on {L.normalize(site)}')

    # open X [in Y]
    m = re.fullmatch(
        _OPEN
        + r"\s+(.+?)(?:\s+"
        + _IN
        + r"\s+(?:the\s+|my\s+)?(edge|microsoft edge|chrome|google chrome|firefox|browser|a new tab|new tab)(?:\s+browser)?)?",
        t,
        re.I,
    )
    if not m and L.normalize(t) in L.SITES:
        m = re.fullmatch(_OPEN + r"\s+(.+)()", "open " + t, re.I)  # a bare site name ("youtube music") means open it
    if m:
        target, browser = m.group(1).strip(), (m.group(2) or "").lower()
        target = re.sub(r"^(?:the|my)\s+", "", target, flags=re.I)
        if re.search(r"\.(?:pdf|docx?|xlsx?|pptx?|txt|jpg|jpeg|zip|png|csv)$", target, re.I) and not target.startswith(
            "https://"
        ):
            return None
        if re.search(r"\b(and|then|after)\b", target, re.I):
            return None  # multi-step: leave it to the planner
        # Voice transcription sometimes attaches a domain suffix to a spoken site name.
        if target.lower().endswith(".com") and " " in target and L.normalize(target[:-4]) in L.SITES:
            target = target[:-4]
        site = L.resolve_url(target)
        if site:
            b = (
                "edge"
                if browser in ("", "browser", "a new tab", "new tab", "microsoft edge")
                else browser.replace("google ", "")
            )
            return Plan("open_site", app=b, url=site[0], keywords=site[1], label=f"Open {L.normalize(target)}")
        # Navigation can refer to an in-app destination. Avoid fuzzy Start menu
        # matches here. Explicit launch requests still use the full resolver.
        if re.match(r"^(?:go to|goto|navigate to|show|show me)\s", t, re.I):
            name = L.normalize(target)
            if L.APP_ALIASES.get(name, name) not in L.APPS:
                return None
        if not browser and L.resolve_app(target):
            return Plan("open_app", app=target, label=f"Open {L.normalize(target)}")
    return None


# Sites a person keeps one tab of. WhatsApp even refuses to run in two.
SHARED = {"www.google.com"}  # several sites at one address: an open tab there may be a map or an old search


class Router:
    """Runs a Plan. `emit(ev, **kw)` streams progress; `stopped()` is checked between steps;
    `drive` = visible keyboard steps allowed (Drive); otherwise launch-only (Background)."""

    def __init__(self, emit, stopped, drive: bool):
        self.emit = emit
        self.stopped = stopped
        self.drive = drive
        self.auto_verified = False

    def step(self, msg: str) -> None:
        self.emit("action", line=msg, status="ok")

    def fail(self, why: str) -> dict:
        return {"status": "failed", "summary": why}

    def run(self, p: Plan) -> dict:
        t0 = time.monotonic()
        try:
            from .intent import Operation

            op = Operation(p.kind, p.app, vars(p), p.label or p.kind, getattr(wu, "generation", 0), 0)
            self._check()
            if not op.validate(getattr(wu, "generation", 0), 0, wu.input_desktop().lower() == "default"):
                return self.fail("The desktop is protected.")
            res = getattr(self, "_" + p.kind)(p)
            self._check()
            op.finish(res["status"], "router")
            self.emit("operation", status=op.state, path=p.kind, source=op.evidence)
        except _Unexpected as exc:
            res = self.fail(str(exc))
        except _Stopped:
            wu.release_modifiers()
            res = {"status": "stopped", "summary": "stopped by you"}
        res["ms"] = round((time.monotonic() - t0) * 1000)
        return res

    # -- helpers -------------------------------------------------------------
    def _check(self) -> None:
        if self.stopped():
            raise _Stopped()

    def _guard_fg(self, expect_hwnd: int) -> None:
        if wu.input_desktop().lower() != "default":
            raise _Unexpected("secure desktop")
        fg = wu.foreground()
        if not fg or fg.hwnd != expect_hwnd:
            raise _Unexpected("the window in front changed, so I stopped")
        if why := wu.protected_reason(fg):
            raise _Unexpected(why)
        if wu.AUTH_TITLE.search(fg.title) and not getattr(self, "sees", False):
            raise _Unexpected("credential page")
        self.expected = expect_hwnd

    def _chord(self, vk_mod: int, vk: int) -> None:
        user32 = wu.user32
        self._check()
        if getattr(self, "expected", None):
            self._guard_fg(self.expected)
        # down mod, tap key, up mod (all tagged)
        items = []
        for code, up in ((vk_mod, False), (vk, False), (vk, True), (vk_mod, True)):
            i = wu._INPUT()
            i.type = wu.INPUT_KEYBOARD
            i.ki = wu._KI(code, user32.MapVirtualKeyW(code, 0) & 0xFF, wu.KEYEVENTF_KEYUP if up else 0, 0, wu.OUR_TAG)
            items.append(i)
        wu._send(items)

    def _type(self, text: str) -> None:
        from . import a11y

        focused = a11y.focused(self.expected)
        from . import uia

        win = wu.foreground()
        if not win or win.hwnd != self.expected or uia.focus_info(win) not in uia.FIELDS:
            raise _Unexpected("Cannot confirm an editable field")
        if focused and focused.get("password"):
            raise _Unexpected("password field")
        for n, ch in enumerate(text):
            self._check()
            if wu.user32.GetForegroundWindow() != self.expected or wu.input_desktop().lower() != "default":
                raise _Unexpected("input target changed")
            if n:
                time.sleep(0.015)
            self._check()
            if wu.user32.GetForegroundWindow() != self.expected:
                raise _Unexpected("Input focus changed")
            if ch == "\n":
                wu.key_tap(VK_RETURN)
                continue
            items = []
            units = ch.encode("utf-16-le")
            for i in range(0, len(units), 2):
                cu = units[i] | (units[i + 1] << 8)
                for up in (False, True):
                    it = wu._INPUT()
                    it.type = wu.INPUT_KEYBOARD
                    it.ki = wu._KI(0, cu, 0x0004 | (wu.KEYEVENTF_KEYUP if up else 0), 0, wu.OUR_TAG)
                    items.append(it)
            wu._send(items)

    def _browser_exe(self, name: str) -> str:
        r = L.resolve_app(name)
        return r[2] if r and r[2] in L.BROWSER_EXES else "msedge.exe"

    def _wait_title(
        self, exe: str, keywords, timeout: float, hwnd: int | None = None, before: str = "", prefer: int | None = None
    ):
        end = time.monotonic() + timeout
        last = None
        while time.monotonic() < end:
            self._check()
            wins = [w for w in wu.windows_of(exe) if hwnd is None or w.hwnd == hwnd]
            wins.sort(key=lambda w: w.hwnd != prefer)
            if prefer is not None and not keywords:
                wins = [w for w in wins if w.hwnd == prefer]
            for w in wins:
                tl = w.title.lower()
                if last is None or w.hwnd == prefer:
                    last = w
                if keywords and any(k in tl for k in keywords):
                    return w, True
                if not keywords and w.title != before and "new tab" not in tl and tl.strip():
                    return w, True
            time.sleep(0.25)
        return last, False

    # -- plans -----------------------------------------------------------------
    def _open_site(self, p: Plan) -> dict:
        exe = self._browser_exe(p.app)
        host = p.url.split("/")[2]
        wins = [w for w in wu.windows_of(exe) if w.cls not in SKIP_CLASSES]
        from . import media

        music = exe == "msedge.exe" and host == "music.youtube.com"
        edge = exe == "msedge.exe"
        if edge:
            wins = [w for w in wins if media.address(w) is not None]
        # Edge can switch HWNDs on a new tab or while showing its address popup.
        # Hand ordinary HTTPS requests to Edge directly, then verify the live destination.
        if (
            edge
            and self.drive
            and not music
            and not p.play
            and p.text != "download"
            and not re.search(r"\.(zip|csv|txt|pdf|xlsx|docx)(?:[?#]|$)", p.url, re.I)
            and L.valid_https(p.url)
        ):
            for candidate in wins:
                if p.keywords and any(k in candidate.title.lower() for k in p.keywords):
                    from urllib.parse import urlsplit

                    current = urlsplit(media.address(candidate) or "")
                    if (
                        current.hostname == host
                        and current.path.rstrip("/") == urlsplit(p.url).path.rstrip("/")
                        and wu.focus(candidate.hwnd)
                    ):
                        result = self._site_result(p, candidate, True, host, reused=True)
                        if result["status"] == "done":
                            return result
            if host not in SHARED and p.kind == "open_site" and (tab := self._other_tab(p, wins, host)):
                return tab
            self._check()
            self.step(f"Open {host} in Edge")
            from . import bench

            campaign = bench.load()
            if not wu.shell_open(exe, " ".join([*(campaign.edge_args if campaign else ()), p.url])):
                return self.fail("Windows could not open Edge.")
            deadline = time.monotonic() + 12
            while time.monotonic() < deadline:
                self._check()
                current = wu.foreground()
                if current and current.exe == exe and current.title and not current.title.lower().startswith("new tab"):
                    if not p.keywords or any(k in current.title.lower() for k in p.keywords):
                        result = self._site_result(p, current, True, host)
                        if result["status"] == "done":
                            return result
                time.sleep(0.2)
            return dict(status="unverified", summary=f"Edge did not confirm {host} in the active tab.")
        # Already showing? Switch to it instead of adding another tab.
        if p.keywords:
            primary = p.keywords[0]
            for w in wins:
                if primary in w.title.lower() and (
                    not music or (media.address(w) or "").startswith("https://music.youtube.com/")
                ):
                    self.step(f"switch to the open {host} window")
                    if wu.focus(w.hwnd):
                        return self._site_result(p, wu.info(w.hwnd) or w, True, host, reused=True)
        if wins and self.drive:
            fg = wu.foreground()
            order = sorted(wins, key=lambda w: (not (fg and fg.hwnd == w.hwnd), bool(wu.user32.IsIconic(w.hwnd))))
            w = None
            for cand in order:
                self.step(f"focus {cand.app}")
                if wu.focus(cand.hwnd, timeout=2.5):
                    w = cand
                    break
            if w is None:
                return self._launch_site(
                    p, exe, host, note="the browser window would not come forward, so Windows opened the page"
                )
            self._check()
            try:
                self._guard_fg(w.hwnd)
                before = wu.info(w.hwnd).title
                home = L._known_site("https://" + host)
                same_site = bool(home and home[1] and home[1][0] in before.lower())
                if music:
                    same_site = (media.address(w) or "").startswith("https://music.youtube.com/")
                if same_site:
                    self.step(f"reuse the {host} tab in front")
                if not before.lower().startswith("new tab") and not same_site:
                    self.step("press ctrl+t")
                    self._chord(VK_CONTROL, ord("T"))
                    time.sleep(0.45)
                    self._guard_fg(w.hwnd)
                watch_download = edge and (
                    p.text == "download" or re.search(r"\.(zip|csv|txt|pdf|xlsx|docx)(?:[?#]|$)", p.url, re.I)
                )
                if watch_download:
                    from . import downloads

                    pending = download_prompts(w)
                    destination = downloads.destination(p.url) if p.text == "download" else None
                if edge:
                    from . import uia

                    def guard():
                        self._check()
                        self._guard_fg(w.hwnd)
                        return True

                    def focus_bar(e, el):
                        if (
                            e["role"] == "AXTextField"
                            and e["layer"] is None
                            and e["title"] == "Address and search bar"
                            and e["enabled"]
                        ):
                            guard()
                            uia.call(el, 3)
                            return True

                    self.step("focus Edge address bar")
                    if not uia.inspect(w, table=True, documents=True, visit=focus_bar)[2]:
                        raise _Unexpected("Cannot locate Edge address bar")
                    deadline = time.monotonic() + 1.2
                    while time.monotonic() < deadline:
                        self._check()
                        if wu.user32.GetForegroundWindow() == w.hwnd and media.address(w, focused=True) is not None:
                            break
                        time.sleep(0.08)
                    else:
                        raise _Unexpected("Edge address bar did not acquire focus")
                    guard()
                    self._chord(VK_CONTROL, ord("A"))
                else:
                    self.step("press ctrl+l")
                    self._chord(VK_CONTROL, ord("L"))
                    time.sleep(0.15)
                self._guard_fg(w.hwnd)
                self.step(f'type "{p.url}"')
                if edge and media.address(w, focused=True) is None:
                    raise _Unexpected("Address bar focus not confirmed")
                self._type(p.url)
                time.sleep(0.1)
                self._guard_fg(w.hwnd)
                if edge and media.address(w, focused=True) is None:
                    raise _Unexpected("Address bar focus changed")
                self._check()
                self._guard_fg(w.hwnd)
                wu.key_tap(0x2E)  # Delete: drop any inline autocomplete suffix
                self.step("press return")
                self._check()
                self._guard_fg(w.hwnd)
                wu.key_tap(VK_RETURN)
            except _Unexpected as e:
                wu.release_modifiers()
                return self.fail(str(e))
            if watch_download:
                try:
                    return downloads.finish(self, w, destination, pending, guard)
                except _Unexpected as e:
                    return self.fail(str(e))
            if music and p.kind == "search" and not p.play:
                deadline = time.monotonic() + 8
                while time.monotonic() < deadline:
                    self._check()
                    if wu.user32.GetForegroundWindow() != w.hwnd:
                        break
                    entries = media.loaded(w, p.url)
                    if entries:
                        if p.steps != ["songs"]:
                            return self._site_result(p, w, True, host)
                        if not media.select_songs(w, p.url, guard):
                            return dict(status="unverified", summary="Songs filter unavailable.")
                        self.step("select Songs filter")
                        while time.monotonic() < deadline:
                            self._check()
                            # No input here. Edge can activate its owned mini player after selection.
                            current = wu.info(w.hwnd)
                            if (
                                not current
                                or current.pid != w.pid
                                or current.exe != w.exe
                                or wu.protected_reason(current)
                            ):
                                break
                            entries = media.loaded(current, p.url)
                            if any(e.get("selected") for e in entries) and media.result(entries, p.text, w.rect):
                                self.emit("verify", method="Selected Songs tab and matching Play label")
                                return dict(status="done", summary="Verified matching song control. Nothing played.")
                            time.sleep(0.25)
                        return dict(status="unverified", summary="No matching song control confirmed.")
                    time.sleep(0.2)
                return dict(status="unverified", summary="Search page not confirmed.")
            # Watch every window of the browser: an installed web app can take the page into its own window.
            if p.play:
                return dict(status="unverified", summary="Search submitted", browser=w.hwnd)
            got, ok = self._wait_title(exe, p.keywords, 15.0, before=before, prefer=w.hwnd)
            return self._site_result(p, got, ok, host)
        return self._launch_site(p, exe, host)

    def _other_tab(self, p: Plan, wins, host: str) -> dict | None:
        """The site in a tab that is open but not in front. Opening it twice would sign the first one out of the chat."""
        from . import browser_actions
        from .media import address

        site = host.removeprefix("www.")
        for win in wins:

            def guard():
                self._check()
                self._guard_fg(win.hwnd)

            try:
                tabs = [one for one in browser_actions.site_tabs(win) if one[3] == site]
                if not tabs or not wu.focus(win.hwnd, timeout=2.0):
                    continue
                tab = next((one for one in tabs if one[2]), tabs[-1])
                self.step(f"switch to the open {site} tab")
                if not tab[2] and not browser_actions.select_site(win, tab, guard):
                    continue
            except (OSError, ValueError, TimeoutError):
                continue
            end = time.monotonic() + 1.5
            while browser_actions.host_in(address(win) or "") != site and time.monotonic() < end:
                self._check()
                time.sleep(0.08)
            if browser_actions.host_in(address(win) or "") == site:
                return dict(
                    status="done",
                    summary=f"{L.normalize(p.keywords[0]).title()} was already open; switched to its tab.",
                )
        return None

    def _launch_site(self, p: Plan, exe: str, host: str, note: str = "") -> dict:
        self.step(f"launch {exe[:-4]} with {host}")
        if not wu.shell_open(exe, p.url):
            return self.fail(f"Windows could not start {exe}")
        if p.play:
            return dict(status="unverified", summary="Search submitted")
        got, ok = self._wait_title(exe, p.keywords, 20.0)
        if got:
            wu.focus(got.hwnd, timeout=1.0)
        r = self._site_result(p, got, ok, host)
        if note and r["status"] == "done":
            r["summary"] += f" ({note}.)"
        return r

    def _site_result(self, p: Plan, got, ok: bool, host: str, reused: bool = False) -> dict:
        if not ok:
            seen = got.title.lower() if got else ""
            if "music.youtube" in p.url and "youtube" in seen and "youtube music" not in seen:
                return {
                    "status": "unverified",
                    "summary": "Edge is showing YouTube, not YouTube Music: the page did not confirm it loaded. Nothing was played.",
                }
            return {
                "status": "unverified",
                "summary": f"Sent {host} to the browser, but the page title never confirmed it loaded (check the browser; navigation may have failed).",
            }
        if not got or wu.user32.GetForegroundWindow() != got.hwnd:
            return dict(status="unverified", summary="The requested page is not in front.")
        if got.exe == "msedge.exe":
            from .media import address
            from urllib.parse import urlsplit, parse_qs, unquote_plus

            raw = address(got) or ""
            current = urlsplit(raw if "://" in raw else "https://" + raw)
            wanted = urlsplit(p.url)
            actual = (current.hostname or "").removeprefix("www.")
            expected = (wanted.hostname or "").removeprefix("www.")
            query = parse_qs(wanted.query)
            terms = [v[0] for k, v in query.items() if k in ("q", "search", "search_query")]
            visible = unquote_plus(current.path + " " + current.query).replace("_", " ").casefold()
            if (
                not actual
                or actual != expected
                or any(t.casefold() not in visible for t in terms)
                or (not terms and wanted.path.strip("/") and current.path.rstrip("/") != wanted.path.rstrip("/"))
            ):
                return dict(status="unverified", summary="The browser address did not confirm the destination.")
        elif not p.keywords:
            return dict(status="unverified", summary="The page changed, but I cannot confirm its address.")
        if reused:
            return {"status": "done", "summary": f"{host} was already open in {got.app}; switched to it (no new tab)."}
        tl = got.title.lower()
        # Never report window titles verbatim: they can contain account names and message subjects.
        if "mail.google" in p.url:
            what = "Google sign-in page" if ("sign in" in tl or "google accounts" in tl) else "Gmail"
            note = (
                " Sign-in is left to you." if what.startswith("Google sign") else " Messages were not opened or read."
            )
            return {"status": "done", "summary": f"{what} is open in {got.app}.{note}"}
        if p.kind == "search":
            return {"status": "done", "summary": f"Search results are open in {got.app}."}
        if "music.youtube" in p.url:
            return {"status": "done", "summary": f"YouTube Music is open in {got.app}. Nothing was played."}
        return {"status": "done", "summary": f"{host} loaded in {got.app} (verified by the page title)."}

    def _search(self, p: Plan) -> dict:
        if p.steps == ["context_search"]:
            from .media import address
            from urllib.parse import urlsplit

            for win in wu.windows_of("msedge.exe"):
                host = urlsplit(address(win) or "").hostname or ""
                if host.endswith(".wikipedia.org") or host == "wikipedia.org":
                    p.url = L.search_url("wikipedia", p.text)
                    break
                if host:
                    break
        p.keywords = ()
        return self._open_site(p)

    def _browser(self, p):
        from . import browser_actions

        try:
            return browser_actions.execute(self, browser_actions.intent(p.text))
        except (_Unexpected, OSError, ValueError) as exc:
            self.emit("log", msg=f"Browser target unavailable: {type(exc).__name__}")
            return dict(status="unverified", summary="The browser changed before I could confirm the action.")

    def _save_pending(self, p):
        from . import media, downloads

        if not self.drive or not self.auto_verified:
            return self.fail("Saving a pending download requires Auto in Drive.")
        path = downloads.named_path(p.text)
        if not path:
            return self.fail("File already exists or name unsupported.")
        wins = [w for w in wu.windows_of("msedge.exe") if media.address(w) is not None]
        if len(wins) != 1 or not wu.focus(wins[0].hwnd):
            return self.fail("Choose a single Edge window.")
        win = wins[0]

        def guard():
            self._check()
            self._guard_fg(win.hwnd)
            return True

        try:
            guard()
            if not download_prompts(win):
                guard()
                self._chord(VK_CONTROL, ord("J"))
                self.step("show Edge downloads")
            return downloads.finish(self, win, path, set(), guard)
        except _Unexpected as exc:
            return self.fail(str(exc))

    def _clarify(self, p):
        return dict(status="asked", summary=p.text)

    def _transport(self, p):
        from . import media

        if not self.drive:
            return self.fail("Media control needs Drive.")

        def guard():
            self._check()
            return wu.input_desktop().lower() == "default"

        if guard() and media.transport(p.text, guard):
            self.emit("verify", method="GSMTC", state="Paused" if p.text == "pause" else "Playing")
            return dict(status="done", summary="Edge playback " + ("paused" if p.text == "pause" else "resumed") + ".")
        return dict(status="unverified", summary="Could not confirm a single controllable Edge session.")

    def _calculate(self, p):
        from . import uia

        if not self.drive:
            return self.fail("Calculation needs Drive.")
        opened = self._open_app(p)
        if opened["status"] != "done":
            return opened
        frame = wu.foreground()
        if not frame or frame.exe != "applicationframehost.exe" or frame.title != "Calculator":
            return self.fail("Calculator frame not confirmed")

        def child():
            return wu.user32.FindWindowExW(frame.hwnd, 0, "Windows.UI.Core.CoreWindow", None)

        app = wu.info(child())
        if not app or app.exe != "calculatorapp.exe":
            return self.fail("Calculator identity not confirmed")

        def guard():
            self._check()
            self._guard_fg(frame.hwnd)
            return child() == app.hwnd and wu.info(app.hwnd) == app

        def controls():
            if not guard():
                raise _Unexpected("Calculator changed")
            return {e["id"]: e for e in uia.inspect(app, table=True)[1] if e["id"]}

        ids = {
            "+": "plus",
            "-": "minus",
            "*": "multiply",
            "/": "divide",
            "=": "equal",
            "C": "clear",
            ".": "decimalSeparator",
            "n": "negate",
        }
        a, op, b = re.fullmatch(r"(-?[\d.]+)([+*/-])(-?[\d.]+)", p.text).groups()
        presses = "".join(
            n.lstrip("-") + ("n" if n.startswith("-") else "") + after for n, after in ((a, op), (b, "="))
        )
        try:
            end = time.monotonic() + 2
            while "CalculatorResults" not in (initial := controls()) and time.monotonic() < end:
                time.sleep(0.05)  # it is still being drawn
            if initial.get("Header", {}).get("title") not in ("Standard Calculator mode", "Scientific Calculator mode"):
                return self.fail("Please switch the calculator to Standard first.")
            if initial.get("CalculatorResults", {}).get("title") != "Display is 0" or initial.get(
                "CalculatorExpression", {}
            ).get("title"):
                presses = "C" + presses
            for char in presses:
                name = ids.get(char, "num" + char) + "Button"
                button = controls().get(name)
                if not button or uia.perform(app, button, "el_press", "", guard) != "ok":
                    return self.fail("Calculator button not verified")
                self.step("invoke " + name)
                time.sleep(0.08)
            deadline = time.monotonic() + 1
            while time.monotonic() < deadline:
                value = controls().get("CalculatorResults", {}).get("title", "")
                if shows(value, p.text):
                    sign = {"*": "×", "/": "÷", "-": "−"}.get(op, op)
                    return dict(status="done", summary=f"{a} {sign} {b} = {value.removeprefix('Display is ')}.")
                time.sleep(0.06)
        except (OSError, _Unexpected) as exc:
            return self.fail(str(exc))
        return dict(status="unverified", summary="Calculator display did not confirm the answer.")

    def _open_app(self, p: Plan) -> dict:
        r = L.resolve_app(p.app)
        if not r:
            return self.fail(f'"{p.app}" is not an allowed app')
        kind, target, owner = r
        name = L.normalize(p.app)
        before = {w.hwnd for w in wu.top_windows()}
        self.step(f'open "{name}"')
        ok, msg, owner = L.launch_app(p.app)
        if not ok:
            return self.fail(msg)
        if msg.startswith("switched"):
            fg = wu.foreground()
            if not fg or (fg.exe != owner if owner else fg.hwnd not in {w.hwnd for w in L.windows_called(name)}):
                return {"status": "unverified", "summary": "I could not confirm which window came forward."}
            return {"status": "done", "summary": f"{name.title()} was already open; it is now in front."}
        w = self._wait_new_window(name, owner, before, 10.0)
        if not w:
            return {"status": "unverified", "summary": f"Started {name}, but I could not tell which window is its own."}
        self._check()
        if owner == "calculatorapp.exe" and w.exe == "applicationframehost.exe" and w.title == "Calculator":
            owner = w.exe
        if owner and w.exe != owner or not wu.focus(w.hwnd, timeout=1.5) or wu.user32.GetForegroundWindow() != w.hwnd:
            return {"status": "unverified", "summary": "I could not verify the requested application in front."}
        return {"status": "done", "summary": f"{name.title()} is open and in front (verified window).", "hwnd": w.hwnd}

    def _wait_new_window(self, name: str, owner: str, before: set[int], timeout: float):
        end = time.monotonic() + timeout
        new, since = 0, 0.0
        while time.monotonic() < end:
            self._check()
            front = wu.foreground()
            if not owner and (
                w := next(
                    (w for w in L.windows_called(name) if w.hwnd not in before or front and w.hwnd == front.hwnd), None
                )
            ):
                return w
            if (
                front
                and front.hwnd not in before
                and front.cls not in SKIP_CLASSES
                and front.pid != getattr(self, "ui_pid", 0)
            ):
                if front.hwnd != new:
                    new, since = front.hwnd, time.monotonic()
                elif time.monotonic() - since > 1.0:
                    return (
                        None  # something came up that is called otherwise. Whoever looks at the screen sees what it is
                    )
            for w in wu.top_windows():
                if w.cls in SKIP_CLASSES or w.hwnd in before:
                    continue
                if owner == "calculatorapp.exe" and w.exe == "applicationframehost.exe" and w.title == "Calculator":
                    child = wu.info(wu.user32.FindWindowExW(w.hwnd, 0, "Windows.UI.Core.CoreWindow", None))
                    if child and child.exe == owner:
                        return w
                if (
                    owner
                    and w.exe == owner
                    and (owner != "explorer.exe" or w.cls in ("CabinetWClass", "ExploreWClass"))
                ):
                    return w
            time.sleep(0.15)
        return None

    def _switch(self, p: Plan) -> dict:
        r = L.resolve_app(p.app)
        name = L.normalize(p.app)
        owner = r[2] if r else ""
        cands = [
            w
            for w in wu.top_windows()
            if w.cls not in SKIP_CLASSES
            and not wu.protected_reason(w)
            and ((owner and w.exe == owner) or (not owner and name in w.title.lower()))
        ]
        if not cands:
            return self.fail(f'{name} is not open (say "open {name}" to start it)')
        chosen = wu.last_used(cands)
        self.step(f"switch to {chosen.app}")
        if not wu.focus(chosen.hwnd):
            return self.fail(f"{name} would not come to the front")
        return {"status": "done", "summary": f"{name.title()} is in front (verified foreground window)."}

    def _new_tab(self, p: Plan) -> dict:
        if not self.drive:
            return self.fail("new tab needs Drive mode (it presses ctrl+t)")
        exe = self._browser_exe(p.app)
        wins = wu.windows_of(exe)
        if not wins:
            self.step(f"launch {exe[:-4]}")
            wu.shell_open(exe)
            w = L.wait_window(exe, timeout=10)
            return {
                "status": "done" if w else "unverified",
                "summary": f"Started {exe[:-4]} with a new tab." if w else "Browser did not open.",
            }
        w = wu.last_used(wins)
        self.step(f"focus {w.app}")
        if not wu.focus(w.hwnd):
            return self.fail(f"{w.app} would not come forward")
        self.step("press ctrl+t")
        self._chord(VK_CONTROL, ord("T"))
        end = time.monotonic() + 3
        while time.monotonic() < end:
            t = wu.info(w.hwnd).title.lower()
            if "new tab" in t:
                return {"status": "done", "summary": f"Opened a new tab in {w.app} (verified)."}
            time.sleep(0.15)
        return {"status": "unverified", "summary": "Pressed ctrl+t but the window title did not show a new tab."}

    def _app_type(self, p: Plan) -> dict:
        if not self.drive:
            return self.fail("typing needs Drive mode")
        exe = "notepad.exe" if p.app == "notepad" else "wordpad.exe"
        before = {w.hwnd for w in wu.top_windows()}
        existing = wu.windows_of(exe)
        self.step(f'open "{p.app}"')
        if existing:
            w = existing[0]
            if not wu.focus(w.hwnd, timeout=3.0):
                return self.fail("Notepad would not come forward")
            # Never type into the user's open document: start a new tab/document first.
            self._guard_fg(w.hwnd)
            self.step("press ctrl+n (new document)")
            self._chord(VK_CONTROL, ord("N"))
            time.sleep(0.6)
            w = wu.foreground() or w
        else:
            wu.shell_open(exe)
            w = L.wait_window(exe, timeout=10, exclude=before)
            if not w:
                return {"status": "failed", "summary": "Notepad did not open within 10 s."}
            if not wu.focus(w.hwnd, timeout=3.0):
                return self.fail("Notepad opened but would not come to the front")
            time.sleep(0.4)
            if wu.window_text_deep(w.hwnd).strip():
                # Notepad restored an old session tab: use a fresh one.
                self._guard_fg(w.hwnd)
                self.step("press ctrl+n (new document)")
                self._chord(VK_CONTROL, ord("N"))
                time.sleep(0.6)
                w = wu.foreground() or w
        if w.exe != exe:
            return self.fail(f"expected {exe} in front but found {w.app}")
        from . import uia

        def blank_editor(entry, el):
            return (
                entry["role"] in ("AXTextArea", "AXTextField")
                and entry["enabled"]
                and uia.prop(el, 30008) is True
                and uia.prop(el, 30045) == ""
            )

        if exe in ("notepad.exe", "wordpad.exe"):
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                self._check()
                if wu.user32.GetForegroundWindow() != w.hwnd:
                    return self.fail("Notepad lost focus")
                if uia.inspect(w, table=True, visit=blank_editor)[2]:
                    break
                time.sleep(0.08)
            else:
                return self.fail("No focused blank editor confirmed. Nothing typed.")
        start_text = wu.window_text_deep(w.hwnd)
        try:
            self._guard_fg(w.hwnd)
            self.step(f'type "{p.text}"')
            self._type(p.text)
        except _Unexpected as e:
            wu.release_modifiers()
            return self.fail(str(e))
        time.sleep(0.3)
        text = wu.window_text_deep(w.hwnd)
        if p.text in text and text != start_text:
            return {
                "status": "done",
                "summary": f'Typed "{p.text}" in {p.app.title()} (verified: the text is in the document).',
            }
        if not text and not start_text:
            return {
                "status": "unverified",
                "summary": f"Typed the text, but {p.app.title()}'s text could not be read back to verify it.",
            }
        return {"status": "failed", "summary": f"Typed the text, but it does not appear in {p.app.title()}'s document."}


class _Stopped(Exception):
    pass


class _Unexpected(Exception):
    pass
