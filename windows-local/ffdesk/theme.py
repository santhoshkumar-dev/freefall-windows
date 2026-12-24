"""Freefall design system. Sizes are device-independent pixels, time is in seconds."""
import ctypes as ct
import math
import os
import sys
import winreg
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace as NS

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal, QSize
from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication, QLinearGradient, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QAbstractButton, QButtonGroup, QHBoxLayout, QWidget

from . import colours



def tables(one):
    """The colours of the panel for one set of colours.py, light and dark: names of the design, names of the choices, and the sky of the welcome page."""
    def mix(a, b, share):
        a, b = QColor(a), QColor(b)
        return QColor(*(round(p + (q - p) * share) for p, q in zip(a.getRgb()[:3], b.getRgb()[:3]))).name()
    paper, night = "#fafafc", mix(one.ink, "#000000", .38)
    light, bright, strong = one.work
    palette = {
        "canopy": (one.main, bright),
        "canopyHi": (bright, light),
        "canopyDeep": (one.deep, strong),
        "canopySoft": (one.main, bright, 0.12, 0.16),
        "sky": (bright, light),
        "hold": ("#C98A00", "#F0B84A"),
        "holdDeep": ("#A87200", "#D49A22"),
        "cutaway": ("#C93A4C", "#F2727F"),
        "landed": ("#1F7A4D", "#57CAA0"),
        "ink": (one.ink, paper),
        "ink2": (mix(one.ink, one.tint, .3), mix(paper, night, .3)),
        "ink3": (mix(one.ink, one.tint, .5), mix(paper, night, .52)),
        "hairline": (one.ink, "#FFFFFF", 0.10, 0.09),
        "hairlineStrong": (one.ink, "#FFFFFF", 0.16, 0.16),
        "surface": (one.tint, night),
        "surfaceSunken": (mix(one.tint, one.main, .06), mix(night, "#000000", .3)),
        "materialTint": (one.tint, night, 0.72, 0.78),
        "stratos": (night, night),
    }
    choices = {
        "ink": (one.ink, paper),
        "ink2": (mix(one.ink, one.tint, .24), mix(paper, night, .24)),
        "surface": (one.tint, night),
        "card": (mix(one.tint, one.main, .05), mix(night, "#FFFFFF", .06)),
        "cardOn": (mix(one.tint, one.main, .13), mix(night, one.main, .45)),
        "action": (one.main, one.main),
        "actionText": ("#FFFFFF", "#FFFFFF"),
        "accentText": (one.main, light),
        "ok": ("#1F7A4D", "#57CAA0"),
        "line": (mix(one.tint, one.ink, .14), mix(night, "#FFFFFF", .16)),
        "heroInk": (one.ink, "#FFFFFF"),
    }
    sky = (light, one.rest[0], one.tint, "#ffffff"), (night, one.ink, one.deep, one.main)
    return palette, choices, sky


PALETTE, OB, SKY = tables(colours.get(colours.DEFAULT))
TYPE = dict(display=(26, 600), title=(15, 600), headline=(13, 600), body=(13, 400),
            bubble=(13.5, 500), label=(12, 600), callout=(12, 400), caption=(11, 500),
            mono=(11, 400), monoStrong=(11, 600))
Radius = NS(bubble=14, popover=14, window=12, card=10, field=8, button=7, segment=7, keycap=8)
Space = NS(**{f"s{i}": i for i in (4, 6, 8, 12, 16, 20, 24, 32)}, popoverPadding=14)
Duration = NS(micro=.12, fast=.18, base=.24, slow=.40)
SPRINGS = dict(snappy=(.28, .82), buddy=(.42, .72), soft=(.55, .90), pop=(.32, .60))
Buddy = NS(size=28, tip=(3, 3), tipToCenter=(13, 13), restOffset=(24, 20),
           breathPeriod=3.6, trailSamples=12, trailStep=.022, maxTilt=40, pillGap=22)
WORDS = dict(idle="", listening="Listening", thinking="Thinking", working="Working",
             waiting="Waiting for you", paused="Paused", error="Error", done="Done")


def flight_duration(distance, speed="normal"):
    """Seconds the pointer is shown on its way. The click does not wait for it, unless it is slow."""
    return min(max(distance / 7000, .08), .16) / dict(slow=.2, normal=1, fast=1.8)[speed]


def arc_lift(distance):
    return min(distance * .22, 110)


def spring(name, seconds, reduced=False):
    """Unit step response of a damped spring, starting from rest."""
    t = max(0., seconds)
    if reduced:
        return 1 - max(0., 1 - t / .2) ** 3
    response, z = SPRINGS[name]
    w = math.tau / response
    wd = w * math.sqrt(1 - z*z)
    return 1 - math.exp(-z*w*t) * (math.cos(wd*t) + z*w/wd * math.sin(wd*t))


@lru_cache(maxsize=1)
def family():
    """The typeface of Xenode, when its file lies in fonts/. It is a bought one, so it is not part of the source. "" without it."""
    file = Path(__file__).resolve().parents[1] / "fonts" / "SuisseIntl-Regular.ttf"
    number = QFontDatabase.addApplicationFont(str(file)) if file.is_file() else -1
    return next(iter(QFontDatabase.applicationFontFamilies(number)), "") if number >= 0 else ""


def font(role, weight=None):
    size, default = TYPE[role]
    f = QFont()
    f.setFamilies(["Cascadia Mono", "Consolas"] if role.startswith("mono") else
                  [*filter(None, [family()]), "Segoe UI Variable", "Segoe UI Variable Text", "Segoe UI"])
    f.setWeight(QFont.Weight(weight or default))
    if size == int(size):
        f.setPixelSize(int(size))
    else:
        f.setPointSizeF(size * 72 / QGuiApplication.primaryScreen().logicalDotsPerInch())
    return f


def opacity(color, value):
    c = QColor(color)
    c.setAlphaF(value)
    return c


def gradient(rect, colors, diagonal=False):
    g = QLinearGradient(rect.topLeft(), rect.bottomRight() if diagonal else rect.bottomLeft())
    for i, color in enumerate(colors):
        g.setColorAt(i / (len(colors) - 1), QColor(color))
    return g


def luminance(color):
    def linear(n):
        c = n / 255
        return c / 12.92 if c <= .03928 else ((c + .055) / 1.055) ** 2.4
    r, g, b, _ = QColor(color).getRgb()
    return .2126 * linear(r) + .7152 * linear(g) + .0722 * linear(b)


def contrast(a, b):
    lo, hi = sorted((luminance(a), luminance(b)))
    return (hi + .05) / (lo + .05)


def colors(table, dark):
    i = int(dark)
    return NS(**{k: opacity(v[i], v[i+2] if len(v) == 4 else 1) for k, v in table.items()})


def preferences():
    def read(name, default):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                    r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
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
    return (not read("AppsUseLightTheme", 1), bool(hc.flags & 1), not animate.value,
            not read("EnableTransparency", 1) or os.getenv("FREEFALL_SOLID") == "1")


class Theme(QObject):
    changed = Signal()
    scheme = colours.DEFAULT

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
        palette, choices, sky = tables(colours.get(self.scheme))
        self.p = colors(palette, self.dark)
        self.ob = colors(choices, self.dark)
        self.sky = sky[self.dark]
        self.changed.emit()

    def ink(self, role, background):
        """Keep the exact token for decoration, upgrade low-contrast text."""
        for candidate in (getattr(self.p, role), self.p.ink2, self.p.ink, QColor("black"), QColor("white")):
            if contrast(candidate, background) >= 4.5:
                return candidate

    def dot(self, state):
        return getattr(self.p, dict(waiting="hold", paused="hold", done="landed",
                                    error="cutaway").get(state, "canopy"))

    def body(self, rect, state):
        p = self.p
        stops = (p.canopyHi, p.canopy, p.canopyDeep)
        if state in ("waiting", "paused"):
            stops = (opacity(p.hold, .85), p.hold, p.holdDeep)
        elif state == "error":
            stops = (opacity(p.cutaway, .85), p.cutaway, p.cutaway)
        return gradient(rect, stops, True)


def protect(window):
    """Require exclusion before a top-level Freefall surface can be shown."""
    if sys.getwindowsversion().build < 19041:
        raise RuntimeError("Capture exclusion requires Windows 10 build 19041 or newer")
    hwnd = ct.c_void_p(int(window.winId()))
    affinity = ct.c_ulong()
    user = ct.windll.user32
    if not (user.SetWindowDisplayAffinity(hwnd, 0x11) and
            user.GetWindowDisplayAffinity(hwnd, ct.byref(affinity)) and affinity.value == 0x11):
        raise RuntimeError("Unable to exclude Freefall from screen capture")
    return hwnd


def backdrop(window, theme, acrylic=False):
    """Return whether the system backdrop may be tinted instead of solid."""
    hwnd = protect(window)
    if sys.getwindowsversion().build < 22621:
        return False
    def set_value(key, value):
        v = ct.c_int(value)
        return ct.windll.dwmapi.DwmSetWindowAttribute(hwnd, key, ct.byref(v), 4) == 0
    set_value(20, int(theme.dark))
    set_value(33, 2)
    if theme.solid:
        set_value(38, 1)
        return False
    margins = (ct.c_int * 4)(-1, -1, -1, -1)
    return (ct.windll.dwmapi.DwmExtendFrameIntoClientArea(hwnd, margins) == 0
            and set_value(38, 3 if acrylic else 2))


def box(p, rect, radius, fill, edge=None, width=1):
    p.setBrush(fill)
    p.setPen(QPen(edge, width) if edge else Qt.NoPen)
    inset = width / 2 if edge else 0
    p.drawRoundedRect(rect.adjusted(inset, inset, -inset, -inset), radius, radius)


class FloatingSurface(QWidget):
    def __init__(self, theme, popover=False):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Window)
        self.theme = theme
        self.popover = popover
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.material = False
        theme.changed.connect(self.restyle)

    def restyle(self):
        self.material = backdrop(self, self.theme, self.popover)
        self.update()

    def show(self):
        self.restyle()
        super().show()

    def paintEvent(self, event):
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        box(p, QRectF(self.rect()), Radius.popover if self.popover else Radius.window,
            t.p.materialTint if self.material else t.p.surface,
            opacity(t.p.ink, .35) if t.high else t.p.hairline, 1 if t.high else .5)
        p.end()

class AccessibilityLog:
    recording = False
    entries = []

    @classmethod
    def label(cls, widget, name, hint=None):
        widget.setAccessibleName(name)
        if hint:
            widget.setAccessibleDescription(hint)
        if cls.recording:
            cls.entries.append((name, hint, hint is not None))


def draw_text(p, r, text, color, role="body", weight=None, align=Qt.AlignCenter):
    p.setPen(color)
    p.setFont(font(role, weight))
    p.drawText(r, align, text)


class OBControl(QAbstractButton):
    """Shared keyboard-accessible onboarding controls. Checked state is exposed by Qt."""
    def __init__(self, theme, kind, title, hint="", *, detail="", footnote="", icon="",
                 checked=False, small=False):
        super().__init__()
        self.theme, self.kind, self.title = theme, kind, title
        self.detail, self.footnote, self.icon, self.small = detail, footnote, icon, small
        self.hint = hint
        self.setText(title)
        self.setCheckable(kind in ("choice", "segment", "switch", "tag"))
        self.setChecked(checked)
        passive = kind in ("tag", "keycap")
        self.setFocusPolicy(Qt.NoFocus if passive else Qt.StrongFocus)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, passive)
        if not passive:
            self.setCursor(Qt.PointingHandCursor)
        AccessibilityLog.label(self, title, None if passive else (hint or detail or title))
        self.toggled.connect(self._state)
        self._state()
        self.setSizePolicy(self.sizePolicy().Policy.Expanding if kind in ("choice", "switch")
                           else self.sizePolicy().Policy.Fixed, self.sizePolicy().Policy.Fixed)
        self.setMinimumHeight(self.sizeHint().height())
        theme.changed.connect(self.update)

    def _state(self):
        if self.kind in ("choice", "segment"):
            self.setAccessibleDescription(" · ".join(x for x in (
                "Selected" if self.isChecked() else "Not selected", self.hint, self.detail, self.footnote) if x))
        elif self.kind == "switch":
            self.setAccessibleName(self.title + (", On" if self.isChecked() else ", Off"))
        self.update()

    def sizeHint(self):
        from PySide6.QtGui import QFontMetrics
        k = self.kind
        h = dict(primary=38, secondary=36, text=30, link=30, choice=102 if self.footnote else 82,
                 segment=30, switch=72 if self.detail else 44, tag=26, keycap=26 if self.small else 40)[k]
        if k in ("choice", "switch"):
            return QSize(275, h)
        pad = dict(primary=40, secondary=34, text=8, link=8, segment=42, tag=42,
                   keycap=14 if self.small else 24)[k]
        width = QFontMetrics(font("title" if k == "keycap" and not self.small else "headline",
                                  700 if k == "primary" else 600)).horizontalAdvance(self.title)
        return QSize(max(32 if self.small else 44, width + pad), h)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        ob, k, on = self.theme.ob, self.kind, self.isChecked()
        r = QRectF(self.rect())
        w, h = r.width(), r.height()
        left = Qt.AlignLeft | Qt.AlignVCenter
        if not self.isEnabled():
            p.setOpacity(dict(choice=.6, segment=.5).get(k, .45))
        elif self.isDown():
            p.setOpacity(dict(primary=.85, secondary=.75, link=.6, text=.6).get(k, .85))
        if k == "choice":
            box(p, r, 14, ob.cardOn if on else ob.card, ob.action if on else ob.line, 2.5 if on else 1)
            icon = QRectF(12, 12, 30, 30)
            box(p, icon, 8, ob.action if on else ob.surface)
            color = ob.actionText if on else ob.ink
            if self.icon in ("bolt", "spark"):
                vertices = ([(29,18),(20,28),(26,28),(24,36),(34,25),(28,25)]
                            if self.icon == "bolt" else
                            [(27,18),(29,25),(36,27),(29,29),(27,36),(25,29),(18,27),(25,25)])
                p.setPen(Qt.NoPen)
                p.setBrush(color)
                p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in vertices]))
            else:
                draw_text(p, icon, self.icon, color, "title")
            draw_text(p, QRectF(52, 12, w-145, 30), self.title, ob.ink, "title", align=left)
            if on:
                draw_text(p, QRectF(w-95, 12, 86, 30), "✓  Selected", ob.accentText, "label")
            draw_text(p, QRectF(12, 47, w-24, h-55-(20 if self.footnote else 0)),
                      self.detail, ob.ink2, "callout", align=Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap)
            if self.footnote:
                draw_text(p, QRectF(12, h-30, w-24, 18), self.footnote, ob.ink, "label", align=left)
        elif k == "switch":
            draw_text(p, QRectF(0, 0, w-90, 24 if self.detail else h),
                      self.title, ob.ink, "headline", align=left)
            if self.detail:
                draw_text(p, QRectF(0, 24, w-90, h-24), self.detail, ob.ink2, "callout", align=Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap)
            draw_text(p, QRectF(w-78, 0, 34, h), "On" if on else "Off", ob.ink2, "label")
            box(p, QRectF(w-38, h/2-11, 38, 22), 11, ob.action if on else ob.line)
            box(p, QRectF(w-(20 if on else 36), h/2-9, 18, 18), 9, QColor("white"))
        elif k == "tag":
            box(p, r, 13, ob.surface, ob.ok if on else ob.line)
            draw_text(p, r, ("✓  " if on else "○  ") + self.title, ob.ok if on else ob.ink2, "label")
        elif k == "keycap":
            box(p, r, 9, ob.surface, ob.line)
            draw_text(p, r, self.title, ob.ink, "label" if self.small else "title")
        elif k == "segment":
            box(p, r, h/2, ob.action if on else ob.surface, None if on else ob.line)
            draw_text(p, r, ("✓  " if on else "") + self.title,
                      ob.actionText if on else ob.ink, "label" if on else "callout")
        elif k in ("link", "text"):
            draw_text(p, r, self.title, ob.accentText if k == "link" else ob.ink2, "body", 500)
        else:
            primary = k == "primary"
            box(p, r, 10, ob.action if primary else ob.card, None if primary else ob.line)
            draw_text(p, r, self.title, ob.actionText if primary else ob.ink, "body", 700 if primary else 600)
        if self.hasFocus():
            box(p, r.adjusted(3, 3, -3, -3), 7, Qt.NoBrush,
                ob.actionText if k == "primary" or k == "segment" and on else ob.ink, 1.5)
        p.end()


class OBSegments(QWidget):
    selected = Signal(int)

    def __init__(self, theme, label, options, current=0):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        self.group = QButtonGroup(self)
        for i, title in enumerate(options):
            b = OBControl(theme, "segment", title, f"Choose {title} for {label}", checked=i == current)
            b.setAccessibleName(f"{label}, {title}")
            self.group.addButton(b, i)
            row.addWidget(b)
        self.group.idClicked.connect(self.selected)
