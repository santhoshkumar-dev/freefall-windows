"""The Freefall plan, as this PC sees it: an account with credits instead of keys of one's own. No windows here: ffdesk/account.py shows it.

The office keeps the accounts and takes the payments, with Razorpay. The gateway (server/gate/gate.py) passes on what is asked and said, and takes that from the credits.
Their two addresses stand in freefall.env or .env.local beside the program, and are no part of the source. No key of Razorpay is ever on this PC.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import secrets
import winreg
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener

from .cloud import CloudError, NoRedirect, at_home, credential

ROOT = Path(__file__).resolve().parents[1]
FILES = ROOT / "freefall.env", ROOT / ".env.local"
NAME = "freefall"  # what the plan is called among the providers and among the ears
WAIT = 12  # seconds for an answer
CREDIT, DOLLAR = 0.10, 90  # rupees: what one credit stands for, and what a dollar costs
SECOND = (
    0.49 / 60 / CREDIT
)  # credits for a second of speech. These three and the prices are the same in server/gate/gate.py
PRICES = {
    "accounts/fireworks/models/deepseek-v4p1-flash-1214": (0.15, 0.003, 0.60)
}  # dollars for a million tokens: read, read again from its store, written
CLOSED = "The Freefall plan is not open yet."
AWAY = "I can't reach the server with your account right now. Please try again in a moment."


class Refused(Exception):
    """What the office did not do, in words for the user. `code` is its own word for that: "away" when it did not answer, "not_connected" when it does not know the key."""

    def __init__(self, text, code="away"):
        super().__init__(text)
        self.code = code


# ---- where it is


def setting(name):
    """A line NAME=value or NAME: value of the two files beside the program. The environment goes before them."""
    if (value := os.environ.get(name)) is not None:
        return value.strip()
    for file in FILES:
        try:
            text = file.read_text("utf-8-sig")
        except (OSError, UnicodeError):
            continue
        if found := re.search(
            rf"""(?m)^[ \t]*(?:export[ \t]+)?{re.escape(name)}[ \t]*[=:][ \t]*["']?([^\s"'#][^\s"']*)["']?[ \t]*(?:#.*)?$""",
            text,
        ):
            return found[1]
    return ""


def address(name):
    """An address from there, or "". Without encryption it may only be on this PC or in the same house."""
    text = setting(name).rstrip("/")
    try:
        url = urlsplit(text)
        fine = (
            url.hostname
            and not (url.username or url.query or url.fragment)
            and url.port != 0
            and (url.scheme == "https" or url.scheme == "http" and at_home(url.hostname))
        )
    except ValueError:
        fine = False
    return re.sub(r"(?<=//)localhost(?=[:/]|$)", "127.0.0.1", text) if fine else ""


def office():
    return address("FREEFALL_OFFICE")


def gate():
    return address("FREEFALL_GATE")


def there():
    """Whether the plan can be had with this Freefall."""
    return bool(office() and gate())


# ---- the key of this PC


def key():
    """The key that this PC got when it was connected to an account, or ""."""
    try:
        return (gate() and credential(NAME, gate(), "saved")) or ""
    except CloudError:
        return ""


def keep(new):
    credential(NAME, gate(), "save", new)


def this_pc():
    """(a fingerprint of this PC, its name). The free credits are given once for each PC. Nobody can find out from the fingerprint which PC it is."""
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Cryptography",
            access=winreg.KEY_READ | winreg.KEY_WOW64_64KEY,
        ) as place:
            mark = winreg.QueryValueEx(place, "MachineGuid")[0]
    except OSError:
        mark = platform.node()
    return hashlib.sha256(f"freefall {mark}".encode()).hexdigest(), (platform.node().strip() or "My PC")[:60]


# ---- what it can be asked


def ask(what, body=None, *, using=None, method=""):
    base, mine = office(), key() if using is None else using
    if not base:
        raise Refused(CLOSED, "closed")
    head = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "User-Agent": "Freefall/1.0",
        **({"Authorization": f"Bearer {mine}"} if mine else {}),
    }
    request = Request(
        f"{base}/api/freefall/{what}",
        None if body is None else json.dumps(body).encode(),
        head,
        method=method or ("GET" if body is None else "POST"),
    )
    try:
        with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=WAIT) as reply:
            told = json.loads(reply.read(1 << 20))
    except HTTPError as problem:
        try:
            told = json.loads(problem.read(1 << 16))
            text, code = str(told["error"])[:300], str(told.get("code") or "refused")
        except (OSError, ValueError, KeyError, TypeError):
            raise Refused(AWAY) from None
        finally:
            problem.close()
        raise Refused(text, code) from None
    except (URLError, OSError, ValueError):
        raise Refused(AWAY) from None
    if not isinstance(told, dict):
        raise Refused(AWAY)
    return told


def page(told):
    """The address of a page that is to be opened in the browser."""
    url = str(told.get("url") or "")
    where = urlsplit(url)
    if not (where.scheme == "https" or where.scheme == "http" and at_home(where.hostname)):
        raise Refused(AWAY)
    return url


def link():
    """Asks for a code with which the user connects this PC in the browser. -> (its new key, the code, the page). The key counts only after they have agreed there."""
    new, (mark, name) = "ffk_" + secrets.token_urlsafe(32), this_pc()
    told = ask("link", dict(keyHash=hashlib.sha256(new.encode()).hexdigest(), pcHash=mark, name=name), using="")
    return new, str(told["code"]), page(told)


def account(using=None):
    """Credits, plan, use and offers of the account."""
    return ask("account", using=using)


def redeem(code):
    return ask("redeem", dict(code=code))


def subscribe(plan):
    return page(ask("subscribe", dict(plan=plan)))


def top_up(pack):
    return page(ask("topup", dict(pack=pack)))


def cancel():
    return ask("cancel", {})


def leave():
    """This PC does not belong to the account any more. Its key is forgotten here in any case."""
    try:
        ask("account", method="DELETE")
    except Refused:
        pass
    credential(NAME, gate(), "remove")


# ---- what it costs


def credits(meters, model=""):
    """What this much use is worth, in credits: {"speech": seconds, "input": tokens, "cached": …, "output": …}. A model whose price is not known counts nothing."""
    worth = meters.get("speech", 0) * SECOND
    if prices := PRICES.get(model):
        again = meters.get("cached", 0)
        tokens = meters.get("input", 0) - again, again, meters.get("output", 0)
        worth += sum(count * price for count, price in zip(tokens, prices)) / 1e6 * DOLLAR / CREDIT
    return worth
