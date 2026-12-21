"""Non-activating, click-through caption for hands-free feedback."""
from PySide6.QtCore import Qt,QRectF,QPointF,QTimer
from PySide6.QtGui import QPainter,QColor,QPen,QCursor,QFont,QFontMetrics
from PySide6.QtWidgets import QApplication,QWidget
from .theme import protect


class Caption(QWidget):
    def __init__(self):
        super().__init__(None,Qt.Tool|Qt.FramelessWindowHint|Qt.WindowStaysOnTopHint|
                         Qt.WindowDoesNotAcceptFocus|Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.face=QFont("Segoe UI Variable")
        self.face.setPixelSize(15)
        self.lines=[]
        self.anchor=None
        self.dismiss=QTimer(self,singleShot=True,timeout=self.clear)

    def clear(self):
        self.dismiss.stop()
        self.hide()
        self.anchor=None

    def present(self,text,finished=False):
        text=" ".join(text.split())
        if not text:
            return
        self.dismiss.stop()
        if self.anchor is None:
            self.anchor=QCursor.pos()
        screen=QApplication.screenAt(self.anchor) or QApplication.primaryScreen()
        area=screen.availableGeometry()
        metrics=QFontMetrics(self.face)
        maximum=min(406,area.width()-84)
        lines=[]
        while text and len(lines)<7:
            n=min(len(text),100)
            while n>1 and metrics.horizontalAdvance(text[:n])>maximum:
                n-=1
            if n<len(text):
                if len(lines)==6:
                    lines.append(metrics.elidedText(text,Qt.ElideRight,maximum))
                    break
                gap=text.rfind(" ",0,n+1)
                if gap>0:
                    n=gap
            lines.append(text[:n])
            text=text[n:].lstrip()
        self.lines=lines
        width=max(metrics.horizontalAdvance(s) for s in lines)+48
        height=metrics.height()*len(lines)+26
        x=self.anchor.x()-width-14
        y=self.anchor.y()-height-12
        if x<area.left()+6:
            x=self.anchor.x()+12
        if y<area.top()+6:
            y=self.anchor.y()+24
        self.setGeometry(max(area.left()+6,min(x,area.right()-width-6)),
                         max(area.top()+6,min(y,area.bottom()-height-6)),width,height)
        if not self.isVisible():
            protect(self)
            self.show()
        self.update()
        if finished:
            self.dismiss.start(7000+len(lines)*1500)  # short-lived: the next request clears it anyway

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        panel=QRectF(5,4,self.width()-18,self.height()-11)
        p.setPen(Qt.NoPen)
        for i in range(4,0,-1):
            p.setBrush(QColor(17,32,44,7))
            p.drawRoundedRect(panel.adjusted(-i,-i+2,i,i+2),11+i,11+i)
        p.setBrush(QColor(238,243,247,245))
        p.setPen(QPen(QColor(255,255,255,210),1))
        p.drawRoundedRect(panel,11,11)
        p.setFont(self.face)
        p.setPen(QColor("#202b35"))
        fm=QFontMetrics(self.face)
        for i,line in enumerate(self.lines):
            p.drawText(QPointF(17,11+fm.ascent()+i*fm.height()),line)
        p.setBrush(QColor("#101519"))
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(panel.right(),panel.center().y()),6,6)
        p.end()
