"""Numbers and addresses that were heard as words, written as a person writes them: 348, 3:45, 207, example.com.

Local rules only. "The second one", "no one" and small counts stay words. The guard that keeps codes on this PC knows
digits (cloud.withheld), so a code that was read out has to become digits before anything else sees it.
"""

import re

UNITS = {word: n for n, word in enumerate("one two three four five six seven eight nine".split(), 1)}
TEENS = {
    word: n
    for n, word in enumerate(
        "ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(), 10
    )
}
TENS = {word: 10 * n for n, word in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
SCALES = {"thousand": 10**3, "million": 10**6, "billion": 10**9}
ZERO = {"zero", "oh", "o"}
MORE = {"double": 2, "triple": 3}
_WORD = re.compile(
    r"\b(?:"
    + "|".join(
        [*UNITS, *TEENS, *TENS, *SCALES, *ZERO, *MORE, "hundred", "point", "and", r"a(?=[\s-]+(?:hundred|thousand)\b)"]
    )
    + r")\b",
    re.I,
)
_ORDINAL = r"(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|\w+(?:teenth|tieth)|tenth|eleventh|twelfth|hundredth)\b"
_CLOCK = re.compile(r"\b(?:at|by|until|till|before|after|around|from|to|for)\s+$", re.I)
_DAY = re.compile(r"\s*(?:[ap]\.?\s?m\b|in the (?:morning|afternoon|evening)|at night|tonight|sharp\b)", re.I)
_NO_CLOCK = re.compile(
    r"\s*(?:percent|per cent|%|dollars|euros|pounds|rupees|degrees|people|units|meters|metres|kilometers|kilometres|miles)",
    re.I,
)


def _below_100(words, n):
    word = words[n] if n < len(words) else ""
    if word in TENS:
        return (
            (TENS[word] + UNITS[words[n + 1]], n + 2)
            if n + 1 < len(words) and words[n + 1] in UNITS
            else (TENS[word], n + 1)
        )
    value = TEENS.get(word) or UNITS.get(word)
    return (value, n + 1) if value else None


def _after(words, n, read):
    """What follows a hundred or a thousand: "and seven", "seven"."""
    return read(words, n + 1 if n < len(words) and words[n] == "and" else n)


def _below_1000(words, n):
    found = (1, n + 1) if n < len(words) and words[n] == "a" else _below_100(words, n)
    if found and found[1] < len(words) and words[found[1]] == "hundred":
        value, n = found[0] * 100, found[1] + 1
        rest = _after(words, n, _below_100)
        return (value + rest[0], rest[1]) if rest else (value, n)
    return found


def _cardinal(words, n):
    """(value, where it ends) of the number that begins at word n, or None."""
    total, last, found = 0, 10**12, _below_1000(words, n)
    if not found:
        return None
    while found:
        value, after = found
        scale = SCALES.get(words[after]) if after < len(words) else None
        if not scale or scale >= last:
            return (total + value, after) if value < last else (total, n)
        total, last, n = total + value * scale, scale, after + 1
        found = _after(words, n, _below_1000)
    return total, n


def _written(items, joined, before, after):
    """How a row of numbers is written, or None when it stays as it is. An item is (value, words, "point" stands before it)."""
    values = [value for value, *_ in items]
    small = [value < 10 for value in values]
    if re.match(rf"[\s-]+(?:and\s+)?{_ORDINAL}", after, re.I):
        return None  # the twenty-fourth
    if any(point for *_, point in items):
        if len(items) < 2 or not items[1][2] or sum(point for *_, point in items) > 1 or max(values[1:]) > 99:
            return None
        return f"{values[0]}." + "".join(map(str, values[1:]))
    if len(items) == 1:
        value, words, _ = items[0]
        if value >= 10**6 and value % 10**6 == 0 and value < 10**9:
            return f"{value // 10**6} million"
        return str(value) if value >= 10 and words not in (["a", "hundred"], ["a", "thousand"]) else None
    if max(values) > 99:
        return " ".join(map(str, values))
    hour, minutes = values[0], values[1:]
    if (
        (_CLOCK.search(before) or _DAY.match(after))
        and not _NO_CLOCK.match(after)
        and hour
        and hour <= (23 if re.search(r"\bat\s+$", before, re.I) else 12)
        and (
            len(minutes) == 1 and 10 <= minutes[0] < 60 or len(minutes) == 2 and minutes[0] == 0 and 0 < minutes[1] < 10
        )
    ):
        return f"{hour}:{''.join(map(str, minutes))}"
    if len(items) == 2 and (all(small) or joined and not any(value % 10 for value in values)):
        return None  # "one two", "fifty-fifty"
    return "".join(map(str, values))


def numerals(text):
    """The text with its numbers as digits."""
    out, done = [], 0
    found = list(_WORD.finditer(text))
    while found:
        run = [found.pop(0)]
        while found and re.fullmatch(r"\s+|-", text[run[-1].end() : found[0].start()]):
            run.append(found.pop(0))
        words, n = [m[0].lower() for m in run], 0
        while n < len(run):
            start, items, end = n, [], n
            while n < len(run):
                point = words[n] == "point" and bool(items)
                at = n + point
                if (
                    at < len(run)
                    and words[at] in MORE
                    and at + 1 < len(run)
                    and (words[at + 1] in UNITS or words[at + 1] in ZERO)
                ):
                    items += [(UNITS.get(words[at + 1], 0), words[at : at + 2], point)] + [
                        (UNITS.get(words[at + 1], 0), [], False)
                    ] * (MORE[words[at]] - 1)
                    n = end = at + 2
                elif at < len(run) and words[at] in ZERO and (items or words[at] == "zero"):
                    items.append((0, words[at : at + 1], point))
                    n = end = at + 1
                elif number := _cardinal(words, at):
                    items.append((number[0], words[at : number[1]], point))
                    n = end = number[1]
                else:
                    break
            if not items:
                n += 1
                continue
            a, b = run[start].start(), run[end - 1].end()
            new = _written(items, "-" in text[a:b], text[:a], text[b:])
            if new is not None:
                out += [text[done:a], new]
                done = b
    text = "".join(out) + text[done:]
    small = "|".join(UNITS)

    def digit(word):
        return str(UNITS.get(word.lower(), word))

    text = re.sub(rf"\b({small})(?= (?:percent|per cent|%))", lambda m: digit(m[1]), text, flags=re.I)
    sum_ = rf"\b({small}|\d[\d.]*)( (?:times|plus|minus|divided by|multiplied by) )({small}|\d+(?:\.\d+)?)\b(?! times\b(?! (?:{small}|\d)))"
    for _ in range(4):  # two plus two plus two
        text = re.sub(sum_, lambda m: digit(m[1]) + m[2] + digit(m[3]), text, flags=re.I)
    return text


_ENDS = "com org net edu gov io ai co uk de fr eu tv dev".split()
_ENDS_TOO = "in me us it app info".split()  # they are words as well: only where the sentence stops
_NOT_A_NAME = set(
    "a an the to go open visit on at from in and or then is are was called named address site website page web browse browser look check see show find search buy "
    "my your our his her their this that i we you he she they it like love use using via with for of please into www red green blue black white sign".split()
)
_HOST = r"[\w-]+(?:\s+dot\s+[\w-]+)*"


def _host(text, m):
    """(start, end, address) for the "dot" at match m, or None."""
    tail = re.match(rf"\s+({_HOST})", text[m.end() :], re.I)
    if not tail:
        return None
    parts = re.split(r"\s+dot\s+", tail[1], flags=re.I)
    end, rest = m.end() + tail.end(), text[m.end() + tail.end() :]
    if parts[-1].lower() not in _ENDS and not (
        parts[-1].lower() in _ENDS_TOO and re.match(r"\s*(?:[.,!?;]|$|and\b|please\b)", rest)
    ):
        return None
    before = re.search(r"(?:[\w-]+\s+){1,4}$", text[: m.start()])
    if not before:
        return None
    names = before[0].split()
    if names[-1].lower() == "www":
        first = 1
    else:
        first = next((k for k, name in enumerate(reversed(names)) if name.lower() in _NOT_A_NAME), None)
        if first == 0:
            return None
        first = min(first or 1, 3)  # nothing marks where the name begins: only its last word
    names = names[-first:]
    start = m.start() - len(re.search(r"\s+".join(map(re.escape, names)) + r"\s+$", text[: m.start()])[0])
    return start, end, "".join(names).lower() + "." + ".".join(parts).lower()


def addresses(text):
    """ "todo MVC dot com" is todomvc.com, "anna at example dot org" is anna@example.org."""
    at = 0
    while m := re.compile(r"\bdot\b", re.I).search(text, at):
        found = _host(text, m)
        if not found:
            at = m.end()
            continue
        start, end, host = found
        person = re.search(
            r"([\w-]+(?:\s+(?:dot|underscore|dash|hyphen)\s+[\w-]+)*)\s+at(?:\s+sign)?\s+$", text[:start], re.I
        )
        if person and (
            re.search(r"\bdot\b|\bunderscore\b|\bdash\b|\d", person[1], re.I)
            or re.search(r"\be?-?mail\b|\baddress\b|\blog ?in\b|\buser ?name\b", text[:start], re.I)
            or re.fullmatch(r"\W*(?:(?:no|nope|yes|it's|it is|that's)\W+)*", text[: person.start()], re.I)
            and not re.search(r"\w", text[end:])
        ):
            name = person[1]
            for word, sign in (("dot", "."), ("underscore", "_"), ("dash|hyphen", "-")):
                name = re.sub(rf"\s+(?:{word})\s+", sign, name, flags=re.I)
            start, host = person.start(), f"{name.lower()}@{host}"
        text, at = text[:start] + host + text[end:], start + len(host)
    return text
