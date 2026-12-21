"""Benchmark local llama-server vision latency vs screenshot size. Loopback only."""
import base64, io, json, sys, time, urllib.request
import mss
from PIL import Image

import os
URL = os.environ.get("BENCH_URL","http://127.0.0.1:8080/v1/chat/completions")

def shot():
    with mss.mss() as s:
        m = s.monitors[1]
        g = s.grab(m)
        return Image.frombytes("RGB", g.size, g.rgb)

def call(img, edge, prompt, max_tokens=24):
    im = img.copy()
    im.thumbnail((edge, edge))
    buf = io.BytesIO(); im.save(buf, "JPEG", quality=70)
    b64 = base64.b64encode(buf.getvalue()).decode()
    body = {"messages": [{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}},
        {"type": "text", "text": prompt}]}],
        "max_tokens": max_tokens, "temperature": 0, "cache_prompt": True}
    req = urllib.request.Request(URL, json.dumps(body).encode(), {"Content-Type": "application/json"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    t = time.perf_counter()
    with opener.open(req, timeout=300) as r:
        out = json.load(r)
    dt = time.perf_counter() - t
    tm = out.get("timings", {})
    return im.size, dt, tm.get("prompt_n"), tm.get("prompt_ms"), tm.get("predicted_n"), tm.get("predicted_ms"), out["choices"][0]["message"]["content"][:80]

if __name__ == "__main__":
    img = shot()
    edges = [int(e) for e in sys.argv[1:]] or [1920, 1280, 1024, 768, 512]
    prompt = "Where is the Windows Start button? Answer with x,y pixel coordinates only."
    call(img, 512, "hi", 2)  # warm
    for e in edges:
        size, dt, pn, pms, gn, gms, txt = call(img, e, prompt)
        print(f"edge={e:5d} size={size} wall={dt:6.2f}s prompt_n={pn} prompt_ms={pms:.0f} gen_n={gn} gen_ms={gms:.0f} -> {txt!r}", flush=True)
