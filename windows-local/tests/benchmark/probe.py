"""Counted Gemini probes: separate a slow model from a slow network or a bad image request.

  app/brain/python/python.exe -B tests/benchmark/probe.py text image image-stream

Each named probe is ONE paid call taken from the shared ledger before it is sent.
All run at once, each with a 100 s limit. Prints timings and statuses, never the key.
"""

import base64, json, sys, threading, time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from ffdrive import bench
from ffdrive.cloud import RECOMMENDED, credential, endpoint, usage

LIMIT, MODEL = 100, RECOMMENDED["gemini"]
KINDS = ("text", "text-default", "image", "image-stream")


def body(kind):
    image = kind.startswith("image")
    parts = [{"text": "What colour is the middle button? One word." if image else "Reply with the word ready."}]
    if image:
        shot = max(ROOT.glob("logs/benchmark/*/*/turn01-planning.jpg"), key=lambda p: p.stat().st_mtime)
        parts.append({"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(shot.read_bytes()).decode()}})
    config = {"maxOutputTokens": 2048}
    if kind != "text-default":
        config["thinkingConfig"] = {"thinkingLevel": "LOW"}
    return {"contents": [{"role": "user", "parts": parts}], "generationConfig": config}


def probe(kind, ledger, key, base):
    stream = kind.endswith("stream")
    url = f"{base}/models/{MODEL}:" + ("streamGenerateContent?alt=sse" if stream else "generateContent")
    request = Request(url, json.dumps(body(kind)).encode(), {"x-goog-api-key": key, "Content-Type": "application/json"})
    token = ledger.reserve(run="probe", case="probe-" + kind, lane="probe", provider="gemini", model=MODEL, real=True)
    start, status, code, first, answer, meters = time.perf_counter(), None, "crash", None, "", {}
    try:
        with build_opener(ProxyHandler({})).open(request, timeout=LIMIT) as reply:
            status, chunks = reply.status, []
            if stream:
                for line in reply:
                    if line.startswith(b"data:"):
                        first = first or round((time.perf_counter() - start) * 1000)
                        chunks.append(json.loads(line[5:]))
            else:
                chunks = [json.load(reply)]
        answer = "".join(
            p.get("text", "")
            for c in chunks
            for x in c.get("candidates", [])
            for p in x.get("content", {}).get("parts", [])
        )
        meters, code = usage(chunks[-1], "gemini", "gemini"), "ok"
    except HTTPError as exc:
        status, code = exc.code, "http_error"
        try:
            error = json.loads(exc.read(20000))["error"]
            answer = error["message"][:200]
            for d in error.get("details", []):  # which quota, how large, when to retry
                for v in d.get("violations", []):
                    answer += f" | {v.get('quotaId')} = {v.get('quotaValue')}"
                if d.get("retryDelay"):
                    answer += " | retry in " + d["retryDelay"]
        except (ValueError, KeyError, TypeError):
            pass
    except Exception as exc:
        code = "timeout" if "timed out" in str(exc) else type(exc).__name__
    ms = round((time.perf_counter() - start) * 1000)
    ledger.outcome(token, http=status, code=code, ms=ms, usage=meters)
    print(
        json.dumps(dict(probe=kind, http=status, code=code, first_ms=first, ms=ms, answer=answer[:600], usage=meters)),
        flush=True,
    )


if __name__ == "__main__":
    kinds = sys.argv[1:]
    if not kinds or any(k not in KINDS for k in kinds):
        sys.exit(__doc__ + "\nProbes: " + ", ".join(KINDS))
    ledger, base = bench.Ledger(ROOT / "logs/benchmark/ledger.jsonl"), endpoint("gemini")
    key = credential("gemini", base)
    work = [threading.Thread(target=probe, args=(k, ledger, key, base)) for k in kinds]
    [t.start() for t in work]
    [t.join() for t in work]
    print(json.dumps(ledger.status()))
