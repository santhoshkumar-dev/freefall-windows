"""The colour sets that Freefall can wear. Only the blossom, its button and the panel take the colour. Answers and the pointer are always dark.

To add one, add a line. Everything else is made from it.
"""

import re
from collections import namedtuple

# work and rest: the blossom while it works and while it listens, from top to bottom. main: buttons. deep: the darkest shade of it.
# ink: words on the light panel, and the ground of the dark one. tint: the light panel. words: what people call it.
Set = namedtuple("Set", "label work rest main deep ink tint words")

DEFAULT = "lavender"
SETS = dict(
    lavender=Set(
        "Lavender",
        ("#dccfff", "#a78bfa", "#7c4df0"),
        ("#ece5ff", "#c9b8fc", "#9a7ff0"),
        "#6d3fd8",
        "#4c2a9c",
        "#21163f",
        "#fbf9ff",
        "purple violet lilac lila",
    ),
    candy=Set(
        "Candy",
        ("#ffc9e3", "#d9a0f0", "#8f7cf5"),
        ("#ffe4f1", "#ecccf7", "#bfb2fa"),
        "#8b4fd0",
        "#5f3297",
        "#2a1740",
        "#fefaff",
        "pastel cotton",
    ),
    berry=Set(
        "Berry",
        ("#f5c6f9", "#d66be6", "#9b27af"),
        ("#fae3fc", "#e9b1f1", "#c876d8"),
        "#9b27af",
        "#6d1a7d",
        "#2e1035",
        "#fefaff",
        "magenta plum",
    ),
    rose=Set(
        "Rose",
        ("#ffd0dd", "#ff86a8", "#e2447c"),
        ("#ffe5ec", "#ffb8cb", "#ee80a4"),
        "#c02463",
        "#861842",
        "#3a1323",
        "#fffafb",
        "pink",
    ),
    sunset=Set(
        "Sunset",
        ("#ffc46b", "#ff7a7a", "#c43fa0"),
        ("#ffe2b5", "#ffb5ae", "#dd8cc8"),
        "#b8358f",
        "#7f2263",
        "#351228",
        "#fffafa",
        "evening",
    ),
    sunrise=Set(
        "Sunrise",
        ("#ffd3a8", "#ff8f66", "#ee5a45"),
        ("#ffe6cf", "#ffbf9c", "#f58b6c"),
        "#c8452b",
        "#8f2c1c",
        "#3a1a12",
        "#fffaf6",
        "orange coral peach",
    ),
    honey=Set(
        "Honey",
        ("#ffe9a3", "#ffc53d", "#f0930a"),
        ("#fff3cf", "#ffdc8a", "#f2b445"),
        "#b45a09",
        "#7d3c06",
        "#33220a",
        "#fffdf6",
        "yellow gold golden amber",
    ),
    aurora=Set(
        "Aurora",
        ("#d9f77f", "#4ddb95", "#0d9488"),
        ("#eafbbd", "#9be8bd", "#4db8a6"),
        "#0f766e",
        "#0b534e",
        "#082f2d",
        "#f8fdf8",
        "teal lime turquoise",
    ),
    mint=Set(
        "Mint",
        ("#a7f3d0", "#34d399", "#059669"),
        ("#d3f8e5", "#93e6c4", "#3fbf94"),
        "#047857",
        "#065f46",
        "#07301f",
        "#f6fcf9",
        "green",
    ),
    xenode=Set(
        "Xenode",
        ("#b5dfbc", "#6fb07e", "#355e3b"),
        ("#cfe6d2", "#9dc9a4", "#6a9a73"),
        "#355e3b",
        "#273f2c",
        "#16241a",
        "#fbfbf8",
        "forest olive dark+green",
    ),
    twilight=Set(
        "Twilight",
        ("#c7d2fe", "#818cf8", "#4338ca"),
        ("#e0e7ff", "#b4bcfb", "#7c83ee"),
        "#4f46e5",
        "#3730a3",
        "#1a1840",
        "#fafaff",
        "indigo blue night",
    ),
    graphite=Set(
        "Graphite",
        ("#e3e6ec", "#9aa2b1", "#4b5363"),
        ("#f0f2f5", "#c4cad4", "#8d95a3"),
        "#3f4654",
        "#2a2f3a",
        "#17191e",
        "#fbfbfc",
        "grey gray silver neutral black",
    ),
)

_OWN = r"(?:(?:your|freefalls?)(?: own)? colou?rs?|(?:the |your |freefalls? )?(?:colou?r )?(?:theme|scheme))"
_TO = re.compile(
    rf"(?:(?:please )?(?:change|switch|set|turn|make) )?{_OWN}(?: (?:to|into|in|as))? (?:the )?(.+?)(?: colou?rs?| theme| one)?"
)
_NEXT = re.compile(
    rf"(?:(?:show|give|take|use|try) (?:me )?)?(?:the )?(?:next|another|a different|a new) (?:colou?r )?(?:theme|scheme)|(?:change|switch) {_OWN}"
)


def get(name):
    return SETS.get(name) or SETS[DEFAULT]


def called(word):
    """The set that somebody means by “purple” or “cotton candy”, or ""."""
    said = set(re.findall(r"[a-z]+", word.casefold()))
    fits = [
        (token.count("+"), name)
        for name, one in SETS.items()
        for token in [name, *one.words.split()]
        if set(token.split("+")) <= said
    ]
    return max(fits, key=lambda fit: fit[0])[1] if fits else ""  # “dark green” is another one than “green”


def asked(key, now):
    """For a phrase without punctuation: the name of the set that is wanted, "" for a colour that there is not, None when it is about something else.
    “Make it red” is about what is drawn on the screen, so Freefall's own colour has to be named."""
    if _NEXT.fullmatch(key):
        names = list(SETS)
        return names[(names.index(now) + 1) % len(names)] if now in names else DEFAULT
    found = _TO.fullmatch(key)
    if not found:
        return None
    # “Change the theme to dark” is about Windows
    return called(found[1]) or ("" if re.search(r"\b(?:your|freefalls?)\b", key) else None)
