"""The question about cookies that many pages lay over everything else. The answer is the one that gives away least.

It is known by its buttons and their places alone, as Windows tells them. Where there is no button that refuses, and where
it is not sure that the question is about cookies, nothing is pressed.
"""

from __future__ import annotations

import re

from .names import BUTTON, LINK

TEXT = 50020
_MORE = r"(?:optional|additional|non-?essential|non-?necessary|unnecessary|other|tracking|analytics|marketing)"
_LEAST = r"(?:strictly )?(?:necessary|essential|required|mandatory)"
# These say themselves what they are.
_CLEAR = re.compile(
    rf"(?:(?:accept|allow|use|keep|only|save) )*(?:the )?{_LEAST}(?: cookies)? only|(?:(?:accept|allow|use|keep) )?only (?:(?:accept|allow|use) )?(?:the )?{_LEAST}(?: cookies)?|"
    rf"(?:accept|allow|use|keep) (?:the )?{_LEAST}(?: cookies)?|(?:reject|decline|refuse|deny)(?: all)?(?: (?:the )?{_MORE})? cookies|(?:reject|decline|refuse|deny)(?: all)? {_MORE}|"
    r"continue without (?:accepting|agreeing|consent)|i do not (?:accept|agree|consent)",
    re.I,
)
# These could be about anything, so it depends on what is around them.
_NO = re.compile(
    r"(?:no,? )?(?:i )?(?:reject|decline|refuse|deny|disagree)(?: all)?(?: (?:and|&) (?:close|continue))?|no,? (?:thanks|thank you)",
    re.I,
)
_YES = re.compile(
    r"(?:yes,? )?(?:i(?:'m| am)? )?(?:accept|agree|allow|consent)(?: to)?(?: all)?(?: cookies)?(?: (?:and|&) (?:close|continue|proceed))?|ok(?:ay)?|got it|that's ok(?:ay)?",
    re.I,
)
_SETTINGS = re.compile(
    r"\bcookies?\b|\bpreference center\b|\bmanage (?:my |your )?(?:preferences|choices|consent)\b", re.I
)
_ABOUT = re.compile(r"\b(?:cookies?|your privacy|tracking technolog\w+|personal data)\b", re.I)


def _name(row):
    return " ".join(re.sub(r",? opens .*$", "", row["title"], flags=re.I).replace("’", "'").split()).strip(" .!")


def _near(a, b, wide, high):
    """Whether there is no more than that between two places."""
    (x, y, w, h), (l, t, r, d) = a["rect"], b["rect"]
    return max(l - x - w, x - l - r) <= wide and max(t - y - h, y - t - d) <= high


def refusal(rows: list[dict]) -> dict | None:
    """The button that refuses the cookies, if the page asks about them."""
    buttons = [e for e in rows if e["kind"] in (BUTTON, LINK) and e["enabled"] and e["rect"] and e["title"].strip()]
    for one in buttons:
        if _CLEAR.fullmatch(_name(one)):
            return one
        if _NO.fullmatch(_name(one)):
            beside = [e for e in buttons if e is not one and _near(e, one, 330, 60)]
            if any(_YES.fullmatch(_name(e)) for e in beside) and (
                any(_SETTINGS.search(e["title"]) for e in beside)
                or any(
                    e["kind"] == TEXT and e["rect"] and _ABOUT.search(e["title"]) and _near(e, one, 60, 260)
                    for e in rows
                )
            ):
                return one
    return None
