"""Replays using the offline Drive doubles only. No desktop, microphone, ports or personal files."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import offline_drive as fake
from types import SimpleNamespace as NS
from array import array
import json
import math
import time
from unittest.mock import patch
from ffdrive import intent as I,evidence as E,profiles as P,mate as M,documents as D,media,downloads,selfmail
from ffdrive import window_actions as W,router as R,launcher as L
from ffdesk import speech
from freefall.commands import parse_all
from freefall.act.mapping import Mapping

results=[]


def check(case,test):
    t=time.perf_counter_ns()
    try:
        assert test()
        ok=True
    except Exception as e:
        print(case,type(e).__name__,str(e))
        ok=False
    results.append((case,ok,round((time.perf_counter_ns()-t)/1e6,3)))


def structured(**args):
    return dict(finish_reason="tool_calls",message=dict(tool_calls=[dict(function=dict(name="computer_use",arguments=args))]))


def xml(text):
    return dict(finish_reason="stop",message=dict(content=text))


def rejects(choice):
    try:
        M.line(choice,(800,480))
    except (ValueError,TypeError,IndexError,KeyError):
        return True
    return False


def parser(key):
    line=M.line(structured(action="left_click",coordinate=[500,500]),(800,480)) if key==P.MATE else "click 500 500"
    cmd=parse_all(line,width=800,height=480,space="pixels" if key==P.MATE else "norm1000")[0]
    op=I.Operation(cmd.verb,1,cmd.args,"Review",3,7)
    return op.validate(3,7,True) and op.verb=="click" and abs(op.params["x"]-400)<=1 and abs(op.params["y"]-240)<=1


for key in P.IDS:
    check("action "+key,lambda:parser(key))
valid="<action>Click</action><tool_call><function=computer_use><parameter=action>left_click</parameter><parameter=coordinate>[0,999]</parameter></function></tool_call>"
check("native XML",lambda:M.line(xml(valid),(800,480))=="click 0 479 left")
for i,c in enumerate([xml(valid[:-1]),xml(valid+valid),xml("press enter"),xml(valid+" trailing"),
        structured(action="left_click"),structured(action="left_click",coordinate=[True,20]),
        structured(action="left_click",coordinate=[-1,12]),structured(action="left_click",coordinate=[0,1000]),
        structured(action="left_click",coordinate=[float("nan"),12]),structured(action="exec",text="anything"),
        structured(action="hotkey",keys=["x","ctrl"]),structured(action="press",keys=["invalid"]),
        structured(action="type",text="x"*2001),structured(action="scroll",direction="north",pixels=1,coordinate=[1,1]),
        structured(action="drag",coordinate=[3,5]),dict(xml(valid),finish_reason="length")]):
    check("malformed "+str(i),lambda:rejects(c))
literal='  He said "Hi" \\folder\nnext line  '
check("literal",lambda:parse_all(M.line(structured(action="type",text=literal),(2,2)))[0].args["text"]==literal)
check("edge",lambda:M.point([999,0],(1920,1080))==(1919,0))
check("crop padding",lambda:M.point([500,500],(800,480),(100,50,400,200),(10,10,10,10))==(300,150))
check("negative display",lambda:Mapping(800,480,-1600,-200,1600,960).to_global(400,240)==(-799,281))
check("scroll sign",lambda:M.line(structured(action="scroll",direction="vertical",pixels=-400,coordinate=[0,0]),(2,2))=="scroll 0 0 0 4")
for phrase in ("Go to downloads","Switch to Quarry","Open the file manager and go to Orchard","Switch to Atlas and then go to Moss"):
    check(phrase,lambda:W.plan(phrase,R.parse) is None and R.parse(phrase) is None)
check("file is not a URL",lambda:R.parse("Open report.pdf") is None)
check("unfamiliar text",lambda:L.resolve_url("Unlisted destination") is None)
check("open manager",lambda:R.parse("open the file manager").kind=="open_app")
check("go back",lambda:W.parse("go back")[0].target=="current")
for text,kind in [("Minimize ChatGPT","minimize"),("Close browser tab","close_tab"),("Close browser window","close")]:
    check(text,lambda:W.parse(text)[0].kind==kind)
check("screen",lambda:I.read_only("What screen am I on?"))
check("summary",lambda:I.read_only("Summarize it"))
check("navigation correction",lambda:I.correct("Actually, Harbor instead","Open File Explorer and go to Orchard")=="Open File Explorer and go to Harbor")
check("latest correction",lambda:I.correct("Actually, the second one","Open the latest PDF")=="Open the second most recent PDF")
q=R.parse("Search Wikipedia")
check("Wikipedia prompt",lambda:q.kind=="clarify")
check("Wikipedia reply",lambda:"Open+source" in R.parse("Search Wikipedia\nYou asked: "+q.text+"\nThe user answered: Open source").url)
check("action word topic",lambda:I.followup("Open source",q.text,W.starts_request))
check("independent",lambda:not I.followup("Open Notepad",q.text,W.starts_request))
row=dict(role="AXRow",kind=50024,title="Harbor",parent="Places",enabled=True,selected=False,runtime=(13,),caps=("select","invoke"))
home=[dict(location="Home"),row]
check("focus insufficient",lambda:E.goal_check("Go to Harbor",home,home) is False)
check("selection insufficient",lambda:E.goal_check("Go to Harbor",home,[dict(row,selected=True)]) is False)
check("breadcrumb",lambda:E.goal_check("Go to Harbor",home,[dict(location="Home > Harbor")]))
check("activation recovery",lambda:E.pattern(dict(row,selected=True),"Go to Harbor")=="invoke")
check("tree expanded",lambda:E.observed("expand",row,[dict(row,expanded=1)]))
check("tree collapsed",lambda:E.observed("collapse",row,[dict(row,expanded=0)]))
check("toggle",lambda:E.observed("toggle",dict(row,toggle=0),[dict(row,toggle=1)]))
check("plain focus",lambda:E.observed("el_focus",row,[dict(row,focused=True)]))
check("wrong scroll",lambda:not E.observed("scroll_down",dict(row,scroll=1),[dict(row,runtime=(14,),scroll=3)]))
check("right scroll",lambda:E.observed("scroll_down",dict(row,scroll=1),[dict(row,scroll=3)]))
check("duplicate",lambda:E.navigation_line("Go to Harbor",{5:row,7:dict(row,parent="Other")},set(),[]) .startswith("say"))
check("parent",lambda:I.select([row,dict(row,parent="Other")],"Harbor","Places","AXRow")==row)
check("protected",lambda:I.select([dict(row,protected=True)],"Harbor") is None)
check("wrong generation",lambda:not I.Operation("click",2,{},"open",2,1).validate(3,1,True))
check("wrong revision",lambda:not I.Operation("click",2,{},"open",2,1).validate(2,3,True))
check("takeover",lambda:not I.Operation("click",2,{},"open",2,1).validate(2,1,False))
g=I.Goal("Open the folder",1)
def attempt():
    return g.permit(I.Operation("click",(80,42),{},g.original,1,1),1,True)
check("repeat click",lambda:attempt() and not attempt())
check("wrong track",lambda:media.status([dict(title="Overture",artist="Artist",state="Playing")],"Counting stars")=="Unrelated")
check("blocked download",lambda:not downloads.complete(NS(is_file=lambda:False)))
check("draft only",lambda:R.parse("Prepare a draft email").kind!="selfmail" if R.parse("Prepare a draft email") else True)
check("uncertain send",lambda:I.Operation("send",0,{},"receipt",1,2).finish("unverified","missing")==I.State.UNKNOWN)
check("migration",lambda:P.migrate(dict(P.migrate({"model":"smart","x":1},True),model="fast"),True)==dict(model="fast",x=1,previous_model="smart",mate_migrated=True))
with patch.object(P,"available",lambda k:k=="smart"):
    check("missing projector",lambda:P.choose(P.MATE)=="smart")
    check("crash fallback",lambda:P.choose(P.MATE,[P.MATE])=="smart")
files=[dict(name="First.pdf",modified=4),dict(name="New.pdf",modified=9),dict(name="Later.txt",modified=11)]
check("second PDF",lambda:D.choose("Open the second most recent PDF",files,"Fixture").name=="First.pdf")
check("unknown dates",lambda:D.choose("Open the latest PDF",[dict(name="Test.pdf")],"Fixture") is None)
check("wrong document",lambda:not D.matches(D.choose("Open the latest PDF",files,"Fixture"),"First.pdf - Viewer"))
check("right document",lambda:D.matches(D.choose("Open the latest PDF",files,"Fixture"),"New.pdf - Viewer"))
check("ambiguous dates",lambda:D.choose("Open the latest PDF",files+[dict(name="Another.pdf",modified=9)],"Fixture") is None)


def invoice():
    goal=I.Goal("Find latest invoice and open it and prepare an email draft",7)
    entries=[dict(name="Invoice-01.pdf",modified=100),dict(name="Invoice-02.pdf",modified=200)]
    goal.observe("file manager",[row])
    chosen=D.choose("Open the latest PDF",entries,"Workspace")
    assert chosen.modified==200 and chosen.name=="Invoice-02.pdf"
    old=I.Operation("select",13,{},"invoice",7,goal.revision)
    goal.observe("viewer",[])
    assert not goal.permit(old,goal.revision,True)
    assert D.matches(chosen,"Invoice-02.pdf - Viewer")
    assert goal.remember_amount(chosen.name,"Invoice total USD 127.45")
    goal.observe("mail",[])
    assert goal.facts["amount"]==("Invoice-02.pdf","USD","127.45")
    assert not goal.draft_matches(chosen.name,"Invoice total EUR 127.45",False)
    assert not goal.draft_matches(chosen.name,"Invoice total USD 127.45",True)
    draft="Amount due "+" ".join(goal.facts["amount"][1:])
    actions=["select","open","read","draft"]
    return goal.draft_matches(chosen.name,draft,False) and "send" not in actions

check("synthetic invoice draft",invoice)
check("switch app invalidates references",lambda:not I.Operation("select",1,{},"select",2,1).validate(2,2,True))
check("private scope",lambda:not I.Operation("type",1,{},"edit",2,2).validate(2,2,False))
check("modal",lambda:not fake.parity.consistent(NS(meta={"scope":(48,"Files",fake.win.rect)}),NS(hwnd=49,title="Save",rect=fake.win.rect)))


def pcm(fn):
    return array("h",(round(fn(i)) for i in range(1600))).tobytes()
silence=bytes(3200)
tone=pcm(lambda i:3000*math.sin(i*2*math.pi*220/16000))
tap=pcm(lambda i:18000 if i==240 else 0)
voice=pcm(lambda i:(1800+1200*math.cos(i/170))*math.sin(i*.07))
for name,clip,yes in [("silence",silence,False),("steady tone",tone,False),("tap",tap,False),("modulation",voice,True)]:
    check(name,lambda:speech.features(clip,70)[0]==yes)
check("stop partial",lambda:speech.stop_phrase("Stop!"))
check("partial clause",lambda:speech.unfinished("Open File Explorer and go to"))
fake.stub("PySide6")
fake.stub("PySide6.QtCore",QObject=object,QTimer=NS(singleShot=lambda delay,fn:fn()),Signal=lambda *args:None)
fake.stub("PySide6.QtWidgets",QApplication=NS(activeModalWidget=lambda:None))
fake.stub("ffdesk.caption",Caption=None)
from ffdesk.handsfree import Session
session=Session.__new__(Session)
calls=[]
noop=lambda *a,**kw:None
session.d=NS(ready=True,task=object(),generation=4,recording=False,entry=NS(clear=noop,setText=noop),pending_q=None,
             stop_task=lambda **kw:calls.append("cancel"),confirmation=None,controls=noop,log=noop,run=calls.append)
session.panel=NS(clear=noop,present=noop)
session.epoch=0
session.interrupted=None
session.replacement=None
session.schedule=noop
session.noise=70
session.paused=False
session.fragment=""
session.final=False
session.stt_start=time.monotonic()
session.reset_audio()
def feed(pcm):
    session.mic=NS(read=lambda:pcm)
    session.tick()
feed(silence*20+tap+tone*5)
check("no phantom",lambda:not calls)
feed(voice*4+silence*13)
check("early interrupt",lambda:calls==["cancel"] and not session.final)
feed(voice*3+silence*14)
check("pause",lambda:not session.final)
feed(silence)
check("endpoint",lambda:session.final)
old=session.epoch
feed(voice*3)
session.receive(old,True,"Open Notepad","")
check("late transcription",lambda:session.epoch!=old and calls==["cancel"])
session.d.task=None
session.task_done()
feed(silence*15)
session.receive(session.epoch,True,"Go to Orchard","")
check("final only",lambda:calls==["cancel","Go to Orchard"])
session.context=(None,object())
session.d.confirmation=object()
session.receive(session.epoch,True,"Freefall approve this action","")
check("obsolete approval",lambda:len(calls)==2)
button=dict(title="Options",role="AXButton",runtime=(7,),parent="Tools",enabled=True)
other=dict(button,parent="Menu",runtime=(8,))
check("absent button",lambda:E.named_button("Click the Inspect button",[button],{1:button},set()).startswith("say"))
check("duplicate button",lambda:E.named_button("Click the Options button",[button,other],{1:button},set()).startswith("say"))
check("button pane",lambda:E.named_button("Click the Options button in Tools",[button,other],{1:button},set())=="press #1")
check("uncertain button",lambda:E.named_button("Click the Options button",[button],{1:button},{1}).startswith("say"))
check("draft never sends",lambda:not D.draft_request("Open the latest invoice and send an email draft"))
check("draft recipient blocked",lambda:not D.draft_request("Open latest invoice and draft an email to Alice"))
session.context=(None,None)
session.context_generation=session.d.generation
session.receive(session.epoch,False,"Stop!","")
session.receive(session.epoch-1,True,"Open Notepad","")
check("partial stop invalidates later final",lambda:len(calls)==2 and session.discarding)
session.d.generation+=1
session.receive(session.epoch,True,"Click Review","")
check("obsolete ordinary final",lambda:len(calls)==2)
check("clipping",lambda:not speech.features(pcm(lambda i:32767 if i%60<30 else -32768),70)[0])
import random
rng=random.Random(550)
check("broadband hiss",lambda:not speech.features(pcm(lambda i:rng.randrange(-4000,4000)),70)[0])
from ffdesk.live_voice import transcript
check("repeated segments",lambda:transcript("Actually the second one.\n Actually the second one.")=="Actually the second one.")
check("literal repetition kept",lambda:transcript("Type yes\nType yes")=="Type yes\nType yes")
check("clarification slot",lambda:I.fill_answer("Click the Options button","I could not verify a unique enabled button. Which section is it in?","Tools")=="Click the Options button in Tools")
check("changed folder",lambda:D.source_key("Drive A",(1,2))!=D.source_key("Drive B",(1,2)))
check("new explorer",lambda:D.source_key("Drive A",(1,2))!=D.source_key("Drive A",(1,3)))
def cross():
    from ffdrive.sequence import Sequence
    text="Open File Explorer and go to Maple then open Notepad and turn on Wrap lines"
    seq=Sequence.parse(text)
    g=I.Goal(text,12)
    a=NS(hwnd=1,exe="explorer.exe")
    b=NS(hwnd=2,exe="notepad.exe")
    g.observe(1,[dict(title="Maple",location="Maple")])
    assert seq.next(a,[dict(location="Maple")],{},set(),g,True)=='open "Notepad"'
    item=dict(title="Wrap lines",role="AXCheckBox",enabled=True,caps=("toggle",),runtime=(45,),toggle=0)
    g.observe(2,[item])
    assert seq.next(b,[item],{5:item},set(),g,True)=="press #5"
    # Same control name in another app cannot satisfy the last postcondition.
    on=dict(item,toggle=1)
    assert seq.next(a,[on],{1:on},set(),g,True).startswith("say")
    assert seq.next(b,[on],{1:on},set(),g,True).startswith("done")
    return seq.verified(b,[on],2) and not seq.verified(a,[on],1) and len(g.completed)==4 and not g.remaining
check("four steps in two applications",cross)
pane=dict(kind=50008,title="Items",runtime=(1,),rect=(0,0,400,500))
items=[dict(kind=50007,title=str(i),runtime=(i,),rect=(10,i*40,80,30),path=((50008,"Items",(1,)),)) for i in [2,3]]
moved=[dict(i,rect=(10,i["rect"][1]-20,80,30)) for i in items]
check("common motion",lambda:E.scrolled([pane,*items],[pane,*moved],(20,50),"down"))
check("unrelated motion",lambda:not E.scrolled([pane,*items],[pane,items[0],moved[1]],(20,50),"down"))
check("wrong scroll direction",lambda:not E.scrolled([pane,*items],[pane,*moved],(20,50),"up"))
virtual=dict(pane,enabled=True,caps=("items",))
check("virtual reveal",lambda:E.navigation_line("go to Maple",{8:virtual},set(),[virtual])=="press #8")
check("virtual reveal limited",lambda:E.navigation_line("go to Maple",{8:virtual},{("reveal",(1,))},[virtual]) is None)
import ffdesk.live_voice as live
with patch.object(live,"_transcribe",return_value="top"), patch.object(live,"_check_stop",return_value="go to Downloads"):
    check("no replacement from ambiguous stop",lambda:live.recognize(bytes(1500),"")=="")
with patch.object(live,"_transcribe",return_value="top"), patch.object(live,"_check_stop",return_value="Stop."):
    check("short stop confirmed",lambda:live.recognize(bytes(1500),"")=="Stop.")
print(json.dumps(results))
print(sum(ok for _,ok,_ in results),"/",len(results))
sys.exit(int(any(not ok for _,ok,_ in results)))
