"""Cloud API adapters and Windows Credential Manager. Image payloads arrive only from approved capture paths."""
from __future__ import annotations

import ctypes
import json
import re
import socket
import ssl
import time
import uuid
from pathlib import Path
from ctypes import wintypes as w
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


class CloudError(RuntimeError):
    """A message safe to show in the UI. `code` is a fixed category for logs."""

    def __init__(self, message, code="refused", http=None, retry=None):
        super().__init__(message)
        self.retry = retry      # seconds the provider asked us to wait
        self.code, self.http = code, http


class CloudConnectionError(CloudError):
    """A retryable failure before an HTTP response."""


@dataclass(frozen=True)
class Provider:
    name: str
    base: str
    protocol: str = "chat"
    discovery: bool = True


PROVIDERS = {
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
    "fireworks": Provider("Fireworks AI", "https://api.fireworks.ai"),
    "moonshot": Provider("Moonshot AI / Kimi (international)", "https://api.moonshot.ai/v1"),
    "alibaba": Provider("Alibaba Cloud Model Studio", ""),
    "zai": Provider("Z.ai / GLM", "https://api.z.ai/api/paas/v4"),
    "azure": Provider("Azure OpenAI", "", "azure"),
    "foundry": Provider("Microsoft Foundry (testing)", "", "azure", False),
    "perplexity": Provider("Perplexity Agent API", "https://api.perplexity.ai/v1", "perplexity", False),
    "vertex": Provider("Vertex AI (Express mode)", "https://aiplatform.googleapis.com/v1", "gemini", False),
    "bedrock": Provider("Amazon Bedrock", "", discovery=False),
    "custom": Provider("Custom OpenAI-compatible", ""),
}

RECOMMENDED = {
    "gemini": "gemini-helium",
    "openai": "gpt-6.2-sol",
    "anthropic": "claude-haiku-5-5",
    "xai": "grok-4.7",
    "openrouter": "google/gemini-helium",
    "deepseek": "deepseek-flash",
    "mistral": "mistral-small-latest",
    "together": "deepseek-ai/DeepSeek-V4.1-Flash-1017-fast",
    "groq": "qwen/qwen3.8-27b",
    "cerebras": "gpt-oss-120b",
    "fireworks": "accounts/fireworks/models/deepseek-v4p1-flash-1017",
    "cohere": "command-a-plus-05-2026",
    "perplexity": "openai/gpt-6-luna",
    "moonshot": "kimi-k3.1-pro",
    "alibaba": "qwen-flash",
    "zai": "glm-5.4",
}

def coordinate_space(provider, model):
    """How this model writes screen positions. Measured on Groq on 2026-12-22: asked for a
    0-1000 scale, Qwen 3.8 still answered in pixels of the image it was sent."""
    return "pixels" if provider == "foundry" or provider == "groq" and str(model).startswith("qwen/") else "norm1000"


def endpoint(provider, custom=""):
    spec = PROVIDERS[provider]
    if spec.base:
        return spec.base
    try:
        url = urlsplit(custom.strip())
        port = url.port
    except ValueError:
        raise CloudError("Enter a valid HTTPS API base URL.") from None
    if (url.scheme != "https" or not url.hostname or url.username is not None
            or port == 0 or url.query or url.fragment or "\\" in custom
            or not re.fullmatch(r"[a-zA-Z0-9.-]+", url.hostname)
            or not re.fullmatch(r"(?:/[a-zA-Z0-9._~-]+)*/?", url.path)
            or any(part in (".", "..") for part in url.path.split("/"))):
        raise CloudError("Use an HTTPS API base URL without credentials, query or fragment.")
    authority = url.hostname.lower() + (f":{port}" if port and port != 443 else "")
    path = url.path.rstrip("/")
    if provider in ("azure", "foundry") and (
            not re.fullmatch(r"[a-z0-9-]+\.(?:openai\.azure\.com|services\.ai\.azure\.com)", authority)
            or path != "/openai/v1"):
        raise CloudError("Use the Azure resource HTTPS base URL ending in /openai/v1.")
    if provider == "alibaba" and (
            not re.fullmatch(r"(?:[a-z0-9.-]+\.maas|dashscope(?:-[a-z]+)?)\.aliyuncs\.com", authority)
            or path != "/compatible-mode/v1"):
        raise CloudError("Use the Model Studio HTTPS endpoint ending in /compatible-mode/v1.")
    if provider == "bedrock" and (
            not re.fullmatch(r"bedrock-runtime\.[a-z0-9-]+\.amazonaws\.com", authority)
            or path != "/openai/v1"):
        raise CloudError("Use the regional Bedrock Runtime HTTPS endpoint ending in /openai/v1.")
    return f"https://{authority}{path}"


class Credential(ctypes.Structure):
    _fields_ = [
        ("flags", w.DWORD), ("kind", w.DWORD), ("target", w.LPWSTR),
        ("comment", w.LPWSTR), ("written", w.FILETIME), ("size", w.DWORD),
        ("secret", ctypes.POINTER(ctypes.c_ubyte)), ("persist", w.DWORD),
        ("count", w.DWORD), ("attributes", ctypes.c_void_p),
        ("alias", w.LPWSTR), ("username", w.LPWSTR),
    ]


def credential(provider, base, operation="read", key=None):
    if provider == "foundry":      # signs in with the chosen .env file; nothing is stored in Windows
        from .foundry import config
        if operation != "read":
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
    elif operation == "read":
        pointer = ctypes.POINTER(Credential)()
        if advapi.CredReadW(target, 1, 0, ctypes.byref(pointer)):
            try:
                return ctypes.string_at(pointer.contents.secret, pointer.contents.size).decode("ascii")
            finally:
                advapi.CredFree(pointer)
        if ctypes.get_last_error() == 1168:
            return None
    raise CloudError(f"Windows Credential Manager could not complete the operation ({ctypes.get_last_error()}).")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


# Measured on 2026-12-22: Gemini answered a valid image request after 74 s under load.
# Giving up earlier throws away an answer that was already paid for. Stop never waits for this.
GENERATION_TIMEOUT = 100


def quota_message(raw, retry_after=None):
    """Turn a provider's 429 details into plain words. Only whitelisted fields are read."""
    daily = limit = seconds = None
    if re.fullmatch(r"\d{1,7}(?:\.\d+)?", str(retry_after or "")):
        seconds = int(float(retry_after)) + 1
    try:
        error = json.loads(raw)["error"]
        if re.search(r"\((?:TPD|RPD)\)", str(error.get("message", ""))):      # Groq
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


def exchange(base, path, headers, body=None):
    opener = build_opener(ProxyHandler({}), NoRedirect())
    request = Request(base + path, data=None if body is None else json.dumps(body).encode("utf-8"),
                      headers={"Accept": "application/json", "Content-Type": "application/json",
                               # Groq's firewall refuses Python's default client name.
                               "User-Agent": "Freefall/1.0", **headers})
    try:
        with opener.open(request, timeout=GENERATION_TIMEOUT if body is not None else 12) as response:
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
        messages = {400: "Request or model is incompatible.", 401: "Credentials were rejected.",
                    402: "Provider credits are required.", 403: "Access is forbidden.",
                    404: "Model or endpoint is unavailable.",
                    503: "The model is overloaded at the provider. Try again shortly."}
        if status == 429:
            message, code, wait = quota_message(detail, after)
            raise CloudError(message, code, status, wait) from None
        if 300 <= status < 400:
            raise CloudError("Provider redirect blocked.", "redirect", status) from None
        raise CloudError(messages.get(status, f"Provider HTTP error ({status})."),
                         "overloaded" if status == 503 else "http_error", status) from None
    except (URLError, OSError) as exc:
        cause = exc.reason if isinstance(exc, URLError) else exc
        if isinstance(cause, ssl.SSLCertVerificationError):
            raise CloudError("The provider TLS certificate could not be verified.", "tls") from None
        if isinstance(cause, socket.gaierror):
            raise CloudConnectionError("Could not resolve the provider's hostname.", "dns") from None
        if isinstance(cause, TimeoutError):
            raise CloudConnectionError("The provider connection timed out.", "timeout") from None
        raise CloudConnectionError("Could not reach the provider over HTTPS.", "network") from None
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
        headers = ({"x-api-key": key, "anthropic-version": "2023-06-01"} if protocol == "messages"
                   else {"x-goog-api-key": key} if protocol == "gemini"
                   else {"api-key": key} if self.provider == "azure"
                   else {"Authorization": f"Bearer {key}"})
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
            token = campaign and not scripted and campaign.ledger.reserve(run=campaign.run, run_limit=campaign.max_calls,
                reserve=campaign.reserve_calls, case=campaign.case, lane=campaign.lane,
                provider=self.provider, model=path.split("/models/")[-1].split(":")[0],
                real=self.transport is exchange)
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
            raise
        finally:
            ms = round((time.perf_counter() - start) * 1000)
            self.observe("request_end", request=request_id, http=status, code=code, ms=ms)
            if token:
                campaign.ledger.outcome(token, http=status, code=code, ms=ms, usage=meters)

    def models(self):
        if not self.spec.discovery:
            raise CloudError("This API does not offer model discovery here. Enter a model ID from the provider console.")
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
            items = (result.get(field)
                     if isinstance(result, dict) else result if self.provider == "together" else None)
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
                found[model] = {"id": model, "context": item.get("context_length") or item.get("inputTokenLimit")
                                or item.get("contextLength"),
                                "vision": "image" in modalities if modalities else None,
                                "pricing": item.get("pricing") if self.provider == "openrouter" else None}
            if protocol == "cohere" and result.get("next_page_token"):
                query = "?" + urlencode({"endpoint": "chat", "page_token": result["next_page_token"]})
            elif (protocol == "gemini" or self.provider == "fireworks") and result.get("nextPageToken"):
                query = "?" + urlencode({"pageToken": result["nextPageToken"]})
            elif protocol == "messages" and result.get("has_more") and result.get("last_id"):
                query = "?" + urlencode({"after_id": result["last_id"]})
            else:
                break
        return [found[model] for model in sorted(found)]

    def generate(self, model, instruction, text, *, jpeg=None):
        if not valid_model(model) or (self.provider == "openrouter" and model.startswith("openrouter/")):
            raise CloudError("Select a valid model in Models.")
        protocol = self.spec.protocol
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
                messages[0]["content"] = [{"type": "text", "text": text}, {"type": "image",
                    "source": {"type": "base64", "media_type": "image/jpeg", "data": data}}]
            elif protocol == "chat" or protocol == "azure":
                messages[0]["content"] = [{"type": "text", "text": text},
                                          {"type": "image_url", "image_url": {"url": url}}]
        if protocol in ("responses", "perplexity"):
            body = {"model": model, "instructions": instruction, "input": text, "max_output_tokens": 800}
            if protocol == "responses":
                body["store"] = False
                if jpeg is not None:
                    body["input"] = [{"role": "user", "content": [
                        {"type": "input_text", "text": text}, {"type": "input_image", "image_url": url}]}]
            result = self.request("/responses" if protocol == "responses" else "/agent", body)
            output = [part.get("text", "") for item in result.get("output", [])
                      if item.get("type") == "message" for part in item.get("content", [])
                      if part.get("type") == "output_text"] if result.get("status") == "completed" else []
        elif protocol == "messages":
            result = self.request("/messages", {"model": model, "system": instruction, "messages": messages,
                                  "max_tokens": 800})
            output = [part["text"] for part in result.get("content", []) if part.get("type") == "text"
                      ] if result.get("stop_reason") == "end_turn" else []
        elif protocol == "gemini":
            prefix = "/publishers/google/models/" if self.provider == "vertex" else "/models/"
            config = {"maxOutputTokens": 800}
            if self.provider == "gemini" and model == RECOMMENDED["gemini"]:
                config = {"maxOutputTokens": 2048, "thinkingConfig": {"thinkingLevel": "LOW"}}
            parts = [{"text": text}]
            if jpeg is not None:
                parts.append({"inlineData": {"mimeType": "image/jpeg", "data": data}})
            result = self.request(prefix + quote(model, safe="") + ":generateContent", {
                "systemInstruction": {"parts": [{"text": instruction}]},
                "contents": [{"role": "user", "parts": parts}],
                "generationConfig": config})
            candidates = result.get("candidates") or []
            output = [p.get("text", "") for p in candidates[0].get("content", {}).get("parts", [])
                      if not p.get("thought")] if candidates and candidates[0].get("finishReason") == "STOP" else []
        elif protocol == "cohere":
            result = self.request("/v2/chat", {"model": model, "max_tokens": 800,
                                  "messages": [{"role": "system", "content": instruction}, *messages]})
            output = [part.get("text", "") for part in result.get("message", {}).get("content", [])
                      if part.get("type") == "text"] if result.get("finish_reason") == "COMPLETE" else []
        else:
            body = {"model": model, "max_tokens": 800,
                    "messages": [{"role": "system", "content": instruction}, *messages]}
            if self.provider == "openrouter":
                body["provider"] = {"allow_fallbacks": False, "data_collection": "deny"}
            if self.provider == "groq":
                # The allowance counts toward the per-minute limit even when it is not used.
                body["max_completion_tokens"] = min(400, body.pop("max_tokens"))
                if model.startswith("qwen/"):
                    body["reasoning_effort"] = "none"      # one short command; saves time and quota
                    body["temperature"] = 0      # coordinates must not be sampled at random
            if self.provider == "foundry":      # a reasoning model: this field name is required
                body["max_completion_tokens"] = 2000
                body.pop("max_tokens")
                body["reasoning_effort"] = "low"
            path = "/inference/v1/chat/completions" if self.provider == "fireworks" else "/chat/completions"
            result = self.request(path, body)
            choices = result.get("choices") or []
            output = [choices[0].get("message", {}).get("content")
                      ] if choices and choices[0].get("finish_reason") == "stop" else []
        answer = "\n".join(part for part in output if isinstance(part, str)).strip()
        finish = finish_reason(result)
        self.observe("response", finish=finish, chars=len(answer))
        if not answer or len(answer) > 12000:
            blocked = finish in ("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "RECITATION", "refusal", "content_filter")
            raise CloudError("The provider blocked this request." if blocked else
                             "The provider returned no complete text response.",
                             "provider_blocked" if blocked else "empty_answer")
        return answer, usage(result, protocol, self.provider)


def finish_reason(result):
    """The provider's own stop reason, as a short token that is safe to log."""
    first = next(iter(result.get("candidates") or result.get("choices") or []), None) or {}
    value = (first.get("finishReason") or first.get("finish_reason") or result.get("stop_reason")
             or result.get("finish_reason") or (result.get("promptFeedback") or {}).get("blockReason")
             or result.get("status"))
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


PROTECTED_TEXT = re.compile(
    r"\b(?:password|passphrase|passcode|otp|2fa|mfa|pin|verification code|one[- ]time|recovery code|"
    r"authentication|credential|secret|api[- ]?key|token|private key|(?:credit|debit|bank|payment|gift|prepaid|charge|atm|cash|visa|amex|sim|id|identity|insurance|security|store|travel) card|payment|bank|"
    r"ssn|social security|sign[- ]?in|log[- ]?in)\b|\b(?!19\d{2}\b|20\d{2}\b)\d{4}\b|(?:\d[ -]?){6}|"
    r"(?:sk-|AIza|ghp_|github_pat_)[A-Za-z0-9_+/=-]{12,}|(?=[A-Za-z0-9_+/=-]*[0-9])(?=[A-Za-z0-9_+/=-]*[A-Z])[A-Za-z0-9_+/=-]{28,}", re.I)


def permits_text(text):
    return 0 < len(text) <= 4000 and not PROTECTED_TEXT.search(text)
