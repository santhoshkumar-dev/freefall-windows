"""Panel-only confirmation adapter for Freefall Windows 0.3."""
import asyncio, json, os, sys, subprocess, secrets
from pathlib import Path
from freefall.server.session import Session
from freefall.cli import main

from contextvars import ContextVar
from freefall.server.dispatch import WireSink, stale, ELEMENT_REF_VERBS, READS_ITS_FRAME
sys.path.insert(0,str(Path(__file__).resolve().parent))
from freefall.act.executor import ExecResult
import freefall.providers.openai_compatible as _oc

# --- Smaller screenshots for the local model (image tokens dominate latency).
# Both local models point on a 0-1000 grid (coordinate_space norm1000), so the
# image the model sees can be downscaled without changing where clicks land.
MAX_EDGE=int(os.environ.get("PANEL_MAX_EDGE","1280"))
class _Scaled:
    def __init__(self,f,data):self._f=f;self._data=data
    def data_url(self):return self._data
    def __getattr__(self,k):return getattr(self._f,k)
def _shrink(f):
    try:
        if max(f.width,f.height)<=MAX_EDGE:return f
        import io,base64
        from PIL import Image
        im=Image.open(io.BytesIO(f.jpeg));im.thumbnail((MAX_EDGE,MAX_EDGE))
        b=io.BytesIO();im.convert("RGB").save(b,"JPEG",quality=72)
        return _Scaled(f,"data:image/jpeg;base64,"+base64.b64encode(b.getvalue()).decode())
    except Exception:return f
_build=_oc.build_payload
_oc.build_payload=lambda model,messages,images,max_tokens:_build(model,messages,[_shrink(f) for f in images],max_tokens)

# Background retains the bundled private client, consent and wire execution.
from ffdrive import mate
_stream=_oc.OpenAICompatibleProvider.stream
async def adapted(self,messages,*,images=(),tools=(),max_tokens=800):
    if self.model=="UI-Mate-9B" and images and messages and messages[-1].content.startswith("Task:"):
        try:
            line=await mate.Planner().predict(self,messages[-1].content,images[0])
        except (KeyError,ValueError,IndexError,TypeError):
            line='say "I could not resolve that private control safely."'
        yield line+"\n"
        return
    async for chunk in _stream(self,messages,images=images,tools=tools,max_tokens=max_tokens):
        yield chunk
_oc.OpenAICompatibleProvider.stream=adapted

current=ContextVar("current_command",default=None)
execute_original=WireSink.execute
BROWSERS={"msedge","chrome","firefox","brave"}
async def execute(self,cmd,frame):
    s=self.s
    if cmd.verb=="open" and getattr(s,"mode","")=="background" and s.owner:
        # The Windows 0.3 client has no `open`: handle it here with validated targets only.
        from ffdrive import launcher as L, winutil as wu
        text=cmd.args.get("text","").strip()
        target=(s.target_app or "").lower().removesuffix(".exe")
        site=L.resolve_url(text)
        if site and target in BROWSERS:
            ok=await asyncio.to_thread(wu.shell_open,target+".exe",site[0])
            print("Panel browser dispatch",ok,flush=True)
            return ExecResult(cmd,error=None if ok else "the browser could not open the page")
        if L.normalize(text) in (target,{"msedge":"edge"}.get(target,target)) or (L.resolve_app(text) or ("","",""))[2]==target+".exe":
            return ExecResult(cmd)  # already the app this session controls
        return ExecResult(cmd,error=f"background mode controls only {target}; it cannot open {text!r}. Use Drive mode for other apps")
    handle=current.set((s,cmd,frame))
    try:
        return await execute_original(self,cmd,frame)
    finally:
        current.reset(handle)
WireSink.execute=execute

original = Session.request
async def request(self,key,kind,timeout,**data):
    context=current.get()
    if (kind=="computer.commands" and context and context[0] is self and self.owner
        and self.private_capture and self.mode=="background" and len(data.get("cmds",[]))==1):
        item=data["cmds"][0]
        _,cmd,frame=context
        newest=self.ring.newest()
        if (item.get("cmd_id")==self.cmd_id and item.get("frame_seq")==frame.seq
            and cmd.verb not in ELEMENT_REF_VERBS and cmd.verb not in READS_ITS_FRAME
            and newest and newest.seq>frame.seq and self.clock.now()-newest.t<5
            and (frame.width,frame.height,frame.meta.get("display"))==
                (newest.width,newest.height,newest.meta.get("display"))
            and not self.frame_hold(frame) and not self.frame_hold(newest)):
            if stale(cmd,frame,newest,self.clock.now()):
                return {"ok":False,"error":"stale_target"}
            item["seq"]=item["frame_seq"]=newest.seq
        print("Panel dispatch",cmd.verb,"frame",frame.seq,"->",item.get("frame_seq"),flush=True)
    if kind != "confirm.request":
        return await original(self,key,kind,timeout,**data)
    if not (self.owner and self.private_capture and self.mode=="background" and self.target_app
            and data.get("confirm_id")==key and self.cmd_id and data.get("cmd_id")==self.cmd_id):
        return False
    child=None
    nonce=secrets.token_hex(24)
    command=self.cmd_id
    try:
        env={k:v for k,v in os.environ.items() if not k.startswith("FREEFALL_")}
        child=await asyncio.create_subprocess_exec(
            str(Path(os.environ["LOCALAPPDATA"])/"Programs/Python/Python315/python.exe"),
            "-I",str(Path(__file__).with_name("Approve.py")),
            stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW,env=env)
        payload=json.dumps([self.target_app,data["summary"],nonce]).encode()
        answer,_=await asyncio.wait_for(child.communicate(payload),min(timeout,60))
        return (child.returncode==0 and answer.strip()==nonce.encode() and self.cmd_id==command and self.owner)
    except Exception as e:
        print("Confirmation unavailable:",type(e).__name__,file=sys.stderr,flush=True)
        return False
    finally:
        if child and child.returncode is None:
            try: child.kill()
            except ProcessLookupError: pass
            await child.wait()
Session.request=request
sys.exit(main())
