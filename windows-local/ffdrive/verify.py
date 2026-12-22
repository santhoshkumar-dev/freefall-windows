"""Local visual verification: the decider that answers step_done with the vision model.

The bundled offline decider answers every step_done with p=0.5, so the brain
accepted any "done" the model claimed. This decider asks the same local
llama-server (loopback) whether the expected effect is visible in a fresh
screenshot, using token log-probabilities for a calibrated yes/no, and adds a
deterministic check where Windows can tell for sure (text typed into Notepad).
Risk and other questions stay with the offline heuristic decider.
"""

from __future__ import annotations

import asyncio
import json
import math
import re
import time
import urllib.request

from freefall.decide.base import Answer
from freefall.decide.local import LocalDecider

from . import winutil as wu

_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _post(url: str, body: dict, timeout: float = 60.0) -> dict:
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with _OPENER.open(req, timeout=timeout) as r:
        return json.load(r)


class VisionDecider:
    name = "local-vision"

    def __init__(self, base_url: str, model: str, emit=None):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.local = LocalDecider()
        self.emit = emit or (lambda *a, **k: None)
        self.task = ""  # the user's request: "done" is checked against it, not only against the model's summary

    async def decide(self, questions, *, text: str = "", images=(), state=None):
        out = await self.local.decide(questions, text=text, images=images, state=state)
        for i, q in enumerate(questions):
            if q.name == "step_done" and images:
                p, ms = await asyncio.to_thread(self._step_done, text, images[-1])
                if p is None:
                    p=0.0
                out[i] = Answer(q.name, q.kind, probability=p, latency_ms=ms, backend=self.name)
        return out

    def _deterministic(self, text: str) -> float | None:
        fg = wu.foreground()
        if fg and fg.exe in ("notepad.exe", "wordpad.exe"):
            quoted = re.findall(r'"([^"\n]{2,200})"', text)
            if quoted:
                body = wu.window_text_deep(fg.hwnd)
                if body:
                    return 0.97 if all(q in body for q in quoted) else 0.05
        return None

    def _step_done(self, text: str, frame) -> tuple[float | None, float]:
        t0 = time.perf_counter()
        det = self._deterministic(self.task) if re.fullmatch(r'(?:type|write) "[^"]+"',self.task,re.I) else None
        if det is not None:
            ms = (time.perf_counter() - t0) * 1000
            self.emit("verify", method="window text", p=det, ms=round(ms))
            return det, ms
        prompt = (
            (f"The user asked: {self.task.strip()}\n" if self.task else "")
            + text.strip()
            + ("\n\nLook only at this screenshot. Is what the user asked fully done and visible now? "
               if self.task else "\n\nLook only at this screenshot. Has the expected effect clearly happened and is it visible now? ")
            + "If a page is still loading, an error is shown, or the wrong app or page is in front, the answer is no. "
            "Answer with one word: yes or no."
        )
        body = {
            "model": self.model,
            "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": frame.data_url()}},
                {"type": "text", "text": prompt}]}],
            "max_tokens": 3, "temperature": 0, "logprobs": True, "top_logprobs": 8, "chat_template_kwargs": {"enable_thinking": False},
        }
        try:
            res = _post(f"{self.base_url}/chat/completions", body)
        except Exception as e:  # the model is down: no verdict (the run reports "unverified")
            self.emit("log", msg=f"verification unavailable: {type(e).__name__}")
            return None, (time.perf_counter() - t0) * 1000
        ch = res["choices"][0]
        answer = (ch.get("message", {}).get("content") or "").strip().lower()
        p = None
        try:
            tops = ch["logprobs"]["content"][0]["top_logprobs"]
            yes = sum(math.exp(t["logprob"]) for t in tops if t["token"].strip().lower().startswith("yes"))
            no = sum(math.exp(t["logprob"]) for t in tops if t["token"].strip().lower().startswith("no"))
            if yes + no > 0.2:
                p = yes / (yes + no)
        except (KeyError, IndexError, TypeError):
            pass
        if p is None:
            p = 0.9 if answer.startswith("yes") else 0.1 if answer.startswith("no") else None
        ms = (time.perf_counter() - t0) * 1000
        self.emit("verify", method="vision", p=None if p is None else round(p, 2), ms=round(ms))
        return p, ms
