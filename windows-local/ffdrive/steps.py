"""The hands for steps of a plan: write a note, add to it, type, press a shortcut, set the volume.

Text arrives over standard input, never on a command line. Nothing here asks a model or takes a picture.
"""

from __future__ import annotations

import ctypes
import re
import time
from difflib import SequenceMatcher

from . import winutil as wu
from .router import VK_CONTROL, VK_RETURN, Router, _Stopped, _Unexpected

KEY = 0.006  # seconds per character. Some editors mix the letters up when they come faster
SLOWER = 0.01  # for programs that take one key after the other, each time they paint
QUICK = {"Chrome_WidgetWin_1": 0.0005}  # window classes that keep up with any speed: Edge, Chrome, WhatsApp, Teams
VK = {
    "enter": 0x0D,
    "escape": 0x1B,
    "tab": 0x09,
    "space": 0x20,
    "backspace": 0x08,
    "delete": 0x2E,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
    "home": 0x24,
    "end": 0x23,
    "pageup": 0x21,
    "pagedown": 0x22,
    "insert": 0x2D,
    "menu": 0x5D,
    "plus": 0xBB,
    "minus": 0xBD,
    "comma": 0xBC,
    "period": 0xBE,
    "slash": 0xBF,
    "backslash": 0xDC,
    "semicolon": 0xBA,
    "quote": 0xDE,
    "backtick": 0xC0,
    "bracketleft": 0xDB,
    "bracketright": 0xDD,
    "ctrl": 0x11,
    "shift": 0x10,
    "alt": 0x12,
    "win": 0x5B,
    **{f"f{n}": 0x6F + n for n in range(1, 13)},
    **{f"numpad{n}": 0x60 + n for n in range(10)},
    "numpadmultiply": 0x6A,
    "numpadplus": 0x6B,
    "numpadminus": 0x6D,
    "numpadperiod": 0x6E,
    "numpadslash": 0x6F,
    "numpadenter": 0x0D,
}
FAR = {0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x24, 0x23, 0x21, 0x22, 0x5B, 0x5D, 0xA5}  # keys of the extended block


def plain(text):
    """Text as compared: editors differ in line ends and blanks at line ends."""
    return "\n".join(line.rstrip() for line in re.sub(r"\r\n?|\v|\u2028", "\n", text).split("\n")).strip()


def letters(text, newline):
    """The key events for each character. `newline` lists the keys held and pressed for a line break."""
    for char in text:
        if char == "\n":
            yield [
                _key(code, up) for code, up in [(v, False) for v in newline] + [(v, True) for v in reversed(newline)]
            ]
        else:
            units = char.encode("utf-16-le")
            yield [_key(0, up, units[i] | units[i + 1] << 8) for i in range(0, len(units), 2) for up in (False, True)]


def strokes(text, newline, layout=None, thread=0):
    """The same with the keys of the keyboard, as far as it has the letters. Programs that read the keys themselves, such as Blender, a game or a remote screen,
    get nothing at all of a letter that comes without a key (Windows calls that VK_PACKET)."""
    find = wu.user32.VkKeyScanExW
    find.argtypes, find.restype = (ctypes.c_wchar, ctypes.c_void_p), ctypes.c_short
    if layout is None:
        ask = wu.user32.GetKeyboardLayout
        ask.restype = ctypes.c_void_p
        layout = ask(thread)
    big = wu.user32.GetKeyState(0x14) & 1  # caps lock turns the letters around
    for char in text:
        found = find(char, layout) if char != "\n" and ord(char) < 0x10000 else -1
        code, held = found & 0xFF, found >> 8 & 0xFF
        if found == -1 or held not in (0, 1, 6, 7):
            yield from letters(char, newline)  # it is on no key
            continue
        if big and char.isalpha():
            held ^= 1
        keys = [*([0x10] if held & 1 else []), *([0xA5] if held & 6 else []), code]
        yield [_key(one, False) for one in keys] + [_key(one, True) for one in reversed(keys)]


def insert(win, text):
    """Hand a whole text to a standard Windows editor, at the cursor, as one step that Ctrl+Z takes back.

    False when the field with the cursor is something else: then the text has to be typed."""
    import ctypes as c
    from ctypes import wintypes as w

    class Focus(c.Structure):
        _fields_ = [
            ("size", w.DWORD),
            ("flags", w.DWORD),
            ("active", w.HWND),
            ("focus", w.HWND),
            ("capture", w.HWND),
            ("menu", w.HWND),
            ("moving", w.HWND),
            ("caret", w.HWND),
            ("place", w.RECT),
        ]

    now = Focus(size=c.sizeof(Focus))
    wu.user32.GetGUIThreadInfo(wu.user32.GetWindowThreadProcessId(win.hwnd, None), c.byref(now))
    if not now.focus or "edit" not in wu._class(now.focus).lower() or wu.pid_of(now.focus) != win.pid:
        return False
    if wu.cancelled():
        raise _Stopped()
    buffer, result = c.create_unicode_buffer(text.replace("\n", "\r\n")), c.c_size_t()
    return bool(
        wu.user32.SendMessageTimeoutW(
            now.focus, 0xC2, 1, c.cast(buffer, c.c_void_p).value, wu.SMTO_ABORTIFHUNG, 2000, c.byref(result)
        )
    )


def _key(code, up, unit=None):
    item = wu._INPUT()
    item.type = wu.INPUT_KEYBOARD
    flags = (wu.KEYEVENTF_KEYUP if up else 0) | (
        4 if unit is not None else wu.KEYEVENTF_EXTENDEDKEY if code in FAR else 0
    )
    item.ki = wu._KI(code, unit if unit is not None else wu.user32.MapVirtualKeyW(code, 0) & 0xFF, flags, 0, wu.OUR_TAG)
    return item


class Hands(Router):
    sees = True  # these are the user's own words: a page for signing in is open to them

    def __init__(self, emit, stopped, *, ui_pid=0, focus_hwnd=0, named_apps=()):
        super().__init__(emit, stopped, drive=True)
        self.ui_pid, self.focus_hwnd, self.named_apps = ui_pid, focus_hwnd, named_apps

    def run(self, kind, arg, **more):
        began = time.monotonic()
        try:
            self._check()
            if wu.input_desktop().lower() != "default":
                return self.fail("The desktop is protected.")
            result = getattr(self, "do_" + kind)(arg, **more)
            self._check()
        except _Stopped:
            wu.release_modifiers()
            result = dict(status="stopped", summary="Stopped.")
        except _Unexpected as problem:
            wu.release_modifiers()
            result = self.fail(str(problem)[:1].upper() + str(problem)[1:] + ".")
        result["ms"] = round((time.monotonic() - began) * 1000)
        return result

    keys = False  # there is no field that Windows knows: then the letters come from the keys of the keyboard

    # ---- typing
    def field(self, win):
        """(kind of field, its text) for the place where typing would go, or None."""
        from . import uia

        try:
            return uia.focused_text(win)
        except (OSError, ValueError):
            return None

    def write(self, text, newline=(VK_RETURN,)):
        """Type fast, but look before every letter: never into another window."""
        rest = QUICK.get(wu._class(self.expected), KEY)
        if self.keys:
            rest, thread = max(rest, SLOWER), wu.user32.GetWindowThreadProcessId(self.expected, None)
        for keys in strokes(text, newline, thread=thread) if self.keys else letters(text, newline):
            self._check()
            if wu.user32.GetForegroundWindow() != self.expected or wu.input_desktop().lower() != "default":
                raise _Unexpected("the window in front changed while I was typing, so I stopped")
            wu._send(keys)
            due = time.perf_counter() + rest
            while (left := due - time.perf_counter()) > 0:
                time.sleep(0 if left < 0.002 else 0.001)

    def put(self, win, text, newline=(VK_RETURN,)):
        """A whole text at once where the editor allows it, else letter by letter."""
        self._guard_fg(win.hwnd)
        if not insert(win, text):
            self.write(text, newline)

    def settle(self, win, wanted, timeout=2.5):
        """The field's text once it holds what was typed, or as it is after a moment."""
        end, wanted = time.monotonic() + timeout, plain(wanted)
        while True:
            now = self.field(win)
            text = plain(now[1]) if now else ""
            if wanted in text or time.monotonic() > end:
                return text
            self._check()
            time.sleep(0.08)

    def front(self):
        """The window to work in: the one the user sees, not Freefall's own panel."""
        win = wu.foreground()
        if self.focus_hwnd and (not win or win.pid == self.ui_pid):
            wu.focus(self.focus_hwnd, timeout=1.0)
            win = wu.foreground()
        if not win or win.pid == self.ui_pid:
            raise _Unexpected("no window is in front")
        if win.exe in wu.AI_CHAT_EXES and win.exe not in self.named_apps:
            raise _Unexpected(f"{win.app} is in front. Name it if you want me to use it")
        self._guard_fg(win.hwnd)
        return win

    # ---- Notepad
    def blank(self, hwnd, timeout):
        """True once an empty page of this Notepad has the cursor."""
        end = time.monotonic() + timeout
        while True:
            self._check()
            win = wu.foreground()
            if win and win.hwnd == hwnd:
                now = self.field(win)
                if now and now[0] == "AXTextArea":
                    return not now[1].strip()  # what is written on it stays: no use in waiting
            if time.monotonic() > end:
                return False
            time.sleep(0.06)

    def page(self):
        """An empty Notepad page with the cursor in it. The user's own notes are never typed into."""
        win = wu.foreground()
        if not win or win.exe != "notepad.exe":
            win = wu.last_used(wu.windows_of("notepad.exe"))
        for fresh in (False, True):
            if fresh or not win:
                before = {w.hwnd for w in wu.top_windows()}
                self.step('open "notepad"')
                wu.shell_open("notepad.exe")
                from .launcher import wait_window

                win = wait_window("notepad.exe", timeout=6 if fresh else 10, exclude=before)
                if not win:
                    break
            if not wu.focus(win.hwnd, timeout=2.5):
                raise _Unexpected("Notepad would not come to the front")
            self._guard_fg(win.hwnd)
            if self.blank(win.hwnd, 0.8):
                return wu.info(win.hwnd)
            if self.field(wu.info(win.hwnd)):
                self.step("press ctrl+n (new page)")
                self._chord(VK_CONTROL, ord("N"))
                if self.blank(win.hwnd, 1.5):
                    return wu.info(win.hwnd)
            # A message inside Notepad blocks this window. It is the user's to answer: use a window of our own.
        raise _Unexpected("I could not get an empty Notepad page, so I typed nothing")

    def do_note(self, text, **_):
        text = plain(text)
        win = self.page()
        self.expected = win.hwnd
        self._guard_fg(win.hwnd)
        self.step("write the note")
        self.put(win, text)
        return self.written(win, text, self.settle(win, text), "The note is in Notepad.")

    def written(self, win, text, now, good):
        same = 1.0 if text in now else SequenceMatcher(None, text, now[-len(text) - 200 :], autojunk=False).ratio()
        self.emit("verify", method="Notepad text", p=round(same, 2))
        mark = dict(hwnd=win.hwnd, start=now[:60])
        if same >= 0.97:
            return dict(status="done", summary=good, note=mark)
        if not now:
            return dict(
                status="unverified", summary="I typed the note, but Notepad did not let me read it back.", note=mark
            )
        return dict(
            status="unverified",
            summary="I typed the note, but it does not look right in Notepad. Please check it.",
            note=mark,
        )

    def do_add(self, text, hwnd=0, start="", **_):
        """Continue the note written before. When it is gone, start a new one and say so."""
        win = wu.info(hwnd) if hwnd and wu.user32.IsWindow(hwnd) else None
        found = None
        if win and win.exe == "notepad.exe" and wu.focus(win.hwnd, timeout=2.5):
            self._guard_fg(win.hwnd)
            for turn in range(10):
                now = self.field(wu.info(win.hwnd))
                if now and now[0] == "AXTextArea" and start and plain(now[1]).startswith(start):
                    found = plain(now[1])
                    break
                self.step("press ctrl+tab (next page)")
                self._chord(VK_CONTROL, 0x09)
                time.sleep(0.2)
        if found is None:
            result = self.do_note(text)
            if result["status"] == "done":
                result["summary"] = "The earlier note is closed, so I started a new one."
            return result
        text = plain(text)
        last = found.split("\n")[-1]
        if bullet := re.match(r"\s*(?:[•\-*] |\d+[.)] )", last):
            text = "\n".join(
                line if re.match(r"\s*(?:[•\-*] |\d+[.)] )", line) else self.next_mark(bullet[0], n) + line
                for n, line in enumerate(text.split("\n"), 1)
            )
        self._guard_fg(win.hwnd)
        self._chord(VK_CONTROL, 0x23)  # Ctrl+End
        self.step("write into the note")
        end = self.field(win)[1]
        self.put(win, ("" if re.search(r"[\r\n]\s*$", end) else "\n") + text)
        return self.written(win, text, self.settle(win, text), "Added to the note.")

    @staticmethod
    def next_mark(mark, n):
        number = re.match(r"(\s*)(\d+)([.)] )", mark)
        return f"{number[1]}{int(number[2]) + n}{number[3]}" if number else mark

    # ---- anywhere
    def do_type(self, text, **_):
        from .uia import FIELDS

        win = self.front()
        before = self.field(win)
        if (
            before is not None
            and win.exe in ("msedge.exe", "chrome.exe")
            and not re.match(r"(?:new tab|about:blank|untitled)", win.title, re.I)
        ):
            from .media import address

            if address(win, focused=True) is not None:
                before = None  # the address bar, not a place on the page
        if before is None or before[0] not in FIELDS:
            # A person would click into the message box first.
            from . import names

            place = names.click(
                "the text box",
                self.emit,
                self.stopped,
                ui_pid=self.ui_pid,
                wait=0.6,
                flight=getattr(self, "flight", None),
                named_apps=self.named_apps,
                pick=names.writing_place,
            )
            self._check()
            if not place or place["status"] != "done":
                result = self.fail("The cursor is not in a text field.")
                result["reason"] = "no_field"
                return result
            win, end = self.front(), time.monotonic() + 1
            while not ((now := self.field(win)) and now[0] in FIELDS) and time.monotonic() < end:
                time.sleep(0.05)
        self.step("type the text")
        # Shift+Enter: in a chat a plain Enter would send the message.
        self.put(win, text, (0x10, VK_RETURN))
        now = self.settle(win, text, 1.5)
        good = (
            plain(text) in now
            or SequenceMatcher(None, plain(text), now[-len(text) - 200 :], autojunk=False).ratio() > 0.9
        )
        self.emit("verify", method="field text", p=float(good))
        return dict(
            status="done" if good else "unverified",
            summary="Typed it." if good else "I typed the text, but could not read it back to check.",
        )

    def do_press(self, keys, **_):
        win = self.front()
        combo, _, times = keys.partition(" x")
        names = combo.split("+")
        codes = [VK.get(name) or ord(name.upper()) for name in names]
        self.step("press " + keys)
        self._guard_fg(win.hwnd)
        for turn in range(int(times or 1)):
            self._check()
            if turn:
                time.sleep(0.03)
                if wu.user32.GetForegroundWindow() != self.expected:
                    raise _Unexpected("the window in front changed, so I stopped")
            wu._send([_key(code, False) for code in codes] + [_key(code, True) for code in reversed(codes)])
        return dict(
            status="done",
            summary="Pressed " + "+".join(name.title() for name in names) + (f" {times} times" if times else "") + ".",
        )


# ---- sound, without touching mouse or keyboard


def loud():
    """Whether this PC is making a sound right now: a song or a film. Its voices are not the user's. Takes about a millisecond."""
    import ctypes as c
    import uuid
    from .uia import I, P, call, interface, ole, release

    def name(text):
        return uuid.UUID(text).bytes_le

    started = ole.CoInitializeEx(None, 0)
    devices, device, meter = P(), None, None
    try:
        if ole.CoCreateInstance(
            name("bcde0395-e52f-467c-8e3d-c4579291692e"),
            None,
            1,
            name("a95664d2-9614-4f35-a746-de8db63617e6"),
            c.byref(devices),
        ):
            return False
        device = interface(devices, 4, (I, I), 0, 1)
        meter = interface(device, 3, (P, c.c_ulong, P), name("c02216f6-8c67-4b5b-9d00-d008e73e0064"), 23, None)
        peak = c.c_float()
        call(meter, 3, (P,), c.byref(peak))
        return peak.value > 0.004
    except OSError:
        return False  # no loudspeaker
    finally:
        for ptr in (meter, device, devices):
            release(ptr)
        if started in (0, 1):
            ole.CoUninitialize()


def volume(change):
    """ "up", "down", "mute", "unmute" or a number. Returns what the user should hear about it."""
    import ctypes as c
    import uuid
    from .uia import I, P, call, interface, ole, release

    def name(text):
        return uuid.UUID(text).bytes_le

    started = ole.CoInitializeEx(None, 0)
    devices, device, control = P(), None, None
    try:
        if ole.CoCreateInstance(
            name("bcde0395-e52f-467c-8e3d-c4579291692e"),
            None,
            1,
            name("a95664d2-9614-4f35-a746-de8db63617e6"),
            c.byref(devices),
        ):
            raise OSError("No sound device")
        device = interface(devices, 4, (I, I), 0, 1)
        control = interface(device, 3, (P, c.c_ulong, P), name("5cdf2c82-841e-4546-9722-0cf74078229a"), 23, None)
        level, mute = c.c_float(), I()
        call(control, 9, (P,), c.byref(level))
        if change in ("mute", "unmute"):
            call(control, 14, (I, P), int(change == "mute"), None)
        else:
            goal = level.value + 0.1 if change == "up" else level.value - 0.1 if change == "down" else int(change) / 100
            call(control, 7, (c.c_float, P), min(1.0, max(0.0, goal)), None)
            if change != "down":
                call(control, 14, (I, P), 0, None)
        call(control, 9, (P,), c.byref(level))
        call(control, 15, (P,), c.byref(mute))
    finally:
        for ptr in (control, device, devices):
            release(ptr)
        if started in (0, 1):
            ole.CoUninitialize()
    if change in ("mute", "unmute") and bool(mute.value) != (change == "mute"):
        raise OSError("The sound did not change")
    return "Sound off." if mute.value else f"Volume {round(level.value * 100)} percent."
