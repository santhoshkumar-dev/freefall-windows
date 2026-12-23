"""One approved push-to-talk turn over the Gemini Live API."""
import asyncio
import base64
import json
import logging
from urllib.parse import urlencode

from ffdrive.cloud import CloudError, credential, endpoint, usage

MODEL = "gemini-live-1"
MAX_INPUT = 32000 * 20
MAX_OUTPUT = 48000 * 45


async def conversation(pcm, connect, key, *, transcribe_only=False):
    if not 3200 <= len(pcm) <= MAX_INPUT or len(pcm) % 2:
        raise CloudError("Record a voice clip between 0.1 and 20 seconds.")
    url = ("wss://generativelanguage.googleapis.com/ws/"
           "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent?"
           + urlencode({"key": key}))
    instruction = ("Give a brief acknowledgement. The client will show the speech transcription for review."
                   if transcribe_only else
                   "Answer briefly. You cannot see or control this computer or verify actions on it.")
    setup = {"model": "models/" + MODEL,
             "generationConfig": {"responseModalities": ["AUDIO"]},
             "systemInstruction": {"parts": [{"text": instruction}]},
             "inputAudioTranscription": {}, "outputAudioTranscription": {},
             "realtimeInputConfig": {"automaticActivityDetection": {"disabled": True}}}
    async with asyncio.timeout(32):
        async with connect(url) as session:
            await session.send(json.dumps({"setup": setup}))
            opened = json.loads(await session.recv())
            if "setupComplete" not in opened:
                raise CloudError("Gemini Live did not open the audio session.")
            await session.send('{"realtimeInput":{"activityStart":{}}}')
            for offset in range(0, len(pcm), 3200):
                data = base64.b64encode(pcm[offset:offset + 3200]).decode("ascii")
                await session.send(json.dumps({"realtimeInput": {"audio": {
                    "data": data, "mimeType": "audio/pcm;rate=16000"}}}))
            await session.send('{"realtimeInput":{"activityEnd":{}}}')
            return await response(session, transcribe_only)


async def response(session, transcribe_only):
    answer, heard, audio = [], [], bytearray()
    meters = {}
    for _ in range(3000):
        message = json.loads(await session.recv())
        if "usageMetadata" in message:
            meters.update(usage(message, "gemini", "gemini"))
        content = message.get("serverContent") or {}
        if "goAway" in message or content.get("interrupted") or "toolCall" in message:
            raise CloudError("Gemini Live ended before the voice turn finished.")
        answer.append((content.get("outputTranscription") or {}).get("text", ""))
        heard.append((content.get("inputTranscription") or {}).get("text", ""))
        if not transcribe_only:
            for part in (content.get("modelTurn") or {}).get("parts", []):
                blob = part.get("inlineData") or {}
                mime = blob.get("mimeType", "").lower()
                if mime.startswith("audio/pcm") and ("rate=" not in mime or "rate=24000" in mime):
                    audio.extend(base64.b64decode(blob["data"], validate=True))
                    if len(audio) > MAX_OUTPUT:
                        raise CloudError("Gemini Live audio exceeded the playback limit.")
        if content.get("turnComplete"):
            text, transcript = "".join(answer).strip(), "".join(heard).strip()
            if not (transcript if transcribe_only else text or audio):
                raise CloudError("Gemini Live returned no complete voice response.")
            return {"answer": text[:12000], "transcript": transcript[:4000], "usage": meters,
                    "audio": base64.b64encode(audio).decode("ascii")}
    raise CloudError("Gemini Live sent too many messages.")


def run(pcm, transcribe_only=False):
    from websockets.asyncio.client import connect
    from . import bench
    if bench.load():
        raise CloudError("Live audio is off during a benchmark.", "budget")

    class DirectConnect(connect):
        def process_redirect(self, exc):
            return exc

    key = credential("gemini", endpoint("gemini"))
    if not key:
        raise CloudError("Save your Gemini API key in Settings → Models first.")
    logger = logging.getLogger("freefall.gemini.live")
    logger.disabled = True
    try:
        return asyncio.run(conversation(pcm, lambda uri: DirectConnect(
            uri, open_timeout=8, close_timeout=1, proxy=None, logger=logger), key,
            transcribe_only=transcribe_only))
    except TimeoutError:
        raise CloudError("Gemini Live timed out. Google may still bill for the turn.") from None
