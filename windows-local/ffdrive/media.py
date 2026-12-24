"""Local Edge media status and accessible YouTube Music result selection."""
import json
import re
import subprocess
import unicodedata
from difflib import SequenceMatcher

_SCRIPT = r"""
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask=[System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
 $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and
 $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
} | Select-Object -First 1
function Resolve-Operation($operation,$type) {
 $task=$asTask.MakeGenericMethod($type).Invoke($null,@($operation))
 if (!$task.Wait(1200)) { throw 'Media timeout' }
 $task.Result
}
$type=[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media.Control,ContentType=WindowsRuntime]
$manager=Resolve-Operation ($type::RequestAsync()) $type
$targets=@()
$rows=@(foreach ($session in $manager.GetSessions()) {
 $source=$session.SourceAppUserModelId
 if ($source -notmatch '^(MSEdge|msedge.exe|Microsoft.MicrosoftEdge_.*!MicrosoftEdge)$') {continue}
 $targets+=$session
 $meta=Resolve-Operation ($session.TryGetMediaPropertiesAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties,Windows.Media.Control,ContentType=WindowsRuntime])
 [pscustomobject]@{title=$meta.Title;artist=$meta.Artist;state=$session.GetPlaybackInfo().PlaybackStatus.ToString();source=$source}
})
ConvertTo-Json -InputObject $rows -Compress
"""


def sessions():
    try:
        result = subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',_SCRIPT],
                                capture_output=True, timeout=4, check=True,
                                creationflags=subprocess.CREATE_NO_WINDOW)
        return json.loads(result.stdout.decode('utf-8-sig'))
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def key(value):
    value = unicodedata.normalize('NFKC', value or '').casefold().replace('&','and')
    return ''.join(c for c in value if unicodedata.category(c)[0] in 'LNM')


def matches(query, title, artist=''):
    name, sep, who = query.casefold().rpartition(' by ')
    title = re.sub(r'\s*\((?:from\s+[^)]*soundtrack|official (?:audio|video|music video))\)\s*$', '', title or '', flags=re.I)
    a, b = key(name if sep else query), key(title)
    return bool(a and b and (a == b or (min(len(a),len(b)) >= 10 and
                abs(len(a)-len(b)) == 1 and SequenceMatcher(None,a,b).ratio() >= .95))
                and (not sep or (key(who) and key(who) == key(artist))))


def status(rows, query):
    if rows is None:
        return 'Unavailable'
    hits = [r['state'] for r in rows if matches(query,r['title'],r['artist'])]
    return hits[0] if len(hits)==1 else 'Ambiguous' if hits else 'Unrelated'


def result(entries, query, window, *, identity=False):
    """Require a matching accessible result row under a search heading."""
    top, height = window[1], window[3]-window[1]
    content = [e for e in entries if e.get('layer')=='document'
               and top + height*.12 < e['rect'][1] < top + height*.80]
    tabs = [e for e in content if e["role"]=="AXTab" and key(e["title"])=="songs"]
    if not tabs:
        return None
    # Result rows have a named Play button and a Song label. Exclude the
    # right-hand recommendation column and the left navigation rail.
    left = min(e["rect"][0] for e in content if e["role"]=="AXTab")
    filtered = tabs[0].get("selected") and any(a["role"]=="AXStaticText" and a["title"]=="Songs"
                    and a["rect"][1]>tabs[0]["rect"][1] for a in content)
    for e in content:
        x,y,w,h = e["rect"]
        if not (e["enabled"] and e["role"]=="AXButton" and y>tabs[0]["rect"][1]
                and left <= x < left+(window[2]-window[0])*.2
                and e["title"].casefold().startswith("play ")):
            continue
        title,sep,artist = e["title"][5:].rpartition(" - ")
        if not sep or not matches(query,title,artist):
            continue
        if filtered or any(a["role"]=="AXStaticText" and key(a["title"])=="song"
               and x < a["rect"][0] < x+5*w and y-h/2 <= a["rect"][1] < y+h
               for a in content):
            point=x+w//2,y+h//2
            return (point,title,artist) if identity else point
    return None


def address(win, focused=False):
    from . import uia
    found = None
    def visit(e,el):
        nonlocal found
        if e["layer"] is None and e["role"]=="AXTextField" and e["title"]=="Address and search bar":
            if not focused or uia.prop(el,30008) is True:
                found = uia.prop(el,30045) or ""
            return True
    try:
        uia.inspect(win,table=True,documents=True,visit=visit,timeout=.6)
    except (OSError,ValueError):
        return None
    return found


def loaded(win, url):
    from urllib.parse import urlsplit, parse_qs
    current = urlsplit(address(win) or "")
    expected = urlsplit(url)
    if (current.scheme,current.netloc,current.path,parse_qs(current.query).get("q")) != (
            "https",expected.netloc,expected.path,parse_qs(expected.query).get("q")):
        return []
    from . import uia
    try:
        def inspect_result(e,el):
            if e["layer"]=="document" and e["role"]=="AXTab" and e["title"]=="Songs":
                e["selected"]=uia.prop(el,30079) is True
            if e["layer"]=="document" and e["role"]=="AXComboBox" and e["title"].startswith("Search songs"):
                e["query"]=uia.prop(el,30045)
        entries = uia.inspect(win,table=True,documents=True,timeout=1.25,visit=inspect_result)[1]
        if not any(e.get("query") in parse_qs(expected.query).get("q",[]) for e in entries):
            return []
    except (OSError,ValueError):
        return []
    if any(e["layer"]=="document" and e["role"]=="AXTab" and key(e["title"])=="songs" for e in entries):
        return entries
    return []


def control(action):
    """Pause, play or skip in the app that plays now, whichever it is. Says what is playing afterwards."""
    method={"pause":"TryPauseAsync","play":"TryPlayAsync","next":"TrySkipNextAsync","previous":"TrySkipPreviousAsync"}[action]
    script=_SCRIPT.split("$targets=@()")[0]+r"""
$session=$manager.GetCurrentSession()
if (!$session) {exit 2}
$before=(Resolve-Operation ($session.TryGetMediaPropertiesAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties,Windows.Media.Control,ContentType=WindowsRuntime])).Title
if (!(Resolve-Operation ($session.METHOD()) ([bool]))) {exit 3}
for ($i=0;$i -lt 20;$i++) {
 $state=$session.GetPlaybackInfo().PlaybackStatus.ToString()
 if ('ACTION' -eq 'pause' -and $state -eq 'Paused') {exit 0}
 if ('ACTION' -eq 'play' -and $state -eq 'Playing') {exit 0}
 if ('ACTION' -in 'next','previous') {
  $now=(Resolve-Operation ($session.TryGetMediaPropertiesAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties,Windows.Media.Control,ContentType=WindowsRuntime])).Title
  if ($now -ne $before) {exit 0}
 }
 Start-Sleep -Milliseconds 80
}
exit 4
""".replace("METHOD",method).replace("ACTION",action)
    try:
        code=subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",script],capture_output=True,timeout=8,
                            creationflags=subprocess.CREATE_NO_WINDOW).returncode
    except subprocess.SubprocessError:
        code=4
    if code==2:
        raise OSError("Nothing is playing.")
    if code:
        raise OSError("The player did not react.")
    return {"pause":"Paused.","play":"Playing.","next":"Next one.","previous":"Previous one."}[action]


def transport(action,guard):
    """Resolve one Edge session, obtain a fresh guard, then request an explicit state."""
    desired = {"pause":"Paused","resume":"Playing"}[action]
    script = _SCRIPT.split("ConvertTo-Json")[0] + r"""
if ($targets.Count -ne 1) {exit 2}
$target=$targets[0]
$state=$rows[0].state
if ($state -notin 'Playing','Paused') {exit 3}
if ($state -ne 'DESIRED') {
 [Console]::WriteLine('ready')
 if ([Console]::ReadLine() -ne 'go') {exit 4}
 if ($target.GetPlaybackInfo().PlaybackStatus.ToString() -ne $state) {exit 5}
 $ok=Resolve-Operation ($target.METHOD()) ([bool])
 if (!$ok) {exit 6}
}
for ($i=0;$i -lt 15;$i++) {
 if ($target.GetPlaybackInfo().PlaybackStatus.ToString() -eq 'DESIRED') {
   [Console]::WriteLine('verified')
   exit 0
 }
 Start-Sleep -Milliseconds 80
}
""".replace("DESIRED",desired).replace("METHOD","TryPauseAsync" if action=="pause" else "TryPlayAsync")
    import queue,threading
    with subprocess.Popen(["powershell.exe","-NoProfile","-NonInteractive","-Command",script],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW) as proc:
        messages=queue.Queue()
        def read():
            for line in proc.stdout:
                messages.put(line.strip())
            messages.put(b"")
        threading.Thread(target=read,daemon=True).start()
        try:
            msg=messages.get(timeout=4)
            if msg==b"ready":
                if not guard():
                    return False
                proc.stdin.write(b"go\n")
                proc.stdin.flush()
                msg=messages.get(timeout=4)
            return msg==b"verified" and guard()
        except (OSError,queue.Empty):
            return False
        finally:
            if proc.poll() is None:
                proc.kill()


def select_songs(win,url,guard):
    """Select the page's Songs tab using the UIA SelectionItem pattern."""
    from . import uia
    if not loaded(win,url):
        return False
    def visit(e,el):
        if not (e["layer"]=="document" and e["role"]=="AXTab" and e["title"]=="Songs" and e["enabled"]):
            return False
        if uia.prop(el,30079) is True:
            return True
        pattern=uia.interface(el,16,(uia.I,),10010)
        if not pattern:
            return False
        try:
            if guard():
                uia.call(pattern,3)
                return True
        finally:
            uia.release(pattern)
        return False
    return bool(uia.inspect(win,table=True,documents=True,visit=visit)[2])
