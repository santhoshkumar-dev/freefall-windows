"""Indic-Transcribe-Flex as the ear for 26 languages of India, each with English in the same sentence, run by transcribe.cpp on this PC. No sound leaves the computer.

Built with Indic-Transcribe-Flex from Bodhan AI / AI4Bharat (Indic Open Model License 1.0, see indic/licenses).

It writes Tamil words in Tamil, Hindi ones in Hindi and English ones in Latin letters. In the original this is a mode; transcribe.cpp does not know it, so in our copy of the
model file the mark for "as it is spoken" (stt.canary.special.noitn_id) is the one for "mixed" (8 instead of 9). Nothing else in it was changed.
It takes no hints and does not say how sure it is. When nobody spoke it writes "ம்" in Tamil, "REDACTED" in most other languages, "100%" or "10000" in a few.
"""
from __future__ import annotations

import array
import os
import re
import sys
import unicodedata
from pathlib import Path

from . import launcher, tongues
from .numerals import addresses, numerals
from .qwen_ear import _nearly, _same, _with, alike, own_words

ROOT = Path(__file__).resolve().parents[1]
RATE = 16000
LONGEST = 28            # seconds: it was trained with at most 30
SURE = .9               # what is told for words, as it does not say it itself
NOBODY = re.compile(r"[\s.,!?…]*(?:(?:ம்+|ஹ்ம்+|ம்ஹ்ம்|h?mm+|ஆ|அ|অঁ|uh|um|\[?REDACTED\]?)[\s.,!?…]*)*", re.I)
NUMBER = re.compile(r"\W*10+\W*")              # what noise is in Gujarati, Kannada and Kashmiri. Nobody is known to say just this
_GONE = re.compile(r"\s*\[?\bREDACTED\b\]?")
# Said in these languages they are the same secrets: what keeps them on this PC knows the English words.
SECRETS = [(re.compile(said), plain) for said, plain in (("கடவு ?ச்?சொல்|பாஸ் ?வ[ேொோ]ர்[டட்]+|பாஸ்வர்ட்", "password"), ("पास ?व[रऱ]्ड|పాస్\u200c?వర్డ్|ಪಾಸ್\u200c?ವರ್ಡ್|പാസ്\u200c?വേഡ്|പാസ്\u200c?വേർഡ്|পাস ?ওয়ার্ড|পাছৱৰ্ড|પાસવર્ડ|ਪਾਸਵਰਡ|پاس ?ورڈ|ପାସ ?ୱାର୍ଡ", "password"), ("ஓ ?டி ?பி|ओ ?टी ?पी|ఓ ?టీ ?పీ|ಒ ?ಟಿ ?ಪಿ|ഒ ?ടി ?പി|ও ?টি ?পি|ઓ ?ટી ?પી|ਓ ?ਟੀ ?ਪੀ|او ?ٹی ?پی|ଓ ?ଟି ?ପି", "OTP"), ("பின் ?நம்பர்", "PIN number"))]
_FREE = re.compile(r"\b(?:free[ -]?fall|ஃப்ரீ ?ஃபால்|ப்ரீ ?ஃபால்|ஃப்ரீஃபால்|फ्री ?फॉल|फ्रीफॉल|ఫ్రీ ?ఫాల్|ಫ್ರೀ ?ಫಾಲ್|ഫ്രീ ?ഫാൾ|ফ্রি ?ফল|ફ્રી ?ફોલ|ਫ੍ਰੀ ?ਫਾਲ|فری ?فال)", re.I)


def files():
    """The program and the model."""
    return ROOT / "indic/transcribe.dll", ROOT / "models/Indic-Transcribe-flex-mixed-Q8_0.gguf"


def there():
    return all(path.exists() for path in files())


def named(text, names):
    """English names as they stand on the screen, and apps as they are called: "Spatify" is Spotify. Words of the other language are left alone."""
    words, at = text.split(), 0
    plain = tongues.plain(text)
    points = bool(re.match(r"\W*(?:open|play|search|click|go to|close|start)\b", plain, re.I))
    while at < len(words):
        end = at
        while end < len(words) and not tongues.OTHER.search(words[end]):
            end += 1
        if end > at:
            run = [(word, .5) for word in words[at:end]]
            for name in alike(names, run):
                if better := _with(run, name, lambda heard, name, sure: _same(heard, name) or points and _nearly(heard, name)):
                    run = better
            words[at:end] = [word for word, _ in run]
            end = at + len(run)
        at = end + 1
    text = " ".join(words)
    if (m := re.match(r"open (.+?)(?: and\b.*)?$", tongues.plain(text), re.I | re.S)) and (said := m[1].strip(" .,!?")) in text:
        known = {*launcher.APPS, *launcher.SITES, *launcher.known_apps()}
        if launcher.normalize(said) not in known and len(near := [one for one in known if _nearly(said, one)]) == 1:
            text = text.replace(said, near[0].title() if near[0].islower() else near[0], 1)
    return text


class Indic:
    def __init__(self, slow=False, language="ta"):
        if not there():
            raise OSError("The speech model for the languages of India is missing.")
        program, model = files()
        os.environ["TRANSCRIBE_LIBRARY"] = str(program)
        if str(program.parent) not in sys.path:
            sys.path.insert(0, str(program.parent))
        self.language = language
        self.words = ""                                 # the file with the user's own words
        try:
            import transcribe_cpp
            transcribe_cpp.set_log_callback(lambda *_: None)
            self.lib = transcribe_cpp
            self.model = transcribe_cpp.Model(str(model), backend="cpu" if slow else "vulkan")
            self.session = self.model.session()
            self.ask(array.array("f", bytes(4 * RATE)))         # the first look takes longer than all others
        except Exception as problem:
            raise OSError("The speech model for the languages of India could not be loaded") from problem

    def close(self):
        for one in (self.session, self.model):
            try:
                one.close()
            except Exception:
                pass

    def ask(self, sound):
        try:
            return self.session.run(sound, language=self.language).text
        except (self.lib.OutputRepetition, self.lib.OutputTruncated) as problem:       # it began to repeat itself: that was no speech
            return ""
        except self.lib.TranscribeError as problem:
            raise OSError("The speech model stopped working") from problem

    def read(self, pcm, names=()):
        """(words, how sure it is from 0 to 1) for one phrase. Nothing is returned when nobody spoke."""
        ints = array.array("h", pcm[:len(pcm) // 2 * 2])
        parts = []
        while len(ints) > LONGEST * RATE:               # cut where it is quietest
            step = RATE // 10
            cut = min(range(20 * RATE, LONGEST * RATE, step), key=lambda at: sum(map(abs, ints[at:at + step])))
            parts.append(ints[:cut])
            ints = ints[cut:]
        said = []
        for part in [*parts, ints]:
            sound = array.array("f", (v / 32768 for v in part))
            if len(sound) < RATE:
                sound.extend([0.0] * (RATE - len(sound)))
            text = " ".join(unicodedata.normalize("NFC", self.ask(sound)).split())
            if not NOBODY.fullmatch(text) and not (self.language in ("gu", "kn", "ks") and NUMBER.fullmatch(text)):
                said.append(_GONE.sub("", text).strip() or text)
        if not said:
            return "", 0.0
        text = _FREE.sub("Freefall", " ".join(said))
        for pattern, english in SECRETS:
            text = pattern.sub(english, text)
        if (kept := tongues.secret(text)) != text:
            return addresses(numerals(kept)), SURE
        text = named(text, [*names, *own_words(self.words)])
        return addresses(numerals(text)), SURE
