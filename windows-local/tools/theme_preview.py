"""Run with --shot for local widget renders, without capturing the desktop."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter, QImage, QColor
from PySide6.QtWidgets import QApplication, QButtonGroup
from ffdesk.theme import (FloatingSurface, Theme, OBControl, OBSegments, box,
                          draw_text, gradient, protect)


class Preview(FloatingSurface):
    def __init__(self, theme):
        super().__init__(theme)
        self.setFixedSize(640, 548)
        self.setWindowTitle("Freefall • Theme preview")
        self.cards = QButtonGroup(self)
        def place(widget, x, y, width=None):
            widget.setParent(self)
            widget.resize(width or widget.sizeHint().width(), widget.sizeHint().height())
            widget.move(x, y)
            return widget
        def add(kind, title, x, y, width=None, **kwargs):
            return place(OBControl(theme, kind, title, **kwargs), x, y, width)
        self.cards.addButton(add("choice", "Fast", 24, 146, 290, checked=True, icon="bolt",
                                  detail="Holo 3.1 4B  ·  Thinking on", footnote="Runs on this PC"), 0)
        self.cards.addButton(add("choice", "Smart", 326, 146, 290, icon="spark",
                                  detail="Qwen3.5 9B  ·  More time to plan", footnote="Runs on this PC"), 1)
        self.scope = place(OBSegments(theme, "Share", ["Whole screen", "One app"]), 405, 266)
        self.scope.move(614 - self.scope.width(), 266)
        self.scope.layout().activate()
        self.voice = add("switch", "Hold to talk", 26, 309, 588, checked=True,
                         detail="Transcribe speech locally with Whisper.", hint="Enable the talk shortcut")
        x = 26
        for key in ("Ctrl", "Alt", "Space"):
            cap = add("keycap", key, x, 365, small=True)
            x += cap.width() + 5
        add("tag", "Installed", 518, 365, checked=True)
        add("text", "Back", 24, 495).clicked.connect(self.close)
        add("secondary", "Skip", 448, 492).clicked.connect(self.close)
        add("primary", "Continue", 520, 491).clicked.connect(self.close)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event):
        t = self.theme
        o = t.ob
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        box(p, r, 12, o.surface)
        sky = QRectF(0, 0, 640, 125)
        box(p, sky, 12, gradient(sky, t.sky))
        p.fillRect(QRectF(0, 110, 640, 15), gradient(sky, t.sky))
        left = Qt.AlignLeft | Qt.AlignVCenter
        def label(x, y, text, color, role="body"):
            draw_text(p, QRectF(x, y, 570, 34), text, color, role, align=left)
        label(26, 9, "Freefall", o.heroInk, "headline")
        label(25, 39, "Pick your agent", o.heroInk, "display")
        label(26, 75, "Choose the local model that plans each step.", o.heroInk)
        label(26, 264, "Share", o.ink, "headline")
        for y in (305, 406, 475):
            p.fillRect(QRectF(26, y, 588, 1), o.line)
        for i, (name, token) in enumerate([("Canopy", "canopy"), ("Sky", "sky"), ("Hold", "hold"),
                                            ("Cutaway", "cutaway"), ("Landed", "landed")]):
            x = 26 + i * 121
            box(p, QRectF(x, 432, 18, 18), 6, getattr(t.p, token))
            label(x+25, 424, name, o.ink2, "label")
        p.end()


def shots(path):
    path.mkdir(exist_ok=True, parents=True)
    images = []
    for dark, name in enumerate(("light", "dark")):
        widget = Preview(Theme(bool(dark)))
        protect(widget)
        widget.ensurePolished()
        image = widget.grab().toImage()
        image.setDevicePixelRatio(1)
        if not image.save(str(path / (name + ".png"))):
            raise IOError(name)
        images.append(image)
        widget.close()
    width, height = images[0].width(), images[0].height()
    pair = QImage(width*2+48, height+32, QImage.Format_RGB32)
    pair.fill(QColor("#9095A0"))
    p = QPainter(pair)
    for i, image in enumerate(images):
        p.drawImage(16+i*(width+16), 16, image)
    p.end()
    if not pair.save(str(path / "comparison.png")):
        raise IOError(path)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    if "--shot" in sys.argv:
        shots(ROOT / "shots" / "phase2")
    else:
        preview = Preview(Theme())
        preview.show()
        sys.exit(app.exec())
