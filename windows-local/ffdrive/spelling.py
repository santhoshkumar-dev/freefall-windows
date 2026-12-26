"""What somebody spells, as characters. Local words only: nothing here asks a model or writes a log.

Every letter is a small one unless "capital" stands before it: speech recognition writes capitals as it likes.
Rather no answer than a wrong one: whoever calls this asks again when there is a word that is no character.
"""

import re

NATO = dict(
    zip(
        "abcdefghijklmnopqrstuvwxyz",
        (
            "alpha alfa",
            "bravo",
            "charlie charley",
            "delta",
            "echo",
            "foxtrot fox",
            "golf",
            "hotel",
            "india",
            "juliet juliett juliette",
            "kilo",
            "lima",
            "mike",
            "november",
            "oscar",
            "papa",
            "quebec",
            "romeo",
            "sierra",
            "tango",
            "uniform",
            "victor",
            "whiskey whisky",
            "xray",
            "yankee",
            "zulu",
        ),
    )
)
WORDS = {word: letter for letter, words in NATO.items() for word in words.split()}
DIGITS = {
    "zero": "0",
    "null": "0",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
    "niner": "9",
}
# How a lone letter is written down when it is heard as a word. Only letters that no digit or symbol sounds like.
NAMES = {
    "bee": "b",
    "sea": "c",
    "dee": "d",
    "gee": "g",
    "jay": "j",
    "kay": "k",
    "pee": "p",
    "queue": "q",
    "cue": "q",
    "tee": "t",
    "tea": "t",
    "vee": "v",
    "zee": "z",
    "zed": "z",
    "ex": "x",
}
SYMBOLS = {
    "at sign": "@",
    "at symbol": "@",
    "at the rate": "@",
    "at the rate of": "@",
    "at the rate sign": "@",
    "at rate": "@",
    "hash sign": "#",
    "hash symbol": "#",
    "hash": "#",
    "hashtag": "#",
    "pound sign": "#",
    "number sign": "#",
    "dollar sign": "$",
    "dollar": "$",
    "euro sign": "€",
    "percent sign": "%",
    "percent": "%",
    "ampersand": "&",
    "and sign": "&",
    "asterisk": "*",
    "star": "*",
    "exclamation mark": "!",
    "exclamation point": "!",
    "exclamation": "!",
    "question mark": "?",
    "full stop": ".",
    "period": ".",
    "dot": ".",
    "point": ".",
    "comma": ",",
    "semicolon": ";",
    "colon": ":",
    "underscore": "_",
    "hyphen": "-",
    "minus": "-",
    "dash": "-",
    "minus sign": "-",
    "plus": "+",
    "plus sign": "+",
    "equals": "=",
    "equals sign": "=",
    "equal sign": "=",
    "backslash": "\\",
    "forward slash": "/",
    "slash": "/",
    "vertical bar": "|",
    "pipe": "|",
    "tilde": "~",
    "tilda": "~",
    "caret": "^",
    "double quote": '"',
    "quotation mark": '"',
    "single quote": "'",
    "apostrophe": "'",
    "backtick": "`",
    "open bracket": "(",
    "close bracket": ")",
    "left bracket": "(",
    "right bracket": ")",
    "open parenthesis": "(",
    "close parenthesis": ")",
    "square bracket open": "[",
    "square bracket close": "]",
    "open square bracket": "[",
    "close square bracket": "]",
    "open curly bracket": "{",
    "close curly bracket": "}",
    "open curly brace": "{",
    "close curly brace": "}",
    "less than": "<",
    "less than sign": "<",
    "greater than": ">",
    "greater than sign": ">",
    "space": " ",
    "space bar": " ",
}
SIGNS = r"@#$€%&*_+=\\/|~^<>(){}\[\]"  # never mere punctuation of a transcript
MOST = max(len(name.split()) for name in SYMBOLS)


def characters(heard):
    """(characters, words that are none)"""
    text = re.sub(r"\bx[\s-]*rays?\b", "xray", heard.replace("’", "'"), flags=re.I)
    text = re.sub(r"\bfox[\s-]+trot\b", "foxtrot", text, flags=re.I)
    text = re.sub(rf"([{SIGNS}])\s*(?:signs?|symbols?)\b", r"\1 ", text, flags=re.I)  # "$ sign"
    text = re.sub(
        r"\b([a-z])\s*(?:(?:as|is) (?:in|an?)|for|like)\s+\1[a-z]+\b", r"\1", text, flags=re.I
    )  # "A as in apple", also written "A is an apple"
    if money := re.search(r"[$€£]\s?\d", text):
        return "", [money[0]]  # "four, dollar sign" is written "$4": the order is lost
    from .tongues import LETTERS

    raw = re.findall(rf"(?:[^\W\d_]|[{LETTERS}])+(?:'[^\W\d_]+)?|\d|[{SIGNS}]", text)
    parts = [part.casefold() for part in raw]
    out, unknown, n, big, times = [], [], 0, False, 1
    while n < len(parts):
        part = parts[n]
        size = next((k for k in range(min(MOST, len(parts) - n), 0, -1) if " ".join(parts[n : n + k]) in SYMBOLS), 0)
        if part in ("capital", "uppercase", "upper", "big"):
            big, n = True, n + 1 + (parts[n + 1 : n + 2] == ["case"])
            continue
        if part in ("small", "lowercase", "lower", "letter", "digit", "number"):
            n += 1 + (parts[n + 1 : n + 2] == ["case"])
            continue
        if part in ("double", "triple") and n + 1 < len(parts):
            times, n = 2 if part == "double" else 3, n + 1
            continue
        char = (
            SYMBOLS[" ".join(parts[n : n + size])]
            if size
            else (
                part
                if part.isdigit() or re.fullmatch(f"[{SIGNS}]", part)
                else WORDS.get(part) or DIGITS.get(part) or NAMES.get(part) or (part if len(part) == 1 else "")
            )
        )
        if char:
            out.append((char.upper() if big else char) * times)
        elif raw[n].isupper() and len(part) <= 8 and not big and times == 1:
            out.append(part)  # "KXBT": letters written as one word
        else:
            unknown.append(part)
        big, times, n = False, 1, n + max(1, size)
    return "".join(out), unknown


def digits(heard, length=6):
    """A code read out by the user: exactly `length` digits, or "" when it is anything else."""
    text, unknown = characters(heard)
    return text if not unknown and re.fullmatch(rf"\d{{{length}}}", text) else ""
