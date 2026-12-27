"""The account of the Freefall plan: connecting a PC, credits, payments, promo codes, the daily limit. With a stand-in for the office: nothing is sent to a real one, no page is
opened, and no key is kept in Windows.

  python -B tests/benchmark/test_account.py
"""

import copy
import hashlib
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests/benchmark")]
import test_setup as T  # noqa: E402
from ffdesk import account, plans, settings  # noqa: E402
from ffdrive import cloud, office  # noqa: E402

d, v, pump = T.d, T.v, T.pump
a = d.account
OVERVIEW = dict(
    name="Asha",
    email="as…@example.test",
    unlimited=False,
    left=1240,
    grants=[dict(source="plan", credits=1700, left=1240, expiresAt="2027-01-27T10:00:00.000Z")],
    plan=dict(
        slug="starter", name="Starter", credits=1700, status="active", until="2027-01-25T10:00:00.000Z", ends=False
    ),
    usage={},
    plans=[
        dict(slug="starter", name="Starter", pricePaise=29900, credits=1700),
        dict(slug="plus", name="Plus", pricePaise=59900, credits=4000),
    ],
    packs=[
        dict(slug="small", name="600 extra credits", pricePaise=9900, credits=600),
        dict(slug="large", name="1,700 extra credits", pricePaise=24900, credits=1700),
    ],
)


class Office(BaseHTTPRequestHandler):
    """The routes of /api/freefall. `case` has what it answers with."""

    case = None

    def log_message(self, *_):
        pass

    def reply(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do(self):
        case, what = self.case, self.path.rpartition("/")[2]
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        key = (self.headers.get("Authorization") or "").removeprefix("Bearer ")
        case.asked.append((self.command, what, body))
        if case.down:
            return self.reply(502, {})
        if what == "link":
            case.marks.append(body["keyHash"])
            return self.reply(200, dict(code="ABCD2345", url="https://accounts.example.test/freefall?code=ABCD2345"))
        if key not in case.good and hashlib.sha256(key.encode()).hexdigest() not in case.agreed:
            return self.reply(401, dict(error="This PC is not connected to an account.", code="not_connected"))
        if what == "account":
            return self.reply(200, case.told if self.command == "GET" else dict(ok=True))
        if what == "redeem":
            if body["code"] == "DIWALI50":
                case.told["left"] += 500
                return self.reply(200, dict(credits=500, left=case.told["left"]))
            return self.reply(400, dict(error="This code is not valid.", code="promo_invalid"))
        if what == "cancel":
            case.told["plan"]["ends"] = True
            return self.reply(200, dict(until="2027-01-25T10:00:00.000Z"))
        return self.reply(200, dict(url=f"https://rzp.io/i/{body.get('plan') or body.get('pack')}"))

    do_GET = do_POST = do_DELETE = do


class Case(T.Case):
    def setUp(self):
        super().setUp()
        self.asked, self.marks, self.agreed, self.good, self.down, self.told = (
            [],
            [],
            set(),
            {"ffk_known"},
            False,
            copy.deepcopy(OVERVIEW),
        )
        Office.case = self
        server = ThreadingHTTPServer(("127.0.0.1", 0), Office)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.vault, self.pages, base = {}, [], f"http://127.0.0.1:{server.server_port}"

        def vault(provider, address, operation="read", key=None):
            if operation == "save":
                self.vault[provider] = key
            elif operation == "remove":
                self.vault.pop(provider, None)
            return self.vault.get(provider) or ("fixture" if provider in self.keys else None)

        kept = dict(d.s)
        self.addCleanup(lambda: (d.s.clear(), d.s.update(kept), a.give_up(), a.stop(), a.soon.stop()))
        d.s.update(
            account=None,
            credits_told=0,
            plan="key",
            cloud_provider="gemini",
            gemini_direct_tasks=True,
            ear_server="",
            cloud_usage={},
            day_limit=0,
        )
        for one in (
            patch.dict(os.environ, FREEFALL_OFFICE=base, FREEFALL_GATE=base, FREEFALL_PAID_PLAN="1"),
            patch.object(office, "credential", vault),
            patch.object(plans, "credential", vault),
            patch.object(account.QDesktopServices, "openUrl", lambda url: self.pages.append(url.toString())),
            patch.object(d, "save", lambda: None),
        ):
            one.start()
            self.addCleanup(one.stop)

    def on_plan(self):
        self.vault["freefall"] = "ffk_known"
        d.s.update(account=copy.deepcopy(self.told), plan="paid", cloud_provider="freefall", freefall_direct_tasks=True)

    def wait(self, until, what=""):
        pump(4, until)
        self.assertTrue(until(), what or str(self.spoken[-3:]))

    def heard(self, text):
        d.own.question = None
        self.assertTrue(a.hear(text), text)

    def answer(self, yes):
        self.wait(lambda: d.own.question)
        d.answer_with(yes)

    @property
    def words(self):
        """What Freefall has said. That this test has no microphone is not about the account."""
        return [one for one in self.spoken if "hear you right now" not in one]

    @property
    def last(self):
        return self.words[-1] if self.words else ""


class Connecting(Case):
    def test_by_voice_and_with_a_yes_in_the_browser(self):
        self.heard("Connect my account.")
        self.wait(lambda: self.pages)
        self.assertEqual(self.pages, ["https://accounts.example.test/freefall?code=ABCD2345"])
        self.assertIn("ABCD-2345", self.last)
        a.look()
        self.wait(lambda: ("GET", "account", {}) in self.asked)
        pump(0.2)
        self.assertNotIn("freefall", self.vault, "nobody has agreed yet")
        self.agreed.add(self.marks[0])
        a.look()
        self.wait(lambda: "freefall" in self.vault)
        self.assertRegex(self.vault["freefall"], r"^ffk_[\w-]{43}$")
        self.assertIn("instead of your own key", d.own.question[0])
        self.assertEqual(d.s["plan"], "key", "their own key goes on to be used until they say yes")
        self.answer(True)
        self.assertEqual(
            (d.s["plan"], d.s["cloud_provider"], d.s["ear_server"], a.paid), ("paid", "freefall", "freefall", True)
        )
        self.assertFalse(a.asking.isActive())

    def test_without_a_key_of_ones_own(self):
        self.keys.clear()
        d.s["ear_server"] = "https://ear.example.com"
        self.heard("connect this PC to my account")
        self.wait(lambda: self.marks)
        self.wait(lambda: a.key)
        self.agreed.add(self.marks[0])
        a.look()
        self.wait(lambda: d.own.question)
        self.assertFalse(a.paid, "nothing goes anywhere before they have agreed")
        self.assertIn("1,240 credits", d.own.question[0])
        self.assertIn("Sarvam AI in India", d.own.question[0])
        self.answer(True)
        self.assertTrue(a.paid)
        self.heard("disconnect this PC")
        self.answer(True)
        self.wait(lambda: not a.connected)
        self.assertIn(("DELETE", "account", {}), self.asked)
        plans.use(d, "key", "gemini")
        self.assertEqual(d.s["ear_server"], "https://ear.example.com")

    def test_during_the_welcome_it_only_connects(self):
        self.keys.clear()
        with patch.object(d, "busy_window", return_value=True):
            a.connect_pc()
            self.wait(lambda: a.key)
            self.agreed.add(self.marks[0])
            a.look()
            self.wait(lambda: a.connected)
            self.wait(lambda: "Say “next”" in self.last)
        self.assertIsNone(d.own.question)
        self.assertEqual((d.s["plan"], plans.why_not(d.s, "paid", "")), ("key", ""))

    def test_the_code_gets_too_old(self):
        a.connect_pc()
        self.wait(lambda: a.key)
        a.until = 0
        a.look()
        self.assertEqual((a.key, a.code), ("", ""))
        self.assertIn("too old", self.last)

    def test_disconnected_from_elsewhere(self):
        self.on_plan()
        self.good.clear()
        a.refresh()
        self.wait(lambda: d.s["account"] is None)
        self.assertIn("not connected", self.last)

    def test_the_office_does_not_answer(self):
        self.on_plan()
        self.down = True
        self.heard("redeem code DIWALI50")
        self.wait(lambda: "can't reach" in self.last)
        a.refresh()
        pump(0.2)
        self.assertEqual(d.s["account"]["left"], 1240, "what was known stays")


class Credits(Case):
    def test_how_much_is_left(self):
        self.on_plan()
        self.told["left"] = 1200
        self.heard("How many credits do I have left?")
        self.wait(lambda: "1,200 credits left" in self.last)
        self.assertIn("The Starter plan brings new ones on 25 January", self.last)

    def test_with_ones_own_keys_there_is_no_limit(self):
        with patch.dict(d.s, cloud_provider="fireworks", cloud_models=dict(fireworks=cloud.RECOMMENDED["fireworks"])):
            d.record_cloud_usage(dict(input=1_000_000, cached=900_000, output=10_000, requests=30))
            d.record_cloud_usage(dict(speech=600))
        self.heard("how much have I used")
        self.assertEqual(
            self.last,
            "You use keys of your own, so there is no limit. This month: 10 minutes of speech and 30 questions to the AI, about 7 rupees.",
        )

    def test_a_promo_code_is_said_spelled_or_asked_for(self):
        self.on_plan()
        self.heard("Redeem code Diwali fifty.")
        self.wait(lambda: "gave you 500 credits" in self.last)
        self.assertIn("1,740", self.last)
        self.heard("I have a promo code")
        self.assertTrue(a.on)
        self.heard("D I W A L I five zero")
        self.wait(lambda: len([one for one in self.asked if one[1] == "redeem"]) == 2)
        self.assertEqual([one for one in self.asked if one[1] == "redeem"][-1][2], {"code": "DIWALI50"})
        self.heard("I have a promo code")
        self.heard("no, never mind")
        self.assertFalse(a.on)

    def test_a_wrong_code(self):
        self.on_plan()
        self.heard("redeem my promo code XMAS")
        self.wait(lambda: self.last.startswith("XMAS: This code is not valid."))

    def test_what_is_meant_for_something_else(self):
        self.on_plan()
        for text in (
            "apply the coupon SAVE50",
            "enter the code 482913",
            "redeem code SAVE20 at the checkout",
            "switch to Notepad",
            "get the train plan",
            "cancel my Netflix subscription",
            "sign in to my account",
            "what's my balance",
            "recharge my mobile",
            "buy milk",
        ):
            self.assertFalse(a.hear(text), text)
        with patch.dict(os.environ, FREEFALL_OFFICE="", FREEFALL_GATE=""):
            for text in ("buy credits", "redeem code DIWALI50", "connect my account"):
                self.assertFalse(a.hear(text), "without the plan this is for a website")

    def test_few_credits_are_told_once(self):
        self.on_plan()
        for left, words in ((900, ""), (200, "only 200 credits left"), (150, ""), (0, "used up"), (-20, "")):
            self.told["left"], told = left, len(self.words)
            a.refresh()
            self.wait(lambda: d.s["account"]["left"] == left)
            self.assertIn(words, self.last if len(self.words) > told else "")
            self.assertEqual(len(self.words) - told, bool(words), left)
        self.again.clear()
        self.told["left"] = 580
        a.refresh()
        self.wait(lambda: self.again, "the ear begins anew when there are credits again")

    def test_enough_for_today(self):
        with patch.dict(d.s, ear_server="sarvam", ear_far=True, rest_after=0, day_limit=100, cloud_usage={}):
            d.record_cloud_usage(dict(speech=600))
            self.assertFalse(a.over_the_day())
            d.record_cloud_usage(dict(speech=700))
            self.assertTrue(a.over_the_day())
            d.plan.clear()
            v.resting, v.wanted_at, v.strangers = False, time.monotonic() - 60, 0
            v.calm()
            self.assertTrue(v.resting)
            self.assertIn("for one day", self.last)
            d.s["cloud_usage"]["daily"]["date"] = "2026-01-01"
            v.calm()
            self.assertFalse(v.resting, "a new day")


class Paying(Case):
    def test_a_plan_a_pack_and_the_thanks(self):
        self.on_plan()
        self.heard("Upgrade to the Plus plan.")
        self.wait(lambda: self.pages == ["https://rzp.io/i/plus"])
        self.assertIn("Plus, 599 rupees each month", self.last)
        self.heard("buy 600 credits")
        self.wait(lambda: len(self.pages) == 2)
        self.assertEqual(self.asked[-1][1:], ("topup", {"pack": "small"}))
        a.look()
        pump(0.3)
        self.assertIsNotNone(a.before)
        self.told["left"] += 600
        a.look()
        self.wait(lambda: "the payment is there" in self.last)
        self.assertFalse(a.asking.isActive())

    def test_what_there_is_to_buy(self):
        self.on_plan()
        with patch.object(d, "open_settings") as opened:
            self.heard("buy credits")
        opened.assert_called_once_with("Plan")
        self.assertIn("600 extra credits, 600 credits for 99 rupees", self.last)

    def test_a_plan_ends_only_after_a_yes(self):
        self.on_plan()
        self.heard("cancel my plan")
        self.answer(False)
        self.assertNotIn("cancel", [one[1] for one in self.asked])
        self.heard("cancel my Freefall subscription")
        self.answer(True)
        self.wait(lambda: "is cancelled" in self.last)
        a.refresh()
        self.wait(lambda: d.s["account"]["plan"]["ends"])
        self.heard("cancel my plan")
        self.assertIn("already", self.last)

    def test_only_safe_pages_are_opened(self):
        for url in ("http://rzp.io/x", "file:///c:/x.exe", "javascript:x", ""):
            with self.assertRaises(office.Refused):
                office.page(dict(url=url))
        self.assertEqual(office.page(dict(url="http://localhost:3001/freefall")), "http://localhost:3001/freefall")


class Page(Case):
    def page(self):
        sheet = d.sheet = settings.Settings(d, settings.Settings.names.index("Plan"))
        self.addCleanup(lambda: (setattr(d, "sheet", None), sheet.reject()))
        sheet.show()
        pump(0.05)
        return sheet

    def test_everything_can_be_done_by_voice(self):
        self.on_plan()
        sheet = self.page()
        self.assertIn("1,240 credits left", " ".join(sheet.texts()).lower())
        self.assertTrue(sheet.answer("Plus"))
        self.wait(lambda: self.pages)
        sheet.promo.setText("diwali50")
        self.assertTrue(sheet.answer("redeem"))
        self.wait(lambda: "gave you 500" in self.last)
        self.wait(lambda: "1,740 credits left" in " ".join(sheet.texts()).lower(), "the page shows the new number")
        self.assertTrue(sheet.answer("250 credits"))
        self.assertEqual(d.s["day_limit"], 250)

    def test_with_ones_own_keys(self):
        text = " ".join(self.page().texts())
        self.assertIn("There is no limit", text)
        self.assertIn("Connect my account", [name for name, *_ in d.sheet.choices()])

    def test_before_the_plan_is_open(self):
        with patch.dict(os.environ, FREEFALL_OFFICE="", FREEFALL_GATE="http://example.com"):
            self.assertIn("Not open yet", " ".join(self.page().texts()))

    def test_where_the_addresses_come_from(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ):
            for name in ("FREEFALL_OFFICE", "FREEFALL_GATE"):
                os.environ.pop(name)
            one, two = Path(folder) / "one", Path(folder) / "two"
            with patch.object(office, "FILES", (one, two)):
                self.assertEqual((office.office(), office.there()), ("", False))
                one.write_text(
                    "# FREEFALL_OFFICE=https://no.example\nFREEFALL_OFFICE=\nFREEFALL_GATE = 'http://localhost:8091/'\n",
                    "utf-8",
                )
                two.write_text("OTHER: x\nFREEFALL_OFFICE: https://drive.example.com/   # the office\n", "utf-8")
                self.assertEqual(
                    (office.office(), office.gate(), office.there()),
                    ("https://drive.example.com", "http://127.0.0.1:8091", True),
                )
                for bad in (
                    "http://example.com",
                    "ftp://x.example",
                    "https://user:x@example.com",
                    "https://x.example?a=b",
                    "nonsense",
                ):
                    one.write_text(f"FREEFALL_GATE={bad}", "utf-8")
                    self.assertEqual(office.gate(), "", bad)

    def test_its_model_need_not_be_tested(self):
        self.on_plan()
        self.assertEqual((plans.sight(d.s, "freefall"), plans.sight(d.s, "gemini")), ("pixels", ""))

    def test_the_way_to_the_ai(self):
        self.on_plan()
        client = cloud.Client(
            "freefall", transport=lambda *_: (_ for _ in ()).throw(cloud.refusal(402)), vault=lambda *_: "ffk_known"
        )
        with self.assertRaises(cloud.CloudError) as caught:
            client.generate(plans.model(d.s, "freefall"), "x", "y")
        self.assertIn("buy credits", str(caught.exception))
        with patch.dict(os.environ, FREEFALL_GATE=""):
            self.assertRaises(cloud.CloudError, cloud.Client, "freefall")
            self.assertFalse(plans.ready(d.s, "freefall"))


if __name__ == "__main__":
    unittest.main()
