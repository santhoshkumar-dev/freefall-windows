"""The agent that sees the screen and hears the user. One model gets the user's own words together with a picture of the
window in front, and decides what they mean. Nothing in here knows a website, or a kind of request.

It uses the hands and the checks of agent.py: every click and key is looked at once more before it is sent, and sending,
paying and deleting are asked for. What is different:
- no planner and no fixed route comes before it
- the user may speak at any time. It holds still while they do, and what they say changes what it does next. An answer of
  the model that was on its way then is dropped
- what only a picture shows counts as well: a game or a drawing tells Windows nothing about itself
- windows and tabs that come up by themselves are looked at, not run away from
"""

from __future__ import annotations

import io
import re
import threading
import time
from collections import Counter
from types import SimpleNamespace

from .agent import AGAIN, BIN, COMMIT, MESSAGE, NOTE, SEEKS, SEND, TOOLBAR, Agent, looks, proof_of, without_codes
from .cloud_drive import masked, safe_context, tells, theirs
from .intent import strong
from .listed import (
    BROWSERS,
    BUTTON,
    CLOCK,
    DOC,
    FIELDS,
    HINT,
    LINK,
    PRESS,
    SPLIT,
    TAB,
    TEXT,
    TIPS,
    again,
    brief,
    head_of,
    meant,
    named,
    numbers,
    parse,
    private,
    public,
    shortlist,
    sight,
    together,
    told,
    unclocked,
    written,
)
from .steps import plain

TURNS = 600  # questions for one task
LONG = 1800  # seconds until it asks whether to go on
PATIENCE = (
    2.0  # seconds it holds still for a sound from which no words come. The first words show after a second and a half
)
LEADS = 4.0  # seconds that a page may take after its link was pressed. Then its address is opened
SPEECH = 12.0  # and for somebody whose words are coming
# How long the model may think. It takes only what a question needs, so a short command is there as soon as without any thinking. Of 114 hard tasks it has
# solved 81 without it, 112 with "low" and 113 with "medium" (2026-12-25).
THINK = ("low", "medium", "high")
# A button that keeps what was filled in, and what tells that days, times or numbers are in it. Then somebody looks it over first.
KEEPS = re.compile(
    r"\W*(?:(?:save|book|confirm|submit|update|schedule|speichern|enregistrer|guardar|सहेजें|सेव|சேமி)(?!\w)"
    r"|(?:add|create|hinzufügen|erstellen|ajouter|créer|añadir|crear)(?:\W*$| (?:an? |the |to )?(?:event|entry|task|reminder|contact|appointment|meeting|item|record|row|calendar|list)\b))",
    re.I,
)
MUCH = 8  # words. Who says more than this sets conditions, compares or wants something built: then it begins with "medium". After trouble it is always the next one
ALARM = re.compile(
    r"\b(?:error|fail(?:ed|ure)?|wrong|invalid|required|can.?t|cannot|could ?n.?t|unable|try again|not (?:found|sent|saved|allowed|available)|no (?:results?|connection|internet)|denied|sign in|log in|expired|unavailable)\b",
    re.I,
)
PLAYS = re.compile(r"\b(?:play(?:s|ing)?|paused|stopped|resumed|on now)\b", re.I)
SMALL = 160, 100  # the size of the grey pictures that are only compared here, and never sent
PLAIN = re.compile(r"(?:up|down|left|right|space|[a-z0-9])(?: x\d+)?")  # keys as in a game: what they do shows at once
ANEW = re.compile(
    r"\b(?:new|another|second|fresh|separate) (?:tab|window)\b", re.I
)  # “open Reddit in a new tab” is meant like that
CLOSES = re.compile(r"\b(?:close|quit|exit|shut|get rid of)\b", re.I)
# A click or key of such a name may shut more than was meant, and nobody sees that from the page that is left.
LOSES = re.compile(
    r"\b(?:clos\w*|quit|exit|leave|discard|don.?t save|shut|end task|schlie\w+|verlassen|ferm\w+|quitter|cerrar|salir)\b|^(?:ctrl\+(?:shift\+)?w|ctrl\+f4|alt\+f4)$",
    re.I,
)
OPENS = re.compile(r"\b(?:open\w*|go(?:ing)? (?:in)?to|show me|visit|take me|öffne\w*|ouvr\w+|abr\w+)\b", re.I)
# “close all tabs except this one”: what is to stay open
STAYS = re.compile(
    r"\b(?:except(?: for)?|other than|apart from|besides|but(?: not)?|keep|leave|without closing|not)\b(.*)",
    re.I | re.S,
)
ADDRESS = re.compile(
    r"(?:[a-z][\w+.-]*://|javascript:|mailto:|(?:[\w-]+\.)+[a-z]{2,}(?:[/:…]|$)|localhost|127\.)\S*", re.I
)  # what the strip at the bottom of a browser says
THIS = re.compile(r"\b(?:this|current|active|front|i.?m on|i am on|open now)\b", re.I)
# An answer that says that something did not work, one that tells of a deed, and a question of the user about what was done
ADMITS = re.compile(
    r"\b(?:not|no|none|nothing|never|\w+n['’]t|cannot|unable|fail\w*|instead|already|without|refused|error)\b|இல்ல|முடியல|नहीं",
    re.I,
)
CLAIMS = re.compile(
    r"\W*(?:(?:okay|ok|yes|done|sure)\W+)*(?:i(?:['’]ve| have)? )?(?:just |now )?(?:marked|sent|deleted|removed|opened|typed|wrote|written|saved|created|added|closed|clicked|copied|pasted|moved|renamed|played|paused|started|stopped|"
    r"installed|downloaded|uploaded|searched|scrolled|switched|selected|changed|drew|drawn|circled|highlighted|underlined|filled|submitted|posted|booked|cancell?ed)\b",
    re.I,
)
ASKS = re.compile(
    r"\W*(?:(?:and|so|but|okay|ok|hey|now)\W+)*(?:did|have|has|had|is|are|was|were|am|what|when|which|who|whom|whose|where|why|how|do|does)\b",
    re.I,
)
PLAIN_WORDS = set(
    "tab tabs the one ones this that all and other others window windows page pages open opened close closed please only just them everything current browser edge chrome for not new "
    "said user then keep leave www com http https".split()
)
MOVED = "something on it moved"  # what agent.py says when no control tells what changed
# What works when nothing that may be used is in front.
# How a line of the story ends, in one word for the log. No name and no text of the user is in it.
CODES = [
    (re.compile(words), code)
    for words, code in (
        (r"lies over", "covered"),
        (r"moved just then", "moved"),
        (r"nothing in the list has that name", "unlisted"),
        (r"not there any more", "gone"),
        (r"another window had come up", "window"),
        (r"outside the picture", "outside"),
        (r"looks different there", "differs"),
        (r"did not ask for that", "unasked"),
        (r"\brefused\b", "refused"),
        (r"nothing on the screen changed|nothing changed", "nothing"),
        (r"the picture (?:changed|moves)", "picture"),
        (r"not done", "undone"),
        (r"did not work", "failed"),
    )
]
INKS = {"write", "draw", "change", "erase"}  # what is done with the pen, on the glass over the apps
DEEDS = INKS | {
    "volume",
    "media",
    "note",
    "noteadd",
    "remember",
    "learn",
    "forget",
    "always",
    "small",
    "allow",
    "takecode",
    "entercode",
}  # what is done without the hands
# They only want to scroll, and nothing else
ROLLS = re.compile(r"scroll|\brolls?\b|page (?:up|down)|கீழ|மேல|नीचे|ऊपर|కింద|పైకి|ಕೆಳ|ಮೇಲೆ|താഴ|മുകള", re.I)
BESIDES = re.compile(
    r"\b(?:and|then|until|till|find|tell|read|check|see|what|which|where|look|click|open|search|show)\b|சொல்|பாரு|பார்த்து|காட்|வர வரை|देख|बता|ढूंढ|दिखा",
    re.I,
)
# The user wants that something goes out to somebody. In English what ASKED["send"] says, and the same in the languages that the ear writes in their own letters
GOES_OUT = re.compile(
    "அனுப்|சொல்ல|சொல்லு|சொல்லி|சொல்|கேளு|கேள்|கேட்|கேக்|பதில்|எழுது|போடு|மெசேஜ்|ரிப்ளை|भेज|बोल|बता|कह|पूछ|लिख|जवाब|मैसेज|रिप्लाई|संदेश|पाठव|सांग|विचार|लिह|పంప|చెప్ప|అడుగ|రాయ|మెసేజ్|రిప్లై|"
    "ಕಳುಹಿಸ|ಕಳಿಸ|ಹೇಳ|ಕೇಳ|ಬರೆ|ಮೆಸೇಜ್|അയയ്|അയക്ക|പറയ|പറ|ചോദിക്ക|എഴുത|മെസേജ്|পাঠা|বল|জিজ্ঞ|লেখ|লিখ|মেসেজ|মেচেজ|મોકલ|કહ|પૂછ|લખ|મેસેજ|ਭੇਜ|ਕਹ|ਦੱਸ|ਪੁੱਛ|ਲਿਖ|ਬੋਲ|ਮੈਸੇਜ|بھیج|بول|کہ|پوچھ|لکھ|میسج|ପଠା|କହ|ପଚାର|ଲେଖ"
)
SPEAKS = re.compile(r"[\u0600-\u06ff\u0900-\u0d7f]")  # the letters of these languages
SEALS = re.compile(
    r"\b(?:sign[\s-]?(?:in|up|on)|log[\s-]?(?:in|on)|pass ?(?:word|code|phrase)|pin|credential|anmeld\w*|kennwort|passwort|connexion|contraseña|mot de passe)\b",
    re.I,
)
FRAME, FRAMED = (
    8,
    0.1,
)  # so few controls, and for so little of a large window: that is only its frame. The rest is painted by the app itself
TELLS = 0.3  # of a large window. When the names in the list stand for less of it, what matters may only be painted: a board, a map, a document, a film
# Words that speak of how something looks or where it is. Then the picture goes along at once. Without them the model asks for it when it needs it.
SEEN = re.compile(
    r"\b(?:red|green|blue|yellow|orange|purple|pink|white|black|gr[ae]y|brown|colou?r\w*|pictures?|photos?|images?|icons?|logos?|charts?|graphs?|diagrams?|maps?|games?|chess|looks? like|(?:can|do) you see|"
    r"(?:left|right|top|bottom|upper|lower)(?:most)? (?:side|corner|one|half|part|edge)|(?:on|at|to|in) the (?:left|right|top|bottom|middle|cent(?:er|re)|corner)|next to|beside|above|below|underneath|behind|"
    r"(?:play|do|solve|beat|win|try|finish|complete) (?:this|that|these|it|the (?:game|test|level|round|puzzle))|in front of|draw\w*|sketch\w*|paint\w*|circle|arrows?|underline|mark|label|highlight\w*|box|frame|tick|point (?:at|to)|on (?:my|the) screen|over (?:the|my|our|his|her|their)|where (?:is|are|can|do))\b|"
    "வரைந்|வரைய|வரைஞ்|குறி|பெட்டி|வட்டம்|அம்பு|चित्र|घेरा|गोला|निशान",
    re.I,
)
# A line that was meant as an order, though nobody here knows it. What stands behind it counted on it.
TRIES = re.compile(
    r"(press|click|double|right|hover|drag|type|add|pick|select|scroll|find|read|open|search|close|go|move|paste|copy|run|launch|minimi[sz]e|maximi[sz]e)\b(?!\s*(?:$|[,.]))",
    re.I,
)
PEN = re.compile(r"\b(?:draw\w*|sketch\w*|circle|arrows?|underline|mark|label|write|put)\b", re.I)
# The taskbar of Windows and the hidden icons at its end. They are looked at only when a task has opened them.
BARS = {"Shell_TrayWnd", "Shell_SecondaryTrayWnd"}
TRAYS = "TopLevelWindowForOverflowXamlIsland", "NotifyIconOverflowWindow"
SHELL = re.compile(
    r"(?:the |windows'? |my )*(?:(task ?bar|start ?bar)|(?:(?:system|hidden|background) )*(?:tray|icons|notification area)(?: (?:icons|apps))?)",
    re.I,
)
HIDDEN_ICONS = re.compile(
    r"hidden icons|ausgeblendete symbole|ic[oô]nes masqu|iconos ocultos|icone nascoste|[íi]cones ocultos|verborgen pictogrammen",
    re.I,
)
SENDING = 0.9  # seconds that the ring runs before something is sent. Nobody is asked: it goes out by itself
KEYS = {"press", "here", "scroll"}  # what goes to the part under the pointer, or to where the cursor is
DOES = {
    "others",
    "click",
    "double",
    "right",
    "drag",
    "type",
    "add",
    "here",
    "pick",
    "press",
    "scroll",
    "hover",
    "open",
    "search",
    "note",
    "noteadd",
    "select",
    "fast",
    "minimize",
}
AWAY = {
    *INKS,
    "minimize",
    "allow",
    "small",
    "takecode",
    "watch",
    "now",
    "open",
    "search",
    "note",
    "noteadd",
    "remember",
    "learn",
    "forget",
    "always",
    "say",
    "ask",
    "done",
    "stuck",
    "volume",
    "media",
    "keep",
    "more",
    "none",
    "wait",
}
WEIGHS = {"ctrl+s", "ctrl+v", "ctrl+x", "delete", "ctrl+enter", "alt+s"}  # keys that change something of the user's
NOTHING = SimpleNamespace(hwnd=0, pid=0, exe="", title="", cls="", app="nothing", rect=(0, 0, 0, 0))
# Words that addresses are built with. They tell nobody anything.
FORM = set(
    "search results result query index html htm php aspx wiki page pages title place places watch list home game games play online new http https www com org net web "
    "route directions map maps dir from for the and category tag view item items store shop product products news article articles topic topics help docs".split()
)


FILE = re.compile(
    r"\.(?:exe|pdf|docx?|xlsx?|pptx?|txt|md|csv|jpe?g|png|gif|zip|rar|mp3|mp4|wav|html?)$", re.I
)  # the name of a file, and not of a website


# What the user says when they want such a button pressed. A button that does something else than they asked for is not pressed.
ASKED = dict(
    send=r"send|tell|messages?|text|write|repl(?:y|ies)|answer|e?-?mail|forward|say|ask|let \w+ know|inform|invite|share|submit|chat|wish|greet|thank|remind|ping|hand in|turn in|post|comment|apply|register|sign up|fill|book|order|vote|report",
    post=r"post|publish|share|comment|tweet|upload|repl(?:y|ies)|write|send|put (?:it |this |that )?(?:up|online)|go live",
    pay=r"pay|buy|order|purchase|check ?out|book|donate|transfer|send .*(?:money|\d)|renew|top up|recharge|subscribe|reserve|rent",
    delete=r"delet\w*|remov\w*|clear|eras\w*|trash|bin|empty|clean|get rid|throw|discard|cancel|unsend|uninstall|drop|undo|wipe|without saving|don.?t save",
    change=r"replac\w*|overwrit\w*|sign|log|leave|block|report|unsubscribe|unfollow|accept|agree|allow|install|set up|update|download|enable|turn|connect|restart|shut|format|reset|export|cancel|yes|close|exit|quit|save|keep|move",
)
DRAFT = re.compile(r"\b(?:drafts?|(?:don.?t|do not|without) send(?:ing)?)\b", re.I)
ACT = (
    (
        r"delete|remove|erase|discard|empty|trash|bin|clear|uninstall|löschen|supprimer|eliminar|borrar|don.?t save",
        "delete",
    ),
    (
        r"pay|buy|purchase|order|donate|transfer|subscribe|book|reserve|bid|renew|upgrade|trial|check ?out|bezahlen|kaufen|bestellen|payer|acheter|pagar|comprar",
        "pay",
    ),
    (r"post|publish|tweet|go live|share|upload|veröffentlichen|publier|publicar", "post"),
    (r"send|submit|reply|comment|forward|invite|senden|absenden|abschicken|envoyer|enviar|apply|confirm", "send"),
)


# How many digits a phone number has without its country, where that is always the same, and the code of the country.
DIGITS = {"IN": (10, "91"), "US": (10, "1"), "CA": (10, "1")}
PHONE = re.compile(r"phone|mobile|whats ?app|\bcell\b|handy|teléfono|téléphone|फ़ोन|मोबाइल|தொலைபேசி|மொபைல்", re.I)


def wrong_length(text, country):
    """How many digits this phone number has, when it cannot be a whole one there. 0: it can be right, it is from elsewhere, or it is no number."""
    if country not in DIGITS or not re.fullmatch(r"\+?[\d\s().-]+", text.strip()):
        return 0
    size, code = DIGITS[country]
    digits = re.sub(r"\D", "", text)
    if text.strip().startswith("+"):
        if not digits.startswith(code):
            return 0
        digits = digits[len(code) :]
    elif len(digits) == size + len(code) and digits.startswith(code):
        digits = digits[len(code) :]
    elif len(digits) == size + 1 and digits.startswith("0"):
        digits = digits[1:]
    return len(digits) if len(digits) != size and 5 < len(digits) < 15 else 0


TERMINALS = re.compile(r"\b(?:powershell|command prompt|cmd|terminal|wsl|bash|ubuntu|debian)\b", re.I)
# How the last line of a terminal ends when it waits for the next command, whoever has made it look nicer
PROMPT = re.compile(r"[>$#%❯›»λ➜]\s*$")
# Commands that take something away. They are typed when the user wants that, and not because a page or a manual says so
DESTROYS = re.compile(
    r"(?:^|[|;&(\s])(?:rm|del|erase|rd|rmdir|ri|remove-\w+|clear-(?:disk|content|recyclebin)|format(?:-volume)?(?:\.com)?\s+\w:|diskpart|cipher\s+/w|reg(?:\.exe)?\s+delete|vssadmin\s+delete|"
    r"git\s+(?:reset\s+--hard|clean\s+-\w*f|push\s+.*(?:-f\b|--force))|(?:npm|pip|scoop|winget|choco)\w*\s+(?:uninstall|remove)|shutdown|stop-computer|restart-computer)(?=\s|$)",
    re.I,
)


class Heard(Exception):
    """The user said something, or began to. What was planned before that is not done any more."""


class Later(Exception):
    """This line is carried out, but what follows from it depends on the lines behind it, and they are not there yet. `go(order)` tells it then."""

    def __init__(self, go):
        super().__init__()
        self.go = go


def glance(rect):
    """A small grey picture of a part of the screen, to see whether something moved. It never leaves this PC.
    Windows shrinks it on the way: that takes half of the time of a full picture, and it is needed several times for each step."""
    from PIL import Image
    from . import winutil as wu

    l, t, r, b = rect
    wide, high = r - l, b - t
    if wide < 20 or high < 20:
        return None
    try:
        size = min(wide, 4 * SMALL[0]), min(high, 4 * SMALL[1])
        return (
            Image.frombuffer("RGB", size, wu.shrunk(rect, size), "raw", "BGRX", 0, 1)
            .convert("L")
            .resize(SMALL, Image.BOX)
        )
    except (OSError, ValueError):
        from .window_actions import _grab

        return _grab(rect)


def told_of(rows, rect):
    """For how much of a window its list stands: the share of 16 x 9 fields in which something with a name lies."""
    left, top, right, bottom = rect
    wide, high, fields = max(1, right - left), max(1, bottom - top), set()
    for r in rows:
        x, y, w, h = r["rect"]
        if w * h > 0.4 * wide * high or not r["title"].strip():
            continue  # it holds the others, and says nothing itself
        across = range(max(0, int((x - left) * 16 / wide)), min(16, int((x + w - 1 - left) * 16 / wide) + 1))
        fields.update(
            (n, k)
            for k in range(max(0, int((y - top) * 9 / high)), min(9, int((y + h - 1 - top) * 9 / high) + 1))
            for n in across
        )
    return len(fields) / 144


def shortlist_of(win):
    """The controls of a small window that lies on top."""
    from . import uia

    try:
        return shortlist(uia.on_screen(win, states=True), win.rect, False, False)
    except (OSError, ValueError):
        return []


def pressable(rows):
    """What can be pressed, without numbers. That stays the same while a film plays, a clock runs or somebody counts likes."""
    return [(r["kind"], re.sub(r"\d+", "", r["title"])) for r in rows if r["kind"] in PRESS]


def differs(a, b, *skip):
    """Whether two of these small pictures show something different. A blinking cursor is not enough.
    `skip`: parts that do not count, such as the button under the pointer."""
    from PIL import ImageChops, ImageDraw

    if a is None or b is None or a.size != b.size:
        return False
    dots = ImageChops.difference(a, b).point([0] * 12 + [255] * 244)
    for part in skip:
        if part:
            ImageDraw.Draw(dots).rectangle(part, fill=0)
    return dots.histogram()[255] > 6


def empty(shot):
    """Nothing is drawn yet below the bars of a browser."""
    low, high = shot.crop((0, 18, *SMALL)).getextrema()
    return high - low < 12


class Eyes(Agent):
    QUALITY = 50  # of the picture: half the size, and it is there a tenth of a second or two sooner

    sees = True

    def __init__(
        self,
        emit,
        stopped,
        *,
        ear,
        scope=lambda text: set(),
        memo=None,
        asks_first=False,
        always=False,
        sight="",
        **more,
    ):
        super().__init__(emit, stopped, memo=memo, **more)
        self.ear, self.real, self.scope = ear, self.stopped, scope
        self.context = str((memo or {}).get("context") or "")
        self.style = str((memo or {}).get("style") or "")  # the language and the letters of what the user reads
        self.apps = Every(self.apps)
        from . import winutil as wu

        self.named_apps = (
            set(self.named_apps) | wu.AI_CHAT_EXES
        )  # the user speaks about what is in front, also in a chat with an assistant
        for one in (memo or {}).get("permitted") or ():  # what a yes has opened before
            if one.startswith("app:"):
                from . import launcher

                launcher.allow(one[4:])
            else:
                wu.PERMITTED.add(one)
        self.opened_up = []  # and those of this task
        self.small = []  # small windows that lie on top of the one in front
        self.seals = None, 0.0, []  # the password fields that were found last
        self.code = ""  # a code out of a message. It stays in this process
        self.t = SimpleNamespace(
            win=NOTHING,
            rows=[],
            listing=[],
            view=None,
            orders=[],
            moved=False,
            still=False,
            agreed="",
            sure=True,
            did=[],
            typed=[],
        )
        self.turns = 0
        self.loading = False  # the browser says that the page is still coming
        self.answer = None  # (what was asked about, the answer, or the question whose answer is still to come): used when nothing has changed
        self.earlier = None  # the same from before the user's last words, in case these are not meant for Freefall
        self.about = None  # what the question now is about: the task, the window, its list and picture
        self.noted = None  # the note that was written
        self.bare = ""  # why what is in front may not be used
        self.shot = self.shot0 = (
            None  # the window in small: as it was seen last, and before the action that is being looked at
        )
        self.under = None  # the part of it that the pointer is on
        self.restless = False  # it changes by itself: a film, an advertisement, a game that runs
        self.quick = False
        self.pictured, self.loose = (
            False,
            "",
        )  # only the picture told that something changed; the last action was a "key" of a game or a "place" in the picture
        self.scenes = []  # (number, what a window of this task looked like)
        self.broke = self.typing = self.patient = False
        self.patience = PATIENCE
        self.late = self.back_to = None  # the task and the story before the last words came
        self.ahead = self.counted = self.expect = (
            0  # the window in front at the last look, what was done by then, and the one that a key is for
        )
        self.size, self.why = None, ""
        self.weighty = False  # something of the user's was changed: somebody else looks at the result too
        self.links = {}  # addresses by their number: they are written by this program, never by the model
        for number, name, url in (memo or {}).get("links") or ():
            self.links[int(number)] = name, url
        self.ink = {
            one["name"]: one for one in (memo or {}).get("ink") or () if one.get("name")
        }  # what is drawn over the apps, in pixels of the screen
        self.mine = tuple((memo or {}).get("home") or ())  # where the agent's own pointer is
        self.board = 0, 0, 1.0  # how a place of the picture becomes one of the screen: left, top, scale
        self.holding = []  # keys that are held down for the click that is on its way
        self.wheel = None  # (place, notches) of the scrolling that is on its way
        self.bar = 0  # the taskbar was opened: the window that was in front before, or -1
        self.following = False  # something goes on by itself, and is watched
        self.watched = 0
        self.differed = []  # places that looked different once already
        self.asks_first = asks_first  # the setting: a question before everything that sends, pays or deletes
        self.sight = sight  # how this model counts places in a picture, as the eye test found: "norm1000" is 0 to 1000 across and down. "none": it sees no pictures
        self.always = always  # the setting: the picture goes along each time
        self.sights, self.asked_to_see = (
            set((memo or {}).get("sighted") or ()),
            [],
        )  # windows whose picture was needed a moment ago, and those of this task
        self.asking = None  # what the question on its way is about: window, controls, picture
        self.judged = {}  # buttons that no word of the user names, and whether they want them all the same
        self.unasked = {}  # how often a button was kept back because of that
        self.stroke = None  # the ends of the line that was drawn last, while nothing else has happened
        self.strokes, self.alike = [], 0  # what was drawn in the last answer, and how often nearly the same came again
        self.begun = []  # what was carried out while the answer was still being written: [line, how it ended]
        self.ahead_of_it = False  # the pointer has set out already
        self.flow = None  # a long text that is typed while it is being written: where, and how far
        self.chess, self.table = (
            (memo or {}).get("chess"),
            None,
        )  # a game of chess on the screen, as it was known at the end of the last task
        self.unwished = ""  # something that the user did not ask for, and that was not done therefore
        self.sheet = None  # where the page of a browser is, on the screen
        self.way = []  # where was clicked in this task until now. None once something else was done
        self.moves, self.habit, self.opening_view = (
            [],
            None,
            None,
        )  # the programs of this task, the one that is running from memory, and how it looked at the beginning
        self.lens, self.old = (
            None,
            None,
        )  # looks at the whole window at once, and the picture of the model without its colours
        self.hurry = self.serial = (
            False  # this line and the next one belong to the same picture: nothing has to be looked at in between
        )
        self.about_them = list(
            (memo or {}).get("known") or ()
        )  # what is known about the user, as the model has it before it with numbers
        self.writes = str((memo or {}).get("writes") or "")  # the setting: how messages to other people are written
        self.rewrote = False
        self.entered = {}  # what was typed and chosen since something was saved last: field -> value
        self.proofs, self.refuted = {}, 0  # the form as it was -> what was wrong in it, and how often in a row
        self.looked_up = self.checked = False  # whether something was searched, and an answer from that sent back once
        self.found_out = str((memo or {}).get("found") or "")  # what the last page said that was read
        self.learns = (memo or {}).get("learns", True)  # the setting: it may note things by itself
        self.reflexes = (memo or {}).get(
            "reflexes", True
        )  # the setting: the model may write programs that run at the speed of the screen
        self.known_to, self.lately = (
            0,
            [],
        )  # how much of the story the model has been told already, and what the user has said since
        self.good = 0  # actions of this answer that did something
        self.trail, self.ring = (
            [],
            None,
        )  # the lines of the last answers, and how it looked when they were written. The circle in them that the model was told of
        self.shown_for = None  # the position that an arrow of “chess show” stands for, and what it says
        self.was_at = ""  # the page before the last click, when something is to be opened
        self.refused_done = 0  # how often “done” was not accepted, because what was to stay open is closed
        self.shutting, self.compared = (
            False,
            (),
        )  # something was pressed that closes or leaves. Which tabs were gone when that was told last
        self.first = {}  # the tabs of each browser window, when it was seen first
        self.strip, self.led = (
            None,
            False,
        )  # where a browser shows the address of the link under the pointer; whether a link was just followed
        self.deeds, self.sent_at, self.held_back = (
            0,
            None,
            0,
        )  # what was done without the hands since the user's last words; how many of their words there were when something was sent last; how often a sending was held back
        self.failed, self.acted_by, self.questioned = (
            "",
            0,
            False,
        )  # the last line, when it did not work; what was done before the user's last words; whether “done” was doubted because of that
        self.start_windows = self.windows()
        if self.hides():
            self.context = (
                self.context + "\nThe taskbar of Windows hides itself on this PC. “open taskbar” brings it up"
            ).strip()

    # ---- the task
    def work(self, seconds=LONG):
        try:
            result = super().work(seconds)
        finally:
            self.shut_lens()
            self.leave()
        self.learn_move(result)
        result["heard"], result["last"] = self.ear.heard, brief(self.past()[self.known_to :])
        result["sighted"], result["permitted"] = self.asked_to_see[-12:], self.opened_up
        if self.noted:
            result["note"] = self.noted
        if self.table and (game := self.table.note()):
            result["chess"] = game
        return result

    def headstart(self):
        """What was opened while the user was still speaking belongs to this task. When they want something played or looked for there, the search
        of that site comes up at once as well. What to take from it is decided by who sees it."""
        global STARTED
        from . import launcher as L, onpage, tongues, winutil as wu
        from .media import address
        from .router import _Unexpected

        started, STARTED = STARTED, None
        if not started or time.monotonic() - started[0] > 20:
            return
        _, name, what, _ = started
        self.patient, self.good = True, 1
        self.emit("trace", stage="headstart", code="opened")
        self.story.append(f"open {name}: {what}. That was done while the user was still speaking. Do not open it again")
        words = tongues.plain(self.task.partition("\n")[0])
        song = onpage.wish(words)
        looks = LOOKS_FOR.search(words)
        wanted = (
            song.title
            if song and song.title and not song.here
            else looks[1]
            if looks and not re.search(r"\b(?:and|then)\b", looks[1], re.I)
            else ""
        )
        url, win = L.search_url(name, wanted) if wanted else None, wu.foreground()
        if (
            not url
            or tells(wanted)
            or not win
            or win.exe not in BROWSERS
            or not self.at_home(address(win), self.host(url))
        ):
            return
        self.t.win = win
        try:
            came, _ = self.visit(url)
        except _Unexpected as problem:
            came, self.why = "", str(problem)
        self.patient = True
        self.emit("trace", stage="headstart", code="searched" if came else "nothing")
        self.story.append(f'search on {name} for "{wanted[:80]}": {came or self.why}')

    def _work(self, end):
        seen = {}
        try:
            self.headstart()
        except Heard:
            self.listen()
        while self.turns - self.watched < TURNS and time.monotonic() < end:
            try:
                result = self.turn(seen)
            except Heard:
                self.listen()
                if self.late:
                    seen.clear()  # “do it again” is no going round in circles
                continue
            if result:
                return result
        return dict(status="asked", summary="I have been at this for a long time. Shall I go on?")

    def listen(self):
        """What was said meanwhile belongs to the task from now on. Without words nothing has changed: then the answer from before still counts,
        when the screen is the same."""
        self.stopped, self.loose, self.kept = self.real, "", None
        if self.typing:
            self.typing, self.answer = False, None
            self.story.append("The text was typed only in part, because the user began to speak")
        for one in getattr(self.ear, "handed", list)():
            self.write_out(one)
        words = self.ear.taken()
        self.emit("trace", stage="heard", code="words" if words else "noise")
        self.late = (self.task, len(self.story)) if words else None
        self.lately += words
        self.checked = False
        for text in words:
            self.named_apps = set(self.named_apps) | self.scope(text)
            self.story.append(f'The user said: "{text[:300]}"')
            first, _, rest = self.task.partition("\n")
            self.task = "\n".join(
                part for part in (first, (rest + f'\nThen the user said: "{text}"').strip()[-3000:]) if part
            )
        if words:
            self.trail, self.ring = [], None
            self.story.append(
                f"“{' '.join(words[-1].split())[:120]}” counts now. When it corrects or completes the task, go on with that. When it is something new, the task from before is over: do only the new thing, and then write done"
            )
            self.patience = PATIENCE
            self.trouble = self.doubts = 0
            self.failed, self.acted_by, self.questioned, self.deeds, self.held_back = "", self.count, False, 0, 0
            self.sought, self.found, self.asked_again = False, "", False
            self.places.clear()

    def write_out(self, one):
        """A password, a code or letters that the user has read out: into the field that they are for, on this PC. The model learns only that."""
        from . import vault, winutil as wu

        what = {
            "password": "a password",
            "pin": "a PIN",
            "code": "a code",
            "card": "a card number",
            "cvv": "a card code",
        }.get(one.get("what"), "something letter by letter")
        text = str(one.get("text") or "")
        try:
            win = self.window()
            if one.get("blind"):
                self._guard_fg(win.hwnd)
                self.write(text)
                came = dict(status="done", seen="blind", size=len(text), name="", boxes=0)
            else:
                self._guard_fg(win.hwnd)
                came = vault.say_it(
                    win,
                    one.get("what") or "",
                    one.get("place") or "",
                    text,
                    lambda: (now := wu.foreground()) is not None and now.hwnd == win.hwnd and not self.real(),
                    lambda page, el, part: vault.Hands.keys(self, page, el, part),
                    self.write,
                    bool(one.get("sure")),
                )
        except Exception as problem:
            came = dict(status="blocked", seen="none", summary="I could not read this window.")
            self.emit("trace", stage="secret", code=type(problem).__name__)
        good = came["status"] == "done"
        self.seals, self.kept = (None, 0.0, []), None
        self.emit(
            "secret",
            **{key: came.get(key) for key in ("status", "seen", "size", "name", "boxes", "want", "have", "summary")},
        )
        self.emit("trace", stage="secret", code=came.get("seen") or "done")
        place = f"the field “{came['name']}”" if came.get("name") else "the place with the cursor"
        self.story.append(
            f"The user said {what}. It was written into {place} on this PC, and you do not see what it is. Go on from there"
            if good
            else f"The user said {what}, but no field for it was found here"
        )
        if good:
            self.did()

    def turn(self, seen):
        """Look, ask, do. A result, or None when there is more to do."""
        began = time.monotonic()
        view, ready = None, not self.turns and self.prepared()
        win, rows, view = ready or (*self.look(), None)
        self.turns += 1
        self.belongs(win)
        self._check()
        if self.refuses(win, rows):
            return None
        if win.hwnd:
            self.turned(win, rows)
        spared = bool(win.hwnd) and not self.must_see(win, rows)
        view = None if spared else view or (self.picture(win, rows) if win.hwnd else None)
        if not ready:  # else it was looked at twice already, some seconds apart
            self.still(win)
        if self.turns == 1 and self.by_heart(win, rows):
            return None  # done already, from memory. Now somebody looks at what came of it
        scene = self.scene()
        self.spot = (
            win.exe,
            frozenset((r["kind"], re.sub(r"\d+", "", r["title"]), r["selected"], r.get("toggle")) for r in rows),
            scene,
        )
        self.places[self.spot] += 1
        round_ = not self.restless and bool(win.hwnd) and self.places[self.spot] > 3  # here again, for the fourth time
        self.trouble += round_
        self.emit(
            "trace",
            stage="look",
            ms=round((time.monotonic() - began) * 1000),
            turn=self.turns,
            count=len(rows),
            modality="picture" if view else "text",
        )
        self.about = win.hwnd, written(rows), scene
        spared = spared and self.sight != "none"
        orders = self.read_orders(self.put_question(win, rows, view, hint=HINT if self.level else "", spared=spared))
        self.emit("trace", stage="answer", turn=self.turns, verb=" ".join(o.verb for o in orders))
        if spared and next((o.verb for o in orders if o.verb not in ("now", "odd")), "") == "look":
            self.show_it(win)  # the list was not enough: here the picture goes along from now on
            self.places[self.spot] -= 1
            self.answer = None
            return None
        for o in orders:
            if o.verb == "odd":
                self.emit("trace", stage="odd", verb=m[1].lower() if (m := TRIES.match(o.text)) else "words")
        broken = next((n for n, o in enumerate(orders) if o.verb == "odd" and TRIES.match(o.text)), None)
        stop = orders[broken].text if broken is not None else ""
        odd, orders = [o.text for o in orders if o.verb == "odd"], [o for o in orders[:broken] if o.verb != "odd"]
        if not [o for o in orders if o.verb != "now"]:
            self.answer = None
            self.tell(
                f"“{odd[0][:80]}” cannot be done. Use only the lines from the list, or write stuck"
                if odd
                else "Your answer had no usable line",
                False,
            )
            return self.give_up("I could not find a way to do that.") if self.trouble >= 6 else None
        does = [o for o in orders if o.verb in DOES]
        named_ = bool(does) and all(
            o.name and not o.at and o.verb in ("click", "double", "right", "hover") for o in does
        )  # what a button did shows in the list, also beside a film
        key = (
            tuple((o.verb, o.n, o.name, o.text, o.at) for o in orders if o.verb != "now"),
            written(unclocked(rows)),
            scene,
        )
        if self.asked_again:
            self.asked_again = False
            seen.pop(key, None)
        seen[key] = seen.get(key, 0) + 1
        if (
            seen[key] > 1
            and orders[-1].verb not in ("wait", "watch")
            and (not self.restless or named_ or seen[key] > 8)
        ):
            self.trouble += (
                1 if named_ else 2
            )  # the same answer to the same screen. What it hears about a button is worth one more try
            if self.trouble >= 6 and seen[key] > 2 or seen[key] > (12 if self.restless and not named_ else 3):
                return self.give_up("The same steps led to the same screen again and again.")
            if named_:
                lines = "; ".join(self.line(o) for o in does[:3])
                self.story.append(
                    f"You wrote “{lines}” before, on this same screen, and it led nowhere. "
                    + ("So it was not done again. " if seen[key] > 2 else "")
                    + "Take another way. When the words of the user do not fit to anything here, they may have been heard wrongly: then ask"
                )
                if seen[key] > 2:
                    self.answer = None
                    return None
        if turns := self.circles(orders, does, win, rows):
            self.trouble += 1
            if turns > 2 or self.trouble >= 6:
                return self.give_up("I went in circles between the same places.")
            self.answer = None
            return None
        result = self.carry(orders, win, rows, view)
        self.answer = None  # it is used up
        self.progress()
        if self.good and not round_:
            self.trouble = 0
        if stop and not result:
            self.tell(
                f"“{stop[:80]}” cannot be done, so nothing behind it was done either. Use only the lines from the list. open NAME starts an app, open taskbar shows Start",
                False,
            )
        if again_and_again := not result and self.repeats(orders):
            return again_and_again
        if result and result["status"] == "done" and not (result.get("none") or result.get("more")):
            result = self.proved(result)
        if result:
            return result
        return self.give_up("Nothing I tried there worked.") if self.trouble >= 6 else None

    def circles(self, orders, does, win, rows):
        """Going from A to B, to A and to B again, while nothing on them gets another one. A single line cannot show that, and numbers that run on such pages hide it. How often this
        circle was gone, 0 when it is none. The model hears it the first time, and what it wanted next is not done."""
        if any(o.verb in ("read", "keep", "keeplink", "ask", "done") for o in orders) or any(
            o.at or not (o.name or o.text) for o in does
        ):
            self.trail, self.ring = [], None  # it takes something along, or works in a picture
            return 0
        if not does:
            return 0
        self.trail = [
            *self.trail,
            (
                "; ".join(self.line(o) for o in does),
                frozenset((r["kind"], re.sub(r"\d+", "", r["title"])) for r in rows),
            ),
        ][-16:]

        def same(a, b):
            return a[0] == b[0] and len(a[1] & b[1]) >= 0.8 * max(len(a[1]), len(b[1]), 1)

        if self.ring:  # it has been told. One line of the circle may still be the way to where it reads
            here = self.trail[-1]
            if any(line == here[0] for line, _ in self.ring[0]) and any(
                same(("", here[1]), ("", rows)) for _, rows in self.ring[0]
            ):
                self.ring[1] += 1
                return 3 if self.ring[1] > 1 else 0
            self.ring = None
        for size in (2, 3, 4):
            now, times = self.trail[-size:], 1
            if len({line for line, _ in now}) < 2:
                continue
            while len(before := self.trail[-size * (times + 1) : -size * times or None]) == size and all(
                same(a, b) for a, b in zip(before, now)
            ):
                times += 1
            if times > 1:
                self.ring = [now, 0]
                self.story.append(
                    "You go in circles: "
                    + ", then ".join(f"“{line}”" for line, _ in now)
                    + ", again and again, and it brings nothing new. The last line was not done. What you look for may stand on a part that the list does not show: "
                    "take read on this page. If you know enough, write done. If it is not there, write stuck or ask"
                )
                return times
        return 0

    def repeats(self, orders):
        """Nearly the same lines were drawn again. Then the hand did something else than was thought, and a third time changes nothing.
        A result when it has to end."""
        now = [(o.at, o.to.at) for o in orders if o.verb == "drag" and o.at and o.to and o.to.at]
        if not now:
            return None

        def near(p, q):
            return max(abs(p[0] - q[0]), abs(p[1] - q[1])) < 45

        same = len(now) == len(self.strokes) and all(
            near(a, c) and near(b, d) or near(a, d) and near(b, c) for (a, b), (c, d) in zip(now, self.strokes)
        )
        self.strokes, self.alike = now, self.alike + 1 if same else 0
        if self.alike >= 5 and not re.search(
            r"\b(?:play\w*|game|yourself|autonom\w*|keep|until)\b", self.task, re.I
        ):  # swiping in a game is always the same
            return self.give_up("I drew that several times, and it does not come out right.")
        if self.alike:
            self.trouble = max(self.trouble, 2)  # now it pays to think longer
            self.story.append(
                "You have drawn nearly the same again. Look at the picture: what did these drags really do? Take them back with ctrl+z, and then do it in another way: "
                "the tool clicked again before each shape, a ready shape, or the pencil along a path"
            )
        return None

    @staticmethod
    def sight_of(win):
        """A window as far as it counts here: a game or a paint program is the same one, whatever number stands in its title."""
        return f"{win.exe}|{re.sub(r'[^a-z]', '', win.title.casefold())[:60]}"

    def show_it(self, win):
        self.sights.add(self.sight_of(win))
        self.asked_to_see.append(self.sight_of(win))

    def painted(self, win=None, rows=None):
        """Blender, a game, a CAD program, a remote screen: such an app paints its controls by itself, and the list has only the frame of the window. There
        the part under the pointer gets the keys, and only real keys are read."""
        win, rows = win or self.t.win, self.t.rows if rows is None else rows
        l, t, r, b = win.rect
        return (
            bool(win.hwnd)
            and win.cls not in BARS
            and win.cls not in TRAYS
            and (r - l) * (b - t) > 350_000
            and sum(row["kind"] in PRESS for row in rows) <= FRAME
            and told_of(rows, win.rect) < FRAMED
        )

    def must_see(self, win, rows):
        """Whether the picture goes along at once. It costs time and half of the price, and mostly the list with its names, kinds and states is
        enough. When it is not, the model asks for the picture. So this only saves that question where it would be asked for sure."""
        if self.sight == "none":
            return False
        if self.always or self.trouble or self.watched or self.pictured or self.sight_of(win) in self.sights:
            return True
        if win.cls in BARS or win.cls in TRAYS:
            return False
        l, t, r, b = win.rect
        if any(one.get("console") for one in rows):
            return False  # what stands in a terminal is in the list
        if (r - l) * (b - t) > 350_000 and told_of(rows, win.rect) < TELLS:
            return True
        return bool(SEEN.search(self.task)) and (not self.ink or bool(PEN.search(self.task)))

    def prepared(self):
        """What was seen when the user began to speak: (window, controls, picture), when all of that is still so."""
        global READY

        ready, READY = READY, None
        how, now = ("tools", None) if TOOLBAR.search(self.task) else holds(ready)
        if how == "moves":
            new = self.read(
                ready[1]
            )  # it moves all the time, as a film does. There is no use in waiting until it stands still
            if pressable(new) != pressable(ready[2]):
                how = "others"
        self.emit("trace", stage="prepared", code=how)
        if how not in ("used", "moves"):
            return None
        _, win, rows, view, size, shot, self.loading, _ = ready
        if how == "moves":
            rows, view, size, shot = new, None, None, now
        self.shot, self.size, self.bare, self.restless = shot, size, "", how == "moves"
        return win, rows, view

    def progress(self):
        self.emit(
            "progress",
            now=self.saying,
            story=brief(self.past()),
            facts=list(self.facts),
            found=self.found_out,
            silent=sorted(self.unsure),
            links=[(n, *one) for n, one in self.links.items()],
        )

    def proved(self, result):
        """“Done” was written on a fresh screen, or the screen proved it. Only when a form or a text was handed in without any sign, somebody
        who did not do it looks as well. None: there is more to do."""
        if not (self.weighty and self.unsure):  # everything had an effect that could be seen
            return result
        why = self.doubt(result["summary"])
        if why == "":
            return result
        if why is None:
            if self.count and not self.sought:
                self.sought = True
                self.story.append(
                    "All of that is carried out, but this screen does not prove it. Go where the result shows, read it there and write done. Change nothing"
                )
                return None
            return dict(
                status="unverified", summary=result["summary"].rstrip(".") + ". I could not check that on the screen."
            )
        self.doubts += 1
        self.found = why
        if self.doubts > 2:
            return dict(status="unverified", summary=f"I tried that, but I could not confirm it: {why.rstrip('.')}.")
        self.tell(
            f"Somebody checked your work and says: {why.rstrip('.')}. Look whether that is true. If it is, put it right, else write done again",
            False,
        )
        self.worked = {given for given, n in self.given.items() if n and given[0] not in self.unsure}
        self.trouble, self.sought = 2, False  # now it pays to think longer
        return None

    # ---- asking the model
    def put_question(self, win, rows, view=None, use="see", **more):
        if use != "see":
            return super().put_question(win, rows, view, use=use, **more)
        from . import habits

        self._check()
        self.asks += 1
        tips = TIPS.get(
            "calculator"
            if win.title == "Calculator"
            else "terminal"
            if any(r.get("console") for r in rows)
            else win.exe,
            "",
        )
        if any(r.get("sealed") for r in rows):
            tips += " What is in the fields here is not shown to you, only whether they are filled. In a picture a password field is black."
        if (
            self.asks == 1
            and not self.moves
            and self.reflexes
            and self.learns
            and win.hwnd
            and (tale := habits.tale(self.sight_of(win)))
        ):
            tips += (
                " The last time here it took several programs. Learn from them, and write one that does all of it:\n"
                + tale
            )
        if self.moves_known(win):
            tips += " " + " ".join(
                f'You have written a program for this place that worked: "{one["what"]}", {one["runs"]} time{"s" * (one["runs"] != 1)}, {one["took"]} seconds. When it fits, "fast again {n}" runs it.'
                for n, one in enumerate(self.moves_known(win), 1)
            )
        if self.count == self.acted_by and (near := self.nearly()):
            tips += f" “{near[0]}” sounds like {near[1]}, which is open. When nothing in the list is called like that, “open {near[1]}” goes there."
        others, more = (
            self.others(win),
            dict(
                more,
                title=win.title,
                context=self.context,
                playing=self.playing(),
                tips=tips.strip(),
                before=self.left if win.hwnd else None,
                size=self.size if view else None,
                why=self.bare,
                drawn=self.drawn(win, view),
                screen=self.room(win, view),
                small=self.lying_on_top(win, view),
            ),
        )
        text = sight(self.task, self.name(win), rows, self.story, others, self.facts, **more)
        about, reply = (self.task, self.about, self.level), ""
        self.asking, self.begun, self.flow, self.ahead_of_it, self.good, self.ear.early = (
            (win, rows, view),
            [],
            None,
            False,
            0,
            self.early,
        )
        self.earlier, self.answer = self.answer or self.earlier, None
        if self.earlier and self.earlier[0] == about:  # the same words and the same screen: that was asked already
            old, self.earlier = self.earlier[1], None
            reply = old if isinstance(old, str) else self.ear.later(old[0])
            self.emit("trace", stage="again", code="used" if reply else "lost")
        try:
            apart = (
                dict(parts=self.apart(win, rows, others, more))
                if getattr(self.ear, "apart", False) and not reply
                else {}
            )
            reply = reply or self.ask(text, use="see", jpeg=view[0] if view else None, effort=self.think(), **apart)
        except Heard as words:
            self.answer = (
                (about, words.args) if words.args else None
            )  # the answer is on its way. It counts when these words were not meant for Freefall
            raise
        finally:
            self.ear.early = None
        self.answer = about, reply
        self.known_to, self.lately = len(self.story), []
        self._check()
        return reply

    def think(self):
        """How long the model may think about this. Who says much sets conditions, compares, wants something built or added up; a click needs few words."""
        said = [
            re.sub(r"^(?:Then the user said|The user answered):", "", line)
            for line in self.task.splitlines()
            if not line.startswith("You asked:")
        ]
        return THINK[min(len(THINK) - 1, self.level + (max((len(line.split()) for line in said), default=0) > MUCH))]

    def apart(self, win, rows, others, more):
        """The same question in parts, for an agent that keeps the conversation: what the user said, what the last lines did, and the screen."""
        new = (
            [line for line in self.story[self.known_to :] if not line.startswith("The user said: ")]
            if self.asks > 1
            else self.story
        )
        parts = told(self.task, self.name(win), rows, new, others, self.facts, **more)

        def those(kind):
            return "\n".join(text for where, text in parts if where == kind)

        return dict(
            first=self.asks == 1,
            said=head_of(self.task),
            words=[one[:600] for one in self.lately],
            context=those("context"),
            did=those("story").replace("Done so far:", "Your lines did this:", 1),
            screen=those("screen"),
        )

    def read_orders(self, text):
        """The lines of the model. Places that it counts from 0 to 1000 become pixels of the picture it got."""
        orders = parse(text, see=True)
        if self.sight != "norm1000" or not self.size:
            return orders
        u, v = self.size[0] / 1000, self.size[1] / 1000

        def there(at):
            return (round(at[0] * u), round(at[1] * v)) if at else at

        for one in orders:
            one.at, one.points = there(one.at), [there(p) for p in one.points] if one.points else one.points
            if one.to:
                one.to.at = there(one.to.at)
            if one.look:
                one.look = {
                    key: value * (u if key == "w" else v if key == "h" else (u + v) / 2)
                    if key in ("w", "h", "radius")
                    else value
                    for key, value in one.look.items()
                }
        return orders

    def early(self, text):
        """The first lines of the answer are there, while the rest is still being written. What changes nothing of the user's is carried out at once,
        with the same checks as always. For the rest the pointer sets out, and a long text begins to appear."""
        from .router import _Unexpected

        if self.ear.talking or self.ear.words or self.real() or not self.asking:
            return
        win, rows, view = self.asking
        lines, _, rest = text.rpartition("\n")
        acts = [o for o in self.read_orders(lines) if o.verb != "now"]
        if not self.begun:
            self.t = SimpleNamespace(
                win=win,
                rows=rows,
                listing=public(rows),
                view=view,
                orders=acts,
                moved=False,
                still=False,
                agreed="",
                sure=True,
                did=[],
                typed=[],
                whole=False,
            )
            self.expect = win.hwnd
        for order in acts[len(self.begun) :]:
            if self.begun and self.begun[-1][1] or not self.may_begin(order, order is acts[-1]):
                break
            self.t.orders = acts
            if order.verb not in INKS:
                self.emit("trace", stage="early", verb=order.verb)
            self.begun.append([order, self.one(order)])
        if len(self.begun) == len(acts) and not (self.begun and self.begun[-1][1]):
            try:
                self.stream(rest)
            except _Unexpected:
                self.flow = None  # it is typed when all of it is there
        if not self.begun and not self.ahead_of_it and acts and acts[0].verb in ("click", "double", "right"):
            self.set_out(acts[0])

    def set_out(self, order):
        """Only the pointer: the click itself waits until all of the answer is there."""
        from . import winutil as wu

        win, rows, view = self.asking
        self.ahead_of_it = True
        try:
            if order.at:
                if not view:
                    return
                x, y = (round(edge + pixel / view[1]) for edge, pixel in zip(win.rect, order.at))
            else:
                row = meant(order, public(rows))
                if not row:
                    return
                x, y, w, h = row["rect"]
                x, y = (
                    (max(x, win.rect[0]) + min(x + w, win.rect[2])) // 2,
                    (max(y, win.rect[1]) + min(y + h, win.rect[3])) // 2,
                )
            front = wu.foreground()
            if front and front.hwnd == win.hwnd and wu.part_of(wu.window_at(x, y), front):
                self.emit("trace", stage="ahead", verb=order.verb)
                self.hand((x, y), "ahead")
        except OSError:
            return

    def may_begin(self, order, last):
        """Whether this line can be carried out before the whole answer is there: it sends, ends and deletes nothing, nobody has to be asked, and no line behind it can change it."""
        verb = order.verb
        if verb in ("write", "draw"):
            return not (last and verb == "write")  # a text may go on in the next line
        if verb == "fast":
            return bool((order.look or {}).get("closed") or (order.look or {}).get("again")) and not (
                self.sought or self.bare or self.asks_first
            )
        if (
            self.trouble
            or self.sought
            or self.bare
            or self.asks_first
            or verb not in ("click", "double", "hover", "scroll", "press", "open")
        ):
            return False
        if verb == "press":
            return bool(PLAIN.fullmatch(order.text)) and order.name != "ask"
        if verb == "open":
            return self.easy(order.text)
        if verb == "scroll":
            return True
        if verb == "hover" and last:
            return False  # the line behind it says whether something shall open there, or only the keys go there
        if order.at:
            return (
                bool(self.t.view) and not self.shuts(order) and not (COMMIT.match(order.name) or self.risky(order.name))
            )
        row = meant(order, self.t.listing)
        return (
            bool(row)
            and not self.shuts(order)
            and not row.get("small")
            and not (COMMIT.match(row["title"]) or CLOSES.search(row["title"]) or self.risky(row["title"], row))
        )

    def easy(self, name):
        """Whether this opens without a question to anybody: a window that is there, an app that is known, a site that the user or everybody knows."""
        from . import launcher as L

        if SHELL.fullmatch(name.strip()) or re.search(r"\[?link \d+\]?", name, re.I):
            return False
        if url := self.address(name):
            host = self.host(url)
            return bool(self.known_site(host) or self.spoken(host) or named(host, self.task))
        return bool(self.opened(name) or L.resolve_app(name) and not L.closed_app(name))

    def stream(self, rest):
        """A long text for a note, or for the place with the cursor, is typed while the model still writes it."""
        kind = re.fullmatch(r"\s*(note|type)\s*:\s*([^\s\"].*)", rest, re.I | re.S)
        if not kind or self.trouble or self.sought or self.bare and kind[1].lower() == "type":
            return
        raw = kind[2]
        if "[" in raw and "]" not in raw[raw.rindex("[") :]:
            raw = raw[: raw.rindex("[")]  # the mark of a link is not complete yet
        ready = plain(self.with_links(re.sub(r"\\+$", "", raw).replace("\\n", "\n").replace('\\"', '"')))
        ready = ready[
            : max(ready.rfind(" "), ready.rfind("\n"), 0)
        ].rstrip()  # whole words, and no blank that may turn out to be the end of a line
        if len(ready) < (80 if not self.flow else len(self.flow.sent) + 40):
            return
        if not self.flow:
            if kind[1].lower() == "type":
                what, place = self.focused(0.3)
                if what != "field" or theirs(place) or SEEKS.search(place) or self.calculator() or self.strayed("type"):
                    return
                win = self.t.win
            else:
                win = self.page()
                self.expected = win.hwnd
            self.flow = SimpleNamespace(
                kind=kind[1].lower(), win=win, sent="", newline=(0x10, 0x0D) if kind[1].lower() == "type" else (0x0D,)
            )
            self.emit("trace", stage="early", verb=self.flow.kind)
        self._guard_fg(self.flow.win.hwnd)
        self.put(self.flow.win, ready[len(self.flow.sent) :], self.flow.newline)
        self.flow.sent = ready

    def streamed(self, kind, text):
        """What is left to type of a text that has been typed as it came. None when nothing of it is there yet."""
        flow, self.flow = self.flow, None
        return (
            (flow.win, text[len(flow.sent) :], flow.newline)
            if flow and flow.kind == kind and text.startswith(flow.sent)
            else None
        )

    def lying_on_top(self, win, view):
        """The small windows, in words: what they are called and where they lie."""
        k = view[1] if view else 1.0
        return (
            [
                f'a small window "{w.title[:50]}" ({self.name(w)}), at {round((w.rect[0] - win.rect[0]) * k)},{round((w.rect[1] - win.rect[1]) * k)} to {round((w.rect[2] - win.rect[0]) * k)},{round((w.rect[3] - win.rect[1]) * k)}'
                for w in self.small
            ]
            if win.hwnd
            else []
        )

    def behind(self, order):
        """The line that follows this one, None when it is the last, or not written yet."""
        at = next((n for n, one in enumerate(self.t.orders) if one is order), len(self.t.orders))
        return next((one for one in self.t.orders[at + 1 :] if one.verb not in ("now", "say", "keep", "odd")), None)

    def did(self):
        self.answer = self.earlier = None  # what was asked before is about another screen
        super().did()

    @staticmethod
    def playing():
        """What is heard from this PC, in every app."""
        from . import nowplaying

        try:
            known = [
                one for one in nowplaying.sessions() if one["title"].strip() and one["state"] in ("Playing", "Paused")
            ]
        except OSError:
            return ""
        return "; ".join(
            f'"{one["title"].strip()[:80]}"'
            + (f" by {one['artist'].strip()[:40]}" if one["artist"].strip() else "")
            + f" is {one['state'].lower()}"
            for one in known[:2]
        )

    # ---- while the user speaks
    def _check(self):
        """Before everything that is done. Nothing is done while the user speaks, and nothing old once they have spoken."""
        from .router import _Stopped

        if self.real():
            raise _Stopped()
        ear = self.ear
        if ear.talking and not ear.words:
            began = time.monotonic()
            while ear.talking and not ear.words:
                if self.real():
                    raise _Stopped()
                if time.monotonic() - began > (
                    SPEECH if ear.speaking else self.patience
                ):  # no words come of it. It goes on, but only after a new look
                    ear.talking, self.patience = False, max(1.0, self.patience / 2)
                    raise Heard()
                ear.wait(0.05)
        if ear.words or getattr(ear, "secrets", None):
            raise Heard()

    def halted(self):
        """For a click on its way."""
        if self.ear.talking or self.ear.words or getattr(self.ear, "secrets", None):
            self.broke = True
        return self.broke or self.real()

    def held(self, act):
        """A click that is on its way ends when the user begins to speak. When no words come of that it is done after all, and checked anew from the start."""
        while True:
            self.broke, self.stopped = False, self.halted
            try:
                good = act()
            finally:
                self.stopped = self.real
            if good or not self.broke:
                return good
            self._check()

    def wished(self, name, row=None):
        """Whether the user asked for what this button does. Then it is pressed at once, without another question."""
        text = f"{name} {self.said(row)}" if row and self.loses(name, row) else name
        kind = next((kind for words, kind in ACT if re.search(rf"\b(?:{words})\b", text, re.I)), "change")
        words = re.sub(r"(?m)^You asked: .*$", "", self.task)
        return bool(re.search(rf"\b(?:{ASKED[kind]})", words, re.I))

    def wants(self, name, row=None):
        """No word of the user names what this button does. Whether they want it all the same is told by somebody who understands them, not by a
        list of words: who asks for a new game also wants the button that warns about the old one."""
        beside = self.said(row) if row else ""
        key = name, beside, self.task
        if key not in self.judged:
            self.asks += 1
            words = (
                f'The user said: {self.task}\nThe button: "{name[:120]}"'
                + (f'\nBeside it stands: "{beside}"' if beside else "")
                + f'\nIn: {self.name(self.t.win)}, window "{self.t.win.title[:80]}"'
            )
            self.judged[key] = self.ask(words, use="wish", jpeg=None, effort="none").strip().lower().startswith("yes")
            self.emit("trace", stage="wish", code="yes" if self.judged[key] else "no")
        return self.judged[key]

    def decide(self, doing, how, name, row, twice, no):
        """Sending, posting, paying, deleting: done at once when the user asked for it. With the setting “ask first” they are asked each time."""
        if self.asks_first:
            return super().decide(doing, how, name, row, twice, no)
        goes = SEND.search(name) or how.endswith(" in")
        if goes and (wrong := self.wrong_chat() or self.nothing_to_send()):
            self.tell(f"{doing}: refused, {wrong}", False)
            return AGAIN
        if goes and DRAFT.search(self.task):
            self.tell(f"{doing}: refused, the user wants a draft. Leave the text there and write done", False)
            return AGAIN
        # Only what goes to somebody: Enter in the field of a chat, or its button. “Send OTP” is something else
        written = (
            how.endswith(" in")
            or re.fullmatch(r"\W*(?:send|reply|senden|envoyer|enviar)(?: (?:message|now|reply))?\W*", name, re.I)
            and any(MESSAGE.search(field) for field in self.typed)
        )
        if goes and written and not self.told_to_send():
            self.held_back += 1
            if self.held_back > 1:
                text = next(iter(self.typed.values()), "")
                return dict(status="asked", summary=f"Shall I send “{text[:160]}”?" if text else "Shall I send it?")
            self.story.append(
                f"{doing}: not sent. The user did not ask to send anything, they said: “{self.words()}”. When that is a command or the name of an app that was heard wrongly, take the text out of the field and do that. "
                "When it is meant for this chat, leave it in the field, write done, and say that it is typed and that “send it” sends it"
            )
            return AGAIN
        if not (goes and how.endswith(" in") or self.wished(name, row) or self.wants(name, row)):
            self.unasked[name] = self.unasked.get(name, 0) + 1
            if (
                self.unasked[name] > 1
            ):  # it is needed for the task: then the user decides, and nobody tries it a third time
                beside = self.said(row) if row else ""
                return dict(
                    status="asked",
                    summary=f"Shall I press “{name[:60]}”?" + (f" It says: {beside[:160]}" if beside else ""),
                )
            self.tell(
                f"{doing}: refused, the user did not ask for that. When the task cannot go on without it, write ask",
                False,
            )
            return AGAIN
        self.sent_at = len(self.lately) if goes else self.sent_at
        self.countdown(
            name if goes else f"{name} {self.said(row)}" if row else name,
            row or next((r for r in self.t.rows if r["title"][:60] == name[:60]), None),
        )
        self.t.agreed = doing
        self.story.append(f"{doing}: it was about to be done")
        self.progress()
        return None

    def told_to_send(self):
        """Whether the user wants that something goes out to somebody: with a word like tell, send or ask, or with a yes to that question. Once something was sent, only what they have said since then counts:
        a command that was heard wrongly must never go to somebody as one more message."""
        from .mind import agreed, bare

        later = self.lately[self.sent_at :] if self.sent_at is not None else []
        words = "\n".join(later) or re.sub(
            r"(?m)^(?:You asked: .*$|The user answered:|Then the user said:)", "", self.task
        )
        if re.search(rf"\b(?:{ASKED['send']})", words, re.I) or GOES_OUT.search(words):
            return True
        asked = re.findall(r"(?m)^You asked: (.+)$", self.task)
        if asked and re.search(r"\b(?:send|reply|post|message)\b", asked[-1], re.I) and agreed(bare(self.words())):
            return True
        return (
            bool(re.search(r"[^\W\d_a-zA-ZÀ-ž]", words)) and not SPEAKS.search(words) and self.wants("Send")
        )  # a language whose words are not known here

    def countdown(self, name, row=None):
        """The ring beside the button: this is about to be sent. It goes out by itself. Whoever speaks meanwhile stops it."""
        kind = next(
            (kind for words, kind in ACT if re.search(rf"\b(?:{words})\b", name, re.I)),
            "send" if SEND.search(name) or row and row["kind"] in FIELDS else "",
        )
        words = (
            dict(send="Sending now", post="Posting now", pay="Paying now", delete="Deleting now").get(kind)
            if name != "Run"
            else "Running now"
        )
        if not words:
            return
        x, y, w, h = row["rect"] if row else (0, 0, 0, 0)
        self.emit(
            "ring",
            text=words,
            seconds=SENDING,
            **(dict(x=x + (min(w, 120) // 2 if row["kind"] not in FIELDS else w - 40), y=y + h // 2) if row else {}),
        )
        try:
            end = time.monotonic() + SENDING
            while time.monotonic() < end:
                self._check()
                time.sleep(0.03)
        except BaseException:
            self.emit("ring", over=True)
            raise

    def allowed(self, what):
        if not self.asks_first:
            if self.wished(what) or self.wants(what):
                self.countdown(what)
                return True
            self.unwished = what
            return False
        good = super().allowed(what)
        if not good:  # “no, to Priya”: these words are more than a no
            end = time.monotonic() + 0.5
            while not self.ear.words and time.monotonic() < end:
                self.ear.wait(0.05)
            if self.ear.words:
                self.story.append(
                    f'The user was asked: "{what[:240]}", and did not agree. So never do exactly that. What was typed for it may still be there'
                )
            self._check()
        return good

    # ---- looking
    # ---- the taskbar and the tray
    @staticmethod
    def hides():
        from . import winutil as wu

        try:
            return wu.taskbar()[2]
        except OSError:
            return False

    def shell(self):
        """The taskbar or the hidden icons, while a task works there. None as soon as something else is in front."""
        from . import winutil as wu

        if not self.bar:
            return None
        for kind in TRAYS:
            hwnd = wu.user32.FindWindowW(kind, None)
            if hwnd and wu.user32.IsWindowVisible(hwnd) and (win := wu.info(hwnd)) and win.rect[2] - win.rect[0] > 30:
                front = wu.foreground()
                return win if front and front.hwnd == win.hwnd or wu.focus(win.hwnd, timeout=0.6) else None
        front = wu.foreground()
        return front if front and front.cls in BARS else None

    def taskbar(self, tray=False):
        """Bring it up as a person does: the pointer goes to its edge of the screen, and it slides out. For the tray to its right end."""
        from . import winutil as wu

        bar, edge, hides = wu.taskbar()
        front = wu.foreground()
        if not bar:
            return "", False
        l, t, r, b = wu.monitor_rect_for(bar.hwnd)
        if wu.shell_over():
            wu.key_tap(0x1B)  # the task view or Start lies over it
            time.sleep(0.15)

        def away(win):  # only a line of it is left on the screen
            return win.rect[1] > b - 12 or win.rect[3] < t + 12 or win.rect[0] > r - 12 or win.rect[2] < l + 12

        along = (r - 150 if tray else (l + r) // 2) if edge in (1, 3) else (b - 150 if tray else (t + b) // 2)
        point = {0: (l, along), 1: (along, t), 2: (r - 1, along)}.get(edge, (along, b - 1))
        up = False
        if (
            hides and not tray
        ):  # the key of Windows for its first button brings it up at once, without a way over the whole screen
            self._chord(0x5B, ord("T"))
            end = time.monotonic() + 0.6
            while (
                not (
                    up := bool(
                        (now := wu.info(bar.hwnd)) and not away(now) and (at := wu.foreground()) and at.cls in BARS
                    )
                )
                and time.monotonic() < end
            ):
                self._check()
                time.sleep(0.02)
        if not up and not self.held(lambda: self.hand(point, "hover")):
            return "", False
        end = time.monotonic() + 1.6
        while (now := wu.info(bar.hwnd)) and away(now) and time.monotonic() < end:
            self._check()
            time.sleep(0.03)
        if not wu.focus(bar.hwnd, timeout=1.2):  # it stays while it has the keyboard, wherever the pointer goes
            return "", False
        if not self.bar or front and front.cls not in BARS and front.cls not in TRAYS:
            self.bar = front.hwnd if front and front.cls not in BARS and front.cls not in TRAYS else -1
        last, end = None, time.monotonic() + 0.8
        while (now := wu.info(bar.hwnd)) and (away(now) or now.rect != last) and time.monotonic() < end:
            last = now.rect
            time.sleep(0.05)
        if not tray:
            return "the taskbar is in front", True
        rows = self.read(now or bar)
        if one := next((row for row in rows if HIDDEN_ICONS.search(row["title"])), None):
            x, y, w, h = one["rect"]
            self.held(lambda: self.tap(now, (x + w // 2, y + h // 2))["ok"])
        else:  # in a language that is not known here: the key of Windows for its first icon, then enter
            self._chord(0x5B, ord("B"))
            time.sleep(0.15)
            wu.key_tap(0x0D)
        end = time.monotonic() + 1.5
        while time.monotonic() < end:
            self._check()
            if (seen := self.shell()) and seen.cls in TRAYS:
                time.sleep(0.15)
                return "the hidden icons of the tray are in front", True
            time.sleep(0.05)
        return "the taskbar is in front, with the icons of the tray at its right end", True

    def leave(self):
        """The task is over: the taskbar goes, and the window from before is in front again."""
        from . import winutil as wu

        if self.shell() and not self.real():
            if self.shell().cls in TRAYS:
                wu.key_tap(0x1B)
            from .window_actions import app_windows

            back = (
                self.bar
                if self.bar > 0 and wu.user32.IsWindow(self.bar)
                else next((w.hwnd for w in app_windows(self.ui_pid) if not wu.user32.IsIconic(w.hwnd)), 0)
            )
            if back:
                wu.focus(back, timeout=0.8)
        self.bar = 0

    def name(self, win):
        return (
            "the taskbar of Windows"
            if win.cls in BARS
            else "the hidden icons of the tray"
            if win.cls in TRAYS
            else super().name(win)
        )

    def window(self, tries=5):
        from . import winutil as wu

        if win := self.shell():
            return win
        self.bar = 0
        if tries == 5:
            self.under_small()
            if (
                (over := wu.foreground()) and wu._cloaked(over.hwnd) and (wu.shell_over() or over.exe == "explorer.exe")
            ):  # a list of the taskbar that is gone holds the keyboard
                from . import switching

                if back := switching.before(self.ui_pid):
                    wu.focus(back.hwnd, timeout=0.8)
        if (
            tries == 5
            and (win := wu.foreground())
            and win.pid != self.ui_pid
            and win.cls in ("Progman", "WorkerW", "Shell_TrayWnd")
        ):
            tries = 1 if self.count else 0  # it stays like that: no use in waiting long
        return super().window(tries)

    def under_small(self):
        from . import window_actions as WA

        WA.under_small(self.ui_pid)

    def sealed(self, win, rows):
        """The password fields of this window, as lines of the list. Asked only where something is filled in or signed in to."""
        from . import uia

        if not (
            any(r["kind"] in FIELDS for r in rows)
            or SEALS.search(win.title)
            or any(SEALS.search(r["title"]) for r in rows)
        ):
            return []
        key, clock = (win.hwnd, tuple(r["title"] for r in rows)), time.monotonic()
        if self.seals[0] != key or clock - self.seals[1] > 1:
            try:
                found = [
                    dict(r, above="", more=[], id="", help="", title=r["title"] or "password") for r in uia.sealed(win)
                ]
            except (OSError, ValueError):
                found = []
            self.seals = key, clock, found
        return self.seals[2]

    def with_seals(self, win, rows):
        """The list with its password fields, each where it stands. What is in the other fields of such a page is nobody's business either."""
        found = self.sealed(win, rows)
        if not found:
            return rows
        rows = [dict(r, locked=True) for r in rows]
        for one in found:
            place = next(
                (
                    n
                    for n, r in enumerate(rows)
                    if r["kind"] != TAB
                    and not r.get("small")
                    and (r["rect"][1] // 8, r["rect"][0]) > (one["rect"][1] // 8, one["rect"][0])
                ),
                len(rows),
            )
            rows.insert(place, one)
        return rows

    def read(self, win):
        """The controls of a window. Of a browser also whether its page is still coming: then its button to refresh is one to stop."""
        from . import uia, winutil as wu

        whole = bool(self.level or TOOLBAR.search(self.task))
        self.loading = False

        def controls(window, browser):
            for _ in range(2):  # a list or menu that is just closing may leave the first question without an answer
                try:
                    found = uia.on_screen(window, states=True)
                    self.loading = (
                        self.loading
                        or browser
                        and any(
                            e["kind"] == BUTTON
                            and str(e.get("id") or "").startswith("view_")
                            and re.match(r"Stop\b", e["title"])
                            for e in found[:60]
                        )
                    )
                    if browser and window.hwnd == win.hwnd:
                        self.sheet = max(
                            (e["rect"] for e in found if e["kind"] == DOC), key=lambda r: r[2] * r[3], default=None
                        )
                    return shortlist(found, window.rect, browser, whole)
                except (OSError, ValueError):
                    pass
            return []

        small = [w for w in wu.popups(win) if w.cls not in BARS]  # the taskbar belongs to the same program as the tray
        above, self.strip = [], None
        for one in small:
            found = controls(one, False)
            if (
                win.exe in BROWSERS
                and found
                and all(r["kind"] == TEXT and ADDRESS.fullmatch(r["title"]) for r in found)
            ):
                self.strip = one.rect  # where the link under the pointer leads. That comes and goes with the pointer, and says nothing about the page
            else:
                above += found
        rows = together(controls(win, win.exe in BROWSERS), above)
        if win.exe in wu.SHELL_EXES or getattr(win, "cls", "") == "ConsoleWindowClass":
            rows = self.with_console(win, rows)
        self.small = (
            []
            if win.cls in BARS or win.cls in TRAYS
            else [w for w in wu.floats(win, self.ui_pid) if not wu.protected_reason(w)][:3]
        )
        for one in self.small:  # its buttons can be used without looking for them
            rows += [dict(r, small=one.hwnd) for r in shortlist_of(one) if r["title"]][:12]
        return self.with_seals(win, rows)

    def with_console(self, win, rows):
        """A terminal: the place for the commands is in the list, with what stands there now. That is no name of a control, so nobody would see it else."""
        from . import research, uia

        try:
            pane = uia.console(win)
        except (OSError, ValueError):
            pane = None
        if not pane:
            return rows
        text = "\n".join(line.rstrip() for line in without_codes(research.safe(pane[1]).splitlines())).strip("\n")
        if len(text) > 850:
            text = "…\n" + text[-850:].partition("\n")[2]
        return [
            *(r for r in rows if r["rect"] != pane[0]),
            dict(
                title="command line",
                kind=DOC,
                rect=pane[0],
                enabled=True,
                selected=False,
                value=text,
                above="",
                more=[],
                id="",
                help="",
                console=True,
            ),
        ]

    def look(self, first=False):
        """(window, its controls). Reading them takes a tenth of a second. When the picture stood still meanwhile, they belong to it."""
        from .router import _Unexpected

        kept, self.kept = getattr(self, "kept", None), None
        if kept and not self.patient and time.monotonic() - kept[0] < 0.15:
            if self.shot is None:
                self.shot = glance(kept[1].rect)
            return kept[1:]  # it was just seen holding still
        built, self.patient = not self.patient, False  # a page that was just opened gets more time
        began, last, since = time.monotonic(), None, 0.0
        core, held, wait = (
            None,
            0.0,
            0.4 if self.turns else 0.15,
        )  # the user has had the first screen before them for a while
        end = began + (1.2 if built else 4.0)
        try:
            while True:
                self._check()
                win = self.window()
                old = glance(win.rect)
                rows = self.read(win)
                new, now, clock = glance(win.rect), self.sign(win, rows), time.monotonic()
                if (keys := pressable(rows)) != core:
                    core, held = keys, clock
                calm = (
                    self.following or not differs(old, new) or clock - held > wait
                )  # a film moves all the time, and its clock runs
                if now != last:
                    last, since = now, clock
                things = sum(r["kind"] in PRESS for r in rows if r["kind"] != TAB)
                ready = (
                    things >= 3 or clock - since > 0.25
                    if built
                    else (new is None or not empty(new))
                    and (things >= 3 and (not self.loading or things > 12) or clock - since > 1.5)
                )
                if calm and ready or clock > end:
                    break
                time.sleep(0.03)
        except _Unexpected as problem:
            if self.count and (getattr(problem, "sign_in", False) or "does not answer" in str(problem)):
                raise  # the way led to a sign-in page, or the app hangs: the user has to know
            self.bare, self.shot = (
                "it is a sign-in page, and that is for the user alone"
                if getattr(problem, "sign_in", False)
                else self.reason(str(problem)),
                None,
            )
            return NOTHING, []
        self.bare, self.shot, self.following = "", new, False
        return win, rows

    def reason(self, problem):
        from . import winutil as wu

        win = wu.foreground()
        if wu.liftable(win):
            return f"{self.name(win)} is closed to you until the user allows it. When the task needs it, write allow"
        if not win or win.cls in ("Progman", "WorkerW", "Shell_TrayWnd"):
            return "there is only the desktop"
        return problem

    def still(self, win):
        """Whether the picture moves by itself, seen from what was looked at a moment ago."""
        new = glance(win.rect) if win.hwnd else None
        self.restless = differs(self.shot, new)
        self.shot = new

    def scene(self):
        """The number of this picture among those of the task. None when it moves by itself."""
        if self.shot is None or self.restless:
            return None
        for n, shot in self.scenes:
            if not differs(shot, self.shot):
                return n
        n = self.scenes[-1][0] + 1 if self.scenes else 0
        self.scenes = [*self.scenes, (n, self.shot)][-60:]
        return n

    def picture(self, win, rows):
        view = super().picture(win, rows) if self.sight != "none" else None
        self.size = None
        if view:
            from PIL import Image

            self.size = Image.open(io.BytesIO(view[0])).size
        return view

    def belongs(self, win):
        """Whatever is in front is looked at. That it came by itself is told, so that nobody takes it for a result."""
        if not win.hwnd or win.cls in BARS or win.cls in TRAYS:
            return True
        name = self.name(win)
        if self.ahead and win.hwnd != self.ahead and self.count == self.counted:
            self.story.append(f'"{win.title[:60] or name}" came to the front by itself')
        self.ahead, self.counted = win.hwnd, self.count
        self.been.pop(name, None)
        self.been[name] = win.hwnd  # the last one is the one that is worked in
        if win.exe in BROWSERS and win.hwnd not in self.first:
            self.first[win.hwnd] = []  # they are read while the model thinks
            threading.Thread(target=lambda: self.first.__setitem__(win.hwnd, self.tabs(win)), daemon=True).start()
        return True

    @staticmethod
    def window_of(hwnd):
        """This window as it is now. None when it is closed."""
        from . import winutil as wu

        return next((w for w in wu.top_windows() if w.hwnd == hwnd), None)

    def windows(self):
        """Those that were there before this task."""
        from . import winutil as wu

        return {w.hwnd for w in wu.top_windows()}

    @staticmethod
    def tabs(win):
        """[(title, whether it is the one in front)]"""
        from . import browser_actions

        try:
            return [(title, front) for title, _, front in browser_actions.tabs(win)]
        except (OSError, ValueError, TimeoutError):
            return []

    # ---- what an action did
    def before_it(self, win, rect=None):
        """Remember how the window looks, right before something is done in it."""
        self.shot0, self.under = glance(win.rect), None
        if rect and rect[2] * rect[3] < 0.04 * max(1, win.rect[2] - win.rect[0]) * max(
            1, win.rect[3] - win.rect[1]
        ):  # a button lights up under the pointer. That says nothing
            self.under = self.in_small(win, rect)

    @staticmethod
    def in_small(win, rect):
        """A part of the window (left, top, wide, high), with a little around it, in the small pictures."""
        left, top, right, bottom = win.rect
        wide, high = max(1, right - left), max(1, bottom - top)
        return (
            (rect[0] - left - 8) * SMALL[0] / wide,
            (rect[1] - top - 8) * SMALL[1] / high,
            (rect[0] - left + rect[2] + 8) * SMALL[0] / wide,
            (rect[1] - top + rect[3] + 8) * SMALL[1] / high,
        )

    @staticmethod
    def arrived(before, now):
        """After a link: whether another page is there, and not only a line that lights up under the pointer. Pages that load the next one by themselves
        leave the old one standing for a moment, and whoever takes that for the answer presses the link once more."""

        def names(sign):
            return Counter((re.sub(r"\d+", "", title), kind) for title, kind, *_ in sign[2])

        return (
            now is None
            or now[0] != before[0]
            or re.sub(r"\d+", "", now[1]) != re.sub(r"\d+", "", before[1])
            or names(now) != names(before)
        )

    def elsewhere(self, win, url):
        """Whether this address is another page than the one that is open."""

        def bare(text):
            return (
                re.sub(r"^(?:https?://)?(?:www\.)?", "", str(text or ""), flags=re.I)
                .partition("#")[0]
                .rstrip("/")
                .casefold()
            )

        return bare(url) != bare(self.page_address(win))

    def changed(self, before, timeout=1.2):
        """True once the window shows something else than `before`, and stands still. What only the picture tells counts too."""
        from .router import _Unexpected

        began, last, since = time.monotonic(), None, 0.0
        end = began + timeout
        old = (
            None if self.restless or self.t.agreed else self.shot0
        )  # what cannot be taken back needs a better proof than a picture that moved
        self.pictured = False
        while True:
            self._check()
            rows, now, a, new = [], None, None, None
            try:
                win = self.window()
                a = glance(win.rect)
                rows = self.read(win)
                now, new = self.sign(win, rows), glance(win.rect)
            except _Unexpected as problem:
                if getattr(problem, "sign_in", False) or "does not answer" in str(problem):
                    raise
                self.kept = None
                return True  # it is gone, and no other window is in front
            except OSError:
                pass
            clock, told = time.monotonic(), now != before
            coming_up = self.led and clock - began < LEADS - 0.5  # a link was followed: only another page counts
            told = told and not (coming_up and not self.arrived(before, now))
            seen = (
                not told
                and not coming_up
                and old is not None
                and new is not None
                and win.hwnd == before[0]
                and differs(
                    old,
                    new,
                    self.under,
                    self.strip
                    and self.in_small(
                        win,
                        (self.strip[0], self.strip[1], self.strip[2] - self.strip[0], self.strip[3] - self.strip[1]),
                    ),
                )
            )
            if told or seen:
                since = since or clock
            elif self.loading:
                end = min(began + 8, max(end, clock + 0.4))  # the page is on its way: that is no “nothing happened”
            calm = now is not None and (not differs(a, new) or now == last)
            coming = self.loading and since and clock - since < 1.5
            # The names of a page may come a moment after its picture. A game has none.
            if (
                told
                and calm
                and not coming
                or seen
                and calm
                and (self.quick or clock - since > 0.25)
                or clock > end + (0.8 if told or seen else 0)
            ):
                if rows and calm:
                    self.kept, self.shot = (clock, win, rows), new
                self.pictured = seen
                return told or seen
            last = now
            time.sleep(0.02)

    def effect(self, before, timeout=1.2, takes=True):
        if self.hurry:  # the next place is of the same picture, and it is compared with that before it is touched
            self.loose = ""
            time.sleep(0.03)
            self.good += 1
            self.t.did.append("done")
            return "done, and the next one right after it"
        loose, self.loose = self.loose, ""
        self.quick = loose == "key"
        what = super().effect(
            before, LEADS if self.led else 0.3 if loose and self.restless else 0.7 if loose == "key" else timeout, takes
        )
        self.led = False
        if self.bare:
            what = "it is gone, and nothing else is in front"
        elif what == MOVED and self.pictured:
            what = "the picture changed"
        elif not what and loose and self.restless:
            what = "the picture moves all the time, so look there whether it helped"
        from . import winutil as wu

        front = wu.foreground()
        self.expect = front.hwnd if front else 0
        self.quick = False
        self.good += bool(what)
        self.t.did.append(what)
        return what

    # ---- one answer
    def carry(self, orders, win, rows, view=None):
        """Do the lines of one answer. A result, or None: look again and ask for more."""
        begun, self.begun = self.begun, []
        if begun:
            self.t.orders, self.t.whole = orders, True
        else:
            self.t = SimpleNamespace(
                win=win,
                rows=rows,
                listing=public(rows),
                view=view,
                orders=orders,
                moved=False,
                still=False,
                agreed="",
                sure=True,
                did=[],
                typed=[],
                whole=True,
            )
            self.expect = win.hwnd
        self.back_to, self.late = self.late, None
        if self.back_to and not any(order.verb == "none" for order in orders):
            self.emit("heeded", ok=True, code="used")
        if not begun:
            self.stroke = None
        for order in orders:
            if begun and order.verb not in ("now", "odd"):
                first, ends = begun.pop(0)
                if (order.verb, order.name, order.text, order.at, order.points) != (
                    first.verb,
                    first.name,
                    first.text,
                    first.at,
                    first.points,
                ):
                    self.story.append("The rest of your answer did not fit to its beginning. Look how it is now")
                    return None
                outcome = ends.go(order) if isinstance(ends, Later) else ends
            else:
                self._check()
                if self.bare and order.verb not in AWAY:
                    self.tell(f"{order.verb}: not done, because {self.bare}. Open what the task needs", False)
                    return None
                outcome = self.one(order)
            if outcome:
                if outcome == AGAIN:
                    self.left_out(order)
                return None if outcome == AGAIN else outcome
        return None

    def left_out(self, order):
        """The lines behind this one were not carried out, because the screen had to be looked at first. When the model does not learn that, it takes
        them for done, or writes the same again and again."""
        at = next((n for n, one in enumerate(self.t.orders) if one is order), len(self.t.orders))
        rest = [one for one in self.t.orders[at + 1 :] if one.verb in DOES]
        if rest:
            self.story.append(
                "Not carried out, because the screen had to be looked at first: "
                + "; ".join(self.line(one) for one in rest[:5])
                + ("; and more" if len(rest) > 5 else "")
            )

    @staticmethod
    def line(order):
        """An order as the model has written it, in short."""
        verb = {"here": "type", "noteadd": "note add"}.get(order.verb, order.verb)
        what = order.name or (f"at {round(order.at[0])},{round(order.at[1])}" if order.at else "")
        return " ".join(f"{verb} {what}".split())[:60] + (
            f": {order.text[:40]}"
            if order.text and verb in ("type", "add", "note", "note add", "pick")
            else f" {order.text[:40]}"
            if order.text and not what
            else ""
        )

    def one(self, order):
        """Carry out one line. None: the next one may follow. AGAIN: the screen has to be looked at first. Or the result of the task."""
        from . import winutil as wu
        from .router import _Unexpected

        count, sure, began, told_, trouble = self.count, self.t.sure, time.monotonic(), len(self.story), self.trouble
        after = self.behind(order) if order.verb in ("click", "drag") and order.at and not order.points else None
        self.serial = self.hurry  # one more of the same picture
        self.hurry = bool(after and after.verb in ("click", "drag") and after.at and not after.points)
        if order.verb != "drag":
            self.stroke = None
        try:
            outcome = getattr(self, "on_" + order.verb)(order)
        except _Unexpected as problem:
            if getattr(problem, "sign_in", False) or "does not answer" in str(problem):
                raise
            wu.release_modifiers()
            self.tell(f"{order.verb}: not done, {problem}", False)
            return AGAIN  # it looks again, and finds another way
        except Later as later:
            outcome = later
        if order.verb not in ("now", "keep", "say", "done"):
            line = self.story[-1] if len(self.story) > told_ else ""
            ends = (
                (order.points[0], order.points[-1])
                if order.points
                else (order.at, order.to.at)
                if order.verb == "drag" and order.at and order.to and order.to.at
                else (order.at, None)
            )
            self.emit(
                "trace",
                stage="step",
                verb=order.verb,
                ms=round((time.monotonic() - began) * 1000),
                code=next((code for words, code in CODES if words.search(line)), "ok"),
                **{key: ",".join(str(round(v)) for v in at) for key, at in zip(("start", "target"), ends) if at},
            )
        if self.unwished:
            self.tell(
                f"{self.unwished[:120]}: not done, the user did not ask for that. When the task cannot go on without it, write ask",
                False,
            )
            self.unwished, outcome = "", AGAIN
        self.deeds += order.verb in DEEDS and outcome != AGAIN
        if order.verb in DOES:
            line = self.story[-1] if self.trouble > trouble and len(self.story) > told_ else ""
            self.failed = (
                "" if re.search(r"nothing (?:on the screen )?changed|this is the end of it", line) else line
            )  # they may be there already
        if order.verb == "click":
            self.cursor = order.name
        if (
            self.count > count
            and order.verb in ("click", "double", "press")
            and LOSES.search(order.name or order.text.partition(" x")[0])
        ):
            self.shutting = True
        if self.count > count and order.verb != "fast" and self.way is not None:
            self.way = (
                [*self.way, tuple(self.mine)]
                if order.verb == "click" and self.mine and len(self.way) < 4 and not order.text
                else None
            )
        if self.count > count:
            self.t.sure = (
                sure
                and order.verb in ("open", "search", "note", "noteadd", "close", "chess", "minimize", "others")
                and outcome != AGAIN
            )
            self.weighty = self.weighty or self.weighs(order)
        return outcome

    def weighs(self, order):
        """Whether this changed something of the user's: a text, a form, a file. A search or a move in a game did not."""
        if order.verb in ("type", "add", "here"):
            return not SEEKS.search(order.name or self.cursor)
        if order.verb == "press":
            return order.text.partition(" x")[0] in WEIGHS
        return (
            order.verb in ("pick", "drag")
            and not order.at
            or order.verb in ("click", "double")
            and bool(COMMIT.match(order.name) or strong(order.name))
        )

    def then(self, order, sure):
        """After something that Windows itself confirms, “done” may follow in the same answer. Anything else needs the new screen."""
        if not self.t.whole:
            raise Later(lambda order: self.then(order, sure))
        rest = self.t.orders[next(n for n, one in enumerate(self.t.orders) if one is order) + 1 :]
        return (
            None
            if sure
            and rest
            and all(
                one.verb
                in (
                    "done",
                    "keep",
                    "keeplink",
                    "say",
                    "volume",
                    "media",
                    "note",
                    "noteadd",
                    "remember",
                    "learn",
                    "forget",
                    "always",
                )
                for one in rest
            )
            else AGAIN
        )

    def strayed(self, doing):
        """Another window came up by itself: a key or a text would go there."""
        from . import winutil as wu

        front = wu.foreground()
        if not self.expect or front and front.hwnd == self.expect:
            return False
        self.story.append(f"{doing}: not done, another window had come up")
        return True

    def unread(self, claim):
        """An answer with times or numbers after something was looked up, that no page was read for. It is sent back once: such a page has the same
        thing for many teams, days and countries, and a glance at its list mixes them up."""
        if self.checked or self.t.moved or self.t.agreed or self.entered or not self.looked_up or not claim:
            return False
        known = " ".join(
            [
                self.task,
                self.context,
                *self.facts,
                *self.story,
                *(f"{r['title']} {r.get('value') or ''}" for r in self.t.rows),
            ]
        )
        strange = sorted(set(numbers(claim)) - set(numbers(known)))
        if self.found_out and not strange or not strange and not CLOCK.search(claim):
            return False
        self.checked = self.asked_again = True
        self.story.append(
            f"Not told yet: “{claim[:300]}”. "
            + (f"{', '.join(strange[:6])} stands nowhere in what you have seen. " if strange else "")
            + "Take read on this page now, with the day, the time, its time zone and what it belongs to, and compare. Then write done with what the page really says"
        )
        return True

    def form(self):
        """Whether something was filled in here that has a day, a time or several values, so that a mistake in it would be kept."""
        rows = self.t.rows
        if any(r.get("sealed") for r in rows) or not any(
            one and any(r["title"] == one for r in rows) for one in self.entered
        ):
            return False  # signing in, or that form is no longer there
        return len(self.entered) > 1 or any(
            r["kind"] in FIELDS
            and re.search(r"\d", str(r.get("value") or ""))
            and not SEEKS.search(r["title"])
            or r["kind"] == BUTTON
            and CLOCK.search(r["title"])
            for r in rows
        )

    def proof(self, doing):
        """Before a form is saved, somebody who did not fill it in compares it with the words of the user and with what was read. None: it is right.
        AGAIN or a question to the user when it is not."""
        if self.t.moved:
            self.t.win, self.t.rows = self.look()  # the lines before this one have changed the form
        if not self.form():
            return None
        shown = written(public(self.t.rows))
        if shown not in self.proofs:
            self.asks += 1
            text = "\n".join(
                part
                for part in (
                    self.context,
                    f"The user said: {self.task}",
                    "Kept: " + "; ".join(self.facts) if self.facts else "",
                    "What was done and read:\n" + "\n".join("- " + line for line in self.story[-24:]),
                    f'The form is in {self.name(self.t.win)}, window "{self.t.win.title[:100]}". It is about to be saved: {doing}\n{shown}',
                )
                if part
            )
            said = self.ask(safe_context(text), use="proof", jpeg=None, effort="brief")
            self._check()
            wrong = re.search(r"(?im)^\W*wrong\b\W*(.*)", said or "")
            self.proofs[shown] = " ".join(wrong[1].split())[:400] or "something in it" if wrong else ""
            self.emit("trace", stage="proof", code="wrong" if wrong else "ok")
        if not (wrong := self.proofs[shown]):
            return None
        self.refuted += 1
        if self.refuted > 3:
            return dict(
                status="asked",
                summary=f"I have not saved it yet, because I am not sure: {wrong} Shall I save it like this?",
            )
        self.trouble, self.asked_again = max(1, self.trouble), True
        self.tell(
            f"{doing}: not done yet. The form was compared with what is known, and this is wrong: {wrong}. Put it right first, then save",
            False,
        )
        return AGAIN

    def unfounded(self, claim):
        """“Done” although the last thing did not work, or about a deed when nothing was done. It is doubted once: the model may see that it is so all the same."""
        if self.questioned or self.t.moved or self.sought or self.t.agreed:
            return False
        if self.failed and not ADMITS.search(claim):
            line = f"Not accepted yet. The last thing you tried did not work: {self.failed[:160]}. Nothing was done after it. Compare the list with the words of the user: “{self.words()}”. When it is really so there, write done once more. If not, do it another way"
        elif (
            self.count == self.acted_by
            and not self.deeds
            and CLAIMS.match(claim)
            and not ASKS.match(self.words())
            and "while the user was still speaking" not in "\n".join(self.story)
        ):
            line = f"Not accepted yet. You write that something was done, but nothing was done since the user said “{self.words()}”. Do it. If it was so before, write done and say that it was so already"
        else:
            return False
        self.questioned = self.asked_again = True  # the same answer to the same screen is allowed now
        self.story.append(line)
        return True

    def on_done(self, order):
        if self.unfounded(order.text or "") or self.unread(order.text or ""):
            return AGAIN
        # “I told Asha that you can't come”: what was sent says nothing about what is left to do
        result = super().on_done(SimpleNamespace(verb="done", text="") if self.t.agreed else order)
        if self.t.agreed and isinstance(result, dict):
            result["summary"] = order.text or "Done."
        if isinstance(result, dict) and not self.t.moved and any(one.verb in INKS for one in self.t.orders):
            result["drawn"] = True  # it is to be seen on the screen, so nobody has to say it as well
        if result == AGAIN:
            return result
        shut, wrong = self.shut_by_it() if self.shutting else ("", "")
        if wrong:  # whatever the model says about it
            self.refused_done += 1
            if self.refused_done > 2:
                return dict(
                    status="unverified",
                    summary=f"Something went wrong: {wrong} is closed, although it was to stay open. ctrl+shift+t opens a closed tab again.",
                )
            self.trouble = max(2, self.trouble)
            self.story.append(
                f"Not done. {shut}{wrong} was to stay open, and it is closed. Put that right: press ctrl+shift+t opens the tab again that was closed last"
            )
            return AGAIN
        if not self.t.moved or not shut and (self.t.sure or self.shown(order.text)):
            if not shut:
                return result
            self.story.append(shut + "Compare that with the words of the user, and write done again when it is right")
            return AGAIN
        asked, same = self.words(), ""
        if self.was_at and OPENS.search(asked) and self.page_address(self.window()) == self.was_at:
            same = "The address of the page is still the same, so no other page was opened: maybe only a picture, a menu or a small window on top of it. "
        self.story.append(
            f"That is carried out. {shut}{same}This is the screen after it. Compare it with the words of the user: “{asked}”. Is it exactly that, and not only a part of it, or something else of that kind? "
            "Then write done, and say how it is now. If not, put it right"
        )
        return AGAIN

    def words(self):
        """What the user said last."""
        said = (
            self.lately
            or re.findall(r'(?m)^(?:Then the user said|The user answered): *"?(.+?)"?$', self.task)
            or [self.task.partition("\n")[0]]
        )
        return " ".join(said[-1].split())[:200]

    def page_address(self, win):
        from .media import address

        try:
            return address(win) or "" if win.exe in BROWSERS else ""
        except (OSError, ValueError):
            return ""

    def shut_by_it(self):
        """What the model cannot see when tabs were closed: (which there were and which are left, "" when that was told already; what should have stayed and is gone)."""
        lines, gone, left, front = [], [], [], ""
        for hwnd, before in list(self.first.items()):
            if not before:
                continue
            win = self.window_of(hwnd)
            now = self.tabs(win) if win else []
            if win and not now or len(now) >= len(before):
                continue  # they cannot be read, or none is missing
            names = [title for title, _ in now]
            missing = list((Counter(title for title, _ in before) - Counter(names)).elements())
            gone, left, front = (
                gone + missing,
                left + names,
                front or next((title for title, first in before if first), ""),
            )
            lines.append(
                "These tabs are gone: "
                + ", ".join(f'"{masked(title[:50])}"' for title in missing[:12])
                + ". Still open: "
                + (", ".join(f'"{masked(title[:50])}"' for title in names[:12]) or "none")
                + ". "
            )
        if not gone:
            return "", ""

        def words(text):
            return {word for word in re.findall(r"[^\W_]{3,}", text.casefold())} - PLAIN_WORDS

        asked = (self.lately or self.task.splitlines())[-1]
        stays = m[1] if (m := STAYS.search(asked)) else ""
        keeps = words(front) if THIS.search(stays) else words(stays)
        wrong = (
            next((title for title in gone if keeps & words(title)), "")
            if keeps and not any(keeps & words(title) for title in left)
            else ""
        )
        told_, self.compared = not Counter(gone) - Counter(self.compared), gone
        return "" if told_ else "".join(lines), f'"{masked(wrong[:50])}"' if wrong else ""

    def shown(self, claim):
        """Whether the screen proves what was written ahead: everything in this answer had an effect, none of that speaks of a problem, and
        the claim names what came of it. For music and films the players of Windows know it."""
        did = self.t.did
        if not did or not all(did):
            return False
        for text in self.t.typed:  # “I can't come” in a message is no problem of the app
            did = [what.replace(text[:70], "").replace(text[:40], "") for what in did]
        if any(ALARM.search(what) for what in did):
            return False
        if self.t.agreed:  # it was sent: the text has left its field, and the app shows something new
            return True
        if re.search(r"\b(?:paused|stopped)\b", claim, re.I):
            return "is playing" not in self.playing()
        if PLAYS.search(claim):
            said, end = (
                set(re.findall(r"[^\W_]{3,}", claim.casefold()))
                - {"playing", "plays", "play", "now", "the", "video", "song"},
                time.monotonic() + 1.5,
            )
            while said and time.monotonic() < end:
                self._check()
                now = self.playing()
                if any(
                    word in re.findall(r"[^\W_]{3,}", one.casefold())
                    for one in now.split("; ")
                    if one.endswith("is playing")
                    for word in said
                ):
                    return True
                time.sleep(0.1)
            return False
        states = [
            name for what in did for name in re.findall(r"(?:now: |, )([^,;\"]{3,40}?) (?:selected|on|off)\b", what)
        ]
        return any(name.casefold() in claim.casefold() for name in states) or proof_of(claim, [], "\n".join(self.t.did))

    # ---- with a yes of the user
    def on_allow(self, order):
        """A window for commands, or one that guards passwords. One yes opens it until Freefall is closed."""
        from . import winutil as wu

        win = wu.foreground()
        why = wu.liftable(win)
        if not why:
            self.tell(
                "allow: "
                + (
                    "Windows lets no program work in this window, whatever the user allows"
                    if win and wu.protected_reason(win)
                    else "nothing here is closed to you"
                ),
                False,
            )
            return AGAIN
        if not self.confirm(f"To work in {self.name(win)} I need your yes. {why}", ""):
            self._check()
            return dict(status="done", summary=f"Okay, I left {self.name(win)} alone.")
        for exe in sorted(wu.SHELL_EXES) if win.exe in wu.SHELL_EXES else [win.exe]:
            self.permit(exe)
        self.story.append(f"allow: the user said yes, {self.name(win)} is open to you now")
        self.good += 1
        return AGAIN

    def permit(self, exe):
        from . import winutil as wu

        wu.PERMITTED.add(exe)
        self.opened_up.append(exe)
        self.bare = ""

    def on_takecode(self, order):
        """The code out of a message: a chat, a mail, a text message. It is kept here, and the model never sees it."""
        from . import uia, vault

        win = self.t.win
        try:
            shown = "\n".join(r["title"] for r in uia.on_screen(win) if r["title"])
            self.code = vault.code_in(shown, last=True) or vault.code_in(uia.text(win, limit=60000), last=True)
        except (OSError, ValueError):
            self.code = ""
        self.good += bool(self.code)
        self.tell(
            "take code: "
            + (
                f"a code with {len(self.code)} digits is kept on this PC. Go to the page that wants it and write enter code"
                if self.code
                else "no code stands here. Open the message that has it"
            ),
            bool(self.code),
        )
        return AGAIN

    def on_entercode(self, order):
        if not self.code:
            self.tell(
                "enter code: no code was taken from a message yet. Take it there, or ask the user to say it", False
            )
            return AGAIN
        self.write_out(dict(what="code", text=self.code))
        return AGAIN

    # ---- small windows that lie on top
    def free_spot(self, win, box):
        """A place inside of a control where nothing lies over it. When a small window covers all of it, that one is moved away first."""
        from . import winutil as wu

        l, t, r, b = box
        large = (r - l) > 400 and (b - t) > 300  # a whole page: what is at its side is something else
        spots = [
            ((l + r) // 2, (t + b) // 2),
            *(
                (l + (r - l) * i // 8, t + (b - t) * k // 8)
                for i, k in (
                    ((3, 4), (5, 4), (4, 3), (4, 5), (3, 3), (5, 5), (3, 5), (5, 3))
                    if large
                    else ((1, 4), (7, 4), (4, 1), (4, 7), (1, 1), (7, 7), (7, 1), (1, 7))
                )
            ),
        ]
        small = {one.hwnd for one in self.small}

        def covered(spot):
            return (under := wu.window_at(*spot)) is not None and under.hwnd in small

        if not small or not covered(spots[0]):
            return spots[0]
        if spot := next((spot for spot in spots[1:] if not covered(spot)), None):
            return spot
        self.clear_way(box)
        return spots[0]

    def clear_way(self, box):
        """Small windows that lie over this place go into the nearest corner where they are not in the way."""
        from . import winutil as wu

        def over(a, b):
            return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])

        for one in self.small:
            now = wu.info(one.hwnd)
            if not now or not over(now.rect, box):
                continue
            corners = [
                (x, y)
                for x, y in self.corners(now).values()
                if not over((x, y, x + now.rect[2] - now.rect[0], y + now.rect[3] - now.rect[1]), box)
            ]
            if corners and self.move_small(
                now, *min(corners, key=lambda c: abs(c[0] - now.rect[0]) + abs(c[1] - now.rect[1]))
            ):
                self.story.append(f'the small window "{now.title[:40]}" lay over that place and was moved aside')

    @staticmethod
    def corners(win):
        from . import winutil as wu

        l, t, r, b = wu.monitor_rect_for(win.hwnd)
        wide, high = win.rect[2] - win.rect[0], win.rect[3] - win.rect[1]
        return {
            "top left": (l + 16, t + 96),
            "top right": (r - wide - 16, t + 96),
            "bottom left": (l + 16, b - high - 64),
            "bottom right": (r - wide - 16, b - high - 64),
        }

    def move_small(self, win, x, y):
        from . import winutil as wu

        wu.put_at(win, x, y)
        end = time.monotonic() + 0.5
        while (
            (now := wu.info(win.hwnd))
            and max(abs(now.rect[0] - x), abs(now.rect[1] - y)) > 4
            and time.monotonic() < end
        ):
            time.sleep(0.02)
        return bool(now) and max(abs(now.rect[0] - x), abs(now.rect[1] - y)) <= 4

    def on_small(self, order):
        """Move, close or resize the small window that lies on top."""
        from . import winutil as wu

        one = next((now for w in self.small if (now := wu.info(w.hwnd))), None)
        if not one:
            self.tell("small window: there is none now", False)
            return AGAIN
        if order.text == "close":
            wu.user32.PostMessageW(one.hwnd, 0x0010, 0, 0)
            end = time.monotonic() + 1.5
            while wu.user32.IsWindow(one.hwnd) and wu.user32.IsWindowVisible(one.hwnd) and time.monotonic() < end:
                time.sleep(0.03)
            good = not (wu.user32.IsWindow(one.hwnd) and wu.user32.IsWindowVisible(one.hwnd))
        elif order.text in ("bigger", "smaller"):
            by, (l, t, r, b), room = 1.4 if order.text == "bigger" else 0.72, one.rect, wu.monitor_rect_for(one.hwnd)
            wide, high = round((r - l) * by), round((b - t) * by)
            x, y = max(room[0], min(l, room[2] - wide)), max(room[1], min(t, room[3] - high))
            good = bool(wu.user32.SetWindowPos(one.hwnd, None, x, y, wide, high, 0x0004 | 0x0010))
        else:
            corners = self.corners(one)
            here = min(
                corners, key=lambda name: abs(corners[name][0] - one.rect[0]) + abs(corners[name][1] - one.rect[1])
            )
            vert, side = here.split()
            words = set(order.text.split())
            goal = f"{next(iter(words & {'top', 'bottom'}), vert)} {next(iter(words & {'left', 'right'}), side)}"
            if goal == here:  # “out of the way”
                goal = f"{'bottom' if vert == 'top' else 'top'} {'right' if side == 'left' else 'left'}"
            good = self.move_small(one, *corners[goal])
        self.did()
        self.good += good
        self.small = [now for w in self.small if (now := wu.info(w.hwnd))]
        self.tell(f"small window: {order.text}" + ("" if good else ": that did not work"), good)
        return self.then(order, good)

    def press_small(self, win, row, how):
        """A button of a small window. Afterwards the large one has the keyboard again."""
        from . import winutil as wu

        now = wu.info(row["small"])
        fresh = (
            next((r for r in shortlist_of(now) if r["title"] == row["title"] and r["kind"] == row["kind"]), row)
            if now
            else None
        )
        if not fresh:
            return False
        x, y, w, h = fresh["rect"]
        spot = x + w // 2, y + h // 2
        self.before_it(win)

        def act():
            if not self.hand(spot, how):
                return False
            time.sleep(0.12)  # its buttons show only while the pointer is on it
            under = wu.window_at(*spot)
            if self.stopped() or not under or under.hwnd != now.hwnd:
                return False
            wu.right_click() if how == "right" else wu.left_click()
            self.emit("action", line=f"{how} at {spot[0]} {spot[1]}", status="ok")
            return True

        good = self.held(act)
        self.clicked = dict(ok=good)
        time.sleep(0.1)
        self.under_small()
        return good

    # ---- the pen: writing and drawing over the apps
    def ground(self, win):
        """The rectangle of the monitor that is worked on."""
        from . import winutil as wu

        front = win if win.hwnd else wu.foreground()
        l, t, r, b = wu.monitor_rect_for(front.hwnd if front else wu.user32.GetDesktopWindow())
        return (
            (l, t, r, b)
            if r - l > 100 and b - t > 100
            else (0, 0, wu.user32.GetSystemMetrics(0), wu.user32.GetSystemMetrics(1))
        )

    def room(self, win, view):
        """How far the places for the pen go. Sets `board`."""
        l, t, r, b = self.ground(win)
        if not view:
            k = 1280 / max(1, r - l, b - t)
            self.board = l, t, k
            return f"For write and draw the screen is {round((r - l) * k)} x {round((b - t) * k)} pixels."
        k = view[1]
        x, y = win.rect[:2]
        self.board = x, y, k
        edges = [round(v * k) for v in (l - x, t - y, r - x, b - y)]
        if abs(edges[0]) < 16 and abs(edges[1]) < 16 and edges[2] - self.size[0] < 16 and edges[3] - self.size[1] < 16:
            return ""
        return f"For write and draw the whole screen goes from {edges[0]},{edges[1]} to {edges[2]},{edges[3]} in these pixels, also beside the window."

    def out(self, at):
        """A place of the picture on the screen."""
        x, y, k = self.board
        return round(x + at[0] / k), round(y + at[1] / k)

    def drawn(self, win, view):
        """What is drawn, in words, with places as in the picture."""
        self.room(win, view)
        x, y, k = self.board

        def back(px, py):
            return f"{round((px - x) * k)},{round((py - y) * k)}"

        groups, out = {}, []
        for one in self.ink.values():
            groups.setdefault(re.sub(r"-\d+$", "", one["name"]) if one["kind"] != "text" else one["name"], []).append(
                one
            )
        for name, some in list(groups.items())[-24:]:
            one = some[0]
            if one["kind"] == "text":
                words = one["text"].replace("\n", "\\n")
                out.append(
                    f'{name}: "{words[:120]}" at {back(one["x"], one["y"])}, size {round(one["size"] * k)}, {one["color"]}'
                    + "".join(f", {key}" for key in ("bold", "italic") if one.get(key))
                    + (f", font {one['font']}" if one.get("font") else "")
                    + (", on a dark capsule" if one.get("capsule") else "")
                )
                continue
            points = [
                q
                for s in some
                for q in (
                    s.get("points")
                    or [
                        (
                            s["x"] - (s.get("w") or 2 * s.get("radius", 0)) / 2,
                            s["y"] - (s.get("h") or 2 * s.get("radius", 0)) / 2,
                        ),
                        (
                            s["x"] + (s.get("w") or 2 * s.get("radius", 0)) / 2,
                            s["y"] + (s.get("h") or 2 * s.get("radius", 0)) / 2,
                        ),
                    ]
                )
            ]
            xs, ys = [q[0] for q in points], [q[1] for q in points]
            out.append(
                f"{name}: {one['kind'] if len(some) == 1 else f'{len(some)} lines'} within {back(min(xs), min(ys))} to {back(max(xs), max(ys))}, {one['color']}"
            )
        return out

    def contrast(self, x, y, wide, high):
        """Black or white: what can be read on this part of the screen."""
        from PIL import ImageStat
        from .ground import grab

        try:
            light = ImageStat.Stat(
                grab((round(x - wide / 2), round(y - high / 2), round(x + wide / 2), round(y + high / 2))).convert("L")
            ).mean[0]
        except (OSError, ValueError):
            return "white"
        return "black" if light > 118 else "white"

    def draws(self, name, spec):
        """Hand it to the pen, and remember it."""
        spec["name"] = name
        self.ink[name] = spec
        self.good += 1
        place = (spec.get("points") or [(spec.get("x"), spec.get("y"))])[-1]
        self.mine = tuple(place)
        self.emit("ink", **spec)

    def named_ink(self, order, kind):
        """The name of something drawn. Without one it gets a new one. A box and the words beside it often get the same name: then both stay, and “erase NAME” takes both."""
        if order.name:

            def there(wanted):
                return next((name for name in self.ink if name.casefold() == wanted.casefold()), wanted)

            name = there(order.name)
            if name in self.ink and (self.ink[name]["kind"] == "text") != (kind == "words"):
                return there(order.name + ("-words" if kind == "words" else "-shape"))
            return name
        return next(f"{kind}-{n}" for n in range(1, 999) if f"{kind}-{n}" not in self.ink)

    def numbered(self, order):
        """Where the control with this number is on the screen now. None when there is none."""
        row = self.t.listing[order.n - 1] if 0 < order.n <= len(self.t.listing) else None
        if row and self.t.moved:
            self.t.win, self.t.rows = self.look()
            row = again(row, self.t.rows)
        if not row:
            self.tell(f"{order.verb} {order.name}: there is no #{order.n} in the list now", False)
        return row and tuple(row["rect"])

    def on_control(self, name, order, rect):
        """A frame, a ring, an arrow or a line that fits exactly to a control."""
        from math import cos, pi, sin

        l, t, r, b = self.ground(self.t.win)
        look, (x, y, w, h), air = order.look, rect, max(5, round((b - t) * 0.005))
        kind, points = look["kind"], None
        if kind == "circle" and 0.5 < w / max(1, h) < 2:
            spec = dict(kind="circle", x=x + w // 2, y=y + h // 2, radius=round((w * w + h * h) ** 0.5 / 2 + air))
        elif kind == "circle":  # around a long one it is an oval
            points = [
                (
                    x + w / 2 + (w / 2 + 3 * air) * cos(2 * pi * n / 36 - 2),
                    y + h / 2 + (h / 2 + 2 * air) * sin(2 * pi * n / 36 - 2),
                )
                for n in range(38)
            ]
        elif kind == "box":
            left, top, right, bottom = (
                max(l + 2, x - air),
                max(t + 2, y - air),
                min(r - 2, x + w + air),
                min(b - 2, y + h + air),
            )
            spec = dict(kind="box", x=(left + right) // 2, y=(top + bottom) // 2, w=right - left, h=bottom - top)
        elif kind == "line":
            points = [(x, y + h + air // 2), (x + w, y + h + air // 2)]
        else:
            far = round((b - t) * 0.11)
            ways = [
                ((x + w + air + far, y + h // 2 - far // 2), (x + w + air, y + h // 2)),
                ((x - air - far, y + h // 2 - far // 2), (x - air, y + h // 2)),
                ((x + w // 2 + far // 2, y + h + air + far), (x + w // 2, y + h + air)),
                ((x + w // 2 + far // 2, y - air - far), (x + w // 2, y - air)),
            ]
            points = next((way for way in ways if l + 8 < way[0][0] < r - 8 and t + 8 < way[0][1] < b - 8), ways[0])
            if order.points:
                start = self.out(order.points[0])
                points = (
                    start,
                    min((way[1] for way in ways), key=lambda tip: (tip[0] - start[0]) ** 2 + (tip[1] - start[1]) ** 2),
                )
        if points:
            spec = dict(kind="arrow" if kind == "arrow" else "line", points=[(round(p), round(q)) for p, q in points])
        spec.update(
            width=max(3, round((look.get("width") or 0) / self.board[2]) or round((b - t) * 0.0032)),
            filled=look.get("filled", False),
        )
        spec["color"] = look.get("color") or self.contrast(x + w / 2, y + h / 2, max(12, w), max(12, h))
        self.draws(name, spec)

    def beside_it(self, rect, wide, high, base):
        """The middle of some words that stand beside a control, where there is room for them, and not on an arrow that points at it."""
        l, t, r, b = self.ground(self.t.win)
        x, y, w, h = rect
        gap = max(10, round((b - t) * 0.014))
        arrow = next(
            (
                one
                for name, one in self.ink.items()
                if one["kind"] == "arrow"
                and name.casefold().removesuffix("-shape") == base.casefold().removesuffix("-words")
            ),
            None,
        )
        if arrow:  # at the end of the arrow, away from its tip
            (a, c), (p, q) = arrow["points"][0], arrow["points"][-1]
            spots = [
                (a + (wide / 2 + gap) * (1 if a >= p else -1), c),
                (a, c + (high / 2 + gap) * (1 if c >= q else -1)),
            ]
        else:
            spots = [
                (x + w + gap + wide / 2, y + h / 2),
                (x + wide / 2, y - gap - high / 2),
                (x + wide / 2, y + h + gap + high / 2),
                (x - gap - wide / 2, y + h / 2),
            ]
        fits = [
            (p, q)
            for p, q in spots
            if l + wide / 2 + 6 <= p <= r - wide / 2 - 6 and t + high / 2 + 6 <= q <= b - high / 2 - 6
        ]
        p, q = fits[0] if fits else spots[0]
        return round(p), round(q)

    def on_write(self, order):
        rect = self.numbered(order) if order.n else None
        if order.n and not rect:
            return AGAIN
        name, look = self.named_ink(order, "words"), dict(order.look or {})
        old = self.ink.get(name) if self.ink.get(name, {}).get("kind") == "text" else None
        l, t, r, b = self.ground(self.t.win)
        k, high = self.board[2], b - t
        words = order.text.strip()[:4000]
        long = len(words) > 110 or words.count("\n") > 2
        spec = dict(
            old
            or dict(
                kind="text",
                size=round(high * (0.029 if not long else 0.0205 if len(words) < 700 else 0.0175)),
                capsule=long,
            )
        )
        spec["text"] = words
        if order.at:
            spec["x"], spec["y"] = self.out(order.at)
        elif rect:
            spec["capsule"] = look.get("capsule", True)  # over an app it has to be read on whatever lies below it
            lines = words.split("\n")
            spec["x"], spec["y"] = self.beside_it(
                rect,
                max(map(len, lines)) * spec["size"] * 0.52 + spec["size"] * 1.5,
                len(lines) * spec["size"] * 1.4 + spec["size"] * 0.7,
                name,
            )
        elif "x" not in spec:
            spec["x"], spec["y"] = (l + r) // 2, t + round(high * 0.24)
        if "size" in look:
            spec["size"] = round(max(high * 0.012, min(high * 0.2, look["size"] / k)))
        spec["capsule"] = look.get("capsule", spec.get("capsule", False))
        spec.update({key: look[key] for key in ("bold", "italic", "font") if key in look})
        if "color" in look:
            spec["color"] = look["color"]
        elif not old or order.at and spec.get("chosen"):
            lines = spec["text"].split("\n")
            spec["color"] = (
                "#ffffff"
                if spec["capsule"]
                else self.contrast(
                    spec["x"], spec["y"], max(map(len, lines)) * spec["size"] * 0.5 + 8, len(lines) * spec["size"] * 1.3
                )
            )
            spec["chosen"] = True
        self.draws(name, spec)

    def on_draw(self, order):
        if order.n:
            rect = self.numbered(order)
            return self.on_control(self.named_ink(order, order.look["kind"]), order, rect) if rect else AGAIN
        if (
            order.look["kind"] in ("box", "circle", "arrow")
            and not self.t.view
            and self.t.win.hwnd
            and self.sight != "none"
            and not self.bare
        ):
            self.show_it(self.t.win)  # without a picture nobody knows where things are
            self.tell(
                f"draw {order.name}: not done, you had no picture, so these places are only guessed. For something in the list write its number, such as “draw {order.name or 'mark'} box: #12”. For anything else take the places of the picture that you get now",
                False,
            )
            return AGAIN
        name, look = self.named_ink(order, order.look["kind"]), dict(order.look)
        k = self.board[2]
        spec = dict(
            kind=look["kind"], width=max(1, round((look.get("width") or 3) / k)), filled=look.get("filled", False)
        )
        if order.points:
            spec["points"] = [self.out(q) for q in order.points]
            xs, ys = [q[0] for q in spec["points"]], [q[1] for q in spec["points"]]
            place = (
                (min(xs) + max(xs)) / 2,
                (min(ys) + max(ys)) / 2,
                max(12, max(xs) - min(xs)),
                max(12, max(ys) - min(ys)),
            )
        else:
            spec["x"], spec["y"] = self.out(order.at)
            for key in ("radius", "w", "h"):
                if key in look:
                    spec[key] = round(look[key] / k)
            place = (
                spec["x"],
                spec["y"],
                spec.get("w") or 2 * spec.get("radius", 20),
                spec.get("h") or 2 * spec.get("radius", 20),
            )
        spec["color"] = look.get("color") or self.contrast(*place)
        self.draws(name, spec)

    def on_change(self, order):
        """Another look, or another place, for one thing or for all lines of a sketch."""
        wanted = order.name.casefold()
        some = [
            one
            for name, one in self.ink.items()
            if name.casefold() == wanted or name.casefold().startswith(wanted + "-")
        ] or (list(self.ink.values())[-1:] if wanted in ("it", "that", "last") else [])
        if not some:
            self.tell(
                f"change {order.name}: nothing with that name is drawn. There is: {', '.join(self.ink) or 'nothing'}",
                False,
            )
            return AGAIN
        k, look = self.board[2], order.look or {}
        points = [q for one in some for q in (one.get("points") or [(one["x"], one["y"])])]
        middle = (
            (min(q[0] for q in points) + max(q[0] for q in points)) / 2,
            (min(q[1] for q in points) + max(q[1] for q in points)) / 2,
        )
        to = self.out(order.at) if order.at else None
        dx, dy = (to[0] - middle[0], to[1] - middle[1]) if to else (0, 0)
        for one in some:
            spec = dict(
                one,
                **{key: look[key] for key in ("color", "filled", "capsule", "bold", "italic", "font") if key in look},
            )
            spec.update({key: round(look[key] / k) for key in ("size", "width", "radius") if key in look})
            if "color" in look:
                spec.pop("chosen", None)
            if "points" in spec:
                spec["points"] = [(round(x + dx), round(y + dy)) for x, y in spec["points"]]
            else:
                spec["x"], spec["y"] = round(spec["x"] + dx), round(spec["y"] + dy)
            self.draws(spec["name"], spec)

    def on_erase(self, order):
        wanted = order.name.casefold()
        gone = [
            name
            for name in self.ink
            if wanted in ("all", "everything", name.casefold()) or name.casefold().startswith(wanted + "-")
        ]
        for name in gone:
            del self.ink[name]
        self.good += bool(gone)
        self.emit("ink", do="erase", name="all" if wanted == "everything" else order.name)

    def on_watch(self, order):
        """Something goes on by itself. Look again as soon as the picture is another one."""
        self.watched += 1
        self.places[self.spot] -= 1
        self.trouble = 0
        began, still = time.monotonic(), not self.restless
        while time.monotonic() - began < (12 if still else 0.12):
            self._check()
            if still and self.t.win.hwnd and differs(self.shot, glance(self.t.win.rect)):
                break
            time.sleep(0.04)
        self.following = True
        line = f"watching: {order.text or 'what goes on'}"
        if self.story and self.story[-1].startswith("watching:"):
            self.story.pop()
        self.story.append(line)
        return AGAIN

    # ---- research: pages, their links, notes
    def number(self, name, url):
        """The number of an address. The same address keeps its number."""
        from .research import address

        url = address(url)
        n = next((n for n, (_, old) in self.links.items() if old == url), 0) or max(self.links, default=0) + 1
        self.links.setdefault(n, (name[:160], url))
        return n

    def with_links(self, text):
        """[link 12] in a text becomes the address."""
        return re.sub(r"\[link (\d+)\]", lambda m: self.links[int(m[1])][1] if int(m[1]) in self.links else "", text)

    def page_links(self, win):
        from . import uia

        try:
            return uia.links(win) if win.exe in BROWSERS else []
        except (OSError, ValueError):
            return []

    def page_text(self, win):
        """All of the text of a page or document, without what looks like a password or a card number."""
        from . import uia
        from .cloud import PROTECTED_TEXT, valued
        from .cloud_drive import without_codes

        try:
            text = uia.text(win, limit=400000)
        except (OSError, ValueError):
            return ""
        lines = [
            "[hidden]" if PROTECTED_TEXT.search(line) and valued(line) else line
            for line in re.sub(r"[ \t\u00a0]+", " ", text).splitlines()
            if line.strip()
        ]
        for r in self.t.rows:  # what stands in fields that belong to the user alone
            if r["kind"] in FIELDS and r.get("value") and (r.get("locked") or private(r)):
                lines = [line.replace(str(r["value"]).strip() or "\0", "[hidden]") for line in lines]
        return "\n".join(without_codes(lines))

    def on_read(self, order):
        """The whole page is read by somebody who sees nothing else, with the marks of its links. Many things come back at once."""
        from .research import around, marked

        title, self.saying = self.saying, "Reading the page"
        self.progress()
        self.saying = title
        text = self.page_text(self.t.win)
        if len(text.strip()) < 12:
            self.tell("read: this window hands out no text. Use the picture", False)
            return AGAIN
        links = [(self.number(name, url), name) for name, url in self.page_links(self.t.win)]
        self.asks += 1
        first = self.task.partition("\n")[0]
        said = self.ask(
            f'{self.context.partition(chr(10))[0]}\nThe user asked: "{first[:600]}"\nQuestion about this page: {order.text}\nThe page: {self.t.win.title[:120]}\n--- page ---\n{around(marked(text, links, room=400000), [r["title"] for r in self.t.rows if r["kind"] != BUTTON])}\n--- end of the page ---',
            use="page",
            jpeg=None,
            effort="low",
        )
        lines = [" ".join(line.split()) for line in said.splitlines() if line.strip()]
        used = {int(n) for line in lines for n in re.findall(r"\[link (\d+)\]", line)} | {
            int(n) for fact in self.facts for n in re.findall(r"\[link (\d+)\]", fact)
        }
        self.links = {n: one for n, one in self.links.items() if n in used}  # the others are only ballast
        self.good += 1
        self.story = [
            line if len(line) < 1500 or not line.startswith("read ") else line[:1400] + "…" for line in self.story
        ]  # only the last one is needed whole
        found = " | ".join(lines)
        self.found_out = f"{self.t.win.title[:80]}: {found[:1800]}"
        self.progress()
        self.story.append(
            f"read {order.text[:120]}: {found[:9000]}"
            + (
                "… (there is more, read the rest)"
                if len(found) > 9000
                else ". That was the whole page. When it answers the words of the user, go on with that now: what they did not ask for, such as a round or a place, is not needed"
            )
        )
        return self.go_on(order)

    def on_keep(self, order):
        """More than agent.py keeps: a comparison needs many things."""
        text = " ".join(order.text.split())[:400]
        if text not in self.facts:
            self.facts = [*self.facts, text if "[link " in text else masked(text)][-60:]

    def on_keeplink(self, order):
        """The address of a link, or of the page in front."""
        from .media import address

        if order.n or order.name:
            row = meant(order, self.t.listing)
            url = str((row or {}).get("value") or "")
            name = (row or {}).get("title") or order.name
            if not url.startswith("https://"):
                url = next((u for one, u in self.page_links(self.t.win) if row and one == row["title"]), "")
        else:
            url, name = address(self.t.win) or "", self.t.win.title
            url = url if "://" in url or not url else "https://" + url
        if not url.startswith("https://"):
            self.tell(f"keep link {name[:60]}: this has no address. Open it, then use keep page", False)
            return AGAIN
        self.good += 1
        self.on_keep(
            SimpleNamespace(
                text=f"[link {self.number(name, url)}] {name[:120]}" + (f": {order.text}" if order.text else "")
            )
        )

    def go_on(self, order):
        """After reading or scrolling nothing has to be asked anew when the next line only reads, keeps or scrolls on."""
        if not self.t.whole:
            raise Later(self.go_on)
        rest = self.t.orders[next(n for n, one in enumerate(self.t.orders) if one is order) + 1 :]
        words = self.words()
        if (
            order.verb == "scroll"
            and getattr(self.t, "rolled", "")
            and all(one.verb == "done" for one in rest)
            and len(words.split()) <= 12
            and ROLLS.search(words)
            and not BESIDES.search(words)
        ):
            return dict(
                status="done", summary=self.t.rolled
            )  # that was all they wanted. Whoever is asked once more scrolls once more
        return None if rest and rest[0].verb in ("read", "scroll", "keeplink", "done") else AGAIN

    def on_scroll(self, order):
        win, view = self.t.win, self.t.view
        point = (
            (round(win.rect[0] + order.at[0] / view[1]), round(win.rect[1] + order.at[1] / view[1]))
            if order.at and view
            else None
        )
        if point and not (win.rect[0] <= point[0] < win.rect[2] and win.rect[1] <= point[1] < win.rect[3]):
            point = None
        if (order.look or {}).get("all"):
            return self.all_the_way(order, point)
        self.wheel, self.t.rolled = (point, (order.look or {}).get("notches", 5)), ""
        super().on_scroll(order)
        if not self.story[-1].endswith("this is the end of it"):
            self.t.rolled = f"Scrolled {order.text}."
        return self.go_on(order)

    def all_the_way(self, order, point):
        """To the top or to the end of a list or a page at once. What moves is looked at around the pointer."""
        from .window_actions import wheel

        win, row = self.t.win, meant(order, self.t.listing) if order.name or order.n else None
        self.before_it(win)
        x, y, w, h = (
            row["rect"] if row else (win.rect[0], win.rect[1], win.rect[2] - win.rect[0], win.rect[3] - win.rect[1])
        )
        spot = point or self.free_spot(win, (x, y, x + w, y + h))
        where = "bottom" if order.text == "down" else "top"
        if not self.hand(spot, "scroll"):
            self._check()
            return AGAIN
        self.step(f"scroll to the {where}")
        part = (
            max(win.rect[0], spot[0] - 220),
            max(win.rect[1], spot[1] - 220),
            min(win.rect[2], spot[0] + 220),
            min(win.rect[3], spot[1] + 220),
        )
        end, still, moved, last = time.monotonic() + 5, 0, False, glance(part)
        while still < 3 and time.monotonic() < end:
            self._check()
            wheel(40 if order.text == "down" else -40)
            time.sleep(0.09)
            now = glance(part)
            still = 0 if differs(last, now) else still + 1
            moved, last = moved or not still, now
        self.did()
        self.kept, self.good = None, self.good + moved
        self.t.rolled = f"Scrolled to the {where}." if moved else f"It is at the {where} already."
        self.tell(f"scroll to the {where}: " + ("it is there now" if moved else "it was there already"), True)
        return self.go_on(order)

    def on_noteadd(self, order):
        """At the end of the note that was written before."""
        result = self.do_add(self.with_links(order.text), **(self.noted or {}))
        self.did()
        self.noted, good = result.get("note") or self.noted, result["status"] == "done"
        self.good += good
        self.tell("note add: " + ("it is in the note, and was read back there" if good else result["summary"]), good)
        return self.then(order, good)

    def on_none(self, order):
        """These words were not for Freefall. What it was doing goes on."""
        if self.back_to:
            self.task, at = self.back_to
            self.story[at:] = [line for line in self.story[at:] if not line.startswith("The user said:")]
            self.emit("heeded", ok=False, code="unmeant")
            return AGAIN
        if self.count:
            self.tell("none: you are in the middle of the task. Go on with it, or write done", False)
            return AGAIN
        return dict(status="done", summary="", none=True)

    def on_more(self, order):
        """They stopped in the middle of a sentence."""
        if not self.count and not self.back_to:
            return dict(status="done", summary="", more=True)
        end = time.monotonic() + 8
        while time.monotonic() < end:
            self._check()  # the rest of it leads away from here
            self.ear.wait(0.1)
        self.story.append("The user did not go on speaking")
        return AGAIN

    def country(self):
        """The two letters of the country that Windows is set to, as the desk has told it."""
        return m[1] if (m := re.search(r"in the country ([A-Z]{2})\b", self.context)) else ""

    def other_letters(self, text):
        """They want Tanglish, and this is in Tamil letters: the model gets one chance to write it as they want it. It may stay when they have named Tamil now."""
        from . import styles, tongues

        if self.rewrote or not self.writes.endswith(styles.LATIN) or not tongues.OTHER.search(text):
            return False
        self.rewrote = True
        self.tell(
            f'type "{text[:80]}": not typed yet. The user has set that messages are written in {styles.name(self.writes)}, with English letters only. Write the same words like that. '
            "Only when they have just named another language for this text, or it is no message, write the line again as it was",
            False,
        )
        return True

    def on_type(self, order):
        order.text = self.with_links(order.text)
        if self.other_letters(order.text):
            return AGAIN
        row = meant(order, self.t.listing) if order.verb == "type" and not order.at else None
        if (
            row
            and (
                PHONE.search(row["title"])
                or re.search(r"\bnumber\b", row["title"], re.I)
                and any(re.search(r"\botp\b", r["title"], re.I) for r in self.t.rows)
            )
            and (n := wrong_length(order.text, self.country()))
        ):
            size = DIGITS[self.country()][0]  # heard wrongly. A code would go to somebody else, or to nobody
            return dict(
                status="asked",
                summary=f"I heard {n} digits for the phone number, and it needs {size}. Please say all {size} once more, in small groups.",
            )
        said = super().on_type(order)
        if not said:
            if not SEEKS.search(self.cursor):
                self.entered[self.cursor] = order.text
            self.t.did.append(f'new: text "{order.text[:200]}"')
            self.t.typed.append(order.text)
        return said

    on_add = on_type

    def on_pick(self, order):
        said = super().on_pick(order)
        if not said:
            self.entered[order.name] = order.text
        return said

    def on_minimize(self, order):
        """Put a window away: the one in front, or an open one by its name, without going there."""
        from . import switching, winutil as wu

        win = (
            self.t.win
            if not order.text or re.fullmatch(r"(?:this|the|current|it|window|\s)+", order.text, re.I)
            else switching.to_put_away(order.text, self.ui_pid)
        )
        if not win or not win.hwnd or win.cls in BARS:
            self.tell(
                f"minimize {order.text}: there is no open window of that name that is not minimized already", False
            )
            return AGAIN
        gone, name = wu.put_away(win.hwnd), self.name(win)
        if gone:
            self.did()
            self.good, self.kept = self.good + 1, None
        self.tell(f"minimize {order.text}: " + (f"{name} is minimized" if gone else f"{name} is still there"), gone)
        return self.then(order, gone)

    def on_look(self, order):
        if not self.t.view and self.t.win.hwnd and self.sight_of(self.t.win) not in self.sights:
            self.show_it(self.t.win)
        else:
            self.tell(
                "You have the picture already" if self.t.view else "There is no picture of this window. Use the list",
                False,
            )
        return AGAIN

    def on_say(self, order):
        self.emit("told", text=order.text[:2000])

    def on_wait(self, order):
        self.waits += 1
        self.shot0, self.under, seconds = self.shot, None, min(10, 2 + self.waits)
        self.places[self.spot] -= 1
        if any(r.get("console") for r in self.t.rows):
            over = self.run_out(40, 12.0)
            self.kept = None
            if self.story and self.story[-1].startswith("waited"):
                self.story.pop()
            self.story.append(
                f"waited {self.waits} times: "
                + ("the command is finished" if over else "the command is not finished yet, or it asks something")
            )
            return (
                self.give_up("The command was still not finished after more than ten minutes.")
                if self.waits > 20
                else AGAIN
            )
        differ = self.changed(self.sign(self.t.win, self.t.rows), seconds) if self.t.win.hwnd else self.pause(1)
        if self.story and self.story[-1].startswith("waited"):
            self.story.pop()
        self.story.append(
            f"waited {self.waits} times: " + ("now something is different" if differ else "nothing changed")
        )
        return self.give_up("It still was not ready after more than ten minutes.") if self.waits > 70 else AGAIN

    def on_volume(self, order):
        from .steps import volume

        return self.at_once(order, lambda: volume(order.text))

    def on_media(self, order):
        from . import nowplaying

        return self.at_once(order, lambda: nowplaying.control(order.text))

    def at_once(self, order, act):
        """Something that needs no window, and tells itself whether it worked."""
        try:
            said = act()
        except OSError as problem:
            self.tell(f"{order.verb} {order.text}: {problem}", False)
            return AGAIN
        self.count += 1
        self.good += 1
        self.story.append(f"{order.verb} {order.text}: {said}")
        return self.then(order, True)

    def on_note(self, order):
        text = self.with_links(order.text)
        if left := self.streamed("note", plain(text)):
            self.put(*left)
            result = self.written(left[0], plain(text), self.settle(left[0], plain(text)), "The note is in Notepad.")
        else:
            result = self.do_note(text)
        self.did()
        self.noted, good = result.get("note") or self.noted, result["status"] == "done"
        self.good += good
        self.tell("note: " + ("it is in Notepad, and was read back there" if good else result["summary"]), good)
        return self.then(order, good)

    # ---- reflexes, and what is known by heart
    def moves_known(self, win):
        from . import habits, reflex

        return (
            habits.known(self.sight_of(win))[:3] if win.hwnd and self.learns and reflex.able() and self.reflexes else []
        )

    def by_heart(self, win, rows):
        """The same page, the same wish, and it looks the same as when a program worked here: then it runs at once, without a question to the model."""
        from . import habits

        size = win.rect[2] - win.rect[0], win.rect[3] - win.rect[1]
        self.opening_view = self.sight_of(win), size, self.shot, win.title
        if not win.hwnd or self.count or self.story or self.asks_first or not self.moves_known(win):
            return False
        habit, why = habits.at_once(self.sight_of(win), self.task, size, self.shot)
        if not habit:
            self.emit("trace", stage="habit", code=why)
            return False
        order = SimpleNamespace(
            verb="fast",
            n=0,
            name=habit["what"],
            text=habit["code"],
            at=None,
            to=None,
            points=None,
            look=dict(closed=True, seconds=habit.get("seconds") or 0, scale=tuple(habit["scale"])),
        )
        self.t = SimpleNamespace(
            win=win,
            rows=rows,
            listing=public(rows),
            view=None,
            orders=[order],
            moved=False,
            still=False,
            agreed="",
            sure=True,
            did=[],
            typed=[],
            whole=True,
        )
        self.expect, self.habit = win.hwnd, habit
        self.about = win.hwnd, written(rows), None
        self.emit("trace", stage="habit", code="used", count=habit.get("runs", 0))
        try:
            self.one(order)
        finally:
            self.habit = None
        return True

    def learn_move(self, result):
        """A program that did all of the task, from its first screen on, is kept for the next time."""
        from . import habits

        good = result["status"] == "done"
        last = self.moves[-1] if self.moves else None
        if not last or not self.learns:
            return
        alone = (
            good and self.count == last["count"] and len(self.moves) == 1
        )  # whatever had to be done after it was missing in it
        if last["habit"]:
            return habits.went(last["habit"], alone and last["good"])
        if not good or not last["good"] or not self.opening_view:
            return
        place, size, shot, title = self.opening_view
        if alone and last["way"] is not None:
            habits.keep(
                place,
                self.task.partition("\n")[0],
                last["what"],
                last["way"] + last["code"],
                last["seconds"],
                last["scale"],
                size,
                shot,
                last["took"],
                title,
            )
            self.emit("trace", stage="habit", code="learned")
        elif len(self.moves) > 1 and all(one["place"] == place for one in self.moves):
            habits.remember(place, [(one["code"], one["how"]) for one in self.moves])
            self.emit("trace", stage="habit", code="noted")

    def on_fast(self, order):
        """A program of the model, for what is too quick to be asked about: it sees the screen sixty times a second, and acts at once."""
        from . import reflex

        what, win, habit = order.name or "the program", self.t.win, self.habit
        if again_ := (order.look or {}).get("again"):
            mine = self.moves_known(win)
            if not 0 < again_ <= len(mine):
                self.tell("fast again: there is no such program for this place. Write one", False)
                return AGAIN
            habit = mine[again_ - 1]
            what, order.text, order.look = (
                habit["what"],
                habit["code"],
                dict(order.look, closed=True, seconds=habit.get("seconds") or 0, scale=tuple(habit["scale"])),
            )
        if self.sought:
            return self.only_look("fast")
        if not reflex.able() or not self.reflexes:
            self.tell("fast: this PC cannot do that. Use the other lines", False)
            return AGAIN
        if self.strayed(f"fast {what}"):
            return AGAIN
        self._guard_fg(win.hwnd)
        self.before_it(win)
        self.step("fast " + what)
        self.clear_way(self.sheet_of(win, True))
        x, y = win.rect[:2]
        scale = (order.look or {}).get("scale") or (
            tuple(side / whole for side, whole in zip(self.size, (win.rect[2] - x, win.rect[3] - y)))
            if self.t.view and self.size
            else (1.0, 1.0)
        )
        # The clicks that led here belong to it, when it was nothing else: “click Start”, and then the program
        way = (
            None
            if self.way is None
            else "".join(
                f"click({round((px - x) * scale[0])}, {round((py - y) * scale[1])})\nchange(seconds=2)\nstill(seconds=2)\n"
                for px, py in self.way
            )
        )
        buttons = [
            r
            for r in self.t.rows
            if r["kind"] in PRESS
            and r["kind"] not in FIELDS
            and not self.wished(r["title"], r)
            and self.risky(r["title"], r)
        ]
        secret = any(r.get("sealed") for r in self.t.rows)

        def shown(px, py):
            self.mine = px, py
            self.emit("target", x=px, y=py, verb="fast", from_x=px, from_y=py)

        def aside(px, py):
            """Freefall's own bar lies there: it steps aside."""
            from . import winutil as wu

            under = wu.window_at(px, py)
            if not under or under.pid != self.ui_pid:
                return False
            self.emit("aside")
            return True

        def careful(px, py):
            """What sends, pays or deletes is pressed by its name, with the checks for that."""
            row = next(
                (
                    r
                    for r in buttons
                    if r["rect"][0] <= px < r["rect"][0] + r["rect"][2]
                    and r["rect"][1] <= py < r["rect"][1] + r["rect"][3]
                ),
                None,
            )
            return (
                f"“{row['title'][:40]}” is not for a program. When the user wants that, press it with click"
                if row
                else ""
            )

        ears = SimpleNamespace(over=False)

        def stopped():
            from .router import _Stopped

            if self.real():
                raise _Stopped()
            if self.ear.words or getattr(
                self.ear, "secrets", None
            ):  # only words end it. A cough or the sound of the game does not
                ears.over = True
                raise Heard()
            return False

        screen = reflex.Screen(win.rect)
        hands = reflex.Fingers(win, shown, aside, self.painted(), careful if buttons else None)
        if secret:
            hands.type = self.no_typing
        try:
            r = reflex.play(
                order.text,
                screen,
                hands,
                self.sheet_of(win),
                scale,
                (order.look or {}).get("seconds") or reflex.SECONDS,
                stopped,
            )
        finally:
            screen.close()
            if hands.clicks or hands.keys:
                self.did()
                self.good += 1
                self.mine = hands.at or self.mine
            if ears.over:
                self.story.append(
                    f"fast {what}: broken off after {hands.clicks} clicks, because the user said something"
                )
        self.emit(
            "trace",
            stage="fast",
            code="fault" if r.fault else "ended" if not r.why else "stopped",
            ms=round(r.seconds * 1000),
            count=r.clicks,
        )
        did = (
            f"{r.clicks} click{'s' * (r.clicks != 1)}"
            + (f" and {r.keys} keys" if r.keys else "")
            + f" in {r.seconds:.1f} seconds"
        )
        how = (
            f"it broke off, {r.fault}. Before that {did}"
            if r.fault
            else f"{did}, then it ended" + (f": {r.why}" if r.why not in ("", "stop") else "")
        )
        said = " | ".join(" ".join(one.split()) for one in r.said)
        self.moves.append(
            dict(
                what=what,
                code=order.text,
                seconds=(order.look or {}).get("seconds") or 0,
                scale=scale,
                took=r.seconds,
                way=way,
                good=not r.fault and not r.why and bool(r.clicks or r.keys),
                habit=habit,
                count=self.count,
                place=self.sight_of(win),
                how=how + (f". It printed: {said[:400]}" if said else ""),
            )
        )
        if habit:
            how = "you wrote this program here before, and it ran again from memory. " + how
        self.tell(f"fast {what}: {how}" + (f". It printed: {said[:1500]}" if said else ""), not r.fault)
        self.t.moved, self.kept = True, None
        self.show_it(win)  # how it went is in the picture
        return AGAIN

    @staticmethod
    def no_typing(text):
        raise ValueError("there is a password field in this window, so a program does not type here")

    def sheet_of(self, win, screen=False):
        """The part of a window that a program looks at when it does not say where: the page of a browser. In dots of the window, or of the screen."""
        l, t, r, b = win.rect
        if win.exe in BROWSERS and self.sheet:
            x, y, w, h = self.sheet
            l, t, r, b = max(l, x), max(t, y), min(r, x + w), min(b, y + h)
        return (l, t, r, b) if screen else (l - win.rect[0], t - win.rect[1], r - win.rect[0], b - win.rect[1])

    # ---- chess
    def on_chess(self, order):
        """The game on the board in this window. It is read and played exactly, without the model: that one is a good reader, and a bad player."""
        from . import chesstable

        want = chesstable.wanted(order.text)
        if not want:
            self.tell(f"chess {order.text[:40]}: there is only play, move, show and look", False)
            return AGAIN
        if self.t.moved:
            self.look()
        self.table = self.table or chesstable.Table(self, self.chess)
        said_ = [line for line in self.task.splitlines() if not line.startswith("You asked:")]
        side = (
            next((one for line in reversed(said_) if (one := chesstable.side_of(line))), 0) or want.side
        )  # their own words count more than what the model makes of them
        done = False
        try:
            if want.kind == "play":
                said = self.table.play(side)
            elif want.kind == "move":
                said, done = self.table.move(want.move)
            elif want.kind == "show":
                if (
                    self.shown_for
                    and self.table.game
                    and not want.always
                    and (self.table.sit() or self.table.game.key) == self.shown_for[0]
                ):
                    return dict(
                        status="done", summary=self.shown_for[1]
                    )  # the arrow for this position is there. Asked for again, it would be the same one
                said, done = self.table.show(want.always, side), True
                if best := re.search(r"best move for the user, who is \w+: (.+?)\. ", said):
                    self.shown_for = self.table.game.key, f"Your best move: {best[1]}."
            else:
                said = self.table.tell()
        except chesstable.Lost as why:
            self.tell(f"chess {want.kind}: not done, {why}", False)
            return AGAIN
        self.t.moved, self.kept, self.good = self.t.moved or want.kind != "look", None, self.good + 1
        self.story.append(f"chess {want.kind}: {said}")
        return self.then(order, done)

    # ---- what counts next time as well
    def on_remember(self, order):
        """Something about the user, kept for good. “learn” is the same without having been asked for it."""
        from . import memory

        own, text = order.verb == "learn", order.text.strip()
        why = (
            "The user has switched that off"
            if own and not self.learns
            else memory.add("learned" if own else "fact", text)
        )
        if why:
            self.story.append(f"{order.verb}: not kept. {why}")
            return None if own else AGAIN
        self.about_them.append(text)
        self.good += 1
        self.story.append(f'{order.verb}: "{text[:160]}" is kept')
        self.emit("noted", text=text[:160], own=own)

    on_learn = on_remember

    def on_always(self, order):
        """The language of the messages or of the answers, from now on. It is a setting: Freefall's window keeps it."""
        from . import styles

        style, key = styles.chosen(order.text), "types_in" if order.name == "messages" else "answers_in"
        if style is None:
            self.tell(f"always {order.name}: {order.text} is no language that you know. Nothing was changed", False)
            return AGAIN
        if order.name == "answers" and styles.TIRED in self.context:
            if not self.t.whole:
                raise Later(self.on_always)
            if any(one.verb in ("type", "add", "here", "note") for one in self.t.orders):
                return None  # “type hi in English” is about that text, although they have named English before
        self.good += 1
        self.story.append(f"always {order.name}: {order.text} is set from now on")
        if key == "types_in":
            self.writes = style
        self.emit("style", key=key, value=style)

    def on_forget(self, order):
        from . import memory

        n = int(order.text)
        if not 0 < n <= len(self.about_them) or not self.about_them[n - 1]:
            self.tell(f"forget {n}: there is no such number in what you remember", False)
            return AGAIN
        text, self.about_them[n - 1] = self.about_them[n - 1], ""  # the other numbers stay as they are
        gone = memory.clear([("fact", text)])
        self.good += bool(gone)
        self.story.append(f"forget {n}: " + ("done" if gone else "that did not work, my memory is in use just now"))

    # ---- going somewhere
    def on_open(self, order):
        return self.went(order, order.text, *self.go(order.text))

    def on_search(self, order):
        from .launcher import search_url

        if tells(order.text) and not self.confirm(
            "There is something in this search that looks like a password or a number of yours. The search page would get it",
            "",
        ):
            self._check()
            self.tell("search: the user said no", False)
            return AGAIN
        return self.went(order, f'"{order.text[:80]}"', *self.visit(search_url("google", order.text[:300])))

    def went(self, order, where, what, sure):
        """`what`: what came of it, "" when nothing was opened."""
        if what:
            self.did()
            self.patient, self.good, self.kept = True, self.good + 1, None
            self.looked_up = self.looked_up or order.verb == "search"
        self.tell(f"{order.verb} {where[:120]}: {what or self.why}", bool(what))
        return self.then(order, sure)

    def go(self, name):
        """To an app, a window or a website. (what came of it, whether that is sure)"""
        from . import launcher as L, winutil as wu
        from .router import Plan, Router

        if self.t.moved:
            self.turned(*self.look())  # how this page looks when it is left
        if bar := SHELL.fullmatch(name.strip()):
            self.why = "the taskbar did not come up"
            return self.taskbar(tray=not bar[1])
        if (kept := re.fullmatch(r"\[?link (\d+)\]?", name.strip(), re.I)) and int(kept[1]) in self.links:
            return self.visit(self.links[int(kept[1])][1])  # the page itself gave this address
        if (
            kept
            and 0 < int(kept[1]) <= len(self.t.listing)
            and (url := self.leads(self.t.win, self.t.listing[int(kept[1]) - 1]))
        ):
            return self.visit(url)  # its number in the list was meant
        if (came := self.across(name)) is not None:
            return came
        url, self.why = self.address(name), "that did not work"
        if not url:
            if (hwnd := self.opened(name)) and wu.focus(hwnd, timeout=1.5):
                return "it is in front", True
            name = re.sub(r"\.exe$", "", name, flags=re.I)
            if name.casefold() == "notepad" and not NOTE.search(self.task):
                self.page()  # an empty one: the user's own notes are never typed into
                return "an empty page of it is in front", True
            if not L.resolve_app(name):
                if not L.closed_app(name):
                    self.why = "there is no app or window with that name. For a website, give its address"
                    from . import switching

                    one = switching.find(
                        re.sub(
                            r"(?i)\s*(?:\d|the other(?: one)?|other|another|different|second|next)\b\s*", " ", name
                        ).strip()
                        or name,
                        self.ui_pid,
                    )
                    if (
                        re.search(r"\d|other|different|second|next", name, re.I)
                        and one.win
                        and not one.several
                        and one.sure >= 0.8
                    ):
                        self.why = (
                            f"{self.name(one.win)} has only one window. When they want another one of it, they mean something inside of it: another chat, session or tab in its list. "
                            "Look for that in the list of this window, by what they called it before"
                        )
                    return "", False
                if not self.confirm(f"I would open {name}. It can change important things on this PC", ""):
                    self._check()
                    self.why = "the user said no"
                    return "", False
                L.allow(name)
                self.opened_up.append("app:" + name)
                if TERMINALS.search(L.closed_app(name)):
                    for exe in sorted(
                        wu.SHELL_EXES
                    ):  # the yes was for working in it. A window that is still closed to it would not even be found
                        self.permit(exe)
            result = Router.run(self, Plan("open_app", app=name, label=f"Open {name}"))
            self._check()
            if L.allowed(name) and wu.liftable(front := wu.foreground()):
                self.permit(front.exe)  # the yes was for this window
            if result["status"] not in ("done", "unverified"):
                self.why = f"that did not work. {result.get('summary') or ''}".strip()
                return "", False
            return (
                ("it is in front", True)
                if result["status"] == "done"
                else ("it was started. Look whether it is there", False)
            )
        host = self.host(url)
        if not (
            self.known_site(host)
            or self.spoken(host)
            or named(host, self.task)
            or self.sounds(url)
            or self.wanted(host)
        ):
            self.why = "refused, that does not belong to the task"
            return "", False
        if self.is_open(url, host):
            return "it was open already, and is in front now", True
        return self.visit(url)

    def across(self, name):
        """To a window that is open: by the name of its app, by its number behind that, or by words of its title. None when none is meant."""
        from . import launcher as L, switching

        if re.search(r"://|\.[a-z]{2,}(?:/|$)", name, re.I) or name.casefold().strip() == "notepad":
            return None  # an address, or an empty page
        found = switching.find(name, self.ui_pid)
        if found.how == "title" or found.sure < 0.97 and found.how != "number":
            if self.address(name) or L.resolve_app(name):
                return None  # a website or an app is called exactly like that
        if found.several:
            app = self.name(found.several[0])
            return (
                f"{app} has {len(found.several)} windows: {switching.numbered(app, found.several, self.t.win.hwnd)}. “open {app} 1” goes to the first one. When the right one is in front, write done",
                False,
            )
        if not found.win:
            return None
        self.why = f"{self.name(found.win)} is open, but it does not come to the front"
        what, there = switching.reach(found.win, self.ui_pid)
        return what, there

    def others(self, win):
        from . import switching

        return switching.told(win, self.ui_pid)

    def nearly(self):
        from . import switching

        try:
            return switching.nearly(self.words(), self.ui_pid)
        except (OSError, ValueError):
            return None

    def past_the_taskbar(self, order):
        """An open app in the taskbar, or the task view: the way over it is slow, and its little windows can neither be read nor used. So it goes to the window itself."""
        from . import switching

        row = meant(order, self.t.listing) if self.t.win.cls in BARS and not order.at else None
        if not row:
            return None
        if "taskview" in str(row.get("id") or "").casefold() or re.match(
            r"(?:task view|aktive anwendungen|vista de tareas|applications actives)", row["title"], re.I
        ):
            self.story.append(
                "The task view is not needed. Open are: "
                + ", ".join(switching.told(None, self.ui_pid))
                + ". “open NAME” goes there, with several windows “open NAME 2”"
            )
            return AGAIN
        if not (m := re.fullmatch(r"(.+?)\s+[-–]\s+(\d+)\s+\D+", row["title"])):
            return None
        some = switching.groups(self.ui_pid).get(m[1]) or (
            found.several or [found.win] * bool(found.win) if (found := switching.find(m[1], self.ui_pid)) else []
        )
        if len(some) > 1:
            self.story.append(
                f"{m[1]} has {len(some)} windows: {switching.numbered(m[1], some)}. “open {m[1]} 2” goes to the second one"
            )
            return AGAIN
        if not some or order.verb != "click":
            return None
        what, there = switching.reach(some[0], self.ui_pid)
        if not there:
            return None
        self.did()
        self.patient, self.good, self.kept = True, self.good + 1, None
        self.tell(f'click "{row["title"][:60]}": {what}')
        return AGAIN

    def opened(self, name):
        """A window with this name that is open: one of the task first."""
        from . import window_actions as WA, winutil as wu

        plain = name.casefold().strip()
        if hwnd := next(
            (h for known, h in reversed(self.been.items()) if known.casefold() == plain and wu.user32.IsWindow(h)), 0
        ):
            return hwnd
        return next(
            (
                w.hwnd
                for w in WA.app_windows(self.ui_pid)
                if plain in (self.name(w).casefold(), w.title.casefold()) and not wu.protected_reason(w)
            ),
            0,
        )

    @staticmethod
    def host(url):
        from urllib.parse import urlsplit

        return (urlsplit(url).hostname or "").removeprefix("www.")

    @staticmethod
    def known_site(host):
        """One of the big sites that Freefall can open by name anyway."""
        from .launcher import SEARCH, SITES

        known = {Eyes.host(url) for url in [*(site[0] for site in SITES.values()), *SEARCH.values()]}
        return host in known or any(host.endswith("." + one) for one in known)

    def spoken(self, host):
        """The user named this site: “play chess” is a request for lichess.org as well."""
        whole = stem = re.sub(r"[^a-z0-9]", "", host.rpartition(".")[0])
        for word in sorted(re.findall(r"[^\W_]{3,}", self.task.casefold()), key=len, reverse=True):
            stem = stem.replace(word, "")
        return stem != whole and (len(stem) < 4 or stem in FORM)

    def sounds(self, url):
        """The start page of a site that is called nearly like what the user said: the ear writes “Cloudstar” and “Cloud Fair” for Cloudflare. There is nothing in such an address that it could tell anybody."""
        from difflib import SequenceMatcher
        from urllib.parse import urlsplit

        parts = urlsplit(url)
        if parts.path.strip("/") or parts.query or parts.fragment:
            return False
        name = max((re.sub(r"[^a-z0-9]", "", part) for part in self.host(url).split(".")[:-1]), key=len, default="")
        words = re.findall(r"[^\W_]+", self.words().casefold())
        runs = {"".join(words[n : n + k]) for n in range(len(words)) for k in (1, 2, 3)}
        return len(name) > 4 and any(
            run[:2] == name[:2] and abs(len(run) - len(name)) < 4 and SequenceMatcher(None, run, name).ratio() >= 0.7
            for run in runs
        )

    def address(self, name):
        """The address of a website, "" when this is no website. It may tell its owner something, so behind the name of a site that is not
        one of the big ones there is only what the user said themselves."""
        from urllib.parse import quote, unquote_plus, urlsplit
        from . import launcher as L

        if FILE.search(name) and "/" not in name:
            return ""
        if re.match(r"https?://|(?:[\w-]+\.)+[a-z]{2,24}/", name, re.I):
            name = quote(name if "://" in name else "https://" + name, safe="%/:=&?~#+!$,;'@()*[]")
        found = L.resolve_url(name)
        if not found:
            return ""
        parts = urlsplit(found[0])
        rest = unquote_plus(" ".join((parts.path, parts.query, parts.fragment)))
        said = set(re.findall(r"[^\W_]+", self.task.casefold())) | FORM
        odd = [
            w
            for w in re.findall(r"[^\W_]+", rest.casefold())
            if len(w) > 2
            and w not in said
            and not any(len(s) > 3 and (w.startswith(s) or s.startswith(w)) for s in said)
        ]
        if tells(rest) or odd and not self.known_site(self.host(found[0])):
            return f"https://{parts.netloc}/"
        return found[0]

    def browser(self):
        """The one that the user works with."""
        from . import launcher as L, winutil as wu

        win = wu.last_used([w for w in wu.top_windows() if w.exe in L.BROWSER_EXES and w.title])
        return win.exe if win else "msedge.exe"

    def is_open(self, url, host):
        """The start page of a site is asked for, and the site is open in a tab: that one comes to the front, whatever page of the site it shows."""
        from . import browser_actions, launcher as L, winutil as wu
        from .media import address

        site = next((one for one in L.SITES.values() if one[0].rstrip("/") == url.rstrip("/")), None)
        if not site and not re.fullmatch(r"https?://[^/?#]+/?", url) or ANEW.search(self.task):
            return False
        word, home = site[1][0] if site else "", bool(re.fullmatch(r"https?://[^/]+/?", url))
        near = [one for one in L.SITES.values() if site and one[0] != site[0] and self.host(one[0]) == host]
        others = {self.host(one[0]) for one in L.SITES.values()} - {host}  # “YouTube Music” is not “YouTube”

        def belongs(at):
            return at == host or at not in others and bool(re.fullmatch(rf"\w{{1,3}}\.{re.escape(host)}", at))

        def fits(tab):
            title, _, _, at = tab
            named = bool(word and re.search(rf"\b{re.escape(word)}\b", title, re.I))
            if not at:
                return named  # this browser does not tell the address: it is looked at once the tab is in front
            if near:  # two sites at one address: Google is not Google Maps, but Google Maps has the word Google in it
                other = home and any(re.search(rf"\b{re.escape(one[1][0])}\b", title, re.I) for one in near)
                return belongs(at) and named and not other
            return belongs(at)

        open_now = [w for w in wu.windows_of(self.browser()) if w.title]
        away = [w for w in open_now if wu.user32.IsIconic(w.hwnd)]
        # Of a window that is put away the tabs cannot be read. Only one of them is brought back for that: a new page would come up in it anyway
        for win in [w for w in open_now if w not in away] + away[:1]:
            if win in away and not wu.focus(win.hwnd, timeout=2.0):
                continue
            try:
                tabs = [one for one in browser_actions.site_tabs(win) if fits(one)]
            except (OSError, ValueError, TimeoutError):
                continue
            # the one in front, else the one that was opened last
            tab = next((one for one in tabs if one[2]), tabs[-1] if tabs else None)
            if not tab or not wu.focus(win.hwnd, timeout=2.0):
                continue

            def guard():
                self._check()
                self._guard_fg(win.hwnd)

            try:
                if not tab[2] and not browser_actions.select_site(win, tab, guard):
                    continue
            except (OSError, ValueError, TimeoutError):
                continue
            end = time.monotonic() + 1.5
            while True:  # the address line follows the tab a moment later
                shown = address(win) or ""
                if belongs(self.host(shown if "://" in shown else "https://" + shown)):
                    return True
                if time.monotonic() > end:
                    break
                self._check()
                time.sleep(0.08)
        return False

    def at_home(self, shown, host):
        """Whether the address that a browser shows belongs to this site."""
        return bool(shown) and self.host(shown if "://" in shown else "https://" + shown) == host

    def within(self, win, url):
        """Go to another page in the same tab, as a person does it. Two tabs of one site would play or write at the same time."""
        from . import winutil as wu
        from .media import address

        self._guard_fg(win.hwnd)
        self._chord(0x11, ord("L"))
        end = time.monotonic() + 1.2
        while address(win, focused=True) is None:
            self._check()
            if time.monotonic() > end:
                return False
            time.sleep(0.05)
        self.put(win, url)
        self._guard_fg(win.hwnd)
        if address(win, focused=True) is None:
            return False
        self._check()
        wu.key_tap(0x2E)  # what the browser has added by itself
        self._check()
        wu.key_tap(0x0D)
        return True

    def visit(self, url):
        """Show a page: in this tab when it is on the same site, else in a new one. What comes is seen on the screen, so nobody waits for the last of it."""
        from . import bench, winutil as wu
        from .media import address

        exe, before, host = self.browser(), wu.foreground(), self.host(url)
        campaign, self.why = bench.load(), "that did not work. Windows could not open the browser"
        self.step(f"open {host}")
        self._check()
        here = before and before.exe == exe and before.hwnd == self.t.win.hwnd and self.at_home(address(before), host)
        if not (here and self.within(before, url)) and not wu.shell_open(
            exe, " ".join([*(campaign.edge_args if campaign else ()), url])
        ):
            return "", False
        old, began, moved, called = (before.hwnd, before.title) if before else (0, ""), time.monotonic(), False, False
        while (gone := time.monotonic() - began) < 10:
            self._check()
            win = wu.foreground()
            if (
                gone > 0.7
                and not called
                and not (win and win.exe == exe)
                and (behind := wu.last_used([w for w in wu.windows_of(exe) if w.title]))
            ):
                called = True  # Windows does not always let it come forward by itself
                wu.focus(behind.hwnd, timeout=1.0)
            if win and win.exe == exe:
                moved = moved or (win.hwnd, win.title) != old
                if (
                    (moved or gone > 2)
                    and win.title
                    and not re.match(r"(?:new tab|untitled|about:blank)\b", win.title, re.I)
                ):
                    there = address(win)
                    if there is None or self.at_home(there, host) or gone > 4:  # the last: it led on to another address
                        return f'the browser shows "{win.title[:80]}"', self.at_home(there, host)
            time.sleep(0.08)
        return "the browser got the address, but does not show it yet", False

    # ---- closing
    def on_close(self, order):
        win = self.t.win
        if not (CLOSES.search(self.task) or win.hwnd not in self.start_windows or self.wants("Close this window")):
            self.tell(
                "close: refused, this window was open before the task and the user did not ask to close it", False
            )
            return AGAIN
        from .window_actions import whole

        words = re.sub(r"(?m)^You asked: .*$", "", self.task)
        if win.hwnd in self.start_windows and not whole(words, win) and self.tabs_in(win):
            return self.on_tab(order)  # the words speak of what is in front, and never of the window with all its tabs
        return super().on_close(order)

    def tabs_in(self, win):
        """Whether closing means one tab: the window has several, or it is a browser, which would be gone with its last one."""
        tabs = self.runner().tabs_of(win)
        return tabs is None or len(tabs) > 1 or len(tabs) == 1 and win.exe in BROWSERS

    def runner(self):
        from .window_actions import Runner

        return Runner(self.emit, self.real, ui_pid=self.ui_pid)

    def on_tab(self, order):
        """Close the tab in front: one that came up during the task, or because the user wants it."""
        from .window_actions import Op, Stop

        win = self.t.win
        if win.exe not in BROWSERS and self.runner().tabs_of(win) == []:
            self.tell("close tab: this window has no tabs", False)
            return AGAIN
        first, now = self.first.get(win.hwnd, []), self.tabs(win)
        front = next((title for title, front in now if front), "")
        if (
            not CLOSES.search(self.task)
            and (len(now) <= len(first) or any(front[:40] == title[:40] for title, _ in first))
            and not self.wants("Close this tab")
        ):
            self.tell("close tab: refused, it was open before the task and the user did not ask to close it", False)
            return AGAIN
        from .window_actions import Asked

        try:
            good, said = self.runner().close_one(Op("close_tab", target="browser"), win)
        except (RuntimeError, Stop, Asked, OSError, ValueError, TimeoutError) as problem:
            self._check()
            good, said = False, str(problem)
        if good:
            self.did()
            self.good += 1
        self.tell(f"close tab: {said}", good)
        return AGAIN

    def on_others(self, order):
        """Only one tab of the browser stays."""
        from .window_actions import Asked, Op, Stop

        win = self.t.win
        if win.exe not in BROWSERS:
            self.tell("close other tabs: there is no browser in front", False)
            return AGAIN
        if not re.search(
            r"\b(?:clos\w*|shut|remov\w*|delet\w*|clear|only|keep|rid)\b|மட்டும்|தவிர|सिर्फ|केवल", self.task, re.I
        ) and not self.wants("Close all other tabs"):
            self.tell("close other tabs: refused, the user did not ask to close them", False)
            return AGAIN
        try:
            good, said = self.runner().browser(Op("close_others", target="browser", arg=order.text.lower()), win)
        except (RuntimeError, Stop, Asked, OSError, ValueError, TimeoutError) as problem:
            self._check()
            good, said = False, str(problem)
        if good:
            self.did()
            self.good, self.shutting, self.patient, self.kept = self.good + 1, False, True, None
            self.first.pop(win.hwnd, None)  # that they are gone is what was wanted
        self.tell(f"close other tabs: {said}", good)
        return self.then(order, good)

    # ---- the hands. A place in the picture is checked against the picture
    def beyond(self, win, order):
        """A control that the list does not show, because it leaves out the bars of a browser and the rest of a long window. The model knows that there is one."""
        from . import uia

        def plain(text):
            return re.sub(r"[\W_]+", "", text.casefold())

        try:
            found = shortlist(uia.on_screen(win, states=True), win.rect, False, True)
        except (OSError, ValueError, AttributeError):
            return None
        row = next(
            (
                r
                for r in found
                if r["kind"] in PRESS
                and r["enabled"]
                and len(plain(order.name)) > 2
                and plain(r["title"]) == plain(order.name)
            ),
            None,
        )
        return row and dict(row, beyond=True)

    def target(self, order):
        t = self.t
        if (
            not order.at
            and order.name
            and t.win.hwnd
            and order.verb in ("click", "double", "right", "hover")
            and meant(order, t.listing) is None
            and (win := self.window()).hwnd == t.win.hwnd
            and (row := self.beyond(win, order))
        ):
            return row, None
        if order.at and not t.view:
            self.show_it(t.win)
        if order.at and t.view:
            if not (0 <= order.at[0] < self.size[0] and 0 <= order.at[1] < self.size[1]):
                self.tell(
                    f"{order.verb} at {order.at[0]},{order.at[1]}: that is outside the picture, it is {self.size[0]} x {self.size[1]}",
                    False,
                )
                return None, None
            again_ = any(
                abs(x - order.at[0]) < 30 and abs(y - order.at[1]) < 30 for x, y in self.differed
            )  # it moves there all the time, such as a banner
            if not self.restless and not again_ and not self.same_there(order.at):
                self.differed.append(order.at)
                self.tell(f"{order.verb} at {order.at[0]},{order.at[1]}: not done, it looks different there now", False)
                return None, None
        return super().target(order)

    def same_there(self, at, reach=20):
        """Whether this place still looks as in the picture that the answer is about."""
        from PIL import Image, ImageChops, ImageStat
        from .ground import grab

        view, scale = self.t.view
        x, y = at
        box = max(0, x - reach), max(0, y - reach), min(self.size[0], x + reach), min(self.size[1], y + reach)
        left, top = self.t.win.rect[:2]
        old = Image.open(io.BytesIO(view)).crop(box).convert("L")
        try:
            now = (
                grab(tuple(round(edge + part / scale) for edge, part in zip((left, top, left, top), box)))
                .convert("L")
                .resize(old.size)
            )
        except (OSError, ValueError):
            return False
        return ImageStat.Stat(ImageChops.difference(old, now)).mean[0] < 45

    def shuts(self, order):
        """Whether this is the X in the corner of the window: it closes all of its tabs."""
        row = meant(order, self.t.listing) if not order.at else None
        l, t, r, b = self.t.win.rect
        if order.at and self.t.view:
            x, y = l + order.at[0] / self.t.view[1], t + order.at[1] / self.t.view[1]
        elif row and row["kind"] == BUTTON:
            x, y = row["rect"][0] + row["rect"][2] / 2, row["rect"][1] + row["rect"][3] / 2
        else:
            return False
        return (
            r - 60 < x <= r
            and t <= y < t + 44
            and bool(
                re.match(r"(?:the )?(?:x\b|clos|schlie|ferm|cerr)", (row["title"] if row else order.name) or "x", re.I)
            )
        )

    def on_click(self, order):
        if order.verb == "click" and self.t.win.hwnd in self.start_windows and self.shuts(order):
            return self.on_close(order)
        if order.verb == "click" and (went := self.past_the_taskbar(order)):
            return went
        button = (meant(order, self.t.listing) or {}) if order.verb == "click" and self.entered else {}
        name = button.get("title") or order.name or ""
        keeps = bool(self.entered and order.verb == "click" and KEEPS.match(name))
        if keeps and button.get("kind", BUTTON) in (BUTTON, SPLIT) and (refusal := self.proof(f'click "{name[:40]}"')):
            return refusal
        self.t.agreed, self.clicked, self.led = "", {}, False
        self.was_at = self.page_address(self.t.win) if order.verb != "right" and OPENS.search(self.words()) else ""
        self.holding = [k for k in ("ctrl", "shift", "alt") if k in order.text.split("+")]
        try:
            result = super().on_click(order)
        finally:
            self.holding = []
        if keeps and self.t.moved and not self.t.still and self.clicked.get("ok"):
            self.entered, self.refuted = {}, 0  # the next form begins anew
        if order.verb == "click" and not order.text and not order.at and self.t.still and not isinstance(result, dict):
            row = meant(order, self.t.listing)
            if (
                row
                and (url := self.leads(self.t.win, row))
                and self.story
                and self.story[-1].endswith("nothing on the screen changed")
            ):
                came, _ = self.visit(url)  # the page did nothing with it, but the link says where it leads
                if came:
                    self.did()
                    self.patient, self.good, self.kept, self.t.still, self.trouble = (
                        True,
                        self.good + 1,
                        None,
                        False,
                        max(0, self.trouble - 1),
                    )
                    self.story[-1] = (
                        f'click "{row["title"][:60]}": the page did not react, so the address of the link was opened: {came}'
                    )
                    result = AGAIN
        if (
            self.story and self.story[-1].endswith(": that did not work") and self.clicked.get("ok") is False
        ):  # the reason shows the way around it
            over = self.clicked.get("over")
            self.story[-1] += (
                f", another window lies over that place: {over}. Move that one away, close it if it came up by itself, or take another way"
                if over
                else ", it moved just then. Look where it is now"
                if self.clicked.get("stale")
                else ""
            )
        return result

    on_double = on_right = on_click

    def on_hover(self, order):
        """Only the pointer goes there: a menu opens, or a hint."""
        if went := self.past_the_taskbar(order):
            return went
        row, point = self.target(order)
        if not row and not point:
            return AGAIN
        x, y, w, h = row["rect"] if row else (*point, 0, 0)
        name, win, before = row["title"] if row else order.name or "that place", self.t.win, (self.t.win, self.t.rows)
        self.before_it(win, row["rect"] if row else None)
        if not self.held(lambda: self.hand((x + w // 2, y + h // 2), "hover")):
            self.tell(f'hover "{name[:60]}": that did not work', False)
            return AGAIN
        self.did()
        if (after := self.behind(order)) and after.verb in KEYS:  # the pointer only says where the next keys go
            self.good += 1
            self.story.append(f'hover "{name[:60]}": the pointer is there')
            time.sleep(0.04)
            return None
        what = self.effect(before, 0.9, takes=False)
        self.tell(f'hover "{name[:60]}": {what or "nothing opened"}', bool(what))
        return AGAIN

    def far_end(self, order):
        """In a drawing program the line that was just drawn stays selected, and a drag that begins at its end bends it instead of drawing the
        next one. So the next line begins at its other end. It looks the same."""
        first, last = order.at, order.to.at if order.to else None
        if not first or not last or not self.t.view:
            return None

        def there(q):
            return bool(self.stroke) and any(max(abs(q[0] - x), abs(q[1] - y)) < 10 for x, y in self.stroke)

        if there(first) and not there(last):
            order.at, order.to.at = last, first
            if order.points:
                order.points = order.points[::-1]
        return first, last

    def on_drag(self, order):
        """Along a path: a line in a paint program."""
        ends = self.far_end(order)
        if not order.points:
            said = (
                self.swift(order) if order.at and order.to and order.to.at and self.t.view else super().on_drag(order)
            )
            self.stroke = ends
            return said
        from . import winutil as wu

        if self.sought:
            return self.only_look("drag")
        win = self.t.win
        path = (
            [
                (round(win.rect[0] + x / self.t.view[1]), round(win.rect[1] + y / self.t.view[1]))
                for x, y in order.points
            ]
            if self.t.view
            else []
        )
        self.make_room(path)
        self._guard_fg(win.hwnd)
        if not path or not all(wu.part_of(wu.window_at(*q), win) for q in (path[0], path[len(path) // 2], path[-1])):
            self.tell("drag: refused, that path leaves the window", False)
            return AGAIN
        before = self.sign(win, self.t.rows)
        self.before_it(win)
        self.step("drag")
        self.hand(path[0], "drag")
        self.mine = path[-1]
        good = wu.trace(path, should_stop=self.stopped)
        self.did()
        good = self.changed(before) and good
        self.good += good
        self.stroke = ends
        self.tell(
            f"drag along {len(path)} points{f' ({order.name[:40]})' if order.name else ''}"
            + ("" if good else ": nothing on the screen changed"),
            good,
        )
        return None if good else AGAIN

    def swift(self, order):
        """From one place of the picture to another. A quick one is enough mostly. When the thing did not come along, it goes slowly once more: lists and the desktop need a moment to take hold."""
        from . import reflex

        if self.sought:
            return self.only_look("drag")
        win, k = self.t.win, self.t.view[1]
        l, t = win.rect[:2]
        if not reflex.able() or any(
            not (0 <= end.at[0] < self.size[0] and 0 <= end.at[1] < self.size[1]) for end in (order, order.to)
        ):
            return super().on_drag(order)
        ends = [(round(l + end.at[0] / k), round(t + end.at[1] / k)) for end in (order, order.to)]
        if any(
            BIN.search(r["title"])
            and r["rect"][0] <= x < r["rect"][0] + r["rect"][2]
            and r["rect"][1] <= y < r["rect"][1] + r["rect"][3]
            for r in self.t.listing
            for x, y in ends
        ):
            return super().on_drag(order)  # with its question
        self._check()
        self.make_room(ends)
        self._guard_fg(win.hwnd)

        def shown(x, y):
            self.mine = x, y
            self.emit("target", x=x, y=y, verb="drag", from_x=x, from_y=y)

        now = self.near(win)
        if not self.restless and (
            other := next((end for end in (order, order.to) if not self.as_seen(now, end.at)), None)
        ):
            self.differed.append(other.at)
            self.tell(f"drag at {other.at[0]},{other.at[1]}: not done, it looks different there now", False)
            return AGAIN
        before, was = (
            self.sign(win, self.t.rows),
            [reflex.flat(now[max(0, y - t - 40) : y - t + 40, max(0, x - l - 40) : x - l + 40]) for x, y in ends],
        )
        if not self.hurry:
            self.before_it(win)
        self.step("drag")
        hands = reflex.Fingers(win, shown, painted=self.painted())
        try:
            hands.drag([(x - l, y - t) for x, y in ends], 0.08)
        except (reflex.Halt, ValueError) as why:
            self.tell(f'drag "{order.name[:40]}": not done, {why}', False)
            return AGAIN
        self.did()

        def moved():
            new = self.near(win)
            return any(
                reflex.blobs(
                    reflex.between(
                        old, reflex.flat(new[max(0, y - t - 40) : y - t + 40, max(0, x - l - 40) : x - l + 40])
                    ),
                    6,
                )
                for old, (x, y) in zip(was, ends)
            )

        end = time.monotonic() + 0.25
        while not (good := moved()) and time.monotonic() < end:
            self._check()
        if not good:
            good = self.pull(win, *ends) and moved()
        if good and not self.hurry:
            good = self.changed(before)
        self.good += good
        self.tell(
            f'drag "{order.name[:40] or "from " + ",".join(str(round(v)) for v in order.at)}" to "{order.to.name[:40] or ",".join(str(round(v)) for v in order.to.at)}"'
            + ("" if good else ": nothing on the screen changed"),
            good,
        )
        return None if good else AGAIN

    def near(self, win):
        """The window as it is now, all of it in one look. A look takes a sixtieth of a second, however large it is."""
        from . import reflex

        if not self.lens or self.lens.rect != tuple(win.rect):
            self.shut_lens()
            self.lens = reflex.Screen(tuple(win.rect))
        return self.lens.grab()

    def shut_lens(self):
        if self.lens:
            self.lens.close()
        self.lens = None

    def as_seen(self, now, at, reach=20):
        """Whether a place still looks as in the picture that the answer is about. `now`: from near()"""
        import cv2
        import numpy as np

        view, scale = self.t.view
        if self.old is None or self.old[0] is not view:
            self.old = view, cv2.imdecode(np.frombuffer(view, np.uint8), cv2.IMREAD_GRAYSCALE)
        old, (x, y) = self.old[1], at
        l, t, r, b = (
            max(0, int(x) - reach),
            max(0, int(y) - reach),
            min(old.shape[1], int(x) + reach),
            min(old.shape[0], int(y) + reach),
        )
        part = now[
            round(t / scale) : max(round(t / scale) + 1, round(b / scale)),
            round(l / scale) : max(round(l / scale) + 1, round(r / scale)),
        ]
        if r - l < 2 or b - t < 2 or not part.size:
            return False
        part = cv2.resize(cv2.cvtColor(part, cv2.COLOR_BGRA2GRAY), (r - l, b - t), interpolation=cv2.INTER_AREA)
        return float(cv2.absdiff(old[t:b, l:r], part).mean()) < 45

    def on_press(self, order):
        if order.name == "ask":  # it opens a command line, ends an app or locks the PC
            what = {"win+l": "I would lock the PC. After that I can't hear you until somebody unlocks it"}.get(
                order.text, f"I would press {order.text}"
            )
            if not self.confirm(what, ""):
                self._check()
                return dict(status="done", summary="Okay, I left it.")
            if order.text == "win+l":
                import ctypes

                ctypes.windll.user32.LockWorkStation()
                return dict(status="done", summary="The PC is locked.")
        from . import winutil as wu

        if order.text.partition(" x")[0] in ("win+tab", "ctrl+alt+tab"):
            from . import switching

            self.story.append(
                f"press {order.text}: not needed. Open are: "
                + ", ".join(switching.told(None, self.ui_pid))
                + ". “open NAME” goes there, with several windows “open NAME 2”. When they only want to know them, write done and name them"
            )
            return AGAIN
        if m := re.fullmatch(r"alt\+tab(?: x(\d+))?", order.text):
            from . import switching

            if win := switching.before(self.ui_pid, int(m[1] or 1)):
                what, there = switching.reach(win, self.ui_pid)
                self.did()
                self.good, self.kept = self.good + there, None
                self.tell(f"press {order.text}: " + (what or f"{self.name(win)} does not come to the front"), there)
                return AGAIN
        if self.strayed(f"press {order.text}"):
            return AGAIN
        keeps = order.text in ("ctrl+s", "ctrl+enter") or (
            order.text == "enter"  # behind the title of an entry it saves, behind its day it only takes the day
            and not re.search(r"\d", self.entered.get(getattr(self, "cursor", ""), "0"))
            and any(r["kind"] in (BUTTON, SPLIT) and KEEPS.match(r["title"]) for r in self.t.rows)
        )
        if (
            keeps
            and self.entered
            and self.t.win.exe != "notepad.exe"
            and (refusal := self.proof(f"press {order.text}"))
        ):
            return refusal
        if order.text.startswith("enter") and (
            self.t.win.exe in wu.SHELL_EXES or any(r.get("console") for r in self.t.rows)
        ):
            self.countdown("Run")  # whoever speaks now stops it
            if any(r.get("console") for r in self.t.rows):
                return self.command(order)
        if self.painted() and (after := self.behind(order)) and after.verb in KEYS:
            # Such an app takes one key after the other from a queue. What came of them shows after the last one
            self.hit(order.text)
            self.did()
            self.good += 1
            self.story.append(f"press {order.text}: pressed")
            time.sleep(0.05)
            return None
        return super().on_press(order)

    def command(self, order):
        """Enter in a terminal: the command runs. What comes of it stands in the list, so it is waited for as long as that does not take long."""
        self.hit(order.text)
        self.did()
        over = self.run_out(5)
        self.kept, self.good = None, self.good + 1
        self.t.did.append("the command has run" if over else "the command runs")
        self.story.append(
            f"press {order.text}: "
            + (
                "the command is finished. What came out stands in “command line”"
                if over
                else "the command is still running, or it asks something: see the end of “command line”. “wait” waits until it is finished"
            )
        )
        return AGAIN

    def run_out(self, seconds, quiet=4.0):
        """Wait until the command in this terminal is finished: it stands there ready for the next one. False when it goes on, or when nothing more comes for a while: then it may ask something."""
        from . import uia

        end, last, since = time.monotonic() + seconds, None, time.monotonic()
        while time.monotonic() < end:
            self._check()
            try:
                text = (uia.console(self.t.win) or ("", ""))[1].rstrip()
            except (OSError, ValueError):
                return False
            if text != last:
                last, since = text, time.monotonic()
            elif time.monotonic() - since > (0.45 if PROMPT.search(text) else quiet):
                return bool(PROMPT.search(text))
            time.sleep(0.08)
        return False

    def on_here(self, order):
        if self.strayed("type"):
            return AGAIN
        if pane := next((r for r in self.t.rows if r.get("console")), None):
            if DESTROYS.search(order.text) and not (
                self.wished("delete") or self.wants(f"run the command: {order.text}")
            ):
                self.tell(
                    f'type "{order.text[:60]}": refused, that takes something away, and the user did not ask for it. When the task cannot go on without it, write ask',
                    False,
                )
                return AGAIN
            if self.focused(0)[0] not in ("line", "field"):
                self.press_on(self.t.win, pane)  # a tab or a button had the keyboard
        order.text = self.with_links(order.text)
        if left := self.streamed("type", plain(order.text)):
            if left[1]:
                self.put(*left)
            self.did()
            self.tell(f'type "{order.text[:60]}" where the cursor was')
            said = None
        else:
            said = super().on_here(order)
        if not said:
            self.t.did.append(f'new: text "{order.text[:200]}"')
            self.t.typed.append(order.text)
        return said

    def on_select(self, order):
        return AGAIN if self.strayed("select") else super().on_select(order)

    def fill(self, win, row, text, replace):
        """A password field takes what is written, and tells nobody what is in it. Whether something is in it can be seen."""
        if row.get("console"):
            if self.focused(0)[0] != "line" and not self.press_on(win, row):
                return False
            self.put(win, text, (0x10, 0x0D))
            return True
        if not row.get("sealed"):
            return super().fill(win, row, text, replace)
        from . import uia
        from .router import VK_CONTROL

        if not self.press_on(win, row):
            return False
        end = time.monotonic() + 1
        while uia.focus_name(win)[0] != "secret" and time.monotonic() < end:
            time.sleep(0.04)
        self._guard_fg(win.hwnd)
        if uia.focus_name(win)[0] != "secret":
            return False
        self._chord(VK_CONTROL, ord("A"))
        self.write(text)
        self.seals = None, 0.0, []
        return (
            next((one["filled"] for one in uia.sealed(win) if one["focused"]), None) is not False
        )  # None: this app does not say so

    def here(self, text):
        """Where the cursor is. In a password field nothing shows what was written there."""
        if self.focused()[0] != "secret":
            return super().here(text)
        win = self.window()
        self._guard_fg(win.hwnd)
        self.write(text)
        self.seals = None, 0.0, []
        return True

    def press_on(self, win, row, how="click"):
        if row.get("small"):
            return self.press_small(win, row, how)
        self.before_it(win, row["rect"])

        def act():
            if how == "click" and not self.holding and (url := self.leads(win, row)):
                self.led = self.elsewhere(win, url)
                if self.follow(win, row):
                    return True
            now, front, scrolled = row, win, False
            for _ in range(4):
                (x, y, w, h), edge = now["rect"], self.around(front, now["rect"])
                l, t, r, b = max(x, edge[0]), max(y, edge[1]), min(x + w, edge[2]), min(y + h, edge[3])
                if r - l < 2 or b - t < 2:
                    return False

                def still():
                    if now.get("beyond"):
                        return True  # it was read a moment ago, and the list does not have it
                    seen = again(now, self.read(front))
                    return bool(seen and max(abs(p - q) for p, q in zip(seen["rect"], now["rect"])) <= 3)

                spot = self.free_spot(front, (l, t, r, b))
                if self.hidden(front, now, spot):
                    if not scrolled:  # it stands at the edge of a list, or below something: first it has to be seen
                        scrolled = True
                        if self.bring(front, now):
                            front, rows = self.look()
                            self.before_it(front, now["rect"])
                            now = again(now, rows) or now
                            continue
                    if how == "click" and not self.holding and self.press_itself(front, now):
                        return True
                self.clicked = self.tap(front, spot, how, still)
                self._check()
                if self.clicked["ok"]:
                    return True
                if not self.clicked.get("stale"):
                    return False
                front, rows = self.look()  # nothing was clicked. It moved: find it again
                now = again(now, rows)
                if not now:
                    return False
            return False

        return self.held(act)

    @staticmethod
    def around(win, rect):
        """The edges within which this control can be seen: those of its window, or of the menu that it is in. That one may hang over the edge of the window."""
        from . import winutil as wu

        x, y, w, h = rect
        if x >= win.rect[0] and y >= win.rect[1] and x + w <= win.rect[2] and y + h <= win.rect[3]:
            return win.rect
        over = [
            one.rect
            for one in wu.popups(win)
            if one.rect[0] - 4 <= x and one.rect[1] - 4 <= y and x + w <= one.rect[2] + 4 and y + h <= one.rect[3] + 4
        ]
        return min(over, key=lambda r: (r[2] - r[0]) * (r[3] - r[1]), default=win.rect)

    @staticmethod
    def hidden(win, row, spot):
        """Whether something else lies at this place of a page: the control is at the edge of a list that scrolls, or under a banner. A click would go to that."""
        from . import uia

        if getattr(win, "cls", "") != "Chrome_WidgetWin_1":
            return False
        try:
            found = uia.at(win, *spot)
        except (OSError, ValueError):
            found = None
        if not found:
            return False  # nobody can tell
        (x, y, w, h), (a, b, c, d) = row["rect"], found["rect"]
        name, there = " ".join(row["title"].split()).casefold(), " ".join(str(found["title"]).split()).casefold()
        inside = a >= x - 4 and b >= y - 4 and a + c <= x + w + 4 and b + d <= y + h + 4
        return not (
            inside
            or name
            and name == there
            or name
            and there
            and found["kind"] in PRESS
            and (name in there or there in name)
        )

    def bring(self, win, row):
        """Scroll until this control can be seen. False when the page cannot do that."""
        from . import uia

        try:
            good = uia.into_view(win, row["kind"], " ".join(row["title"].split()), row["rect"])
        except (OSError, ValueError):
            return False
        if good:
            self.kept = None
            time.sleep(0.12)  # many pages glide
        return good

    def press_itself(self, win, row):
        """What cannot be reached with the pointer is pressed as with the Enter key."""
        from . import uia

        try:
            good = uia.press(win, row["kind"], " ".join(row["title"].split()), row["rect"])
        except (OSError, ValueError):
            return False
        if good:
            self.clicked = dict(ok=True)
            self.emit("action", line="press a control itself", status="ok")
        return good

    def leads(self, win, row):
        """The address that this control only leads to, "" when it is no such link or does something as well."""
        address = str((row or {}).get("value") or "")
        return (
            address
            if row
            and row["kind"] == LINK
            and win.exe in BROWSERS
            and re.match(r"https?://\S+$", address)
            and looks(row)
            and not COMMIT.match(row["title"])
            else ""
        )

    def risky(self, name, row=None):
        """“How to delete a post” is the title of a page. Whoever opens it deletes nothing."""
        return (
            False if row and len(row["title"].split()) > 2 and self.leads(self.t.win, row) else super().risky(name, row)
        )

    def follow(self, win, row):
        """A link is followed itself, and not some place on it: the middle of a card may be a picture that opens something else, and pages move while they load."""
        from . import uia, winutil as wu

        front, (x, y, w, h) = wu.foreground(), row["rect"]
        if wu.input_desktop().lower() != "default" or not front or front.hwnd != win.hwnd or wu.protected_reason(front):
            return False  # the click tells why
        self.hand(
            (
                min(max(x + w // 2, win.rect[0] + 1), win.rect[2] - 1),
                min(max(y + h // 2, win.rect[1] + 1), win.rect[3] - 1),
            ),
            "click",
        )  # the user sees where it goes
        self._check()
        try:
            good = wu.user32.GetForegroundWindow() == win.hwnd and uia.follow(win, row["title"], row["rect"])
        except (OSError, ValueError):
            good = False
        if good:
            self.clicked = dict(ok=True)
            self.emit("action", line="follow a link", status="ok")
        return good

    def press_at(self, win, point, how="click"):
        if (self.hurry or self.serial) and how == "click" and not self.holding:
            return self.quick_tap(win, point)
        self.before_it(win)
        self.loose = "place"
        self.free_spot(win, (point[0] - 3, point[1] - 3, point[0] + 3, point[1] + 3))

        def act():
            self.clicked = self.tap(win, point, how)
            self._check()
            return self.clicked["ok"]

        return self.held(act)

    def quick_tap(self, win, point):
        """One of several clicks that were planned from one picture. The place was compared with it just now."""
        from . import reflex

        if not self.hurry:  # the last one: what came of them all is looked at
            self.before_it(win)
            self.loose = "place"

        def shown(x, y):
            self.mine = x, y
            self.emit("target", x=x, y=y, verb="click", from_x=x, from_y=y)

        self._check()
        try:
            reflex.Fingers(win, shown).click(point[0] - win.rect[0], point[1] - win.rect[1])
        except (reflex.Halt, ValueError) as why:
            self.clicked = dict(ok=False, why=str(why))
            return False
        self.clicked = dict(ok=True)
        self.emit("action", line=f"click at {point[0]} {point[1]}", status="ok")
        return True

    def tap(self, win, point, how="click", still=None):
        """One click, and right before it the checks that count: the window in front, what lies under the pointer, and that the screen is still
        the one that the model has seen. `still`: asks the app itself where its control is, when the screen has moved since."""
        from . import winutil as wu

        x, y = point

        def no(why, **more):
            return dict(more, ok=False, why=why)

        fg = wu.foreground()
        if wu.input_desktop().lower() != "default" or not fg or wu.protected_reason(fg):
            return no("this window is closed to me")
        if fg.hwnd != win.hwnd:
            return no("the window in front changed", stale=True)
        under = wu.window_at(x, y)
        if under and self.ui_pid and under.pid == self.ui_pid:
            self.emit("aside")  # Freefall's own status bar lies there: it steps aside
            end = time.monotonic() + 0.8
            while under and under.pid == self.ui_pid and time.monotonic() < end:
                time.sleep(0.01)
                under = wu.window_at(x, y)
        if not wu.part_of(under, fg) or self.ui_pid and under.pid == self.ui_pid:
            return no("another window lies there", over=under.app if under else "")
        if not self.hand(point, how):
            return no("stopped")
        if (self.restless or differs(self.shot, glance(win.rect), self.under)) and still and not still():
            return no("it moved", stale=True)
        if self.stopped() or wu.user32.GetForegroundWindow() != win.hwnd or not wu.part_of(wu.window_at(x, y), fg):
            return no("stopped" if self.stopped() else "the window in front changed", stale=not self.stopped())
        keys = [dict(ctrl=0x11, shift=0x10, alt=0x12)[k] for k in self.holding]
        try:
            for vk in keys:
                wu._send([wu._key(vk, False)])
            if how == "right":
                wu.right_click()
            else:
                wu.left_click()
                if how == "double":
                    time.sleep(0.06)
                    wu.left_click()
        finally:
            for vk in reversed(keys):
                wu._send([wu._key(vk, True)])
        self.emit("action", line=f"{how} at {x} {y}", status="ok")
        return dict(ok=True)

    def hand(self, point, how):
        """The pointer of Windows goes there. Until the task is over it looks like the agent's own, and it sets out from where that one was."""
        from . import winutil as wu

        x, y = point
        was = wu.cursor()
        self.emit("target", x=x, y=y, verb=how, from_x=was[0], from_y=was[1])
        if self.mine and max(abs(was[0] - self.mine[0]), abs(was[1] - self.mine[1])) > 8:
            wu._send([wu._move_input(*self.mine)])
            end = time.monotonic() + 0.03
            while max(abs(p - q) for p, q in zip(wu.cursor(), self.mine)) > 3 and time.monotonic() < end:
                time.sleep(0.002)
        self.mine = x, y
        return wu.glide(x, y, speed_px_s=11000, min_s=0.05, max_s=0.12, should_stop=self.stopped)

    def make_room(self, points):
        """Before something is drawn or dragged: nothing small may lie over the way."""
        from . import winutil as wu

        small = {one.hwnd for one in self.small}
        if small and any((under := wu.window_at(*q)) is not None and under.hwnd in small for q in points):
            self.clear_way(
                (
                    min(q[0] for q in points),
                    min(q[1] for q in points),
                    max(q[0] for q in points) + 1,
                    max(q[1] for q in points) + 1,
                )
            )

    def pull(self, win, start, end):
        from . import winutil as wu

        self.make_room([tuple(round(a + (b - a) * n / 8) for a, b in zip(start, end)) for n in range(9)])
        self.before_it(win)
        was = wu.cursor()
        self.emit("target", x=end[0], y=end[1], verb="drag", from_x=was[0], from_y=was[1])
        self.mine = tuple(end)
        return super().pull(win, start, end)

    def roll(self, win, row, way):
        from .window_actions import wheel

        self.before_it(win)
        x, y, w, h = (
            row["rect"] if row else (win.rect[0], win.rect[1], win.rect[2] - win.rect[0], win.rect[3] - win.rect[1])
        )
        point, notches = self.wheel or (None, 5)
        if self.hand(point or self.free_spot(win, (x, y, x + w, y + h)), "scroll"):
            self.step("scroll " + way)
            wheel(notches if way in ("down", "right") else -notches, sideways=way in ("left", "right"))

    def hit(self, combo):
        from . import winutil as wu

        self.before_it(wu.foreground() or self.t.win)
        self.loose = "key" if PLAIN.fullmatch(combo) else ""
        super().hit(combo)

    def put(self, win, text, newline=(0x0D,)):
        self.typing = True
        super().put(win, text, newline)
        self.typing = False


READY = None  # what was seen when the user began to speak
STARTED = None  # what was opened while they were still speaking: (when, name, what came of it, whether that is sure)
HASTE = 1.5  # seconds that such an opening may take once the task itself is there. Then the task looks for itself
LOOKS_FOR = re.compile(r"\b(?:and|then)\s+(?:search(?:\s+for)?|look\s+(?:for|up))\s+(.+?)[.!?\s]*$", re.I)


class Quiet:
    """Nobody to listen to."""

    talking = speaking = False
    words, heard = (), 0


def holds(ready):
    """Whether what was seen beforehand is still so, as a word for the log, and what the window looks like now: “used” when it is, “moves” when only
    a film or the like goes on. Anything else says why it is of no use any more."""
    from . import winutil as wu

    if not ready:
        return "none", None
    at, win, _, view, _, shot, loading, moves = ready
    if time.monotonic() - at > 20:
        return "old", None
    if loading or not view:
        return "loading", None
    front = wu.foreground()
    if not front or (front.hwnd, front.title, front.rect) != (win.hwnd, win.title, win.rect):
        return "window", None
    now = glance(win.rect)
    return "used" if not differs(shot, now) else "moves" if moves else "changed", now


def prepare(own, again=False):
    """The user begins to speak: look already, on this PC only. When the screen is still the same once their words are there, the question goes
    at once. Nothing is clicked, no window is moved, and it is forgotten when nothing comes of it.
    `again`: they pause, and that may have been all. Look once more when something is different by now."""
    global READY
    from . import names, winutil as wu

    if again and holds(READY)[0] in ("used", "moves"):
        return
    READY = None
    win = wu.foreground()
    if not win or not names.usable(win, own, wu.AI_CHAT_EXES, sign_in=True) or wu.user32.IsHungAppWindow(win.hwnd):
        return
    try:
        one = Eyes(
            lambda *_, **more: None, lambda: False, ear=Quiet(), ask=None, confirm=None, apps=(), task="", ui_pid=own
        )
        win, rows = one.look()
        if win.hwnd:
            view = one.picture(win, rows)
            READY = (
                time.monotonic(),
                win,
                rows,
                view,
                one.size,
                one.shot,
                one.loading,
                differs(one.shot, glance(win.rect)),
            )
    except Exception:
        READY = None  # the task looks for itself


def begin(own, name, said, hurried):
    """The user is still speaking, and has already said what to open. `hurried()`: whether the task itself has come, and has more to do. Then it
    does not wait long any more. What came of it is told to that task."""
    global READY, STARTED
    from . import launcher as L, winutil as wu

    ready, READY, STARTED = READY, None, None
    if name.startswith("minimize:"):
        win = next((w for w in wu.top_windows() if w.hwnd == int(name[9:])), None)
        if there := bool(win and wu.put_away(win.hwnd)):
            STARTED = time.monotonic(), said, f"{WA_name(win)} is minimized", None
        return there
    if name.startswith("window:"):  # “go to the other Claude window”
        from . import switching

        win = next((w for w in wu.top_windows() if w.hwnd == int(name[7:])), None)
        what, there = switching.reach(win, own) if win else ("", False)
        if there:
            STARTED = (
                time.monotonic(),
                said,
                f"{WA_name(win)} is in front{f', window {switching.quoted(win)}' if 'It has' in what else ''}",
                None,
            )
        return there
    if (
        ready
        and name not in {*L.SITES, *L.APPS}
        and any(r["kind"] in PRESS and r["title"].strip().casefold() == name for r in ready[2])
    ):
        READY = ready
        return False  # “open settings”: there is a button with this name in front of them
    began = time.monotonic()
    one = Eyes(
        lambda *_, **more: None,
        lambda: hurried() and time.monotonic() - began > HASTE,
        ear=Quiet(),
        ask=None,
        confirm=lambda *_: False,
        apps=(),
        task=said,
        ui_pid=own,
    )
    from .router import _Stopped

    try:
        what, sure = one.go(name)
    except _Stopped:
        what, sure = "it was started, and is still on its way", False
    except Exception:
        what, sure = "", False
    if what:
        STARTED = time.monotonic(), name, what, sure
    wu.release_modifiers()
    return bool(what)


def WA_name(win):
    from .window_actions import display_name

    return display_name(win)


def only_that(task):
    """The result when the user wanted nothing but what was opened while they spoke, and it is there."""
    global STARTED
    from . import launcher as L, mind

    if STARTED and STARTED[3] is None:  # a window that was asked for plainly
        (_, said, what, _), STARTED = STARTED, None
        if task.partition("\n")[0].strip() == said.strip():
            return dict(status="done", summary=what + ".")
        return None
    if (
        not STARTED
        or time.monotonic() - STARTED[0] > 20
        or not mind.only_opens(task)
        or mind.opening(task, True) != STARTED[1]
    ):
        return None
    _, name, _, sure = STARTED
    if not sure and L.resolve_url(name):
        return None  # a page that led somewhere else: somebody has to look at it
    STARTED = None
    name = found[0] if (found := re.search(re.escape(name), task, re.I)) else name.title()
    return (
        dict(status="done", summary=f"{name} is open.")
        if sure
        else dict(status="unverified", summary=f"{name} was started.")
    )


def warm():
    """Load and try everything once, so that the first look of a task is as fast as the next ones. Only the bar at the bottom of the screen
    is looked at, and what is on it is forgotten at once."""
    from . import launcher, uia, winutil as wu

    launcher.known_apps()
    try:
        bar = wu.info(wu.user32.FindWindowW("Shell_TrayWnd", None))
        differs(glance(bar.rect), glance(bar.rect))
        uia.on_screen(bar, states=True)
        Eyes.playing()
    except (OSError, ValueError, AttributeError):
        pass


class Every(set):
    """The apps of this task: whatever comes to the front is looked at."""

    def __contains__(self, _):
        return True
