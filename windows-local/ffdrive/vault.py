"""Logins that Windows keeps sealed for this user, and the way of one into the page it was saved for.

A secret goes from the file into the one right field and nowhere else: no keyboard, no clipboard, no model, no log. What
comes back is how it went, never what was filled in. Used by the task process for filling and by the desk for saving.
"""

import csv
import ctypes as c
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import time
from base64 import b32decode
from contextlib import contextmanager
from ctypes import wintypes as w
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from . import steps, uia, winutil as wu
from .a11y import VARIANT, _vt

PATH = Path(
    os.environ.get("FFBENCH_LOGINS") or Path(os.environ.get("LOCALAPPDATA", ".")) / "FreefallLocal" / "logins.bin"
)  # never in the app folder: that is public
TICK, SLOW, PATIENCE = (
    0.3,
    1.5,
    10,
)  # seconds: between two looks at a page, until a page has reacted, until a sign-in is over


# ---- the file

crypt32, kernel32 = c.WinDLL("crypt32", use_last_error=True), c.WinDLL("kernel32", use_last_error=True)
urlmon, aut = c.WinDLL("urlmon"), c.WinDLL("oleaut32")


class Blob(c.Structure):
    _fields_ = [("size", w.DWORD), ("data", c.POINTER(c.c_ubyte))]

    @classmethod
    def of(cls, data):
        return cls(len(data), c.cast(c.create_string_buffer(data, len(data)), c.POINTER(c.c_ubyte)))


for _name in ("CryptProtectData", "CryptUnprotectData"):
    getattr(crypt32, _name).argtypes = [
        c.POINTER(Blob),
        c.c_void_p,
        c.POINTER(Blob),
        c.c_void_p,
        c.c_void_p,
        w.DWORD,
        c.POINTER(Blob),
    ]
kernel32.LocalFree.argtypes = [c.c_void_p]
kernel32.OpenProcess.restype = kernel32.CreateFileW.restype = w.HANDLE
kernel32.CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, c.c_void_p, w.DWORD, w.DWORD, w.HANDLE]
kernel32.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, c.POINTER(w.DWORD)]
kernel32.CloseHandle.argtypes = [w.HANDLE]
urlmon.CreateUri.argtypes = [w.LPCWSTR, w.DWORD, c.c_size_t, c.c_void_p]
aut.SysAllocString.restype, aut.SysAllocString.argtypes = c.c_void_p, [w.LPCWSTR]
aut.SysFreeString.argtypes = [c.c_void_p]


def dpapi(function, data, key):
    out, extra = Blob(), Blob.of(key)
    if not function(
        c.byref(Blob.of(data)), None, c.byref(extra) if key else None, None, None, 1, c.byref(out)
    ):  # 1: never a window
        raise OSError(c.get_last_error(), "Windows did not open it")
    try:
        return c.string_at(out.data, out.size)
    finally:
        c.memset(out.data, 0, out.size)
        kernel32.LocalFree(out.data)


@dataclass
class Login:
    place: str  # "https://example.com" or the full path of a program
    name: str = ""  # what the person calls it, when there are several for one place
    user: str = field(default="", repr=False)
    password: str = field(default="", repr=False)
    totp: str = field(default="", repr=False)  # the secret of an authenticator, base32
    old: str = field(default="", repr=False)  # the password before a change that nobody has confirmed yet
    also: list = field(
        default_factory=list
    )  # further origins of the same service, each added by the person on that page
    changed: float = 0
    id: str = field(default_factory=lambda: secrets.token_hex(4))


MARK, OPEN = b"FFV1", bytes(16)  # OPEN: no passphrase


def stretch(words, salt):
    return hashlib.scrypt(
        " ".join(words.casefold().split()).encode(), salt=salt, n=2**17, r=8, p=1, maxmem=2**28, dklen=32
    )


def locked(path):
    """The salt when a passphrase is needed, else b""."""
    head = path.read_bytes()[:20] if path.exists() else MARK + OPEN
    if head[:4] != MARK or len(head) < 20:
        raise ValueError("not a login file")
    return b"" if head[4:] == OPEN else head[4:]


def load(path, key=b""):
    """OSError: the wrong passphrase, or a damaged file."""
    if not path.exists():
        return []
    locked(path)
    return [Login(**one) for one in json.loads(dpapi(crypt32.CryptUnprotectData, path.read_bytes()[20:], key))]


def save(path, logins, key=b"", salt=OPEN):
    """The old file stays whole until the new one is on the disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_suffix(".new")
    with open(fresh, "wb") as file:
        file.write(
            MARK + salt + dpapi(crypt32.CryptProtectData, json.dumps([asdict(one) for one in logins]).encode(), key)
        )
        file.flush()
        os.fsync(file.fileno())
    for tries in range(20, -1, -1):
        try:
            return os.replace(fresh, path)
        except PermissionError:  # the virus scanner looks at it for a moment
            if not tries:
                raise
            time.sleep(0.05)


def find(logins, place):
    return [one for one in logins if place and place in (one.place, *one.also)]


SETS = (
    "abcdefghijkmnpqrstuvwxyz",
    "ABCDEFGHJKLMNPQRSTUVWXYZ",
    "23456789",
    "-_.!",
)  # nothing that looks like something else


def make(length=20, sets=SETS):
    while True:
        text = "".join(secrets.choice("".join(sets)) for _ in range(length))
        if all(set(text) & set(one) for one in sets):
            return text


def export(logins):
    """As Chromium writes it, so that Edge and Chrome can read it back."""
    out = io.StringIO()
    rows = csv.writer(out, lineterminator="\r\n")
    rows.writerow(("name", "url", "username", "password", "note"))
    rows.writerows((one.place.split("//")[-1], one.place, one.user, one.password, "") for one in logins)
    return out.getvalue()


def code(secret, at, digits=6, period=30, kind="sha1"):
    """The code that an authenticator app would show now (RFC 6238)."""
    plain = re.sub(r"[\s=-]", "", secret).upper()
    mac = hmac.new(b32decode(plain + "=" * (-len(plain) % 8)), int(at // period).to_bytes(8, "big"), kind).digest()
    start = mac[-1] & 15
    return str((int.from_bytes(mac[start : start + 4], "big") & 0x7FFFFFFF) % 10**digits).zfill(digits)


# ---- where something belongs


def origin(address):
    """ "https://host[:port]" of an address as the page's own document names it, or "" when a secret may not go there.

    Encrypted pages, and pages of this PC itself. Exactly one spelling, so that comparing is comparing strings."""
    try:
        url = urlsplit(address or "")
        host, port = url.hostname or "", url.port
    except ValueError:
        return ""
    local = host in ("localhost", "127.0.0.1", "::1") or host.endswith(".localhost")
    if url.scheme != "https" and not (url.scheme == "http" and local):
        return ""
    if url.username is not None or not re.fullmatch(r"[a-z0-9]([a-z0-9.-]*[a-z0-9])?|::1", host):
        return ""  # the document names hosts in plain letters (xn--…). Anything else did not come from it
    host = f"[{host}]" if ":" in host else host
    usual = 443 if url.scheme == "https" else 80
    return f"{url.scheme}://{host}" + (f":{port}" if port and port != usual else "")


def domain(address):
    """The part of a host name that somebody can register, as Windows knows it, or ""."""
    uri, text = c.c_void_p(), c.c_void_p()
    if not origin(address) or urlmon.CreateUri(address, 1, 0, c.byref(uri)):
        return ""
    try:
        failed = c.WINFUNCTYPE(c.c_long, c.c_void_p, c.c_void_p)(_vt(uri, 10))(uri, c.byref(text))  # IUri::GetDomain
        return c.wstring_at(text.value) if failed == 0 and text.value else ""
    finally:
        aut.SysFreeString(text)
        uia.release(uri)


def program(pid):
    """The full path of a running program."""
    handle = kernel32.OpenProcess(0x1000, False, pid)
    if not handle:
        return ""
    try:
        size, buffer = w.DWORD(32768), c.create_unicode_buffer(32768)
        return buffer.value if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, c.byref(size)) else ""
    finally:
        kernel32.CloseHandle(handle)


def replaceable(path):
    """Whether this account may change the file or add to its folder. Asks for the right to write, changes nothing."""
    for target, right, flags in ((path, 0x40000000, 0), (os.path.dirname(path), 0x2 | 0x4, 0x02000000)):
        handle = kernel32.CreateFileW(target, right, 7, None, 3, flags, None)
        if handle != w.HANDLE(-1).value:
            kernel32.CloseHandle(handle)
            return True
        if c.get_last_error() == 32:  # allowed, only not while it runs
            return True
    return False


# ---- the page in front

BUTTON, COMBO, EDIT, SPIN, DOCUMENT = (
    50000,
    50003,
    50004,
    50016,
    50030,
)  # SPIN: a field that takes only numbers, as many pages have for a code
RECT, PID, KIND, NAME, KEYBOARD, ENABLED, PASSWORD, OFFSCREEN, VALUE, READONLY = (
    30001,
    30002,
    30003,
    30005,
    30008,
    30010,
    30019,
    30022,
    30045,
    30046,
)
BROWSERS = {"msedge.exe", "chrome.exe", "firefox.exe", "brave.exe"}
ANYTHING = {
    "applicationframehost.exe",
    "explorer.exe",
    "java.exe",
    "javaw.exe",
    "python.exe",
    "pythonw.exe",
    "rundll32.exe",
    "mshta.exe",
}  # one file, many apps
# What fields and buttons are called: English, German, French, Spanish.
USER = re.compile(
    r"e-?mail|user ?name|user id|phone|account name|login|benutzer|nutzername|anmeldename|telefon|handynummer|identifiant|utilisateur|téléphone|courriel|"
    r"correo|usuario|teléfono",
    re.I,
)
OLD = re.compile(r"\b(?:current|old|existing|aktuell\w*|alte[ns]?|bisherig\w*|actuel|ancien|actual|antigua)\b", re.I)
CODE = re.compile(
    r"\bcode\b|\bpin\b|\botp\b|one-?time|\d-digit|authenticator|einmal|bestätigungscode|sicherheitscode|código", re.I
)
OTHER = re.compile(
    r"card|cv[cv]\b|post(?:al|code)|zip|country|area code|promo|coupon|discount|voucher|gift|referral|invit|karte|postleit|gutschein|carte|tarjeta|cup[oó]n",
    re.I,
)
SEARCH = re.compile(r"search|\bsuch|recherch|busca", re.I)
SEND = r"sign in|log ?in|continue|next|anmelden|einloggen|weiter|se connecter|connexion|continuer|suivant|iniciar sesión|entrar|acceder|continuar|siguiente"
CHECK = SEND + r"|verify|confirm|submit|bestätigen|überprüfen|vérifier|valider|verificar|confirmar"
CREATE = (
    SEND
    + r"|submit|sign up|register|join|create (?:my )?account|create password|(?:save|change|update|set|reset)(?: changes| password)?|registrieren|konto erstellen|"
    r"passwort (?:ändern|speichern)|speichern|s'inscrire|créer (?:un|mon) compte|enregistrer|registrarse|crear cuenta|guardar"
)


def called(name, words):
    """Whether a button is called exactly one of these: “Sign in”, but not “Sign in with …”."""
    return bool(re.fullmatch(words, " ".join(re.sub(r"[^\w' ]+", " ", name.replace("’", "'")).split()), re.I))


class Page:
    """One window as a sign-in sees it. `opened` makes one and releases everything that was found in it."""

    def __init__(self, win, engine=None, root=None):
        self.win, self.engine, self.root, self.held = win, engine, root, []
        self.browser = win.exe in BROWSERS

    def hold(self, el):
        if el:
            self.held.append(el)
        return el

    def search(self, *kinds):
        """Everything of these kinds, in the order of the page."""
        query = found = None
        try:
            for kind in kinds:
                one = uia.interface(self.engine, 23, (uia.I, VARIANT), KIND, VARIANT(vt=3, val=kind))
                if query:
                    either = uia.interface(self.engine, 28, (uia.P, uia.P), query, one)  # CreateOrCondition
                    uia.release(query)
                    uia.release(one)
                    one = either
                query = one
            found, count = uia.interface(self.root, 6, (uia.I, uia.P), 7, query), uia.I()
            uia.call(found, 3, (uia.P,), c.byref(count))
            return [self.hold(uia.interface(found, 4, (uia.I,), n)) for n in range(min(count.value, 3000))]
        finally:
            uia.release(found)
            uia.release(query)

    def above(self, el):
        walker = uia.interface(self.engine, 16)
        try:
            return self.hold(uia.interface(walker, 3, (uia.P,), el))
        finally:
            uia.release(walker)

    def prop(self, el, number):
        return uia.prop(el, number)

    def id(self, el):
        return uia.runtime_id(el)

    # ---- what is there
    def usable(self, el):
        rect = self.prop(el, RECT)
        return self.prop(el, ENABLED) is True and self.prop(el, OFFSCREEN) is False and bool(rect) and min(rect[2:]) > 0

    def name(self, el):
        return " ".join((self.prop(el, NAME) or "").split())

    def secret(self, el):
        return self.prop(el, PASSWORD) is not False

    def documents(self, el):
        """(which, address) of every document that this lies in, innermost first. One of a frame counts like that of the page."""
        chain = []
        for _ in range(300):
            if not el:
                return chain
            if self.prop(el, KIND) == DOCUMENT:
                chain.append((self.id(el), self.prop(el, VALUE) or ""))
            el = self.above(el)
        raise OSError("too deep")

    def places(self, el):
        """Every place that this lies in. "" stands for one where no secret may go."""
        around = self.documents(el)
        if self.browser:
            return {origin(address) for _, address in around}
        return {"" if around or self.prop(el, PID) != self.win.pid else program(self.win.pid)}

    def fields(self):
        return [
            el
            for el in self.search(EDIT, COMBO, SPIN)
            if self.usable(el) and self.prop(el, READONLY) is not True and (not self.browser or self.documents(el))
        ]

    def boxes(self, rows):
        """A row of small fields of one size, side by side: a box for each digit of a code. From four to eight, for a date has three."""
        line = []
        for el in [*rows, None]:
            x, y, w, h = el and self.prop(el, RECT) or (0, 0, 0, 0)
            if line:
                a, b, c_, d = self.prop(line[-1], RECT) or (0, 0, 0, 0)
                if (
                    not el
                    or max(abs(y - b), abs(w - c_), abs(h - d)) > 2
                    or not 0 <= x - a - c_ <= 3 * w
                    or self.documents(el)[:1] != self.documents(line[-1])[:1]
                ):
                    if 4 <= len(line) <= 8:
                        break
                    line = []
            if el and w <= 1.6 * h and not OTHER.search(self.name(el)):
                line.append(el)
        return line if 4 <= len(line) <= 8 else []

    def coded(self):
        """(the fields for a code, how many digits they take). 0: one field, and nothing tells how many."""
        rows = self.fields()
        line = self.boxes(rows)
        return line or [el for el in rows if CODE.search(self.name(el)) and not OTHER.search(self.name(el))], len(line)

    def wanted(self, what):
        """The fields for it. `fill` wants an exact number of them."""
        if what == "code":
            return self.coded()[0]
        rows = self.fields()
        line = self.boxes(rows)
        rows = [el for el in rows if el not in line]
        hidden = [el for el in rows if self.secret(el)]
        if what == "user" and hidden:
            home = self.documents(hidden[0])[:1]
            before = [
                el
                for el in rows[: rows.index(hidden[0])]
                if self.documents(el)[:1] == home and not SEARCH.search(self.name(el))
            ]
            return before[-1:]
        if what == "user":
            return [el for el in rows if USER.search(self.name(el)) and not SEARCH.search(self.name(el))]
        now = [el for el in hidden if OLD.search(self.name(el))] or (hidden[:1] if len(hidden) == 3 else [])
        if what == "old":
            return now or hidden
        return [el for el in hidden if el not in now] if what == "new" else hidden

    def page(self):
        """The biggest document that can be seen."""

        def size(el):
            return self.prop(el, RECT)[2] * self.prop(el, RECT)[3]

        return max(
            (el for el in self.search(DOCUMENT) if self.usable(el) and self.prop(el, VALUE)), key=size, default=None
        )

    def bars(self):
        """Fields of the browser itself. The address bar is one of them."""
        return (
            [el for el in self.search(EDIT) if self.prop(el, OFFSCREEN) is False and not self.documents(el)]
            if self.browser
            else []
        )

    def where(self):
        """(where this window belongs, "") or ("", what to tell the person)."""
        path = program(self.win.pid)
        if not path or self.win.exe in ANYTHING:
            return "", "I can't tell which app this is, so I don't give it passwords."
        if replaceable(path):
            return "", "Other programs could change this app, so I don't give it passwords. " + (
                "Try it in Edge." if self.browser else "Try its website."
            )
        if not self.browser:
            return path, ""
        el = next(filter(self.secret, self.fields()), None) or self.page()
        around = [address for _, address in self.documents(el)] if el else []
        if not around:
            return "", "I can't see a website here. Open the sign-in page first."
        if not (top := origin(around[-1])):
            return "", (
                "This page isn't encrypted. I won't fill in a password here."
                if around[-1].lower().startswith("http:")
                else "I can't tell which website this is. I won't fill in a password here."
            )
        if {origin(address) for address in around} != {top}:
            return "", "The sign-in box comes from another website. I won't fill it in."
        bars = [host(self.prop(el, VALUE)) for el in self.bars()]
        if bars and host(top) not in bars:
            return "", "The address at the top is not the one of this page. I won't fill in anything here."
        return top, ""

    # ---- what is done
    def focus(self, el):
        uia.call(el, 3)

    def put(self, el, text):
        put(el, text)

    def press(self, el):
        press(el)

    def check(self, targets, size):
        """How much the fields hold now. A browser shows a password as one dot for each character, other fields show nothing."""
        end = time.monotonic() + SLOW
        while True:
            held = [len(self.prop(el, VALUE) or "") for el in targets]
            if all(n >= size for n in held) or time.monotonic() > end:
                break
            time.sleep(min(TICK, 0.05))
        if any(0 < n < size for n in held):
            return dict(status="failed", summary="The page did not take all of it.", seen="length")
        return dict(status="done", summary="Filled in.")

    def anchor(self):
        """The field that shows which form is meant."""
        rows = self.fields()
        return next(
            (found[-1] for found in (self.wanted("password"), self.wanted("code"), self.wanted("user")) if found),
            rows[0] if len(rows) == 1 else None,
        )

    def buttons(self, field, fits):
        """(name, element, whether it comes after the field) of the buttons in the same document."""
        home, mine, after, found = self.documents(field)[:1], self.id(field), False, []
        for el in self.search(EDIT, COMBO, BUTTON):
            if self.prop(el, KIND) != BUTTON:
                after = after or self.id(el) == mine
            elif (name := self.name(el)) and fits(name) and self.usable(el) and self.documents(el)[:1] == home:
                found.append((name, el, after))
                if len(found) > 20:
                    break
        return found


@contextmanager
def opened(win):
    with uia.session(win.hwnd) as (root, _, engine):
        page = Page(win, engine, root)
        if page.prop(root, PID) != win.pid:
            raise OSError("Accessibility identity changed")
        try:
            yield page
        finally:
            for el in page.held:
                uia.release(el)


def host(address):
    """The host of what an address bar shows. It leaves out “https://” and “www.”."""
    try:
        name = urlsplit(address if "://" in (address or "") else "https://" + (address or "")).hostname or ""
        return name.encode("idna").decode().removeprefix("www.")
    except ValueError:
        return ""


def put(el, text):
    """Set the value of this very element, whatever has the keyboard. The copy that is handed over is wiped."""
    pattern = uia.interface(el, 16, (uia.I,), 10002)
    if not pattern:
        raise OSError("no value pattern")
    copy = aut.SysAllocString(text)
    try:
        uia.call(pattern, 3, (uia.P,), copy)
    finally:
        c.memset(copy, 0, len(text.encode("utf-16-le")))
        aut.SysFreeString(copy)
        uia.release(pattern)


def press(el):
    pattern = uia.interface(el, 16, (uia.I,), 10000)
    if not pattern:
        raise OSError("no invoke pattern")
    try:
        uia.call(pattern, 3)
    finally:
        uia.release(pattern)


def look(win):
    """For the conversation: where the window in front belongs, what it asks for, how its buttons are called. No value is told."""
    end, before, since = time.monotonic() + SLOW, None, 0
    with opened(win) as page:
        while True:
            hidden, user, (codes, digits) = page.wanted("password"), page.wanted("user"), page.coded()
            now, when = (len(hidden), len(user), len(codes)), time.monotonic()
            if now != before:
                before, since = now, when
            elif any(now) and when - since >= (0 if hidden else 2 * TICK):
                break  # a browser lists its controls only after it was asked once, and the password may come after the user name
            if when > end or not page.browser:
                break
            time.sleep(min(TICK, 0.15))
        place, why = page.where()
        field = page.anchor() if place else None
        after = (
            [name for name, _, later in page.buttons(field, lambda name: called(name, CREATE)) if later]
            if field
            else []
        )
        return dict(
            place=place,
            why=why,
            passwords=len(hidden),
            user=len(user) == 1,
            code=len(codes) == (digits or 1),
            digits=digits,
            filled=len(hidden) == 1 and bool(page.prop(hidden[0], VALUE)),
            buttons=after,
        )


def typed(win):
    """What the person has already written as the user name of a new account."""
    with opened(win) as page:
        found = page.wanted("user")
        return (page.prop(found[0], VALUE) or "").strip() if len(found) == 1 else ""


# ---- filling in and sending

FIELDS = {"user": 1, "password": 1, "old": 1, "new": 2, "code": 1}


def blocked(why, **more):
    return dict(status="blocked", summary=why, **more)


def right(page, el, login):
    """The field lies in the place that the login was saved for, and in no other."""
    return page.usable(el) and bool(places := page.places(el)) and places <= {login.place, *login.also} - {""}


def fill(page, login, what, guard, text="", stopped=lambda: False):
    """Put one value into the right field of the page in front. Anything unclear: nothing happens."""
    secret = text if what == "code" else getattr(login, "password" if what == "new" else what)
    if not secret:
        return blocked("There is nothing saved for that.")
    targets, digits = page.coded() if what == "code" else (page.wanted(what), 0)
    if not targets:
        return blocked("I don't see the field for it here. I didn't fill in anything.", seen="none")
    if len(targets) != (digits or FIELDS[what]):
        return blocked("I can't tell which field is the right one. I didn't fill in anything.")
    if digits and len(secret) != digits:
        return blocked(
            f"There are {digits} boxes for the code, and it has {len(secret)} digits. I didn't fill in anything.",
            seen="size",
        )
    if not guard() or not all(right(page, el, login) for el in targets):
        return blocked("This is not the page the login was saved for.")
    for n, el in enumerate(targets):
        if (
            not guard() or not right(page, el, login) or what not in ("user", "code") and not page.secret(el)
        ):  # once more, right before it counts
            return blocked("The page changed, so I stopped.")
        page.put(el, secret[n] if digits else secret)
    if what == "code":  # many pages send a code by themselves as soon as it is complete
        end = time.monotonic() + min(SLOW, 1)
        while time.monotonic() < end:
            if not page.wanted("code"):
                return watch(page, login, "code", stopped)
            time.sleep(min(TICK, 0.1))
    return page.check(targets, 1 if digits else len(secret))


def submit(page, login, guard, stopped, text="", had=""):
    """Press the one button that sends the form, or the one that the person named, and look what comes of it. `had`: what was filled in, if it was a code."""
    field = page.anchor()
    if not field and had:
        return watch(page, login, had, stopped)
    if not field:
        return blocked("I can't tell which button belongs to it.")
    codes = page.wanted("code")
    had = (
        "password" if page.secret(field) and page.id(field) not in map(page.id, codes) else "code" if codes else "user"
    )
    if had == "password" and not page.prop(field, VALUE):
        return blocked("The password field is still empty, so I didn't send it.")
    found = page.buttons(field, lambda name: name == text if text else called(name, CHECK if had == "code" else SEND))
    if had == "code" and not found and not text and (outcome := watch(page, login, had, stopped))["seen"] != "still":
        return outcome  # it was sent without a button
    after = [one for one in found if one[2]]
    hits = (after or found)[:1] if text else after if len(after) == 1 else found
    if len(hits) != 1:
        names = [
            name for name, _, later in found or page.buttons(field, lambda name: len(name) <= 40) if found or later
        ]
        return blocked(
            "I filled it in. Which button should I press?", seen="button", names=list(dict.fromkeys(names))[:4]
        )
    if not guard() or not right(page, field, login) or not page.usable(hits[0][1]):
        return blocked("The page changed, so I stopped.")
    page.press(hits[0][1])
    return watch(page, login, had, stopped)


def watch(page, login, had, stopped):
    """What the page shows afterwards. While it loads it shows nothing at all, so one look is never enough."""
    saved, end, last, times = {login.place, *login.also}, time.monotonic() + PATIENCE, None, 0
    while time.monotonic() < end and not stopped():
        time.sleep(TICK)
        try:
            top = page.page() if page.browser else None
            now = origin(page.documents(top)[-1][1]) if top else "" if page.browser else program(page.win.pid)
            hidden, (codes, digits) = bool(page.wanted("password")), page.coded()
        except OSError:
            continue  # it is changing right now
        if not now:
            seen = None
        elif now not in saved and domain(now) not in {domain(place) for place in saved} - {""}:
            seen = "elsewhere"
        elif codes and not hidden and had != "code":
            seen = "code"
        elif hidden and had != "password":
            seen = "password" if now in saved else "elsewhere"
        elif had == "user" or hidden or codes:
            seen = None
        else:
            seen = "in"
        last, times = seen, times + 1 if seen == last else 1
        if seen and times >= 3:
            return dict(
                status="done",
                summary="Sent.",
                seen=seen,
                **(dict(at=now) if seen == "elsewhere" else dict(digits=digits) if seen == "code" else {}),
            )
    return dict(status="done", summary="Sent.", seen="still")


# ---- what the user reads out: a password, a code, letters and digits. It goes from the ear into the field, and nowhere else.

NAMES = {
    "card": re.compile(
        r"card ?(?:number|no\b|nr)|kartennummer|numéro de (?:la )?carte|número de (?:la )?tarjeta", re.I
    ),
    "cvv": re.compile(
        r"\bcv[vc]2?\b|security code|card code|sicherheitscode|prüf(?:nummer|ziffer)|código de seguridad", re.I
    ),
    "expiry": re.compile(r"expir|valid (?:thru|until)|mm ?/ ?yy|gültig bis|ablauf|caducidad|vencimiento", re.I),
    "phone": re.compile(r"phone|mobile|handy|telefon|téléphone|teléfono|móvil", re.I),
}
CAREFUL = (
    (re.compile(r"isn't encrypted"), "This page isn't encrypted, so others in the network could read it"),
    (re.compile(r"comes from another website"), "The field comes from another website than the page"),
    (re.compile(r"address at the top"), "The address at the top is not the one of this page"),
    (re.compile(r"Other programs could change"), "Other programs could change this app"),
)


def spot(page, what, label, text):
    """(the fields that these characters are for, how many boxes take one each). ([], 0) when that cannot be told."""
    rows = page.fields()
    hidden, cursor = [el for el in rows if page.secret(el)], [el for el in rows if page.prop(el, KEYBOARD) is True]

    def words(name):
        return set(re.findall(r"[^\W_]+", name.casefold()))

    def best(found):  # the one with the cursor, else the first that is still empty
        return (
            [
                next((el for el in found if page.prop(el, KEYBOARD) is True), None)
                or next((el for el in found if not page.prop(el, VALUE)), found[0])
            ]
            if found
            else []
        )

    if what in ("code", "pin") or not what and text.isdigit() and not (cursor and not page.boxes(rows)):
        codes, size = page.coded()
        if codes:
            return (codes, size) if size else (best(codes), 0)
        if what and hidden:
            return best(hidden), 0
    if what == "password" and hidden:
        new = page.wanted("new") if len(hidden) > 1 else []  # a new one has to be written twice
        return (new if len(new) == 2 and not any(page.prop(el, VALUE) for el in new) else best(hidden)), 0
    if what in NAMES and (found := [el for el in rows if NAMES[what].search(page.name(el))]):
        return best(found), 0
    if what == "user" and (found := page.wanted("user")):
        return best(found), 0
    if label and (found := [el for el in rows if words(label) and words(label) <= words(page.name(el))]):
        return best(found), 0
    if cursor:
        return cursor[:1], 0
    return (hidden if len(hidden) == 1 else rows if len(rows) == 1 else []), 0


def say_in(win, what, label, text, same, keys, sure=False):
    """Write what was read out into the field that it is for. `same()`: the window is still in front. `keys(page, field, text)`: write it as
    on a keyboard, for a field that takes nothing else. `sure`: the user has heard what speaks against it, and wants it all the same."""
    with opened(win) as page:
        fields, boxes = spot(page, what, label, text)
        if not fields:
            return blocked("I see no field for that here.", seen="none")
        sealed = any(page.secret(el) for el in fields)
        if page.browser and not sure and (sealed or what in ("password", "pin", "code", "card", "cvv")):
            why = page.where()[1]
            if warning := next((told for pattern, told in CAREFUL if pattern.search(why)), ""):
                return blocked(warning, seen="careful")
        if boxes and len(text) != boxes:
            return blocked(
                f"There are {boxes} boxes, and that were {len(text)} characters.",
                seen="more" if len(text) < boxes else "many",
                want=boxes,
                have=len(text),
            )
        name = page.name(fields[0])[:60]
        for way in (page.put, lambda el, part: keys(page, el, part)):
            try:
                for n, el in enumerate(fields):
                    if not same() or not page.usable(el):
                        return blocked("The page changed, so I stopped.", seen="moved")
                    way(el, text[n] if boxes else text)
                if boxes and not page.wanted("code"):
                    break  # the page has taken the code, and went on by itself
                if page.check(fields, 1 if boxes else len(text))["status"] == "done":
                    break
            except OSError:
                continue
        else:
            return dict(status="failed", summary="The field did not take it.", seen="length")
        return dict(
            status="done",
            summary="Filled in.",
            seen="sealed" if sealed else "field",
            size=len(text),
            name=name,
            boxes=boxes,
        )


def say_it(win, what, label, text, same, keys, write, sure=False):
    """`say_in`. When it finds no field: a page that is just building itself anew may not hand out its fields for a moment, and the cursor may stand in the right one all the same."""
    hides = what in ("password", "pin", "cvv")
    for turn in range(3):
        came = say_in(win, what, label, text, same, keys, sure)
        if came.get("seen") != "none" or not same():
            return came
        try:
            kind = uia.focus_name(win)[0]
            if hides and kind != "secret" and turn and uia.into_sealed(win):
                time.sleep(0.12)
                kind = uia.focus_name(win)[0]
        except (OSError, ValueError):
            kind = ""
        if kind == "secret" or kind == "field" and not hides and what:
            if win.exe in BROWSERS and not sure:
                with opened(win) as page:
                    why = page.where()[1]
                if warning := next((told for pattern, told in CAREFUL if pattern.search(why)), ""):
                    return blocked(warning, seen="careful")
            if not same():
                return blocked("The page changed, so I stopped.", seen="moved")
            write(text)
            return dict(
                status="done",
                summary="Filled in.",
                seen="sealed" if kind == "secret" else "field",
                size=len(text),
                name="",
                boxes=0,
            )
        time.sleep(0.3)
    return came


def code_in(text, last=False):
    """The code in the text of a message, or "". Only digits close to the word. `last`: the newest one of a chat, which stands at its end."""
    found = [
        re.sub(r"\D", "", m[1] or m[2])
        for m in re.finditer(
            r"\b(?:code|pin|password|otp|passcode)\b[^.!?\d]{0,60}(\d{3,4}[ -]?\d{3,4}|\d{4,8})\b|\b(\d{3,4}[ -]?\d{3,4}|\d{4,8})\b[^.!?\d]{0,50}\b(?:code|otp|pin|passcode|password)\b",
            text,
            re.I,
        )
    ]
    return (found[-1] if last else found[0]) if found else ""


class Hands(steps.Hands):
    def keys(self, page, el, text):
        """The cursor goes into the field, what is in it is marked, and the characters are written as on a keyboard."""
        from .router import VK_CONTROL

        page.focus(el)
        end = time.monotonic() + 1
        while page.prop(el, KEYBOARD) is not True and time.monotonic() < end:
            time.sleep(0.03)
        if page.prop(el, KEYBOARD) is not True:
            raise OSError("the field does not take the cursor")
        self.expected = page.win.hwnd
        self._chord(VK_CONTROL, ord("A"))
        self.write(text)

    def do_secret(self, arg, what="", place="", text="", sure=False, blind=False):
        """Something that the user has read out. `blind`: write it where the cursor is, whatever that place is."""
        win = self.front()
        if not win or not self.same(win):
            self._check()
            return blocked("I can't write in this window.", seen="closed")
        if blind:
            self.expected = win.hwnd
            self.write(text)
            return dict(status="done", summary="Written.", seen="blind", size=len(text), name="", boxes=0)
        try:
            self.expected = win.hwnd
            return say_it(win, what, place, text, lambda: self.same(win), self.keys, self.write, sure)
        except (OSError, ValueError):
            return blocked("I could not read this window.", seen="none")

    def front(self):
        """The window that the person sees. A sign-in page is what is wanted here, so its title is no reason to refuse."""
        win = wu.foreground()
        if self.focus_hwnd and (not win or win.pid == self.ui_pid):
            wu.focus(self.focus_hwnd, timeout=1.0)
            win = wu.foreground()
        return win if win and win.pid != self.ui_pid else None

    def same(self, win):
        """The same window is still in front, and may be worked in."""
        now = wu.foreground()
        return (
            not self.stopped()
            and wu.input_desktop().lower() == "default"
            and bool(now)
            and (now.hwnd, now.pid) == (win.hwnd, win.pid)
            and not wu.protected_reason(now)
        )

    def do_login(self, arg, id="", what="", key="", text="", place="", had=""):
        """`what`: user, password, old, new, code or submit. `text`: a code that was read out, or the name of a button. `had`: "code" when that was filled in before.
        Without `id` nothing is saved for this place, and only a code or a button is wanted."""
        if what not in (*FIELDS, "submit") or not id and what not in ("code", "submit"):
            return self.fail("I don't know how to do that.")
        try:
            login = (
                Login(place) if not id else next((one for one in load(PATH, bytes.fromhex(key)) if one.id == id), None)
            )
        except (OSError, ValueError, TypeError):
            return self.fail("I could not open your logins.")
        if not login:
            return blocked("There is nothing saved for that.")
        win = self.front()
        if not win or not self.same(win):
            self._check()
            return blocked("I must not fill in anything in this window.")
        try:
            with opened(win) as page:
                here, why = page.where()
                if not here:
                    return blocked(why)
                if any(page.prop(el, KEYBOARD) is True for el in page.bars()):
                    page.focus(page.page())  # what is being typed at the top may be another address
                    time.sleep(0.1)
                    if any(page.prop(el, KEYBOARD) is True for el in page.bars()):
                        return blocked("The cursor is in the address bar. Say “press escape”, then try again.")
                if what == "submit":
                    return submit(page, login, lambda: self.same(win), self.stopped, text, had)
                if what == "code" and not text and login.totp:
                    while 30 - time.time() % 30 < 5:  # one that is about to end is no use
                        self._check()
                        time.sleep(0.1)
                    text = code(login.totp, time.time())
                return fill(page, login, what, lambda: self.same(win), text, self.stopped)
        except (OSError, ValueError):
            return self.fail("I could not read the page, so I stopped.")
