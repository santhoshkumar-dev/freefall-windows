"""Freefall for Windows. Start with Python 3.15 or pythonw."""
import ctypes
import importlib.util
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
if __name__ == "__main__" and not {"--watched","--shot","--plain"} & set(sys.argv):
    # This process only watches the real one, and starts it again after a crash.
    from ffdesk.watch import keep
    sys.exit(keep([sys.executable,str(Path(__file__).resolve()),"--watched",*sys.argv[1:]]))
if importlib.util.find_spec("PySide6") is None:
    # The original user installation may have been virtualized by Windows.
    local = Path(os.environ["LOCALAPPDATA"]) / "Packages"
    for package in local.glob("Claude_*/LocalCache/Roaming/Python/Python315/site-packages/PySide6"):
        if (package/"QtCore.pyd").is_file() or any(package.glob("QtCore*.pyd")):
            sys.path.append(str(package.parent))
            break

from ffdesk.runtime import HotkeyFilter, user32
from ffdesk.theme import Theme, protect
from ffdesk.common import icon, stylesheet
from ffdesk.popover import Desk
from ffdesk.watch import WAS, record, tell
from PySide6.QtCore import QTimer, Qt, QEvent, QObject
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget


class Guard(QObject):
    def eventFilter(self, obj, event):
        if event.type()==QEvent.Show and isinstance(obj,QWidget) and obj.isWindow():
            try:
                protect(obj)
            except RuntimeError:
                obj.hide()
                return True
        return False


def main():
    shot = "--shot" in sys.argv
    if not shot:
        ctypes.windll.kernel32.CreateMutexW.restype = ctypes.c_void_p
        mutex = ctypes.windll.kernel32.CreateMutexW(None,False,"FreefallDeskSingleton")
        running = ctypes.windll.kernel32.GetLastError()==183
        ctypes.windll.kernel32.CreateEventW.restype = ctypes.c_void_p
        knock = ctypes.c_void_p(ctypes.windll.kernel32.CreateEventW(None,False,False,"FreefallDeskShow"))
        if running:
            ctypes.windll.kernel32.SetEvent(knock)      # the one that runs shows itself: nobody has to close a message
            return 0
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    if shot:
        from ffdesk.shots import capture
        capture()
        return 0
    guard = Guard(app)
    app.installEventFilter(guard)
    t = Theme()
    app.setStyleSheet(stylesheet(t))
    app.setWindowIcon(icon(t))
    tray = QSystemTrayIcon(icon(t))
    desk = Desk(t,tray)
    menu=QMenu()
    for title,fn in [("Show / hide    Ctrl+Alt+F",desk.toggle_panel),
                     ("Float / dock",desk.float_toggle),("Settings",desk.open_settings),
                     ("History",lambda:desk.open_history()),("Stop task",desk.stop_task),
                     ("Emergency stop    Ctrl+Alt+X",desk.emergency_stop),("Quit Freefall",desk.quit)]:
        menu.addAction(title,fn)
    tray.setContextMenu(menu)
    tray.setToolTip("Freefall")
    tray.activated.connect(lambda why: desk.toggle_panel() if why==QSystemTrayIcon.Trigger else None)
    filt=HotkeyFilter(desk.on_hotkey)
    app.installNativeEventFilter(filt)
    for hid,vk in ((1,desk.s.get("talk_key",32)),(2,ord("F")),(3,ord("X"))):
        if not user32.RegisterHotKey(None,hid,0x4003,vk):
            if hid==1:
                alternative = next((key for key in map(ord,"JVMGT") if key!=vk and
                                    user32.RegisterHotKey(None,1,0x4003,key)),None)
                if alternative is not None:
                    desk.s["talk_key"] = alternative
                    desk.save()
                    desk.controls()
                    continue
                desk.talk_unavailable = True
                desk.controls()
            title = {1:"Push to talk",2:"Ctrl+Alt+F",3:"Emergency stop (Ctrl+Alt+X)"}[hid]
            desk.note(f"{title} is already in use.", "err")
            if hid==3:
                desk.emergency_unavailable = True       # a task needs another way to stop it: see `stoppable`
                desk.controls()
    def shortcut():
        """The other program may have let go of it."""
        if desk.emergency_unavailable and user32.RegisterHotKey(None,3,0x4003,ord("X")):
            desk.emergency_unavailable = False
            desk.controls()
    again = QTimer(interval=30000,timeout=shortcut)
    again.start()
    def knocked():
        if ctypes.windll.kernel32.WaitForSingleObject(knock,0)==0:
            desk.show()
            if desk.listener.asleep:
                desk.listener.wake()
            desk.listener.tell("I am already running, and I am listening." if desk.listener.active else "I am already running.")
    door = QTimer(interval=500,timeout=knocked)
    door.start()
    life = QTimer(interval=2000,timeout=lambda:(tell("alive"),tell("doing "+desk.plan.doing())))
    tell("alive")
    life.start()
    if not desk.s.get("onboarded"):
        if not desk.setup.first():
            desk.overlay.shutdown()
            return 0
    tray.show()
    desk.show()
    desk.entry.setFocus()
    if desk.s.get("autoload",True) and desk.s.get("cloud_mode") != "Cloud":
        QTimer.singleShot(200,desk.start_services)
    desk.listener.keep = True
    QTimer.singleShot(600,desk.listener.prepare)
    desk.keep_spare = True
    QTimer.singleShot(900,desk.ready_host)
    if desk.continuous_enabled() and (desk.s.get("gemini_live_start") or WAS in os.environ):
        QTimer.singleShot(250,lambda: None if desk.listener.active or desk.listener.wanted or not desk.continuous_enabled() else desk.listener.toggle())
    if was := os.environ.pop(WAS,None):
        desk.back_again(was)
    if os.getenv("FFDESK_SNAP"):
        QTimer.singleShot(1800,lambda:desk.grab().save(os.environ["FFDESK_SNAP"]))
    code = app.exec()
    for hid in (1,2,3):
        user32.UnregisterHotKey(None,hid)
    return code


if __name__ == "__main__":
    sys.exit(main())
