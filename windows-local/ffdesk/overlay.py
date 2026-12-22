"""Capture-excluded, nonactivating per-screen ink and Drop surfaces."""
import ctypes
import math
import time
from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QCursor, QPainter, QColor, QPen, QFontMetrics, QPolygonF
from PySide6.QtWidgets import QApplication, QWidget
from .common import drop
from .theme import protect, box, font, draw_text, flight_duration, arc_lift
from .theme import WORDS

FLAGS = Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus


def logical(x, y):
    # Per-monitor aware Qt uses physical top-lefts and logical extents on Windows.
    for screen in QApplication.screens():
        g = screen.geometry()
        k = screen.devicePixelRatio()
        if 0 <= x-g.x() < g.width()*k and 0 <= y-g.y() < g.height()*k:
            return QPointF(g.x()+(x-g.x())/k, g.y()+(y-g.y())/k)
    return None


class Flight:
    def __init__(self, start, end, now, speed="normal"):
        self.start, self.end, self.time = start, end, now
        delta = end-start
        dx, dy = delta.x(), delta.y()
        d = max(.001, math.hypot(dx, dy))
        normal = QPointF(-dy/d, dx/d)
        if dx > 0 or (dx == 0 and dy < 0):
            normal *= -1
        self.control = (start+end)*.5 + normal*arc_lift(d)
        self.duration = flight_duration(d, speed)

    def at(self, now):
        u = min(1., max(0., (now-self.time)/self.duration))
        e = 4*u**3 if u < .5 else 1-(-2*u+2)**3/2
        return self.start*(1-e)**2 + self.control*(2*e*(1-e)) + self.end*e**2


class Surface(QWidget):
    def __init__(self, through):
        super().__init__(None, FLAGS | Qt.WindowTransparentForInput if through else FLAGS)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)

    def reveal(self):
        if not self.isVisible():
            protect(self)
            self.show()


class BuddySurface(Surface):
    def __init__(self, owner, screen):
        super().__init__(True)
        self.owner, self.monitor = owner, screen
        self.setGeometry(screen.geometry())
        self.dirty = QRect()

    def step(self):
        o = self.owner
        offset = self.geometry().topLeft()
        area = QRect()
        for point in [o.pos] + o.trail:
            area |= QRect(point.toPoint()-offset-QPoint(28, 28), QSizeBuddy)
        if o.word != "idle":
            area |= QRect(o.pos.toPoint()-offset-QPoint(145,50),QSize(300,148))
        area &= self.rect()
        if area.isEmpty() and not o.flight:
            self.hide()
        elif not area.isEmpty():
            self.reveal()
        self.update(area | self.dirty)
        self.dirty = area

    def paintEvent(self, event):
        o = self.owner
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.translate(-self.geometry().topLeft())
        p.setPen(Qt.NoPen)
        for i, pt in enumerate(o.trail):
            color = QColor(o.d.theme.p.canopy)
            color.setAlpha(max(4, 130-10*i))
            p.setBrush(color)
            p.drawEllipse(pt, 4-i*.25, 4-i*.25)
        p.translate(o.pos)
        if o.word!="idle" and not o.flight:
            p.save()
            t = o.d.theme
            phase = 0 if t.reduce else time.monotonic()*math.tau
            if o.word in ("listening","thinking","working","done"):
                ring = QColor(t.dot(o.word))
                ring.setAlpha(128)
                p.setPen(QPen(ring,1.6))
                p.setBrush(Qt.NoBrush)
                radius = 13+3*math.sin(phase)
                p.drawEllipse(QPointF(13,13),radius,radius)
                if o.word == "listening":
                    p.drawEllipse(QPointF(13,13),radius+5,radius+5)
            width = QFontMetrics(font("label")).horizontalAdvance(WORDS[o.word])+35
            x = min(max(13-width/2,self.geometry().left()-o.pos.x()+3),self.geometry().right()-o.pos.x()-width-3)
            y = 36 if o.pos.y()+70<self.geometry().bottom() else -36
            box(p,QRectF(x,y,width,26),13,t.p.surface,t.ob.line)
            box(p,QRectF(x+10,y+10,6,6),3,t.dot(o.word))
            draw_text(p,QRectF(x+15,y,width-19,26),WORDS[o.word],t.p.ink,"label")
            p.restore()
        if o.flight:
            p.rotate(o.tilt)
        elif not o.d.theme.reduce:
            scale = 1+.045*math.sin(time.monotonic()*math.tau/3.6)
            p.scale(scale, scale)
        p.translate(-3, -3)
        drop(p, o.d.theme, o.word)
        p.end()


from PySide6.QtCore import QSize
QSizeBuddy = QSize(78, 78)


class Mark(Surface):
    def __init__(self, owner, spec, point):
        super().__init__(False)
        self.owner = owner
        self.spec = spec
        self.kind = spec.get("shape", "note")
        screen = QApplication.screenAt(point) or QApplication.primaryScreen()
        g = screen.availableGeometry()
        w, h = int(spec.get("w", 164)), int(spec.get("h", 56))
        if self.kind in ("note", "answer", "text", "label"):
            w = min(330, g.width()-20)
            bounds = QFontMetrics(font("body")).boundingRect(
                QRect(0, 0, w-32, 3000), Qt.TextWordWrap, spec.get("text", ""))
            h = min(340, max(56, bounds.height()+44))
        elif self.kind == "step":
            w = h = 30
        w, h = max(12, min(w, g.width())), max(12, min(h, g.height()))
        x = min(max(g.left(), point.x()), g.right()-w)
        y = min(max(g.top(), point.y()), g.bottom()-h)
        self.setGeometry(x, y, w, h)

    def mousePressEvent(self, event):
        self.owner.dismiss(self)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        t = self.owner.d.theme
        c = t.p.canopy
        if self.kind in ("box", "rect"):
            box(p, r, 7, Qt.NoBrush, c, 3)
        elif self.kind == "arrow":
            p.setPen(QPen(c, 3, Qt.SolidLine, Qt.RoundCap))
            start = QPointF(5, 5)
            end = QPointF(r.width()-5, r.height()-5)
            if self.spec.get("reverse_x"):
                start.setX(end.x())
                end.setX(5)
            if self.spec.get("reverse_y"):
                start.setY(end.y())
                end.setY(5)
            p.drawLine(start, end)
            angle = math.atan2(end.y()-start.y(), end.x()-start.x())
            for sign in (-1, 1):
                a = angle + sign*.55
                p.drawLine(end, end-QPointF(math.cos(a)*12, math.sin(a)*12))
        elif self.kind == "step":
            box(p, r, 15, t.ob.action)
            draw_text(p, r, str(self.spec.get("number", 1)), t.ob.actionText, "headline")
        else:
            box(p, r, 12, t.p.surface, t.ob.line)
            draw_text(p, QRectF(14, 6, r.width()-28, 18),
                      "Answer" if self.kind == "answer" else "Note", t.ob.accentText, "label",
                      align=Qt.AlignLeft | Qt.AlignVCenter)
            draw_text(p, QRectF(r.width()-26, 5, 18, 18), "×", t.p.ink2)
            draw_text(p, r.adjusted(14, 26, -14, -10), self.spec.get("text", ""),
                      t.p.ink, align=Qt.AlignTop | Qt.AlignLeft | Qt.TextWordWrap)
        p.end()


class Overlay:
    def __init__(self, desk):
        self.d = desk
        self.surfaces, self.marks, self.trail = [], [], []
        self.pos = QPointF(QCursor.pos()+QPoint(24,20))
        self.word = "idle"
        self.until = 0
        self.flight = None
        self.tilt = 0
        self.token = None
        self.esc = False
        self.timer = QTimer(desk, interval=16, timerType=Qt.PreciseTimer, timeout=self.step)
        if not desk.preview:
            app = QApplication.instance()
            app.screenAdded.connect(self.rebuild)
            app.screenRemoved.connect(self.rebuild)
            self.rebuild()
            self.timer.start()

    def rebuild(self, *_):
        for surface in self.surfaces:
            surface.close()
            surface.deleteLater()
        self.surfaces = [BuddySurface(self, s) for s in QApplication.screens()]
        for surface in self.surfaces:
            surface.monitor.geometryChanged.connect(surface.setGeometry)

    def state(self, word):
        self.word = word
        self.until = time.monotonic()+1.5 if word in ("done", "error") else 0

    def fly(self, e):
        self.state("working")
        target = logical(e["x"], e["y"])
        self.token = e.get("flight")
        self.anchor_hwnd=ctypes.windll.user32.GetForegroundWindow()
        self.generation=self.d.generation
        if target is None:
            self.d.send(dict(cmd="landed", id=self.token, ok=False))
            self.token = None
            return
        self.flight = Flight(self.pos, target, time.monotonic(), self.d.s.get("pointer_speed","normal"))
        if self.d.theme.reduce or not self.d.s.get("buddy", True):
            self.flight.duration = .001

    def step(self):
        now = time.monotonic()
        if (self.marks or self.flight) and (getattr(self,"anchor_hwnd",None)!=ctypes.windll.user32.GetForegroundWindow()
                or getattr(self,"generation",None)!=self.d.generation):
            self.clear()
        down = bool(ctypes.windll.user32.GetAsyncKeyState(27) & 0x8000)
        if down and not self.esc:
            self.clear()
            if self.d.confirmation:
                self.d.cancel_confirm()
        self.esc = down
        if self.until and now >= self.until:
            self.state("idle")
        if self.flight:
            self.pos = self.flight.at(now)
            self.trail = [self.flight.at(now-.022*i) for i in range(1,13)]
            self.tilt = max(-40, min(40, (self.pos.x()-self.trail[0].x())*.7))
            if now >= self.flight.time+self.flight.duration:
                self.flight = None
                self.trail = []
        elif self.word == "idle" and self.d.s.get("follow", True):
            self.pos = QPointF(QCursor.pos()+QPoint(24,20))
            screen = QApplication.screenAt(QCursor.pos())
            if screen:
                g = screen.geometry()
                self.pos.setX(min(self.pos.x(),g.right()-28))
                self.pos.setY(min(self.pos.y(),g.bottom()-28))
        for surface in self.surfaces:
            if self.d.s.get("buddy", True):
                surface.step()
            else:
                surface.hide()
        if not self.flight and self.token:
            for surface in self.surfaces:
                if surface.isVisible():
                    surface.repaint(surface.dirty)
            self.d.send(dict(cmd="landed", id=self.token, ok=True))
            self.token = None

    def draw(self, spec):
        if spec.get("ev")=="clear":
            self.clear()
            return
        if not self.d.s.get("drawing", True) or self.d.preview:
            return
        pos = QCursor.pos()+QPoint(30, 30)
        if "x" in spec and "y" in spec:
            pt = logical(spec["x"], spec["y"])
            if pt is None:
                return
            pos = pt.toPoint()
            end = logical(spec["x"]+spec.get("w",0),spec["y"]+spec.get("h",0))
            if end is not None:
                spec = dict(spec,w=abs(end.x()-pt.x()),h=abs(end.y()-pt.y()))
        self.anchor_hwnd=ctypes.windll.user32.GetForegroundWindow()
        self.generation=self.d.generation
        mark = Mark(self, spec, pos)
        self.marks.append(mark)
        mark.reveal()
        if len(self.marks)>24:
            self.dismiss(self.marks[0])

    def dismiss(self, mark):
        if mark in self.marks:
            self.marks.remove(mark)
            mark.close()
            mark.deleteLater()

    def clear(self):
        if self.token:
            self.d.send(dict(cmd="landed",id=self.token,ok=False))
        self.token=None
        self.flight=None
        self.trail=[]
        for mark in self.marks[:]:
            self.dismiss(mark)

    def shutdown(self):
        self.timer.stop()
        self.clear()
        for s in self.surfaces:
            s.close()
