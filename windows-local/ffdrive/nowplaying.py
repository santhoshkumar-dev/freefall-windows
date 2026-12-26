"""What plays on this PC right now, in every app, told by Windows itself: title, artist and state. Takes a few milliseconds.

The same list as on the media keys' panel (GlobalSystemMediaTransportControlsSessionManager), asked without PowerShell.
"""

from __future__ import annotations

import ctypes as c
import time
import uuid

from .uia import call, interface, release

P, I = c.c_void_p, c.c_int
_CLASS = "Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager"
_STATICS, _ASYNC = "2050c4ee-11a0-57de-aed7-c97c70338245", "00000036-0000-0000-c000-000000000046"
_STATES = {0: "Closed", 1: "Opened", 2: "Changing", 3: "Stopped", 4: "Playing", 5: "Paused"}
_BASE = c.windll.combase
_BASE.WindowsCreateString.argtypes = [c.c_wchar_p, c.c_uint32, c.POINTER(P)]
_BASE.WindowsDeleteString.argtypes = [P]
_BASE.WindowsGetStringRawBuffer.argtypes = [P, c.POINTER(c.c_uint32)]
_BASE.WindowsGetStringRawBuffer.restype = c.c_wchar_p
_BASE.RoGetActivationFactory.argtypes = [P, c.c_char_p, c.POINTER(P)]


def _text(ptr, index):
    raw = P(interface(ptr, index))
    try:
        return (_BASE.WindowsGetStringRawBuffer(raw, None) or "") if raw else ""
    finally:
        _BASE.WindowsDeleteString(raw)


def _number(ptr, index):
    out = I()
    call(ptr, index, (P,), c.byref(out))
    return out.value


def _result(operation, seconds=1.2, plain=False):
    """What an operation of Windows gives back, once it has ended. `plain`: a yes or no instead of an object."""
    info = None
    try:
        info = interface(operation, 0, (c.c_char_p,), uuid.UUID(_ASYNC).bytes_le)
        end = time.monotonic() + seconds
        while (state := _number(info, 7)) == 0:
            if time.monotonic() > end:
                raise OSError("Windows does not answer about media")
            time.sleep(0.002)
        if state != 1:
            raise OSError("Windows could not tell about media")
        if plain:
            yes = c.c_ubyte()
            call(operation, 8, (P,), c.byref(yes))
            return bool(yes.value)
        return interface(operation, 8)
    finally:
        release(info)
        release(operation)


def _manager():
    _BASE.RoInitialize(1)  # says so if the thread has another kind already, and that is fine too
    name, factory = P(), P()
    _BASE.WindowsCreateString(_CLASS, len(_CLASS), c.byref(name))
    try:
        if _BASE.RoGetActivationFactory(name, uuid.UUID(_STATICS).bytes_le, c.byref(factory)) < 0 or not factory:
            raise OSError("This Windows cannot tell what is playing")
        return _result(interface(factory.value, 6))
    finally:
        release(factory.value)
        _BASE.WindowsDeleteString(name)


def _each(manager):
    many = interface(manager, 7)
    try:
        for n in range(_number(many, 7)):
            session = interface(many, 6, (c.c_uint32,), n)
            try:
                yield session
            finally:
                release(session)
    finally:
        release(many)


def _told(session):
    about = info = None
    try:
        about = _result(interface(session, 7))
        info = interface(session, 9)
        return dict(
            title=_text(about, 6) if about else "",
            artist=_text(about, 9) if about else "",
            state=_STATES.get(_number(info, 7), ""),
            source=_text(session, 6),
        )
    finally:
        release(about)
        release(info)


def sessions() -> list[dict]:
    """Every player that Windows knows, the current one first."""
    manager = _manager()
    try:
        found = []
        for session in _each(manager):
            try:
                found.append(_told(session))
            except OSError:
                continue  # it has just ended
        return found
    finally:
        release(manager)


def told() -> str:
    """What plays, as one says it."""
    known = [one for one in sessions() if one["title"].strip() and one["state"] in ("Playing", "Paused")]
    one = next((one for one in known if one["state"] == "Playing"), known[0] if known else None)
    if not one:
        return "Nothing is playing."
    return f"{one['title'].strip()}{' by ' + one['artist'].strip() if one['artist'].strip() else ''} is {one['state'].lower()}."


_DO = {"play": 10, "pause": 11, "next": 16, "previous": 17}
_DONE = {"pause": "Paused.", "play": "Playing.", "next": "Next one.", "previous": "Previous one."}


def control(action, seconds=1.6) -> str:
    """Pause, play or skip in the app that plays now, whichever it is, and see that it happened."""
    manager, session = _manager(), None
    try:
        session = interface(manager, 6)
        if not session:
            raise OSError("Nothing is playing.")
        before, end = _told(session)["title"], time.monotonic() + seconds
        if _result(interface(session, _DO[action]), plain=True):
            while time.monotonic() < end:
                now = _told(session)
                if now["state"] == {"pause": "Paused", "play": "Playing"}.get(action, now["state"]) and (
                    action in ("pause", "play") or now["title"] != before
                ):
                    return _DONE[action]
                time.sleep(0.03)
        raise OSError("The player did not react.")
    finally:
        release(session)
        release(manager)
