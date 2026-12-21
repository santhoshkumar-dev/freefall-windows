"""Minimal MSAA (IAccessible) reader in plain ctypes: what kind of control is at a screen point,
and the text it already holds. Read-only: it never changes the control.

Used before typing into a field the planner just clicked: a single-line box that already holds
other text (a search box with the last query) gets that text selected first, so typing replaces it
instead of producing "thunderradhima".
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes

oleacc = ctypes.windll.oleacc
oleaut32 = ctypes.windll.oleaut32
ole32 = ctypes.windll.ole32

ROLE_SYSTEM_TEXT = 0x2A
ROLE_SYSTEM_COMBOBOX = 0x2E
STATE_SYSTEM_PROTECTED = 0x20000000  # password fields
VT_I4 = 3
VT_DISPATCH = 9


class VARIANT(ctypes.Structure):
    _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort),
                ("r3", ctypes.c_ushort), ("val", ctypes.c_longlong), ("pad", ctypes.c_longlong)]


HRESULT = ctypes.c_long
_RELEASE = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)
_GET_BSTR = ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, VARIANT, ctypes.POINTER(ctypes.c_void_p))
_GET_VAR = ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, VARIANT, ctypes.POINTER(VARIANT))
# IAccessible vtable: IUnknown 0-2, IDispatch 3-6, get_accParent 7, get_accChildCount 8, get_accChild 9,
# get_accName 10, get_accValue 11, get_accDescription 12, get_accRole 13, get_accState 14.
_NAME, _VALUE, _ROLE, _STATE = 10, 11, 13, 14

oleacc.AccessibleObjectFromPoint.argtypes = [wintypes.POINT, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(VARIANT)]
oleaut32.SysStringLen.argtypes = [ctypes.c_void_p]
oleaut32.SysStringLen.restype = ctypes.c_uint
oleaut32.SysFreeString.argtypes = [ctypes.c_void_p]


def _vt(ptr, i):
    return ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents[i]


def _bstr(ptr, idx, child) -> str | None:
    out = ctypes.c_void_p()
    if _GET_BSTR(_vt(ptr, idx))(ptr, child, ctypes.byref(out)) != 0 or not out.value:
        return None
    try:
        return ctypes.wstring_at(out.value, oleaut32.SysStringLen(out.value))
    finally:
        oleaut32.SysFreeString(out.value)


def _int(ptr, idx, child) -> int | None:
    out = VARIANT()
    if _GET_VAR(_vt(ptr, idx))(ptr, child, ctypes.byref(out)) != 0 or out.vt != VT_I4:
        return None
    return out.val & 0xFFFFFFFF


def field_at(x: int, y: int) -> dict | None:
    """-> {"role": int, "text": bool, "password": bool, "value": str|None, "name": str|None} or None."""
    ole32.CoInitializeEx(None, 2)  # apartment-threaded; harmless if this thread already is
    acc = ctypes.c_void_p()
    child = VARIANT()
    if oleacc.AccessibleObjectFromPoint(wintypes.POINT(int(x), int(y)), ctypes.byref(acc), ctypes.byref(child)) != 0 \
            or not acc.value:
        return None
    try:
        role = _int(acc.value, _ROLE, child)
        state = _int(acc.value, _STATE, child) or 0
        return {"role": role, "text": role in (ROLE_SYSTEM_TEXT, ROLE_SYSTEM_COMBOBOX),
                "password": bool(state & STATE_SYSTEM_PROTECTED),
                "value": None if state & STATE_SYSTEM_PROTECTED else _bstr(acc.value, _VALUE, child), "name": _bstr(acc.value, _NAME, child)}
    except OSError:
        return None
    finally:
        _RELEASE(_vt(acc.value, 2))(acc.value)


class GUID(ctypes.Structure):
    _fields_ = [("d1", ctypes.c_ulong), ("d2", ctypes.c_ushort), ("d3", ctypes.c_ushort), ("d4", ctypes.c_ubyte * 8)]


IID_IACCESSIBLE = GUID(0x618736E0, 0x3C3D, 0x11CF, (ctypes.c_ubyte * 8)(0x81, 0x0C, 0x00, 0xAA, 0x00, 0x38, 0x9B, 0x71))
OBJID_CLIENT = -4
_FOCUS = 18  # get_accFocus
_QI = ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))
_GET_FOCUS = ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, ctypes.POINTER(VARIANT))
oleacc.AccessibleObjectFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)]


def _describe(ptr, child: VARIANT) -> dict:
    role = _int(ptr, _ROLE, child)
    state = _int(ptr, _STATE, child) or 0
    return {"role": role, "text": role in (ROLE_SYSTEM_TEXT, ROLE_SYSTEM_COMBOBOX),
            "password": bool(state & STATE_SYSTEM_PROTECTED),
            "value": None if state & STATE_SYSTEM_PROTECTED else _bstr(ptr, _VALUE, child), "name": _bstr(ptr, _NAME, child)}


def focused(hwnd: int) -> dict | None:
    """The element with keyboard focus inside a top-level window (where typing will go), or None."""
    ole32.CoInitializeEx(None, 2)
    win = ctypes.c_void_p()
    if oleacc.AccessibleObjectFromWindow(hwnd, OBJID_CLIENT & 0xFFFFFFFF, ctypes.byref(IID_IACCESSIBLE),
                                         ctypes.byref(win)) != 0 or not win.value:
        return None
    owned: list[int] = []
    try:
        cur = win.value
        for _ in range(12):  # walk down: a container reports the focused child, which may be a container too
            v = VARIANT()
            if _GET_FOCUS(_vt(cur, _FOCUS))(cur, ctypes.byref(v)) != 0 or v.vt == 0:
                return None
            if v.vt == VT_I4:
                if v.val & 0xFFFFFFFF == 0:  # CHILDID_SELF: this object itself has focus
                    return _describe(cur, VARIANT(vt=VT_I4, val=0))
                return _describe(cur, v)
            if v.vt != VT_DISPATCH or not v.val:
                return None
            disp = ctypes.c_void_p(v.val)
            nxt = ctypes.c_void_p()
            hr = _QI(_vt(disp.value, 0))(disp.value, ctypes.byref(IID_IACCESSIBLE), ctypes.byref(nxt))
            _RELEASE(_vt(disp.value, 2))(disp.value)
            if hr != 0 or not nxt.value:
                return None
            if nxt.value == cur:
                _RELEASE(_vt(nxt.value, 2))(nxt.value)
                return _describe(cur, VARIANT(vt=VT_I4, val=0))
            owned.append(nxt.value)
            cur = nxt.value
        return None
    except OSError:
        return None
    finally:
        for p in [win.value] + owned:
            try:
                _RELEASE(_vt(p, 2))(p)
            except OSError:
                pass
