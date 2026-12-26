"""How Freefall writes: in which language, and in which letters. Many people write their own language with English letters on a phone: Tanglish, Hinglish, Roman Urdu.

"" is as they speak, "en" English, "ta" Tamil in its own letters, "ta-latn" Tamil in English ones. The answers and what is typed for the user are chosen apart: somebody
may read English answers and send Tanglish messages."""
from __future__ import annotations

import re

from . import tongues

LATIN = "-latn"
# What people call it, and one sentence as they really write it
MIXED = {"ta": ("Tanglish", "Asha-ku message anuppitten"), "hi": ("Hinglish", "Asha ko message bhej diya"), "te": ("Tenglish", "Asha ki message pampinchanu"), "kn": ("Kanglish", "Asha ge message kaluhisidde"),
         "ml": ("Manglish", "Asha-kku message ayachu"), "bn": ("Benglish", "Asha ke message pathiye diyechi"), "mr": ("Minglish", "Asha la message pathavla"), "gu": ("Gujlish", "Asha ne message mokli didho"),
         "pa": ("Punglish", "Asha nu message bhej ditta"), "ur": ("Roman Urdu", "Asha ko message bhej diya")}
FIRST = ("hi", "ta", "te", "kn", "ml", "bn", "mr", "gu", "pa", "ur")


def parts(style):
    return style.removesuffix(LATIN), style.endswith(LATIN)


def known(style):
    code, latin = parts(style)
    return style == "" or code in tongues.LANGUAGES and not (latin and code == "en")


def name(style):
    """What it is called, for the user."""
    code, latin = parts(style)
    if not style:
        return "As I speak"
    if not latin:
        return tongues.LANGUAGES[code][0]
    return MIXED[code][0] if code in MIXED else f"{tongues.LANGUAGES[code][0]} in English letters"


def label(style):
    """The same with what it means, for the list in the settings."""
    code, latin = parts(style)
    if not style or style == "en":
        return name(style)
    title, own = tongues.LANGUAGES[code]
    return f"{name(style)} · {title}" if latin and code in MIXED else name(style) if latin else f"{title} · {own}"


def choices(spoken):
    """[(style, label)] for the list: as they speak, English, their own language both ways, and then the others."""
    order = [code for code in (*([spoken] if spoken != "en" else []), *FIRST, *tongues.LANGUAGES) if code != "en"]
    order = list(dict.fromkeys(order))
    mine = [order[0] + LATIN, order[0]] if spoken != "en" else []
    rest = [code + LATIN for code in order] + order
    return [(style, label(style)) for style in dict.fromkeys(("", "en", *mine, *rest))]


def called(words):
    """The style that somebody names: "Tanglish", "Tamil in English letters", "Tamil". None for anything else."""
    text = " ".join(words.split()).strip(" .!?")
    plain = re.sub(r"[^a-z]", "", text.casefold())
    if plain.startswith("thang"):           # it is heard and written with an h as well
        plain = "tang" + plain[5:]
    for code, (title, _) in MIXED.items():
        if plain and plain == re.sub(r"[^a-z]", "", title.casefold()):
            return code + LATIN
    if m := re.fullmatch(r"(?:roman(?:i[sz]ed)? )?(\w+?)(?: (?:in|with|using) (?:english|roman|latin) (?:letters?|script|alphabet))?", text, re.I):
        if (code := tongues.called(m[1])) and code != "en" and re.search(r"(?i)^roman|letters?$|script$|alphabet$", text):
            return code + LATIN
    return tongues.called(re.sub(r"(?i)^(?:pure|proper|real|only|plain)\s+", "", text)) or None


def _how(style):
    code, latin = parts(style)
    if style == "en":
        return "in plain English, whatever language they speak and whatever language you have just typed for them"
    title, own = tongues.LANGUAGES[code]
    if not latin:
        return f"in {title}, in its own letters ({own}). Usual English words may stay"
    example = f", such as “{MIXED[code][1]}”" if code in MIXED else ""
    return f"in {name(style)}: {title} as people write it to friends on a phone, in English letters only and mixed with the usual English words{example}. Never in the letters of {title}"


def told(answers, typed):
    """What the model has to know about it. "" when nothing was chosen."""
    lines = []
    if answers and known(answers):
        lines.append(f"What you say to the user (done, ask, say, stuck) you write {_how(answers)}.")
    if typed and known(typed):
        lines.append(f"What you type for them to other people, such as messages, replies and comments, you write {_how(typed)}. Not when they name another language for it or give the exact words. "
                     "Names, addresses, searches and code stay as they are.")
    return " ".join(lines)


ALWAYS = r"(?:from now on|always|every time|in future|by default)"
_ANSWERS = re.compile(rf"(?:please )?(?:{ALWAYS} )?(?:(?:reply|respond|write|talk) to me|answer me|(?:give|write|show) (?:me )?(?:your |the )?(?:answers|replies)) (?:{ALWAYS} )?(?:in|with) (.{{2,40}}?)(?: {ALWAYS})?", re.I)
_TYPES = re.compile(rf"(?:please )?(?:{ALWAYS} )?(?:type|write|send) (?:all )?(?:my|the) (?:messages|replies|chats|texts)(?: {ALWAYS})? (?:in|with) (.{{2,40}}?)(?: {ALWAYS})?", re.I)
_GOOD = re.compile(rf"(?:please )?(?:({ALWAYS}) )?(answer|reply|respond|type|write|write messages|type messages|send messages)(?: (?:in|with)) (.{{2,40}}?)(?: ({ALWAYS}))?", re.I)
_MINE = re.compile(r"(?:my (?:own )?language|the language (?:that )?i speak|the same language)", re.I)


def wish(text):
    """(setting, style) when somebody wants that from now on. None when it is only about the message in front: “reply in Tanglish”."""
    text = " ".join(text.split()).strip(" .!?")
    if m := _ANSWERS.fullmatch(text):
        key, said = "answers_in", m[1]
    elif m := _TYPES.fullmatch(text):
        key, said = "types_in", m[1]
    elif (m := _GOOD.fullmatch(text)) and (m[1] or m[4]):
        key, said = "answers_in" if m[2].lower() in ("answer", "reply", "respond") else "types_in", m[3]
    else:
        return None
    style = "" if _MINE.fullmatch(said) else called(said)
    return None if style is None else (key, style)
