"""What Windows wants for its windows: light or dark, with or without movement. And the colours that the user has picked for Freefall."""

import ctypes as ct
import os
import sys
import winreg
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QFontDatabase, QGuiApplication

from . import colours


def flight_duration(distance, speed="normal"):
    """Seconds the pointer is shown on its way. The click does not wait for it, unless it is slow."""
    return min(max(distance / 7000, 0.08), 0.16) / dict(slow=0.2, normal=1, fast=1.8)[speed]


def arc_lift(distance):
    return min(distance * 0.22, 110)


@lru_cache(maxsize=1)
def family():
    """The typeface of Xenode, when its file lies in fonts/. It is a bought one, so it is not part of the source. "" without it."""
    file = Path(__file__).resolve().parents[1] / "fonts" / "SuisseIntl-Regular.ttf"
    number = QFontDatabase.addApplicationFont(str(file)) if file.is_file() else -1
    return next(iter(QFontDatabase.applicationFontFamilies(number)), "") if number >= 0 else ""


def preferences():
    def read(name, default):
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
            ) as key:
                return winreg.QueryValueEx(key, name)[0]
        except OSError:
            return default

    class HighContrast(ct.Structure):
        _fields_ = [("size", ct.c_uint), ("flags", ct.c_uint), ("scheme", ct.c_void_p)]

    hc = HighContrast()
    hc.size = ct.sizeof(hc)
    animate = ct.c_int(1)
    spi = ct.windll.user32.SystemParametersInfoW
    spi(0x42, hc.size, ct.byref(hc), 0)
    spi(0x1042, 0, ct.byref(animate), 0)
    return (
        not read("AppsUseLightTheme", 1),
        bool(hc.flags & 1),
        not animate.value,
        not read("EnableTransparency", 1) or os.getenv("FREEFALL_SOLID") == "1",
    )


class Theme(QObject):
    changed = Signal()
    scheme = colours.DEFAULT

    def choose(self, look):
        """ "light", "dark", or as Windows is."""
        self.override = {"light": False, "dark": True}.get(look)
        self.refresh()

    def wear(self, name):
        """Take another colour set of colours.py, at once and everywhere."""
        from . import glass

        self.scheme = name if name in colours.SETS else colours.DEFAULT
        glass.wear(self.scheme)
        self.refresh()

    def __init__(self, dark=None, parent=None):
        super().__init__(parent)
        self.override = dark
        self._state = None
        self.refresh()
        self.timer = QTimer(self, interval=750)
        self.timer.timeout.connect(self.refresh)
        if dark is None:
            QGuiApplication.styleHints().colorSchemeChanged.connect(self.refresh)
            self.timer.start()

    def refresh(self, *_):
        dark, high, reduce, solid = preferences()
        state = (dark if self.override is None else self.override, high, reduce, solid or high, self.scheme)
        if state == self._state:
            return
        self._state = state
        self.dark, self.high, self.reduce, self.solid, _ = state
        self.changed.emit()


def protect(window):
    """Require exclusion before a top-level Freefall surface can be shown."""
    if sys.getwindowsversion().build < 19041:
        raise RuntimeError("Capture exclusion requires Windows 10 build 19041 or newer")
    hwnd = ct.c_void_p(int(window.winId()))
    affinity = ct.c_ulong()
    user = ct.windll.user32
    if not (
        user.SetWindowDisplayAffinity(hwnd, 0x11)
        and user.GetWindowDisplayAffinity(hwnd, ct.byref(affinity))
        and affinity.value == 0x11
    ):
        raise RuntimeError("Unable to exclude Freefall from screen capture")
    return hwnd
