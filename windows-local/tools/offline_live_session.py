"""Two phrases on one fake connection: words are kept when a new phrase interrupts the reply, and the line can be replaced."""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ffdrive.live_session import FRAME, Ear, session

LOUD, SILENT = b"\1" * FRAME, b"\0" * FRAME


class Detector:
    def speech(self, frame, talking): return frame == LOUD
    def reset(self): pass


async def main():
    sent, events, words = [], [], ["Open Paint", "Actually, Calculator"]
    answers = asyncio.Queue()
    answers.put_nowait({"setupComplete": {}})

    class Line:
        async def send(self, data):
            message = json.loads(data)
            sent.append(message)
            if "activityEnd" in message.get("realtimeInput", {}):
                # What the model says is never a command, and "interrupted" ends its reply, not our words.
                answers.put_nowait({"serverContent": {"outputTranscription": {"text": "Not a command"}, "interrupted": True}})
                answers.put_nowait({"serverContent": {"inputTranscription": {"text": words.pop(0)}, "turnComplete": True}})
                if not words:
                    answers.put_nowait({"goAway": {}})

        async def recv(self):
            return json.dumps(await answers.get())

    def notify(kind, **fields):
        events.append((kind, fields.get("text")))
    ear = Ear(Detector(), notify)
    line = asyncio.create_task(session(Line(), ear, notify))
    for frame in ([LOUD] * 8 + [SILENT] * 6) * 2:
        ear.feed(frame)
        await asyncio.sleep(.002)
    await asyncio.wait_for(line, 3)
    assert [text for kind, text in events if kind == "final"] == ["Open Paint", "Actually, Calculator"], events
    kinds = [kind for kind, _ in events]
    assert kinds.count("ready") == 1 and kinds.count("hearing") == kinds.count("quiet") == 2, events
    sound = [m["realtimeInput"]["audio"] for m in sent if "audio" in m.get("realtimeInput", {})]
    assert sound and all(part["mimeType"] == "audio/pcm;rate=16000" for part in sound)
    assert not ear.todo
    print("PASS one connection, both phrases, interruption, replacement")

asyncio.run(main())
