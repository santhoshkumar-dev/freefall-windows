import sys,time
sys.path.insert(0,'tools')
from live_check import submit,w,uia,router
from ffdrive import media
print("notepad",any("வணக்கம் Freefall 2026" in w.window_text_deep(a.hwnd) for a in w.windows_of('notepad.exe')))
print("wiki",[(media.address(a) or "")[:85] for a in w.windows_of("msedge.exe") if "Wikipedia" in a.title])
for q in sys.argv[1:]:
    task="Search YouTube Music for "+q
    plan=router.parse(task)
    assert plan and plan.kind=="search" and not plan.play
    submit(task)
    for a in w.windows_of("msedge.exe"):
        entries=media.loaded(a,plan.url)
        if entries:
            print(q,a.hwnd,"target",media.result(entries,q,a.rect),"buttons",[e["title"][:75] for e in entries if e["layer"]=="document" and e["role"]=="AXButton" and e["title"].startswith("Play ")][:4],flush=True)
            break
    else: print("No verified page",q,flush=True)
