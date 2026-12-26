"""Bounded sequences of explicit app and semantic steps, resolved on fresh UIA frames."""

from dataclasses import dataclass, field
import json
import re
from . import evidence, intent, launcher


@dataclass
class Sequence:
    steps: list
    index: int = 0
    owner: str = ""
    hwnd: int = 0
    before: list = field(default_factory=list)
    proposed: set = field(default_factory=set)
    current: str = ""
    last_scope: object = None

    @classmethod
    def parse(cls, text):
        if intent.sensitive(text) or any(c in text for c in ('"', "\n", ";")):
            return
        steps = re.split(
            r",?\s+(?:and then|then|and)\s+(?=open |launch |go to |navigate to |select |expand |collapse |turn on |turn off |toggle )",
            text.strip(),
            flags=re.I,
        )
        if not 2 <= len(steps) <= 7:
            return
        plan = []
        for step in steps:
            m = re.fullmatch(r"(?:open|launch) (?:the )?(.+?)[.!]?", step, re.I)
            if m and launcher.normalize(m[1]) in launcher.APPS:
                app = launcher.resolve_app(m[1])
                if not app or not app[2]:
                    return
                plan.append(("app", m[1], app[2]))
            elif re.fullmatch(
                r"(?:go to|navigate to|select|turn on|turn off|expand|collapse|toggle) [^,\n]{1,120}", step, re.I
            ):
                plan.append(("state", step, ""))
            else:
                return
        if plan[-1][0] == "state":
            return cls(plan)

    def next(self, win, rows, refs, patterns, goal, consistent):
        ask = 'say "Which window or control should I use for the remaining step?"'
        while self.index < len(self.steps):
            kind, text, owner = self.steps[self.index]
            self.current = text
            if kind == "app":
                if not win or win.exe != owner:
                    if self.index in self.proposed:
                        return ask
                    self.proposed.add(self.index)
                    return "open " + json.dumps(text)
                if not consistent:
                    return ask
                self.owner, self.hwnd = owner, win.hwnd
                self.last_scope = goal.active
                via = "foreground"
            else:
                if not consistent or not win or self.hwnd and (self.hwnd != win.hwnd or self.owner != win.exe):
                    return ask
                self.owner, self.hwnd = win.exe, win.hwnd
                if not self.before:
                    self.before = list(rows)
                if not evidence.goal_check(text, self.before, rows):
                    cmd = evidence.navigation_line(text, refs, patterns, rows)
                    if not cmd or cmd.startswith("done"):
                        return ask
                    return cmd
                self.last_scope = goal.active
                via = "UIA"
            goal.completed.append((kind, via))
            self.index += 1
            if self.index < len(self.steps):
                self.before = []
            goal.remaining = [s[1] for s in self.steps[self.index :]]
        return 'done "Verified each requested step."'

    def verified(self, win, rows, scope):
        return bool(
            self.index == len(self.steps)
            and win
            and win.hwnd == self.hwnd
            and win.exe == self.owner
            and self.last_scope == scope
            and evidence.goal_check(self.current, self.before, rows)
        )
