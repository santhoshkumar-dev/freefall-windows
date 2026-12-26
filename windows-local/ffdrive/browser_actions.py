"""Browser operations grounded in the window, native tab strip and document."""

import re
import time
from urllib.parse import urlsplit
from . import launcher, media, uia, winutil as wu

BROWSERS = {"edge": "msedge.exe", "chrome": "chrome.exe", "firefox": "firefox.exe"}
PREFIX = re.compile(
    r"^(?:(?:okay|ok|fine|alright|hey|freefall|please|just|now|go ahead and|can you|could you|would you|will you)[.,! ]+)+",
    re.I,
)


def intent(text):
    """Parse composable operations. Never interpret arbitrary text as a shortcut."""
    parts = re.split(
        r"\s*(?:,?\s+and then\s+|,?\s+then\s+|\s+and\s+(?=maximi[sz]e|minimi[sz]e|restore|scroll))",
        text.strip().rstrip("?.!"),
        flags=re.I,
    )
    commands = []
    for part in parts:
        phrase = PREFIX.sub("", part).strip().rstrip("?.!").lower()
        match = re.fullmatch(
            r"(?:please )?(?:scroll|page|move the page|go)(?: (?:this |the )?(?:page|screen))? (up|down)(?: (?:a bit|a little|one page|please|for me))?",
            phrase,
        )
        if match:
            commands.append(("scroll", match[1], ""))
            continue
        match = re.fullmatch(
            r"(maximi[sz]e|minimi[sz]e|restore) (?:(?:the|this|my) )?(?:microsoft |google )?(edge|chrome|firefox|browser)(?: (?:browser|window))?",
            phrase,
        )
        if match:
            commands.append((match[1].replace("se", "ze"), "", BROWSERS.get(match[2], "")))
            continue
        match = re.fullmatch(
            r"(?:close|dismiss|shut|close out of) (?:(this|the|my|current|active) )?(?:(.{1,60}?) )?tab(?: (?:in|on) (edge|chrome|firefox))?(?: please| for me)?",
            phrase,
        )
        if match:
            name = (match[2] or "").strip()
            if re.search(r"\b(?:all|other|every|except|and|then|next|previous|last|first|left|right|not)\b", name):
                return None
            if name in ("browser", "current", "active"):
                name = ""
            op = "named" if name and match[1] not in ("this", "current", "active") else "close"
            commands.append((op, name, BROWSERS.get(match[3], "")))
            continue
        return None
    return commands if len(commands) <= 3 and sum(c[0] in ("close", "named") for c in commands) <= 1 else None


def tabs(win):
    items = []

    def visit(e, el):
        if e["role"] == "AXTab" and e["layer"] is None and e["enabled"]:
            label = re.split(r" - Memory usage", e["title"], flags=re.I)[0]
            items.append((label, e["rect"], uia.prop(el, 30079) is True))

    uia.inspect(win, table=True, documents=True, visit=visit, chrome_only=True)
    return items


def host_in(text):
    """The website in the description of a tab: “web.whatsapp.com”. "" when there is none."""
    found = re.match(
        r"(?:https?://)?(?:www\.)?((?:[\w-]+\.)+[a-z]{2,}|localhost)(?![\w.-])", (text or "").strip().lower()
    )
    return found[1] if found else ""


def site_tabs(win):
    """[(title, place, whether it is in front, its website)]. The browser tells the website of every tab, also of one in the background. A title says little:
    a post on Reddit does not have the word in it, and “(3) WhatsApp” is “(4) WhatsApp” a moment later."""
    items = []

    def visit(e, el):
        if e["role"] == "AXTab" and e["layer"] is None and e["enabled"]:
            items.append((e["title"], e["rect"], uia.prop(el, 30079) is True, host_in(str(uia.prop(el, 30159) or ""))))

    uia.inspect(win, table=True, documents=True, visit=visit, chrome_only=True)
    return items


def select_site(win, tab, guard):
    """Bring a tab of `site_tabs` to the front. Its place and its website have to be the same still, its title may have changed."""
    title, rect, _, host = tab

    def choose(e, el):
        if e["layer"] is not None or e["role"] != "AXTab" or e["rect"] != rect or not e["enabled"]:
            return False
        if host_in(str(uia.prop(el, 30159) or "")) != host or not host and e["title"] != title:
            return False
        pattern = uia.interface(el, 16, (uia.I,), 10010)
        if not pattern:
            return False
        try:
            guard()
            uia.call(pattern, 3)
            return True
        finally:
            uia.release(pattern)

    return bool(uia.inspect(win, table=True, documents=True, chrome_only=True, visit=choose)[2])


def target_matches(name, win, selected):
    if not name:
        return True
    site = launcher.resolve_url(name)
    if site and win.exe == "msedge.exe":
        actual = urlsplit(media.address(win) or "")
        expected = urlsplit(site[0])
        domain = (expected.hostname or "").removeprefix("www.")
        current = (actual.hostname or "").removeprefix("www.")
        if actual.scheme != "https" or not (current == domain or current.endswith("." + domain)):
            return False
        if expected.path.strip("/") and not actual.path.startswith(expected.path):
            return False
        if current != domain and current in {urlsplit(url).hostname for url, _ in launcher.SITES.values()}:
            return False
        return True
    return bool(re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", selected[0], re.I))


def select_named(win, name, guard):
    # Only a unique native tab can be selected. Re-check its URL after activation.
    if win.exe != "msedge.exe" or not launcher.resolve_url(name):
        return False
    options = [
        item for item in tabs(win) if not item[2] and re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", item[0], re.I)
    ]
    if len(options) != 1:
        return False
    label, rect, _ = options[0]

    def choose(e, el):
        if (
            e["layer"] is not None
            or e["role"] != "AXTab"
            or e["rect"] != rect
            or not e["enabled"]
            or re.split(" - Memory usage", e["title"], flags=re.I)[0] != label
        ):
            return False
        pattern = uia.interface(el, 16, (uia.I,), 10010)
        if not pattern:
            return False
        try:
            guard()
            uia.call(pattern, 3)
            return True
        finally:
            uia.release(pattern)

    return uia.inspect(win, table=True, documents=True, chrome_only=True, visit=choose)[2]


def close_active(win, name, guard, chord, allow_select=False):
    before = tabs(win)
    chosen = [item for item in before if item[2]]
    if len(chosen) != 1 or len(before) < 2:
        return False, "I couldn't verify a single active tab and another tab to keep open."
    if allow_select and not target_matches(name, win, chosen[0]) and select_named(win, name, guard):
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline:
            guard()
            before = tabs(win)
            chosen = [item for item in before if item[2]]
            if len(chosen) == 1 and len(before) > 1 and target_matches(name, win, chosen[0]):
                break
            time.sleep(0.06)
        else:
            return False, "The requested tab could not be verified. Nothing closed."
    if not target_matches(name, win, chosen[0]):
        return False, "The active tab doesn't match the requested tab. Nothing closed."
    if tabs(win) != before or not target_matches(name, win, chosen[0]):
        return False, "The tab changed. Nothing closed."
    guard()
    chord(0x11, ord("W"))
    end = time.monotonic() + 1.8
    while time.monotonic() < end:
        time.sleep(0.08)
        guard()
        after = tabs(win)
        if len(after) == len(before) - 1 and sum(a[0] == chosen[0][0] for a in after) < sum(
            a[0] == chosen[0][0] for a in before
        ):
            return True, "Closed the active tab."
    return False, "I couldn't verify the tab closed. I didn't repeat the shortcut."


def document(win, guard=None, direction=None):
    """Read the root document's ScrollPattern. Never scroll the tab or address bar."""
    result = {}

    def visit(e, el):
        if e["role"] != "AXTextArea" or e["layer"] != "document":
            return False
        result.update(rect=e["rect"], position=uia.prop(el, 30055))
        if direction and uia.prop(el, 30034) is True and uia.prop(el, 30058) is True:
            pattern = uia.interface(el, 16, (uia.I,), 10004)
            if pattern:
                try:
                    guard()
                    # IUIAutomationScrollPattern.Scroll: horizontal NoAmount, vertical one page.
                    uia.call(pattern, 3, (uia.I, uia.I), 2, 3 if direction == "down" else 0)
                    result["sent"] = True
                finally:
                    uia.release(pattern)
        return True

    uia.inspect(win, table=True, documents=True, visit=visit)
    return result


def scroll(win, direction, guard):
    guard()
    info = document(win, guard, direction)
    pos = info.get("position")
    if not info.get("sent"):
        if not info or uia.focus_info(win) in ("protected", None, "AXTextField", "AXComboBox"):
            return False, "No scrollable page was available."
        guard()
        wu.key_tap(0x22 if direction == "down" else 0x21)
    end = time.monotonic() + 1.1
    while time.monotonic() < end:
        time.sleep(0.08)
        guard()
        after = document(win)
        now = after.get("position")
        if (
            after.get("rect") == info["rect"]
            and isinstance(pos, float)
            and isinstance(now, float)
            and min(pos, now) >= 0
        ):
            if (now - pos) * (1 if direction == "down" else -1) > 0:
                return True, f"Scrolled {direction}."
            if now == (100 if direction == "down" else 0):
                return True, "Already at the " + ("bottom." if direction == "down" else "top.")
    return False, "I couldn't verify movement. I didn't scroll again."


def execute(router, commands):
    if not router.drive:
        return router.fail("Browser actions need Drive.")
    requested = {cmd[2] for cmd in commands if cmd[2]}
    if len(requested) > 1:
        return router.fail("Choose one browser window.")
    allowed = requested or set(BROWSERS.values())
    fg = wu.foreground()
    previous = wu.info(router.focus_hwnd) if getattr(router, "focus_hwnd", 0) else None
    win = next((w for w in (fg, previous) if w and w.exe in allowed and not wu.protected_reason(w)), None)
    if not win:
        candidates = [w for w in wu.top_windows() if w.exe in allowed and not wu.protected_reason(w)]
        if len(candidates) == 1 and (requested or commands[0][0] in ("close", "named") and commands[0][1]):
            win = candidates[0]
    if win and not any(w.hwnd == win.hwnd for w in wu.windows_of(win.exe)):
        win = None
    if not win:
        return router.fail("I couldn't identify the browser window safely.")
    router._check()
    if not wu.focus(win.hwnd, timeout=0.8):
        return router.fail("The browser didn't come forward.")

    def guard():
        router._check()
        if any(wu.user32.GetAsyncKeyState(vk) & 0x8000 for vk in (0x10, 0x11, 0x12, 0x5B, 0x5C)):
            raise OSError("Modifier held")
        router._guard_fg(win.hwnd)

    summaries = []
    for op, arg, _ in commands:
        guard()
        start = time.monotonic()
        if op in ("close", "named"):
            ok, message = close_active(win, arg, guard, router._chord, op == "named")
        elif op == "scroll":
            ok, message = scroll(win, arg, guard)
        else:
            wu.user32.ShowWindow(win.hwnd, {"maximize": 3, "minimize": 6, "restore": 9}[op])
            zoom = bool(wu.user32.IsZoomed(win.hwnd))
            mini = bool(wu.user32.IsIconic(win.hwnd))
            ok = {"maximize": zoom, "minimize": mini, "restore": not zoom and not mini}[op]
            message = "Window " + op + "d." if ok else "Window state not verified."
        router.emit(
            "action",
            line=op + " " + arg,
            status="ok" if ok else "unverified",
            ms=round((time.monotonic() - start) * 1000),
        )
        summaries.append(message)
        if not ok:
            return dict(status="unverified", summary=" ".join(summaries))
    return dict(status="done", summary=" ".join(summaries))
