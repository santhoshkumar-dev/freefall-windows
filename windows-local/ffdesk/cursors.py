"""While Freefall works, the pointer of Windows looks like the one of the agent. Afterwards Windows loads its own again.

Nothing is written down for good: a restart, `undress`, or signing in again always brings the usual pointers back. The process that watches
Freefall calls `undress` as well when Freefall ends, whatever the reason.
"""

import ctypes as c
from ctypes import wintypes as w

ARROW, TEXT, HAND = 32512, 32513, 32649
SHAPES = (ARROW, TEXT, HAND, 32514, 32515, 32650, 32651)  # arrow, text, hand, wait, cross, arrow with a wheel, help
_user, _gdi = c.WinDLL("user32"), c.WinDLL("gdi32")
_user.CreateIconIndirect.restype = _user.CopyIcon.restype = w.HANDLE
_user.CopyIcon.argtypes = [w.HANDLE]
_user.SetSystemCursor.argtypes = [w.HANDLE, w.DWORD]
_user.DestroyIcon.argtypes = [w.HANDLE]
_user.SystemParametersInfoW.argtypes = [w.UINT, w.UINT, c.c_void_p, w.UINT]
_gdi.CreateDIBSection.restype = _gdi.CreateBitmap.restype = w.HANDLE
_gdi.CreateDIBSection.argtypes = [w.HDC, c.c_void_p, w.UINT, c.POINTER(c.c_void_p), w.HANDLE, w.DWORD]
_gdi.CreateBitmap.argtypes = [c.c_int, c.c_int, w.UINT, w.UINT, c.c_void_p]
_gdi.DeleteObject.argtypes = [w.HANDLE]
dressed = False


class _Head(c.Structure):
    _fields_ = [
        ("size", w.DWORD),
        ("width", w.LONG),
        ("height", w.LONG),
        ("planes", w.WORD),
        ("bits", w.WORD),
        ("compression", w.DWORD),
        ("bytes", w.DWORD),
        ("x", w.LONG),
        ("y", w.LONG),
        ("used", w.DWORD),
        ("important", w.DWORD),
    ]


class _Icon(c.Structure):
    _fields_ = [("icon", w.BOOL), ("x", w.DWORD), ("y", w.DWORD), ("mask", w.HANDLE), ("colour", w.HANDLE)]


def made(image, x, y):
    """A pointer of Windows from a picture. `x`, `y`: where its tip is."""
    from PySide6.QtGui import QImage

    image = image.convertToFormat(QImage.Format_ARGB32)
    wide, high = image.width(), image.height()
    head = _Head(size=c.sizeof(_Head), width=wide, height=-high, planes=1, bits=32)
    bits = c.c_void_p()
    colour = _gdi.CreateDIBSection(None, c.byref(head), 0, c.byref(bits), None, 0)
    mask = _gdi.CreateBitmap(wide, high, 1, 1, None)
    try:
        if not colour or not mask or not bits:
            return None
        c.memmove(bits, bytes(image.constBits())[: wide * high * 4], wide * high * 4)
        return _user.CreateIconIndirect(c.byref(_Icon(False, x, y, mask, colour)))
    finally:
        for one in (colour, mask):
            if one:
                _gdi.DeleteObject(one)


def picture(size=22.0, scale=1.0):
    """The agent's pointer as a picture, and where its tip is."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QImage, QPainter
    from . import glass

    side = round((size + 16) * scale)
    image = QImage(side, side, QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    p = QPainter(image)
    p.scale(scale, scale)
    glass.pointer(p, QPointF(6, 6), size)
    p.end()
    return image, round(6 * scale)


def dress(size=22.0, scale=1.0):
    """True when the pointer has the look of the agent now."""
    global dressed
    if dressed:
        return True
    image, tip = picture(size, scale)
    handle = made(image, tip, tip)
    if not handle:
        return False
    try:
        for shape in SHAPES:
            copy = _user.CopyIcon(handle)  # Windows keeps this one, and destroys it later
            dressed = bool(copy and _user.SetSystemCursor(copy, shape)) or dressed
    finally:
        _user.DestroyIcon(handle)
    return dressed


def undress(always=False):
    """The usual pointers again."""
    global dressed
    if dressed or always:
        _user.SystemParametersInfoW(0x57, 0, None, 0)  # loads them anew, as they are set in Windows
        dressed = False
