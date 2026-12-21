"""Grounding accuracy probe on a saved screenshot (loopback llama-server only)."""
import base64, io, json, sys, time, urllib.request
from PIL import Image
import os
URL = os.environ.get("BENCH_URL","http://127.0.0.1:8080/v1/chat/completions")
def ask(im, prompt, n=40):
    buf = io.BytesIO(); im.save(buf, "JPEG", quality=70)
    body = {"messages": [{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()}},
        {"type": "text", "text": prompt}]}], "max_tokens": n, "temperature": 0}
    req = urllib.request.Request(URL, json.dumps(body).encode(), {"Content-Type": "application/json"})
    t = time.perf_counter()
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=300) as r:
        out = json.load(r)
    return time.perf_counter() - t, out["choices"][0]["message"]["content"].strip()
img = Image.open(sys.argv[1]).convert("RGB")
targets = json.loads(sys.argv[2])  # [[name, x, y], ...] in this image's pixels
for edge in [int(e) for e in sys.argv[3:]] or [1280]:
    im = img.copy(); im.thumbnail((edge, edge))
    for name, x, y in targets:
        for style in ("pixels", "grid"):
            if style == "pixels":
                p = f"The screenshot is {im.width}x{im.height} pixels. Reply with only the pixel coordinates of the center of {name}, as: x y"
            else:
                p = f"Reply with only the coordinates of the center of {name} on a 0-1000 grid over the image (0 0 top-left, 1000 1000 bottom-right), as: x y"
            dt, ans = ask(im, p)
            exp = (round(x*im.width/img.width), round(y*im.height/img.height)) if style == "pixels" else (round(x*1000/img.width), round(y*1000/img.height))
            print(f"edge={edge} {style:6s} {name[:40]:40s} expect~{exp} got {ans!r} ({dt:.2f}s)", flush=True)
