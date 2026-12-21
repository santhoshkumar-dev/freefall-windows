"""No live input. Exercise the real screens, using in-process signals and fake tasks."""
import runpy
import time
import unittest
import sys
from pathlib import Path
from unittest.mock import patch
root=Path(__file__).resolve().parents[1]
runpy.run_path(str(root/"FreefallNext.pyw"),run_name="desk_test")
from ffdesk.popover import Desk
from ffdesk.theme import Theme
from ffdesk.overlay import Flight
from ffdesk.pages import History, Settings, Onboarding
from ffdesk.runtime import DriveConsent
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QApplication, QSystemTrayIcon


class DeskTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication([])

    def setUp(self):
        self.tray=QSystemTrayIcon()
        self.d=Desk(Theme(False),self.tray,True)
        self.d.ready=True
        self.d.s["allow_drive"]=True

    def tearDown(self):
        self.d.timer.stop()
        self.d.deleteLater()

    def test_questions(self):
        d=self.d
        d.mode_btns["view"].setChecked(True)
        d.mode_changed()
        sent=[]
        with patch.object(d,"can_run",return_value=True),patch.object(d,"run_host",side_effect=lambda task,mode:sent.append(task)):
            d.run("Find the entry")
            d.on_event(dict(ev="result",status="asked",summary="Which one?"))
            d.run("Jev")
            self.assertIn("Find the entry",sent[-1])
            self.assertIn("Which one?",sent[-1])
            self.assertIn("Jev",sent[-1])
            self.assertIsNone(d.pending_q)
            self.assertEqual(d.active_task,"Find the entry")

    def test_confirm_fails_closed(self):
        d=self.d
        d.task=object()
        with patch.object(d,"send") as send:
            d.ask_confirm(dict(id="action-1"))
            d.decide(True)
            self.assertFalse(send.call_args.args[0]["ok"])
            d.ask_confirm(dict(id="action-2"))
            d.deadline=time.monotonic()-.1
            d.tick()
            self.assertEqual(send.call_args.args[0],dict(cmd="confirm",id="action-2",ok=False))
            d.decide(True)
            self.assertEqual(send.call_count,2)

    def test_consent(self):
        d=self.d
        d.drive_ok=True
        d.mode_btns["view"].setChecked(True)
        d.mode_changed()
        self.assertFalse(d.drive_ok)
        c=DriveConsent(d)
        c.accept()
        self.assertFalse(c.result())

    def test_result(self):
        d=self.d
        d.task_kind="drive"
        d.on_event(dict(ev="result",status="done",summary="Finished."))
        self.assertEqual(d.result[0],"Done")
        d.on_event(dict(ev="result",status="done",summary="Checked.",verified_p=.93))
        self.assertEqual(d.result[0],"Done (verified)")
        d.on_event(dict(ev="result",status="unverified",summary="Check."))
        self.assertEqual(d.result[0],"Not verified")

    def test_flight(self):
        f=Flight(QPointF(-400,300),QPointF(500,300),10)
        self.assertEqual(f.at(10),f.start)
        self.assertLess(f.at(10.5).y(),300)
        self.assertEqual(f.at(11.2),f.end)

    def test_pages(self):
        d=self.d
        w=Onboarding(d)
        for i in range(5):
            w.page(i)
        w.practice.demo()
        w.practice.advance()
        w.practice.advance()
        self.assertTrue(w.practice.people.item(1).isHidden())
        h=History(d)
        h.find.setText("Notepad")
        self.assertEqual(h.list.count(),1)
        s=Settings(d)
        for i in range(len(s.names)):
            s.nav.setCurrentRow(i)
        self.assertEqual(d.width(),360)


if __name__=="__main__":
    unittest.main(verbosity=2)
