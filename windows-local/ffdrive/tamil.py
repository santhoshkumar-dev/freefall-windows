"""Tamil, and Tamil with English words in it, for the few commands that need no model: "Notepad open பண்ணு" is "open Notepad".

A phrase becomes the English command that the fixed rules know, or it stays as it is. Everything else is understood by the model, which gets the
user's own words. Whatever is to be typed or looked for is never translated.
"""

from __future__ import annotations

import re
import unicodedata

TAMIL = re.compile(r"[\u0b80-\u0bff]")
# “Do it”, as an order, in the ways that people say it. “பண்ணாதே” and “பண்ணிட்டியா” are something else, so a word has to end here.
DO = (
    r"(?:பண்ணு(?:ங்க|ங்கள்|ங்களேன்|டா|ப்பா|ங்கப்பா)?|பண்ணேன்|பண்ணிடு(?:ங்க|ங்கள்)?|பண்ணிரு(?:ங்க)?|பண்ணிவிடு(?:ங்கள்)?|பண்ணி விடு(?:ங்கள்)?|பண்ணவும்|பண்ணனும்|பண்ணணும்|"
    r"செய்|செய்யு(?:ங்க|ங்கள்)?|செய்யவும்|செய்ங்க|செஞ்சிடு(?:ங்க)?|செய்து விடு(?:ங்கள்)?)"
)
OBJECT = r"(?:[-\s]?ஐ|[-\s]?யை|[-\s]?அ)?"  # “YouTube-ஐ”
END = r"(?=$|[\s,.!?])"
_SOFT = re.compile(
    r"^(?:(?:hey|ok|okay|ஓகே|please|ப்ளீஸ்|freefall|free fall|ஹே|ஏய்|தயவு ?செய்து|கொஞ்சம்|இப்போ|இப்ப|இப்போது|சும்மா|எனக்கு|நீ|நீங்க|ஒரு தடவை|ஒரு வாட்டி|அப்புறம்|அப்பறம்|பிறகு|and|then)[\s,.!]+)+",
    re.I,
)
_LAST = re.compile(r"(?:[\s,]+(?:please|ப்ளீஸ்|ஓகே|ஓகேவா|சரியா|டா|டி|ப்பா|பா|மா|sir|bro|ப்ரோ|உடனே|now|இப்போ|இப்ப|எனக்கு))+$", re.I)


def _any(*words):
    return re.compile("(?:" + "|".join(words) + ")", re.I)


_THIS = r"(?:(?:இதை|இத|அதை|அத|இந்த (?:window|app|tab|page)[-\s]?(?:ஐ|அ)?|window[-\s]?ஐ?|இந்த ஜன்னலை) )"
_SOUND = r"(?:(?:the )?(?:sound|volume|சவுண்ட்|சவுண்டு|வால்யூம்|சத்தம்|சத்தத்தை|ஒலி|ஒலியை)[-\s]?(?:ஐ|அ)?(?: (?:கொஞ்சம்|இன்னும்))*)"
_SONG = r"(?:(?:இந்த )?(?:பாட்டு|பாட்டை|பாட்ட|பாடல்|பாடலை|song|music|video|வீடியோ|வீடியோவை)[-\s]?(?:ஐ|அ)?)"
FIXED = [
    (_any(*said), plain)
    for plain, said in (
        (
            "stop",
            (
                r"நிறுத்து(?:ங்க|ங்கள்)?",
                r"நிப்பாட்டு(?:ங்க|ங்கள்)?",
                r"நிறுத்திடு(?:ங்க)?",
                rf"stop(?: {DO})?",
                r"போதும்(?: நிறுத்து(?:ங்க)?)?",
                r"எல்லாத்தையும் (?:நிறுத்து|நிப்பாட்டு)(?:ங்க)?",
                rf"எல்லாத்தையும் stop {DO}",
            ),
        ),
        (
            "cancel",
            (rf"cancel(?: {DO})?", r"விட்டுடு(?:ங்க)?", r"விடு(?:ங்க)?", r"வேண்டாம் விடு(?:ங்க)?", r"வேணாம் விடு(?:ங்க)?"),
        ),
        (
            "wait",
            (
                r"இரு(?:ங்க|ங்கள்)?",
                r"(?:கொஞ்சம்|ஒரு நிமிஷம்|ஒரு நிமிடம்|ஒரு செகண்ட்) ?(?:இரு(?:ங்க|ங்கள்)?|பொறு(?:ங்க|ங்கள்)?)?",
                r"பொறு(?:ங்க|ங்கள்)?",
                rf"wait(?: {DO})?",
            ),
        ),
        ("continue", (r"தொடர்", r"தொடரு(?:ங்க|ங்கள்)?", r"தொடரவும்", rf"continue {DO}", r"மேல பண்ணு(?:ங்க)?")),
        (
            "yes send it",
            (
                r"(?:ஆமா|ஆமாம்|ஆம்|சரி|yes)[\s,]+அனுப்பு(?:ங்க|ங்கள்)?",
                rf"(?:(?:ஆமா|ஆமாம்|சரி|yes)[\s,]+)?send {DO}",
                r"அனுப்பு(?:ங்க|ங்கள்)?",
                r"அனுப்பிடு(?:ங்க)?",
            ),
        ),
        (
            "dont send it",
            (r"அனுப்ப ?(?:வேண்டாம்|வேணாம்)", r"அனுப்பாத(?:ே|ீங்க|ீர்கள்)?", r"send பண்ண ?(?:வேண்டாம்|வேணாம்)", r"send பண்ணாத(?:ே|ீங்க)?"),
        ),
        (
            "yes",
            (
                r"ஆமா(?:ம்)?(?:[\s,]+(?:ஆமா(?:ம்)?|சரி|பண்ணு(?:ங்க)?|செய்))*",
                r"ஆம்",
                r"சரி(?:ங்க)?(?:[\s,]+(?:சரி|பண்ணு(?:ங்க)?|செய்))*",
                r"ஓகே(?:[\s,]+(?:பண்ணு(?:ங்க)?|சரி))?",
                rf"(?:yes|ok|okay)[\s,]+{DO}",
                r"பண்ணு(?:ங்க)?",
                r"தாராளமா(?: பண்ணு(?:ங்க)?)?",
            ),
        ),
        (
            "no",
            (
                r"இல்ல(?:ை)?(?:[\s,]+(?:இல்ல(?:ை)?|வேண்டாம்|வேணாம்))*",
                r"வேண்டாம்",
                r"வேணாம்",
                r"வேண்டா",
                r"பண்ணாத(?:ே|ீங்க)?",
                r"பண்ண ?(?:வேண்டாம்|வேணாம்)",
                r"கூடாது",
            ),
        ),
        (
            "do it again",
            (
                rf"(?:மறுபடி|மறுபடியும்|திரும்ப|திரும்பவும்|திருப்பி|again|இன்னொரு தடவை|இன்னொரு வாட்டி) {DO}",
                r"மறுபடியும்",
                r"இன்னொரு (?:தடவை|வாட்டி)",
            ),
        ),
        (
            "scroll down",
            (
                rf"(?:கீழே|கீழ)(?: scroll)?(?: {DO}| போ(?:ங்க)?)",
                rf"scroll(?: down)? {DO}",
                r"(?:கீழே|கீழ) scroll",
                r"இன்னும் கீழே(?: போ(?:ங்க)?)?",
            ),
        ),
        (
            "scroll up",
            (rf"(?:மேலே|மேல)(?: scroll {DO}| scroll| போ(?:ங்க)?)", rf"scroll up {DO}", r"இன்னும் மேலே(?: போ(?:ங்க)?)?"),
        ),
        (
            "volume up",
            (rf"{_SOUND} (?:கூட்டு(?:ங்க)?|ஏத்து(?:ங்க)?|அதிகமாக்கு(?:ங்க)?|அதிகம் {DO}|(?:increase|up) {DO}|ஜாஸ்தி {DO})",),
        ),
        (
            "volume down",
            (
                rf"{_SOUND} (?:குறை(?:ங்க|க்கவும்)?|குறைச்சிடு(?:ங்க)?|கம்மி {DO}|கம்மியாக்கு(?:ங்க)?|(?:reduce|decrease|low|down) {DO})",
            ),
        ),
        ("mute", (rf"(?:{_SOUND} )?mute {DO}", rf"{_SOUND} (?:நிறுத்து|off {DO})")),
        ("unmute", (rf"(?:{_SOUND} )?unmute {DO}",)),
        ("pause the music", (rf"{_SONG} (?:நிறுத்து(?:ங்க)?|நிப்பாட்டு(?:ங்க)?|(?:stop|pause) {DO})", rf"pause {DO}")),
        ("resume the music", (rf"{_SONG} (?:தொடரு(?:ங்க)?|தொடர்|(?:resume|continue) {DO})", rf"resume {DO}")),
        (
            "next song",
            (
                r"அடுத்த (?:பாட்டு|பாடல்|song)(?: (?:போடு(?:ங்க)?|வை|play " + DO + r"))?",
                rf"next song (?:போடு(?:ங்க)?|play {DO}|{DO})",
            ),
        ),
        ("previous song", (r"(?:முந்தின|முந்தைய|முன்னாடி|பழைய) (?:பாட்டு|பாடல்|song)(?: (?:போடு(?:ங்க)?|வை))?",)),
        ("close this", (rf"{_THIS}?(?:மூடு(?:ங்க|ங்கள்)?|மூடிடு(?:ங்க)?|close {DO})",)),
        ("minimize this", (rf"{_THIS}?minimi[sz]e {DO}",)),
        ("maximize this", (rf"{_THIS}?maximi[sz]e {DO}",)),
        ("go back", (rf"(?:பின்னாடி|பின்னால்|பின்னாலே|திரும்பி|back|முந்தைய page-?க்கு)(?: (?:போ(?:ங்க|ங்கள்)?|{DO}))",)),
        ("go forward", (rf"(?:முன்னாடி|forward) (?:போ(?:ங்க)?|{DO})",)),
        ("undo", (rf"{_THIS}?undo {DO}",)),
        ("redo", (rf"{_THIS}?redo {DO}",)),
        ("copy this", (rf"{_THIS}?copy {DO}",)),
        ("paste", (rf"{_THIS}?(?:இங்க |இங்கே )?paste {DO}",)),
        ("cut this", (rf"{_THIS}?cut {DO}",)),
        ("select all", (rf"(?:எல்லாத்தையும் |எல்லாம் )?select(?: all)? {DO}",)),
        ("refresh", (rf"{_THIS}?(?:refresh|reload) {DO}",)),
        ("zoom in", (rf"zoom(?: in)? {DO}", r"பெருசாக்கு(?:ங்க)?")),
        ("zoom out", (rf"zoom out {DO}",)),
        ("new tab", (rf"(?:ஒரு )?(?:புது|புதிய|new) tab (?:open {DO}|திற(?:ங்க)?|{DO})",)),
        ("close this tab", (rf"(?:இந்த )?tab[-\s]?(?:ஐ|அ)? (?:மூடு(?:ங்க)?|close {DO})",)),
        (
            "scratch that",
            (
                r"(?:அதை|அத|இதை|கடைசியா சொன்னதை|கடைசியா சொன்னத|நான் சொன்னதை) (?:அழி(?:ங்க)?|அழிச்சிடு(?:ங்க)?|எடுத்துடு(?:ங்க)?)",
                rf"(?:அதை|அத) (?:scratch|erase) {DO}",
            ),
        ),
        (
            "stop dictation",
            (
                rf"(?:dictation|typing|டைப்பிங்|type பண்றத|type பண்றதை|எழுதுறத|எழுதுறதை|எழுதுவதை)[-\s]?(?:ஐ|அ)? (?:நிறுத்து(?:ங்க|ங்கள்)?|நிப்பாட்டு(?:ங்க)?|(?:stop|end|off|finish) {DO})",
                rf"stop (?:dictation|typing) {DO}",
            ),
        ),
        (
            "start dictation",
            (
                rf"dictation[-\s]?(?:ஐ|அ)? (?:ஆரம்பி(?:ங்க)?|தொடங்கு(?:ங்க)?|(?:start|begin|on) {DO})",
                rf"start dictation {DO}",
            ),
        ),
        (
            "type what i am saying",
            (
                r"(?:நான் )?(?:இப்போ |இப்ப |இனிமே )?(?:சொல்றத|சொல்றதை|சொல்றது|சொல்வதை|சொல்லுறத|சொல்லுறதை|சொல்ற எல்லாத்தையும்|பேசுறத|பேசுறதை|பேசுவதை|பேசுற எல்லாத்தையும்|சொல்லச் சொல்ல|சொல்ல சொல்ல|பேசப் பேச|பேச பேச)"
                rf"(?:[-\s]?ஐ)?(?: (?:எல்லாம்|எல்லாத்தையும்|அப்படியே|live-?ஆ|உடனே|கூடவே|அங்க|அங்கே|இங்க|இங்கே|அதுல))* (?:(?:type|write|note|டைப்) {DO}|எழுது(?:ங்க|ங்கள்)?|எழுதிடு(?:ங்க)?)",
            ),
        ),
    )
]
OPEN = rf"(?:(?:open|start|launch|ஓபன்) {DO}|திற(?:ங்க|ங்கள்|க்கவும்|ந்திடு)?)"
OPENED = r"(?:(?:open|start|launch|ஓபன்) (?:பண்ணி|பண்ணிட்டு|பண்ணிவிட்டு|பண்ணி விட்டு|செய்து|செஞ்சு)|திறந்து(?:ட்டு|விட்டு)?|போய்|போயி)"  # “open it and …”
NAME = r"(?P<name>[A-Za-z0-9][A-Za-z0-9\u00c0-\u024f .+&'’_-]{0,40}?)(?:-?(?:ல|இல்|க்கு|ல போய்))?"
_OPEN = re.compile(rf"{NAME}{OBJECT}\s+{OPEN}", re.I)
_THEN = re.compile(
    rf"{NAME}{OBJECT}\s+(?:{OPENED}|{OPEN}[\s,.]+(?:அப்புறம்|அப்பறம்|பிறகு|and|then)){END}[\s,]*(?P<rest>.*)", re.I | re.S
)
_PLAY = re.compile(
    rf"(?P<song>.+?)(?:[-\s]?ஐ|[-\s](?:பாட்டு|பாட்டை|பாட்ட|பாடல்|பாடலை|song|songs)(?:[-\s]?ஐ)?)?\s+(?:play {DO}|போடு(?:ங்க|ங்கள்)?|வை(?:ங்க)?|ப்ளே {DO})",
    re.I | re.S,
)
_FIND = re.compile(
    rf"(?P<what>.+?)(?:[-\s]?ஐ|[-\s]?ன்னு|\s+என்று|\s+பத்தி)?\s+(?:(?:search|தேடி) {DO}|தேடு(?:ங்க|ங்கள்)?)", re.I | re.S
)
_TYPE = re.compile(
    rf"(?P<text>\S.*?)(?:[-\s]?(?:ன்னு|னு|னென்று)|\s+(?:என்று|என|அப்படின்னு|அப்படினு))\s+(?:type|டைப்) {DO}", re.I | re.S
)
_ANY_SONG = re.compile(r"(?:(?:ஒரு|ஏதாவது|ஏதாவது ஒரு|நல்ல|ஒரு நல்ல|any|some|a)\s*)*(?:பாட்டு|பாடல்|song|music)?", re.I)
# “The second one”, “this one”, “my songs”: somebody has to look what that is
_POINTS_AT = re.compile(
    r"(?:முதல்|முதலாவது|ஒன்னாவது|இரண்டாவது|ரெண்டாவது|மூன்றாவது|மூணாவது|நாலாவது|நான்காவது|ஐந்தாவது|அஞ்சாவது|கடைசி|அடுத்த|இந்த|அந்த|இதை|அதை|இத|அத|இது|அது|என்|என்னோட|எனக்கு|அதே|வேற|வேறு|\d+)(?:$|[\s-])"
)
# Something is wanted, or asked. For the question whether a phrase is meant for Freefall at all.
WANTS = re.compile(
    rf"(?:^|[\s,.]){DO}{END}|(?:^|[\s,.])(?:போடு|திற|மூடு|எழுது|தேடு|காட்டு|சொல்லு|அனுப்பு|படி|வாசி|நிறுத்து|கூட்டு|குறை|அழி|எடு|போ|வை|கேளு|பாரு|காமி|மாத்து|வரை|வரைஞ்சிடு|சேரு|நீக்கு|கொடு|குடு|வா|என்ன|எப்படி|எங்க|எங்கே|யார்|யாரு|எப்போ|ஏன்|எவ்வளவு|எத்தனை|எது)(?:ங்க|ங்கள்)?{END}",
    re.I,
)
# A sentence cannot end here: “open பண்ணி …”, “மற்றும் …”
GOES_ON = re.compile(
    r"(?:^|\s)(?:பண்ணி|பண்ணிட்டு|திறந்து|மற்றும்|அப்புறம்|அப்பறம்|பிறகு|ஆனா|ஆனால்|போய்|இந்த|அந்த|ஒரு|என்னோட|என்|நான்|அதோட|இல்லன்னா|அல்லது|ஏன்னா|செய்து|எடுத்து|போட்டு|எழுதி)[\s.,…]*$"
)
SIGNS = [
    (re.compile(rf"(?:^|(?<=[\s,.])){said}{END}"), plain)
    for said, plain in (
        ("(?:அடுத்த|புதிய|புது) (?:வரி|லைன்)", "new line"),
        ("முற்றுப்புள்ளி", "full stop"),
        ("கேள்விக்குறி", "question mark"),
        ("காற்புள்ளி|கமா", "comma"),
        ("புதிய பத்தி", "new paragraph"),
    )
]


_WHOSE = r"(?:(?:என்|என்னோட|என்னுடைய|எங்க|எங்களோட|இந்த|அந்த|என்னோடது|my|the)\s+)*"
_KIND = r"(?P<kind>(?:(?:gmail|google|bank|wi-?fi|facebook|instagram|windows|laptop|pc|new|login|email|mail)[-\s]+)*(?:pass ?(?:word|code|phrase)|pin(?: number| code)?|otp|one[- ]time password|(?:verification |security )?code|cvv|card number|user ?name))"
_IS = r"(?:[-\s]?ஐ|[-\s]?அ)?(?P<is>(?:[\s,:]+(?:வந்து|வந்துட்டு|என்னன்னா|என்னனா|இதுதான்|இதான்|இது|தான்|is|ஆனது))*)[\s,:]+"
_PUT = r"(?P<put>(?:[-\s]?(?:ன்னு|னு)|\s+என்று)?\s+(?:(?:type|enter|டைப்) " + DO + r"|போடு(?:ங்க|ங்கள்)?|எழுது(?:ங்க|ங்கள்)?))?"
_SECRET = re.compile(rf"(?P<lead>(?:\S+\s+){{0,5}}?)(?P<whose>{_WHOSE}){_KIND}{_IS}(?P<text>.+?){_PUT}", re.I | re.S)
_ASKS = re.compile(r"என்ன|எப்படி|எங்க|மற|மாத்த|மாற்ற|தெரிய|தேடு|வேணும்|வேண்டும்|காட்டு|சொல்லு|இல்ல|" + DO)


def secret(text):
    """A password or a code that is said in a Tamil sentence, in the words by which it is kept on this PC: "my password is …"."""
    if not TAMIL.search(text) or not (m := _SECRET.fullmatch(" ".join(text.split()).strip(" .,!?"))):
        return text
    if (
        _ASKS.search(m["text"])
        or not (m["whose"] or m["is"] or m["put"] or re.search(r"\d", m["text"]))
        or len(m["text"].split()) > 12
    ):
        return text  # “password மறந்துட்டேன்”: somebody needs help with it
    if (TAMIL.search(m["text"]) or m["lead"] and not re.search(r"\d", m["text"])) and not m["is"].strip():
        return text
    return f"my {m['kind']} is {m['text']}"


def tidy(text):
    text = " ".join(unicodedata.normalize("NFC", text).replace("\u200c", "").replace("\u200d", "").split()).strip(
        " .,!?…"
    )
    text = _SOFT.sub("", text)
    while (shorter := _LAST.sub("", text).rstrip(" .,!?…")) != text and shorter:
        text = shorter
    return text


def plain(text):
    """The English command that this phrase is, or the phrase itself."""
    if not TAMIL.search(text) or len(text) > 400:
        return text
    said = tidy(text)
    for alone in (said, " ".join(text.split()).strip(" .,!?…")):  # “கொஞ்சம் இரு”: here the soft word belongs to it
        for pattern, english in FIXED:
            if pattern.fullmatch(alone):
                return english
    if m := _THEN.match(said):
        rest = m["rest"].strip()
        return f"open {m['name'].strip()} and {plain(rest) if rest else ''}".rstrip() if m["name"].strip() else text
    if m := _OPEN.fullmatch(said):
        return f"open {m['name'].strip()}"
    if m := _TYPE.fullmatch(said):
        return "type " + m["text"].strip(" \"“”'")
    if (m := _PLAY.fullmatch(said)) and not _POINTS_AT.match(m["song"].strip()):
        return "play a song" if _ANY_SONG.fullmatch(m["song"].strip()) else f"play {m['song'].strip()}"
    if m := _FIND.fullmatch(said):
        return f"search for {m['what'].strip()}"
    return text


def signs(text):
    """Marks that are said in Tamil, as the ones that dictation knows."""
    for pattern, english in SIGNS:
        text = pattern.sub(english, text)
    return text
