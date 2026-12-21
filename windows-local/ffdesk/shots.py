"""Deterministic local widget captures. No desktop pixels or live task data."""
from pathlib import Path
from PySide6.QtWidgets import QApplication, QSystemTrayIcon
from PySide6.QtGui import QImage, QPainter, QColor
from PySide6.QtCore import Qt, QRectF, QPoint
from .popover import Desk
from .pages import Settings, Onboarding, History
from .runtime import DriveConsent
from .theme import Theme, protect
from .common import drop, ROOT
from .overlay import Mark


def capture():
    import time
    out = ROOT / "shots" / ("integration-"+time.strftime("%Y%m%d-%H%M%S"))
    out.mkdir(parents=True)
    for dark in (False,True):
        suffix = "dark" if dark else "light"
        def save(name, widget):
            if isinstance(widget,QImage):
                img = widget
            else:
                protect(widget)
                widget.ensurePolished()
                QApplication.processEvents()
                img = widget.grab().toImage()
            img.setDevicePixelRatio(1)
            if not img.save(str(out/f"{name}-{suffix}.png")):
                raise IOError(name)
            if dark:
                left = QImage(str(out/f"{name}-light.png"))
                pair = QImage(left.width()+img.width()+36, max(left.height(),img.height())+24,QImage.Format_RGB32)
                pair.fill(QColor("#969BA5"))
                p=QPainter(pair)
                p.drawImage(12,12,left)
                p.drawImage(left.width()+24,12,img)
                p.end()
                pair.save(str(out/f"{name}.png"))
        t = Theme(dark)
        tray = QSystemTrayIcon()
        d = Desk(t,tray,True)
        d.s.update(private=False,allow_drive=True)
        d.mode_btns["drive"].setChecked(True)
        d.mode_changed()
        save("offline",d)
        d.ready=True
        d.loaded_model="fast"
        d.controls()
        save("popover",d)
        for mode in ("view","background","drive"):
            d.mode_btns[mode].setChecked(True)
            d.mode_changed()
            save(mode,d)
        d.begin_task("Search the directory for Jev")
        d.resize(360,552)
        d.steps=[("done","Clicked the search field","0.4 s"),("done","Typed Jev","0.7 s"),
                 ("active","Press Search",""),("todo","Check the result","")]
        d.render()
        save("steps",d)
        for key, title, msg in [("answer","Answer","One result found. Jev Lindqvist is in the directory."),
                                ("question","Freefall asks","Which directory should I search?"),
                                ("error","What happened","The target window closed. Reopen it and try again."),
                                ("verified","Done (verified)","Found Jev Lindqvist in the directory.")]:
            d.result=(title,msg)
            d.render()
            save(key,d)
        d.result = None
        d.render()
        d.ask_confirm(dict(summary="Send the selected message?",reason="Sending requires your approval.",app="Mail"))
        save("confirmation",d)
        d.cancel_confirm()
        save("consent",DriveConsent(d))
        from Approve import Approval
        approval=Approval("Mail", "Send the selected message?",15)
        save("background-approval",approval)
        approval.timer.stop()
        save("sensitive",d.sensitive_prompt())
        save("drive-pill",d.pill)
        save("history",History(d))
        settings = Settings(d)
        for i,n in enumerate(settings.names):
            settings.nav.setCurrentRow(i)
            save("settings-"+n.lower(),settings)
        setup = Onboarding(d)
        for i in range(5):
            setup.page(i)
            save("setup-"+str(i+1),setup)
        setup.practice.demo()
        setup.practice.advance()
        setup.practice.advance()
        save("practice-result",setup)
        image = QImage(540,268,QImage.Format_RGB32)
        image.fill(t.p.surface)
        p = QPainter(image)
        for i,state in enumerate(("idle","listening","working","waiting","paused","error","done")):
            p.save()
            p.translate(14+68*i,8)
            drop(p,t,state,44)
            p.restore()
        for key, x,y,w,h in [("box",14,78,128,64),("arrow",38,158,104,48),("step",146,205,30,30),
                             ("note",192,166,0,0),("answer",192,72,0,0)]:
            mark=Mark(d.overlay,dict(shape=key,text="Jev Lindqvist" if key=="answer" else "Select the search field",w=w,h=h),QPoint(x,y))
            protect(mark)
            p.drawPixmap(x,y,mark.grab())
        p.end()
        save("overlay",image)
        d.timer.stop()
        d.deleteLater()
    print(out)
