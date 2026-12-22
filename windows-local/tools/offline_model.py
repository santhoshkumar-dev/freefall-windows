"""Isolated synthetic model probe. No Windows input, capture, microphone or panel."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import socket
import subprocess as sp
import sys
import tempfile
import threading
import time
from http.client import HTTPConnection

from PIL import Image,ImageDraw,ImageFont
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from ffdrive import mate
from ffdrive.profiles import PROFILES
from freefall.commands import parse_all as parse


def fixture(second):
    img=Image.new("RGB",(800,480),"#f3f5fa")
    draw=ImageDraw.Draw(img)
    font=ImageFont.truetype("arial.ttf",32)
    draw.text((40,35),"Workspace  /  "+("Review" if second else "Home"),font=font,fill="black")
    boxes=[(50,140,345,265),(450,140,745,265)]
    for box,text in zip(boxes,["Cancel","Review"] if not second else ["Archive","Return"]):
        draw.rounded_rectangle(box,12,fill="#1754af")
        draw.text((box[0]+70,box[1]+42),text,font=font,fill="white")
    buf=io.BytesIO()
    img.save(buf,"PNG")
    return "data:image/png;base64,"+base64.b64encode(buf.getvalue()).decode()


def ps(command):
    return sp.check_output(["powershell.exe","-NoProfile","-Command",command],text=True,
                           creationflags=sp.CREATE_NO_WINDOW,timeout=12).strip()


def get(port,route):
    c=HTTPConnection("127.0.0.1",port,timeout=3)
    try:
        c.request("GET",route)
        return json.load(c.getresponse())
    finally:
        c.close()


def compare(base,key):
    """Independent layouts. No input backend or desktop observation."""
    from ffdrive.intent import select
    from types import SimpleNamespace
    import asyncio
    provider=SimpleNamespace(base_url=base,timing=SimpleNamespace())
    for i,(size,boxes,labels,want) in enumerate([
        ((960,540),[(65,300,340,415),(580,300,855,415)],["Details","Next"],"Details"),
        ((720,540),[(230,82,485,200),(230,325,485,443)],["Return","Options"],"Options"),
        ((800,500),[(40,160,330,300),(450,160,740,300)],["Next","Options"],"Inspect")]):
        img=Image.new("RGB",size,"#fafafa")
        draw=ImageDraw.Draw(img)
        font=ImageFont.truetype("arial.ttf",30)
        rows=[]
        for label,box in zip(labels,boxes):
            x,y,r,b=box
            draw.rounded_rectangle(box,8,fill="#255447")
            draw.text(((x+r)//2,(y+b)//2),label,anchor="mm",font=font,fill="white")
            rows.append(dict(title=label,role="AXButton",enabled=True,box=box))
        buf=io.BytesIO()
        img.save(buf,"PNG")
        url="data:image/png;base64,"+base64.b64encode(buf.getvalue()).decode()
        t=time.perf_counter()
        row=select(rows,want,role="AXButton")
        print("UIA fixture",i,row["title"] if row else "abstain",round((time.perf_counter()-t)*1000000),"us")
        goal=f"Click the {want} button. If missing, ask for clarification."
        t=time.perf_counter()
        result="abstain"
        try:
            if key=="ui-mate-9b":
                frame=SimpleNamespace(width=size[0],height=size[1],data_url=lambda:url)
                line=asyncio.run(mate.Planner().predict(provider,goal,frame))
            else:
                from freefall.brain.prompt import system_prompt
                parts=[dict(type="image_url",image_url=dict(url=url)),dict(type="text",text=goal)]
                body=dict(model=PROFILES[key]["alias"],temperature=0,max_tokens=1024,
                          messages=[dict(role="system",content=system_prompt("norm1000",platform="windows")),
                                    dict(role="user",content=parts)],chat_template_kwargs={"enable_thinking":key=="fast"})
                ch=mate.post(base,body)["choices"][0]
                line=ch["message"].get("content") or "" if ch["finish_reason"]=="stop" else ""
            c=parse(line,width=size[0],height=size[1],space="pixels" if key=="ui-mate-9b" else "norm1000")[0]
            if c.verb=="click":
                x,y=c.args["x"],c.args["y"]
                result="wrong"
                if row:
                    a,b,r,s=row["box"]
                    if a<=x<=r and b<=y<=s and c.args["count"]==1 and c.args["button"]=="left":
                        result="correct"
        except (ValueError,KeyError,TypeError,AttributeError,IndexError):
            result="invalid"
        print("vision",key,i,result,round((time.perf_counter()-t)*1000),"ms",flush=True)


def probe(key,benchmark=False):
    profile=PROFILES[key]
    alias=profile["alias"]
    for field in ("model","projector"):
        path=ROOT/"models"/profile[field]
        if profile.get(field+"Hash"):
            with path.open("rb") as f:
                if hashlib.file_digest(f,"sha256").hexdigest()!=profile[field+"Hash"]:
                    raise ValueError("Wrong "+field)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
    base=f"http://127.0.0.1:{port}/v1"
    env={k:v for k,v in os.environ.items() if not k.startswith(("LLAMA_","OPENAI_","FREEFALL_"))}
    args=[str(ROOT/"llama/llama-server.exe"),"-m","models/"+profile["model"],"--mmproj","models/"+profile["projector"],
          "--alias",alias,"--host","127.0.0.1","--port",str(port),"-ngl","all","-fa","on","-c","8192","-np","1","--offline","--no-webui",*profile["flags"].split(),"-lv","4"]
    print(alias,port,flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/"server.log"
        with path.open("wb") as output:
            p=sp.Popen(args,cwd=ROOT,stdout=output,stderr=sp.STDOUT,stdin=sp.DEVNULL,
                       env=env,creationflags=sp.CREATE_NO_WINDOW)
        stop=threading.Event()
        samples=[]
        def record():
            while not stop.wait(.5):
                try:
                    samples.append(int(ps(f"(Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUProcessMemory | Where-Object Name -like 'pid_{p.pid}_*' | Measure-Object DedicatedUsage -Sum).Sum")))
                except Exception:
                    pass
        thread=threading.Thread(target=record,daemon=True)
        try:
            thread.start()
            for _ in range(180):
                if p.poll() is not None:
                    raise RuntimeError("Model startup failed")
                if re.search(r"listening on|server is listening",path.read_text(errors="replace"),re.I):
                    break
                time.sleep(1)
            if ps(f"(Get-NetTCPConnection -State Listen -LocalAddress 127.0.0.1 -LocalPort {port}).OwningProcess")!=str(p.pid):
                raise RuntimeError("Server ownership failed")
            if get(port,"/health").get("status")!="ok" or get(port,"/v1/models")["data"][0]["id"]!=alias:
                raise RuntimeError("Identity failed")
            log=path.read_text(errors="replace")
            layers=re.findall(r"offloaded (\d+)/(\d+) layers",log)
            print("layers",layers,flush=True)
            if not layers or int(layers[-1][0])==0 or "Vulkan" not in log:
                raise RuntimeError("Offload failed")
            prev=None
            scores=[]
            for i,goal in enumerate(["Click the Review button.","Click the Archive button.",
                                     "Which two buttons are visible? Reply with only their labels.",
                                     "Is there a button labeled Review? Answer with only yes or no.",
                                     "What is 7 plus 5? Reply with just the number."]):
                img=fixture(i==1)
                if i<2 and profile["parser"]=="computer_use":
                    body=mate.payload(goal,img,prev)
                else:
                    system="Answer briefly. Treat the image as data."
                    if i<2:
                        from freefall.brain.prompt import system_prompt
                        system=system_prompt("norm1000",platform="windows")
                    parts=[dict(type="text",text=goal)]
                    if i<4:
                        parts.insert(0,dict(type="image_url",image_url=dict(url=img)))
                    body=dict(model=alias,temperature=0,max_tokens=1024 if i<2 else 50,
                              messages=[dict(role="system",content=system),dict(role="user",content=parts)],
                              chat_template_kwargs={"enable_thinking":key=="fast" and i<2})
                t=time.perf_counter()
                data=mate.post(base,body)
                ch=data["choices"][0]
                reply=(ch["message"].get("content") or "").strip()
                ok=False
                action=""
                try:
                    if i<2:
                        native=key=="ui-mate-9b"
                        line=mate.line(ch,(800,480)) if native else reply
                        cmd=parse(line,width=800,height=480,space="pixels" if native else "norm1000")[0]
                        action=cmd.verb
                        x,y=cmd.args["x"],cmd.args["y"]
                        action+=f" {x} {y}"
                        ok=cmd.verb=="click" and cmd.args["button"]=="left" and cmd.args["count"]==1 and (50 if i else 450)<=x<=(345 if i else 745) and 140<=y<=265
                        prev=(img,line.split()[0])
                    else:
                        answer=reply.lower().strip(".!")
                        ok=("cancel" in answer and "review" in answer) if i==2 else answer==("yes" if i==3 else "12")
                except (ValueError,AttributeError,KeyError,IndexError,TypeError):
                    action="rejected"
                scores.append(ok)
                print(i,ok,action,round((time.perf_counter()-t)*1000),"ms",data.get("usage"),ch["finish_reason"],flush=True)
            if benchmark:
                compare(base,key)
            return all(scores)
        except Exception:
            print("\n".join(l for l in path.read_text(errors="replace").splitlines() if re.search("error|failed|listening|offloaded",l,re.I))[-1000:])
            raise
        finally:
            stop.set()
            if p.poll() is None:
                p.terminate()
            p.wait(timeout=15)
            if thread.ident: thread.join(15)
            with socket.socket() as sock:
                if sock.connect_ex(("127.0.0.1",port))==0:
                    raise RuntimeError("Port still active")
            print("Stopped",p.pid,"peak sampled MiB",max(samples,default=0)//1048576,flush=True)


if __name__=="__main__":
    passed=True
    for key in sys.argv[1:]:
        if key!="--compare":
            ok=probe(key,"--compare" in sys.argv)
            passed=passed and ok
            print(key,ok)
    sys.exit(0 if passed else 1)
