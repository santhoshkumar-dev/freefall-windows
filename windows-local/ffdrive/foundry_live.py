"""Hands-free listening for Foundry. Finds each phrase on this PC, then sends only that phrase to Whisper.

The parent owns the microphone and every desktop action, exactly as with Gemini Live.
"""
import json
import queue
import sys
import threading
import time
from collections import deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ffdrive.cloud import CloudError

FRAME = 3200             # 100 ms of 16 kHz mono PCM
PAUSE = 8                # frames of quiet that end a phrase
SHORTEST = 3             # voiced frames; anything less is a click or a cough
LONGEST = 200            # 20 s
PER_MINUTE = 3           # the limit on the whisper deployment, read from Azure on 2026-12-22
INVENTED = ("thank you", "thanks for watching", "thank you for watching", "you", "bye")   # Whisper on near-silence


class Phrases:
    """Feed 100 ms frames. Returns "start", "long", "drop", a finished phrase as bytes, or None."""

    def __init__(self, detector):
        self.detector = detector
        self.lead = deque(maxlen=5)
        self.reset()

    def reset(self):
        self.sound, self.voiced, self.quiet = bytearray(), 0, 0
        self.lead.clear()
        self.detector.reset()

    def feed(self, frame):
        voice = self.detector.speech(frame, bool(self.sound))
        if not self.sound:
            self.lead.append(frame)
            if not voice:
                return None
            self.sound += b"".join(self.lead)
            self.voiced = 1
            return "start"
        self.sound += frame
        self.voiced += bool(voice)
        self.quiet = 0 if voice else self.quiet + 1
        if len(self.sound) >= LONGEST * FRAME:
            self.reset()
            return "long"
        if self.quiet < PAUSE:
            return None
        done, enough = bytes(self.sound[:-(PAUSE - 3) * FRAME]), self.voiced >= SHORTEST
        self.reset()
        return done if enough else "drop"


def listen(read, detector, transcribe, notify, clock=time.monotonic):
    phrases, sent, work = Phrases(detector), deque(maxlen=PER_MINUTE), queue.Queue()

    def send():
        while (pcm := work.get()) is not None:
            wait = 60 - (clock() - sent[0]) if len(sent) == PER_MINUTE else 0
            if wait > 0:       # never run a command late: it is dropped, and the user is told
                notify("notice", text=f"Not sent. Azure allows {PER_MINUTE} phrases a minute. Try again in {int(wait) + 1} s.")
            else:
                sent.append(clock())
                try:
                    text = transcribe(pcm)["transcript"]
                    if text.casefold().strip(" .!?") not in INVENTED:
                        notify("final", text=text)
                except CloudError as error:
                    notify("error" if error.code == "no_key" else "notice", text=str(error))
            notify("state", text="Listening")

    sender = threading.Thread(target=send, daemon=True)
    sender.start()
    notify("ready")
    while len(frame := read(FRAME)) == FRAME:
        found = phrases.feed(frame)
        if found in ("long", "drop") or isinstance(found, bytes):
            notify("quiet")
        if found == "start":
            notify("hearing")
            notify("state", text="Hearing you…")
        elif found == "long":
            notify("notice", text="That was longer than 20 seconds. Pause, then try a shorter command.")
        elif found == "drop":
            notify("nothing", voiced=0)
            notify("state", text="Listening")
        elif found:
            notify("state", text="Writing it down…")
            work.put(found)
    work.put(None)
    sender.join(30)


if __name__ == "__main__":
    def emit(event, **fields):
        print(json.dumps(dict(event=event, **fields)), flush=True)
    try:
        from ffdesk.silero import Silero
        from ffdrive.foundry import token, transcribe
        token()                 # sign in now, so the first phrase is not slowed down
        listen(sys.stdin.buffer.read, Silero(), transcribe, emit)
    except CloudError as failure:
        emit("error", text=str(failure))
    except Exception as failure:
        emit("error", text=f"Foundry listening stopped ({type(failure).__name__}).")
