"""Freefall as the user meets it. There is no window: what it does shows in the blossom and its pill, what it says in the captions,
and what is typed goes into the black field. Only the settings and the welcome are windows, and only while they are open.
"""

import time
from collections import deque

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMenu

from .common import icon
from .kit import skin
from .runtime import Runtime, user32


class Desk(Runtime):
    # What the task process reports, and who takes care of it
    WAYS = dict(
        target=("overlay", "fly"),
        draw=("overlay", "draw"),
        clear=("overlay", "draw"),
        ink=("overlay", "ink"),
        ring=("overlay", "ring"),
        confirm=("", "ask_confirm"),
        ask=("plan", "advise"),
        progress=("plan", "progress"),
        free=("plan", "aside"),
        secret=("private", "written"),
    )
    asking = ""  # the question that waits for a yes
    say_after = 500  # ms in which a better sentence about the same thing may be said

    def _build(self):
        from .overlay import Overlay

        self.overlay = Overlay(self)
        self.entry = self.pill.field.entry
        self.confirmation = None
        self.armed = self.deadline = 0.0
        self.asked_again = False
        self.answer, self.result, self.active_task, self.last_mode, self.shown = "", None, "", None, None
        self.logs = deque(maxlen=500)
        self.menu = QMenu()
        self.menu.aboutToShow.connect(self.fill_menu)
        self.timer = QTimer(self, interval=500, timeout=self.tick)
        self.timer.start()
        self.theme.changed.connect(self.restyle)
        self.restyle()

    def restyle(self):
        QApplication.instance().setWindowIcon(icon(self.theme))
        self.menu.setStyleSheet(skin(self.theme))
        self.tray.setIcon(icon(self.theme))
        self.pill.hasten()
        self.pill.field.update()

    # ---- the tray
    def fill_menu(self):
        from .kit import face

        menu, on = self.menu, self.listener.wanted or self.listener.active
        menu.setFont(face())
        menu.clear()
        for line in (
            ("Type something\tCtrl+Alt+F", self.type_something),
            ("Stop listening" if on else "Listen", self.toggle_microphone),
            None,
            ("Show Freefall" if self.pill.away else "Hide Freefall", lambda: self.pill.put_away(not self.pill.away)),
            ("Settings", self.open_settings),
            None,
            *([("Stop the task", self.stop_task)] if self.task or self.plan.busy else []),
            ("Quit Freefall", self.quit),
        ):
            menu.addAction(line[0], lambda then=line[1]: then()) if line else menu.addSeparator()

    def type_something(self):
        """The shortcut, or a click on the tray: the field opens where the pointer is. Once more, and it is closed again."""
        field = self.pill.field
        if field.shape == "open" and field.isActiveWindow() and not self.pill.away:
            field.entry.clear()
            return field.leave(True)
        self.pill.away = self.pill.full = False
        if not self.busy_window():
            self.track_foreground()
            self.pill.place()
            self.pill.arrange()
            field.open()

    def on_hotkey(self, number):
        (self.toggle_microphone, self.type_something, self.emergency_stop)[number - 1]()

    def take_key(self, key):
        """Another shortcut for the microphone. False when some other program uses it."""
        old = self.s.get("talk_key", 32)
        user32.UnregisterHotKey(None, 1)
        if not user32.RegisterHotKey(None, 1, 0x4003, key):
            user32.RegisterHotKey(None, 1, 0x4003, old)
            return False
        self.s["talk_key"] = key
        self.save()
        return True

    # ---- the windows
    def busy_window(self):
        """The welcome is open: nothing else is shown."""
        return self.setup.sheet is not None

    def open_settings(self, page=0):
        from .settings import Settings

        if self.busy_window():
            return
        if page in Settings.names:
            page = Settings.names.index(page)
        if self.sheet:
            self.sheet.nav.button(page if isinstance(page, int) else 0).setChecked(True)
        else:
            self.sheet = Settings(self, page if isinstance(page, int) else 0)
        self.sheet.show()
        self.sheet.raise_()
        self.sheet.activateWindow()

    def sheet_closed(self, sheet):
        if self.sheet is sheet:
            self.sheet = None
            sheet.deleteLater()
            self.focus_back()

    # ---- what is typed
    def run(self, text):
        """A request that was typed. One that is spoken goes to the plan directly."""
        request = text.strip()
        if not request:
            return
        if self.private and self.private.on:
            self.entry.clear()
            return self.private.take(request)
        if len(request) > 4000:
            return self.note("Please keep it under 4,000 characters.", "warn")
        if not self.confirmation and self.mine(request):
            return self.entry.clear()
        if not self.allowed():
            self.entry.clear()
            return self.agree(lambda: self.run(request))
        if not self.can_run():
            return
        self.entry.clear()
        self.plan.hear(request) if self.plan.enabled() else self.start_cloud(request)
        self.controls()

    def can_run(self):
        if self.confirmation or self.preview or self.busy_window():
            return False
        if self.pending_q and time.monotonic() - self.pending_q[2] >= 600:
            self.stop_task()
            self.note("My question is too old by now. Please say again what you want.", "warn")
            return False
        return True

    # ---- what changes
    def mode_changed(self):
        mode = self.mode()
        if mode != self.last_mode:
            if self.last_mode is not None:
                self.plan.halt()
            self.drive_ok, self.pending_q, self.last_mode = False, None, mode
            self.plan.agent.warm()
        self.controls()

    def controls(self):
        """Something has begun or ended: what stands below the blossom may have to change."""
        self.pill.arrange()
        self.overlay.state(
            "waiting" if self.pending_q or self.confirmation else "working" if self.task or self.plan.busy else "idle"
        )

    def render(self):
        """An answer that no plan has told yet is shown once."""
        if self.result is not self.shown:
            self.shown = self.result
            if self.result and self.result[0] != "Freefall" and "host" not in self.plan.parts:
                self.handsfree.panel.present(str(self.result[1]), True)
        self.pill.arrange()

    def begin_task(self, task):
        self.active_task = task
        self.overlay.clear()
        self.result, self.answer = None, ""
        self.render()

    def note(self, text, kind="info", aloud=True):
        """Something that the user should know: shown, and spoken when the answers are."""
        self.log(text)
        if kind in ("err", "warn") and not self.pending_q:
            self.result = self.shown = ("What happened", text)
            if not self.listener.wanted:
                self.handsfree.panel.present(text, True)
            elif aloud and not self.listener.asleep:
                told = len(self.listener.voice.said), self.listener.voice.last
                QTimer.singleShot(
                    self.say_after,
                    lambda: (
                        self.listener.tell(text)
                        if told == (len(self.listener.voice.said), self.listener.voice.last)
                        else None
                    ),
                )
            self.render()

    def plan_over(self):
        """The last step is done."""
        if self.listener.active:
            self.listener.status("Listening")
        self.controls()
        self.render()

    # ---- questions that a yes or a no answers
    def asks(self):
        return bool(self.confirmation or self.own.question)

    def question(self, text, then, act=""):
        super().question(text, then, act)
        self.pill.arrange()

    def answer_with(self, yes):
        """The two buttons."""
        self.handsfree.panel.clear()
        if self.confirmation:
            self.decide(yes)
        elif self.own.question:
            (_, then, otherwise, _), self.own.question = self.own.question, None
            (then if yes else otherwise or (lambda: None))()
        self.controls()

    def tick(self):
        if self.confirmation:
            left = self.deadline - time.monotonic()
            if left <= 0:
                self.decide(False)
            elif self.listener.active and left < 240 and not self.asked_again:
                self.asked_again = True
                self.ask_aloud()
        elif self.pill.field.shape == "ask" and not self.asks():
            self.pill.arrange()  # it was answered by voice, or is too old

    def ask_confirm(self, e):
        """The task asks for a yes. Silence is never one."""
        self.decide(False)
        self.confirmation, self.asked_again = e, False
        self.armed, self.deadline = time.monotonic() + 0.8, time.monotonic() + 300
        from ffdrive.intent import act

        self.act = act(str(e.get("summary") or ""))
        self.ask_aloud()
        self.controls()

    def ask_aloud(self):
        """What is to be confirmed, in full. The answer is no part of the question: it would be taken for an echo."""
        what, voice = (
            str(self.confirmation.get("summary") or "I need your permission").strip().rstrip(".?!"),
            self.listener.voice,
        )
        told = voice.last
        self.say(f"{what}. Shall I?", 400)
        if self.listener.asleep and voice.last != told:
            voice.say(f"{what}. Shall I? Please begin your answer with my name.", 400)
        self.asking = f"{what}. " + ("Say “yes” or “no”." if self.listener.active else "Shall I?")
        self.handsfree.panel.present(self.asking, True)

    def decide(self, ok):
        if not self.confirmation:
            return
        e, self.confirmation = self.confirmation, None
        valid = self.armed <= time.monotonic() < self.deadline
        self.send(dict(cmd="confirm", id=e.get("id"), ok=bool(ok and valid and self.task)))
        self.controls()

    def cancel_confirm(self):
        self.decide(False)

    # ---- the task process
    def stop_task(self, checked=False, *, voice=False):
        if not voice:
            self.end_modes()
            self.plan.halt()
            self.listener.voice.hush()
            self.handsfree.panel.clear()
        self.cancel_confirm()
        self.pending_q = None
        self.overlay.clear()
        if self.task:
            super().stop_task()
        self.result = self.shown = ("Stopped", "Stopped.")
        self.controls()

    def on_event(self, e):
        ev = e.get("ev")
        if e.get("generation", self.generation) != self.generation:
            if ev == "confirm":
                self.send(dict(cmd="confirm", id=e.get("id"), ok=False))
            return
        self.journal.event(e)
        if way := self.WAYS.get(ev):
            who, how = way
            return getattr(getattr(self, who) if who else self, how)(e)
        if ev in ("aside", "panel_in_way"):
            self.pill.dodge()
        elif ev == "told":
            self.handsfree.panel.present(str(e.get("text") or ""), True)
            if self.listener.active:
                self.listener.voice.say(str(e.get("text") or ""), 420)
        elif ev == "noted":  # it keeps something about the user from now on, and does not do that secretly
            self.pill.flash("Noted" if len(str(e.get("text"))) > 60 else f"Noted: {e.get('text')}", 3.5)
        elif ev == "style":  # the language of messages or answers, from now on: they have said so in their own words
            from .settings import update
            from ffdrive import styles

            key, value = e.get("key"), str(e.get("value") or "")
            if key in ("types_in", "answers_in") and (not value or styles.known(value)):
                if self.s.get(key, "") != value:
                    update(self, key, value)
                what = "Messages" if key == "types_in" else "Answers"
                self.pill.flash(f"{what} from now on: {styles.name(value) if value else 'as you speak'}", 5)
        elif ev == "heeded":
            self.plan.heeded(e.get("ok") is True)
        elif ev in ("stderr", "log"):
            text = e.get("msg", "")
            self.log(text)
            self.escaped = self.escaped or text.startswith("Esc twice")
            self.taken = self.taken or text.startswith("you took over")
        elif ev == "answer_delta":
            self.answer += e.get("text", "")
        elif ev == "result":
            self.outcome = e
            if e.get("none") or e.get("more") or e.get("drawn"):
                return  # nothing was done, or it is to be seen on the screen itself
            status, answer = e.get("status", "failed"), str(e.get("summary") or self.answer)
            self.answer = ""
            if status == "asked":
                # A request to repeat unclear speech has no task to continue.
                self.pending_q = (self.last_task, answer, time.monotonic()) if e.get("routed") != "clarify" else None
                self.result = ("Freefall asks", answer)
            else:
                self.result = (
                    dict(done="Done", unverified="Not verified", stopped="Stopped", blocked="Blocked").get(
                        status, "What happened"
                    ),
                    answer + ("\n\n" + e["draft"] if status == "done" and e.get("draft") else ""),
                )
            self.render()

    def on_task_done(self, code):
        self.cancel_confirm()
        self.task, self.task_kind = None, ""
        if "host" in self.plan.parts:
            outcome, self.outcome = self.outcome, None
            self.plan.finished(outcome)
            self.controls()
            return self.wait_for_words()
        self.result = self.result or (
            "What happened" if code else "Finished",
            "That stopped before it was finished." if code else "Done.",
        )
        self.controls()
        if self.listener.active:
            self.shown = self.result  # the listener tells it
            self.listener.finished()
        self.render()
        self.wait_for_words()

    def wait_for_words(self):
        """The task has asked something, and nobody listens: the field opens for the answer."""
        if (self.pending_q or self.plan.asked) and not self.listener.active and not self.closing and not self.task:
            self.pill.field.open("Your answer")
