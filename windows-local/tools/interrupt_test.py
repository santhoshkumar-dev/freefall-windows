"""Isolated session tests. No recording, playback, input injection or service calls."""
import sys,runpy,unittest
from pathlib import Path
from unittest.mock import Mock,patch
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
runpy.run_path(str(root/"FreefallDesk.pyw"),run_name="voice_check")
from ffdesk.popover import Desk
from ffdesk.theme import Theme
from ffdesk.handsfree import correction
from PySide6.QtWidgets import QApplication,QSystemTrayIcon

class Interrupt(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication([])

    def setUp(self):
        self.d=d=Desk(Theme(False),QSystemTrayIcon(),True)
        d.ready=True
        d.run=Mock()
        self.s=s=d.handsfree
        s.mic=Mock()
        s.noise=70
        s.schedule=Mock()
        s.panel.present=Mock()
        d.send=Mock()

    def tearDown(self):
        self.s.off()
        self.d.timer.stop()
        self.d.deleteLater()

    def speak(self):
        self.s.mic.read.return_value=bytearray(b"\x00\x10"*4800+bytes(19200))
        self.s.tick()
        self.assertTrue(self.s.final)

    def test_interrupt(self):
        d,s=self.d,self.s
        d.task=Mock()
        d.task_kind="drive"
        s.previous="Search for tennis"
        self.speak()
        d.send.assert_called_once_with({"cmd":"stop"})
        d.on_event({"ev":"result","status":"done","summary":"old answer"})
        self.assertNotIn("old answer",str(s.panel.present.call_args_list))
        s.receive(s.epoch,True,"No, basketball instead.","")
        d.run.assert_not_called()
        d.on_task_done(0)
        self.app.processEvents()
        d.run.assert_called_once_with("Search for basketball")

    def test_rapid_correction(self):
        self.speak()
        stale=self.s.epoch
        self.speak()
        self.s.receive(stale,True,"old","")
        self.s.receive(self.s.epoch,True,"Open Wikipedia","")
        self.d.run.assert_called_once_with("Open Wikipedia")

    def test_stop(self):
        self.speak()
        self.s.receive(self.s.epoch,True,"Stop!","")
        self.d.run.assert_not_called()
        self.assertTrue(self.s.mic)

    def test_partial(self):
        self.speak()
        self.s.receive(self.s.epoch,False,"open","")
        self.d.run.assert_not_called()

    def test_confirmation_binding(self):
        d,s=self.d,self.s
        d.confirmation={"id":"one"}
        d.decide=Mock()
        self.speak()
        d.confirmation={"id":"two"}
        s.receive(s.epoch,True,"Freefall approve this action","")
        d.decide.assert_not_called()

if __name__=="__main__":unittest.main(verbosity=2)
