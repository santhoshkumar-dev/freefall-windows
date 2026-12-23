"""Free checks of the Freefall window. Run with the desktop Python 3.15. No input, no network."""
import runpy
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
ui = runpy.run_path(str(ROOT / "FreefallDesk.pyw"))
from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import QApplication, QSystemTrayIcon, QWidget
from ffdesk import runtime

app = QApplication([])
shown = []


class Watch(QObject):
    def eventFilter(self, obj, event):
        if event.type() == QEvent.Show and isinstance(obj, QWidget) and obj.isWindow():
            shown.append(type(obj).__name__)
        return False


watch = Watch()
app.installEventFilter(watch)
desk = ui["Desk"](ui["Theme"](False), QSystemTrayIcon(), True)
desk.save = lambda: None
desk.preview = False
desk.active_task, desk.task_kind, desk.t_start = "Click Atlas", "drive", 0
desk.task = type("Process", (), {"poll": lambda self: None, "stdin": None})()
shown.clear()
for event in (dict(ev="phase", phase="Gemini planning"), dict(ev="infer", ms=5), dict(ev="action", line="click", status="ok"),
              dict(ev="verify", p=None, ms=2), dict(ev="result", status="unverified", summary="s", calls=2, actions=1, planned_by="model", total_ms=900)):
    desk.on_event(event)
    app.processEvents()
assert shown == [], f"Progress events opened windows that can take the foreground: {shown}"
assert desk.result[0] == "Not verified"
assert any("2 model calls · 1 input action sent" in step[1] for step in desk.steps), desk.steps
desk.on_event(dict(ev="result", status="blocked", summary="s", calls=0, planned_by="windows", total_ms=9))
assert desk.result[0] == "Blocked"

with tempfile.TemporaryDirectory() as folder:
    log = Path(folder) / "20261222-000000-77-drive.jsonl"
    log.write_text('{"ev":"start"}\n', "utf-8")
    runtime.record_lost_result(77, "drive", 1, False, Path(folder))
    assert '"status": "incomplete"' in log.read_text("utf-8")
print("PASS · no stray windows, honest result labels, lost runs closed")
