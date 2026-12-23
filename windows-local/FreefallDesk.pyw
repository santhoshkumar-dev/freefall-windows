"""Freefall for Windows. Start with Python 3.15 or pythonw."""
import ctypes
import importlib.util
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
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
from ffdesk.pages import Onboarding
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
        if ctypes.windll.kernel32.GetLastError()==183:
            user32.MessageBoxW(None,"Freefall is already running in the tray.","Freefall",0x40)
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
                desk.mode_btns["view"].setChecked(True)
                desk.emergency_unavailable = True
                desk.mode_changed()
    if not desk.s.get("onboarded"):
        if not Onboarding(desk).exec():
            desk.overlay.shutdown()
            return 0
    tray.show()
    desk.show()
    desk.entry.setFocus()
    if desk.s.get("autoload",True) and desk.s.get("cloud_mode") != "Cloud":
        QTimer.singleShot(200,desk.start_services)
    if desk.continuous_enabled() and desk.s.get("cloud_provider")=="gemini" and desk.s.get("gemini_live_start") and not getattr(desk,"emergency_unavailable",False):
        QTimer.singleShot(250,lambda: None if desk.listener.active or not desk.continuous_enabled() else desk.listener.toggle())
    if os.getenv("FFDESK_SNAP"):
        QTimer.singleShot(1800,lambda:desk.grab().save(os.environ["FFDESK_SNAP"]))
    code = app.exec()
    for hid in (1,2,3):
        user32.UnregisterHotKey(None,hid)
    return code


if __name__ == "__main__":
    sys.exit(main())
