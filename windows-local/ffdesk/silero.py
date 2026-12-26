"""CPU-only Silero streaming via the installed whisper.cpp runtime."""

import ctypes as c
from functools import lru_cache
import hashlib
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "models/ggml-silero-v6.2.0.bin"
SHA = "2aa269b785eeb53a82983a20501ddf7c1d9c48e33ab63a41391ac6c9f7fb6987"
FOLDER = ROOT / "whisper/Release"


def valid(path):
    return path.is_file() and path.stat().st_size == 885098 and hashlib.sha256(path.read_bytes()).hexdigest() == SHA


class Params(c.Structure):
    _fields_ = [("threads", c.c_int), ("gpu", c.c_bool), ("device", c.c_int)]


@lru_cache(maxsize=1)
def runtime():
    folder = FOLDER
    backend = c.CDLL(str(folder / "ggml.dll"))
    backend.ggml_backend_load_all_from_path.argtypes = [c.c_char_p]
    backend.ggml_backend_load_all_from_path.restype = None
    backend.ggml_backend_load_all_from_path(bytes(folder))
    dll = c.CDLL(str(folder / "whisper.dll"))
    ptr = c.c_void_p
    fp = c.POINTER(c.c_float)
    for name, result, args in [
        ("init_from_file_with_params", ptr, [c.c_char_p, Params]),
        ("detect_speech_no_reset", c.c_bool, [ptr, fp, c.c_int]),
        ("n_probs", c.c_int, [ptr]),
        ("probs", fp, [ptr]),
        ("reset_state", None, [ptr]),
        ("free", None, [ptr]),
    ]:
        f = getattr(dll, "whisper_vad_" + name)
        f.argtypes = args
        f.restype = result
    # Native debug output otherwise prints four lines per microphone block.
    dll._quiet = c.CFUNCTYPE(None, c.c_int, c.c_char_p, c.c_void_p)(lambda *_: None)
    dll.whisper_log_set.argtypes = [type(dll._quiet), c.c_void_p]
    dll.whisper_log_set.restype = None
    dll.whisper_log_set(dll._quiet, None)
    return dll


class Silero:
    def __init__(self, path=MODEL):
        if not valid(path):
            raise OSError("Missing or invalid Silero model")
        self.lib = runtime()
        self.ctx = self.lib.whisper_vad_init_from_file_with_params(bytes(path), Params(1, False, 0))
        if not self.ctx:
            raise OSError("Silero initialization failed")
        self.reset()

    def close(self):
        if self.ctx:
            self.lib.whisper_vad_free(self.ctx)
            self.ctx = None

    def reset(self):
        self.pending = b""
        self.streak = 0
        if self.ctx:
            self.lib.whisper_vad_reset_state(self.ctx)

    def scores(self, pcm):
        # 512 samples = 32 ms. Carry the remainder across 100 ms microphone blocks.
        data = self.pending + pcm
        n = len(data) // 1024 * 512
        self.pending = data[n * 2 :]
        if not n:
            return ()
        samples = memoryview(data)[: n * 2].cast("h")
        buf = (c.c_float * n)(*(v / 32768.0 for v in samples))
        if not self.ctx or not self.lib.whisper_vad_detect_speech_no_reset(self.ctx, buf, n):
            raise OSError("Silero processing failed")
        size = self.lib.whisper_vad_n_probs(self.ctx)
        values = self.lib.whisper_vad_probs(self.ctx)
        if size != n // 512 or not values:
            raise OSError(f"Unexpected probability count {size} for {n} samples")
        result = values[:size]
        if not all(math.isfinite(v) and 0 <= v <= 1 for v in result):
            raise OSError("Invalid speech score")
        return result

    def speech(self, pcm, active):
        # Three successive windows for onset, lower threshold through a phrase.
        scores = self.scores(pcm)
        detected = False
        for score in scores:
            self.streak = self.streak + 1 if score >= 0.55 else 0
            detected |= self.streak >= 3 or (active and score >= 0.32)
        return detected
