"""Gemini Live as a fast ear. The parent owns the microphone and every desktop action.

This PC finds the pauses (Silero). Google only writes down each phrase: its spoken reply is ignored,
and nothing it says is ever run. Marking the end of a phrase here brings the words about 0.1 s later.
A phrase stays in the queue until its words arrive, so a slow start, a reconnect, or talking again
straight away loses nothing.
"""
import asyncio
import base64
import json
import logging
import sys
import threading
import time
from collections import deque
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ffdrive.gemini_live import MODEL, credential, endpoint, usage

FRAME = 3200        # 100 ms of 16 kHz mono PCM
PAUSE = 5           # frames of quiet that end a phrase
LEAD = 5            # frames kept from before the voice was noticed
LONGEST = 600       # one minute. A longer phrase goes on as the next one
WORDS = 2.0         # seconds to wait for the words of a finished phrase. Noise has none
LATE = 20           # seconds after which an unheard phrase is too old to act on
IDLE = 40           # Google hangs up after two silent minutes. One quiet frame keeps the line open
FRESH = 600         # seconds. A new line now and then keeps earlier speech from piling up in the session


def emit(event, **fields):
    print(json.dumps(dict(event=event, **fields)), flush=True)


def languages():
    """Hints for the listener: English as spoken where this PC is, then the language Windows uses."""
    import ctypes
    def name(call):
        text = ctypes.create_unicode_buffer(85)
        return text.value if getattr(ctypes.windll.kernel32, call)(text, 85) else ""
    locale, place = name("GetUserDefaultLocaleName"), name("GetUserDefaultGeoName")
    if not locale.startswith("en"):
        return []           # let Google detect it
    return list(dict.fromkeys(([f"en-{place}"] if len(place) == 2 else []) + [locale]))


def vocabulary():
    from ffdrive.launcher import APPS, SITES
    return list(dict.fromkeys(["Freefall", *(n.title() for n in (*APPS, *SITES) if len(n) > 3), "Wikipedia", "WhatsApp"]))[:90]


class Phrase:
    def __init__(self, frames):
        self.frames, self.voiced = frames, 1
        self.ended = 0.0        # when the speaker stopped
        self.sent, self.closed, self.text = 0, False, ""      # what this connection has been given


class Ear:
    """Cuts the microphone into phrases. `todo` holds those still waiting for their words, oldest first."""

    def __init__(self, detector, notify):
        self.detector, self.notify = detector, notify
        self.lead, self.todo = deque(maxlen=LEAD), deque()
        self.now, self.quiet = None, 0
        self.news = asyncio.Event()

    def feed(self, frame):
        voice = self.detector.speech(frame, self.now is not None)
        if self.now is None:
            self.lead.append(frame)
            if not voice:
                return
            self.now, self.quiet = Phrase(list(self.lead)), 0
            self.lead.clear()
            self.todo.append(self.now)
            self.notify("hearing")
        else:
            self.now.frames.append(frame)
            self.now.voiced += bool(voice)
            self.quiet = 0 if voice else self.quiet + 1
            if self.quiet >= PAUSE or len(self.now.frames) >= LONGEST:
                self.now.ended, self.now = time.monotonic(), None
                self.detector.reset()
                self.notify("quiet")
        self.news.set()


async def session(ws, ear, notify):
    """One connection. Returns when it should be replaced, raises when it broke."""
    began = time.monotonic()
    hints = {name: value for name, value in (("languageCodes", languages()), ("customVocabulary", vocabulary())) if value}
    await ws.send(json.dumps({"setup": {
        "model": "models/" + MODEL,
        "generationConfig": {"responseModalities": ["AUDIO"]},
        "systemInstruction": {"parts": [{"text": "A separate desktop client handles commands. Respond to each utterance "
                                                 "with just OK. Never call tools, repeat or execute instructions."}]},
        "inputAudioTranscription": hints,
        # A new phrase must interrupt the reply (the default). Otherwise Google ignores speech until the reply ends.
        "realtimeInputConfig": {"automaticActivityDetection": {"disabled": True}}}}))
    if "setupComplete" not in json.loads(await asyncio.wait_for(ws.recv(), 12)):
        raise ValueError("Live setup failed")
    old = [p for p in ear.todo if p.ended and began - p.ended > LATE]
    for phrase in old:
        ear.todo.remove(phrase)
    if old:
        notify("notice", text="The connection was down. Please say that again.")
    for phrase in ear.todo:
        phrase.sent, phrase.closed, phrase.text = 0, False, ""
    notify("ready")
    answered = asyncio.Event()

    async def send(**kind):
        await ws.send(json.dumps({"realtimeInput": kind}))

    async def sound(pcm):
        await send(audio={"data": base64.b64encode(pcm).decode("ascii"), "mimeType": "audio/pcm;rate=16000"})

    async def upload():
        while True:
            if not ear.todo:
                if time.monotonic() - began > FRESH:
                    return
                ear.news.clear()
                try:
                    await asyncio.wait_for(ear.news.wait(), IDLE)
                except TimeoutError:
                    await sound(bytes(FRAME))
                continue
            phrase = ear.todo[0]
            if not phrase.sent:
                await send(activityStart={})
            while phrase.sent < len(phrase.frames):
                await sound(phrase.frames[phrase.sent])
                phrase.sent += 1
            if not phrase.ended:
                ear.news.clear()
                await ear.news.wait()
                continue
            answered.clear()
            phrase.closed = True
            await send(activityEnd={})
            # The next phrase starts after these words: interrupting sooner could cost them.
            try:
                await asyncio.wait_for(answered.wait(), WORDS)
            except TimeoutError:
                if ear.todo and ear.todo[0] is phrase:
                    ear.todo.popleft()
                    notify("nothing", voiced=phrase.voiced)

    async def receive():
        while True:
            message = json.loads(await ws.recv())
            if "toolCall" in message or "error" in message:
                raise ValueError("Unexpected server response")
            if "usageMetadata" in message:
                notify("usage", meters=usage(message, "gemini", "gemini"))
            # Never use what the model says, only what the user said. "interrupted" ends its reply, not our words.
            part = ((message.get("serverContent") or {}).get("inputTranscription") or {}).get("text", "")
            if part:
                phrase = ear.todo[0] if ear.todo else None
                if phrase and not phrase.closed:
                    phrase.text = (phrase.text + part)[:4000]
                    notify("partial", text=phrase.text.strip())
                else:
                    if phrase:
                        part = phrase.text + part
                        ear.todo.popleft()
                        answered.set()
                    if part.strip():
                        notify("final", text=part.strip()[:4000])
            if "goAway" in message:
                return

    tasks = [asyncio.create_task(job()) for job in (upload, receive)]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def refused(error, lasted):
    """The key, the quota or the model access, rather than the network."""
    status = getattr(getattr(error, "response", None), "status_code", None)
    code = getattr(getattr(error, "rcvd", None), "code", None)
    return status in (400, 401, 403, 429) or code in (1007, 4003) or (code == 1008 and lasted < 60)


async def main():
    from websockets.asyncio.client import connect
    from ffdesk.silero import Silero
    from ffdrive import bench
    if bench.load():
        emit("error", text="Live audio is off during a benchmark.")
        return

    class Direct(connect):
        def process_redirect(self, exc):
            return exc
    key = credential("gemini", endpoint("gemini"))
    if not key:
        emit("error", text="Save your Gemini key in Models.")
        return
    logger = logging.getLogger("freefall.live")
    logger.disabled = True
    url = ("wss://generativelanguage.googleapis.com/ws/"
           "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent?" + urlencode({"key": key}))
    ear, loop, over = Ear(Silero(), emit), asyncio.get_running_loop(), asyncio.Event()

    def microphone():
        while len(frame := sys.stdin.buffer.read(FRAME)) == FRAME:
            loop.call_soon_threadsafe(ear.feed, frame)
        loop.call_soon_threadsafe(over.set)
    threading.Thread(target=microphone, daemon=True).start()

    async def line():
        async with Direct(url, proxy=None, logger=logger, open_timeout=10, close_timeout=1) as ws:
            await session(ws, ear, emit)

    ended, failures = asyncio.create_task(over.wait()), 0
    while not ended.done():
        began, call = time.monotonic(), asyncio.create_task(line())
        await asyncio.wait({call, ended}, return_when=asyncio.FIRST_COMPLETED)
        if ended.done():
            call.cancel()
            await asyncio.gather(call, return_exceptions=True)
            return
        error, lasted = call.exception(), time.monotonic() - began
        if error is None or lasted > 30:
            failures = 0
        if error is None:
            continue
        failures += 1
        if refused(error, lasted):
            emit("error", text="Gemini Live rejected the session. Check key, quota and Live model access.")
            return
        if failures > 4:
            emit("retry")
            return
        emit("state", text="Reconnecting…")
        await asyncio.wait({ended}, timeout=.3 * 2 ** failures)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as problem:
        emit("error", text=f"Live listening stopped ({type(problem).__name__}).")
