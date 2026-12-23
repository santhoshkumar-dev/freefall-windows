"""Temporary testing: Microsoft Foundry, signed in with an existing project's .env file.

The file is named by `foundry_env` in desk-settings.json. It is read when a request is made.
Nothing from it is copied, shown or logged except the endpoint and the deployment name.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

SETTINGS = Path(__file__).resolve().parents[1] / "desk-settings.json"
SCOPE = "https://cognitiveservices.azure.com/.default"
NAMES = {"tenant": "AZURE_TENANT_ID", "client": "AZURE_CLIENT_ID", "secret": "AZURE_CLIENT_SECRET",
         "endpoint": "AZURE_OPENAI_ENDPOINT", "model": "AZURE_OPENAI_DEPLOYMENT_LUNA"}
_token = {"value": None, "until": 0.0, "file": None}


def env_path():
    try:
        value = json.loads(SETTINGS.read_text("utf-8-sig")).get("foundry_env")
    except (OSError, ValueError, AttributeError):
        value = None
    return Path(value) if isinstance(value, str) and value else None


def config(path=None):
    """The five settings, or a CloudError that names what is missing but never a value."""
    from .cloud import CloudError
    path = Path(path) if path else env_path()
    if not path:
        raise CloudError("Choose the .env file that holds the Foundry settings.", "no_key")
    try:
        text = path.read_text("utf-8-sig")
    except (OSError, UnicodeError):
        raise CloudError("The Foundry .env file could not be read.", "no_key") from None
    found = dict(re.findall(r"(?m)^[ \t]*(?:export[ \t]+)?(\w+)[ \t]*=[ \t]*(.*?)[ \t]*$", text))
    values = {key: found.get(name, "").strip("\"'") for key, name in NAMES.items()}
    missing = [NAMES[key] for key, value in values.items() if not value]
    if missing:
        raise CloudError("The Foundry .env file is missing " + ", ".join(missing) + ".", "no_key")
    if not re.fullmatch(r"[0-9a-fA-F-]{36}", values["tenant"]):
        raise CloudError("AZURE_TENANT_ID is not a tenant ID.", "no_key")
    values["base"] = values["endpoint"].rstrip("/") + "/openai/v1"
    return values


def token(path=None):
    """A short-lived access token, kept in this process's memory only."""
    from .cloud import CloudError, NoRedirect
    path = Path(path) if path else env_path()
    if _token["value"] and _token["file"] == path and time.monotonic() < _token["until"]:
        return _token["value"]
    values = config(path)
    form = urlencode({"client_id": values["client"], "client_secret": values["secret"],
                      "scope": SCOPE, "grant_type": "client_credentials"}).encode()
    request = Request(f"https://login.microsoftonline.com/{values['tenant']}/oauth2/v2.0/token", form,
                      {"Content-Type": "application/x-www-form-urlencoded", "User-Agent": "Freefall/1.0"})
    try:
        with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=15) as reply:
            result = json.loads(reply.read(65536))
        value, life = result["access_token"], int(result.get("expires_in", 600))
    except (OSError, ValueError, KeyError, TypeError):
        raise CloudError("Microsoft sign-in failed. Check the Foundry .env file.", "no_key") from None
    _token.update(value=value, until=time.monotonic() + max(60, life - 300), file=path)
    return value


WHISPER = "whisper"      # deployment name; Luna itself accepts only text and images
WHISPER_API = "2024-10-21"


def loudest(pcm):
    """The loudest 100 ms of 16 kHz mono PCM, as RMS. Whisper invents words when given silence."""
    from array import array
    samples = array("h", pcm[:len(pcm) // 2 * 2])
    return max((sum(s * s for s in samples[i:i + 1600]) / len(samples[i:i + 1600])) ** .5
               for i in range(0, len(samples), 1600)) if samples else 0


def transcribe(pcm, *, opener=None):
    """One finished recording to text, on the same Azure resource as the model."""
    import io
    import uuid
    import wave
    from . import bench
    from .cloud import CloudError, NoRedirect, endpoint
    if bench.load():
        raise CloudError("Live audio is off during a benchmark.", "budget")
    if loudest(pcm) < 150:
        raise CloudError("No speech heard. Check the microphone and try again.")
    base = endpoint("foundry", config()["base"]).removesuffix("/v1")      # checks this is an Azure host
    sound = io.BytesIO()
    with wave.open(sound, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", ""))
        wav.writeframes(pcm)
    edge = uuid.uuid4().hex
    fields = "".join(f'--{edge}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'
                     for name, value in (("language", "en"), ("response_format", "json"), ("temperature", "0")))
    body = (fields + f'--{edge}\r\nContent-Disposition: form-data; name="file"; filename="speech.wav"\r\n'
            "Content-Type: audio/wav\r\n\r\n").encode() + sound.getvalue() + f"\r\n--{edge}--\r\n".encode()
    request = Request(f"{base}/deployments/{WHISPER}/audio/transcriptions?api-version={WHISPER_API}", body,
                      {"Authorization": "Bearer " + token(), "Content-Type": f"multipart/form-data; boundary={edge}",
                       "User-Agent": "Freefall/1.0"})
    try:
        with (opener or build_opener(ProxyHandler({}), NoRedirect())).open(request, timeout=25) as reply:
            text = json.loads(reply.read(65536))["text"].strip()
    except (OSError, ValueError, KeyError, AttributeError) as error:
        status = getattr(error, "code", None)
        raise CloudError("The Foundry speech model is busy. Try again in a minute." if status == 429
                         else "The Foundry speech model did not answer" + (f" ({status})." if status else ".")) from None
    if not text:
        raise CloudError("No speech heard. Check the microphone and try again.")
    return {"transcript": text, "answer": "", "audio": "", "usage": {}}
