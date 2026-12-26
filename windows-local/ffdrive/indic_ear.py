"""Indic-Transcribe-Flex as the ear for 26 languages of India, each with English in the same sentence, run by transcribe.cpp on this PC. No sound leaves the computer.

Built with Indic-Transcribe-Flex from Bodhan AI / AI4Bharat (Indic Open Model License 1.0, see indic/licenses).

It writes Tamil words in Tamil, Hindi ones in Hindi and English ones in Latin letters. In the original this is a mode; transcribe.cpp does not know it, so in our copy of the
model file the mark for "as it is spoken" (stt.canary.special.noitn_id) is the one for "mixed" (8 instead of 9). Nothing else in it was changed.
It takes no hints and does not say how sure it is. When nobody spoke it writes "ம்" in Tamil, "REDACTED" in most other languages, "100%" or "10000" in a few.
It is the ear for English as well (since 26 December 2026): of 19 clips all were right, one more than with the ear that was only for English. Asked for English it writes only
English letters, but “Okay” for a short noise, so what is that short is read once more as Tamil.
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
from .likeness import _FRAME, _nearly, _plain, _same, _with, alike, own_words

ROOT = Path(__file__).resolve().parents[1]
RATE = 16000
LONGEST = 28  # seconds: it was trained with at most 30
SURE = 0.9  # what is told for words, as it does not say it itself
NOBODY = re.compile(r"[\s.,!?…]*(?:(?:ம்+|ஹ்ம்+|ம்ஹ்ம்|h?mm+|ஆ|அ|অঁ|uh|um|\[?REDACTED\]?)[\s.,!?…]*)*", re.I)
NUMBER = re.compile(r"\W*10+\W*")  # what noise is in Gujarati, Kannada and Kashmiri. Nobody is known to say just this
_GONE = re.compile(r"\s*\[?\bREDACTED\b\]?")
# Said in these languages they are the same secrets: what keeps them on this PC knows the English words.
SECRETS = [
    (re.compile(said), plain)
    for said, plain in (
        ("கடவு ?ச்?சொல்|பாஸ் ?வ[ேொோ]ர்[டட்]+|பாஸ்வர்ட்", "password"),
        (
            "पास ?व[रऱ]्ड|పాస్\u200c?వర్డ్|ಪಾಸ್\u200c?ವರ್ಡ್|പാസ്\u200c?വേഡ്|പാസ്\u200c?വേർഡ്|পাস ?ওয়ার্ড|পাছৱৰ্ড|પાસવર્ડ|ਪਾਸਵਰਡ|پاس ?ورڈ|ପାସ ?ୱାର୍ଡ",
            "password",
        ),
        ("ஓ ?டி ?பி|ओ ?टी ?पी|ఓ ?టీ ?పీ|ಒ ?ಟಿ ?ಪಿ|ഒ ?ടി ?പി|ও ?টি ?পি|ઓ ?ટી ?પી|ਓ ?ਟੀ ?ਪੀ|او ?ٹی ?پی|ଓ ?ଟି ?ପି", "OTP"),
        ("பின் ?நம்பர்", "PIN number"),
    )
]
_FREE = re.compile(
    r"\b(?:free[ -]?fall|ஃப்ரீ ?ஃபால்|ப்ரீ ?ஃபால்|ஃப்ரீஃபால்|फ्री ?फॉल|फ्रीफॉल|ఫ్రీ ?ఫాల్|ಫ್ರೀ ?ಫಾಲ್|ഫ്രീ ?ഫാൾ|ফ্রি ?ফল|ફ્રી ?ફોલ|ਫ੍ਰੀ ?ਫਾਲ|فری ?فال)",
    re.I,
)


# Words everybody uses. They stay as they were heard, though a name on the screen sounds the same: with a Mani among the chats “how many days” is no “how Mani days”.
ORDINARY = set(
    """a able about above across add ad after again against ago all almost alone along already also always am among an and another answer any anyone anything app are area around as ask at
 away back bad bag bank bar be beach because bed been before begin behind being below best better between big bill bit black blue board boat book both bottom box boy bread bring brother brown build bus
 business busy but button buy by cake call came can car card care case cat change chat check child choose city class clean clear click close cloud code coffee cold color come copy cost could country
 course cup cut dark date dawn day dear deep delete did different dinner do doctor does dog done door down draft draw drive drop due during each early easy eat edit eight eighteen eighty either eleven
 else empty end enough enter even evening event ever every everyone everything eye face fact fall family far fast father few field fifteen fifty file fill find fine finish fire first fish five fix floor
 follow food foot for form forty found four free friend from front full fun game gave get girl give glass go goes going gold gone good got grace great green grey group grow had hair half hand happen happy
 hard has have he head hear heard heart heavy held hello help her here hey high him his hit hold holiday home hope hot hour house how hundred i idea if image important in inside instead into is it item its
 job join joy just keep key kind kitchen know land language large last late later laugh lead learn leave left less let letter life light like line link list listen little live lock long look lost lot love
 low lunch machine made mail main make man many map mark market matter may maybe me mean meet meeting men menu message middle might milk mind mine minute miss money month more morning most mother mouse
 move movie much music must my name near need never new news next nice night nine nineteen ninety no none noon not note nothing now number of off office often oh ok okay old on once one only open or order
 other our out outside over own page paid paint paper park part party pass past pay pen people person phone photo pick picture piece place plan play please point post power present press price print
 problem program project put question quick quiet quite rain ran read ready real really reason red remember remind remove reply report rest right ring river road room rose round row run said sale same
 sat save saw say school screen scroll sea search seat second see seem seen select sell send sent set seven several shall share she ship shop short should show side sign simple since sing sister sit six
 sleep slow small so some someone something sometimes song soon sorry sort sound speak spend stand star start stay still stop store story street strong such sue sun sure table tail take talk tall tea team
 tell ten test text than thank thanks that the their them then there these they thing think third thirteen thirty this those though three through ticket till time times tired title to today together
 told tomorrow tonight too took top touch town train tree trip true try turn twelve twenty two type under undo until up upon us use user usual very video view visit voice wait walk wall want war warm was
 wash watch water way we weather week weekend well went were what when where whether which while white who whole why wide will win wind window wish with within without woman word work world worry would write
 wrong yeah year yellow yes yesterday yet you young your""".split()
)


_WHO = r"(?:i|you|we|they|he|she|it|this|that|these|those|the|there|my|your|our|his|her|their|any|anyone|anybody|someone|somebody|people)"
_ASKS = re.compile(
    rf"(?:(?:and|so|but|ok|okay|hey|well|then),? )*(?:(?:what|who|whose|where|why|how|which)\b(?! (?:to|i|you|we|they|he|she|it)\b)|do (?:i|you|we|they|people)\b|ha(?:ve|d) (?:i|you|we|they)\b|"
    rf"(?:when )?(?:is|are|am|was|were|does|did|can|could|will|would|should|shall|may|has) {_WHO}\b)",
    re.I,
)
_TORN = [
    (re.compile(rf"\b{torn}\b", re.I), whole)
    for torn, whole in (
        ("(let|it|that|what|he|she|there|here|where|who|how) s", r"\1's"),
        ("(do|does|did|is|are|was|were|wo|ca|could|should|would|has|have|had|must|need)n t", r"\1n't"),
        ("i m", "I'm"),
        ("(i|you|we|they|it|he|she|that) (ll|ve|re)", r"\1'\2"),
    )
]


def written(text, all_of_it=False):
    """English as it is written: “Let s” is “Let's”, and “i” is “I”. `all_of_it`: also a large letter first and a mark at the end, which this model leaves out in half of the sentences."""
    for torn, whole in _TORN:
        text = torn.sub(whole, text)
    text = re.sub(r"(?<![\w'’@./-])i(?=['’](?:m|ll|ve|d)\b|[\s,!?;:]|\.?$)", "I", text)
    if all_of_it and text and not tongues.OTHER.search(text):
        text = text[0].upper() + text[1:] if not re.match(r"\S*[@/]|\S+\.\w", text) else text
        if (
            text[-1].isalnum()
            and re.search(r"[^\W\d_]", text)
            and not re.search(r"(?:^|\s)\S*(?:@|/|\w\.\w)\S*$", text)
        ):
            text += "?" if _ASKS.match(text) else "."
    return text


def files():
    """The program and the model."""
    return ROOT / "indic/transcribe.dll", ROOT / "models/Indic-Transcribe-flex-mixed-Q8_0.gguf"


def there():
    return all(path.exists() for path in files())


def named(text, names):
    """English names as they stand on the screen, and apps as they are called: "Spatify" is Spotify. Words of the other language are left alone, and so is what stands
    there just like that, and what everybody says."""
    words, at = text.split(), 0
    plain = tongues.plain(text)
    points = bool(re.match(r"\W*(?:open|play|search|click|go to|close|start)\b", plain, re.I))
    whole = " ".join(
        word for one in words if (word := _plain(one)) not in _FRAME
    )  # “open many” can only be somebody's name
    shown = [f" {' '.join(map(_plain, name.split()))} " for name in names]

    def fits(heard, name, sure):
        own = [_plain(word) for word in heard.split()]
        if (
            any(f" {' '.join(own)} " in one for one in shown)
            or all(word in ORDINARY for word in own)
            and not (points and " ".join(own) == whole)
        ):
            return False
        return _same(heard, name) or points and _nearly(heard, name)

    while at < len(words):
        end = at
        while end < len(words) and not tongues.OTHER.search(words[end]):
            end += 1
        if end > at:
            run = [(word, 0.5) for word in words[at:end]]
            for name in alike(names, run):
                if better := _with(run, name, fits):
                    run = better
            words[at:end] = [word for word, _ in run]
            end = at + len(run)
        at = end + 1
    text = " ".join(words)
    if (m := re.match(r"open (.+?)(?: and\b.*)?$", tongues.plain(text), re.I | re.S)) and (
        said := m[1].strip(" .,!?")
    ) in text:
        known = {*launcher.APPS, *launcher.SITES, *launcher.known_apps()}
        if launcher.normalize(said) not in known and len(near := [one for one in known if _nearly(said, one)]) == 1:
            text = text.replace(said, near[0].title() if near[0].islower() else near[0], 1)
    return text


class Indic:
    asked = staticmethod(lambda: False)  # whether something secret is asked for right now
    latin = ""  # the last phrase in English letters then

    def __init__(self, slow=False, language="ta"):
        if not there():
            raise OSError("The speech model is missing. Somebody has to run tools\\get_languages.py once.")
        program, model = files()
        os.environ["TRANSCRIBE_LIBRARY"] = str(program)
        if str(program.parent) not in sys.path:
            sys.path.insert(0, str(program.parent))
        self.language = language
        self.words = ""  # the file with the user's own words
        try:
            import transcribe_cpp

            transcribe_cpp.set_log_callback(lambda *_: None)
            self.lib = transcribe_cpp
            self.model = transcribe_cpp.Model(str(model), backend="cpu" if slow else "vulkan")
            self.session = self.model.session()
            self.ask(array.array("f", bytes(4 * RATE)))  # the first look takes longer than all others
        except Exception as problem:
            raise OSError("The speech model could not be loaded") from problem

    def close(self):
        for one in (self.session, self.model):
            try:
                one.close()
            except Exception:
                pass

    def ask(self, sound, language=""):
        try:
            return self.session.run(sound, language=language or self.language).text
        except (self.lib.OutputRepetition, self.lib.OutputTruncated):  # it began to repeat itself: that was no speech
            return ""
        except self.lib.TranscribeError as problem:
            raise OSError("The speech model stopped working") from problem

    def read(self, pcm, names=()):
        """(words, how sure it is from 0 to 1) for one phrase. Nothing is returned when nobody spoke."""
        ints = array.array("h", pcm[: len(pcm) // 2 * 2])
        parts = []
        while len(ints) > LONGEST * RATE:  # cut where it is quietest
            step = RATE // 10
            cut = min(range(20 * RATE, LONGEST * RATE, step), key=lambda at: sum(map(abs, ints[at : at + step])))
            parts.append(ints[:cut])
            ints = ints[cut:]
        said, sounds, self.latin, at = [], [], "", 0
        for part in [*parts, ints]:
            self.span, at = (
                (at, at + len(part)),
                at + len(part),
            )  # which samples these are: far_ear.py has them on a server
            sound = array.array("f", (v / 32768 for v in part))
            if len(sound) < RATE:
                sound.extend([0.0] * (RATE - len(sound)))
            sounds.append((self.span, sound))
            text = " ".join(unicodedata.normalize("NFC", self.ask(sound)).split())
            if (
                self.language == "en"
                and 0 < len(text.split()) < 3
                and NOBODY.fullmatch(" ".join(unicodedata.normalize("NFC", self.ask(sound, "ta")).split()))
            ):
                continue  # a noise. An “Okay” out of nothing would be a yes to the next question
            if not NOBODY.fullmatch(text) and not (self.language in ("gu", "kn", "ks") and NUMBER.fullmatch(text)):
                said.append(_GONE.sub("", text).strip() or text)
        if not said:
            return "", 0.0
        if tongues.OTHER.search(" ".join(said)) and self.asked():
            # Somebody reads out a password, and its letters came out as Tamil ones: “எஸ்” for S. Asked for English, the same ear writes English letters.
            latin = []
            for self.span, sound in sounds:
                latin.append(" ".join(unicodedata.normalize("NFC", self.ask(sound, "en")).split()))
            latin = " ".join(latin)
            self.latin = "" if tongues.OTHER.search(latin) or NOBODY.fullmatch(latin) else addresses(numerals(latin))
        text = _FREE.sub("Freefall", " ".join(said))
        for pattern, english in SECRETS:
            text = pattern.sub(english, text)
        if (kept := tongues.secret(text)) != text:
            return addresses(numerals(kept)), SURE
        text = addresses(numerals(named(text, [*names, *own_words(self.words)])))
        return text if self.asked() else written(text, self.language == "en"), SURE
