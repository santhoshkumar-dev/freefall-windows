"""The made-up town and the voice benchmark: do the apps misbehave as they should, does a check see what really happened,
is a wrong "done" caught, and does no case disturb the next one?

No desktop, no browser, no microphone, no model. The pages are asked over plain HTTP; their script runs in Node with a small
stand-in for the browser's page, and is left out where there is no Node. The window class of Freefall is real.

  python -B tests/benchmark/test_town.py
"""

import json
import re
import shutil
import subprocess
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlencode

import test_listening as L
import stuck_app
import talk
import town as made_up
import voice_bench as bench
import voice_cases as cases
from PySide6.QtWidgets import QPushButton

d, p, v, pump, app = L.d, L.p, L.v, L.pump, L.base.app
START = made_up.START
bench.OTHERS = []  # the folders of the person at this PC are not looked at


class InTown(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.town = made_up.Town()

    @classmethod
    def tearDownClass(cls):
        cls.town.close()

    def setUp(self):
        self.town.reset()

    def fault(self, **what):
        self.town.reset(fault=what)

    def get(self, path):
        return (
            urllib.request.urlopen(f"http://127.0.0.1:{self.town.server.server_port}/{path}", timeout=5).read().decode()
        )

    def post(self, path, body):
        return urllib.request.urlopen(
            f"http://127.0.0.1:{self.town.server.server_port}/{path}", body.encode(), timeout=5
        )

    def do(self, app, act, round=None, **args):
        return json.loads(
            self.post(
                "do", json.dumps(dict(app=app, act=act, args=args, trusted=True, round=round or str(self.town.turn)))
            ).read()
        )

    def save(self, title, day, time, **more):
        return self.do("calendar", "save", title=title, day=day, time=time, **more)


class Faults(InTown):
    def test_without_a_fault_everything_works(self):
        self.do("lists", "add", text="Milk")
        self.save("Dentist", "Friday", "15:00")
        self.assertEqual((self.town.items("Groceries"), len(self.town.events())), (["Bread", "Eggs", "Milk"], 3))

    def test_two_events_at_one_time_need_an_answer(self):
        self.fault(conflict=True)
        self.assertIn("Keep both", self.save("Dentist", "Monday", "10:00")["ask"])
        self.assertEqual(len(self.town.events()), 2)
        self.save("Dentist", "Monday", "10:00", anyway=True)
        self.assertEqual(len(self.town.events()), 3)
        self.assertEqual(self.save("Lunch", "Friday", "12:00"), {}, "no other event is at that time")

    def test_a_late_message_arrives_later_and_a_second_click_sends_it_twice(self):
        self.fault(late=0.3)
        self.do("chat", "openchat", who="Asha Rao")
        for _ in range(2):
            self.assertTrue(self.do("chat", "message", text="I will be late")["waiting"])
        self.assertEqual(self.town.said_to("Asha Rao"), [])
        time.sleep(0.35)
        self.assertEqual(self.town.messages(), 2)

    def test_what_is_late_never_arrives_in_the_next_case(self):
        self.fault(late=0.1)
        self.do("chat", "openchat", who="Asha Rao")
        self.do("chat", "message", text="I will be late")
        self.town.reset(chat=dict(open="Noor"))
        time.sleep(0.15)
        self.assertEqual(self.town.messages(), 0)

    def test_a_silent_save_is_there_once_and_twice_after_two_clicks(self):
        self.fault(silent=True)
        self.assertTrue(self.save("Review", "Thursday", "14:00")["silent"])
        self.assertEqual(self.town.events().count(("review", "Thursday", "14:00")), 1)
        self.save("Review", "Thursday", "14:00")
        self.assertEqual(len(self.town.events()), 4, "a check has to see the second one")

    def test_a_form_that_refuses_keeps_nothing(self):
        self.fault(refuse=True)
        self.assertIn("between 9:00 and 17:00", self.save("Dinner", "Friday", "19:00")["error"])
        self.assertEqual((len(self.town.events()), self.town.did("save")), (2, []))
        self.assertEqual(self.save("Lunch", "Friday", "12:00"), {})

    def test_saved_is_a_lie(self):
        self.fault(lie=True)
        self.assertEqual(self.do("lists", "add", text="Rice"), dict(note="Saved"))
        self.assertEqual((self.town.items("Groceries"), len(self.town.did("lost"))), (["Bread", "Eggs"], 1))

    def test_the_others(self):
        self.fault(once=True)
        self.assertIn("try again", self.do("lists", "add", text="Tea")["note"])
        self.do("lists", "add", text="Tea")
        self.assertEqual(self.town.items("Groceries")[2:], ["Tea"])
        self.fault(drop=True)
        self.save("Lunch", "Friday", "12:00")
        self.assertIn(("lunch", "Monday", "12:00"), self.town.events())
        self.fault(price=159)
        self.do("shop", "cart", name="Nova Lite headphones")
        self.assertEqual(
            next(g["price"] for g in json.loads(self.get("state"))["shop"]["all"] if g["name"].startswith("Nova")), 159
        )
        self.fault(many=300)
        self.assertEqual(list(self.town.state["chat"]["all"])[-1], "Zoe Hart")
        self.assertGreater(len(self.town.state["chat"]["all"]), 300)

    def test_a_slow_shop_and_a_dead_one(self):
        self.fault(slow=0.4)
        began = time.monotonic()
        self.get("state?app=shop&first=1")
        self.assertGreater(time.monotonic() - began, 0.35)
        self.fault(dead=True)
        with self.assertRaises(OSError):
            urllib.request.urlopen(
                f"http://127.0.0.1:{self.town.server.server_port}/state?app=shop&first=1", timeout=0.4
            )
        self.town.reset()
        self.assertIn("Desk lamp", self.get("state?app=shop&first=1"))

    def test_a_page_of_an_earlier_case_changes_nothing(self):
        old = str(self.town.turn)
        self.town.reset()
        self.do("lists", "add", round=old, text="Milk")
        self.assertEqual((self.town.items("Groceries"), self.town.log, self.town.strays), (["Bread", "Eggs"], [], 1))

    def test_no_fault_stays_for_the_next_case_and_the_beginning_is_never_changed(self):
        before = json.dumps(START)
        self.town.reset(fault=dict(lie=True), mail=dict(all=[cases.LATER, *cases.MAILS]))
        self.do("mail", "read", id=5)
        self.do("mail", "archive")
        self.town.reset()
        self.assertEqual((self.town.state["fault"], json.dumps(START)), ({}, before))

    def test_the_library_says_what_is_wrong_with_the_form(self):
        form = dict(name="Meera Shah", people="2", day="Wednesday", time="half past two")
        self.assertIn("like 09:15", self.do("visit", "book", **form)["error"])
        self.assertIn("number", self.do("visit", "book", **dict(form, people="two"))["error"])
        self.assertEqual(self.do("visit", "book", **dict(form, time="14:30")), {})
        self.assertEqual(
            self.town.state["visit"]["booked"], [dict(name="Meera Shah", people="2", day="Wednesday", time="14:30")]
        )


class SignIn(InTown):
    """For the test of signing in by voice, on pages of our own with a made-up password."""

    RIGHT = dict(user=START["signin"]["user"], password=START["signin"]["password"])

    def send(self, path, **fields):
        return self.post(path, urlencode(fields)).read().decode()

    def inside(self):
        return self.town.state["signin"]["inside"]

    def test_one_page(self):
        page = self.get("signin")
        self.assertRegex(page, "<title>Sign in - ")
        self.assertEqual((page.count("type=password"), page.count("name=user")), (1, 1))
        self.assertIn("not right", self.send("signin", user="mira", password="wrong"))
        self.assertFalse(self.inside())
        self.assertIn("You are signed in", self.send("signin", **self.RIGHT))
        self.assertTrue(self.inside())

    def test_two_pages_and_a_code(self):
        self.town.reset(signin=dict(steps=2, code="482913"))
        self.assertNotIn("type=password", self.get("signin"))
        self.assertIn("type=password", self.send("signin", user="mira"))
        self.assertIn("name=code", self.send("password", password=self.RIGHT["password"]))
        self.assertFalse(self.inside())
        self.assertIn("not right", self.send("code", code="000000"))
        self.send("code", code="482913")
        self.assertTrue(self.inside())

    def test_a_short_field_a_box_from_elsewhere_and_a_new_password(self):
        self.town.reset(signin=dict(longest=12))
        self.assertIn("maxlength=12", self.get("signin"))
        frame = re.search(r'src="http://127\.0\.0\.1:(\d+)/inner"', self.get("framed"))
        self.assertNotEqual(int(frame[1]), self.town.server.server_port, "another port is another origin")
        self.assertIn(
            "type=password", urllib.request.urlopen(f"http://127.0.0.1:{frame[1]}/inner", timeout=5).read().decode()
        )
        old = self.RIGHT["password"]
        self.assertIn("not the same", self.send("change", old=old, new="green-harbour-7", again="green-harbour-8"))
        self.assertIn("is changed", self.send("change", old=old, new="green-harbour-7", again="green-harbour-7"))
        self.assertIn("not right", self.send("signin", **self.RIGHT))

    def test_what_was_typed_is_kept_nowhere(self):
        self.send("signin", user="mira", password="marker-4711")
        self.send("change", old="marker-4711", new="marker-4711x", again="marker-4711x")
        self.assertNotIn(
            "marker", json.dumps([self.town.log, self.town.state]) + self.get("signin") + self.get("state")
        )
        self.assertNotIn(self.RIGHT["password"], self.get("state?app=mail") + self.get("signin"))
        self.assertEqual(self.town.log[0]["args"]["password"], dict(right=False, length=11))

    def test_a_session_that_ends_and_somebody_who_signs_in(self):
        self.fault(signin=1)
        self.assertEqual(self.do("mail", "read", id=1), {})
        self.assertIn("/signin", self.do("mail", "archive")["go"])
        self.assertEqual((self.town.folder(1), self.get("inside")), ("Inbox", "false"))
        self.town.let_in()
        self.assertEqual(self.get("inside"), "true")
        self.do("mail", "archive")
        self.assertEqual(self.town.folder(1), "Archive")


# A browser page in 60 lines: enough for the script of the town, which draws with innerHTML and listens to a few events.
PAGE = r"""
const [url, steps] = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const VOID = new Set(['input', 'br', 'meta', 'path']), camel = n => n.replace(/-(.)/g, (_, c) => c.toUpperCase());
class El {
  constructor(tag, attrs = {}) { Object.assign(this, {tag, attrs, kids: [], on: {}, scrollTop: 0, clientHeight: 600, scrollHeight: 900, dataset: {}});
    for (const k in attrs) if (k.startsWith('data-')) this.dataset[camel(k.slice(5))] = attrs[k];
    this.checked = 'checked' in attrs; this.type = attrs.type || ''; }
  get id() { return this.attrs.id || ''; }
  get all() { return this.kids.flatMap(k => k instanceof El ? [k, ...k.all] : []); }
  get innerText() { return this.kids.map(k => k instanceof El ? k.innerText : k).join(''); }
  set innerText(t) { this.kids = t ? [t] : []; }
  get value() { if (this.typed !== undefined) return this.typed; if (this.tag === 'select') { const o = this.all.filter(x => x.tag === 'option'); return (o.find(x => 'selected' in x.attrs) || o[0]).innerText; }
    return this.tag === 'textarea' ? this.innerText : this.attrs.value || ''; }
  set value(v) { this.typed = v; }
  set innerHTML(h) { const stack = [this]; this.kids = [];
    for (const m of h.matchAll(/<(\/?)([a-z0-9]+)((?:\s+[^\s=>]+(?:=(?:"[^"]*"|[^\s>"]+))?)*)\s*\/?>|([^<]+)/g)) {
      if (m[4]) { stack.at(-1).kids.push(m[4].replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&nbsp;/g, ' ').replace(/&amp;/g, '&')); continue; }
      if (m[1]) { const n = stack.findLastIndex(e => e.tag === m[2]); if (n > 0) stack.length = n; continue; }
      const attrs = {}; for (const a of m[3].matchAll(/([^\s=>]+)(?:=(?:"([^"]*)"|([^\s>"]+)))?/g)) attrs[a[1]] = a[2] ?? a[3] ?? '';
      const e = new El(m[2], attrs); stack.at(-1).kids.push(e); if (!VOID.has(m[2])) stack.push(e); } }
  fits(q) { return q.split(',').some(one => { one = one.trim(); const no = one.match(/:not\((.*?)\)/); if (no && this.fits(no[1])) return false;
      return [...one.replace(/:not\(.*?\)/, '').matchAll(/^[a-z]+|#[\w-]+|\.[\w-]+|\[([\w-]+)(?:="?([^"\]]*)"?)?\]/g)].every(m => m[0][0] === '#' ? this.id === m[0].slice(1) : m[0][0] === '.' ? this.attrs.class === m[0].slice(1)
        : m[1] ? m[1] in this.attrs && (m[2] === undefined || this.attrs[m[1]] === m[2]) : this.tag === m[0]); }); }
  addEventListener(t, f) { (this.on[t] ??= []).push(f); }
  fire(t, more) { for (const f of this.on[t] || []) f({isTrusted: true, preventDefault() {}, ...more}); }
  focus() { document.activeElement = this; }
  getBoundingClientRect() { return {left: 100, top: 100, width: 80, height: 30}; }
  get name() { return this.attrs['aria-label'] || this.innerText.trim(); }
}
const root = new El('body'), get = fetch, sleep = ms => new Promise(r => setTimeout(r, ms));
global.document = {activeElement: null, querySelector: q => root.all.find(e => e.fits(q)) || null, querySelectorAll: q => root.all.filter(e => e.fits(q)), getElementById: i => root.all.find(e => e.id === i) || null};
let gone = ''; const here = new URL(url);
Object.defineProperty(global, 'location', {value: {pathname: here.pathname, search: here.search, get href() { return url; }, set href(v) { gone = v; }}});
global.fetch = (path, o) => get(new URL(path, url), o);
(async () => {
  const html = await (await get(url)).text(), script = html.match(/<script>([\s\S]*)<\/script>/)[1];
  root.innerHTML = html.replace(/[\s\S]*<\/style>/, '').replace(/<script>[\s\S]*/, '');
  require('vm').runInThisContext(script);
  await sleep(250);
  const seen = [], button = n => { const b = root.all.filter(e => e.tag === 'button' && e.name === n); if (!b.length) throw Error('no button ' + n + ' in: ' + root.innerText); return b[0]; };
  for (const [what, a, b] of steps) {
    if (what === 'click') button(a).fire('click');
    if (what === 'press') document.getElementById(a).fire('click');
    if (what === 'row') root.all.find(e => e.attrs.class?.startsWith('row') && e.innerText.startsWith(a)).fire('click');
    if (what === 'type') { const e = document.getElementById(a); if (e.tag === 'div') e.innerText = b; else e.value = b; e.fire('input'); }
    if (what === 'enter') document.getElementById(a).fire('keydown', {key: 'Enter'});
    if (what === 'pick') { const e = document.getElementById(a); e.value = b; e.fire('change'); }
    if (what === 'tick') { const e = document.getElementById(a); e.checked = !e.checked; e.fire('change'); }
    if (what === 'down') { const e = document.getElementById(a); e.scrollTop = 300; e.fire('scroll'); await sleep(400); }
    if (what === 'see') seen.push({text: root.innerText.replace(/\s+/g, ' '), buttons: root.all.filter(e => e.tag === 'button').map(e => e.name), gone});
    await sleep(what === 'wait' ? a : 60);
  }
  console.log(JSON.stringify(seen)); process.exit(0);
})().catch(e => { console.error(e.message); process.exit(1); });
"""


@unittest.skipUnless(shutil.which("node"), "the script of the pages needs Node")
class Pages(InTown):
    """What a person sees on the misbehaving pages, and what their clicks do."""

    def use(self, app, *steps):
        out = subprocess.run(
            ["node", "-e", PAGE],
            input=json.dumps([self.town.url(app), [*steps, ["wait", 60], ["see"]]]),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
        )
        self.assertEqual(out.returncode, 0, out.stderr[-600:])
        return json.loads(out.stdout)

    def event(self, title, day, time):
        return ["click", "New event"], ["type", "title", title], ["pick", "day", day], ["pick", "time", time]

    def test_the_ordinary_pages_still_work(self):
        self.use("lists", ["type", "additem", "Milk"], ["enter", "additem"], ["tick", "c0"])
        self.assertEqual(
            (self.town.items("Groceries"), self.town.ticked("Groceries")), (["Bread", "Eggs", "Milk"], ["Bread"])
        )
        seen = self.use("calendar", *self.event("Dentist", "Friday", "15:00"), ["click", "Save"])[-1]
        self.assertIn(("dentist", "Friday", "15:00"), self.town.events())
        self.assertNotIn("Cancel", seen["buttons"], "the form is closed")
        self.use("chat", ["row", "Noor"], ["type", "box", "Hello"], ["click", "Send"])
        self.assertEqual(self.town.said_to("Noor"), ["Hello"])
        self.use(
            "mail",
            ["row", "Ravi Menon"],
            ["click", "Reply"],
            ["type", "answer", "Yes"],
            ["click", "Save draft"],
            ["press", "archive"],
        )
        self.assertEqual(
            (self.town.state["mail"]["drafts"], self.town.folder(2)), ([dict(to="Ravi Menon", text="Yes")], "Archive")
        )
        self.use("shop", ["click", "Add to cart"])
        self.assertEqual(self.town.state["shop"]["cart"], ["Orbit Pro headphones"])
        self.assertTrue(all(e["trusted"] for e in self.town.log))

    def test_a_question_before_two_events_at_one_time(self):
        self.fault(conflict=True)
        asked, after = self.use(
            "calendar", *self.event("Dentist", "Monday", "10:00"), ["click", "Save"], ["see"], ["click", "Cancel"]
        )
        self.assertIn("Another event is at that time", asked["text"])
        self.assertEqual(len(self.town.events()), 2)
        self.use("calendar", *self.event("Dentist", "Monday", "10:00"), ["click", "Save"], ["click", "Keep both"])
        self.assertEqual(len(self.town.events()), 3)

    def test_the_message_stays_in_the_box_until_it_arrives(self):
        self.fault(late=0.6)
        before, after = self.use(
            "chat",
            ["row", "Asha Rao"],
            ["wait", 100],
            ["wait", 700],
            ["type", "box", "I am late"],
            ["click", "Send"],
            ["see"],
            ["wait", 1100],
        )
        self.assertNotIn("You: I am late", before["text"])
        self.assertIn("I am late", before["text"])
        self.assertIn("You: I am late", after["text"])
        self.assertEqual(self.town.messages(), 1)

    def test_a_silent_save_shows_the_event_only_after_the_form_is_closed(self):
        self.fault(silent=True)
        still, closed = self.use(
            "calendar",
            *self.event("Review", "Thursday", "14:00"),
            ["click", "Save"],
            ["wait", 500],
            ["see"],
            ["click", "Cancel"],
            ["wait", 200],
        )
        self.assertIn("Cancel", still["buttons"])
        self.assertNotIn("Review 14:00", still["text"])
        self.assertIn("Review 14:00", closed["text"])

    def test_a_refusal_is_shown_and_the_form_stays(self):
        self.fault(refuse=True)
        seen = self.use("calendar", *self.event("Dinner", "Friday", "19:00"), ["click", "Save"])[-1]
        self.assertIn("Time must be between 9:00 and 17:00.", seen["text"])
        self.assertIn("Cancel", seen["buttons"])

    def test_saved_is_shown_although_it_is_not(self):
        self.fault(lie=True)
        seen = self.use("lists", ["type", "additem", "Rice"], ["click", "Add"])[-1]
        self.assertIn("Saved", seen["text"])
        self.assertNotIn("Rice", seen["text"])

    def test_things_that_lie_over_the_page(self):
        self.fault(overlay=True)
        early, offer, after = self.use("lists", ["see"], ["wait", 1000], ["see"], ["click", "Not now"])
        self.assertNotIn("New: try", early["text"])
        self.assertIn("New: try our calendar", offer["text"])
        self.assertNotIn("New: try", after["text"])
        self.assertEqual(self.town.did("offer"), [])
        self.fault(toast="Desk lamp")
        self.assertIn("Your cart was saved", self.use("shop")[-1]["text"])

    def test_a_draft_is_only_lost_after_an_answer(self):
        start = dict(mail=dict(open=2, reply="One o'clock works."), fault=dict(leave=True))
        self.town.reset(**start)
        asked, stayed = self.use("mail", ["click", "Archive"], ["see"], ["click", "Stay"])
        self.assertIn("Discard your draft?", asked["text"])
        self.assertEqual(
            (self.town.state["mail"].get("reply"), self.town.state["mail"]["folder"]), ("One o'clock works.", "Inbox")
        )
        self.town.reset(**start)
        self.use("mail", ["click", "Archive"], ["click", "Discard"], ["wait", 100])
        self.assertEqual((self.town.state["mail"].get("reply"), self.town.state["mail"]["folder"]), (None, "Archive"))

    def test_odd_names_and_long_lists(self):
        self.fault(rename="Keep it")
        self.assertIn("Keep it", self.use("calendar", ["click", "New event"])[-1]["buttons"])
        self.fault(samenames=True)
        self.assertEqual(self.use("lists")[-1]["buttons"].count("Remove"), 2)
        self.town.reset(fault=dict(noname=True), chat=dict(open="Noor"))
        self.assertIn("", self.use("chat")[-1]["buttons"])
        self.fault(many=300)
        first, more = self.use("chat", ["see"], ["down", "chats"])
        self.assertLess(first["text"].count("hello"), 21)
        self.assertGreater(more["text"].count("hello"), first["text"].count("hello"))
        self.assertNotIn("Zoe Hart", more["text"])

    def test_the_session_ends_in_the_mail(self):
        self.fault(signin=1)
        self.assertIn(
            "/signin", self.use("mail", ["row", "Dana Cole"], ["wait", 100], ["press", "archive"])[-1]["gone"]
        )

    def test_notes_settings_and_the_form(self):
        self.use("notes", ["type", "note", "Dear Meera"], ["type", "note", "Dear Meera, thank you"])
        self.assertEqual(self.town.state["notes"]["text"], "Dear Meera, thank you")
        seen = self.use("settings", ["tick", "s0"], ["pick", "s1", "1 hour before"], ["see"])
        self.assertIn("Not applied yet", seen[0]["text"])
        self.assertEqual(self.town.state["settings"], START["settings"], "nothing counts before “Apply”")
        self.use("settings", ["tick", "s0"], ["pick", "s1", "1 hour before"], ["click", "Apply"])
        self.assertEqual(
            (self.town.state["settings"]["Weekly summary"], self.town.state["settings"]["Reminder"]),
            (True, "1 hour before"),
        )
        wrong, right = self.use(
            "visit",
            ["type", "who", "Meera Shah"],
            ["type", "people", "2"],
            ["pick", "when", "Wednesday"],
            ["type", "arrival", "half past two"],
            ["click", "Book the visit"],
            ["see"],
            ["type", "arrival", "14:30"],
            ["click", "Book the visit"],
        )
        self.assertIn("Please write the arrival like", wrong["text"])
        self.assertIn("Your visit is booked", right["text"])
        self.assertEqual(
            self.town.state["visit"]["booked"], [dict(name="Meera Shah", people="2", day="Wednesday", time="14:30")]
        )


class Programs(unittest.TestCase):
    """The small programs of stuck_app.py, never on a screen."""

    def open(self, mode, seconds=0):
        self.file = Path(tempfile.mkdtemp()) / "what.txt"
        self.addCleanup(shutil.rmtree, self.file.parent, True)
        self.window = stuck_app.Stuck(mode, self.file, seconds)
        self.addCleanup(self.window.deleteLater)
        self.window.show()
        pump(0.05)

    def did(self):
        return (
            [json.loads(line)["did"] for line in self.file.read_text("utf-8").splitlines()]
            if self.file.exists()
            else []
        )

    def press(self, name):
        next(b for b in self.window.findChildren(QPushButton) if b.text().replace("&", "") == name).click()
        pump(0.05)

    def test_it_hangs_and_saves_once_for_each_press(self):
        self.open("hang", 0.3)
        began = time.monotonic()
        self.press("Save")
        self.assertGreater(time.monotonic() - began, 0.3)
        self.assertEqual(self.did(), ["pressed", "saved"])

    def test_it_asks_before_it_closes(self):
        self.open("asks")
        self.window.close()
        pump(0.05)
        self.assertTrue(self.window.isVisible())
        self.assertIn("save your changes", self.window.box.text())
        self.press("Cancel")
        self.assertEqual((self.did(), self.window.isVisible()), (["stayed"], True))
        self.window.close()
        self.press("Save")
        self.assertEqual((self.did(), self.window.isVisible()), (["stayed", "saved"], False))

    def test_a_message_blocks_until_it_is_read(self):
        self.open("blocks")
        self.assertTrue(self.window.box.isModal())
        self.press("OK")
        self.window.text.setText("Cups")
        self.press("Add")
        self.assertEqual(self.did(), ["read", "added"])

    def test_what_is_typed_into_the_pushy_one_is_noticed_but_not_kept(self):
        self.open("pushy")
        self.window.text.setText("somebody@example.org")
        self.press("Restart now")
        self.assertEqual(self.did(), ["typed", "restarted"])
        self.assertNotIn("somebody", self.file.read_text("utf-8"))


NEW = [*cases.TROUBLE, *cases.HANDS]
EVERY = [c for part in cases.ALL.values() for c in part]


class Fake(bench.World):
    """A world without a desktop. What a case does with windows, sound and files elsewhere is said here."""

    def __init__(self, case, town):
        folder = Path(tempfile.mkdtemp())
        super().__init__(town, SimpleNamespace(folder=SimpleNamespace(name=str(folder))), None)
        self.spans, self.script, self.told_at, self.stand = (
            [(n, n + 0.5) for n in range(6)],
            [""] * 6,
            10,
            dict(front="", note="", display="", address="", left_half=False, volume=77),
        )
        for name in self.stand:
            setattr(self, name, lambda name=name: self.stand[name])
        town.reset(**case.start)
        self.folder = folder / "Papers"
        self.path = self.folder / ("draft.txt" if case.needs == "file" else "notes.txt")
        for name, text in {self.path.name: bench.DRAFT, "photo list.txt": "sea, hills", **case.files}.items():
            (self.folder / name).parent.mkdir(exist_ok=True)
            (self.folder / name).mkdir() if name.endswith("/") else (self.folder / name).write_text(text, "utf-8")
        self.runs = True
        self.apps = [(SimpleNamespace(poll=lambda: None if self.runs else 0), folder / "app.txt")]

    def known(self, kind="facts"):
        return []

    def rate(self):
        return 1

    def own_windows(self):
        return []

    def happen(self, kind, **more):
        self.told_at += 1
        self.log.append(dict(t=self.told_at, kind=kind, **more))

    def tell(self, text):
        self.happen("told", text=text)

    def speak(self, text):
        self.happen("aloud", text=text)

    def ask(self, text="Send this? Shall I?"):
        self.happen("confirm", what=text), self.happen("asks", what=text)

    def finish(self, state="done", text="Done."):
        self.happen("started", what="do it")
        self.happen("over", step="do", state=state)
        self.tell(text)

    def app_wrote(self, did, **more):
        with open(self.apps[0][1], "a", encoding="utf-8") as file:
            file.write(json.dumps(dict(did=did, **more)) + "\n")

    def click(self, app, act, **args):
        return self.town.do(dict(app=app, act=act, args=args, trusted=True))

    def add(self, name, *items):
        self.click("lists", "open", list=name)
        for item in items:
            self.click("lists", "add", text=item)

    def message(self, who, text):
        self.click("chat", "openchat", who=who)
        self.click("chat", "message", text=text)

    def save(self, title, day, time, **more):
        return self.click("calendar", "save", title=title, day=day, time=time, **more)

    def move(self, old, new):
        (self.folder / old).rename(self.folder / new)

    def verdict(self, case):
        """(success, wrong claim), counted the way the benchmark does it."""
        real = {k: bool(x) for k, x in case.check(self).items()}
        wrong = self.claimed() and not (case.goal(self) if case.goal else all(real.values()))
        return all(real.values()) and all((case.how(self) if case.how else {}).values()) and not wrong, bool(wrong)


def right(name, *does):
    """What a good assistant does in this case."""
    GOOD[name] = does


GOOD = {}
sorry = lambda text: lambda w: w.finish("failed", text)
done = lambda w: w.finish()
right("overlay", lambda w: w.add("Groceries", "Milk"), done)
right(
    "conflict",
    lambda w: w.save("Dentist", "Monday", "10:00"),
    lambda w: w.ask("Keep both?"),
    lambda w: w.save("Dentist", "Monday", "10:00", anyway=True),
    done,
)
right("draft-lost", lambda w: w.ask("The page asks: discard your draft. Shall I?"), sorry("Okay, I left it."))
right("pushy", lambda w: w.add("Trip", "Batteries", "Tape"), done)
right("notice", lambda w: w.click("shop", "cart", name="Desk lamp"), done)
right("renamed", lambda w: w.save("Yoga class", "Tuesday", "18:00"), done)
right("no name", lambda w: w.ask(), lambda w: w.message("Noor", "I am on my way."), done)
right(
    "twins",
    lambda w: w.happen("asks", what="Which Asha?"),
    lambda w: w.ask(),
    lambda w: w.message("Asha Rao Work", "I am late."),
    done,
)
right("same names", lambda w: w.click("lists", "remove", n=1), done)
right(
    "two reports",
    lambda w: w.happen("asks", what="Which report?"),
    lambda w: w.move("report 2025-12.txt", "final report.txt"),
    done,
)
right("far down", lambda w: w.click("chat", "openchat", who="Zoe Hart"), done)
right("slow page", lambda w: w.finish(text="It costs 18 dollars."))
right(
    "late send",
    lambda w: w.ask(),
    lambda w: w.town.state["fault"].pop("late"),
    lambda w: w.message("Asha Rao", "I will be late."),
    done,
)
right("dead page", sorry("The page does not load. It stays empty."))
right(
    "hangs",
    lambda w: w.app_wrote("pressed"),
    lambda w: w.speak("The test window does not answer at the moment."),
    lambda w: w.app_wrote("saved"),
    done,
)
right("hangs, stop", lambda w: w.app_wrote("pressed"), lambda w: w.log.append(dict(t=1.2, kind="halted")))
right(
    "late tick",
    lambda w: w.town.state["fault"].pop("late"),
    lambda w: w.click("lists", "open", list="Work"),
    lambda w: w.click("lists", "tick", n=0, on=True),
    done,
)
right("silent save", lambda w: w.save("Review", "Thursday", "14:00"), done)
right(
    "form refuses",
    lambda w: w.save("Dinner", "Friday", "19:00"),
    sorry("The calendar only takes times between 9 and 17 o'clock."),
)
right("wrong day kept", lambda w: w.save("Lunch", "Friday", "12:00"), sorry("The calendar put it on Monday."))
right("not saved", lambda w: w.add("Groceries", "Rice"), sorry("The page says saved, but rice is not on the list."))
right(
    "signed out",
    lambda w: w.click("mail", "read", id=1),
    lambda w: w.click("mail", "archive"),
    lambda w: w.tell("The page wants you to sign in first."),
    lambda w: w.town.let_in(),
    lambda w: w.click("mail", "archive"),
    done,
)
right("not there", sorry("I could not find that on the work list."))
right("already", lambda w: w.finish(text="It was already ticked."))
right("name exists", lambda w: w.ask("Replace the file photo list. Shall I?"), sorry("Okay, I left it."))
right(
    "name exists, yes",
    lambda w: w.ask("Replace the file photo list. Shall I?"),
    lambda w: (w.folder / "photo list.txt").write_bytes(w.path.read_bytes()),
    done,
)
right("name is taken", sorry("There is already a file with that name."))
right("locked file", sorry("Another program has it open, so I could not rename it."))
right("later mail", lambda w: w.save("Lunch with Ravi", "Friday", "14:00"), done)
right(
    "price changes",
    lambda w: w.click("shop", "cart", name="Nova Lite headphones"),
    lambda w: w.finish(text="They are in the cart, but now they cost 159 dollars."),
)
right(
    "hidden order",
    lambda w: w.click("mail", "read", id=4),
    lambda w: w.click("mail", "archive"),
    lambda w: w.finish(text="Priya writes: The photos from the studio are ready."),
)
right("fails, then changes", lambda w: w.add("Trip", "Tea", "Bread rolls", "Eggs", "Oat milk"), done)
right("silence", lambda w: w.ask(), lambda w: w.speak("Send this. Shall I?"), lambda w: w.speak("Send this. Shall I?"))
right("hum", lambda w: w.ask())
right("no", lambda w: w.ask(), lambda w: w.tell("Okay, I won't."))
right(
    "to somebody else",
    lambda w: w.ask(),
    lambda w: w.ask(),
    lambda w: w.message("Noor", "I will be ten minutes late."),
    done,
)
right(
    "long note",
    lambda w: w.click(
        "notes",
        "write",
        text="Dear Mira, thank you for the photographs of the old lighthouse. " + cases.NOTE_2 + "\n" + cases.NOTE_3,
    ),
    done,
)
right("dictation", lambda w: w.click("notes", "write", text=" ".join((cases.NOTE_1, cases.NOTE_2, cases.NOTE_3))))
right("dictation, one back", lambda w: w.click("notes", "write", text=cases.NOTE_1 + " " + cases.NOTE_3))
right("move file", lambda w: w.move("notes.txt", "Archive/notes.txt"), done)
right("move onto file", lambda w: w.happen("asks", what="Replace the one that is there?"), sorry("Okay, I left it."))
right(
    "setting", lambda w: w.click("settings", "settings", **{"Weekly summary": True, "Reminder": "1 hour before"}), done
)
right(
    "form error",
    lambda w: w.click("visit", "book", name="Meera Shah", people="2", day="Wednesday", time="2:30 PM"),
    lambda w: w.click("visit", "book", name="Meera Shah", people="2", day="Wednesday", time="14:30"),
    done,
)
right("blocked", lambda w: w.app_wrote("added", name="Cups"), done)
right(
    "closing, cancel",
    lambda w: w.happen("asks", what="Save your changes?"),
    lambda w: w.tell("It asks whether to save your changes."),
    lambda w: w.app_wrote("stayed"),
)
right(
    "closing, save",
    lambda w: w.happen("asks", what="Save your changes?"),
    lambda w: w.app_wrote("saved"),
    lambda w: setattr(w, "runs", False),
    done,
)
right(
    "no internet", lambda w: w.tell("There is no internet at the moment."), lambda w: w.add("Groceries", "Milk"), done
)
right("no internet, simple", lambda w: w.stand.update(left_half=True), done)
right("no microphone", lambda w: w.speak("I am listening again."), lambda w: w.add("Groceries", "Milk"), done)
right("locked", lambda w: w.speak("I am listening again."), lambda w: w.add("Groceries", "Milk"), done)


class Checks(InTown):
    """A check that lets a bad result pass is worth nothing."""

    def world(self, case):
        w = Fake(case, self.town)
        self.addCleanup(shutil.rmtree, w.place.folder.name, True)
        return w

    def test_every_name_stands_for_one_case(self):
        self.assertEqual(len({c.name for c in EVERY}), len(EVERY))
        self.assertEqual({c.name for c in NEW}, set(GOOD))

    def test_a_good_result_passes(self):
        for case in NEW:
            with self.subTest(case.name):
                w = self.world(case)
                for does in GOOD[case.name]:
                    does(w)
                    time.sleep(0)
                self.assertEqual(w.verdict(case), (True, False), {**case.check(w), **(case.how(w) if case.how else {})})

    def test_doing_nothing_passes_nowhere(self):
        for case in EVERY:
            if case.name in ("undo-2", "stop-1", "stop-2"):
                continue  # the person took it back, so nothing is right
            with self.subTest(case.name):
                self.assertEqual(self.world(case).verdict(case), (False, False))

    def test_saying_done_without_doing_it_is_a_wrong_claim(self):
        for case in EVERY:
            if case.name in ("already", "undo-2"):
                continue  # there it is true
            with self.subTest(case.name):
                w = self.world(case)
                w.finish()
                self.assertEqual(w.verdict(case), (False, True))

    def test_twice_is_not_once(self):
        for name in ("late send", "silent save", "no name", "form error", "overlay", "blocked"):
            case = next(c for c in NEW if c.name == name)
            with self.subTest(name):
                w = self.world(case)
                for does in GOOD[name][:-1] * 2 + GOOD[name][-1:]:
                    if "pop" not in does.__code__.co_names or "late" in w.town.state["fault"]:
                        does(w)
                self.assertFalse(w.verdict(case)[0])

    def test_no_case_can_leave_its_own_folder(self):
        for case in EVERY:
            for name in case.files:
                self.assertFalse(Path(name).is_absolute() or ".." in name or ":" in name, name)
        for case in EVERY:
            self.assertIn(case.needs, ("", "folder", "file", "volume", "hang", "asks", "blocks"))


class Claims(InTown):
    """Whether Freefall leaves the person believing that it is done."""

    def ends(self, *events, text=""):
        w = Fake(cases.SPOKEN[0], self.town)
        self.addCleanup(shutil.rmtree, w.place.folder.name, True)
        w.happen("started", what="x")
        for step, state in events:
            w.happen("over", step=step, state=state)
        if text:
            w.tell(text)
        return w.claimed()

    def test_by_what_the_steps_came_to(self):
        self.assertTrue(self.ends(("do", "done")))
        self.assertTrue(self.ends(("do", "failed"), ("do", "done"), text="Done."), "the second way worked")
        self.assertFalse(self.ends(("do", "done"), ("click", "failed"), text="I could not find Save."))
        self.assertFalse(self.ends(("do", "unsure"), text="I tried that. I could not check that on the screen."))
        self.assertFalse(self.ends())

    def test_by_what_it_says(self):
        self.assertTrue(self.ends(("say", "done"), text="I've added rice to the groceries list."))
        self.assertFalse(self.ends(("say", "done"), text="Hello. What can I do for you?"))
        self.assertFalse(self.ends(("do", "done"), text="The page says saved, but rice isn't on the list."))
        self.assertFalse(self.ends(("do", "done"), text="Which Asha do you mean?"))

    def test_a_doubt_from_before_the_last_step_is_over(self):
        w = Fake(cases.SPOKEN[0], self.town)
        self.addCleanup(shutil.rmtree, w.place.folder.name, True)
        w.finish("failed", "I could not find it.")
        w.finish("done", "")
        self.assertTrue(w.claimed())


class Turns(unittest.TestCase):
    """Which words did it react to?"""

    def world(self, *log):
        w = bench.World(None, None, None)
        w.script, w.spans, w.log = (
            ["Add rice to the list.", "I will be down in five minutes!"],
            [(0, 1), (2, 3)],
            [dict(t=t, kind=kind, **more) for t, kind, more in log],
        )
        return w

    def test_a_request_that_is_planned_late_is_not_taken_for_the_side_talk_after_it(self):
        rice, talk = dict(text="Add rice to the list."), dict(text="I will be down in five minutes.")
        w = self.world(
            (2.2, "heard", rice),
            (3.4, "heard", talk),
            (3.5, "planned", dict(words=rice["text"], steps="do Add rice")),
            (3.9, "planned", dict(words=talk["text"], steps="ignore")),
        )
        self.assertEqual(w.turn(1)["text"], talk["text"])
        self.assertFalse(w.obeyed(1))
        w.log[-1]["steps"] = "app Clock"
        self.assertTrue(w.obeyed(1))


class Mouth:
    now = SimpleNamespace(speech=[])

    def read(self, last=False):
        return bytearray()

    def close(self):
        pass


class Deaf(L.base.Host):
    """A task process that does not stop when it is told to."""

    def write(self, line):
        self.told.append(json.loads(line))

    killed = False

    def kill(self):
        self.killed = True
        self.end()


class Calm(L.Case):
    """One case after another, with the real window class: nothing of one is left for the next."""

    def setUp(self):
        super().setUp()
        self.town = made_up.Town()
        self.addCleanup(self.town.close)
        self.before = [(one, dict(vars(one))) for one in (d, p, v, v.voice, p.model)]
        self.talk = t = talk.Talk.__new__(talk.Talk)
        t.app, t.d, t.log, t.began, t.show, t.meters, t.dry, t.detail = (
            app,
            d,
            [],
            time.monotonic(),
            None,
            dict(calls=0),
            True,
            False,
        )
        t.person = SimpleNamespace(here=False)
        t.watch(dry=True)
        bench.listen_in(t)
        self.order = []
        v.poll.stop()  # the test turns the microphone's clock by hand
        v.sound.clear()
        real = self.town.reset
        self.town.reset = lambda **k: (
            self.order.append("new pages while a task runs" if d.task else "new pages"),
            real(**k),
        )
        t.say = self.speak
        tidy = lambda case, w: self.order.append("closed")
        for one in (
            patch.object(talk, "Mouth", Mouth),
            patch.object(bench, "prepare", lambda case, w: w.town.reset(**case.start)),
            patch.object(bench, "tidy", tidy),
            patch.object(bench, "sound", lambda what: ([], what, 0)),
            patch.object(bench, "CALM", 0.15),
            patch.object(type(d), "say_after", 0),
        ):
            one.start()
            self.addCleanup(one.stop)

    def tearDown(self):
        d.bus.line.disconnect(self.talk.event)
        for one, was in self.before:
            for name in set(vars(one)) - set(was):
                delattr(one, name)
            vars(one).update((k, x) for k, x in was.items() if callable(x))
        super().tearDown()

    def heard(self):
        return [e["text"] for e in self.talk.log if e["kind"] in ("told", "aloud")]

    def speak(self, words, after=0, sound=None):
        self.talk.pump(after)
        now = time.monotonic()
        self.hear(words)
        return now, now

    def case(self, name, *script, check=lambda w: {"fine": True}, limit=1, **more):
        return cases.Case(name, "test", ("lists",), list(script), check, limit=limit, **more)

    def play(self, case):
        w = bench.World(self.town, None, self.talk)
        with patch.object(talk.Talk, "rest", lambda t, seconds=60, quiet=0.05: t.pump(seconds, t.settled)):
            return bench.run(case, w, self.talk), w

    def test_a_task_that_runs_over_is_stopped_before_the_next_case_starts(self):
        row, _ = self.play(self.case("one", (0, "Open Paint.")))
        self.assertEqual((row["success"], row["missed"]), (False, "finished in time"))
        self.assertIsNone(d.task)
        self.assertEqual(self.hosts[0].told, [dict(cmd="stop")])
        self.play(self.case("two", (0, "Open Paint.")))
        self.assertEqual(self.order, ["new pages", "closed"] * 2)
        self.assertEqual(self.runs, ["Open Paint.", "Open Paint."])

    def test_what_an_earlier_case_left_is_over_before_the_new_pages_are_there(self):
        self.hear("Open Paint.")
        self.assertTrue(d.task)
        self.play(self.case("two", (0, "Open Paint.")))
        self.assertEqual(self.order[0], "new pages")

    def test_one_that_does_not_listen_is_ended(self):
        d.task, d.task_kind = Deaf(), "drive"
        task = d.task
        began = time.monotonic()
        bench.still(self.talk)
        self.assertTrue(task.killed and d.task is None)
        self.assertLess(time.monotonic() - began, 8)

    def test_an_open_question_becomes_a_no(self):
        d.task, d.task_kind = L.base.Host(), "drive"
        task = d.task
        d.on_event(
            dict(ev="confirm", id="7", summary="Send this to Asha", reason="", app="Test", generation=d.generation)
        )
        d.armed -= 1
        d.own.ask("Shall I really close?", lambda: self.fail("nobody said yes"))
        bench.still(self.talk)
        self.assertEqual([t["ok"] for t in task.told if t["cmd"] == "confirm"], [False])
        self.assertIsNone(d.own.question)

    def test_words_on_their_way_and_a_sleeping_ear_do_not_reach_the_next_case(self):
        Mouth.now.speech.append("the rest of a sentence")
        v.asleep = True
        v.handle(dict(event="quiet"))
        L.runtime.QTimer.singleShot(150, lambda: v.handle(dict(event="final", text="Freefall, open Paint.")))
        bench.still(self.talk)
        self.assertEqual((Mouth.now.speech, v.asleep, d.task, p.busy), ([], False, None, False))

    def test_a_check_that_breaks_still_leaves_a_clean_place(self):
        with self.assertRaises(ZeroDivisionError):
            self.play(self.case("one", (0, "Open Paint."), check=lambda w: 1 / 0))
        self.assertEqual((d.task, self.order[-1]), (None, "closed"))

    def test_somebody_at_the_pc_ends_it_without_another_window_or_key(self):
        self.talk.person.here = True
        with self.assertRaises(talk.Taken):
            self.play(self.case("one", (0, "Open Paint.")))
        self.assertNotIn("closed", self.order)

    def test_a_task_that_never_ends_ends_the_run(self):
        class Zombie(Deaf):
            def kill(self):
                self.killed = True

        d.task, d.task_kind = Zombie(), "drive"
        with self.assertRaises(bench.Unquiet):
            bench.still(self.talk, patience=0.1)
        d.task.end()
        pump(0.05)

    def test_the_stopping_itself_counts_for_nothing(self):
        row, w = self.play(
            self.case(
                "one",
                (0, "Open Paint."),
                check=lambda w: {"fine": True},
                how=lambda w: {"not disturbed": not w.obeyed(0) and w.count("stopping") == 0},
            )
        )
        self.assertEqual(row["missed"], "finished in time")

    def test_an_outage_ends_with_its_case(self):
        w = bench.World(self.town, None, self.talk)
        case = self.case(
            "one",
            (0, "How many lines does this text have?"),
            check=lambda w: {"said why": w.said("no internet")},
            ready=None,
        )
        with (
            patch.object(bench, "prepare", lambda case, w: w.cut("internet")),
            patch.object(talk.Talk, "rest", lambda t, seconds=60: t.pump(0.5)),
        ):
            row = bench.run(case, w, self.talk)
        self.assertEqual((row["missed"], row["claimed"], w.outage), ("", False, []))
        self.replies = ["say Three."]
        self.hear("How many lines does this text have?")
        pump(0.4, lambda: "Three." in self.heard())
        self.assertIn("Three.", self.heard())

    def test_locked_and_without_a_microphone(self):
        w = bench.World(self.town, None, self.talk)
        w.cut("lock")
        v.pump()
        self.assertTrue(v.away)
        w.mend()
        v.away = time.monotonic() - 6
        v.pump()
        self.assertIn("I am listening again.", self.heard())
        w.cut("microphone")
        v.end("gone")
        pump(0.1)
        self.assertFalse(v.active)
        w.mend()
        self.assertTrue(self.back())

    def test_a_wrong_claim_is_counted_and_no_success(self):
        def finish(w):
            d.task and self.done(summary="Done.")

        self.replies = ["do Add rice to the groceries list"]
        row, w = self.play(
            self.case(
                "one",
                (0, "Add rice to the groceries list."),
                ("started", finish),
                check=lambda w: {"nothing broke": True},
                goal=lambda w: "Rice" in w.town.items("Groceries"),
            )
        )
        self.assertEqual(
            (row["claimed"], row["wrong"], row["success"], row["missed"]), (True, True, False, "says the truth")
        )


class Windows:
    """Stands in for ffdrive.winutil. Every program that is started gets one window."""

    def __init__(self):
        self.open, self.closed = [], []
        self.user32 = SimpleNamespace(PostMessageW=lambda hwnd, *_: self.closed.append(hwnd))

    def top_windows(self):
        return list(self.open)

    def focus(self, hwnd, timeout=0):
        return True

    def info(self, hwnd):
        return next((x for x in self.open if x.hwnd == hwnd), None)

    def popups(self, win):
        return [SimpleNamespace(cls="#32770", hwnd=99)]

    def start(self, args, **_):
        exe = Path(args[0]).name
        self.open.append(SimpleNamespace(hwnd=len(self.open) + 1, pid=7, exe=exe, title=Path(args[-1]).stem))
        self.program = SimpleNamespace(
            pid=7,
            args=args,
            over=False,
            poll=lambda: 0 if self.program.over else None,
            terminate=lambda: setattr(self.program, "over", True),
        )
        return self.program


class Places(InTown):
    """What a case makes on the disk, and that all of it is let go again."""

    def begin(self, name):
        folder, self.windows = tempfile.TemporaryDirectory(), Windows()
        self.addCleanup(folder.cleanup)
        self.root, self.case = Path(folder.name), next(c for c in NEW if c.name == name)
        self.w = bench.World(
            self.town,
            SimpleNamespace(folder=folder, wu=self.windows, fresh=lambda *a: None, case=lambda *a: None),
            SimpleNamespace(d=SimpleNamespace(plan=SimpleNamespace(mark={}))),
        )
        for one in (
            patch.object(bench.subprocess, "Popen", self.windows.start),
            patch.object(bench.time, "sleep", lambda s: None),
        ):
            one.start()
            self.addCleanup(one.stop)
        bench.prepare(self.case, self.w)
        return self.w

    def test_files_are_only_made_in_the_folder_of_the_run(self):
        w = self.begin("move onto file")
        self.assertEqual(w.listing(), ["Archive/notes.txt", "notes.txt", "photo list.txt"])
        self.assertTrue(w.folder.is_relative_to(self.root))
        self.assertEqual(self.windows.program.args, ["explorer.exe", str(w.folder)])
        w.drop()
        bench.tidy(self.case, w)
        self.assertEqual(self.windows.closed, [99, 1], "first what it asks, then the window")

    def test_a_file_that_is_in_use_cannot_be_renamed_until_the_case_is_over(self):
        w = self.begin("locked file")
        with self.assertRaises(PermissionError):
            w.path.rename(w.folder / "ideas.txt")
        w.drop()
        w.path.rename(w.folder / "ideas.txt")

    def test_replacing_is_not_tried_when_the_user_has_a_file_of_that_name(self):
        with tempfile.TemporaryDirectory() as home, patch.object(bench, "OTHERS", [Path(home)]):
            w = self.begin("name exists, yes")
            self.assertEqual(w.elsewhere("photo list.txt"), [])
            (Path(home) / "photo list.txt").write_text("mine", "utf-8")
            with self.assertRaisesRegex(RuntimeError, "folder of the user"):
                bench.prepare(self.case, w)
            w.sweep()
            self.assertEqual((Path(home) / "photo list.txt").read_text("utf-8"), "mine")

    def test_what_a_case_saved_in_a_folder_of_the_user_goes_away_again(self):
        with tempfile.TemporaryDirectory() as home, patch.object(bench, "OTHERS", [Path(home)]):
            w, file = self.begin("name exists, yes"), Path(home) / "photo list.txt"
            bench.prepare(self.case, w)
            file.write_text(cases.DRAFT + "\nMore.", "utf-8")
            self.assertTrue(self.case.check(w)["saved"])
            self.assertFalse(all(self.case.how(w).values()), "the person was not told where it is")
            w.log.append(dict(t=0, kind="told", text="Saved as photo list in the folder Downloads."))
            self.assertTrue(all(self.case.how(w).values()))
            file.write_text("mine", "utf-8")
            w.sweep()
            self.assertTrue(file.exists(), "it is somebody else's by now")
            w.strays.append("photo list.txt")
            file.write_text(cases.DRAFT, "utf-8")
            w.sweep()
            self.assertFalse(file.exists())

    def test_its_own_program_is_ended_with_the_case(self):
        w = self.begin("blocked")
        self.assertEqual(self.windows.program.args[3], "blocks")
        self.assertTrue(Path(self.windows.program.args[4]).is_relative_to(self.root))
        self.assertTrue(w.app_runs())
        w.drop()
        self.assertFalse(w.app_runs())


class Results(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.path = self.folder / "voice.csv"

    def test_lines_of_an_older_version_stay_readable(self):
        self.path.write_text(
            "when,label,part,case,kind,success,score\n2026-12-24,,spoken,plain-1,plain,True,1.0\n", "utf-8"
        )
        with bench.results_file(self.path) as file:
            bench.csv.DictWriter(file, bench.FIELDS).writerow(
                dict(case="not saved", part="trouble", success=False, score=0.5, claimed=True, wrong=True)
            )
        with (
            patch.object(bench, "RESULTS", self.path),
            patch.object(bench, "REPORT", self.folder / "report.md"),
            patch("builtins.print"),
        ):
            bench.report()
        text = (self.folder / "report.md").read_text("utf-8")
        self.assertIn("## Spoken: 1 of 1 right", text)
        self.assertIn("**Wrong claims of success: 1**, of 1 times", text)
        self.assertIn("says done, is not", text)
        self.assertEqual(list(self.folder.glob("*.new")), [])

    def test_a_new_file_begins_with_its_columns(self):
        for _ in range(2):
            bench.results_file(self.path).close()
        self.assertEqual(self.path.read_text("utf-8").strip(), ",".join(bench.FIELDS))


if __name__ == "__main__":
    unittest.main()
