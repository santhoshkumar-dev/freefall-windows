"""How Freefall looks on the screen: the blossom, its pill, the pointer, the pen, capsules, rings and everything that is drawn.

Only shapes and colours, no windows. overlay.py, status.py and caption.py put them on the screen. All of it is painted here, there are no pictures.
"""

import math
import time
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPen,
    QRadialGradient,
)

from . import colours

COLOURS = dict(
    red="#f0143c",
    green="#1fa84a",
    blue="#1467d8",
    yellow="#ffd21f",
    orange="#ff8a1f",
    purple="#8a3ffc",
    pink="#ff4fa3",
    white="#ffffff",
    black="#0b0b0c",
    gray="#8a8f98",
    grey="#8a8f98",
    cyan="#19c3e6",
    teal="#12a594",
    brown="#8b5a2b",
    gold="#e0a526",
    silver="#c8ccd2",
    navy="#12305c",
    lime="#8fdc2b",
    turquoise="#2fd3d8",
    violet="#7a4dff",
    magenta="#e5209b",
    beige="#e8dcc4",
)
PETALS = 7
PAPER, INK = "#ffffff", "#17171b"  # answers and the pointer: light words on a dark ground, whatever colours are worn
worn = colours.DEFAULT  # the set that everything without an own one takes


def colour(name, otherwise="#ffffff"):
    """A colour by its name or as #rrggbb."""
    name = str(name or "").strip().casefold()
    made = QColor(COLOURS.get(name, name))
    return made if made.isValid() else QColor(otherwise)


def between(a, b, share):
    """The colour between two others."""
    return QColor.fromRgbF(*(max(0.0, min(1.0, p + (q - p) * share)) for p, q in zip(a.getRgbF(), b.getRgbF())))


def ease(u):
    """Starts gently and ends gently."""
    u = min(1.0, max(0.0, u))
    return 4 * u**3 if u < 0.5 else 1 - (-2 * u + 2) ** 3 / 2


def out(u):
    """Starts at once and ends gently."""
    return 1 - (1 - min(1.0, max(0.0, u))) ** 3


def face(size, weight=400, italic=False, family=""):
    from . import theme

    font = QFont(family or theme.family() or ("Segoe UI Variable Display" if size >= 20 else "Segoe UI Variable Text"))
    font.setPixelSize(max(6, round(size)))
    font.setWeight(QFont.Weight(weight))
    font.setItalic(italic)
    font.setHintingPreference(QFont.PreferNoHinting)
    return font


# ---- the pointer of the agent: its tip is at 0,0


def rounded(points, radius):
    """A closed shape through these points with soft corners."""
    path, n = QPainterPath(), len(points)
    for i, now in enumerate(points):
        before, after = points[i - 1], points[(i + 1) % n]

        def towards(other):
            d = math.hypot(other[0] - now[0], other[1] - now[1])
            k = min(radius, d * 0.45) / d
            return QPointF(now[0] + (other[0] - now[0]) * k, now[1] + (other[1] - now[1]) * k)

        (path.lineTo if i else path.moveTo)(towards(before))
        path.quadTo(QPointF(*now), towards(after))
    path.closeSubpath()
    return path


ARROW = ((0, 0), (103, 42), (62, 62), (40, 107))


def arrow(size=22.0):
    k = size / 107
    return rounded([(x * k, y * k) for x, y in ARROW], 13 * k)


def pointer(p, at, size=22.0, scale=1.0, turn=0.0, alpha=1.0):
    """Black with a white edge and a soft shadow."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setOpacity(p.opacity() * alpha)
    p.translate(at)
    p.rotate(turn)
    p.scale(scale, scale)
    shape = arrow(size)
    for grow, shade in ((7, 12), (5, 18), (3.4, 26)):
        p.save()
        p.translate(0.4, 1.6)
        p.strokePath(shape, QPen(QColor(0, 0, 0, shade), grow, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.restore()
    p.strokePath(shape, QPen(QColor(PAPER), size * 0.27, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.strokePath(shape, QPen(QColor(INK), size * 0.11, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.fillPath(shape, QColor(INK))
    p.restore()


def yours(p, at, alpha=1.0):
    """The user's own pointer, where they have left it."""
    k = 1.05
    shape = QPainterPath()
    for i, (x, y) in enumerate(((0, 0), (0, 16.6), (3.9, 13), (6.7, 19.4), (9.4, 18.2), (6.7, 11.9), (11.9, 11.9))):
        (shape.lineTo if i else shape.moveTo)(x * k, y * k)
    shape.closeSubpath()
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setOpacity(p.opacity() * alpha)
    p.translate(at)
    p.strokePath(shape, QPen(QColor(0, 0, 0, 235), 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.fillPath(shape, QColor("white"))
    p.restore()


# ---- the blossom


# state: (top, middle, bottom, how solid, the arrow, how strongly it glows)
@lru_cache(maxsize=32)
def looks(name):
    """All looks of one colour set."""
    one = colours.get(name)
    calm = tuple(between(QColor(a), QColor(b), 0.35).name() for a, b in zip(one.work, one.rest))
    return dict(
        working=(*one.work, 0.97, PAPER, 1.0),
        hearing=(one.rest[0], *one.work[:2], 0.97, PAPER, 1.0),
        waiting=(*calm, 0.95, PAPER, 0.85),
        listening=(*one.rest, 0.9, PAPER, 0.5),
        asleep=("#dddde1", "#b7b8be", "#8c8e96", 0.55, "#4c4d54", 0.1),
        error=("#ffc6b3", "#f08a7f", "#c23b50", 0.92, "#4a1020", 0.7),
    )


def wear(name):
    global worn
    worn = name if name in colours.SETS else colours.DEFAULT


def petals(radius, turn, wobble=0.0, now=0.0):
    """The outline: round petals side by side, with narrow notches between them. They breathe a little."""
    shape, steps = QPainterPath(), (12 if radius < 70 else 28) * PETALS
    centres = []
    for n in range(PETALS):
        breath = 1 + wobble * math.sin(now * 1.9 + n * 1.7) + wobble * 0.6 * math.sin(now * 1.1 - n * 2.3)
        centres.append(
            (
                turn + math.tau * n / PETALS + wobble * 0.8 * math.sin(now * 0.9 + n),
                0.595 * breath,
                0.405 * (1 + wobble * 0.5 * math.sin(now * 1.5 + n * 2.9)),
            )
        )
    for i in range(steps + 1):
        a = math.tau * i / steps
        far = []
        for at, away, round_ in centres:
            side = away * math.sin(a - at)
            if abs(side) < round_ and math.cos(a - at) > 0:
                far.append(away * math.cos(a - at) + math.sqrt(round_**2 - side**2))
        # Where two petals meet the notch is soft, not cut
        r = min(1.02, sum(x**22 for x in far) ** (1 / 22)) if far else 0.8
        point = QPointF(math.cos(a) * r * radius, math.sin(a) * r * radius)
        (shape.lineTo if i else shape.moveTo)(point)
    shape.closeSubpath()
    return shape


def mixed(a, b, share, name):
    """Between two looks of a set."""
    a, b = looks(name)[a], looks(name)[b]
    return tuple(
        between(QColor(x), QColor(y), share) if isinstance(x, str) else x + (y - x) * share for x, y in zip(a, b)
    )


def blossom(
    p, centre, size, look="listening", now=None, before=None, share=1.0, level=0.0, still=False, away=False, name=""
):
    """`before` and `share`: on the way from another look. `level`: how loud the user speaks, 0 to 1. `away`: the pointer that lives in it is out.
    `name`: another colour set than the one that is worn."""
    now = time.monotonic() if now is None else now
    name = name or worn
    one = colours.get(name)
    main = QColor(one.main)
    top, middle, bottom, solid, inner, glow = mixed(before or look, look, ease(share), name)
    if away:
        inner = between(middle, QColor(one.deep), 0.5)
    radius = size / 2 * (1 + 0.05 * level)
    turn = -math.pi / 2 + 0.12 + (0 if still else math.sin(now * 0.55) * 0.16)
    shape = petals(radius, turn, 0 if still else 0.012 + 0.03 * level, now)
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.translate(centre)
    base = p.opacity()
    # Light around it
    fine = radius >= 70  # a large one shows every step
    many = 8 if fine else 4
    for grow in range(1, many + 1):
        shade = QColor(middle)
        shade.setAlphaF(max(0.0, min(1.0, 0.44 / many * (0.25 + glow) * (1 - grow / (many * 1.19)))))
        p.strokePath(shape, QPen(shade, grow * size * 0.24 / many, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setClipPath(shape)
    p.setOpacity(base * solid)
    fill = QLinearGradient(0, -radius, radius * 0.18, radius)
    fill.setColorAt(0, top)
    fill.setColorAt(0.46, middle)
    fill.setColorAt(1, bottom)
    p.fillRect(QRectF(-size, -size, 2 * size, 2 * size), fill)
    # Deeper towards the lower middle, lighter towards the upper left
    deep = QRadialGradient(QPointF(radius * 0.08, radius * 0.42), radius * 0.86)
    dark = between(bottom, main, 0.35 * glow)
    dark.setAlphaF(0.85 * min(1.0, 0.35 + glow * 0.65))
    deep.setColorAt(0, dark)
    dark = QColor(dark)
    dark.setAlphaF(0)
    deep.setColorAt(1, dark)
    p.fillRect(QRectF(-size, -size, 2 * size, 2 * size), deep)
    light = QRadialGradient(QPointF(-radius * 0.34, -radius * 0.52), radius * 0.95)
    light.setColorAt(0, QColor(255, 255, 255, 96))
    light.setColorAt(1, QColor(255, 255, 255, 0))
    p.fillRect(QRectF(-size, -size, 2 * size, 2 * size), light)
    # A soft shade in each notch, so that the petals stand out
    for n in range(PETALS):
        a = turn + math.tau * (n + 0.5) / PETALS
        spot = QRadialGradient(QPointF(math.cos(a) * radius * 0.82, math.sin(a) * radius * 0.82), radius * 0.34)
        spot.setColorAt(0, QColor(main.red(), main.green(), main.blue(), round(30 + 22 * glow)))
        spot.setColorAt(1, QColor(main.red(), main.green(), main.blue(), 0))
        p.fillRect(QRectF(-size, -size, 2 * size, 2 * size), spot)
    # The bright rim, from inside
    rim = between(top, QColor("white"), 0.62)
    for width, alpha in (
        (
            (0.34, 0.05),
            (0.29, 0.06),
            (0.24, 0.07),
            (0.20, 0.08),
            (0.16, 0.10),
            (0.125, 0.13),
            (0.09, 0.18),
            (0.06, 0.28),
            (0.035, 0.5),
        )
        if fine
        else ((0.30, 0.11), (0.20, 0.17), (0.12, 0.26), (0.05, 0.55))
    ):
        rim.setAlphaF(alpha)
        p.strokePath(shape, QPen(QColor(rim), size * width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setClipping(False)
    # The pointer lives in here
    p.setOpacity(base * min(1.0, 0.55 + solid * 0.5))
    k = size * 0.33
    mark = arrow(k).translated(-k * 0.44, -k * 0.46)
    p.strokePath(mark, QPen(QColor(inner), size * 0.06, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.fillPath(mark, QColor(inner))
    p.restore()


# ---- frosted glass, capsules, rings


def frosted(p, rect, alpha=1.0, behind=None):
    """The light pill below the blossom. `behind`: a tiny picture of what lies under it. Blown up it looks like frosted glass."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setOpacity(p.opacity() * alpha)
    r = rect.height() / 2
    p.setPen(Qt.NoPen)
    for grow, shade in ((5, 7), (3.4, 10), (1.8, 14)):
        p.setBrush(QColor(24, 24, 34, shade))
        p.drawRoundedRect(rect.adjusted(-grow, -grow + 2, grow, grow + 2), r + grow, r + grow)
    fill = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    fill.setColorAt(0, QColor(252, 252, 254, 238))
    fill.setColorAt(1, QColor(238, 238, 243, 232))
    if behind is not None and not behind.isNull():
        path = QPainterPath()
        path.addRoundedRect(rect, r, r)
        p.save()
        p.setClipPath(path)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(rect.adjusted(-4, -4, 4, 4), behind)
        veil = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        veil.setColorAt(0, QColor(253, 253, 255, 192))
        veil.setColorAt(1, QColor(246, 246, 250, 170))
        p.fillRect(rect, veil)
        p.restore()
    else:
        p.setBrush(fill)
        p.drawRoundedRect(rect, r, r)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(255, 255, 255, 150), 1))
    p.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), r, r)
    p.restore()


def stop_sign(p, centre, size=20.0, hot=False):
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#b5303f" if hot else colours.get(worn).main))
    p.drawEllipse(centre, size / 2, size / 2)
    p.setBrush(QColor(PAPER))
    k = size * 0.19
    p.drawRoundedRect(QRectF(centre.x() - k, centre.y() - k, 2 * k, 2 * k), k * 0.35, k * 0.35)
    p.restore()


def faded(p, rect, text, font, ink, shown=1.0, soft=34.0, cut=False):
    """One line that comes in from the left with a soft edge. `cut`: it is too long, and fades out at the end."""
    width = QFontMetricsF(font).horizontalAdvance(text)
    end = rect.left() + (min(width, rect.width()) + soft) * min(1.0, shown)
    brush = QLinearGradient(rect.left(), 0, rect.left() + max(1.0, rect.width()), 0)
    clear = QColor(ink)
    clear.setAlpha(0)
    a = (end - soft - rect.left()) / max(1.0, rect.width())
    b = (end - rect.left()) / max(1.0, rect.width())
    if cut:
        a, b = min(a, 1 - soft / max(1.0, rect.width())), min(b, 1.0)
    if a >= 1:
        p.setPen(QPen(ink))
    else:
        brush.setColorAt(max(0.0, min(1.0, a)), ink)
        brush.setColorAt(max(0.0, min(1.0, max(b, a + 0.001))), clear)
        p.setPen(QPen(brush, 1))
    p.setFont(font)
    p.save()
    p.setClipRect(rect)
    p.drawText(QPointF(rect.left(), rect.center().y() + QFontMetricsF(font).capHeight() / 2), text)
    p.restore()


def ending(p, rect, text, font, ink, soft=26.0):
    """One line that is too long, from behind: the last words count, and the first ones fade away."""
    brush = QLinearGradient(rect.left(), 0, rect.left() + soft, 0)
    clear = QColor(ink)
    clear.setAlpha(0)
    brush.setColorAt(0, clear)
    brush.setColorAt(1, ink)
    p.save()
    p.setPen(QPen(brush, 1))
    p.setFont(font)
    p.setClipRect(rect)
    p.drawText(
        QPointF(
            rect.right() - QFontMetricsF(font).horizontalAdvance(text),
            rect.center().y() + QFontMetricsF(font).capHeight() / 2,
        ),
        text,
    )
    p.restore()


def capsule(p, rect, radius=None, alpha=1.0):
    """The black shape behind words."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setOpacity(p.opacity() * alpha)
    r = min(rect.height() / 2, radius or rect.height() / 2)
    p.setPen(Qt.NoPen)
    for grow, shade in ((8, 8), (5, 12), (2.6, 18)):
        p.setBrush(QColor(0, 0, 0, shade))
        p.drawRoundedRect(rect.adjusted(-grow, -grow + 3, grow, grow + 3), r + grow, r + grow)
    p.setBrush(QColor(255, 255, 255, 40))  # a hair of light around it: on a dark app it would be lost
    p.drawRoundedRect(rect.adjusted(-1, -1, 1, 1), r + 1, r + 1)
    p.setBrush(QColor(INK))
    p.drawRoundedRect(rect, r, r)
    p.restore()


def drip(p, rect, at, radius):
    """The black of a capsule reaches out to the pen, like a drop: broad at the words, narrow at the pen."""
    high, black = rect.height(), radius * 1.16
    root = rect.right() - high / 2
    if at.x() <= root:
        return
    far = max(0.0, at.x() - rect.right())  # beyond the end there is a neck
    half, y = high / 2, at.y()
    path = QPainterPath()
    path.moveTo(root, y - half)
    if far < radius * 0.4:
        path.cubicTo(root + high * 0.22, y - half, at.x() - black * 1.5, y - black * 1.75, at.x(), y - black)
        path.arcTo(QRectF(at.x() - black, y - black, black * 2, black * 2), 90, -180)
        path.cubicTo(at.x() - black * 1.5, y + black * 1.75, root + high * 0.22, y + half, root, y + half)
    else:
        waist = max(black * 0.42, black * 0.95 - far * 0.16)
        middle = (rect.right() + at.x()) / 2 - black * 0.35
        path.cubicTo(
            rect.right() + high * 0.02, y - half, rect.right() - high * 0.02, y - waist * 1.5, middle, y - waist
        )
        path.quadTo(at.x() - black * 0.75, y - waist, at.x() - black * 0.5, y - black * 0.87)
        path.arcTo(QRectF(at.x() - black, y - black, black * 2, black * 2), 120, -240)
        path.quadTo(at.x() - black * 0.75, y + waist, middle, y + waist)
        path.cubicTo(rect.right() - high * 0.02, y + waist * 1.5, rect.right() + high * 0.02, y + half, root, y + half)
    path.closeSubpath()
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.fillPath(path, QColor(INK))
    p.restore()


def pen(p, at, radius, ink, share=1.0):
    """The dot that writes."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(ink)
    p.drawEllipse(at, radius * share, radius * share)
    p.restore()


def ring(p, centre, size, share, width=3.4):
    """A ring that fills."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(Qt.NoBrush)
    box = QRectF(centre.x() - size / 2, centre.y() - size / 2, size, size)
    p.setPen(QPen(QColor(255, 255, 255, 62), width))
    p.drawEllipse(box)
    p.setPen(QPen(QColor(PAPER), width, Qt.SolidLine, Qt.RoundCap))
    p.drawArc(box, 90 * 16, round(-360 * 16 * min(1.0, max(0.0, share))))
    p.restore()


def marquee(p, rect, now=None):
    """Dashes around something that changes its size."""
    now = time.monotonic() if now is None else now
    p.save()
    p.setRenderHint(QPainter.Antialiasing, False)
    p.setBrush(Qt.NoBrush)
    for ink, shift in (("#101214", 0), ("#ffffff", 4)):
        line = QPen(QColor(ink), 1)
        line.setDashPattern([4, 4])
        line.setDashOffset(shift + now * 12 % 8)
        p.setPen(line)
        p.drawRect(rect)
    p.restore()


# ---- hand-drawn lines


def smooth(points):
    """A line through these points as a hand draws it."""
    path = QPainterPath()
    if not points:
        return path
    path.moveTo(points[0])
    if len(points) == 2:
        path.lineTo(points[1])
        return path
    for i in range(len(points) - 1):
        a, b, c, d = points[max(0, i - 1)], points[i], points[i + 1], points[min(len(points) - 1, i + 2)]
        # A sharp corner stays one: a star, the hands of a clock
        path.cubicTo(b + (c - a) / 6 * bend(a, b, c), c - (d - b) / 6 * bend(b, c, d), c)
    return path


def bend(a, b, c):
    """1 where a line goes on softly, 0 at a corner."""
    u, v = b - a, c - b
    lengths = math.hypot(u.x(), u.y()) * math.hypot(v.x(), v.y())
    if lengths < 1e-6:
        return 0.0
    turn = (u.x() * v.x() + u.y() * v.y()) / lengths
    return max(0.0, min(1.0, (turn + 0.15) / 0.7))


def part(path, share):
    """The first piece of a line, and where it ends."""
    share = min(1.0, max(0.0, share))
    if share >= 1:
        return path, path.pointAtPercent(1) if path.length() else path.currentPosition()
    line, steps = QPainterPath(), max(2, int(path.length() * share / 3))
    line.moveTo(path.pointAtPercent(0))
    for i in range(1, steps + 1):
        line.lineTo(path.pointAtPercent(share * i / steps))
    return line, line.currentPosition()


def head(tip, back, size):
    """The head of a drawn arrow."""
    a = math.atan2(tip.y() - back.y(), tip.x() - back.x())
    path = QPainterPath()
    path.moveTo(tip - QPointF(math.cos(a - 0.5) * size, math.sin(a - 0.5) * size))
    path.lineTo(tip)
    path.lineTo(tip - QPointF(math.cos(a + 0.5) * size, math.sin(a + 0.5) * size))
    return path


def reach(path, width):
    """What a line covers on the screen, with some air."""
    wide = QPainterPathStroker()
    wide.setWidth(width + 8)
    return wide.createStroke(path).boundingRect()
