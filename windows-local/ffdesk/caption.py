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
        self.tune()
        self.lines=[]
        self.text=self.left=""          # what is shown, and what of it did not fit
        self.waits=""                   # an open question
        self.anchor=None
        self.dismiss=QTimer(self,singleShot=True,timeout=self.clear)

    def tune(self,size=15,place="pointer"):
        """How large, and where: "pointer", "top" or "bottom"."""
        self.face.setPixelSize(size)
        self.place=place

    def clear(self):
        self.dismiss.stop()
        self.hide()
        self.anchor=None

    def stay(self,question):
        """An open question stays on the screen until it is answered. Something else may take its place for a moment."""
        question=" ".join(question.split())
        if question:
            if not self.isVisible():
                self.present(question)
            elif self.text==question:
                self.dismiss.stop()
        elif self.waits and self.text==self.waits and self.isVisible():
            self.dismiss.start(1200)
        self.waits=question

    def present(self,text,finished=False):
        """A text, or a list of many lines that stays for a minute."""
        many=not isinstance(text,str)
        texts=[" ".join(line.split()) for line in (text if many else [text])]
        if not any(texts):
            return
        self.dismiss.stop()
        if self.anchor is None:
            self.anchor=QCursor.pos()
        screen=QApplication.screenAt(self.anchor) or QApplication.primaryScreen()
        area=screen.availableGeometry()
        metrics=QFontMetrics(self.face)
        self.text,self.left="\n".join(texts),""
        # Answers are read, not heard: a long one gets more room, and stays until it can be read.
        maximum=min((600 if len(self.text)>260 else 406)*self.face.pixelSize()//15,area.width()-84)
        most=max(1,min(40 if many else 18,(area.height()-60)//metrics.height()))
        lines=[]
        for text in texts:
            while text and len(lines)<most:
                n=min(len(text),160)
                while n>1 and metrics.horizontalAdvance(text[:n])>maximum:
                    n-=1
                if n<len(text):
                    gap=text.rfind(" ",0,n+1)
                    if len(lines)==most-1:
                        lines.append(metrics.elidedText(text,Qt.ElideRight,maximum))
                        self.left="" if many else text[max(gap,1):].strip()
                        break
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
        if self.place!="pointer":
            x=area.center().x()-width//2
            y=area.top()+66 if self.place=="top" else area.bottom()-height-20
        self.setGeometry(max(area.left()+6,min(x,area.right()-width-6)),
                         max(area.top()+6,min(y,area.bottom()-height-6)),width,height)
        if not self.isVisible():
            protect(self)
            self.show()
        self.update()
        if finished:
            self.dismiss.start(60000 if many else 6000+len(lines)*2300)  # the next request clears it anyway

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
