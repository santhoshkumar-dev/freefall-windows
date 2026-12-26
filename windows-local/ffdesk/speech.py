"""100 ms mono PCM gate and command endpoint helpers. No capture or network."""

import math
import re

PAUSE = 15


def features(pcm, noise):
    samples = memoryview(pcm).cast("h")
    if len(samples) < 320:
        return False, 0
    mean = sum(samples) / len(samples)
    powers = [sum((x - mean) ** 2 for x in samples[i : i + 160]) / 160 for i in range(0, len(samples) - 159, 160)]
    rms = math.sqrt(sum(powers) / len(powers))
    crossings = sum((x > mean) != (y > mean) for x, y in zip(samples, samples[1:])) / len(samples)
    active = sum(p > rms * rms * 0.08 for p in powers)
    modulated = max(powers) > 1.55 * min(powers)
    # Accept a changing envelope, reject isolated transients, broadband hiss and clipping.
    peak = max(abs(x - mean) for x in samples)
    clipped = sum(abs(x) >= 32700 for x in samples)
    transient = peak > 8 * max(rms, 1) or max(powers) > 0.68 * sum(powers)
    plausible = (
        active >= 3 and 0.009 < crossings < 0.38 and modulated and not transient and clipped < len(samples) * 0.08
    )
    return (rms > max(220, noise * 2.8) and plausible), rms


def stop_phrase(text):
    key = re.sub(r"[^\w ]", "", text.casefold()).strip()
    return key in (
        "stop",
        "stop now",
        "stop it",
        "cancel",
        "cancel that",
        "never mind",
        "nevermind",
        "wait",
        "freefall stop",
        "free fall stop",
        "stop freefall",
    )


def unfinished(text):
    return bool(re.search(r"\b(?:and|then|in|to|for|the|open|search|go|switch|please|could you)[,.!? ]*$", text, re.I))
