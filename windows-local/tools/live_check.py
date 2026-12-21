"""Submit explicitly listed local direct tasks through an already authorized Freefall window."""
import sys, time, json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ffdrive import winutil as w,uia,router

def submit(task, question=None):
    if question:
        assert question==router._CALC_QUESTION and router.parse("Calculate\nYou asked: "+question+"\nThe user answered: "+task).kind=="calculate"
    assert question or router.parse(task), "Unknown route"
    a=next(a for a in w.top_windows() if a.title=="Freefall" and a.exe=="pythonw.exe")
    def guard():
        return w.user32.GetForegroundWindow()==a.hwnd and w.input_desktop().lower()=="default"
    def entries():
        return {e["title"]:e for e in uia.inspect(a,table=True)[1]}
    assert w.focus(a.hwnd)
    time.sleep(.45)
    e=entries()
    assert (("Waiting for you" in e and question in e) if question else "Ready" in e) and any(k.startswith("Drive active") for k in e)
    old=set(Path("logs/runs").glob("*.jsonl"))
    assert uia.perform(a,e["Ask Freefall"],"el_set",task,guard)=="ok"
    time.sleep(.6)
    def check(e,el):
        return e["title"]=="Ask Freefall" and uia.prop(el,30045)==task
    assert uia.inspect(a,table=True,visit=check)[2]
    assert uia.perform(a,entries()["Run"],"el_press","",guard)=="ok"
    for i in range(140):
        time.sleep(.25)
        for f in set(Path("logs/runs").glob("*.jsonl"))-old:
            lines=f.read_text("utf8").splitlines()
            if not lines or task not in lines[0]: continue
            if '"result"' in lines[-1]:
                res=json.loads(lines[-1])
                print(f.name,res["status"],res["summary"],res["total_ms"],flush=True)
                if res["status"]=="stopped": raise SystemExit
                time.sleep(1)
                return res
    raise TimeoutError(task)

if __name__=="__main__":
    for task in sys.argv[1:]:
        submit(task)
