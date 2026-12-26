"""Postconditions for a single operation. Evidence is scoped to a fresh observation."""

import re
from .intent import at, destination, locations, select


def pattern(row, request):
    caps = row["caps"]
    if "expand" in caps and re.search(r"\b(?:expand|collapse)\b", request, re.I):
        return "collapse" if re.search(r"\bcollapse\b", request, re.I) else "expand"
    if "toggle" in caps:
        return "toggle"
    if "select" in caps and not row.get("selected"):
        return "select"
    if "invoke" in caps:
        return "invoke"
    if "scroll" in caps and re.search(r"\bscroll (up|down)\b", request, re.I):
        return "scroll_up" if "scroll up" in request.lower() else "scroll_down"
    return "el_press"


def same_control(before, rows):
    matches = [
        e
        for e in rows
        if e.get("runtime")
        and e["runtime"] == before.get("runtime")
        and all(e.get(k) == before.get(k) for k in ("kind", "id", "parent", "path", "title"))
    ]
    return matches[0] if len(matches) == 1 else None


def observed(verb, before, rows):
    after = same_control(before, rows)
    if not after:
        return False
    if verb == "select":
        return after.get("selected") is True
    if verb == "expand":
        return after.get("expanded") == 1
    if verb == "collapse":
        return after.get("expanded") == 0
    if verb == "el_focus":
        return after.get("focused") is True
    if verb == "toggle":
        return after.get("toggle") in (0, 1) and before.get("toggle") != after["toggle"]
    if verb in ("scroll_up", "scroll_down"):
        a, b = before.get("scroll"), after.get("scroll")
        return None not in (a, b) and min(a, b) >= 0 and (b - a) * (1 if verb == "scroll_down" else -1) > 0
    return False


def named_button(request, rows, refs, attempts):
    m = re.fullmatch(
        r"(?:(?:please|can you|could you) )?(?:click|press|invoke) (?:the )?(.+?) button(?: in (?:the )?(.+?))?[.!?]*",
        request.strip(),
        re.I,
    )
    if not m:
        return None
    candidates = [
        r
        for r in rows
        if r.get("role") == "AXButton"
        and r["title"].casefold() == m[1].casefold()
        and (not m[2] or r.get("parent", "").casefold() == m[2].casefold())
    ]
    if len(candidates) != 1 or not candidates[0].get("enabled") or not candidates[0].get("runtime"):
        return 'say "I could not verify a unique enabled button. Which section is it in?"'
    ref = candidates[0]
    if attempts:
        return 'say "I attempted the button once. What result should I check?"'
    return next(
        (f"press #{n}" for n, r in refs.items() if r is ref),
        'say "The requested button is not safely visible. Can you show it?"',
    )


def navigation_line(request, refs, attempts, rows):
    target = destination(request)
    semantic = re.fullmatch(r"(select|expand|collapse|toggle|turn on|turn off) (?:the )?(.+?)[.!?]*", request, re.I)
    if semantic:
        verb, name = semantic[1].lower(), semantic[2]
        candidates = [(n, e) for n, e in refs.items() if e["enabled"] and e["title"].casefold() == name.casefold()]
        if len(candidates) > 1:
            return 'say "Which parent or section contains that control?"'
        if candidates:
            n, row = candidates[0]
            op = pattern(row, request)
            if (
                verb == "select"
                and row.get("selected")
                or verb.startswith("turn ")
                and row.get("toggle") == int(verb == "turn on")
            ):
                return 'done "The requested control state is visible."'
            if (op, row["runtime"]) in attempts:
                return 'done "Check the updated control state."'
            if op == verb or op == "toggle" and verb.startswith("turn "):
                return f"press #{n}"
        return None
    if not target or re.search(
        r"\b(?:send|draft|delete|type|write|summari[sz]e|play|download|copy|move)\b", request, re.I
    ):
        return None
    if at(rows, target):
        return 'done "The requested location is visible."'
    hits = [
        (n, e)
        for n, e in refs.items()
        if e["title"].casefold() == target
        and e["enabled"]
        and e["role"] in ("AXRow", "AXTab", "AXButton", "AXLink", "AXMenuItem", "AXCell")
    ]
    if len(hits) > 1:
        return 'say "Which pane or parent contains the destination?"'
    if not hits:
        containers = [(n, r) for n, r in refs.items() if "items" in r["caps"] and r.get("enabled")]
        if len(containers) == 1 and not any(r["title"].casefold() == target for r in rows):
            n, r = containers[0]
            if ("reveal", r["runtime"]) not in attempts:
                return f"press #{n}"
        return None
    n, row = hits[0]
    verb = pattern(row, request)
    if (verb, row["runtime"]) in attempts:
        return None
    return f"press #{n}"


def scrolled(before, after, point, direction):
    """Require two stable rows to move together inside the pane under the pointer."""
    x, y = point
    groups = [
        e
        for e in before
        if e.get("kind") in (50008, 50023, 50028, 50030, 50033)
        and e.get("runtime")
        and e.get("title")
        and e["rect"][0] <= x < sum(e["rect"][::2])
        and e["rect"][1] <= y < sum(e["rect"][1::2])
    ]
    if not groups:
        return False
    pane = min(groups, key=lambda g: g["rect"][2] * g["rect"][3])
    fresh = same_control(pane, after)
    if not fresh or fresh["rect"] != pane["rect"]:
        return False
    offsets = []
    for row in before:
        if row.get("kind") not in (50007, 50020, 50024, 50029) or not any(
            p[2] == pane["runtime"] for p in row.get("path", ())
        ):
            continue
        current = same_control(row, after)
        if current and current["rect"][0] == row["rect"][0]:
            offsets.append(row["rect"][1] - current["rect"][1])
    return bool(
        len(offsets) >= 2
        and max(offsets) - min(offsets) <= 1
        and min(v * (1 if direction == "down" else -1) for v in offsets) > 1
    )


def goal_check(request, before, after):
    """Return None only when direct evidence does not apply."""
    dest = destination(request)
    if dest:
        if not at(after, dest):
            return False
        if re.search(r"\b(?:and|then)\b", request, re.I) and not re.fullmatch(
            r"(?:open|launch|start) [^,]+? (?:and |and then |then )(?:go to|navigate to|switch to|go into) .+",
            request,
            re.I,
        ):
            return False
        return True
    if re.fullmatch(r"(?:go |navigate )?(?:back|forward)[.!?]*", request, re.I):
        return bool(locations(before) and locations(after) and locations(before) != locations(after))
    m = re.fullmatch(r"(select|expand|collapse|toggle|turn on|turn off) (?:the )?(.+?)[.!?]*", request, re.I)
    if m:
        verb = m[1].lower()
        row = select(after, m[2])
        if not row:
            return False
        if verb.startswith("turn "):
            return row.get("toggle") == int(verb == "turn on")
        original = select(before, m[2])
        return bool(original and observed(verb, original, after))
    return None
