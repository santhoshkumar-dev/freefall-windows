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
import time
from types import SimpleNamespace

from .agent import AGAIN, COMMIT, EFFORT, NOTE, SEEKS, Agent
from .cloud_drive import secret
from .intent import strong
from .listed import BROWSERS, HINT, PRESS, TAB, TIPS, named, parse, public, sight, written

TURNS = 400                 # questions for one task
LONG = 1800                 # seconds until it asks whether to go on
PATIENCE = 4.0              # seconds it holds still for a voice from which no words come
SMALL = 160, 100            # the size of the grey pictures that are only compared here, and never sent
PLAIN = re.compile(r"(?:up|down|left|right|space|[a-z0-9])(?: x\d+)?")        # keys as in a game: what they do shows at once
CLOSES = re.compile(r"\b(?:close|quit|exit|shut|get rid of)\b", re.I)
MOVED = "something on it moved"         # what agent.py says when no control tells what changed
# What works when nothing that may be used is in front.
# How a line of the story ends, in one word for the log. No name and no text of the user is in it.
CODES = [(re.compile(words), code) for words, code in ((r"lies over", "covered"), (r"moved just then", "moved"), (r"nothing in the list has that name", "unlisted"), (r"not there any more", "gone"),
                                                       (r"another window had come up", "window"), (r"outside the picture", "outside"), (r"looks different there", "differs"), (r"\brefused\b", "refused"),
                                                       (r"nothing on the screen changed|nothing changed", "nothing"), (r"the picture (?:changed|moves)", "picture"), (r"not done", "undone"), (r"did not work", "failed"))]
AWAY = {"now", "open", "search", "note", "say", "ask", "done", "stuck", "volume", "media", "keep", "more", "none", "wait"}
WEIGHS = {"ctrl+s", "ctrl+v", "ctrl+x", "delete", "ctrl+enter", "alt+s"}        # keys that change something of the user's
NOTHING = SimpleNamespace(hwnd=0, pid=0, exe="", title="", app="nothing", rect=(0, 0, 0, 0))
# Words that addresses are built with. They tell nobody anything.
FORM = set("search results result query index html htm php aspx wiki page pages title place places watch list home game games play online new http https www com org net web "
           "route directions map maps dir from for the and category tag view item items store shop product products news article articles topic topics help docs".split())


FILE = re.compile(r"\.(?:exe|pdf|docx?|xlsx?|pptx?|txt|md|csv|jpe?g|png|gif|zip|rar|mp3|mp4|wav|html?)$", re.I)      # the name of a file, and not of a website


class Heard(Exception):
    """The user said something, or began to. What was planned before that is not done any more."""


def glance(rect):
    """A small grey picture of a part of the screen, to see whether something moved. It never leaves this PC."""
    from .window_actions import _grab
    return _grab(rect)


def differs(a, b, skip=None):
    """Whether two of these small pictures show something different. A blinking cursor is not enough.
    `skip`: a part that does not count, such as the button under the pointer."""
    from PIL import ImageChops, ImageDraw
    if a is None or b is None or a.size != b.size:
        return False
    dots = ImageChops.difference(a, b).point([0] * 12 + [255] * 244)
    if skip:
        ImageDraw.Draw(dots).rectangle(skip, fill=0)
    return dots.histogram()[255] > 6


def empty(shot):
    """Nothing is drawn yet below the bars of a browser."""
    low, high = shot.crop((0, 18, *SMALL)).getextrema()
    return high - low < 12


class Eyes(Agent):
    def __init__(self, emit, stopped, *, ear, scope=lambda text: set(), memo=None, **more):
        super().__init__(emit, stopped, memo=memo, **more)
        self.ear, self.real, self.scope = ear, self.stopped, scope
        self.context = str((memo or {}).get("context") or "")
        self.apps = Every(self.apps)
        self.t = SimpleNamespace(win=NOTHING, rows=[], listing=[], view=None, orders=[], moved=False, still=False, agreed="", sure=True)
        self.turns = 0
        self.noted = None               # the note that was written
        self.bare = ""                  # why what is in front may not be used
        self.shot = self.shot0 = None   # the window in small: as it was seen last, and before the action that is being looked at
        self.under = None               # the part of it that the pointer is on
        self.restless = False           # it changes by itself: a film, an advertisement, a game that runs
        self.pictured, self.loose = False, ""   # only the picture told that something changed; the last action was a "key" of a game or a "place" in the picture
        self.scenes = []                # (number, what a window of this task looked like)
        self.broke = self.typing = self.patient = False
        self.patience = PATIENCE
        self.late = self.back_to = None         # the task and the story before the last words came
        self.ahead = self.counted = self.expect = 0         # the window in front at the last look, what was done by then, and the one that a key is for
        self.size, self.why = None, ""
        self.weighty = False            # something of the user's was changed: somebody else looks at the result too
        self.good = 0                   # actions of this answer that did something
        self.first = {}                 # the tabs of each browser window, when it was seen first
        self.start_windows = self.windows()

    # ---- the task
    def work(self, seconds=LONG):
        result = super().work(seconds)
        result["heard"] = self.ear.heard
        if self.noted:
            result["note"] = self.noted
        return result

    def _work(self, end):
        seen = {}
        for _ in range(TURNS):
            if time.monotonic() > end:
                break
            try:
                result = self.turn(seen)
            except Heard:
                self.listen()
                if self.late:
                    seen.clear()        # “do it again” is no going round in circles
                continue
            if result:
                return result
        return dict(status="asked", summary="I have been at this for a long time. Shall I go on?")

    def listen(self):
        """What was said meanwhile belongs to the task from now on."""
        self.stopped, self.loose, self.kept = self.real, "", None
        if self.typing:
            self.typing = False
            self.story.append("The text was typed only in part, because the user began to speak")
        words = self.ear.taken()
        self.late = (self.task, len(self.story)) if words else None
        for text in words:
            self.named_apps = set(self.named_apps) | self.scope(text)
            self.story.append(f'The user said: "{text[:300]}"')
            first, _, rest = self.task.partition("\n")
            self.task = "\n".join(part for part in (first, (rest + f'\nThen the user said: "{text}"').strip()[-3000:]) if part)
        if words:
            self.patience = PATIENCE
            self.trouble = self.doubts = 0
            self.sought, self.found, self.asked_again = False, "", False
            self.places.clear()

    def turn(self, seen):
        """Look, ask, do. A result, or None when there is more to do."""
        began = time.monotonic()
        win, rows = self.look(first=not self.turns)
        self.turns += 1
        self.belongs(win)
        self._check()
        if self.refuses(win, rows):
            return None
        if win.hwnd:
            self.turned(win, rows)
        view = self.picture(win, rows) if win.hwnd else None
        self.still(win)
        scene = self.scene()
        self.spot = win.exe, frozenset((r["kind"], re.sub(r"\d+", "", r["title"]), r["selected"], r.get("toggle")) for r in rows), scene
        self.places[self.spot] += 1
        round_ = not self.restless and bool(win.hwnd) and self.places[self.spot] > 3        # here again, for the fourth time
        self.trouble += round_
        self.emit("trace", stage="look", ms=round((time.monotonic() - began) * 1000), turn=self.turns, count=len(rows), modality="picture" if view else "text")
        orders = parse(self.put_question(win, rows, view, hint=HINT if self.level else ""), see=True)
        self.emit("trace", stage="answer", turn=self.turns, verb=" ".join(o.verb for o in orders))
        if not [o for o in orders if o.verb != "now"]:
            self.tell("Your answer had no usable line", False)
            return self.give_up("I could not find a way to do that.") if self.trouble >= 6 else None
        key = tuple((o.verb, o.n, o.name, o.text, o.at) for o in orders if o.verb != "now"), written(rows), scene
        if self.asked_again:
            self.asked_again = False
            seen.pop(key, None)
        seen[key] = seen.get(key, 0) + 1
        if seen[key] > 1 and orders[-1].verb != "wait" and (not self.restless or seen[key] > 8):
            self.trouble += 2           # the same answer to the same screen
            if self.trouble >= 6 or seen[key] > (12 if self.restless else 3):
                return self.give_up("The same steps led to the same screen again and again.")
        self.good = 0
        result = self.carry(orders, win, rows, view)
        self.progress()
        if self.good and not round_:
            self.trouble = 0
        if result and result["status"] == "done" and not (result.get("none") or result.get("more")):
            result = self.proved(result)
        if result:
            return result
        return self.give_up("Nothing I tried there worked.") if self.trouble >= 6 else None

    def proved(self, result):
        """“Done” was written on a fresh screen, so the model saw the result. Where something of the user's was changed, somebody
        who did not do it looks as well. None: there is more to do."""
        if not self.weighty:
            return result
        why = self.doubt(result["summary"])
        if why == "":
            return result
        if why is None:
            if self.count and not self.sought:
                self.sought = True
                self.story.append("All of that is carried out, but this screen does not prove it. Go where the result shows, read it there and write done. Change nothing")
                return None
            return dict(status="unverified", summary=result["summary"].rstrip(".") + ". I could not check that on the screen.")
        self.doubts += 1
        self.found = why
        if self.doubts > 2:
            return dict(status="unverified", summary=f"I tried that, but I could not confirm it: {why.rstrip('.')}.")
        self.tell(f"Somebody checked your work and says: {why.rstrip('.')}. Look whether that is true. If it is, put it right, else write done again", False)
        self.worked = {given for given, n in self.given.items() if n and given[0] not in self.unsure}
        self.trouble, self.sought = 2, False        # now it pays to think longer
        return None

    # ---- asking the model
    def put_question(self, win, rows, view=None, use="see", **more):
        if use != "see":
            return super().put_question(win, rows, view, use=use, **more)
        self._check()
        self.asks += 1
        tips = TIPS.get("calculator" if win.title == "Calculator" else win.exe, "")
        if any(r.get("locked") for r in rows):
            tips += " One field here is only for the user and not in the list. If nothing goes on without it, write stuck."
        text = sight(self.task, self.name(win), rows, self.story, self.others(win), self.facts, title=win.title, context=self.context, playing=self.playing(),
                     tips=tips.strip(), before=self.left if win.hwnd else None, size=self.size if view else None, why=self.bare, **more)
        reply = self.ask(text, use="see", jpeg=view[0] if view else None, effort=EFFORT[self.level])
        self._check()
        return reply

    @staticmethod
    def playing():
        """What is heard from this PC, in every app."""
        from . import nowplaying
        try:
            known = [one for one in nowplaying.sessions() if one["title"].strip() and one["state"] in ("Playing", "Paused")]
        except OSError:
            return ""
        return "; ".join(f'"{one["title"].strip()[:80]}"' + (f' by {one["artist"].strip()[:40]}' if one["artist"].strip() else "") + f' is {one["state"].lower()}' for one in known[:2])

    # ---- while the user speaks
    def _check(self):
        """Before everything that is done. Nothing is done while the user speaks, and nothing old once they have spoken."""
        from .router import _Stopped
        if self.real():
            raise _Stopped()
        ear = self.ear
        if ear.talking and not ear.words:
            end = time.monotonic() + self.patience
            while ear.talking and not ear.words:
                if self.real():
                    raise _Stopped()
                if time.monotonic() > end:          # a film, or music. It goes on, but with a new look: what was planned before is never done just because time went by
                    ear.talking, self.patience = False, max(1.0, self.patience / 2)
                    raise Heard()
                ear.wait(.05)
        if ear.words:
            raise Heard()

    def halted(self):
        """For a click on its way."""
        if self.ear.talking or self.ear.words:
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

    def allowed(self, what):
        good = super().allowed(what)
        if not good:                    # “no, to Priya”: these words are more than a no
            end = time.monotonic() + .5
            while not self.ear.words and time.monotonic() < end:
                self.ear.wait(.05)
            if self.ear.words:
                self.story.append(f'The user was asked: "{what[:240]}", and did not agree. So never do exactly that. What was typed for it may still be there')
            self._check()
        return good

    # ---- looking
    def window(self, tries=5):
        from . import winutil as wu
        if tries == 5 and not self.count and (win := wu.foreground()) and win.pid != self.ui_pid and (
                win.exe in wu.AI_CHAT_EXES and win.exe not in self.named_apps or win.cls in ("Progman", "WorkerW", "Shell_TrayWnd")):
            tries = 0                   # it stays like that: no use in waiting
        return super().window(tries)

    def look(self, first=False):
        """(window, its controls), once it holds still: the controls, and the picture unless it moves by itself."""
        from .router import _Unexpected
        kept, self.kept = getattr(self, "kept", None), None
        if kept and not first and not self.patient and time.monotonic() - kept[0] < .15:
            if self.shot is None:
                self.shot = glance(kept[1].rect)
            return kept[1:]             # it was just seen holding still
        built, self.patient = not self.patient, False           # a page that was just opened gets more time
        began, last, shot, since = time.monotonic(), None, None, 0.0
        end = began + (1.0 if built else 4.0)
        try:
            while True:
                self._check()
                win = self.window()
                rows = self.read(win)
                now, new, clock = self.sign(win, rows), glance(win.rect), time.monotonic()
                calm = shot is not None and not differs(shot, new)
                if now != last:
                    last, since = now, clock
                else:
                    drawn = built or new is None or not empty(new)
                    ready = sum(r["kind"] in PRESS for r in rows if r["kind"] != TAB) >= 3 or clock - since > (.3 if built else 1.5)
                    if drawn and ready and (calm or new is None or clock - since > .5) or clock > end:
                        break
                shot = new
                if clock > end + 1:
                    break
                time.sleep(.05)
        except _Unexpected as problem:
            if self.count and (getattr(problem, "sign_in", False) or "does not answer" in str(problem)):
                raise                   # the way led to a sign-in page, or the app hangs: the user has to know
            self.bare, self.shot = "it is a sign-in page, and that is for the user alone" if getattr(problem, "sign_in", False) else self.reason(str(problem)), None
            return NOTHING, []
        self.bare, self.shot = "", new
        return win, rows

    def reason(self, problem):
        from . import winutil as wu
        win = wu.foreground()
        if win and win.exe in wu.AI_CHAT_EXES:
            return f"{win.app} is another assistant and the user did not name it"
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
        view = super().picture(win, rows)
        self.size = None
        if view:
            from PIL import Image
            self.size = Image.open(io.BytesIO(view[0])).size
        return view

    def belongs(self, win):
        """Whatever is in front is looked at. That it came by itself is told, so that nobody takes it for a result."""
        if not win.hwnd:
            return True
        name = self.name(win)
        if self.ahead and win.hwnd != self.ahead and self.count == self.counted:
            self.story.append(f'"{win.title[:60] or name}" came to the front by itself')
        self.ahead, self.counted = win.hwnd, self.count
        self.been.pop(name, None)
        self.been[name] = win.hwnd      # the last one is the one that is worked in
        if win.exe in BROWSERS and win.hwnd not in self.first:
            self.first[win.hwnd] = self.tabs(win)
        return True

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
        left, top, right, bottom = win.rect
        wide, high = max(1, right - left), max(1, bottom - top)
        if rect and rect[2] * rect[3] < .04 * wide * high:      # a button lights up under the pointer. That says nothing
            self.under = ((rect[0] - left - 8) * SMALL[0] / wide, (rect[1] - top - 8) * SMALL[1] / high,
                          (rect[0] - left + rect[2] + 8) * SMALL[0] / wide, (rect[1] - top + rect[3] + 8) * SMALL[1] / high)

    def changed(self, before, timeout=1.2):
        """True once the window shows something else than `before`, and has settled. What only the picture tells counts too."""
        from .router import _Unexpected
        end, last, shot, since = time.monotonic() + timeout, None, None, 0.0
        old = None if self.restless or self.t.agreed else self.shot0        # what cannot be taken back needs a better proof than a picture that moved
        self.pictured = False
        while True:
            self._check()
            rows, now, new = [], None, None
            try:
                win = self.window()
                rows = self.read(win)
                now = self.sign(win, rows)
                new = glance(win.rect) if old is not None and win.hwnd == before[0] else None
            except _Unexpected as problem:
                if getattr(problem, "sign_in", False) or "does not answer" in str(problem):
                    raise
                self.kept = None
                return True             # it is gone, and no other window is in front
            except OSError:
                pass
            clock, told = time.monotonic(), now != before
            seen = not told and differs(old, new, self.under)
            if told and now == last or clock > end + (.8 if told or seen else 0) or seen and now == last and (not differs(shot, new) or clock - since > .5):
                if rows and now == last:
                    self.kept, self.shot = (clock, win, rows), new
                self.pictured = seen
                return told or seen
            since = since or (clock if seen else 0.0)
            last, shot = now, new
            time.sleep(.04)

    def effect(self, before, timeout=1.2, takes=True):
        loose, self.loose = self.loose, ""
        what = super().effect(before, .3 if loose and self.restless else .7 if loose == "key" else timeout, takes)
        if self.bare:
            what = "it is gone, and nothing else is in front"
        elif what == MOVED and self.pictured:
            what = "the picture changed"
        elif not what and loose and self.restless:
            what = "the picture moves all the time, so look there whether it helped"
        from . import winutil as wu
        front = wu.foreground()
        self.expect = front.hwnd if front else 0
        self.good += bool(what)
        return what

    # ---- one answer
    def carry(self, orders, win, rows, view=None):
        """Do the lines of one answer. A result, or None: look again and ask for more."""
        from . import winutil as wu
        from .router import _Unexpected
        self.t = SimpleNamespace(win=win, rows=rows, listing=public(rows), view=view, orders=orders, moved=False, still=False, agreed="", sure=True)
        self.expect = win.hwnd
        self.back_to, self.late = self.late, None
        if self.back_to and not any(order.verb == "none" for order in orders):
            self.emit("heeded", ok=True)
        for order in orders:
            self._check()
            if self.bare and order.verb not in AWAY:
                self.tell(f"{order.verb}: not done, because {self.bare}. Open what the task needs", False)
                return None
            count, sure, began, told = self.count, self.t.sure, time.monotonic(), len(self.story)
            try:
                outcome = getattr(self, "on_" + order.verb)(order)
            except _Unexpected as problem:
                if getattr(problem, "sign_in", False) or "does not answer" in str(problem):
                    raise
                wu.release_modifiers()
                self.tell(f"{order.verb}: not done, {problem}", False)
                return None             # it looks again, and finds another way
            if order.verb not in ("now", "keep", "say", "done"):
                line = self.story[-1] if len(self.story) > told else ""
                self.emit("trace", stage="step", verb=order.verb, ms=round((time.monotonic() - began) * 1000), code=next((code for words, code in CODES if words.search(line)), "ok"))
            if order.verb == "click":
                self.cursor = order.name
            if self.count > count:
                self.t.sure = sure and order.verb in ("open", "search", "note", "close") and outcome != AGAIN
                self.weighty = self.weighty or self.weighs(order)
            if outcome:
                return None if outcome == AGAIN else outcome
        return None

    def weighs(self, order):
        """Whether this changed something of the user's: a text, a form, a file. A search or a move in a game did not."""
        if order.verb in ("type", "add", "here"):
            return not SEEKS.search(order.name or self.cursor)
        if order.verb == "press":
            return order.text.partition(" x")[0] in WEIGHS
        return order.verb in ("pick", "drag") and not order.at or order.verb in ("click", "double") and bool(COMMIT.match(order.name) or strong(order.name))

    def then(self, order, sure):
        """After something that Windows itself confirms, “done” may follow in the same answer. Anything else needs the new screen."""
        rest = self.t.orders[next(n for n, one in enumerate(self.t.orders) if one is order) + 1:]
        return None if sure and rest and all(one.verb in ("done", "keep", "say", "volume", "media", "note") for one in rest) else AGAIN

    def strayed(self, doing):
        """Another window came up by itself: a key or a text would go there."""
        from . import winutil as wu
        front = wu.foreground()
        if not self.expect or front and front.hwnd == self.expect:
            return False
        self.story.append(f"{doing}: not done, another window had come up")
        return True

    def on_done(self, order):
        result = super().on_done(order)
        if result == AGAIN or not self.t.moved or self.t.sure:
            return result
        self.story.append("That is carried out. This is the screen after it. Did it work? Then write done, and say how it is now")
        return AGAIN

    def on_none(self, order):
        """These words were not for Freefall. What it was doing goes on."""
        if self.back_to:
            self.task, at = self.back_to
            self.story[at:] = [line for line in self.story[at:] if not line.startswith("The user said:")]
            self.emit("heeded", ok=False)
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
            self._check()               # the rest of it leads away from here
            self.ear.wait(.1)
        self.story.append("The user did not go on speaking")
        return AGAIN

    def on_look(self, order):
        self.tell("You have the picture already" if self.t.view else "There is no picture of this window. Use the list", False)
        return AGAIN

    def on_say(self, order):
        self.emit("told", text=order.text[:600])

    def on_wait(self, order):
        self.waits += 1
        self.shot0, self.under, seconds = self.shot, None, min(10, 2 + self.waits)
        self.places[self.spot] -= 1
        differ = self.changed(self.sign(self.t.win, self.t.rows), seconds) if self.t.win.hwnd else self.pause(1)
        if self.story and self.story[-1].startswith("waited"):
            self.story.pop()
        self.story.append(f"waited {self.waits} times: " + ("now something is different" if differ else "nothing changed"))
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
        result = self.do_note(order.text)
        self.did()
        self.noted, good = result.get("note") or self.noted, result["status"] == "done"
        self.good += good
        self.tell("note: " + ("it is in Notepad, and was read back there" if good else result["summary"]), good)
        return self.then(order, good)

    # ---- going somewhere
    def on_open(self, order):
        return self.went(order, order.text, *self.go(order.text))

    def on_search(self, order):
        from .launcher import search_url
        if secret(order.text):
            self.tell("search: refused, that must not leave this PC", False)
            return AGAIN
        return self.went(order, f'"{order.text[:80]}"', *self.visit(search_url("google", order.text[:300])))

    def went(self, order, where, what, sure):
        """`what`: what came of it, "" when nothing was opened."""
        if what:
            self.did()
            self.patient, self.good, self.kept = True, self.good + 1, None
        self.tell(f"{order.verb} {where[:120]}: {what or self.why}", bool(what))
        return self.then(order, sure)

    def go(self, name):
        """To an app, a window or a website. (what came of it, whether that is sure)"""
        from . import launcher as L, winutil as wu
        from .router import Plan, Router
        if self.t.moved:
            self.turned(*self.look())           # how this page looks when it is left
        url, self.why = self.address(name), "that did not work"
        if not url:
            if (hwnd := self.opened(name)) and wu.focus(hwnd, timeout=1.5):
                return "it is in front", True
            name = re.sub(r"\.exe$", "", name, flags=re.I)
            if name.casefold() == "notepad" and not NOTE.search(self.task):
                self.page()                     # an empty one: the user's own notes are never typed into
                return "an empty page of it is in front", True
            if not L.resolve_app(name):
                self.why = "there is no app or window with that name. For a website, give its address"
                return "", False
            result = Router.run(self, Plan("open_app", app=name, label=f"Open {name}"))
            self._check()
            if result["status"] not in ("done", "unverified"):
                self.why = f'that did not work. {result.get("summary") or ""}'.strip()
                return "", False
            return ("it is in front", True) if result["status"] == "done" else ("it was started. Look whether it is there", False)
        host = self.host(url)
        if not (self.known_site(host) or self.spoken(host) or named(host, self.task) or self.wanted(host)):
            self.why = "refused, that does not belong to the task"
            return "", False
        if self.is_open(url, host):
            return "it was open already, and is in front now", True
        return self.visit(url)

    def opened(self, name):
        """A window with this name that is open: one of the task first."""
        from . import window_actions as WA, winutil as wu
        plain = name.casefold().strip()
        if hwnd := next((h for known, h in reversed(self.been.items()) if known.casefold() == plain and wu.user32.IsWindow(h)), 0):
            return hwnd
        return next((w.hwnd for w in WA.app_windows(self.ui_pid) if plain in (self.name(w).casefold(), w.title.casefold()) and not wu.protected_reason(w)), 0)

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
        odd = [w for w in re.findall(r"[^\W_]+", rest.casefold()) if len(w) > 2 and w not in said and not any(len(s) > 3 and (w.startswith(s) or s.startswith(w)) for s in said)]
        if secret(rest) or odd and not self.known_site(self.host(found[0])):
            return f"https://{parts.netloc}/"
        return found[0]

    def browser(self):
        """The one that the user works with."""
        from . import launcher as L, winutil as wu
        win = wu.last_used([w for w in wu.top_windows() if w.exe in L.BROWSER_EXES and w.title])
        return win.exe if win else "msedge.exe"

    def is_open(self, url, host):
        """The start page of a site is asked for, and the site is open in a tab: that one comes to the front."""
        from . import browser_actions, launcher as L, winutil as wu
        from .media import address
        from .window_actions import Runner
        site = next((one for one in L.SITES.values() if one[0].rstrip("/") == url.rstrip("/")), None)
        if not site:
            return False
        word = site[1][0]               # “YouTube Music” is not “YouTube”
        others = [key for one in L.SITES.values() for key in one[1] if key != word and word in key]
        for win in [w for w in wu.windows_of("msedge.exe") if w.title and not wu.AUTH_TITLE.search(w.title)]:
            try:
                tabs = browser_actions.tabs(win)
            except (OSError, ValueError, TimeoutError):
                continue
            tab = next((t for t in sorted(tabs, key=lambda t: not t[2]) if re.search(rf"\b{re.escape(word)}\b", t[0], re.I) and not any(key in t[0].casefold() for key in others)), None)
            if not tab or not wu.focus(win.hwnd, timeout=2.0):
                continue

            def guard():
                self._check()
                self._guard_fg(win.hwnd)
            if (tab[2] or Runner(self.emit, self.real, ui_pid=self.ui_pid).select_tab(win, tab, guard)) and self.at_home(address(win), host):
                return True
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
            time.sleep(.05)
        self.put(win, url)
        self._guard_fg(win.hwnd)
        if address(win, focused=True) is None:
            return False
        self._check()
        wu.key_tap(0x2E)                # what the browser has added by itself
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
        if not (here and self.within(before, url)) and not wu.shell_open(exe, " ".join([*(campaign.edge_args if campaign else ()), url])):
            return "", False
        old, began, moved = (before.hwnd, before.title) if before else (0, ""), time.monotonic(), False
        while (gone := time.monotonic() - began) < 10:
            self._check()
            win = wu.foreground()
            if win and win.exe == exe:
                moved = moved or (win.hwnd, win.title) != old
                if (moved or gone > 2) and win.title and not re.match(r"(?:new tab|untitled|about:blank)\b", win.title, re.I):
                    there = address(win)
                    if there is None or self.at_home(there, host) or gone > 4:           # the last: it led on to another address
                        return f'the browser shows "{win.title[:80]}"', self.at_home(there, host)
            time.sleep(.08)
        return "the browser got the address, but does not show it yet", False

    # ---- closing
    def on_close(self, order):
        if not (CLOSES.search(self.task) or self.t.win.hwnd not in self.start_windows):
            self.tell("close: refused, this window was open before the task and the user did not ask to close it", False)
            return AGAIN
        return super().on_close(order)

    def on_tab(self, order):
        """Close the tab in front: one that came up during the task, or because the user wants it."""
        from .window_actions import Op, Runner, Stop
        win = self.t.win
        if win.exe not in BROWSERS:
            self.tell("close tab: this window has no tabs", False)
            return AGAIN
        first, now = self.first.get(win.hwnd, []), self.tabs(win)
        front = next((title for title, front in now if front), "")
        if not CLOSES.search(self.task) and (len(now) <= len(first) or any(front[:40] == title[:40] for title, _ in first)):
            self.tell("close tab: refused, it was open before the task and the user did not ask to close it", False)
            return AGAIN
        try:
            good, said = Runner(self.emit, self.real, ui_pid=self.ui_pid).browser(Op("close_tab", target="browser"), win)
        except (RuntimeError, Stop) as problem:
            self._check()
            good, said = False, str(problem)
        if good:
            self.did()
            self.good += 1
        self.tell(f"close tab: {said}", good)
        return AGAIN

    # ---- the hands. A place in the picture is checked against the picture
    def target(self, order):
        t = self.t
        if order.at and t.view:
            if not (0 <= order.at[0] < self.size[0] and 0 <= order.at[1] < self.size[1]):
                self.tell(f"{order.verb} at {order.at[0]},{order.at[1]}: that is outside the picture, it is {self.size[0]} x {self.size[1]}", False)
                return None, None
            if not self.restless and not self.same_there(order.at):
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
            now = grab(tuple(round(edge + part / scale) for edge, part in zip((left, top, left, top), box))).convert("L").resize(old.size)
        except (OSError, ValueError):
            return False
        return ImageStat.Stat(ImageChops.difference(old, now)).mean[0] < 45

    def on_click(self, order):
        self.t.agreed, self.clicked = "", {}
        result = super().on_click(order)
        if self.story and self.story[-1].endswith(": that did not work") and self.clicked.get("ok") is False:       # the reason shows the way around it
            over = self.clicked.get("over")
            self.story[-1] += (f", another window lies over that place: {over}. Move that one away, close it if it came up by itself, or take another way" if over else
                               ", it moved just then. Look where it is now" if self.clicked.get("stale") else "")
        return result

    on_double = on_right = on_click

    def on_press(self, order):
        return AGAIN if self.strayed(f"press {order.text}") else super().on_press(order)

    def on_here(self, order):
        return AGAIN if self.strayed("type") else super().on_here(order)

    def on_select(self, order):
        return AGAIN if self.strayed("select") else super().on_select(order)

    def press_on(self, win, row, how="click"):
        self.before_it(win, row["rect"])
        return self.held(lambda: Agent.press_on(self, win, row, how))

    def press_at(self, win, point, how="click"):
        self.before_it(win)
        self.loose = "place"
        return self.held(lambda: Agent.press_at(self, win, point, how))

    def pull(self, win, start, end):
        self.before_it(win)
        return super().pull(win, start, end)

    def roll(self, win, row, way):
        self.before_it(win)
        super().roll(win, row, way)

    def hit(self, combo):
        from . import winutil as wu
        self.before_it(wu.foreground() or self.t.win)
        self.loose = "key" if PLAIN.fullmatch(combo) else ""
        super().hit(combo)

    def put(self, win, text, newline=(0x0D,)):
        self.typing = True
        super().put(win, text, newline)
        self.typing = False


class Every(set):
    """The apps of this task: whatever comes to the front is looked at."""

    def __contains__(self, _):
        return True
