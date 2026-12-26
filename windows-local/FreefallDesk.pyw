"""Freefall for Windows. Start with Python 3.15 or pythonw."""

import ctypes
import importlib.util
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
if __name__ == "__main__" and not {"--watched", "--plain"} & set(sys.argv):
    # This process only watches the real one, and starts it again after a crash.
    from ffdesk.watch import keep

    sys.exit(keep([sys.executable, str(Path(__file__).resolve()), "--watched", *sys.argv[1:]]))
if importlib.util.find_spec("PySide6") is None:
    # The original user installation may have been virtualized by Windows.
    local = Path(os.environ["LOCALAPPDATA"]) / "Packages"
    for package in local.glob("Claude_*/LocalCache/Roaming/Python/Python315/site-packages/PySide6"):
        if (package / "QtCore.pyd").is_file() or any(package.glob("QtCore*.pyd")):
            sys.path.append(str(package.parent))
            break

from ffdesk.runtime import HotkeyFilter, user32
from ffdesk.theme import Theme, protect
from ffdesk.common import icon
from ffdesk.desk import Desk
from ffdesk.watch import WAS, tell
from PySide6.QtCore import QTimer, QEvent, QObject
from PySide6.QtWidgets import QApplication, QSystemTrayIcon, QWidget


class Guard(QObject):
    def eventFilter(self, obj, event):
        """No window of Freefall is in a picture of the screen, neither in its own ones nor in those of others."""
        if event.type() == QEvent.Show and isinstance(obj, QWidget) and obj.isWindow():
            try:
                protect(obj)
            except RuntimeError:
                pass  # while the PC is locked Windows refuses that. status.py tries it again for what stays on the screen
        return False


def main():
    ctypes.windll.kernel32.CreateMutexW.restype = ctypes.c_void_p
    ctypes.windll.kernel32.CreateMutexW(None, False, "FreefallDeskSingleton")  # held until this process ends
    running = ctypes.windll.kernel32.GetLastError() == 183
    ctypes.windll.kernel32.CreateEventW.restype = ctypes.c_void_p
    knock = ctypes.c_void_p(ctypes.windll.kernel32.CreateEventW(None, False, False, "FreefallDeskShow"))
    if running:
        ctypes.windll.kernel32.SetEvent(knock)  # the one that runs shows itself: nobody has to close a message
        return 0
    app = QApplication(sys.argv)
    app.setApplicationName(
        "Freefall"
    )  # else a window without a title is called like the program that runs this: pythonw
    app.setQuitOnLastWindowClosed(False)
    guard = Guard(app)
    app.installEventFilter(guard)
    t = Theme()
    app.setWindowIcon(icon(t))
    tray = QSystemTrayIcon(icon(t))
    desk = Desk(t, tray)
    desk.journal.begin()
    tray.setContextMenu(desk.menu)
    tray.setToolTip("Freefall")
    tray.activated.connect(lambda why: desk.type_something() if why == QSystemTrayIcon.Trigger else None)
    filt = HotkeyFilter(desk.on_hotkey)
    app.installNativeEventFilter(filt)
    taken = []
    for hid, vk in ((1, desk.s.get("talk_key", 32)), (2, ord("F")), (3, ord("X"))):
        if not user32.RegisterHotKey(None, hid, 0x4003, vk):
            if hid == 1:
                alternative = next(
                    (key for key in map(ord, "JVMGT") if key != vk and user32.RegisterHotKey(None, 1, 0x4003, key)),
                    None,
                )
                if alternative is not None:
                    desk.s["talk_key"] = alternative
                    desk.save()
                    continue
            desk.log(
                {1: "The shortcut for the microphone", 2: "Ctrl+Alt+F", 3: "Ctrl+Alt+X"}[hid]
                + " belongs to another program."
            )
            if hid == 3:
                taken.append(hid)  # the round button, “stop” and Esc twice still stop everything

    def shortcut():
        """The other program may have let go of it."""
        if taken and user32.RegisterHotKey(None, 3, 0x4003, ord("X")):
            taken.clear()

    again = QTimer(interval=30000, timeout=shortcut)
    again.start()

    def knocked():
        if ctypes.windll.kernel32.WaitForSingleObject(knock, 0) == 0:
            if desk.listener.asleep:
                desk.listener.wake()
            desk.type_something()

    door = QTimer(interval=500, timeout=knocked)
    door.start()
    life = QTimer(interval=2000, timeout=lambda: (tell("alive"), tell("doing " + desk.plan.doing())))
    tell("alive")
    life.start()
    if not desk.s.get("onboarded"):
        if not desk.setup.first():
            desk.overlay.shutdown()
            return 0
    tray.show()
    desk.pill.arrange()
    desk.listener.keep = True
    QTimer.singleShot(600, desk.listener.prepare)
    desk.keep_spare = True
    QTimer.singleShot(900, desk.ready_host)
    QTimer.singleShot(1200, desk.plan.agent.warm)  # Codex, the agent
    if desk.continuous_enabled() and (desk.s.get("gemini_live_start") or WAS in os.environ):
        QTimer.singleShot(
            250,
            lambda: (
                None
                if desk.listener.active or desk.listener.wanted or not desk.continuous_enabled()
                else desk.listener.toggle()
            ),
        )
    if was := os.environ.pop(WAS, None):
        desk.back_again(was)
    code = app.exec()
    for hid in (1, 2, 3):
        user32.UnregisterHotKey(None, hid)
    return code


if __name__ == "__main__":
    sys.exit(main())
