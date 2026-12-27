"""Windows UI Automation client. No generated interop library or global desktop tree."""

import ctypes as c
from ctypes import wintypes as w
import re
import time
import uuid
from contextlib import contextmanager
from .a11y import VARIANT, _vt
from . import winutil as wu

P = c.c_void_p
I = c.c_int
ole = c.windll.ole32
aut = c.windll.oleaut32
ROLES = {
    50000: "AXButton",
    50002: "AXCheckBox",
    50003: "AXComboBox",
    50004: "AXTextField",
    50005: "AXLink",
    50007: "AXRow",
    50011: "AXMenuItem",
    50013: "AXRadioButton",
    50015: "AXSlider",
    50016: "AXIncrementor",
    50019: "AXTab",
    50020: "AXStaticText",
    50024: "AXRow",
    50029: "AXCell",
    50030: "AXTextArea",
    50031: "AXMenuButton",
}
FIELDS = {"AXTextArea", "AXTextField", "AXComboBox"}


def call(ptr, index, argtypes=(), *args):
    if not ptr:
        raise OSError("Missing UI Automation interface")
    fn = c.WINFUNCTYPE(c.c_long, P, *argtypes)(_vt(ptr, index))
    hr = fn(ptr, *args)
    if hr < 0:
        raise OSError("UI Automation failed %08x" % (hr & 0xFFFFFFFF))
    return hr


def release(ptr):
    if ptr:
        c.WINFUNCTYPE(c.c_ulong, P)(_vt(ptr, 2))(ptr)


def interface(ptr, index, argtypes=(), *args):
    out = P()
    call(ptr, index, (*argtypes, P), *args, c.byref(out))
    return out.value


def runtime_id(el):
    # IUIAutomationElement.GetRuntimeId returns a caller-owned SAFEARRAY of INT.
    array = P(interface(el, 4))
    if not array:
        return None
    try:
        hi, lo = I(), I()
        if aut.SafeArrayGetLBound(array, 1, c.byref(lo)) or aut.SafeArrayGetUBound(array, 1, c.byref(hi)):
            return None
        n = hi.value - lo.value + 1
        raw = P()
        if not 1 <= n <= 128 or aut.SafeArrayAccessData(array, c.byref(raw)):
            return None
        try:
            return tuple((I * n).from_address(raw.value))
        finally:
            aut.SafeArrayUnaccessData(array)
    finally:
        aut.SafeArrayDestroy(array)


def prop(el, number, cached=False):
    val = VARIANT()
    call(el, 12 if cached else 10, (I, P), number, c.byref(val))
    try:
        if val.vt == 5:
            return c.c_double.from_address(c.addressof(val) + VARIANT.val.offset).value
        if val.vt == 3:
            return val.val & 0xFFFFFFFF
        if val.vt == 11:
            return bool(val.val & 0xFFFF)
        if val.vt == 8 and val.val:
            return c.wstring_at(val.val, min(20000 if number == 30045 else 200, aut.SysStringLen(P(val.val))))
        if val.vt == 0x2005 and number == 30001:
            array = P(val.val)
            raw = P()
            hi, lo = I(), I()
            if aut.SafeArrayGetLBound(array, 1, c.byref(lo)) or aut.SafeArrayGetUBound(array, 1, c.byref(hi)):
                return None
            n = hi.value - lo.value + 1
            if n != 4 or aut.SafeArrayAccessData(array, c.byref(raw)):
                return None
            try:
                return tuple(round(n) for n in (c.c_double * 4).from_address(raw.value))
            finally:
                aut.SafeArrayUnaccessData(array)
    finally:
        aut.VariantClear(c.byref(val))


ANSWER = 2500  # milliseconds that an app has for one answer


@contextmanager
def session(hwnd):
    result = ole.CoInitializeEx(None, 0)
    engine = P()
    root = walker = None
    try:
        # CUIAutomation8 as IUIAutomation2, whose time limits can be set. An app that does not answer blocks a call for 20 s otherwise.
        cls = uuid.UUID("e22ad333-b25f-460c-83d0-0581107395c9").bytes_le
        iid = uuid.UUID("34723aff-0c9d-49d0-9896-7ab52df8cd8a").bytes_le
        if ole.CoCreateInstance(cls, None, 1, iid, c.byref(engine)):
            raise OSError("UI Automation unavailable")
        # AutoSetFocus off: to get the focus Windows presses an invisible key itself, and Freefall would take that for the user's hand.
        call(engine, 59, (I,), 0)
        call(engine, 61, (c.c_uint32,), 1000)  # ConnectionTimeout
        call(engine, 63, (c.c_uint32,), ANSWER)  # TransactionTimeout
        root = interface(engine, 6, (P,), hwnd)
        walker = interface(engine, 14)
        if not root or not walker:
            raise OSError("Window unavailable")
        yield root, walker, engine
    finally:
        release(walker)
        release(root)
        release(engine)
        if result in (0, 1):
            ole.CoUninitialize()


def inspect(win, *, table=False, timeout=1.25, visit=None, documents=False, chrome_only=False, detailed=False):
    """Bounded control-view walk. Skip entire password subtrees before reading names."""
    deadline = time.monotonic() + timeout
    protected, entries = [], []
    count = 0
    with session(win.hwnd) as (root, walker, engine):

        def walk(el, depth, ancestor="", layer=None, row=None, path=(), container=None):
            nonlocal count
            count += 1
            if count > 1600 or depth > 45 or time.monotonic() > deadline:
                raise TimeoutError("Accessibility scan incomplete")
            if prop(el, 30002) != win.pid:
                if not depth:
                    raise OSError("Window identity changed")
                return
            if prop(el, 30022):
                return
            secure = prop(el, 30019)
            if secure is not False:
                rect = prop(el, 30001)
                if not rect or min(rect[2:]) <= 0:
                    raise OSError("Unknown secure field bounds")
                protected.append(rect)
                return
            if table:
                kind = prop(el, 30003)
                if chrome_only and kind == 50030:
                    return False
                if (documents or detailed) and kind == 50030 and layer is None:
                    layer = "document"
                if kind in (50009, 50010):
                    layer = "menu"
                elif depth and kind == 50032:
                    layer = "dialog"
                role = ROLES.get(kind)
                if detailed and kind in (50008, 50021, 50023, 50025, 50028, 50033, 50026):
                    role = "AXGroup"
                name = prop(el, 30005) or ""
                rect = prop(el, 30001) if role else None
                if rect and min(rect[2:]) > 0:
                    entry = dict(
                        role=role,
                        title=name,
                        rect=rect,
                        enabled=prop(el, 30010) is True,
                        id=prop(el, 30011) or "",
                        help=prop(el, 30013) or "",
                        ancestor=ancestor if not name else "",
                        layer=layer,
                    )
                    if detailed:
                        runtime = runtime_id(el)
                        caps = tuple(
                            key
                            for key, number in (
                                ("invoke", 30031),
                                ("select", 30036),
                                ("expand", 30028),
                                ("toggle", 30041),
                                ("scroll", 30034),
                                ("value", 30043),
                                ("items", 30108),
                            )
                            if prop(el, number) is True
                        )
                        entry.update(
                            runtime=runtime,
                            parent=ancestor,
                            path=path,
                            container=container,
                            kind=kind,
                            caps=caps,
                            focused=prop(el, 30008) is True,
                            selected=prop(el, 30079) if "select" in caps else None,
                            expanded=prop(el, 30070) if "expand" in caps else None,
                            toggle=prop(el, 30086) if "toggle" in caps else None,
                            scroll=prop(el, 30055) if "scroll" in caps else None,
                        )
                        if "scroll" in caps:
                            container = runtime
                        if name and role not in FIELDS:
                            path = (*path[-4:], (kind, name[:80], runtime))
                        m = re.fullmatch(r"(?:address|location|path)(?: bar)?\s*:\s*(.+)", name, re.I)
                        if m and kind in (50021, 50004, 50003, 50033) and layer is None:
                            entry["location"] = m[1]
                        elif (
                            kind == 50004
                            and layer is None
                            and re.fullmatch(r"(?:address(?: and search)? bar|address|location|path)", name, re.I)
                        ):
                            entry["location"] = prop(el, 30045) or ""
                    if documents and layer == "dialog":
                        if role == "AXRow":
                            row = (name, entry["id"])
                        entry["parent_row"] = row
                    if visit and visit(entry, el):
                        return True
                    entries.append(entry)
                ancestor = (name if not detailed or role not in FIELDS else "") or ancestor
            child = interface(walker, 4, (P,), el)
            while child:
                old = child
                try:
                    if walk(child, depth + 1, ancestor, layer, row, path, container):
                        return True
                    child = interface(walker, 6, (P,), old)
                finally:
                    release(old)
            return False

        found = walk(root, 0)
    return protected, entries, found


STATES = dict(
    value=30045, togglable=30041, toggle=30086, focused=30008, expanded=30070, readonly=30046, help=30013, id=30011
)


def on_screen(win, limit=6000, states=False):
    """Name, type and place of every control on screen, read in one call from the app.

    The app filters out scrolled-away controls itself. A password field is returned without its name.
    With `states` also what a control holds and whether it is on, open or has the cursor. Then password
    fields are left out by the app itself, so nothing in them is ever read."""
    wanted = (30005, 30001, 30003, 30010, 30019, 30079, 30002, *(STATES.values() if states else ()))
    rows = []
    with session(win.hwnd) as (root, _, engine):
        if not _mine(root, win):
            raise OSError("Accessibility identity changed")
        cache = interface(engine, 20)
        query = found = seen = public = None
        try:
            for number in wanted:
                call(cache, 3, (I,), number)
            query = interface(engine, 23, (I, VARIANT), 30022, VARIANT(vt=11, val=0))
            if states:
                seen, public = query, interface(engine, 23, (I, VARIANT), 30019, VARIANT(vt=11, val=0))
                query = None
                query = interface(engine, 25, (P, P), seen, public)
            found = interface(root, 8, (I, P, P), 4, query, cache)
            count = I()
            call(found, 3, (P,), c.byref(count))
            for n in range(min(count.value, limit)):
                el = interface(found, 4, (I,), n)
                try:
                    rect = prop(el, 30001, True)
                    if not rect or min(rect[2:]) <= 0:
                        continue
                    protected = prop(el, 30019, True) is not False
                    row = dict(
                        title="" if protected else prop(el, 30005, True) or "",
                        kind=prop(el, 30003, True),
                        rect=rect,
                        enabled=prop(el, 30010, True) is True and not protected,
                        selected=prop(el, 30079, True) is True,
                    )
                    if states:
                        row.update(
                            (name, None if protected else prop(el, number, True)) for name, number in STATES.items()
                        )
                    rows.append(row)
                finally:
                    release(el)
        finally:
            for ptr in (found, query, seen, public, cache):
                release(ptr)
    return rows


def links(win, limit=4000):
    """[(name, address)] of every link of the page in a browser, in reading order, also of those that are scrolled away."""
    out = []
    with session(win.hwnd) as (root, _, engine):
        if not _mine(root, win):
            raise OSError("Accessibility identity changed")
        cache = interface(engine, 20)
        query = found = None
        try:
            for number in (30005, 30045):
                call(cache, 3, (I,), number)
            query = interface(engine, 23, (I, VARIANT), 30003, VARIANT(vt=3, val=50005))
            found = interface(root, 8, (I, P, P), 4, query, cache)
            count = I()
            call(found, 3, (P,), c.byref(count))
            for n in range(min(count.value, limit)):
                el = interface(found, 4, (I,), n)
                try:
                    name, address = prop(el, 30005, True) or "", prop(el, 30045, True) or ""
                    if name.strip() and str(address).startswith("https://"):
                        out.append((" ".join(name.split()), str(address)))
                finally:
                    release(el)
        finally:
            for ptr in (found, query, cache):
                release(ptr)
    return out


def names(win, kind, limit=4000):
    """The names of all controls of this kind, also of those that are scrolled away: a long list shows only a few of its choices."""
    out = []
    with session(win.hwnd) as (root, _, engine):
        if not _mine(root, win):
            raise OSError("Accessibility identity changed")
        cache = interface(engine, 20)
        query = found = None
        try:
            call(cache, 3, (I,), 30005)
            query = interface(engine, 23, (I, VARIANT), 30003, VARIANT(vt=3, val=kind))
            found = interface(root, 8, (I, P, P), 4, query, cache)
            count = I()
            call(found, 3, (P,), c.byref(count))
            for n in range(min(count.value, limit)):
                el = interface(found, 4, (I,), n)
                try:
                    if name := " ".join(str(prop(el, 30005, True) or "").split()):
                        out.append(name)
                finally:
                    release(el)
        finally:
            for ptr in (found, query, cache):
                release(ptr)
    return out


def _itself(win, kind, title, rect, act):
    """Do something with a control itself, not with a place on the screen: the one of this kind and name that is nearest to `rect`. `act(element)` -> whether it could."""
    with session(win.hwnd) as (root, _, engine):
        if not _mine(root, win):
            raise OSError("Accessibility identity changed")
        cache = interface(engine, 20)
        query = found = best = None
        try:
            for number in (30005, 30001, 30010):
                call(cache, 3, (I,), number)
            query = interface(engine, 23, (I, VARIANT), 30003, VARIANT(vt=3, val=kind))
            found = interface(root, 8, (I, P, P), 4, query, cache)
            count, near = I(), None
            call(found, 3, (P,), c.byref(count))
            for n in range(min(count.value, 4000)):
                el = interface(found, 4, (I,), n)
                place = (
                    prop(el, 30001, True)
                    if " ".join(str(prop(el, 30005, True) or "").split()) == title and prop(el, 30010, True) is True
                    else None
                )
                far = max(abs(p - q) for p, q in zip(place[:2], rect[:2])) if place else None
                if far is None or near is not None and far >= near:
                    release(el)
                else:
                    release(best)
                    best, near = el, far
            return bool(best) and act(best)
        finally:
            for ptr in (best, found, query, cache):
                release(ptr)


def _pattern(el, number, slot=3):
    """Use what the app offers for a control: 10000 press it, 10010 choose it, 10017 scroll it into view."""
    pattern = interface(el, 16, (I,), number)
    if not pattern:
        return False
    try:
        call(pattern, slot)
        return True
    finally:
        release(pattern)


def press(win, kind, title, rect):
    """Press a control itself, as the Enter key does on it, whatever lies over it and wherever it has moved to. False when it is not there or cannot do that."""
    return _itself(win, kind, title, rect, lambda el: _pattern(el, 10000))


def follow(win, title, rect):
    """Follow a link of a page itself."""
    return press(win, 50005, title, rect)


def into_view(win, kind, title, rect):
    """Scroll until this control can be seen, also inside of a small list."""
    return _itself(win, kind, title, rect, lambda el: _pattern(el, 10017))


def at(win, x, y):
    """What a click at this place would reach: dict(title, kind, rect), or None. A banner of the page can lie over a control."""
    with session(win.hwnd) as (_, _, engine):
        el = P(interface(engine, 7, (w.POINT,), w.POINT(int(x), int(y))))
        try:
            if not el or not within(el, win) or prop(el, 30019) is not False:
                return None
            return dict(title=prop(el, 30005) or "", kind=prop(el, 30003), rect=prop(el, 30001) or (0, 0, 0, 0))
        finally:
            release(el)


def _document(el, limit):
    """Text of one element through its text pattern, or None when it has none."""
    unknown = P(interface(el, 16, (I,), 10014))
    if not unknown:
        return None
    pattern = whole = None
    try:
        pattern = interface(unknown, 0, (P,), uuid.UUID("32eba289-3583-42c9-9c59-3b6d9a1e9b6a").bytes_le)
        whole = interface(pattern, 7)
        raw = P(interface(whole, 12, (I,), limit))
        if not raw:
            return ""
        try:
            return (
                c.wstring_at(raw.value, aut.SysStringLen(raw))
                .replace("\ufffc", " ")
                .replace("\r\n", "\n")
                .replace("\r", "\n")
            )
        finally:
            aut.SysFreeString(raw)
    finally:
        for ptr in (whole, pattern, unknown):
            release(ptr)


def _pane(el):
    """Whether this is the part of a terminal in which commands are typed: Windows Terminal, or the old console. It takes the keyboard, and it is no field."""
    return prop(el, 30012) == "TermControl" or prop(el, 30011) == "Text Area" and prop(el, 30003) == 50030


def _seen(el, limit=20000):
    """The text of a control as far as it can be seen right now, without what has scrolled away."""
    pattern, ranges, out = _text_pattern(el), None, []
    try:
        if not pattern:
            return ""
        ranges, count = interface(pattern, 6), I()
        call(ranges, 3, (P,), c.byref(count))
        for n in range(min(count.value, 200)):
            part = interface(ranges, 4, (I,), n)
            try:
                raw = P(interface(part, 12, (I,), limit))
                if raw:
                    try:
                        out.append(c.wstring_at(raw.value, aut.SysStringLen(raw)))
                    finally:
                        aut.SysFreeString(raw)
            finally:
                release(part)
        return "\n".join(out).replace("\r\n", "\n").replace("\r", "\n")
    finally:
        for ptr in (ranges, pattern):
            release(ptr)


def console(win):
    """(its place, the text that stands there now) of a terminal. With several side by side the one with the keyboard, else the largest. None when this is no terminal."""
    panes = []
    with session(win.hwnd) as (root, _, engine):
        if not _mine(root, win):
            raise OSError("Accessibility identity changed")
        for kind in (50020, 50030):
            query, matches, count = interface(engine, 23, (I, VARIANT), 30003, VARIANT(vt=3, val=kind)), None, I()
            try:
                matches = interface(root, 6, (I, P), 4, query)
                call(matches, 3, (P,), c.byref(count))
                for n in range(min(count.value, 300)):
                    el = interface(matches, 4, (I,), n)
                    try:
                        if (
                            _pane(el)
                            and (rect := prop(el, 30001))
                            and min(rect[2:]) > 0
                            and prop(el, 30022) is not True
                        ):
                            panes.append((prop(el, 30008) is True, rect[2] * rect[3], rect, _seen(el)))
                    finally:
                        release(el)
            finally:
                release(matches)
                release(query)
            if panes:
                return max(panes, key=lambda one: one[:2])[2:]
    return None


def _mine(el, win):
    """This belongs to the program of the window. The old console is drawn by another program than the one that runs in it."""
    pid = prop(el, 30002)
    return (
        pid == win.pid
        or wu._class(win.hwnd) == "ConsoleWindowClass"
        and wu.exe_of(pid) in ("conhost.exe", "openconsole.exe")
    )


def within(el, win):
    """The control belongs to this window's app. Many apps show a web page of a second process inside their window."""
    pid = prop(el, 30002)
    return _mine(el, win) or (wu.exe_of(pid) == "msedgewebview2.exe" and wu.user32.GetForegroundWindow() == win.hwnd)


def focused_text(win, limit=20000):
    """(role, text) of the field with the cursor. None without one, for a password, or in another app."""
    with session(win.hwnd) as (_, _, engine):
        field = P(interface(engine, 8))
        try:
            if not field or not within(field, win) or prop(field, 30019) is not False:
                return None
            role = ROLES.get(prop(field, 30003), "other")
            if role not in FIELDS or prop(field, 30010) is not True:
                return None
            content = _document(field, limit)
            return role, prop(field, 30045) or "" if content is None else content
        finally:
            release(field)


def focus_name(win):
    """What the keyboard goes to: ("field", "cell", "line" of a terminal, "button" or "secret", its name). ("", "") when it is nothing in particular."""
    with session(win.hwnd) as (_, _, engine):
        el = P(interface(engine, 8))
        try:
            if not el or not within(el, win):
                return "", ""
            if prop(el, 30019) is not False:
                return "secret", ""
            if _pane(el):
                return "line", "the command line"
            kind, name = prop(el, 30003), " ".join((prop(el, 30005) or "").split())
            if kind in (50032, 50033) or (
                kind == 50030 and (wu._class(win.hwnd) == "Chrome_WidgetWin_1" or prop(el, 30002) != win.pid)
            ):
                return "", ""  # a window or a whole web page
            if ROLES.get(kind) in FIELDS:
                # A field without a name says by its hint, or its name in the code, what belongs into it.
                return "field", name or " ".join(
                    (prop(el, 30013) or re.sub(r"(?<=[a-z])(?=[A-Z])|[_.-]+", " ", prop(el, 30011) or "")).split()
                )[:80]
            return "cell" if kind == 50029 and prop(el, 30043) is True else "button", name
        finally:
            release(el)


def _text_pattern(el):
    unknown = P(interface(el, 16, (I,), 10014))
    if not unknown:
        return None
    try:
        return interface(unknown, 0, (P,), uuid.UUID("32eba289-3583-42c9-9c59-3b6d9a1e9b6a").bytes_le)
    finally:
        release(unknown)


def _find(el, words, act):
    """Look for words in the text of one control, then act(range). False when they are not there."""
    pattern = _text_pattern(el)
    whole = found = None
    try:
        if not pattern:
            return False
        whole = interface(pattern, 7)
        aut.SysAllocString.restype = P
        raw = P(aut.SysAllocString(c.c_wchar_p(words)))
        try:
            found = interface(whole, 8, (P, I, I), raw, 0, 1)
        finally:
            aut.SysFreeString(raw)
        if not found:
            return False
        act(found)
        return True
    finally:
        for ptr in (found, whole, pattern):
            release(ptr)


def mark(win, words):
    """Select these words in the text with the cursor, as a person does with the mouse."""
    with session(win.hwnd) as (_, _, engine):
        el = P(interface(engine, 8))
        try:
            if not el or not within(el, win) or prop(el, 30019) is not False:
                return False

            def select(found):
                call(found, 16)
                call(found, 19, (I,), 0)  # and bring them into view

            return any(
                _find(el, part, select)
                for part in dict.fromkeys((words, words.strip(), words.strip(" .,!?\"'")))
                if part
            )
        finally:
            release(el)


def reveal(win, words, limit=4000):
    """Scroll to the control or the text that says these words, also when it is far down the page. Its name, or ""."""
    want = " ".join(re.sub(r"[\W_]+", " ", words.casefold()).split())
    if not want:
        return ""
    with session(win.hwnd) as (root, _, engine):
        cache = interface(engine, 20)
        query = found = None
        try:
            for number in (30005, 30003, 30001, 30022, 30035):
                call(cache, 3, (I,), number)
            query = interface(engine, 23, (I, VARIANT), 30019, VARIANT(vt=11, val=0))
            found = interface(root, 8, (I, P, P), 4, query, cache)
            count, best = I(), None
            call(found, 3, (P,), c.byref(count))
            for n in range(min(count.value, limit)):
                el = interface(found, 4, (I,), n)
                try:
                    title = prop(el, 30005, True) or ""
                    have = " ".join(re.sub(r"[\W_]+", " ", title.casefold()).split())
                    if not have or prop(el, 30003, True) in (50032, 50033, 50030) or prop(el, 30035, True) is not True:
                        continue
                    share = len(set(want.split()) & set(have.split())) / len(set(want.split()))
                    fit = (
                        4
                        if have == want
                        else 3
                        if have.startswith(want)
                        else 2
                        if want in have
                        else share
                        if share >= 0.75
                        else 0
                    )
                    if fit and (best is None or (fit, -len(have)) > best[0]):
                        best = (fit, -len(have)), n, title
                finally:
                    release(el)
            if best:
                el = interface(found, 4, (I,), best[1])
                pattern = None
                try:
                    pattern = interface(el, 16, (I,), 10017)
                    if pattern:
                        call(pattern, 3)
                        return best[2]
                finally:
                    release(pattern)
                    release(el)
            # A plain text has no parts with names. Look into the text itself.
            for kind in (50030, 50004):
                ask = interface(engine, 23, (I, VARIANT), 30003, VARIANT(vt=3, val=kind))
                el = None
                try:
                    el = P(interface(root, 5, (I, P), 4, ask))
                    if el and prop(el, 30019) is False and _find(el, words, lambda part: call(part, 19, (I,), 1)):
                        return words
                finally:
                    release(el)
                    release(ask)
            return ""
        finally:
            for ptr in (found, query, cache):
                release(ptr)


def text(win, limit=20000):
    """The page or document in a window as plain text, from the app itself. Of a terminal what can be seen of it. "" when it offers none."""
    return _page(win, limit) or (console(win) or ("", ""))[1]


def _page(win, limit):
    """Some apps put one document into another of the same size, and only the inner one has the text."""
    with session(win.hwnd) as (root, _, engine):
        if not _mine(root, win):
            raise OSError("Accessibility identity changed")
        query = interface(engine, 23, (I, VARIANT), 30003, VARIANT(vt=3, val=50030))  # documents
        found, shown = None, []
        try:
            found = interface(root, 6, (I, P), 4, query)
            count = I()
            call(found, 3, (P,), c.byref(count))
            for n in range(min(count.value, 60)):
                el = interface(found, 4, (I,), n)
                rect = prop(el, 30001)
                area = rect[2] * rect[3] if rect and prop(el, 30022) is False and prop(el, 30019) is False else 0
                if area > 0:
                    shown.append((area, n, el))
                else:
                    release(el)
            for _, _, el in sorted(shown, key=lambda one: (-one[0], one[1])):
                if (words := _document(el, limit) or "").strip():
                    return words
            return ""
        finally:
            for ptr in (*(one[2] for one in shown), found, query):
                release(ptr)


def masks(win):
    """Have UIA filter for password controls without retrieving document text."""
    result = []
    with session(win.hwnd) as (root, _, engine):
        if not _mine(root, win):
            raise OSError("Accessibility identity changed")
        query = interface(engine, 23, (I, VARIANT), 30019, VARIANT(vt=11, val=-1))
        matches = None
        try:
            matches = interface(root, 6, (I, P), 7, query)
            count = I()
            call(matches, 3, (P,), c.byref(count))
            if count.value > 128:
                raise OSError("Too many secure fields")
            for n in range(count.value):
                field = interface(matches, 4, (I,), n)
                try:
                    if prop(field, 30022):
                        continue
                    rect = prop(field, 30001)
                    if not rect or min(rect[2:]) <= 0:
                        raise OSError("Secure field bounds unavailable")
                    result.append(rect)
                finally:
                    release(field)
        finally:
            release(matches)
            release(query)
    return result


def sealed(win):
    """The password fields of a window: their name and place, whether the cursor is in one, and whether something is in it (None: this app does
    not say so). What that is, is never handed on: only its being there is looked at."""
    found = []
    with session(win.hwnd) as (root, _, engine):
        if not _mine(root, win):
            raise OSError("Accessibility identity changed")
        query = interface(engine, 23, (I, VARIANT), 30019, VARIANT(vt=11, val=-1))
        matches = None
        try:
            matches = interface(root, 6, (I, P), 4, query)
            count = I()
            call(matches, 3, (P,), c.byref(count))
            for n in range(min(count.value, 32)):
                el = interface(matches, 4, (I,), n)
                try:
                    rect = prop(el, 30001)
                    if not prop(el, 30022) and rect and min(rect[2:]) > 0:
                        found.append(
                            dict(
                                title=" ".join((prop(el, 30005) or "").split())[:80],
                                kind=50004,
                                rect=rect,
                                enabled=prop(el, 30010) is True,
                                selected=False,
                                focused=prop(el, 30008) is True,
                                value="",
                                sealed=True,
                                filled=True
                                if prop(el, 30045)
                                else False
                                if prop(el, 30024) in ("Chrome", "Gecko")
                                else None,
                            )
                        )
                finally:
                    release(el)
        finally:
            release(matches)
            release(query)
    return found


def close_tabs(win, gone, guard=lambda: None):
    """Close tabs of a browser by the button that each of them has: no menu, no pointer, and none of them comes to the front first. `gone(title)`: whether this one is to go. How many were told to."""
    with session(win.hwnd) as (root, walker, engine):
        if not _mine(root, win):
            raise OSError("Accessibility identity changed")
        query, found, count, buttons = (
            interface(engine, 23, (I, VARIANT), 30003, VARIANT(vt=3, val=50019)),
            None,
            I(),
            [],
        )
        try:
            found = interface(root, 6, (I, P), 4, query)
            call(found, 3, (P,), c.byref(count))
            for n in range(min(count.value, 300)):
                el = interface(found, 4, (I,), n)
                best, place = None, None
                try:
                    if gone(prop(el, 30005) or ""):
                        kid = interface(walker, 4, (P,), el)
                        while kid:
                            rect = prop(kid, 30001) if prop(kid, 30003) == 50000 and prop(kid, 30031) is True else None
                            following = interface(walker, 6, (P,), kid)
                            if rect and (
                                best is None or rect[0] > place
                            ):  # the one at its right end. A tab with sound has another one to mute it
                                release(best)
                                best, place = kid, rect[0]
                            else:
                                release(kid)
                            kid = following
                finally:
                    release(el)
                if best:
                    buttons.append(best)
            pressed = 0
            for one in buttons:
                guard()
                pattern = P(interface(one, 16, (I,), 10000))
                if pattern:
                    try:
                        call(pattern, 3)
                        pressed += 1
                    except OSError:
                        pass  # it is gone already
                    finally:
                        release(pattern)
            return pressed
        finally:
            for ptr in (*buttons, found, query):
                release(ptr)


def into_sealed(win):
    """Put the cursor into the password field of this window, when it shows exactly one. Whether that is so."""
    with session(win.hwnd) as (root, _, engine):
        query, matches, count, there = interface(engine, 23, (I, VARIANT), 30019, VARIANT(vt=11, val=-1)), None, I(), []
        try:
            matches = interface(root, 6, (I, P), 4, query)
            call(matches, 3, (P,), c.byref(count))
            for n in range(min(count.value, 32)):
                el = interface(matches, 4, (I,), n)
                rect = prop(el, 30001)
                if rect and min(rect[2:]) > 0 and not prop(el, 30022) and prop(el, 30010) is not False:
                    there.append(el)
                else:
                    release(el)
            if len(there) != 1:
                return False
            call(there[0], 3)
            return True
        finally:
            for ptr in (*there, matches, query):
                release(ptr)


def focus_info(win):
    """Read only focus type and protection. Never request a value for this check."""
    with session(win.hwnd) as (_, _, engine):
        field = interface(engine, 8)
        try:
            if not field or prop(field, 30002) != win.pid:
                return None
            if prop(field, 30019) is not False:
                return "protected"
            return ROLES.get(prop(field, 30003), "other")
        finally:
            release(field)


def perform(win, expected, verb, text, guard, *, documents=False):
    """Invoke supported controls only after identity, geometry and focus revalidation."""
    outcome = "stale_target"

    def match(e, el):
        nonlocal outcome
        if not same(expected, e):
            return False
        if not e["enabled"] or not guard() or prop(el, 30019) is not False:
            outcome = "refused: protected or changed target"
            return True
        role = e["role"]
        if verb == "reveal":
            if "items" not in e["caps"] or not text or len(text) > 160:
                return True
            # IUIAutomationItemContainerPattern.FindItemByProperty(Name).
            container = interface(el, 16, (I,), 10019)
            if not container:
                return True
            alloc = aut.SysAllocString
            alloc.restype = P
            value = alloc(c.c_wchar_p(text))
            item = other = action = None
            try:
                if not value:
                    return True

                def find(start):
                    return interface(container, 3, (P, I, VARIANT), start, 30005, VARIANT(vt=8, val=value))

                item = find(None)
                if not item:
                    return True
                other = find(item)
                if other or prop(item, 30002) != win.pid or prop(item, 30019) is not False or prop(item, 30005) != text:
                    return True
                for prop_id, pattern_id in ((30109, 10020), (30035, 10017)):
                    if prop(item, prop_id) is True:
                        action = interface(item, 16, (I,), pattern_id)
                        if action and guard() and same(expected, e) and runtime_id(el) == expected["runtime"]:
                            call(action, 3)
                            outcome = "ok"
                        break
            finally:
                release(action)
                release(other)
                release(item)
                aut.SysFreeString(P(value))
                release(container)
        elif verb in ("select", "expand", "collapse", "toggle", "invoke", "scroll_up", "scroll_down"):
            pattern_id, slot = {
                "select": (10010, 3),
                "expand": (10005, 3),
                "collapse": (10005, 4),
                "toggle": (10015, 3),
                "invoke": (10000, 3),
                "scroll_up": (10004, 3),
                "scroll_down": (10004, 3),
            }[verb]
            pattern = interface(el, 16, (I,), pattern_id)
            if not pattern:
                outcome = "unsupported pattern"
                return True
            try:
                if not guard() or prop(el, 30010) is not True or prop(el, 30019) is not False:
                    return True
                if verb.startswith("scroll_"):
                    call(pattern, slot, (I, I), 2, 3 if verb == "scroll_down" else 0)
                else:
                    call(pattern, slot)
                outcome = "ok"
            finally:
                release(pattern)
        elif verb == "el_press":
            if role not in ("AXButton", "AXLink", "AXMenuItem"):
                outcome = "pointer"
                return True
            pattern = interface(el, 16, (I,), 10000)
            if not pattern:
                outcome = "pointer"
                return True
            try:
                if not guard():
                    return True
                call(pattern, 3)
                outcome = "ok"
            finally:
                release(pattern)
        elif role in FIELDS or verb == "el_focus":
            call(el, 3)
            if not guard() or prop(el, 30008) is not True or prop(el, 30019) is not False:
                outcome = "refused: focus changed"
            elif verb == "el_focus":
                outcome = "ok"
            elif role == "AXTextField" and not prop(el, 30045) and prop(el, 30046) is False:
                pattern = interface(el, 16, (I,), 10002)
                if not pattern:
                    outcome = "keyboard"
                else:
                    try:
                        if not guard() or not prop(el, 30008):
                            return True
                        call(pattern, 3, (c.c_wchar_p,), text)
                        outcome = "ok" if prop(el, 30045) == text else "value unverified"
                    finally:
                        release(pattern)
            else:
                outcome = "keyboard"
        else:
            outcome = "refused: not an editable control"
        return True

    if guard():
        inspect(win, table=True, visit=match, documents=documents, detailed="runtime" in expected)
    return outcome


def same(a, b):
    if "runtime" in a and (
        not a["runtime"]
        or any(
            a.get(k) != b.get(k)
            for k in (
                "runtime",
                "kind",
                "path",
                "container",
                "caps",
                "selected",
                "expanded",
                "toggle",
                "scroll",
                "focused",
            )
        )
    ):
        return False
    return all(
        a.get(key) == b.get(key) for key in ("role", "title", "id", "enabled", "ancestor", "layer", "parent_row")
    ) and all(abs(x - y) <= 1 for x, y in zip(a["rect"], b["rect"]))


def numbered(entries, region, width, height):
    l, t, r, b = region
    sx, sy = width / (r - l), height / (b - t)
    rows = []
    for e in entries:
        x, y, w, h = e["rect"]
        if not (l <= x < r and t <= y < b and x + w // 2 < r and y + h // 2 < b):
            continue
        item = {k: v for k, v in e.items() if k in ("role", "title", "enabled", "id", "layer", "ancestor", "help")}
        item.update(x=round((x - l) * sx), y=round((y - t) * sy), w=max(1, round(w * sx)), h=max(1, round(h * sy)))
        group = (0 if e.get("layer") else 3) + (2 if e["role"] == "AXStaticText" else int(not e["enabled"]))
        rows.append(((group, item["y"] // 8, item["x"]), item, e))
    rows.sort(key=lambda row: row[0])
    payload, refs = [], {}
    for n, (_, item, ref) in enumerate(rows[:150], 1):
        payload.append(dict(n=n, **item))
        refs[n] = ref
    return payload, refs, len(rows) > 150
