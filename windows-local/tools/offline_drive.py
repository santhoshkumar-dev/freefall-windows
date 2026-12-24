"""Synthetic Drive integration. Install doubles before importing any host module."""
import asyncio
from pathlib import Path
import re
import sys
import threading
from types import ModuleType,SimpleNamespace as NS
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def stub(name,**members):
    module=ModuleType(name)
    vars(module).update(members)
    sys.modules[name]=module
    return module


def forbidden(*a,**kw):
    raise AssertionError("Unexpected external effect")


def audit(event,args):
    if (event=="socket.connect" and args[1][0]!="127.0.0.1") or event in ("subprocess.Popen","os.startfile"):
        forbidden()


sys.addaudithook(audit)
from PIL import Image
from freefall.types import DisplayGeometry
from freefall.config import load_config
from freefall.capture.gate import encode_jpeg
from freefall import commands
from ffdrive.profiles import PROFILES

win=NS(hwnd=48,pid=75,exe="explorer.exe",app="explorer",cls="CabinetWClass",title="Files",rect=(0,0,800,480))
display=DisplayGeometry(1,0,0,800,480,1)
backend=NS(post=forbidden)
stub("freefall._win32",ensure_dpi_aware=lambda:None)
stub("freefall.act.backend",make_input_backend=lambda _:backend)
stub("freefall.act.interrupt",UserInputMonitor=lambda *a,**kw:NS(start=lambda:NS(error="",stop=lambda:None)))
stub("freefall.capture.backends",make_backend=forbidden)
stub("freefall.capture.displays",cursor_position=lambda:(0,0),list_displays=lambda:[display])
stub("freefall.act.windows",WindowsBackend=type("Never",(),{}))
stub("ffdrive.winutil",user32=NS(GetForegroundWindow=lambda:win.hwnd),foreground=lambda:win,top_windows=lambda:[win],
     input_desktop=lambda:"Default",AUTH_TITLE=re.compile("password"),AI_CHAT_EXES=set(),protected_reason=lambda w:None,
     monitor_rect_for=lambda h:win.rect,window_at=lambda x,y:win,release_modifiers=lambda:None,ignore_empty_keys=lambda:None,focus=forbidden)
stub("ffdrive.a11y")
stub("ffdrive.uia",FIELDS=set())
stub("mss")
from ffdrive import host,parity,uia,router,window_actions,launcher
sys.stdout=host._real_stdout
launcher.start_apps=lambda:{}
parity.enable_layout=lambda b:None
parity.identity=lambda w:(w.hwnd,w.title,w.rect)
parity.Capture.image=forbidden
from ffdrive import mate
mate.post=forbidden
record=[]
def emit(ev,**kw):
    if ev in ("action","verify","operation","failure","infer","confirm","log"):
        record.append((ev,kw))
host.emit=emit
from freefall.providers.openai_compatible import OpenAICompatibleProvider
OpenAICompatibleProvider.stream=forbidden


async def replay(key,destination,reverse,closed=False,race="",invoice=False):
    from ffdrive import documents
    win.title="Files"
    win.hwnd=48
    if invoice:
        destination="Invoice-02.pdf"
        files=[dict(name="Invoice-01.pdf",modified=100),dict(name=destination,modified=200),
               dict(name="Recipe.pdf",modified=300)]
        documents.resolve=lambda text,rows:documents.choose(text,files,"fixture")
        documents.unchanged=lambda target:target.modified==200 and not (race=="modified" and win.exe!="explorer.exe")
    record.clear()
    events=[]
    win.app="editor" if closed else "explorer"
    win.exe=win.app+".exe"
    def launch(text):
        assert text.casefold()=="file explorer"
        win.app="explorer"
        win.exe="explorer.exe"
        events.append("open")
        return True,"started",win.exe
    launcher.launch_app=launch
    launcher.wait_window=lambda *a,**k:win
    host.wu.focus=lambda h,**k:h==win.hwnd
    host.wu.top_windows=lambda:[] if win.app=="editor" else [win]
    state={"location":"Home","selected":False}
    def entries():
        row=dict(role="AXRow",title=destination,kind=50024,rect=(60,120,180,50),parent="Places",
                 runtime=(1,2),enabled=True,caps=("select","invoke"),selected=state["selected"],focused=False)
        addr=dict(row,role="AXTextField",kind=50004,runtime=(2,3),title="Address",location=state["location"],rect=(40,15,400,40))
        if invoice:
            if win.exe=="explorer.exe":
                return [addr,dict(row,kind=50007)]
            doc=dict(row,kind=50030,role="AXTextArea",runtime=(21,1),caps=())
            amount=dict(row,kind=50020,role="AXStaticText",runtime=(21,2),caps=(),
                        title="Total due USD 127.45"+(" Total due GBP 45.20" if race=="ambiguous" else ""),
                        path=((50030,destination,(21,1)),))
            return [doc,amount]
        return [addr,row] if reverse else [row,addr]
    def grab(self,d,edge):
        self.snapshot=dict(fg=win.hwnd,fg_rect=win.rect,fg_app=win.app,scope=parity.identity(win),entries=entries() if invoice or win.app=="explorer" else [],incomplete=False)
        return Image.new("RGB",(800,480),("white" if not state["selected"] else "gray" if state["location"]=="Home" else "blue"))
    parity.Capture.grab=grab
    parity.scan=lambda w:entries()
    def numbered(rows,*a):
        refs={i:r for i,r in enumerate(rows,1)}
        return [dict(n=n,role=e["role"],title=e["title"],enabled=True,x=60,y=120,w=180,h=50) for n,e in refs.items()],refs,False
    uia.numbered=numbered
    def perform(w,ref,verb,text,guard):
        assert guard() and ref["title"]==destination
        events.append(verb)
        if verb=="select": state["selected"]=True
        elif verb=="invoke" and state["selected"]:
            state["location"]=destination
            if invoice:
                win.exe="msedge.exe"
                win.app="msedge"
                win.hwnd=70
                win.title=("Other.pdf" if race=="wrong" else destination)+" - Viewer"
        else: forbidden()
        return "ok"
    uia.perform=perform
    class Synthetic:
        def __enter__(self): return self
        def __exit__(self,*a): pass
        def grab(self,region):
            img=grab(parity.Capture(),display,800).crop((0,0,region["width"],region["height"]))
            return NS(size=img.size,rgb=img.tobytes())
    sys.modules["mss"].MSS=Synthetic
    args=NS(log_runs=False,test_script=None,text="Open File Explorer and go to "+destination,target=None,ui_pid=71,
            generation=1,max_edge=1024,context="",drawing=False,max_turns=6,seconds=20,takeover="stop",focus_hwnd=0,
            stale_diff=30,pace=1,redact_typing=True)
    if invoice:
        args.text="Find the latest invoice, open it, extract the amount and prepare an email draft"
    def preview(*a):
        if race=="stop":
            control.stop.set()
        if race=="switch":
            win.hwnd+=1
        return True
    control=NS(on_stop=[],stop=threading.Event(),flight=preview,wait_answer=lambda *a:False)
    t=time.perf_counter()
    try:
        result=await host.run_drive(args,load_config(str(ROOT/PROFILES[key]["config"])),control)
        print(key,args.text,"closed" if closed else "open",events,result,round(1000*(time.perf_counter()-t)),"ms")
        if invoice:
            assert events==["select","invoke"]
            if race:
                assert result["status"]!="done" and not result.get("draft")
            else:
                assert result["status"]=="done" and result["draft"]=="Subject: Invoice amount\n\nThe invoice total is USD 127.45."
            return
        if race:
            assert not events and result["status"]!="done"
            return
        assert result["status"]=="done" and events==(["open"] if closed else [])+["select","invoke"] and state["location"]==destination
    except Exception:
        print(record[-12:])
        raise


if __name__=="__main__":
    for index,key in enumerate(PROFILES):
        for closed in (False,True):
            asyncio.run(replay(key,["Maple","Orchard","Quarry"][index],index%2,closed))
    for race in ("stop","switch"):
        asyncio.run(replay("smart","Harbor",False,race=race))
    for race in ("","modified","wrong","ambiguous"):
        asyncio.run(replay("ui-mate-9b","",False,race=race,invoice=True))
