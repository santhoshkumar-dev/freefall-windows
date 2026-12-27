"""How Freefall writes: in which language, in which letters, and in which tone. Many people write their own language with English letters on a phone: Tanglish, Hinglish, Roman Urdu.

"" is as they speak, "en" English, "ta" Tamil in its own letters, "ta-latn" Tamil in English ones. The answers and what is typed for the user are chosen apart: somebody
may read English answers and send Tanglish messages."""

from __future__ import annotations

import re

from . import tongues

LATIN = "-latn"
# What people call it, and one sentence as they really write it
MIXED = {
    "ta": ("Tanglish", "Asha-ku message anuppitten"),
    "hi": ("Hinglish", "Asha ko message bhej diya"),
    "te": ("Tenglish", "Asha ki message pampinchanu"),
    "kn": ("Kanglish", "Asha ge message kaluhisidde"),
    "ml": ("Manglish", "Asha-kku message ayachu"),
    "bn": ("Benglish", "Asha ke message pathiye diyechi"),
    "mr": ("Minglish", "Asha la message pathavla"),
    "gu": ("Gujlish", "Asha ne message mokli didho"),
    "pa": ("Punglish", "Asha nu message bhej ditta"),
    "ur": ("Roman Urdu", "Asha ko message bhej diya"),
}
ASKS = {
    "ta-latn": ("எப்போ வருவ அப்படின்னு கேளு", "Eppo varuva?"),
    "hi-latn": ("उससे पूछो कि कब आओगे", "Kab aaoge?"),
    "te-latn": ("ఎప్పుడు వస్తావు అని అడుగు", "Eppudu vastavu?"),
    "ml-latn": ("എപ്പോ വരും എന്ന് ചോദിക്ക്", "Eppo varum?"),
    "kn-latn": ("ಯಾವಾಗ ಬರ್ತೀಯ ಅಂತ ಕೇಳು", "Yavaga bartiya?"),
}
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
    if plain.startswith("thang"):  # it is heard and written with an h as well
        plain = "tang" + plain[5:]
    for code, (title, _) in MIXED.items():
        if plain and plain == re.sub(r"[^a-z]", "", title.casefold()):
            return code + LATIN
    if m := re.fullmatch(
        r"(?:roman(?:i[sz]ed)? )?(\w+?)(?: (?:in|with|using) (?:english|roman|latin) (?:letters?|script|alphabet))?",
        text,
        re.I,
    ):
        if (
            (code := tongues.called(m[1]))
            and code != "en"
            and re.search(r"(?i)^roman|letters?$|script$|alphabet$", text)
        ):
            return code + LATIN
    return tongues.called(re.sub(r"(?i)^(?:pure|proper|real|only|plain)\s+", "", text)) or None


def chosen(words):
    """The style that the model has named for good: “Tanglish”, “English”, “as they speak”. None when that is no language."""
    text = " ".join(str(words).split()).strip(' .!?"“”')
    return (
        "" if re.fullmatch(r"(?i)as (?:they|the user|i) speaks?|(?:the )?usual(?: way)?|normal", text) else called(text)
    )


_NAMED = re.compile(
    r"(?i)(?<![a-z])(english|t(?:h)?anglish|hinglish|"
    + "|".join(sorted({one[0].lower() for one in tongues.LANGUAGES.values()} - {"english"}))
    + r")(?=la\b|le\b|lo\b|il\b|[^a-z]|$)"
)


TIRED = "a moment ago as well"


def again(words, before, answers):
    """A line for the model when they name a language now that they have named a moment ago as well: they may be tired of asking for it. `before`: what they said then."""
    for name in dict.fromkeys(one.lower() for one in _NAMED.findall(words)):
        if called(name) != answers and any(name in (one.lower() for one in _NAMED.findall(said)) for said in before):
            title = name.title()
            return f'They have named {title} {TIRED}. When they ask now for your ANSWER in {title}, it is the second time: then your first line is "always answers: {title}". When it is about a text for somebody else, or about something else, do not write it'
    return ""


def _how(style):
    code, latin = parts(style)
    if style == "en":
        return "in plain English, whatever language they speak and whatever language you have just typed for them"
    title, own = tongues.LANGUAGES[code]
    if not latin:
        return f"in {title}, in its own letters ({own}). Usual English words may stay"
    example = f", such as “{MIXED[code][1]}”" if code in MIXED else ""
    return f"in {name(style)}: {title} as people write it to friends on a phone, in English letters only and mixed with the usual English words{example}. Never in the letters of {title}"


# How it talks to the user: (what it is called in the settings, what the model is told)
TONES = {
    "": ("Normal", ""),
    "friendly": (
        "Friendly",
        "Sound like a good friend and not like a program: react first, then say the fact, relaxed and in everyday words, with an emoji that fits. “All set, your mail is open 👍” and not “The mail is open.”, “Go for the second one, it's a steal at 40 euros 🙌” and not “The second one is the cheapest at 40 euros.”, “Oh no, that one is sold out 😕” and not “It is sold out.” One or two short sentences",
    ),
    "professional": (
        "Professional",
        "Talk to the user like a good assistant in an office: polite, clear and factual, in whole sentences such as “Your mail is now open.”, without emojis, jokes and small talk",
    ),
    "short": (
        "Very short",
        "Answer the user as short as it goes: a few words, such as “Sent.”, “Edge is open.” or “3 buses, the first at 9:10 pm.”. Nothing that they did not ask",
    ),
    "playful": (
        "Playful",
        "Sound like somebody in a good mood and with wit: a small joke or a friendly tease, in one short sentence with the fact in it. Not about money, health, something sad or a mistake: there be plain and kind",
    ),
}
MINE = "own:"  # before what the user has written themselves
LONGEST = 200


def tone(value):
    """What the model is told about how to talk to the user. "" for the normal way."""
    value = str(value or "")
    if value.startswith(MINE):
        text = " ".join(value[len(MINE) :].split())[:LONGEST].replace("“", '"').replace("”", '"')
        line = f"This is how the user wants you to talk to them, in their own words: “{text}”" if text else ""
    else:
        line = TONES.get(value, ("", ""))[1]
    return (
        line
        and line
        + ". That is only about the wording of what you say to them (done, ask, say, stuck): the facts stay complete and true, what you do stays the same, and what you write to other people is not meant."
    )


def told(answers, typed, way=""):
    """What the model has to know about it. "" when nothing was chosen. `way`: the tone."""
    lines = [tone(way)] if tone(way) else []
    if answers and known(answers):
        lines.append(f"What you say to the user (done, ask, say, stuck) you write {_how(answers)}.")
    if typed and known(typed):
        ask = (
            f" Only what the other person reads: “{ASKS[typed][0]}” becomes “{ASKS[typed][1]}”."
            if typed in ASKS
            else ""
        )
        lines.append(
            f"What you type for them to other people, such as messages, replies and comments, you write {_how(typed)}.{ask} Not when they name another language for it or give the exact words. "
            "Names, addresses, searches and code stay as they are."
        )
    return " ".join(lines)


ALWAYS = r"(?:from now on|always|every time|in future|by default)"
_ANSWERS = re.compile(
    rf"(?:please )?(?:{ALWAYS} )?(?:(?:reply|respond|write|talk) to me|answer me|(?:give|write|show) (?:me )?(?:your |the )?(?:answers|replies)) (?:{ALWAYS} )?(?:in|with) (.{{2,40}}?)(?: {ALWAYS})?",
    re.I,
)
_TYPES = re.compile(
    rf"(?:please )?(?:{ALWAYS} )?(?:type|write|send) (?:all )?(?:my|the) (?:messages|replies|chats|texts)(?: {ALWAYS})? (?:in|with) (.{{2,40}}?)(?: {ALWAYS})?",
    re.I,
)
_GOOD = re.compile(
    rf"(?:please )?(?:({ALWAYS}) )?(answer|reply|respond|type|write|write messages|type messages|send messages)(?: (?:in|with)) (.{{2,40}}?)(?: ({ALWAYS}))?",
    re.I,
)
_MINE = re.compile(r"(?:my (?:own )?language|the language (?:that )?i speak|the same language)", re.I)


# How people name a tone
_SOUNDS = [
    (re.compile(words, re.I), key)
    for words, key in (
        (
            r"(?:more |very |really |a (?:bit|little) )*(?:friendl(?:y|ier)|nice(?:r)?|warm(?:er|ly)?|casual(?:ly)?|relaxed|informal(?:ly)?|like (?:a|my) (?:good |best )?friend|like friends)",
            "friendly",
        ),
        (
            r"(?:more |very |really |a (?:bit|little) )*(?:professional(?:ly)?|formal(?:ly)?|polite(?:ly)?|serious(?:ly)?|business ?like|like (?:a|an) (?:assistant|secretary|butler))",
            "professional",
        ),
        (
            r"(?:more |very |really |a (?:bit|little) )*(?:short(?:er|ly)?|brief(?:ly|er)?|concise(?:ly)?|to the point|less wordy|in (?:a )?few words)",
            "short",
        ),
        (
            r"(?:more |very |really |a (?:bit|little) )*(?:funn(?:y|ier)|playful(?:ly)?|witty|cheerful(?:ly)?|cheeky|with (?:some )?(?:humou?r|jokes))",
            "playful",
        ),
        (r"(?:as )?(?:normal(?:ly)?|usual(?:ly)?|before|like before|as always)(?: again)?", ""),
    )
]
_POLITELY = r"(?:(?:please|can you|could you|i want you to|you should|you can|from now on|always|now|okay|ok|and)\W+)*"
_LATER = r"(?:\W+(?:from now on|always|every time|in future|again|please|okay|ok|with me|to me))*\W*"
_TONE = [
    re.compile(rf"{_POLITELY}{words}{_LATER}", re.I)
    for words in (
        r"(?:talk|speak|answer|reply|respond|be|sound) (?:to|with) me (?:in )?(?:a |an )?(?P<way>.{3,40}?)(?: (?:tone|voice|way|manner|style))?",
        r"(?:talk|speak|answer|sound|be) (?P<way>.{3,40}?)",
        r"answer me (?:in )?(?:a |an )?(?P<way>.{3,40}?)(?: (?:tone|voice|way|manner|style))?",
        r"(?:keep|make|write|give me) (?:all )?(?:your|the) (?:answers|replies|responses) (?P<way>.{3,40}?)",
        r"(?:your|the) (?:answers|replies|responses) (?:should|shall|must|have to|need to) be (?P<way>.{3,40}?)",
        r"(?:use|take|have) (?:a|an) (?P<way>.{3,30}?) (?:tone|voice|way|manner|style)(?: (?:with me|when you (?:talk|speak|answer|reply)(?: to me)?|for (?:your|the) (?:answers|replies)|in (?:your|the) (?:answers|replies)))",
    )
]
_TOO_LONG = re.compile(
    rf"{_POLITELY}(?:your|the) (?:answers|replies) are (?:much |way |far )?too long{_LATER}|{_POLITELY}(?:talk|say|write) less{_LATER}",
    re.I,
)


def _tone_wish(text):
    if _TOO_LONG.fullmatch(text):
        return "short"
    for pattern in _TONE:
        if m := pattern.fullmatch(text):
            for words, key in _SOUNDS:
                if words.fullmatch(m["way"].strip(" ,.")):
                    return key
    return None


def wish(text):
    """(setting, style) when somebody wants that from now on. None when it is only about the message in front: “reply in Tanglish”."""
    text = " ".join(text.split()).strip(" .!?")
    if (sounds := _tone_wish(text)) is not None:
        return "tone", sounds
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
