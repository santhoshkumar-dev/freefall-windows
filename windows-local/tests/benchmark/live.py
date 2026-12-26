"""Real websites for the tests: a guest Edge of its own, and a second look at what is really on its pages.

Freefall works as always, with the mouse, the keyboard and what Windows tells about the controls. The tests ask the
browser itself what happened (its debugging port, open on this PC only), so a check never relies on what Freefall says.
Nothing here clicks, types or scrolls: it only looks.
"""

import json
import socket
import time
import urllib.request

import talk


def port():
    with socket.socket() as one:
        one.bind(("127.0.0.1", 0))
        return one.getsockname()[1]


class Browser(talk.Place):
    """The guest browser of the tests, which also answers questions about its pages."""

    def start(self, url="about:blank"):
        if not getattr(self, "port", 0):
            self.port = port()
            self.args.append(f"--remote-debugging-port={self.port}")
        super().start(url)

    def tabs(self):
        """Every page that is open, the one used last first."""
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/json/list", timeout=5) as answer:
            return [
                one
                for one in json.load(answer)
                if one["type"] == "page"
                and not one["url"].startswith(("edge://", "devtools://", "chrome-extension://"))
            ]

    def ask(self, method, tab=None, patience=8, **params):
        """One question to a page. A page that asks "Leave site?" is let go: that belongs to the end of a case, never to a task."""
        return self.talk_to(tab, lambda put: put(method, **params), patience, leave=method == "Page.navigate")

    def talk_to(self, tab, questions, patience=8, leave=False):
        """Several questions one after the other, over one line: what a page hands out is only known there."""
        from websockets.sync.client import connect

        tab = tab or self.front()
        if not tab:
            return {}
        end = time.monotonic() + patience
        with connect(tab["webSocketDebuggerUrl"], open_timeout=5, close_timeout=1, max_size=None) as line:

            def put(method, **params):
                put.count += 1
                mine = put.count
                line.send(json.dumps(dict(id=mine, method=method, params=params)))
                while time.monotonic() < end:
                    answer = json.loads(line.recv(timeout=patience))
                    if answer.get("id") == mine:
                        return answer.get("result") or {}
                    if answer.get("method") == "Page.javascriptDialogOpening" and leave:
                        line.send(
                            json.dumps(dict(id=9999, method="Page.handleJavaScriptDialog", params=dict(accept=True)))
                        )
                return {}

            put.count = 0
            if leave:
                put("Page.enable")
            return questions(put)

    def playing(self, tab=None):
        """What the page in front plays. Some keep their player out of the page itself, so the browser is asked for every player that there is."""

        def look(put):
            kind = put("Runtime.evaluate", expression="HTMLMediaElement.prototype").get("result", {}).get("objectId")
            every = (
                put("Runtime.queryObjects", prototypeObjectId=kind).get("objects", {}).get("objectId") if kind else None
            )
            return (
                put("Runtime.callFunctionOn", objectId=every, functionDeclaration=PLAYING, returnByValue=True)
                .get("result", {})
                .get("value")
                if every
                else None
            )

        try:
            return self.talk_to(tab, look) or {}
        except (OSError, TimeoutError, ValueError, KeyError):
            return {}

    def fresh(self, *urls):
        """The pages of the case before are left first. One with music would ask, and stay."""
        if self.edge.poll() is None:
            for tab in self.tabs():
                try:
                    self.ask("Page.navigate", tab, 4, url="about:blank")
                except (OSError, TimeoutError, ValueError):
                    pass
        super().fresh(*urls)

    def js(self, code, tab=None, patience=8):
        """What an expression is on the page in front. None when the page does not answer."""
        try:
            return (
                self.ask("Runtime.evaluate", tab, patience, expression=code, returnByValue=True, awaitPromise=True)
                .get("result", {})
                .get("value")
            )
        except (OSError, TimeoutError, ValueError, KeyError) as problem:
            return None if not isinstance(problem, KeyboardInterrupt) else None

    def front(self):
        """The page that a person sees."""
        tabs = self.tabs()
        if len(tabs) > 1:
            for tab in tabs:
                if self.js("document.visibilityState==='visible'", tab, 1.5):
                    return tab
        return tabs[0] if tabs else None

    def url(self):
        return (self.front() or {}).get("url", "")

    def visited(self):
        """The addresses of the page in front, from the first to the one it shows now."""
        return [one["url"] for one in self.ask("Page.getNavigationHistory").get("entries", [])]

    def ready(self, code, seconds=20):
        """Wait until something is on the page."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if self.js(code):
                return True
            time.sleep(0.25)
        return False


class Quiet:
    """The sound of the PC is low while the tests run, and as before afterwards, also after a crash."""

    file = talk.OUT / "volume-before.txt"

    def __init__(self, level=3):
        from ffdrive import steps
        from voice_bench import World

        self.steps = steps
        self.before = int(self.file.read_text()) if self.file.exists() else World.volume()
        self.file.write_text(str(self.before))
        steps.volume(str(level))

    def restore(self):
        self.steps.volume(str(self.before))
        self.file.unlink(missing_ok=True)


# ---------------------------------------------------------------------------- what is on a page, for the one who tests

SEEN = """(e=>{const r=e.getBoundingClientRect();return r.width>2&&r.height>2&&r.top>=110&&r.bottom<=innerHeight-90&&r.left>=0&&r.right<=innerWidth+2})"""
MUSIC = (
    """[...document.querySelectorAll('ytmusic-responsive-list-item-renderer,ytmusic-two-row-item-renderer')].filter(%s).map(e=>{
 const r=e.getBoundingClientRect(),t=e.querySelector('.title');
 return {title:(t?.innerText||'').trim(),sub:(e.querySelector('.secondary-flex-columns,.subtitle')?.innerText||'').trim().replace(/\\s+/g,' '),
  kind:e.tagName.includes('TWO')?'card':'row',href:e.querySelector('a[href*="watch"],a[href*="list="],a[href*="browse"]')?.getAttribute('href')||'',y:Math.round(r.top),x:Math.round(r.left)}})"""
    % SEEN
)
VIDEOS = (
    """[...document.querySelectorAll('ytd-rich-item-renderer,ytd-video-renderer,yt-lockup-view-model,ytd-compact-video-renderer')].filter(%s).map(e=>{
 const r=e.getBoundingClientRect(),t=e.querySelector('#video-title,h3');return {title:(t?.innerText||'').trim(),href:e.querySelector('a[href*="watch"],a[href*="shorts"]')?.getAttribute('href')||'',y:Math.round(r.top),x:Math.round(r.left)}})"""
    % SEEN
)
PLAYING = """function(){const v=[...this].sort((a,b)=>(b.readyState-a.readyState)||(b.duration||0)-(a.duration||0))[0],m=navigator.mediaSession?.metadata;
 return {on:!!v&&!v.paused&&!v.ended&&v.readyState>2,at:v?Math.round(v.currentTime):0,title:m?.title||'',artist:m?.artist||'',
  bar:(document.querySelector('ytmusic-player-bar .title')?.innerText||document.querySelector('ytd-watch-metadata h1')?.innerText||'').trim(),
  ad:!!document.querySelector('.ad-showing,ytmusic-player[ad-showing_]'),full:!!document.fullscreenElement}}"""
NO_AD = """(()=>{const v=document.querySelector('.ad-showing video,ytmusic-player[ad-showing_] video');if(v&&v.duration)v.currentTime=v.duration-.2;return !!v})()"""
