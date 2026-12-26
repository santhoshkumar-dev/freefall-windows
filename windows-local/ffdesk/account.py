"""The account of the Freefall plan: connecting this PC, credits, payments and promo codes, by voice and in the settings. What is asked at the office is in ffdrive/office.py.

Nothing is paid in here. A page of Razorpay opens in the browser, and the user pays there. Who uses keys of their own has no account and no limit: their use is only counted.
"""

import re
import threading
import time
from datetime import datetime

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices

from ffdrive import office
from ffdrive.mind import bare, refused
from ffdrive.numerals import numerals
from ffdrive.spelling import characters
from . import plans

LIMITS = (0, 100, 250, 500)  # credits a day, after which only the name of Freefall counts. 0: no limit
LINKING, PAYING = 15 * 60, 20 * 60  # seconds for which it is waited for a yes in the browser, and for a payment
CODE = 45  # seconds in which the code may be said

_MY = r"(?:(?:my|the|your|freefall) )*"
LEFT = re.compile(
    rf"(?:please )?(?:(?:show|tell|check|read)(?: me)? )?(?:{_MY}(?:credits?(?: balance| usage| left)?|usage)|(?:whats|what is) (?:left of )?{_MY}(?:credits?(?: balance| usage| left)?|usage)|"
    r"how (?:much|many) (?:credits?|usage) (?:(?:do|did|have) i|are|is|i)(?: (?:still|have|got|use|used|left|there))*|how much (?:have|did) i used?)(?: (?:left|today|this month|so far))*"
)
CONNECT = re.compile(
    r"(?:please )?(?:(?:connect|link) (?:my (?:freefall )?account|(?:this pc|this computer|freefall) (?:to|with) my (?:freefall )?account)|(?:sign|log) ?in (?:to )?(?:my )?freefall(?: account)?)"
)
LEAVE = re.compile(
    r"(?:please )?(?:disconnect (?:my (?:freefall )?account|this pc|this computer)|(?:sign|log) ?out (?:of|from) (?:my )?freefall(?: account)?)"
)
BUY = re.compile(
    r"(?:please )?(?:(?:i (?:want|need|would like)(?: to)? )?(?:buy|get|add|purchase|order|need)(?: me)?(?: (?:some|more|extra|new|freefall))* credits?|top ?up my (?:freefall )?(?:account|credits?)|"
    r"recharge (?:my )?(?:freefall(?: account)?|credits?)|(?:show )?(?:me )?(?:the |your )?(?:freefall )(?:plans|prices)|(?:upgrade|change) my (?:freefall )?plan|(?:open|show) (?:me )?my (?:freefall )?plan)"
)
TAKE = re.compile(
    r"(?:please )?(?:(?:upgrade|change|switch)(?: me| my (?:freefall )?plan)? to (?:the )?(?:freefall )?(\w+)(?: plan| subscription)?|"
    r"(?:(?:i (?:want|would like|take)(?: to)? )?(?:buy|get|take|choose|start|subscribe to)(?: me)? |i (?:want|would like|take) )?(?:the )?(?:freefall )?(\w+) (?:plan|subscription))"
)
MORE = re.compile(
    r"(?:please )?(?:buy|get|add)(?: me)?(?: the)? (?:(\d{2,6}) (?:more |extra |freefall )?credits?|credits? for (?:rs |rupees )?(\d{2,6})(?: rupees| rs)?)"
)
STOP_PLAN = re.compile(r"(?:please )?(?:cancel|end|stop) my (?:freefall )?(?:plan|(?:freefall )subscription)")
REDEEM = re.compile(
    r"(?:please )?(?:redeem (?:the |my |a |this )?(?:freefall |promo(?:tion)? |gift )?code|i (?:have|got|have got) (?:a |the )?(?:freefall |promo(?:tion)? |freefall promo )code)"
    r"(?: for (?:freefall|credits))?(?:(?: it)? is|:)?\b(.*)",
    re.I,
)
ELSEWHERE = re.compile(
    r"\b(?:at|on|in|into|here|page|website|checkout|cart|order)\b", re.I
)  # a code for a shop, not for Freefall
CLOSED = "The Freefall plan is not open yet. You use keys of your own here, and there is no limit."


def code_of(text):
    """A code as it was said or typed: “Diwali fifty” is DIWALI50, and “D I W A L I five zero” as well."""
    text = re.sub(
        r"^\W*(?:(?:it|that|code|the code|promo code|the promo code|my code)(?: is|'s)?\b\W*)+",
        "",
        text.strip(),
        flags=re.I,
    )
    spelled, unknown = characters(text)
    return re.sub(r"[^A-Z0-9]", "", (spelled if spelled and not unknown else numerals(text)).upper())[:24]


def day(iso):
    """A date of the office, as it is said here: 25 January."""
    try:
        when = datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone()
    except ValueError:
        return ""
    return f"{when.day} {when:%B}"


def count(number, one="credit"):
    return f"{round(number):,} {one}{'' if round(number) == 1 else 's'}"


def spell(code):
    return f"{code[:4]}-{code[4:]}" if len(code) == 8 else code


def used(s, period="monthly"):
    """What this PC has used today or in this month, with whatever key: {"speech": seconds, "requests": …, "credits": …}."""
    total, today = (
        (s.get("cloud_usage") or {}).get(period) or {},
        time.strftime("%Y-%m-%d" if period == "daily" else "%Y-%m"),
    )
    return total if total.get("date") == today else {}


def told(use):
    """The same in words: “34 minutes of speech and 412 questions to the AI”."""
    speech, asked = use.get("speech", 0), round(use.get("requests", 0))
    spoken = f"{round(speech)} seconds" if speech < 60 else count(speech / 60, "minute")
    return f"{spoken} of speech and {count(asked, 'question')} to the AI"


class Account(QObject):
    """An ear as well: it takes the phrases about credits, plans and codes."""

    title = "Say the code"
    changed = Signal()
    _done = Signal(object, object, bool)

    def __init__(self, desk):
        super().__init__(desk)
        self.d, self.s = desk, desk.s
        self.key = self.code = self.url = ""  # while it waits for a yes in the browser
        self.since = self.until = 0.0
        self.waits = 0.0  # until then the next words are a promo code
        self.asking = QTimer(self, interval=3000, timeout=self.look)
        self.soon = QTimer(self, singleShot=True, timeout=self.refresh)
        self.before = None  # the credits before a payment page was opened
        self._done.connect(self.over)
        QTimer.singleShot(8000, self, self.refresh)

    # ---- what is known
    @property
    def known(self):
        """The last answer of the office, or {}."""
        return self.s.get("account") or {}

    @property
    def connected(self):
        return bool(office.key())

    @property
    def paid(self):
        """Whether the credits of the account are used right now."""
        return plans.chosen(self.s) == "paid" and self.connected

    @property
    def left(self):
        return float("inf") if self.known.get("unlimited") else self.known.get("left", 0)

    @property
    def offers(self):
        """[(kind, slug, name, rupees, credits)]: the plans and the packs."""
        return [
            (kind, one["slug"], one["name"], one["pricePaise"] / 100, one["credits"])
            for kind, some in (("plan", "plans"), ("pack", "packs"))
            for one in self.known.get(some) or []
        ]

    def over_the_day(self):
        """Whether today more was used than the user wants for a day. Then only the name of Freefall counts."""
        limit = self.s.get("day_limit") or 0
        return bool(limit) and used(self.s, "daily").get("credits", 0) >= limit

    def state(self):
        """All that a page shows of it: when this is still the same, the page is as well."""
        return repr((self.known, self.code, self.connected, self.paid))

    def have(self):
        return "no limit" if self.known.get("unlimited") else f"{count(max(0, self.known.get('left', 0)))} left"

    def words(self):
        """How much is left and was used, in a few sentences."""
        s, known = self.s, self.known
        if not self.paid:
            use = used(s)
            return f"You use keys of your own, so there is no limit. This month: {told(use)}, about {round(use.get('credits', 0) * office.CREDIT):,} rupees."
        if known.get("unlimited"):
            return f"Your account has no limit. This month: {told(used(s))}."
        plan, left = known.get("plan"), known.get("left", 0)
        have = (
            f"You have {count(max(0, left))} left."
            if left > 0
            else f"Your credits are used up. {count(-left)} more were used, and the next ones pay them back."
            if left < -0.5
            else "Your credits are used up."
        )
        until = (
            f" The {plan['name']} plan {'ends' if plan.get('ends') else 'brings new ones'} on {day(plan['until'])}."
            if plan and plan.get("until")
            else ""
        )
        return f"{have}{until} Today: {told(used(s, 'daily'))}."

    # ---- asking the office, beside the window
    def run(self, work, then, quiet=False):
        def go():
            try:
                found = work()
            except Exception as problem:  # whatever it is: the window has to hear of it
                found = problem if isinstance(problem, office.Refused) else office.Refused(office.AWAY)
            try:
                self._done.emit(then, found, quiet)
            except RuntimeError:
                pass  # Freefall was closed meanwhile

        threading.Thread(target=go, daemon=True).start()

    def over(self, then, found, quiet):
        if not isinstance(found, office.Refused):
            then(found)
        elif found.code == "not_connected" and not self.key and self.known:
            self.s["account"] = None
            self.d.save()
            self.d.say("This PC is not connected to your account any more. Say “connect my account”.")
        elif not quiet:
            self.d.say(str(found))
        self.changed.emit()

    def refresh(self):
        if self.connected:
            self.run(office.account, self.keep, quiet=True)

    def used_some(self):
        """Something was used just now: the number of credits is asked for soon, and sooner when there are only a few."""
        if self.paid and not self.soon.isActive():
            self.soon.start(40_000 if self.left < 150 else 300_000)

    def keep(self, found):
        """The newest answer of the office."""
        left, was = found.get("left", 0), self.known.get("left")
        self.s["account"] = found
        plan = found.get("plan") or {}
        if self.paid and not found.get("unlimited"):
            few = max(60, 0.15 * (plan.get("credits") or 400))
            level = 0 if left > few else 1 if left > 0 else 2
            if level > self.s.get("credits_told", 0):
                self.d.say(
                    f"You have only {count(left)} left. Say “buy credits” when you want more."
                    if level == 1
                    else "Your credits are used up. I go on for a moment, so that you can add some: say “buy credits”, or “I have a promo code”."
                )
            self.s["credits_told"] = level
        if self.before is not None and left > self.before + 1:
            self.before = None
            self.asking.stop()
            self.d.say(f"Thank you, the payment is there. You have {count(left)} now.")
        self.d.save()
        if self.paid and was is not None and was <= 0 < left:
            self.d.listener.again()  # the ear had been refused, and would only try again in a minute

    # ---- connecting this PC
    def connect_pc(self):
        if not plans.there():
            return self.d.say(CLOSED)
        if self.connected:
            self.refresh()
            return self.d.say("This PC is connected to your account already.")
        self.run(office.link, self.linked)

    def linked(self, found):
        self.key, self.code, self.url = found
        self.until = time.monotonic() + LINKING
        self.asking.start()
        self.open()
        self.d.say(
            f"Your browser opens a page. Sign in there. When it shows the code {spell(self.code)}, say “click connect this PC”.",
            500,
        )

    def open(self):
        QDesktopServices.openUrl(QUrl(self.url))

    def give_up(self):
        self.key = self.code = self.url = ""
        self.before = None
        self.asking.stop()
        self.changed.emit()

    def look(self):
        """Every few seconds: whether they have agreed in the browser, or paid."""
        if time.monotonic() > self.until:
            waited, _ = self.key, self.give_up()
            return (
                self.d.say("The code is too old by now. Say “connect my account” to begin again.") if waited else None
            )
        if self.key:
            mine = self.key
            self.run(lambda: (mine, office.account(using=mine)), self.agreed, quiet=True)
        else:
            self.refresh()

    def agreed(self, found):
        mine, account = found
        if mine != self.key:
            return  # given up, or it has been heard of already
        office.keep(mine)
        self.give_up()
        self.s["credits_told"] = 0
        self.keep(account)
        have = (
            "Your account has no limit." if account.get("unlimited") else f"You have {count(account.get('left', 0))}."
        )
        if self.d.busy_window():  # the welcome asks for everything else itself
            return self.d.say(f"This PC is connected. {have} Say “next”.")
        if self.paid:
            return self.d.say(f"This PC is connected. {have}")
        own = plans.ready(self.s, self.s.get("cloud_provider")) and self.d.allowed()
        self.d.question(
            f"This PC is connected. {have} "
            + (
                "Shall I use them from now on, instead of your own key?"
                if own
                else f"{plans.what_goes(self.s, plans.BEHIND)} Shall I work like that?"
            ),
            lambda yes: (
                (self.take(), self.d.say("Good, I use your credits now."))
                if yes
                else self.d.say("Okay. You can change that at any time in the settings, on the page AI model.")
            ),
        )

    def take(self):
        plans.use(self.d, "paid", plans.BEHIND)

    def leave(self):
        def go(yes):
            if yes:
                self.run(office.leave, self.left_it)
            else:
                self.d.say("Okay, it stays connected.")

        if not self.connected:
            return self.d.say("This PC is not connected to an account.")
        self.d.question(
            "Without the account I can only do simple things on this PC. Your credits stay in it. Shall I disconnect this PC?"
            if self.paid
            else "Shall I disconnect this PC from your account?",
            go,
        )

    def left_it(self, _):
        self.s["account"] = None
        self.d.save()
        self.d.mode_changed()
        self.d.say("This PC is not connected any more.")

    # ---- credits
    def missing(self):
        """Says what has to come before credits. True when something does."""
        if not plans.there():
            self.d.say(CLOSED)
        elif not self.connected:
            self.d.say("Connect this PC to your account first. Say “connect my account”.")
        else:
            return False
        return True

    def buy(self, kind, slug):
        """Opens the page on which this is paid."""
        if self.missing():
            return
        name, rupees = next(
            ((name, rupees) for one, code, name, rupees, _ in self.offers if (one, code) == (kind, slug)), ("", 0)
        )

        def show(url):
            self.url, self.before, self.until = url, self.known.get("left", 0), time.monotonic() + PAYING
            self.open()
            self.asking.start(10_000)
            self.d.say(
                f"Your browser opens the payment page: {name}, {rupees:,.0f} rupees{' each month' if kind == 'plan' else ''}. Nothing is paid before you agree there. I tell you when the credits have come.",
                500,
            )

        self.run(lambda: office.subscribe(slug) if kind == "plan" else office.top_up(slug), show)

    def cancel(self):
        plan = self.known.get("plan") or {}
        if self.missing():
            return
        if not plan or plan.get("ends"):
            return self.d.say(
                f"Your {plan['name']} plan ends on {day(plan.get('until'))} already."
                if plan
                else "You have no monthly plan."
            )

        def done(found):
            self.d.say(
                f"Your {plan['name']} plan is cancelled. You keep your credits until {day(found.get('until') or plan.get('until'))}, and nothing more is charged."
            )
            self.refresh()

        self.d.question(
            f"Your Freefall {plan['name']} plan would end on {day(plan.get('until'))}, and nothing more would be charged. Shall I cancel it?",
            lambda yes: self.run(office.cancel, done) if yes else self.d.say("Okay, the plan stays."),
        )

    def redeem(self, text):
        """A promo code. Without one it asks for it."""
        if self.missing():
            return
        code = code_of(text)
        if not code:
            self.waits = time.monotonic() + CODE
            return self.d.say("What is the code? Say it, or spell it letter by letter.")

        def done(found):
            self.s["credits_told"] = 0
            self.d.say(
                f"The code {code} gave you {count(found.get('credits', 0))}. You have {count(max(0, found.get('left', 0)))} now."
            )
            self.refresh()

        def go():
            try:
                return office.redeem(code)
            except office.Refused as problem:
                again = " Say “redeem code” to try it again." if problem.code == "promo_invalid" else ""
                raise office.Refused(f"{code}: {problem}{again}", problem.code) from None

        self.run(go, done)

    # ---- by voice
    @property
    def on(self):
        return time.monotonic() < self.waits

    def stop(self):
        self.waits = 0.0

    def hear(self, text):
        key = bare(text)
        if self.on:
            self.waits = 0.0
            if refused(key):
                self.d.say("Okay.")
            else:
                self.redeem(text)
            return True
        if LEFT.fullmatch(key):
            if self.paid:
                self.run(office.account, lambda found: (self.keep(found), self.d.say(self.words())))
            else:
                self.d.say(self.words())
            return True
        if not plans.there():
            return False  # everything else is for a website or an app then
        if CONNECT.fullmatch(key):
            self.connect_pc()
        elif LEAVE.fullmatch(key):
            self.leave()
        elif (found := REDEEM.fullmatch(" ".join(text.split()).strip(" .!?"))) and not ELSEWHERE.search(found[1]):
            self.redeem(found[1])
        elif STOP_PLAN.fullmatch(key):
            self.cancel()
        elif (found := TAKE.fullmatch(key)) and (
            slug := next(
                (
                    slug
                    for kind, slug, name, *_ in self.offers
                    if kind == "plan" and (found[1] or found[2]) in (slug, name.lower())
                ),
                "",
            )
        ):
            self.buy("plan", slug)
        elif (found := MORE.fullmatch(bare(numerals(text)).replace(",", ""))) and (
            slug := next(
                (
                    slug
                    for kind, slug, _, rupees, credits in self.offers
                    if kind == "pack" and int(found[1] or found[2]) == (credits if found[1] else rupees)
                ),
                "",
            )
        ):
            self.buy("pack", slug)
        elif BUY.fullmatch(key):
            if not self.missing():
                self.d.open_settings("Plan")
                self.d.say(
                    "Here is what there is: "
                    + ". ".join(
                        f"{name}, {credits:,} credits for {rupees:,.0f} rupees{' each month' if kind == 'plan' else ''}"
                        for kind, _, name, rupees, credits in self.offers
                    )
                    + ". Say which one."
                    if self.offers
                    else "Nothing can be bought yet.",
                    600,
                )
        else:
            return False
        return True
