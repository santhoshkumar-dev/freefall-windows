"""Exercise the actual Qt controls with synthetic targets. No desktop input or inference."""
from pathlib import Path
from unittest.mock import patch
import runpy
import sys
import time

root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
ui = runpy.run_path(str(root/"FreefallDesk.pyw"))
from ffdesk import runtime, pages, common
from ffdrive import winutil, cloud
from PySide6.QtWidgets import QApplication, QSystemTrayIcon, QComboBox, QPushButton

app=QApplication([])
theme=ui["Theme"](False)
tray=QSystemTrayIcon()
d=ui["Desk"](theme,tray,True)
d.s.update(cloud_mode="Cloud",cloud_provider="gemini",cloud_models={"gemini":"gemini-helium"},
           gemini_direct_tasks=True,gemini_auto_drive=True,gemini_auto_voice=True,allow_drive=True,private=False,redact_typing=False,
           foundry_direct_tasks=False,openai_direct_tasks=False,benchmark_planner=False)     # not the choices of this PC
d.save=lambda:None
d.s["voice_replies"]=False      # tests stay silent
d.track_foreground=lambda:None
d._wire()
d.preview=False
d.prev_fg=42


def settle(until=lambda:False,seconds=.6):
    end=time.monotonic()+seconds
    while time.monotonic()<end and not until():
        app.processEvents()
        time.sleep(.002)
    app.processEvents()


def ended():
    """The stand-in task process is over."""
    d.task=None
    d.on_task_done(0)
    settle(seconds=.02)


w=winutil.Window(42,"Test","fixture",218,"notepad.exe",(0,0,900,600))
with (patch.object(runtime.user32,"IsWindow",return_value=True),patch.object(winutil,"info",return_value=w),
      patch.object(winutil,"foreground",return_value=w),patch.object(winutil,"protected_reason",return_value=None),
      patch.object(winutil,"input_desktop",return_value="Default"),patch.object(cloud,"credential",return_value="fixture"),
      patch.object(d,"run_host") as drive,patch.object(d,"run_cloud_job") as ask,
      patch.object(common.Sheet,"exec",return_value=0) as review,patch.object(runtime.DriveConsent,"exec",return_value=1) as consent):
    d.mode_btns["drive"].click()
    d.entry.setText("Open Paint")
    d.run_btn.click()
    drive.assert_called_once()
    assert "mspaint.exe" in drive.call_args.kwargs["cloud"][3]
    assert d.drive_ok
    consent.assert_not_called()
    ended()
    d.benchmark.click()
    assert d.benchmark.isChecked()==d.s["benchmark_planner"] and not d.plan.enabled()   # the benchmark plans by itself
    d.benchmark.click()
    assert d.plan.enabled()
    d.task=object()
    d.task_kind="cloud"
    d.finish_cloud(d.task,d.generation,{"kind":"voice","transcribe_only":True},({"transcript":"Open Calculator"},42))
    assert drive.call_count==2 and drive.call_args.args[0]=="Open Calculator"
    consent.assert_not_called()
    ended()
    d.task=object()
    d.task_kind="cloud"
    with patch.object(d,"on_task_done") as stale:
        d.finish_cloud(d.task,d.generation-1,{"kind":"voice","transcribe_only":True},({"transcript":"Open Calculator"},42))
        stale.assert_called_once()
    assert drive.call_count==2
    d.task=None
    d.task_kind=""
    d.dismiss()
    from ffdesk import continuous
    d.s.update(gemini_continuous=True,gemini_send_voice_on_finish=True)
    session=d.listener
    with (patch.object(continuous,"Microphone") as microphone,patch.object(continuous,"QProcess") as worker,
          patch.object(d.pill,"show"),patch.object(d.handsfree.panel,"present"),
          patch.object(d.plan.model,"warm"),patch.object(d.plan.model,"ask",return_value=("drop\napp Calculator",{})) as model,
          patch("ffdesk.plan.surroundings",return_value=("Notepad",[])),patch.object(d,"stop_task") as cancel):
        d.mic.click()
        assert session.active
        session.handle({"event":"ready"})
        microphone.return_value.read.return_value=bytes(3200)
        worker.return_value.write.return_value=3200
        worker.return_value.bytesToWrite.return_value=0
        session.pump()
        worker.return_value.write.assert_called()
        session.handle({"event":"partial","text":"Open"})
        assert drive.call_count==2
        session.handle({"event":"final","text":"Open Paint"})
        assert drive.call_count==3
        d.task=object()
        session.handle({"event":"partial","text":"Actually"})
        cancel.assert_not_called()               # half a phrase never stops a task
        session.handle({"event":"final","text":"Actually Calculator"})
        settle(lambda:cancel.called)
        cancel.assert_called_once_with(voice=True)
        assert drive.call_count==3 and model.call_count==1
        ended()
        assert drive.call_count==4 and drive.call_args.args[0].lower()=="open calculator"
        assert session.active
        session.handle({"event":"final","text":"stop"})
        assert session.active and drive.call_count==4
        session.handle({"event":"final","text":"stop listening"})
        assert not session.active
        microphone.return_value.close.assert_called_once()
        session.handle({"event":"final","text":"Open Paint"})
        assert drive.call_count==4
        ended()
        d.ptt_down()
        assert session.active
        d.ptt_down()
        assert not session.active
    # Real Windows child process and pipe, synthetic input only.
    from PySide6.QtCore import QProcess, QEventLoop, QTimer
    class PipeFixture(QProcess):
        def start(self,exe,args):
            super().start(exe,["-I","-B","-c",fixture])
    fixture="""import sys,json
print(json.dumps(dict(event='ready')),flush=True)
for command in ('Open Paint','Open Calculator','Stop listening'):
    assert sys.stdin.buffer.read(3200)==bytes(3200)
    print(json.dumps(dict(event='final',text=command)),flush=True)
sys.stdin.buffer.read()
"""
    loop=QEventLoop()
    with (patch.object(continuous,"Microphone") as microphone,patch.object(continuous,"QProcess",PipeFixture),
          patch.object(d.pill,"show"),patch.object(d.handsfree.panel,"present"),patch.object(d.plan.model,"warm")):
        microphone.return_value.read.return_value=bytes(3200)
        microphone.return_value.close.side_effect=loop.quit
        d.mic.click()
        QTimer.singleShot(6000,loop.quit)
        loop.exec()
        assert not session.active and drive.call_count==6,(session.active,drive.call_count,d.result)
        assert drive.call_args.args[0]=="Open Calculator"
        microphone.return_value.close.assert_called_once()
    ended()
    print("PASS Qt process pipe, consecutive commands and spoken mic shutdown")
    d.dismiss()
    d.mode_btns["view"].click()
    d.share.click()
    d.entry.setText("Explain this window")
    d.entry.returnPressed.emit()
    assert ask.call_args.args[0]["kind"]=="window"
    assert not d.share.isChecked()
    d.entry.setText("Quick question")
    d.run_btn.click()
    assert ask.call_args.args[0]["kind"]=="answer"
    review.assert_not_called()
    d.s["gemini_direct_tasks"]=False
    d.run_btn.click()
    review.assert_called_once()
    assert ask.call_count==2
    d.s["gemini_direct_tasks"]=True
    # Foundry: voice works, but permission given for Gemini never covers another destination.
    d.s["cloud_provider"]="foundry"
    assert d.gemini_voice_ready() and d.continuous_enabled()
    assert d.live_engine()=="local"                  # the voice stays on this PC unless that is turned off
    for provider,without in (("foundry","azure"),("gemini","gemini"),("openai","gemini")):
        d.s.update(cloud_provider=provider,local_voice=True)
        assert d.live_engine()=="local" and d.continuous_enabled()
        d.s["local_voice"]=False
        assert d.live_engine()==without
    d.s.update(cloud_provider="foundry",local_voice=True)
    with (patch.object(continuous,"Microphone") as microphone,patch.object(continuous,"QProcess") as worker,
          patch.object(d.pill,"show"),patch.object(d.handsfree.panel,"present") as caption,patch.object(d,"show"),
          patch.object(d,"mode",return_value="drive"),patch.object(d,"run") as run,patch.object(d.plan,"hear") as plan,
          patch.object(d.plan.model,"warm")):
        d.mic.click()
        assert "local_ear.py" in worker.return_value.start.call_args.args[1][-2]
        d.listener.handle({"event":"ready"})
        d.listener.handle({"event":"error","why":"local","text":"no model"})      # the graphics card fails: the processor takes over
        assert d.listener.active and "processor" in caption.call_args.args[0]
        assert "local_ear.py" in worker.return_value.start.call_args.args[1][2] and worker.return_value.start.call_args.args[1][-1]=="--processor"
        d.listener.handle({"event":"error","why":"local","text":"no model"})      # both fail: listening ends. The voice is never sent anywhere
        assert not d.listener.active and d.live_engine()=="local"
        assert all("foundry_live.py" not in str(call) and "live_session.py" not in str(call) for call in worker.return_value.start.call_args_list)
        d.s["local_voice"]=False                     # the person's own choice: Azure listens
        d.mic.click()
        assert worker.return_value.start.call_args.args[1][-1].endswith("foundry_live.py")
        worker.return_value.write.reset_mock()
        worker.return_value.write.return_value=3200
        worker.return_value.bytesToWrite.return_value=0
        microphone.return_value.read.return_value=b"\x01"*3200
        d.listener.pump()                            # said while it connects: kept, and sent once it runs
        worker.return_value.write.assert_not_called()
        d.listener.handle({"event":"ready"})
        d.listener.pump()
        assert worker.return_value.write.call_args.args[0]==b"\x01"*6400
        d.s["voice_replies"]=True
        d.result=("Done","Paint is open.")
        with patch.object(d.listener.voice,"start"):                         # silent: no voice in tests
            d.listener.reply()
        d.entry.clear()
        d.listener.voice.said.append((time.monotonic(),"Paint is open."))
        d.listener.handle({"event":"final","text":"Paint is open."})
        run.assert_not_called()                                              # never obeys its own reply
        assert d.entry.text()==""
        d.listener.voice.said.clear()
        d.s["voice_replies"]=False
        d.result=None
        d.listener.handle({"event":"notice","text":"Not sent."})
        caption.assert_called_with("Not sent.",True)
        d.listener.handle({"event":"final","text":"Open Paint"})
        run.assert_not_called()                      # one Google permission never covers Azure
        assert d.entry.text()=="Open Paint" and d.listener.active
        d.s["foundry_direct_tasks"]=True
        d.listener.handle({"event":"final","text":"Open Calculator"})
        plan.assert_called_once_with("Open Calculator",spoken=True)
        d.s["cloud_provider"]="gemini"               # changing provider ends the session
        d.listener.pump()
        assert not d.listener.active
        d.s.update(cloud_provider="foundry",foundry_direct_tasks=False)
    d.controls()
    assert not d.mic.isHidden() and d.mic.isEnabled()
    assert not d.direct_gemini() and not d.automatic_drive()
    for allowed in (False,True):
        d.s["foundry_direct_tasks"]=allowed
        d.entry.clear()
        with (patch.object(d,"mode",return_value="drive"),patch.object(d,"run") as run,patch.object(d,"show"),
              patch.object(d,"can_run",return_value=True),patch.object(d,"can_share_voice",return_value=True)):
            ask.reset_mock()
            review.reset_mock()
            review.return_value=1
            microphone=type("Mic",(),{"read":lambda self,last=False:bytes(6400),"close":lambda self:None})
            with patch("ffdesk.live_voice.Microphone",microphone),patch("ffdrive.foundry.config",return_value={}):
                d.toggle_gemini_recording()
                assert d.recording
                d.toggle_gemini_recording()
            job=ask.call_args.args[0]
            assert (job["provider"],job["transcribe_only"])==("foundry",True)
            assert review.called is not allowed
            d.task=object()
            d.task_kind="cloud"
            d.finish_cloud(d.task,d.generation,job,({"transcript":"Open Paint"},d.prev_fg))
            if allowed:
                run.assert_called_once_with("Open Paint")
            else:
                run.assert_not_called()
                assert d.entry.text()=="Open Paint"          # waits for the user
            d.task=None
            d.task_kind=""
    review.return_value=0
    # Foundry, whole spoken path: words in, task started, nothing to press.
    d.s.update(cloud_provider="foundry",foundry_direct_tasks=True,
               local_voice=True,cloud_models={**d.s["cloud_models"],"foundry":"luna-x"},
               cloud_endpoints={"foundry":"https://unit-test.openai.azure.com/openai/v1"})
    d.mode_btns["drive"].click()
    d.drive_ok=False
    d.prev_fg=42
    drive.reset_mock()
    review.reset_mock()
    consent.reset_mock()
    with (patch.object(continuous,"Microphone") as microphone,patch.object(continuous,"QProcess") as worker,
          patch.object(d.pill,"show"),patch.object(d.handsfree.panel,"present"),patch.object(d.plan.model,"warm")):
        microphone.return_value.read.return_value=b""
        worker.return_value.bytesToWrite.return_value=0
        d.mic.click()
        assert "local_ear.py" in worker.return_value.start.call_args.args[1][-2]
        d.listener.handle({"event":"ready"})
        for count,words in enumerate(("Open Paint","Open Calculator"),1):
            d.listener.handle({"event":"partial","text":words.split()[0]})
            assert drive.call_count==count-1             # never acts on half a sentence
            d.listener.handle({"event":"final","text":words})
            assert drive.call_count==count and drive.call_args.args[0]==words,(drive.call_count,d.result)
            assert drive.call_args.kwargs["cloud"][:2]==("foundry","luna-x")
            ended()
        assert d.listener.active                         # still listening for the next command
        review.assert_not_called()
        consent.assert_not_called()
        d.mic.click()
        assert not d.listener.active
    d.dismiss()
    d.drive_ok=False
    d.s["foundry_direct_tasks"]=False
    d.mode_btns["view"].click()
    # OpenAI: Foundry's permission does not carry over.
    d.s["cloud_provider"]="openai"
    assert d.gemini_voice_ready() and d.live_engine()=="local" and not d.direct_gemini()
    d.s["openai_direct_tasks"]=True
    assert d.direct_gemini()
    d.s["openai_direct_tasks"]=False
    d.s["cloud_provider"]="groq"
    assert not d.gemini_voice_ready() and not d.direct_gemini()
    d.entry.clear()
    d.s["cloud_provider"]="gemini"
    d.s["private"]=True
    assert not d.inference_ready() and not d.direct_gemini()
    d.s["private"]=False
    settings=pages.Settings(d)
    settings.nav.setCurrentRow(2)
    assert any(b.text().startswith("Choose a model") for b in settings.findChildren(QPushButton))
    assert any(b.currentText()=="gemini-helium" for b in settings.findChildren(QComboBox))
    d.preview=True
    onboard=pages.Onboarding(d)
    for i in range(4):
        onboard.next.click()
    assert onboard.i==4
    onboard.practice.demo()
    onboard.practice.advance()
    onboard.practice.advance()
    assert onboard.practice.people.item(1).isHidden()
    assert not d.host
print("PASS · Drive, window, text, review, privacy, models, onboarding and practice")
