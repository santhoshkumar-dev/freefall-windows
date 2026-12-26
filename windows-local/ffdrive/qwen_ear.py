"""Qwen3-ASR as the ear for English, for a PC that has only this one. All others use indic_ear.py, which knows English as well. What compares how names sound is used by both.

Run by llama.cpp in a process of its own on this PC. No sound leaves the computer.

Only this process can reach that one: it listens on 127.0.0.1, on a port nobody knows, with a key nobody else has, and
it writes no log. It ends when this process ends, whatever the reason.

The first look brings what was said, and the model says itself when nobody spoke. If it was not sure of every part, and
names on the screen sound like something in the phrase, they are offered for a second look: "Mirasha" is Meera Shah then.
They are never all told at once, because with a long list the model hears names in every noise.
"""
from __future__ import annotations

import base64
import http.client
import json
import math
import os
import re
import secrets
import socket
import struct
import subprocess
import time
import unicodedata
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

from .names import _sound
from .numerals import addresses, numerals

ROOT = Path(__file__).resolve().parents[1]
SILENCE = bytes(9600)       # 0.3 s before and after a phrase. A sound that begins at once loses its first word
OWN = 25                    # so many of the user's own words are always told
OFFERED = 6                 # so many names at most in the second look
SURE = .95                  # when every part was heard at least so well, a second look never helped (499 recordings, 2026-12-24)
LEAST = 2.0                 # a name is offered when it explains at least so many of the letters heard, beyond what fits by chance,
SHARE = .5                  # and at least such a part of what the best one explains. Unsuitable names lead astray
WIDEST = 12                 # so many words at most are compared with one name


def files():
    """The program, the model and the part of it that hears."""
    return ROOT / "llama/llama-server.exe", ROOT / "models/Qwen3-ASR-1.7B-Q8_0.gguf", ROOT / "models/mmproj-Qwen3-ASR-1.7B-BF16.gguf"


def command(port, slow):
    """How the server is started. `slow`: with the processor alone, about a second for each look instead of a fifth."""
    program, model, sound = map(str, files())
    return [program, "-m", model, "--mmproj", sound, "--host", "127.0.0.1", "--port", str(port), "-c", "2048", "-np", "1", "--offline", "--no-webui", "--no-slots",
            "--cache-ram", "0", *(["--device", "none", "--no-mmproj-offload", "-ngl", "0", "-t", str(max(2, min(8, (os.cpu_count() or 4) // 2)))] if slow else
                                   ["-ngl", "99", "-t", "1", "--poll", "0"])]       # more threads only wait for the graphics card, at full load


def own_words(path, limit=60):
    """The user's own words, the newest last. Read again for every phrase, so a new one counts at once."""
    try:
        return [word for line in Path(path).read_text("utf-8").splitlines() if (word := line.strip())][-limit:] if path else []
    except (OSError, ValueError):
        return []


# ---- names that sound alike

_BONES = [(re.compile(pattern), plain) for pattern, plain in (
    (r"[^a-z0-9 ]", ""), (r"(?<=[aeo])w(?![aeiou])", ""), (r"\bkn", "n"), (r"sch|tch|ch|sh|zh", "S"), (r"ph", "F"), (r"th", "T"), (r"gh", "K"), (r"dg", "S"), (r"ck", "K"), (r"c(?=[eiy])", "S"),
    (r"x", "KS"), (r"[ckq]", "K"), (r"g(?=[eiy])", "S"), (r"g", "K"), (r"[szj]", "S"), (r"[dt]", "T"), (r"[bp]", "P"), (r"[fvw]", "F"), (r"[mn]", "N"), (r"l", "L"), (r"r", "R"),
    (r"[aeiouyh ]", ""), (r"(.)\1+", r"\1"))]


_SPOKEN = dict(zip("bcdfghjklmnpqrstuvwxyz", "bee see dee ef jee aitch jay kay el em en pee kyu ar es tee you vee double ex wai zee".split())) | \
    dict(zip("0123456789", "zero wan tu three for five six seven eight nine".split())) | dict(two="tu", to="tu", too="tu", four="for", one="wan")


def _letters(text):
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).casefold()


def aloud(text):
    """Written as it is spoken: "2 mil G" is "tu mil jee", and "high" has nothing at its end."""
    text = " ".join(_SPOKEN.get(word, word) for word in re.sub(r"[^\w ]|_", "", _letters(text)).split())
    return re.sub(r"igh", "i", re.sub(r"(?<=l)g\b", "j", text))


@lru_cache(4096)
def bones(text):
    """The consonants, those that are mixed up as one: what stays of a name however it is misheard."""
    text = aloud(text)
    for pattern, plain in _BONES:
        text = pattern.sub(plain, text)
    return text


def _within(name, heard):
    """How well the bones of a name fit somewhere into those of a phrase, from 0 to 1."""
    row = [0] * (len(heard) + 1)
    for n, a in enumerate(name, 1):
        before, row = row, [n] + [0] * len(heard)
        for k, b in enumerate(heard, 1):
            row[k] = min(before[k] + 1, row[k - 1] + 1, before[k - 1] + (a != b))
    return 1 - min(row) / len(name)


def _plain(text):
    return re.sub(r"\W", "", _letters(text))


@lru_cache(4096)
def _sounds(text):
    return "".join(map(_sound, aloud(text).split()))


def _shared(name, parts):
    """How many letters of a name are heard at the best place, beyond what fits by chance."""
    best = 0
    for part in parts:
        if .5 < len(part) / len(name) < 2:
            match = SequenceMatcher(None, name, part, autojunk=False)
            if len(name) * (2 * match.real_quick_ratio() - 1) > best and len(name) * (2 * match.quick_ratio() - 1) > best:
                best = max(best, len(name) * (2 * match.ratio() - 1))
    return best


# What to do, not whom or what it is about: "Play" is no reason to think of a playlist
_FRAME = set("freefall hey please can could would will you i want to the a an play open click press tap select choose pick show find search close start call send message tell write reply read go switch put add on in with for me "
             "song video playlist album chat name called named".split())
_SMALL = _FRAME | set("what is are was it this that these and or of at by from my your his her how when where who which do does did there here".split())      # words that are no part of a name on their own


def alike(names, words):
    """The few names that sound like something in the phrase, the likeliest one last, where it helps most.

    `words`: what was heard, and how sure that is. Of a chat only the name is offered, not the message behind it."""
    said = " ".join(word for word, _ in words).casefold()
    words = [(re.sub(r"['’]s\b", "", word), chance) for word, chance in words]
    same = {_sound(plain): plain for word, _ in words if word[:1].isupper() and len(plain := _plain(word)) > 2}
    while len(words) > 1 and words[0][1] >= SURE and _plain(words[0][0]) in _FRAME:
        words = words[1:]
    unsure, telling = {n for n, (_, chance) in enumerate(words) if chance < SURE}, {n for n, (word, _) in enumerate(words) if _plain(word) not in _SMALL}
    spans = [(at, at + size) for size in range(1, min(WIDEST, len(words)) + 1) for at in range(len(words) - size + 1)
             if not unsure.isdisjoint(range(at, at + size)) and not telling.isdisjoint(range(at, at + size))]
    written, spoken = [{"".join(plain(word) for word, _ in words[a:b]) for a, b in spans} - {""} for plain in (_plain, _sounds)]
    phrase, found = bones(" ".join(word for word, _ in words)), {}
    for name in dict.fromkeys(names):
        parts, best, offer = name.split(), 0, ""
        for size in dict.fromkeys((len(parts), *range(1, min(3, len(parts) - 1) + 1))) if unsure else ():     # behind the name may be the message
            piece = " ".join(parts[:size])
            own, plain = bones(piece), _plain(piece)
            if len(plain) < 3 or plain in written or own and _within(own, phrase) < (.5 if len(own) > 4 else .66 if len(own) > 2 else 1):
                continue
            much = max(_shared(plain, written), _shared(_sounds(piece) or "-", spoken))
            if much > best + (1 if best else 0):        # a part of a name has to fit clearly better than all of it
                best, offer = much, piece
        if best >= LEAST:
            found[offer] = max(best, found.get(offer, 0))
        else:
            for part in parts[:2]:                      # "Mira" is written with full confidence where Meera is on the screen
                plain = _plain(part)
                if part[:1].isupper() and len(plain) > 2 and same.get(_sound(plain), plain) != plain:
                    found[part] = max(1, found.get(part, 0))
    near = sorted((name for name in found if name.casefold() not in said), key=found.get)[-OFFERED:]
    return [name for name in near if found[name] >= SHARE * found[near[-1]]]


def _apart(a, b):
    """How many letters have to be changed to get from one to the other."""
    row = range(len(b) + 1)
    for n, x in enumerate(a, 1):
        before, row = row, [n]
        for k, y in enumerate(b, 1):
            row.append(min(before[k] + 1, row[-1] + 1, before[k - 1] + (x != y)))
    return row[-1]


def _consonants(heard, name):
    """Every consonant is where it belongs: Rain is not Train."""
    a, b = [[bones(word) for word in text.split()] for text in (heard, name)]
    return a == b if len(a) == len(b) else re.sub(r"(.)\1+", r"\1", "".join(a)) == re.sub(r"(.)\1+", r"\1", "".join(b))       # “Educart” for “Add to cart”


def _same(heard, name):
    """The same sounds. A short name has to have all of them: Mario is not Maria."""
    own = _sounds(name)
    return bool(own) and _consonants(heard, name) and _apart(_sounds(heard), own) <= len(own) // 8


def _nearly(heard, name):
    """A vowel or the end is another one: "two milg" for "Tu Mil Jaaye". """
    a, b = _sounds(heard), _sounds(name)
    return len(b) > 5 and _consonants(heard, name) and SequenceMatcher(None, a, b, autojunk=False).ratio() >= .8


def _with(words, name, fits):
    """The phrase with a name written as on the screen, at the first place that it fits; None when there is no such place."""
    size = len(name.split())
    for size in dict.fromkeys((size, size - 1, size + 1)):
        for at in range(len(words) - size + 1) if size else ():
            head, core, tail = re.fullmatch(r"(\W*)(.*?)((?:['’]s)?\W*)", " ".join(word for word, _ in words[at:at + size]), re.S).groups()
            sure = min(chance for _, chance in words[at:at + size])
            if core and fits(core, name, sure):
                return [*words[:at], *((word, sure) for word in (head + name + tail).split()), *words[at + size:]]
    return None


# What only points at something on the screen. A message or a call could go to the wrong person: whom it is for is never guessed
_POINTS = re.compile(r"\W*(?:(?:hey|please|freefall|(?:can|could|would|will) you|i want (?:you )?to)\W+)*(?:play|open|click|press|tap|select|choose|pick|show|go to|tick|check|find|scroll)\b(?!.*\bchat\b)", re.I)


def written_as(words, near):
    """The phrase with the names written as on the screen, where they were heard."""
    there = False
    for name in near:
        if better := _with(words, name, lambda heard, name, sure: _same(heard, name)):
            words, there = better, True
    if not there and _POINTS.match(" ".join(word for word, _ in words)):
        for name in reversed(near):
            if better := _with(words, name, lambda heard, name, sure: sure < SURE and _nearly(heard, name)):
                return better
    return words


# ---- the model

class Qwen:
    def __init__(self, slow=False):
        if not all(path.exists() for path in files()):
            raise OSError("The speech model is missing. Somebody has to run tools\\get_languages.py once.")
        from ffdesk.service_group import ServiceGroup
        self.words = ""                                 # the file with the user's own words
        self.key = secrets.token_hex(24)
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            self.port = free.getsockname()[1]
        env = {name: value for name, value in os.environ.items() if not name.upper().startswith("LLAMA_")}
        self.process = subprocess.Popen(command(self.port, slow), env=dict(env, LLAMA_API_KEY=self.key), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL, creationflags=0x08000000)
        self.group = ServiceGroup(self.process)         # Windows ends it with this process
        self.line = self._line()
        try:
            self._wait()
            self.marker = self._get("/props")["media_marker"]
            self.read(bytes(32000))                     # the first look takes a second longer than all others
        except (OSError, KeyError, ValueError, http.client.HTTPException) as problem:
            self.close()
            raise OSError("The speech model could not be loaded") from problem

    def close(self):
        self.line.close()
        self.group.close()
        try:
            self.process.wait(5)
        except subprocess.TimeoutExpired:
            pass

    def _line(self):
        return http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)

    def _wait(self, seconds=120):
        end = time.monotonic() + seconds
        while time.monotonic() < end and self.process.poll() is None:
            try:
                self.line.request("GET", "/health")
                answer = self.line.getresponse()
                answer.read()
                if answer.status == 200:
                    return
            except (OSError, http.client.HTTPException):
                self.line.close()
            time.sleep(.05)
        raise OSError("no answer")

    def _get(self, path):
        self.line.request("GET", path, headers={"Authorization": "Bearer " + self.key})
        return json.loads(self.line.getresponse().read())

    def _post(self, body):
        body = json.dumps(body)
        for again in (True, False):
            try:
                self.line.request("POST", "/completion", body, {"Content-Type": "application/json", "Authorization": "Bearer " + self.key})
                answer = self.line.getresponse()
                data = answer.read()
                if answer.status == 200:
                    return json.loads(data)
                break
            except (OSError, http.client.HTTPException, ValueError):
                self.line.close()           # the server hangs up after some seconds without a word
                if not again or self.process.poll() is not None:
                    break
        raise OSError("The speech model stopped working")

    def ask(self, pcm, names, english=False):
        """One look: (language, text, [(word, how sure it is of it)])."""
        names = ", ".join(" ".join(re.sub(r"[<>|\x00-\x1f\ud800-\udfff]", " ", name).split()) for name in names)
        sound = SILENCE + pcm[:len(pcm) // 2 * 2] + SILENCE
        wav = b"RIFF" + struct.pack("<I", 36 + len(sound)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 16000, 32000, 2, 16) + b"data" + struct.pack("<I", len(sound)) + sound
        answer = self._post(dict(
            prompt=dict(prompt_string=f"<|im_start|>system\n{names}<|im_end|>\n<|im_start|>user\n{self.marker}<|im_end|>\n<|im_start|>assistant\n" + "language English<asr_text>" * english,
                        multimodal_data=[base64.b64encode(wav).decode()]),
            n_predict=int(14 + len(pcm) / 32000 * 9), temperature=0, top_k=1, n_probs=1, cache_prompt=True, stream=False))
        parts = answer.get("completion_probabilities") or []
        found = re.match(r"\s*language (\w+)<asr_text>", answer["content"])
        text = answer["content"][found.end():] if found else answer["content"]
        first = next((n + 1 for n, part in enumerate(parts) if "<asr_text>" in part["token"]), 0) if found else 0
        words = []
        for part in parts[first:]:
            if part["token"][:1].isspace() or not words:
                words.append(["", 1.0])
            words[-1] = [words[-1][0] + part["token"].strip(), min(words[-1][1], math.exp(part["logprob"]))]
        return found[1] if found else "English", " ".join(text.split()), [(word, chance) for word, chance in words if word]

    def read(self, pcm, names=()):
        """(words, how sure it is from 0 to 1) for one phrase. Nothing is returned when nobody spoke."""
        told = ["Freefall", *own_words(self.words)[-OWN:]]
        language, text, words = self.ask(pcm, told)
        if not text:
            return "", 0.0
        if language not in ("English", "None"):
            _, text, words = self.ask(pcm, told, english=True)
        if near := alike([*names, *told[1:]], words):
            _, second, others = self.ask(pcm, ["Freefall", *near], english=True)
            # The names only help to hear. An answer that reads them out has nothing to do with the sound.
            if len(second) < len(text) * 1.5 + 8 and SequenceMatcher(None, bones(text), bones(second), autojunk=False).ratio() > .5:
                words = others
            words = written_as(words, near)
        text = " ".join(word for word, _ in words)
        text = re.sub(r"^(\W*(?:(?:hey|hi|okay|ok|please|open|close|show|start|quit|restart|stop)\b\W*)?)free[ -]fall\b", r"\1Freefall", text, flags=re.I)
        return addresses(numerals(text)), sum(chance for _, chance in words) / len(words) if words else 0.0
