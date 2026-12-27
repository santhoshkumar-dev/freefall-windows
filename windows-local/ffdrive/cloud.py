"""Cloud API adapters and Windows Credential Manager. Image payloads arrive only from approved capture paths."""

from __future__ import annotations

import ctypes
import hashlib
import json
import re
import socket
import ssl
import threading
import time
import uuid
from pathlib import Path
from ctypes import wintypes as w
from contextlib import contextmanager
from dataclasses import dataclass
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


class CloudError(RuntimeError):
    """A message safe to show in the UI. `code` is a fixed category for logs."""

    def __init__(self, message, code="refused", http=None, retry=None, detail=""):
        super().__init__(message)
        self.detail = detail or message  # for the person who sets it up. Never a value from a file
        self.retry = retry  # seconds the provider asked us to wait
        self.code, self.http = code, http


USED_UP = (
    "Your credits are used up. Say “buy credits”, or “I have a promo code”. Opening, scrolling and typing still work."
)
NOT_CONNECTED = "This PC is not connected to your account any more. Say “connect my account”."
NO_ACCESS = "My access to the planner is gone. Somebody has to set it up again on this PC. Opening, scrolling and typing still work."


class CloudConnectionError(CloudError):
    """A retryable failure before an HTTP response."""


@dataclass(frozen=True)
class Provider:
    name: str
    base: str
    protocol: str = "chat"
    discovery: bool = True
    streams: bool = False  # its answer is taken word by word, so that the first lines are carried out while the rest is still being written


class Providers(dict):
    """All that Freefall knows, and those that the user has added: “custom-1”. Each of these talks like OpenAI, at an address of its own."""

    OWN = re.compile(r"custom-\d{1,3}")

    def __missing__(self, code):
        if self.OWN.fullmatch(str(code)):
            return self["custom"]
        raise KeyError(code)

    def __contains__(self, code):
        return dict.__contains__(self, code) or bool(self.OWN.fullmatch(str(code)))

    def get(self, code, default=None):
        return self[code] if code in self else default


PROVIDERS = Providers(
    {
        "openai": Provider("OpenAI", "https://api.openai.com/v1", "responses"),
        "anthropic": Provider("Anthropic Claude", "https://api.anthropic.com/v1", "messages"),
        "gemini": Provider("Google Gemini", "https://generativelanguage.googleapis.com/v1beta", "gemini"),
        "xai": Provider("xAI Grok", "https://api.x.ai/v1"),
        "openrouter": Provider("OpenRouter", "https://openrouter.ai/api/v1"),
        "deepseek": Provider("DeepSeek", "https://api.deepseek.com"),
        "mistral": Provider("Mistral AI", "https://api.mistral.ai/v1"),
        "groq": Provider("Groq", "https://api.groq.com/openai/v1"),
        "together": Provider("Together AI", "https://api.together.ai/v1"),
        "cerebras": Provider("Cerebras", "https://api.cerebras.ai/v1"),
        "cohere": Provider("Cohere", "https://api.cohere.com", "cohere"),
        "fireworks": Provider("Fireworks AI", "https://api.fireworks.ai", streams=True),
        "moonshot": Provider("Moonshot AI / Kimi (international)", "https://api.moonshot.ai/v1"),
        "alibaba": Provider("Alibaba Cloud Model Studio", ""),
        "zai": Provider("Z.ai / GLM", "https://api.z.ai/api/paas/v4"),
        "azure": Provider("Azure OpenAI", "", "azure"),
        "foundry": Provider("Microsoft Foundry (testing)", "", "azure", False),
        "perplexity": Provider("Perplexity Agent API", "https://api.perplexity.ai/v1", "perplexity", False),
        "vertex": Provider("Vertex AI (Express mode)", "https://aiplatform.googleapis.com/v1", "gemini", False),
        "bedrock": Provider("Amazon Bedrock", "", discovery=False),
        # Their addresses answered on 2026-12-24
        "nvidia": Provider("NVIDIA NIM", "https://integrate.api.nvidia.com/v1"),
        "huggingface": Provider("Hugging Face", "https://router.huggingface.co/v1"),
        "vercel": Provider("Vercel AI Gateway", "https://ai-gateway.vercel.sh/v1"),
        "meta": Provider("Meta Llama API", "https://api.llama.com/compat/v1"),
        "deepinfra": Provider("DeepInfra", "https://api.deepinfra.com/v1/openai"),
        "nebius": Provider("Nebius Token Factory", "https://api.tokenfactory.nebius.com/v1"),
        "novita": Provider("Novita AI", "https://api.novita.ai/openai/v1"),
        "baseten": Provider("Baseten", "https://inference.baseten.co/v1"),
        "siliconflow": Provider("SiliconFlow", "https://api.siliconflow.com/v1"),
        "minimax": Provider("MiniMax", "https://api.minimax.io/v1"),
        "stepfun": Provider("StepFun", "https://api.stepfun.ai/v1"),
        "byteplus": Provider("BytePlus ModelArk", "https://ark.ap-southeast.bytepluses.com/api/v3"),
        "reka": Provider("Reka", "https://api.reka.ai/v1"),
        "featherless": Provider("Featherless", "https://api.featherless.ai/v1"),
        "friendli": Provider("FriendliAI", "https://api.friendli.ai/serverless/v1"),
        "venice": Provider("Venice", "https://api.venice.ai/api/v1"),
        "requesty": Provider("Requesty", "https://router.requesty.ai/v1"),
        "poe": Provider("Poe", "https://api.poe.com/v1"),
        "ollama": Provider("Ollama Cloud", "https://ollama.com/v1"),
        "scaleway": Provider("Scaleway", "https://api.scaleway.ai/v1"),
        "ovh": Provider("OVHcloud", "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1"),
        "aimlapi": Provider("AI/ML API", "https://api.aimlapi.com/v1"),
        "upstage": Provider("Upstage", "https://api.upstage.ai/v1"),
        "ai21": Provider("AI21", "https://api.ai21.com/studio/v1"),
        "custom": Provider("Custom provider", ""),
        "local": Provider("A model on this PC", ""),
        "freefall": Provider(
            "Freefall", "", discovery=False, streams=True
        ),  # the plan: the model of Fireworks through our own gateway, see office.py
    }
)

RECOMMENDED = {
    "gemini": "gemini-helium",
    "openai": "gpt-6.1-terra",
    "anthropic": "claude-haiku-5-5",
    "xai": "grok-4.7",
    "openrouter": "google/gemini-helium",
    "deepseek": "deepseek-flash",
    "mistral": "mistral-small-latest",
    "together": "deepseek-ai/DeepSeek-V4.1-Flash-1017-fast",
    "groq": "qwen/qwen3.8-27b",
    "cerebras": "gpt-oss-120b",
    "fireworks": "accounts/fireworks/models/deepseek-v4p1-flash-1214",  # as good as the ultrafast way to it, 0.2 s slower, for 40 % of the price (2026-12-26)
    "cohere": "command-a-plus-05-2026",
    "perplexity": "openai/gpt-6-luna",
    "moonshot": "kimi-k3.1-pro",
    "alibaba": "qwen-flash",
    "zai": "glm-5.4",
}
RECOMMENDED["freefall"] = RECOMMENDED["fireworks"]

# Its list has the models only, not these faster ways to them. On 2026-12-26 the first one cost 2.5 times as much as the plain model, for about 2.5 times the speed
ROUTERS = {
    "fireworks": (
        "accounts/fireworks/routers/deepseek-v4p1-flash-1214-ultrafast",
        "accounts/fireworks/routers/deepseek-v4p1-flash-1017-ultrafast",
    )
}


def coordinate_space(provider, model):
    """How this model writes screen positions. Measured on Groq on 2026-12-22: asked for a
    0-1000 scale, Qwen 3.8 still answered in pixels of the image it was sent."""
    # GPT-6 Luna did the same on Foundry. The other GPT-6 models are assumed to match.
    if provider == "openai" and str(model).startswith("gpt-6"):
        return "pixels"
    return "pixels" if provider == "foundry" or provider == "groq" and str(model).startswith("qwen/") else "norm1000"


def at_home(host):
    """This PC, or one in the same house. Only there an address without encryption will do."""
    host = str(host or "").lower().strip("[]")
    return host in ("localhost", "::1") or bool(
        re.fullmatch(
            r"127\.\d+\.\d+\.\d+|10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+|172\.(?:1[6-9]|2\d|3[01])\.\d+\.\d+", host
        )
    )


def keyless(provider, base):
    """Whether this one may work without a key: a model at home, or an own provider that wants none."""
    return provider == "local" or provider.startswith("custom") and bool(base)


def endpoint(provider, custom=""):
    spec = PROVIDERS[provider]
    if spec.base:
        return spec.base
    if provider == "freefall":
        from .office import CLOSED, gate

        if not (base := gate()):
            raise CloudError(CLOSED, "no_plan")
        return base
    try:
        url = urlsplit(custom.strip())
        port = url.port
    except ValueError:
        raise CloudError("Enter a valid HTTPS API base URL.") from None
    if (
        (provider == "local" or provider.startswith("custom"))
        and url.scheme == "http"
        and at_home(url.hostname)
        and port != 0
        and not (url.username or url.query or url.fragment)
        and re.fullmatch(r"(?:/[a-zA-Z0-9._~-]+)*/?", url.path)
        and ".." not in url.path
    ):
        # Windows looks for “localhost” at another address first, and that costs two seconds each time
        return f"http://{re.sub(r'^localhost(?=:|$)', '127.0.0.1', url.netloc.lower())}{url.path.rstrip('/')}"
    if provider == "local":
        raise CloudError("Enter the address of the model server, such as http://localhost:11434/v1.")
    if (
        url.scheme != "https"
        or not url.hostname
        or url.username is not None
        or port == 0
        or url.query
        or url.fragment
        or "\\" in custom
        or not re.fullmatch(r"[a-zA-Z0-9.-]+", url.hostname)
        or not re.fullmatch(r"(?:/[a-zA-Z0-9._~-]+)*/?", url.path)
        or any(part in (".", "..") for part in url.path.split("/"))
    ):
        raise CloudError("Use an HTTPS API base URL without credentials, query or fragment.")
    authority = url.hostname.lower() + (f":{port}" if port and port != 443 else "")
    path = url.path.rstrip("/")
    if provider in ("azure", "foundry") and (
        not re.fullmatch(r"[a-z0-9-]+\.(?:openai\.azure\.com|services\.ai\.azure\.com)", authority)
        or path != "/openai/v1"
    ):
        raise CloudError("Use the Azure resource HTTPS base URL ending in /openai/v1.")
    if provider == "alibaba" and (
        not re.fullmatch(r"(?:[a-z0-9.-]+\.maas|dashscope(?:-[a-z]+)?)\.aliyuncs\.com", authority)
        or path != "/compatible-mode/v1"
    ):
        raise CloudError("Use the Model Studio HTTPS endpoint ending in /compatible-mode/v1.")
    if provider == "bedrock" and (
        not re.fullmatch(r"bedrock-runtime\.[a-z0-9-]+\.amazonaws\.com", authority) or path != "/openai/v1"
    ):
        raise CloudError("Use the regional Bedrock Runtime HTTPS endpoint ending in /openai/v1.")
    return f"https://{authority}{path}"


class Credential(ctypes.Structure):
    _fields_ = [
        ("flags", w.DWORD),
        ("kind", w.DWORD),
        ("target", w.LPWSTR),
        ("comment", w.LPWSTR),
        ("written", w.FILETIME),
        ("size", w.DWORD),
        ("secret", ctypes.POINTER(ctypes.c_ubyte)),
        ("persist", w.DWORD),
        ("count", w.DWORD),
        ("attributes", ctypes.c_void_p),
        ("alias", w.LPWSTR),
        ("username", w.LPWSTR),
    ]


KEYS = Path(__file__).resolve().parents[1] / ".env.local"  # never part of the source


def key_in_file(provider):
    """The key of this provider from .env.local beside the program, such as FIREWORKS_API_KEY=…, for whoever keeps keys there. None: there is none."""
    try:
        text = KEYS.read_text("utf-8-sig")
    except (OSError, UnicodeError):
        return None
    found = re.search(
        rf"""(?im)^[ \t]*(?:export[ \t]+)?{re.escape(provider)}_API(?:_KEY)?[ \t]*[=:][ \t]*["']?([!-~]+?)["']?[ \t]*$""",
        text,
    )
    return found[1] if found else None


def credential(provider, base, operation="read", key=None):
    """ "read": the key to work with. "saved": only when it is kept in Windows."""
    if provider == "foundry":  # signs in with the chosen .env file; nothing is stored in Windows
        from .foundry import config

        if operation not in ("read", "saved"):
            raise CloudError("Foundry testing uses its .env file, not a saved key.")
        try:
            return "env-file" if endpoint(provider, config()["base"]) == base else None
        except CloudError:
            return None
    target = f"FreefallLocal/cloud/{provider}/{base}"
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    advapi.CredReadW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.POINTER(ctypes.POINTER(Credential))]
    advapi.CredWriteW.argtypes = [ctypes.POINTER(Credential), w.DWORD]
    advapi.CredDeleteW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD]
    advapi.CredFree.argtypes = [ctypes.c_void_p]
    advapi.CredFree.restype = None
    if operation == "save":
        if not key or not re.fullmatch(r"[!-~]{1,2048}", key):
            raise CloudError("Enter a valid API key.")
        raw = (ctypes.c_ubyte * len(key))(*key.encode("ascii"))
        item = Credential(kind=1, target=target, size=len(raw), secret=raw, persist=2)
        try:
            if advapi.CredWriteW(ctypes.byref(item), 0):
                return None
        finally:
            ctypes.memset(raw, 0, len(raw))
    elif operation == "remove":
        if advapi.CredDeleteW(target, 1, 0) or ctypes.get_last_error() == 1168:
            return None
    elif operation in ("read", "saved"):
        pointer = ctypes.POINTER(Credential)()
        if advapi.CredReadW(target, 1, 0, ctypes.byref(pointer)):
            try:
                return ctypes.string_at(pointer.contents.secret, pointer.contents.size).decode("ascii")
            finally:
                advapi.CredFree(pointer)
        if ctypes.get_last_error() == 1168:
            if operation == "read" and (kept := key_in_file(provider)):
                return kept
            return "none" if keyless(provider, base) else None
    raise CloudError(f"Windows Credential Manager could not complete the operation ({ctypes.get_last_error()}).")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


# Measured on 2026-12-22: Gemini answered a valid image request after 74 s under load.
# Giving up earlier throws away an answer that was already paid for. Stop never waits for this.
GENERATION_TIMEOUT = 100
PATIENT = 300  # seconds for a model at home, which may have to be loaded first


def quota_message(raw, retry_after=None):
    """Turn a provider's 429 details into plain words. Only whitelisted fields are read."""
    daily = limit = seconds = None
    if re.fullmatch(r"\d{1,7}(?:\.\d+)?", str(retry_after or "")):
        seconds = int(float(retry_after)) + 1
    try:
        error = json.loads(raw)["error"]
        if re.search(r"\((?:TPD|RPD)\)", str(error.get("message", ""))):  # Groq
            daily = ""
        for detail in error.get("details", []):
            for item in detail.get("violations", []):
                name = str(item.get("quotaId", ""))
                if "PerDay" in name:
                    daily = "free " if "FreeTier" in name else ""
                    limit = int(item["quotaValue"]) if str(item.get("quotaValue", "")).isdigit() else None
            wait = re.fullmatch(r"(\d{1,7})(?:\.\d+)?s", str(detail.get("retryDelay", "")))
            seconds = int(wait[1]) if wait else seconds
    except (ValueError, KeyError, TypeError, AttributeError):
        pass
    if seconds is None:
        again = "Try again later."
    elif seconds < 120:
        again = f"Try again in {seconds} seconds."
    elif seconds < 7200:
        again = f"Try again in about {round(seconds / 60)} minutes."
    else:
        again = f"It resets in about {round(seconds / 3600)} hours."
    if daily is None:
        return "Provider rate limit reached. " + again, "rate_limit", seconds
    size = f" of {limit} requests" if limit else ""
    return f"Today's {daily}limit{size} for this model is used up. {again}", "daily_quota", seconds


def refusal(status, detail=b"", after=None):
    """What to tell the user about an HTTP status."""
    messages = {
        400: "Request or model is incompatible.",
        404: "Model or endpoint is unavailable.",
        503: "The model is overloaded at the provider. Try again shortly.",
    }
    if status == 429:
        message, code, wait = quota_message(detail, after)
        return CloudError(message, code, status, wait)
    if status in (401, 403):
        return CloudError(
            NO_ACCESS,
            "no_access",
            status,
            detail="Credentials were rejected." if status == 401 else "Access is forbidden.",
        )
    if status == 402:
        return CloudError(
            "Your account at the AI provider is out of credit. Add some on their website, or choose another AI in the settings.",
            "no_credit",
            status,
        )
    if 300 <= status < 400:
        return CloudError("Provider redirect blocked.", "redirect", status)
    if status == 400 and b"prompt_cache" in detail[:4096]:
        return CloudError(messages[400], "cache_option", status)
    if status == 400 and re.search(rb"content_(?:filter|policy)", detail[:4096]):
        return CloudError("The provider blocked this request.", "provider_blocked", status)
    return CloudError(
        messages.get(status, f"Provider HTTP error ({status})."),
        "overloaded" if status == 503 else "http_error",
        status,
    )


def unreachable(cause):
    if isinstance(cause, ssl.SSLCertVerificationError):
        return CloudError("The provider TLS certificate could not be verified.", "tls")
    if isinstance(cause, socket.gaierror):
        return CloudConnectionError("Could not resolve the provider's hostname.", "dns")
    if isinstance(cause, TimeoutError):
        return CloudConnectionError("The provider connection timed out.", "timeout")
    return CloudConnectionError("Could not reach the provider over HTTPS.", "network")


class Kept:
    """`exchange` over one connection that stays open. A new secure connection costs up to a second,
    so `open` can be called as soon as somebody starts to speak."""

    REST = 50  # seconds after which the other side may have hung up already
    SILENT = 6  # seconds until the first sign of life of an answer that is written word by word. Of a thousand three never came, while the same question on a new line took one second
    taken = False  # a question is on its way over it
    hear = None  # is told the answer so far, whenever more of it has come, when the provider writes it word by word
    opening = 0  # so many are just opening it, or looking whether it is still there. A question may wait for that: a new line takes ten times as long

    def __init__(self, connect=None):
        self.connect = connect or (lambda host: HTTPSConnection(host, timeout=GENERATION_TIMEOUT))
        self.line, self.host, self.used, self.lock, self.count = None, None, 0.0, threading.Lock(), threading.Lock()

    @contextmanager
    def waking(self):
        """When somebody begins to speak and when the task begins, the same line is opened. The first one to be done must not say that it is ready for both."""
        with self.count:
            self.opening += 1
        try:
            yield
        finally:
            with self.count:
                self.opening -= 1

    def open(self, base):
        url = urlsplit(base)
        with self.waking(), self.lock:
            try:
                self._line(url.netloc, url.scheme)
            except OSError:
                self.close()  # the request itself will report it

    def _line(self, host, scheme="https"):
        """(connection, True when it is new)"""
        if self.line and self.host == host and time.monotonic() - self.used < self.REST:
            return self.line, False
        self.close()
        line = HTTPConnection(host, timeout=PATIENT) if scheme == "http" else self.connect(host)
        line.connect()
        self.line, self.host, self.used = line, host, time.monotonic()
        return line, True

    def close(self):
        line, self.line = self.line, None
        if line:
            line.close()

    def __call__(self, base, path, headers, body=None):
        url = urlsplit(base)
        head = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "Freefall/1.0",
            **headers,
        }
        data = None if body is None else json.dumps(body).encode("utf-8")
        hurry = (
            isinstance(body, dict) and bool(body.get("stream")) and (url.scheme != "http" or self.SILENT < 1)
        )  # a model at home may have to be loaded first
        with self.lock:
            try:
                while True:
                    line, new = self._line(url.netloc, url.scheme)
                    sock = line.sock
                    try:
                        if sock:
                            sock.settimeout(self.SILENT if hurry else line.timeout)
                        line.request("GET" if data is None else "POST", url.path + path, data, head)
                        reply = line.getresponse()
                        if reply.status == 200 and "event-stream" in (reply.headers.get("Content-Type") or ""):
                            written = self._written(reply, (lambda: sock.settimeout(line.timeout)) if sock else None)
                            self.used = time.monotonic()
                            return written
                        break
                    except TimeoutError:
                        self.close()
                        if not hurry:
                            raise
                        hurry = False  # it got stuck there, and nothing of it was heard: once more, on a new line
                    except (ConnectionError, HTTPException):
                        # Hung up while it was resting: the request was never read, so it may be sent once more.
                        self.close()
                        if new:
                            raise
                if sock:
                    sock.settimeout(line.timeout)
                raw = reply.read(4 * 1024 * 1024 + 1)
                self.used = time.monotonic()
            except (OSError, HTTPException) as exc:
                self.close()
                raise unreachable(exc) from None
            if reply.status != 200:
                raise refusal(reply.status, raw[:65536], reply.headers.get("Retry-After")) from None
            try:
                decoded = json.loads(raw) if len(raw) <= 4 * 1024 * 1024 else None
            except ValueError:
                raise CloudError("Provider returned invalid JSON.", "bad_json") from None
            if not isinstance(decoded, (dict, list)):
                raise CloudError("Unexpected provider response.", "bad_response")
            return decoded

    def _written(self, reply, alive=None):
        """An answer that comes word by word (/chat/completions). -> the same as if it had come at once. `alive()` is called at the first sign of life."""
        text, used, end, size = "", {}, None, 0
        try:
            while line := reply.readline(1024 * 1024):
                size += len(line)
                if alive and line.startswith(b"data:"):
                    alive = alive()
                if size > 32 * 1024 * 1024:
                    raise CloudError("Provider response exceeded the size limit.", "too_large")
                if not line.startswith(b"data:"):
                    continue
                data = line[5:].strip()
                if data == b"[DONE]":
                    reply.read(4096)  # up to its end, so that the line can be used again
                    break
                event = json.loads(data)
                if event.get("error"):
                    code = event["error"].get("code") if isinstance(event["error"], dict) else None
                    raise refusal(code if type(code) is int and 400 <= code < 600 else 500)
                used = event.get("usage") or used
                for choice in (event.get("choices") or [])[:1]:
                    more = str((choice.get("delta") or {}).get("content") or "")
                    text, end = text + more, choice.get("finish_reason") or end
                    if self.hear and (more or not text):
                        self.hear(text)  # a thought has no words of the answer, but it is a sign of life
                    if self.hear and choice.get("finish_reason") and text:
                        self.hear(text + "\n")  # all of its lines are there. What is only bookkeeping follows
        except (ValueError, AttributeError, TypeError):
            self.close()
            raise CloudError("Provider returned invalid JSON.", "bad_json") from None
        except CloudError:
            self.close()
            raise
        if not reply.isclosed():
            self.close()
        return {"choices": [{"message": {"content": text}, "finish_reason": end}], "usage": used}


def exchange(base, path, headers, body=None):
    opener = build_opener(ProxyHandler({}), NoRedirect())
    request = Request(
        base + path,
        data=None if body is None else json.dumps(body).encode("utf-8"),
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            # Groq's firewall refuses Python's default client name.
            "User-Agent": "Freefall/1.0",
            **headers,
        },
    )
    try:
        with opener.open(
            request, timeout=(PATIENT if base.startswith("http:") else GENERATION_TIMEOUT) if body is not None else 12
        ) as response:
            data = response.read(4 * 1024 * 1024 + 1)
        if len(data) > 4 * 1024 * 1024:
            raise CloudError("Provider response exceeded the size limit.", "too_large")
        decoded = json.loads(data)
        if not isinstance(decoded, (dict, list)):
            raise CloudError("Unexpected provider response.", "bad_response")
        return decoded
    except HTTPError as exc:
        status = exc.code
        detail, after = b"", exc.headers.get("Retry-After") if exc.headers else None
        if status == 429:
            try:
                detail = exc.read(65536)
            except OSError:
                pass
        exc.close()
        raise refusal(status, detail, after) from None
    except (URLError, OSError) as exc:
        raise unreachable(exc.reason if isinstance(exc, URLError) else exc) from None
    except (ValueError, UnicodeError):
        raise CloudError("Provider returned invalid JSON.", "bad_json") from None


class Client:
    def __init__(self, provider, custom="", *, transport=exchange, vault=credential, observe=None):
        self.provider = provider
        self.spec = PROVIDERS[provider]
        self.base = endpoint(provider, custom)
        self.transport = transport
        self.vault = vault
        self.observe = observe or (lambda stage, **fields: None)

    def request(self, path, body=None):
        key = self.vault(self.provider, self.base)
        if not key:
            raise CloudError("Save an API key for this provider in Models.", "no_key")
        if self.provider == "foundry" and self.vault is credential:
            from .foundry import token

            key = token()
        protocol = self.spec.protocol
        headers = (
            {"x-api-key": key, "anthropic-version": "2023-06-01"}
            if protocol == "messages"
            else {"x-goog-api-key": key}
            if protocol == "gemini"
            else {"api-key": key}
            if self.provider == "azure"
            else {"Authorization": f"Bearer {key}"}
        )
        if body is None:
            result = self.transport(self.base, path, headers, body)
        else:
            result = self._send(path, headers, body)
        if len(key) >= 8 and key in json.dumps(result, ensure_ascii=False):
            raise CloudError("Provider response contained credential material.", "credential_echo")
        return result

    def _send(self, path, headers, body):
        """One generation attempt. Each is counted before it leaves and never replayed."""
        from . import bench

        try:
            campaign = bench.load()
            if campaign and self.provider != campaign.provider:
                raise bench.BenchError("The benchmark is limited to its approved provider.")
            scripted = bool(campaign and campaign.script is not None)
            token = (
                campaign
                and not scripted
                and campaign.ledger.reserve(
                    run=campaign.run,
                    run_limit=campaign.max_calls,
                    reserve=campaign.reserve_calls,
                    case=campaign.case,
                    lane=campaign.lane,
                    provider=self.provider,
                    model=path.split("/models/")[-1].split(":")[0],
                    real=self.transport is exchange,
                )
            )
        except bench.BenchError as exc:
            raise CloudError(str(exc), "budget") from None
        request_id = token or uuid.uuid4().hex
        self.observe("request_start", request=request_id, scripted=scripted, bytes=len(json.dumps(body)))
        start = time.perf_counter()
        status, code, meters = None, "crash", {}
        try:
            result = (campaign.play if scripted else self.transport)(self.base, path, headers, body)
            status, code = 200, "ok"
            if isinstance(result, dict):
                meters = usage(result, self.spec.protocol, self.provider)
            return result
        except CloudError as exc:
            status, code = exc.http, exc.code
            if self.provider == "freefall" and status in (401, 402):
                raise CloudError(USED_UP if status == 402 else NOT_CONNECTED, code, status) from None
            raise
        finally:
            ms = round((time.perf_counter() - start) * 1000)
            self.observe("request_end", request=request_id, http=status, code=code, ms=ms)
            if token:
                campaign.ledger.outcome(token, http=status, code=code, ms=ms, usage=meters)

    def models(self):
        if not self.spec.discovery:
            raise CloudError(
                "This API does not offer model discovery here. Enter a model ID from the provider console."
            )

        def discover(path):
            try:
                return self.request(path)
            except CloudConnectionError:
                return self.request(path)

        if self.provider == "openrouter":
            discover("/key")
        found = {}
        protocol = self.spec.protocol
        model_path = "/v1/models" if protocol == "cohere" else "/models"
        if self.provider == "fireworks":
            model_path = "/v1/accounts/fireworks/models"
        query = "?endpoint=chat" if protocol == "cohere" else ""
        for _ in range(10):
            result = discover(model_path + query)
            field = "models" if protocol in ("cohere", "gemini") or self.provider == "fireworks" else "data"
            items = result.get(field) if isinstance(result, dict) else result if self.provider == "together" else None
            if not isinstance(items, list):
                raise CloudError("Provider returned an invalid model list.")
            for item in items:
                if not isinstance(item, dict):
                    continue
                model = item.get("id")
                if self.provider == "fireworks":
                    if not item.get("supportsServerless"):
                        continue
                    model = item.get("name")
                if protocol == "cohere":
                    if item.get("is_deprecated"):
                        continue
                    model = item.get("name")
                if protocol == "gemini":
                    if "generateContent" not in (item.get("supportedGenerationMethods") or []):
                        continue
                    model = str(item.get("name", "")).removeprefix("models/")
                    if re.search(r"(?:nano-banana|(?:^|[-.])(?:tts|image|live|embedding|transcribe)(?:[-.]|$))", model):
                        continue
                if self.provider == "together" and item.get("type") not in (None, "chat"):
                    continue
                if not valid_model(model):
                    continue
                arch = item.get("architecture") or {}
                modalities = arch.get("input_modalities") or item.get("input_modalities") or []
                found[model] = {
                    "id": model,
                    "context": item.get("context_length") or item.get("inputTokenLimit") or item.get("contextLength"),
                    "vision": "image" in modalities if modalities else None,
                    "pricing": item.get("pricing") if self.provider == "openrouter" else None,
                }
            if protocol == "cohere" and result.get("next_page_token"):
                query = "?" + urlencode({"endpoint": "chat", "page_token": result["next_page_token"]})
            elif (protocol == "gemini" or self.provider == "fireworks") and result.get("nextPageToken"):
                query = "?" + urlencode({"pageToken": result["nextPageToken"]})
            elif protocol == "messages" and result.get("has_more") and result.get("last_id"):
                query = "?" + urlencode({"after_id": result["last_id"]})
            else:
                break
        for model in ROUTERS.get(self.provider, ()):
            found.setdefault(model, {"id": model, "context": None, "vision": None, "pricing": None})
        return [found[model] for model in sorted(found)]

    unsparing = set()  # models that do not know the options for what is stored

    def with_computer(self, model, instruction, text, jpeg, effort, tool=True, history=()):
        """The same question with the computer tool of the model at hand. It may answer with lines, with the tool, or with both.
        Without `tool` it is the same question by the same way, only with the lines."""
        import base64

        before = [
            {"role": role, "content": [{"type": "output_text" if role == "assistant" else "input_text", "text": said}]}
            for role, said in history
        ]
        items = [{"role": "user", "content": [{"type": "input_text", "text": text}]}]
        if jpeg is not None:
            if not isinstance(jpeg, bytes) or not jpeg.startswith(b"\xff\xd8") or len(jpeg) > 3_000_000:
                raise CloudError("Invalid desktop image.", "bad_image")
            picture = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")
            if tool:
                # The picture comes as what the tool has just seen. Then the model acts at once, instead of asking for a picture first.
                items += [
                    {
                        "type": "computer_call",
                        "call_id": "call_0",
                        "status": "completed",
                        "actions": [{"type": "screenshot"}],
                        "pending_safety_checks": [],
                    },
                    {
                        "type": "computer_call_output",
                        "call_id": "call_0",
                        "output": {"type": "computer_screenshot", "detail": "original", "image_url": picture},
                    },
                ]
            else:
                items[0]["content"].append({"type": "input_image", "detail": "original", "image_url": picture})

        def body(sparing):
            """`sparing`: only the guide is stored for the next questions. To store costs a quarter more than to read, and no screen comes twice."""
            asked = {
                "model": model,
                "store": False,
                "reasoning": {"effort": effort or "low"},
                "max_output_tokens": {"medium": 5000, "high": 9000}.get(effort, 2000),
            }
            if tool:
                asked["tools"] = [{"type": "computer"}]
            if not sparing:
                return dict(asked, instructions=instruction, input=[*before, *items])
            mark = {"prompt_cache_breakpoint": {"mode": "explicit"}}
            guide = {"type": "input_text", "text": instruction, **(mark if len(instruction) > 4000 else {})}
            talk = [dict(one) for one in before]
            if sum(len(said) for _, said in history) > 3000:  # what was said before comes again with every question
                # Two marks: up to the older one it was stored with the last question, and is read again for a twentieth of the price. The newer one is for the
                # next question. With one alone all of it was stored anew each time and never read: 1.4 cent for a question instead of 0.3 (2026-12-25).
                for one in [one for one in talk if one["role"] == "user"][-2:]:
                    one["content"] = [{**one["content"][0], **mark}]
            return dict(
                asked,
                prompt_cache_options={"mode": "explicit"},
                input=[{"role": "developer", "content": [guide]}, *talk, *items],
            )

        sparing = (self.base, model) not in self.unsparing
        try:
            result = self.request("/responses", body(sparing))
        except CloudError as error:
            if error.code != "cache_option" or not sparing:
                raise
            self.unsparing.add((self.base, model))
            result = self.request("/responses", body(False))
        lines, acts, warned = [], [], ""
        for item in result.get("output") or [] if result.get("status") == "completed" else []:
            if item.get("type") == "message":
                lines += "".join(
                    part.get("text", "") for part in item.get("content", []) if part.get("type") == "output_text"
                ).splitlines()
            elif item.get("type") == "computer_call":
                if checks := item.get("pending_safety_checks"):
                    warned = str((checks[0] or {}).get("message") or "This page may try to mislead me.")
                acts += item.get("actions") or [item.get("action")]
        if warned:
            return [f"ask: {' '.join(warned.split())[:200]} Shall I go on?"], result, len(acts)
        ends = next(
            (n for n, line in enumerate(lines) if re.match(r"\s*(?:done|ask|stuck|watch)\b", line, re.I)), len(lines)
        )
        return [*lines[:ends], *computer_lines(acts), *lines[ends:]], result, len(acts)

    def generate(self, model, instruction, text, *, jpeg=None, effort=None, computer=False, respond=False, history=()):
        """`effort` is how long a reasoning model may think ("none", "low", "medium", "high"; "brief" is "medium" with an end to it). None keeps this provider's usual.
        `computer`: offer the model its own computer tool as well. `respond`: the same way without that tool, for the open line.
        `history`: what was said before, [("user" or "assistant", text)], one after the other in turn."""
        brief, effort = effort == "brief", "medium" if effort == "brief" else effort
        if (computer or respond) and self.provider in ("foundry", "openai") and valid_model(model):
            lines, result, acts = self.with_computer(model, instruction, text, jpeg, effort, computer, history)
            answer = "\n".join(lines).strip()
            self.observe("response", finish=finish_reason(result), chars=len(answer))
            if not answer or len(answer) > 12000:
                raise CloudError("The model gave no usable answer. Please try again.", "empty_answer")
            return answer, dict(usage(result, "responses", self.provider), **({"tool_calls": acts} if acts else {}))
        if not valid_model(model) or (self.provider == "openrouter" and model.startswith("openrouter/")):
            raise CloudError("Select a valid model in Models.")
        protocol = self.spec.protocol
        before = [{"role": role, "content": said} for role, said in history]
        messages = [{"role": "user", "content": text}]
        if jpeg is not None:
            import base64

            if not isinstance(jpeg, bytes) or not jpeg.startswith(b"\xff\xd8") or len(jpeg) > 3_000_000:
                raise CloudError("Invalid desktop image.", "bad_image")
            if protocol in ("cohere", "perplexity"):
                raise CloudError("This provider adapter does not yet support Drive images.")
            data = base64.b64encode(jpeg).decode("ascii")
            url = "data:image/jpeg;base64," + data
            if protocol == "messages":
                messages[0]["content"] = [
                    {"type": "text", "text": text},
                    {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": data}},
                ]
            elif protocol == "chat" or protocol == "azure":
                messages[0]["content"] = [
                    {"type": "text", "text": text},
                    {"type": "image_url", "image_url": {"url": url}},
                ]
        if protocol in ("responses", "perplexity"):
            body = {"model": model, "instructions": instruction, "input": text, "max_output_tokens": 800}
            if protocol == "responses":
                body["store"] = False
                if self.provider == "openai" and model.startswith("gpt-6"):
                    # Hidden reasoning counts toward this limit. At the default effort 800 can run out before any answer.
                    body["max_output_tokens"] = {"medium": 5000, "high": 9000}.get(effort, 2000)
                    body["reasoning"] = {"effort": effort or "low"}
                if jpeg is not None:
                    body["input"] = [
                        {
                            "role": "user",
                            "content": [
                                {"type": "input_text", "text": text},
                                {"type": "input_image", "image_url": url},
                            ],
                        }
                    ]
            if before:
                body["input"] = [*before, *(body["input"] if isinstance(body["input"], list) else messages)]
            result = self.request("/responses" if protocol == "responses" else "/agent", body)
            output = (
                [
                    part.get("text", "")
                    for item in result.get("output", [])
                    if item.get("type") == "message"
                    for part in item.get("content", [])
                    if part.get("type") == "output_text"
                ]
                if result.get("status") == "completed"
                else []
            )
        elif protocol == "messages":
            messages = [*before, *messages]
            guide = {
                "type": "text",
                "text": instruction,
                **({"cache_control": {"type": "ephemeral"}} if len(instruction) > 4000 else {}),
            }  # the guide is the same each time
            result = self.request(
                "/messages", {"model": model, "system": [guide], "messages": messages, "max_tokens": 2000}
            )
            output = (
                [part["text"] for part in result.get("content", []) if part.get("type") == "text"]
                if result.get("stop_reason") == "end_turn"
                else []
            )
        elif protocol == "gemini":
            prefix = "/publishers/google/models/" if self.provider == "vertex" else "/models/"
            config = {"maxOutputTokens": 2000}
            if self.provider == "gemini" and model == RECOMMENDED["gemini"]:
                config = {"maxOutputTokens": 2048, "thinkingConfig": {"thinkingLevel": "LOW"}}
            parts = [{"text": text}]
            if jpeg is not None:
                parts.append({"inlineData": {"mimeType": "image/jpeg", "data": data}})
            result = self.request(
                prefix + quote(model, safe="") + ":generateContent",
                {
                    "systemInstruction": {"parts": [{"text": instruction}]},
                    "contents": [
                        *(
                            {"role": "model" if role == "assistant" else "user", "parts": [{"text": said}]}
                            for role, said in history
                        ),
                        {"role": "user", "parts": parts},
                    ],
                    "generationConfig": config,
                },
            )
            candidates = result.get("candidates") or []
            output = (
                [p.get("text", "") for p in candidates[0].get("content", {}).get("parts", []) if not p.get("thought")]
                if candidates and candidates[0].get("finishReason") == "STOP"
                else []
            )
        elif protocol == "cohere":
            result = self.request(
                "/v2/chat",
                {
                    "model": model,
                    "max_tokens": 2000,
                    "messages": [{"role": "system", "content": instruction}, *before, *messages],
                },
            )
            output = (
                [
                    part.get("text", "")
                    for part in result.get("message", {}).get("content", [])
                    if part.get("type") == "text"
                ]
                if result.get("finish_reason") == "COMPLETE"
                else []
            )
        else:
            body = {
                "model": model,
                "max_tokens": 2000,
                "messages": [{"role": "system", "content": instruction}, *before, *messages],
            }
            if self.provider == "openrouter":
                body["provider"] = {"allow_fallbacks": False, "data_collection": "deny"}
            if self.provider == "groq":
                # The allowance counts toward the per-minute limit even when it is not used.
                body["max_completion_tokens"] = min(600, body.pop("max_tokens"))
                if model.startswith("qwen/"):
                    body["reasoning_effort"] = "none"  # one short command; saves time and quota
                    body["temperature"] = 0  # coordinates must not be sampled at random
            if self.provider == "azure":  # newer models there know only this name
                body["max_completion_tokens"] = body.pop("max_tokens")
            if self.provider == "foundry":  # a reasoning model: this field name is required
                body["max_completion_tokens"] = {"medium": 5000, "high": 9000}.get(effort, 2000)  # thinking counts too
                body.pop("max_tokens")
                body["reasoning_effort"] = effort or "low"
            if self.provider in ("fireworks", "freefall"):
                # It thinks far more than others at the same level: with "low" a simple command cost three times as much and was no better, and "low" was enough for
                # 8 of 8 hard tasks (2026-12-26). So each level is one lower here. Thinking counts toward the limit, and only what is used costs something.
                body.update(
                    reasoning_effort={"medium": "low", "high": "high"}.get(effort, "none"),
                    max_tokens=5000 if brief else {"medium": 16000, "high": 32768}.get(effort, 4000),
                    temperature=0,
                    prompt_cache_key=hashlib.sha256(instruction.encode("utf-8")).hexdigest()[:32],
                )  # the same guide goes to the same machine, which knows it already
            if self.spec.streams and isinstance(self.transport, Kept):
                body["stream"] = True
            path = (
                "/inference/v1/chat/completions" if self.provider in ("fireworks", "freefall") else "/chat/completions"
            )
            result = self.request(path, body)
            choices = result.get("choices") or []
            output = (
                [choices[0].get("message", {}).get("content")]
                if choices and choices[0].get("finish_reason") == "stop"
                else []
            )
        answer = "\n".join(part for part in output if isinstance(part, str)).strip()
        answer = re.sub(r"(?s)\A\s*<think>.*?</think>\s*", "", answer)  # some models at home think aloud
        finish = finish_reason(result)
        self.observe("response", finish=finish, chars=len(answer))
        if not answer or len(answer) > 12000:
            blocked = finish in ("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "RECITATION", "refusal", "content_filter")
            raise CloudError(
                "The provider blocked this request."
                if blocked
                else "The model gave no usable answer. Please try again.",
                "provider_blocked" if blocked else "empty_answer",
            )
        return answer, usage(result, protocol, self.provider)


def computer_lines(actions):
    """What the computer tool of a model wants done, in the lines that listed.py reads. So each of them goes through the same checks
    as everything else: which window is in front, which button lies there, whether the user asked for that."""
    names = dict(
        arrowleft="left",
        arrowright="right",
        arrowup="up",
        arrowdown="down",
        control="ctrl",
        cmd="ctrl",
        command="ctrl",
        meta="win",
        super="win",
        option="alt",
        esc="escape",
        ret="enter",
        pgup="pageup",
        pgdn="pagedown",
        page_up="pageup",
        page_down="pagedown",
        spacebar="space",
    )

    def key(name):
        name = str(name).strip().lower()
        return names.get(name, name)

    def spot(a):
        return f"{round(a['x'])},{round(a['y'])}"

    def held(a):
        keys = [key(k) for k in a.get("keys") or [] if key(k) in ("ctrl", "shift", "alt")]
        return " holding " + "+".join(dict.fromkeys(keys)) if keys else ""

    out = []
    for a in actions:
        kind = str((a or {}).get("type") or "")
        try:
            if kind == "click":
                button = a.get("button") or "left"
                if button in ("back", "forward"):
                    out.append("press alt+" + ("left" if button == "back" else "right"))
                else:
                    out.append(
                        f"{'right' if button == 'right' else 'click'} at {spot(a)}{held(a) or (' holding ctrl' if button in ('wheel', 'middle') else '')}"
                    )
            elif kind == "double_click":
                out.append(f"double at {spot(a)}{held(a)}")
            elif kind == "move":
                out.append(f"hover at {spot(a)}")
            elif kind == "drag":
                path = [(q["x"], q["y"]) if isinstance(q, dict) else tuple(q) for q in a["path"]]
                out.append("drag at " + " to ".join(f"{round(x)},{round(y)}" for x, y in path))
            elif kind == "scroll":
                across, down = a.get("scroll_x") or 0, a.get("scroll_y") or 0
                way = ("right" if across > 0 else "left") if abs(across) > abs(down) else "down" if down >= 0 else "up"
                out.append(f"scroll at {spot(a)} {way} {max(1, min(20, round(max(abs(across), abs(down)) / 100)))}")
            elif kind == "keypress":
                out.append("press " + "+".join(key(k) for k in a["keys"]))
            elif kind == "type":
                out.append("type: " + str(a["text"]).replace("\r", "").replace("\n", "\\n"))
            elif kind == "wait" or kind == "screenshot" and len(actions) == 1:
                out.append("wait")
        except (KeyError, TypeError, ValueError, IndexError):
            continue
    return out


def finish_reason(result):
    """The provider's own stop reason, as a short token that is safe to log."""
    first = next(iter(result.get("candidates") or result.get("choices") or []), None) or {}
    value = (
        first.get("finishReason")
        or first.get("finish_reason")
        or result.get("stop_reason")
        or result.get("finish_reason")
        or (result.get("promptFeedback") or {}).get("blockReason")
        or result.get("status")
    )
    return value if isinstance(value, str) and re.fullmatch(r"\w{1,40}", value) else None


def usage(result, protocol, provider):
    raw = result.get("usageMetadata" if protocol == "gemini" else "usage") or {}
    if protocol == "cohere":
        raw = raw.get("tokens") or {}
    details = raw.get("prompt_tokens_details") or raw.get("input_tokens_details") or {}
    reasoning = raw.get("completion_tokens_details") or raw.get("output_tokens_details") or {}
    fields = {
        "input": raw.get("input_tokens", raw.get("prompt_tokens", raw.get("promptTokenCount"))),
        "output": raw.get("output_tokens", raw.get("completion_tokens", raw.get("candidatesTokenCount"))),
        "cached": raw.get("cache_read_input_tokens", details.get("cached_tokens", raw.get("cachedContentTokenCount"))),
        "stored": details.get("cache_write_tokens"),
        "reasoning": reasoning.get("reasoning_tokens", raw.get("thoughtsTokenCount")),
    }
    meters = {name: value for name, value in fields.items() if type(value) is int and value >= 0}
    cost = raw.get("cost")
    if provider == "openrouter" and type(cost) in (int, float) and 0 <= cost < 10000:
        meters["reported_usd"] = cost
    return meters


def valid_model(model):
    return isinstance(model, str) and bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_./:@-]{0,199}", model))


def catalog_path(provider):
    if provider not in PROVIDERS:
        raise CloudError("Unknown provider.")
    return Path(__file__).resolve().parents[1] / "logs" / f"cloud-catalog-{provider}.json"


def read_catalog(provider, base):
    try:
        cached = json.loads(catalog_path(provider).read_text("utf-8"))
        if cached.get("base") == base:
            return [item for item in cached["models"] if valid_model(item["id"])]
    except (OSError, ValueError, AttributeError, TypeError, KeyError):
        pass
    return []


def write_catalog(provider, base, models):
    path = catalog_path(provider)
    path.parent.mkdir(exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"base": base, "models": models}), "utf-8")
    tmp.replace(path)


# Credentials and payment data, not every word that can appear near them: "the World Bank",
# "the revolt of 1857" and "pin this tab" are ordinary requests.
PROTECTED_TEXT = re.compile(
    r"\b(?:password|passphrase|passcode|otp|2fa|mfa|verification code|one[- ]time (?:code|pin)|recovery codes?|"
    r"authentication (?:code|key)|credentials?|api[- ]?key|private key|secret key|client secret|my secret|secret is|"
    r"(?:access|api|auth\w*|bearer|login|my|refresh|security|session) token|token is|"
    r"(?:my|your|our|atm|sim|enter|type|use)(?: the| my| a)? pin|pin (?:number|code|is|\d+)|"
    r"(?:credit|debit|bank|payment|gift|prepaid|charge|atm|cash|visa|amex|sim|id|identity|insurance|security|store|travel) card|"
    r"payment (?:details?|methods?|info\w*|page)|(?:make|send|enter|confirm|complete)(?: a| the| my)? payment|"
    r"(?:my|our|your) bank|bank (?:accounts?|details?|balance|login|transfer|statements?|app)|(?:net|online|internet|mobile) ?banking|"
    r"(?:open|visit|check|use|go to)(?: \w+){0,3} bank|"
    r"ssn|social security|(?:sign|log)[- ]?in (?:with|as|using))\b|"
    r"\b(?:code|pin|otp)\b[^\n]{0,16}\b\d{4,5}\b|\b\d{4,5} (?:to|as) (?:\w+ )?(?:unlock|continue|verify|confirm|log|sign)|"
    r"(?:\d[ -]?){6}|"
    r"(?:sk-|AIza|ghp_|github_pat_)[A-Za-z0-9_+/=-]{12,}|(?=[A-Za-z0-9_+/=-]*[0-9])(?=[A-Za-z0-9_+/=-]*[A-Z])[A-Za-z0-9_+/=-]{28,}",
    re.I,
)
_DATE = re.compile(r"\b(?:\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4})\b")
# What can be a password, a key or a number of somebody: there is a digit in it, and it is no year, date, time, price, count or place on the screen.
_VALUE = re.compile(
    r"(?<![\w#@/.,:+$€£₹-])(?!(?:19|20)\d\d(?![\w-]))(?!\d{1,4}(?:[-/.:,–]\d{1,4}){1,2}(?!\w))(?=\S*\d)[^\s\"“”()\[\],;|#•]{4,}"
)
_LAST = re.compile(
    r"(?i)(?:\bend(?:s|ing)?(?: in| with)?|\blast (?:four|4)(?: digits?)?(?: are| is)?|[•*x.…]{2,})\s*\d{2,4}\b"
)  # “ending in 4242” is what everybody may see


def valued(text):
    """Whether something in these words can be a password or a number of somebody."""
    return bool(_VALUE.search(_LAST.sub(" ", text)))


# ---- What a person says is judged by its meaning, not by single words: "reset my password" may go out, "my password is zebra" may not.
_TRY = " If I got that wrong, please say it another way."
WITHHELD = {
    "empty": "I didn't get any words. Please say it again.",
    "long": "That was too long for me. Please say it in shorter pieces.",
    "password": "That sounded like a password. It stays on this PC, so I did nothing with it." + _TRY,
    "code": "That sounded like a secret number. It stays on this PC, so I did nothing with it." + _TRY,
    "spelled": "That sounded like something spelled out, maybe a password. It stays on this PC, so I did nothing with it."
    + _TRY,
    "card": "That sounded like the number of a bank card or an ID. It stays on this PC, so I did nothing with it."
    + _TRY,
}
_TEENS = dict(
    zip(
        "ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(),
        map(str, range(10, 20)),
    )
)
_TENS = dict(zip("twenty thirty forty fifty sixty seventy eighty ninety".split(), "23456789"))
_LEAD = re.compile(r"^(?:(?:hey|ok|okay|so|and|please|freefall|free fall)\b[\s,.!]*)+", re.I)
_TAIL = re.compile(r"(?:[\s,.!?]*\b(?:please|thanks|thank you|okay))*[\s,.!?]*$", re.I)
_SUM = re.compile(r"\b(?:calculate|solve|what(?:'s| is)|how much|equals?|times|divided)\b", re.I)
# Numbers with these words before them are no secrets, however they are read out.
_HARMLESS = re.compile(
    r"\b(?:count|call|dial|ring|phone|mobile|whatsapp|text|message|order|invoice|bill|parcel|track(?:ing)?|ticket|booking|flight|train|bus|room|extension|"
    r"zip|postal|pages?|rows?|lines?|columns?|chapters?|questions?|numbers|channel|reference|serial|model)\b(?:\W+[\w']+){0,3}\W*$",
    re.I,
)
_WORD = (
    r"(?:pass[ -]?(?:words?|phrase|code)|passwd|pwd|passwort|kennwort|mot de passe|contrase(?:ñ|n)a|clave|api[ -]?key|(?:secret|private|recovery) key|"
    r"client secret|secret (?:word|phrase)|security answer|(?:access|api|auth\w*|bearer|login|refresh|security|session) token)"
)
_IS = r"(?:is|was|ist|war|lautet|hei(?:ß|ss)t|es|est|equals|(?:should|must|will) be|reads|says|starts with|begins with)"
_END = r"(?=\W*$|\s*[,.;!?]|\s+(?:and|but|so|or|in|on|at|for|when|if|because|again|twice|correctly|now|anymore|any more|by|since|und|oder|et|y)\b)"
# What can be said about a password without saying the password.
_STATE = re.compile(
    r"\W*(?:(?:already|now|also|still|always|very|not|being|nicht|pas|no)\s+)*(?:(?:too|no longer|at least|the same|supposed|zu|trop|"
    r"(?:on|in|under|with|from|near) (?:the|my|a|an|his|her|this|that|your))\s+\w|(?:"
    r"wrong|right|correct|incorrect|expired|safe|secure|weak|strong|saved|stored|kept|written|known|working|long enough|strong enough|longer|shorter|stronger|"
    r"the problem|lost|empty|missing|needed|required|entered|typed|"
    r"rejected|accepted|refused|forgotten|hidden|visible|shown|reset|changed|old|new|short|long|good|unique|different|invalid|valid|gone|unknown|"
    r"falsch|richtig|abgelaufen|weg|vergessen|incorrecta?|incorrecto|faux|oubli(?:é|e)|expir(?:é|e)|caducada|mala|olvidada)"
    + _END
    + ")",
    re.I,
)
# "password reset", "password on this page": the word belongs to something else.
_THING = (
    r"managers?|fields?|box(?:es)?|reset|pages?|prompts?|policy|policies|generators?|hints?|recovery|protect\w*|screen|dialog|window|entry|changed?|length|strength|"
    r"security|settings?|lists?|files?|links?|vault|app|tab|button|section|safe|hashing|rules?|options?|input|bar|line|import|export"
)
_ABOUT = (
    rf"(?:{_THING}|"
    r"vergessen|not|for|in|on|at|of|to|from|with|and|or|again|please|now|here|there|too|that|which|when|where|why|how|if|so|because|but|by|as|than|then|the|a|an|i|you|we|they|"
    r"is|was|are|ist|es|est|isn't|wasn't|does|doesn't|did|didn't|do|don't|has|hasn't|had|have|won't|will|would|must|should|can|cannot|can't|could|may|might|needs?|"
    r"keeps?|stopped|works?|worked|expired|expires|failed|twice|correctly|wrong|lost|safely|quickly|first|before|after|until|without|into|yet|sollte|nicht|muss|und)\b"
)
_NOBODY = r"(?:a|an|the|this|that|it|here|there|what|which|where|who|why|how|when|my|your|not|such|wo|wie|was)"
_SPOKEN = [
    re.compile(p, re.I)
    for p in (
        # "enter the password hunter2", "my password zebra"
        rf"(?:^|\b(?:my|the|with|type|enter|use|say|and|user\w*)\s+)(?:new |old |wi-?fi )?{_WORD}\s+(?!{_ABOUT})[^\W_]",
        rf"\b{_WORD}\s+(?:with\s+)?(?=[\w-]*\d)[\w-]",
        rf"\b(?:log[ -]?in|sign[ -]?in|user ?name|user|fill in)\b.{{1,40}}?\b{_WORD}\s+(?:with\s+)?(?!{_ABOUT})\w",
        # "zebra is the password"
        rf"(?<!\w)(?!{_NOBODY}\s)[\w'#$!@-]+\s+(?:is|was|ist)\s+(?:my|the|our|your|mein|das)\s+(?:new |old |wi-?fi )?{_WORD}(?!\s+{_ABOUT}|s)",
        rf"\bis\s+(?!{_NOBODY}\s)\S+\s+(?:a |an )?(?:good|strong|safe|secure|weak|bad)\s+{_WORD}(?!\s+{_ABOUT}|s)",
        rf"\b(?:use|take|set|have|want)\s+(?!(?:it|this|that|something|anything|my \w+|the same)\b)[^,.]{{1,60}}?\s+as\s+(?:my |the |a |our )?(?:new )?{_WORD}\b",
        rf"\b(?:type|enter|put|write|paste|fill in)\s+(?!(?:it|this|that|something|the cursor|my cursor|the focus|(?:my |the )?{_WORD}|my name|my e-?mail)\b)[^,.]{{1,60}}?\s+"
        rf"(?:in|into|for|as)\s+(?:my |the |a )?{_WORD}\b(?!s)",
        rf"\b(?:set|change|make|update|reset)\s+(?:my |the |our )?(?:\w+ )?{_WORD}\s+(?:(?:for|on|at|of)\s+(?:\w+\s+){{1,3}})?to\s+"
        rf"(?!(?:a|an|the|one|something|anything|be|make|get|new|stronger|another|my|keep|see)\b)\w",
        r"\b(?:log|sign)[ -]?in\s+(?:with|as|using)\s+[\w.@-]+(?:\s*,|\s+and|\s+slash)\s+(?!(?:google|microsoft|apple|facebook|github|e-?mail|wait|continue|stop)\b)\S+$",
        r"\b(?:log|sign)[ -]?in\s+(?:with|as|using)\s+[\w.@-]+\s+(?=\S*\d)\S+$",
        r"\bmy secret (?:is|:)\s*\w",
    )
]
# "my password for the bank is"
_NAMED = re.compile(
    rf"(?P<asked>\b(?:what|which|where|how|whether|was|wie|quel\w*|cu(?:á|a)l)\s+)?(?:\b(?:my|the|our|your|mein|das|mon|mi|la)\s+)?(?:[\w-]+\s+)?\b{_WORD}"
    rf"(?:\s*[:=]\s*|(?P<gap>(?:\s+(?!(?:when|if|because|and|but|so|while|where|why|how|must|{_IS})\b)[\w'-]+){{0,7}}?)\s+{_IS}\b\s*:?|'s\b|\s+c'est\b)"
    r"(?:\s+(?:actually|just|simply|really|currently|going to be)\b)?",
    re.I,
)
_CODE = r"(?:code|pin|otp|tan|passcode|c(?:ó|o)digo|geheimzahl)"
_PLAIN_CODE = (
    r"(?:zip|post(?:al)?|area|country|dial\w*|error|exit|status|promo\w*|discount|coupon|voucher|product|"
    r"item|order|booking|qr|bar|dress|vs|studio|source|colou?r|http|state|building)[ -]?"
)
_NUMBER = r"(?<![\w.])\d+(?:[ ,.-]{1,2}\d+)*(?!\w)"
_CODES = [
    re.compile(p, re.I)
    for p in (
        rf"(?P<plain>\b{_PLAIN_CODE})?\b{_CODE}\b(?:\s+(?:number|now|again)\b)?(?:\s*[:=,]?\s*|'s\s+|\s+(?:to|{_IS})\s*:?\s+)(?P<n>{_NUMBER})",
        rf"(?P<plain>\b{_PLAIN_CODE})?\b{_CODE}\b(?:\s+[\w']+){{1,8}}?\s+{_IS}\s+(?P<n>{_NUMBER})",
        rf"(?P<n>{_NUMBER})\W+(?:(?:is|was|as|for|in|into|that's|that is|it's|ist|es)\s+)(?:the |my |your |a |der |mein )?(?P<plain>\b{_PLAIN_CODE})?(?:\w+ )?{_CODE}\b(?! (?:to|that|which|of)\b)",
        rf"(?P<n>{_NUMBER})\s+(?:to|as)\s+(?:\w+ )?(?:unlock|continue|verify|confirm|log|sign)\b",
        rf"\b(?:unlock|(?:log|sign)[ -]?in)\b(?:\s+[\w']+){{0,3}}?\s+with\s+(?P<n>{_NUMBER})",
    )
]
_TOKENS = re.compile(
    r"\b(?:sk-|AIza|ghp_|github_pat_)[\w+/=-]{12,}|"
    r"(?<![\w+/=-])(?=[\w+/=-]*\d)(?=[\w+/=-]*[A-Z])(?=[\w+/=-]*[a-z])[A-Za-z0-9_+/=-]{28,}|"
    r"\b(?=[a-f]*\d)[0-9a-f]{32,}\b"
)
_REQUEST = re.compile(
    r"(?:open|close|click|scroll|go|stop|cancel|never|switch|show|hide|minimi\w+|maximi\w+|type|write|search|look|find|play|pause|read|tell|send|call|start|"
    r"what|which|where|when|who|why|how|is|are|can|could|do|does|please|undo|press|select|wait|help|yes|no|not|forget)\b",
    re.I,
)


def _luhn(number):
    return sum(d if i % 2 == 0 else sum(divmod(d * 2, 10)) for i, d in enumerate(map(int, reversed(number)))) % 10 == 0


def _numbers(text):
    """Number words as digits: "double four eight, twenty-nine" becomes "44 8, 29"."""
    from .spelling import DIGITS

    digit = "|".join(d for d in DIGITS if d != "null")
    one = lambda word: DIGITS.get(word.lower(), word)
    text = re.sub(
        rf"\b({'|'.join(_TENS)})(?:[ -]({digit}))?\b",
        lambda m: _TENS[m[1].lower()] + (one(m[2]) if m[2] else "0"),
        text,
        flags=re.I,
    )
    text = re.sub(rf"\b({'|'.join(_TEENS)})\b", lambda m: _TEENS[m[1].lower()], text, flags=re.I)
    text = re.sub(rf"\b({digit})\b", lambda m: one(m[1]), text, flags=re.I)
    text = re.sub(
        r"\b(double|triple) (\d)\b", lambda m: m[2] * (2 if m[1].lower() == "double" else 3), text, flags=re.I
    )
    return re.sub(r"(?<=\d)([ ,]+)oh?(?=[ ,]+\d)", r"\g<1>0", text, flags=re.I)


CLOCK = re.compile(
    r"\b(?:(?:[01]?\d|2[0-3])(?::[0-5]\d(?:\s*[ap]\.\s?m\b\.?)?|[. ][0-5]\d\s*[ap]\.\s?m\b\.?)|(?:1[0-2]|0?\d)\s*[ap]\.\s?m\b\.?)",
    re.I,
)


def _runs(text):
    """What is read out one after the other: (its kinds, where it begins). A word in Tamil or Hindi is one word, with the signs on its letters."""
    from .spelling import DIGITS, SYMBOLS, WORDS
    from .tongues import LETTERS, OTHER

    run, start = "", 0
    for m in [*re.finditer(rf"(?:[\w']|[{LETTERS}])+|[@#$€%&*+=\\/|~^<>]", text), None]:
        word = m[0].lower() if m else ""
        # n: "kilo", d: one digit, m: a longer number, s: a sign, l: one letter, t: a time of day
        kind = (
            "t"
            if word == "clocktime"
            else "n"
            if word in WORDS
            else "d"
            if word in DIGITS or word.isdigit() and len(word) == 1
            else "m"
            if word.isdigit()
            else "s"
            if word in SYMBOLS and word != "space" or word and not word[0].isalnum()
            else "l"
            if len(word) == 1 and word.isalpha() and not OTHER.match(word)
            else ""
        )
        if word in ("capital", "small", "uppercase", "lowercase", "letter", "digit", "double", "triple", "oh") and run:
            continue
        if kind == "s" and "n" not in run and _SUM.search(text):
            kind = ""
        if kind:
            start = start if run else m.start()
            run += kind
        elif run:
            yield run, start
            run = ""


def _spelled(text):
    """Four or more characters read out one after the other."""
    from .spelling import SYMBOLS

    text = re.sub(r"\bx[\s-]*rays?\b", "xray", text, flags=re.I)
    text = re.sub(r"\b([a-z])\s+(?:(?:as|is) (?:in|an?)|for|like)\s+\1[a-z]+\b", r"\1", text, flags=re.I)
    text = re.sub(r"\ba (?=\d|\w\w)", "", text)  # "a 4 star hotel"
    for name in sorted(SYMBOLS, key=len, reverse=True):
        if " " in name:
            text = re.sub(rf"\b{name}\b", "#", text, flags=re.I)
    # "2:30 p.m." is four characters to the ear, and no password, unless others stand beside it
    timed = re.sub(r"(?<=clocktime)\W+I (?=[a-z]{2})", " ", CLOCK.sub("clocktime", text))
    if all("t" not in run or len(run.replace("t", "")) < 2 for run, _ in _runs(timed)):
        text = timed
    for run, start in _runs(text):
        run = run.replace("t", "")
        told, plain = len(run) - run.count("s"), re.search("d{4}", run)
        if (
            (run.count("n") > 1 and len(run) > 3)
            or (told > 3 and re.search("[nl]", run))
            or (plain and not _HARMLESS.search(text[:start]))
        ):
            return True
    return False


def _secret(text):
    """What kind of secret this is, a key of WITHHELD, or ""."""
    text = _TAIL.sub("", _LEAD.sub("", text.replace("’", "'").strip()))
    mixed = any(
        all(re.search(p, t.strip("!?")) for p in (r"\d", "[A-Za-z]", "[#$!%&*?^]")) and not re.search(r"://|\.", t)
        for t in text.split()
    )  # "S0mmer!24"
    if mixed or _TOKENS.search(text) or any(p.search(text) for p in _SPOKEN):
        return "password"
    for m in _NAMED.finditer(text):
        rest = text[m.end() :]
        if (
            not (m["asked"] and not rest.strip())
            and not _STATE.match(rest)
            and not re.match(r"\W*(?:what|where|why|how)\b", rest, re.I)
            and not re.match(rf"\s*(?:{_THING})\b", m["gap"] or "", re.I)
        ):
            return "password"
    said = re.sub(r"\b(?:[01]?\d|2[0-3]):[0-5]\d\b", " x ", _DATE.sub(" x ", _numbers(text)))
    private = re.search(
        r"\b(?:social security|ssn|aadhaar|passport)\b(?:\W+\w+){0,4}?\W+\d(?:[ -]?\d){5,}|"
        r"\b(?:cvv|cvc|security code)\b(?:\W+\w+){0,2}?\W+\d{3,4}\b",
        said,
        re.I,
    )
    card = re.search(r"\b(?:card|visa|mastercard|american express|amex)\b", said, re.I)
    for m in re.finditer(_NUMBER, said):
        number = re.sub(r"\D", "", m[0])
        fours = re.match(r"[2-6]\d{3}([ -])\d{4}\1\d{4}\1\d{4}\b", m[0])
        if (
            fours
            or 13 <= len(number) <= 19
            and (card or number[0] in "23456" and _luhn(number) and not _HARMLESS.search(said[: m.start()]))
        ):
            return "card"
    if private:
        return "card"
    for pattern in _CODES:
        for m in pattern.finditer(said):
            plural = re.match(r" (?!(?:is|was|as|this|thanks|yes|has)\b)[a-z]{2,}s\b", said[m.end("n") :], re.I)
            verb = re.match(r"pin (?:19|20)\d\d \w", said, re.I)
            if 4 <= len(re.sub(r"\D", "", m["n"])) <= 8 and not m.groupdict().get("plain") and not plural and not verb:
                return "code"
    alone = re.fullmatch(
        rf"(?:(?:it's|it is|that's|and)\s+|(?P<typed>(?:type|enter|use|(?:the |my )?number is|it says)\s+))?(?P<n>{_NUMBER})",
        said,
        re.I,
    )
    if alone:
        number = re.sub(r"\D", "", alone["n"])
        if (
            (len(number) == 6 if alone["typed"] else 4 <= len(number) <= 8)
            and not number.endswith("00")
            and not re.fullmatch(r"(?:1[5-9]|20)\d\d", number)
        ):
            return "code"
    return "spelled" if _spelled(text) else ""


def withheld(text, before=""):
    """ "" when these words may leave this PC, else the sentence that says why they do not.

    `before` is what was heard just before: a pause cuts "my password is … zebra" in two."""
    text = text.strip()
    if not text or len(text) > 4000:
        return WITHHELD["long" if text else "empty"]
    kind = _secret(text)
    if not kind and before:
        from .spelling import characters

        before = before.strip(" .,!?")[-300:]
        told, unknown = characters(_numbers(text))
        asked_for = re.search(rf"\b(?:{_WORD}|{_CODE})\b(?:\s+[\w']+){{0,7}}?(?:\s+{_IS}|\s*:)$", before, re.I)
        if told and not unknown or asked_for and not _REQUEST.match(text):
            kind = _secret(before + (" " if asked_for else ", ") + text)
    return WITHHELD.get(kind, "")


def permits_text(text):
    return not withheld(text)
