"""Freefall set up, changed and closed by voice alone: the first start, the settings, every window of its own, the sign-in check.

The window class is real, and so are the windows it opens. Microphone, speech worker, task process, model, saved keys and
the registry are stand-ins.

  python -B tests/benchmark/test_setup.py
"""

import re
import time
import unittest
from unittest.mock import patch

import test_listening as L
from ffdesk import caption, common, continuous, plans, settings, signin, welcome
from ffdrive import cloud, winutil
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractSlider,
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QLineEdit,
    QListWidget,
    QPlainTextEdit,
)

d, p, v, pump = L.d, L.p, L.v, L.pump
BARE = re.compile(r"\b(yes|no)\b", re.I)


class Registry:
    """As much of winreg as is used here. Nothing reaches the real one."""

    HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE, REG_SZ = "user", "machine", 1

    def __init__(self):
        self.values, self.broken = {}, False

    def CreateKey(self, hive, path):
        if self.broken:
            raise PermissionError("[WinError 5]")
        return self.Key(hive, path)

    def OpenKey(self, hive, path, *_):
        if not any(at[:2] == (hive, path) for at in self.values):
            raise FileNotFoundError(path)
        return self.Key(hive, path)

    class Key(tuple):
        def __new__(cls, *at):
            return super().__new__(cls, at)

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

    def SetValueEx(self, key, name, _, kind, value):
        self.values[(*key, name)] = value

    def DeleteValue(self, key, name):
        if (*key, name) not in self.values:
            raise FileNotFoundError(name)
        del self.values[(*key, name)]

    def QueryValueEx(self, key, name):
        if (*key, name) not in self.values:
            raise FileNotFoundError(name)
        return self.values[(*key, name)], 1

    @property
    def starts(self):
        return [value for (_, path, _), value in self.values.items() if path.endswith("Run")]


class Case(L.Case):
    def setUp(self):
        super().setUp()
        self.kept, self.registry, self.keys = dict(d.s), Registry(), {"gemini", "foundry"}
        self.extra_patches = [
            patch.object(settings, "winreg", self.registry),
            patch.object(signin, "winreg", self.registry),
            patch.object(signin, "prompted", return_value=False),
            patch.object(caption, "protect", lambda w: None),
            patch.object(d, "in_front", lambda w: w.isVisible()),
            patch.object(d, "focus_back", lambda: None),
            *[
                patch.object(where, "credential", side_effect=lambda code, *a: "fixture" if code in self.keys else None)
                for where in (cloud, plans)
            ],
            patch.object(common, "SETTLE", 0),
            patch.object(v.voice, "tune", lambda: None, create=True),
            patch.object(continuous.Continuous, "again", side_effect=lambda: self.again.append(d.s.get("pause"))),
        ]
        self.again, self.sheets = [], []
        for one in self.extra_patches:
            one.start()
        d.setup.reset()
        d.s["quiet"] = False

    def tearDown(self):
        for sheet in self.sheets:
            sheet.close()
        d.setup.reset()
        d.s.clear()
        d.s.update(self.kept)
        d.setup.wear()
        for one in self.extra_patches:
            one.stop()
        super().tearDown()

    def open(self, sheet):
        self.sheets.append(sheet)
        sheet.open()
        pump(0.05)
        self.assertIs(QApplication.activeModalWidget(), sheet)
        return sheet

    def hear(self, text):
        """One phrase. What is said in answer."""
        before = len(self.spoken)
        super().hear(text)
        pump(0.05)
        return " ".join(self.spoken[before:])


class FirstStart(Case):
    """The welcome, by voice alone: it listens on this PC, and nothing is allowed before the last yes."""

    def test_from_nothing_to_the_first_command(self):
        v.toggle()
        d.s.update(onboarded=False, gemini_live_start=False, foundry_direct_tasks=False, plan="key")
        seen = []

        def shown(sheet):
            self.open(sheet)
            for words in ("Get started.", "Next."):
                seen.append((sheet.i, v.active, v.first, d.allowed()))
                self.hear(words)
            seen.append((sheet.i, v.active, v.first, d.allowed()))
            self.assertEqual((self.asked, self.runs), ([], []))
            self.hear("Yes, I allow it.")
            return sheet.result()

        with patch.object(welcome.Welcome, "exec", shown):
            self.assertTrue(d.setup.first())
        self.assertEqual(seen, [(0, True, True, False), (1, True, True, False), (2, True, True, False)])
        self.assertEqual((d.allowed(), d.s["onboarded"], v.active, v.first), (True, True, True, False))

    def test_without_a_key_it_does_not_go_on(self):
        self.keys = set()
        d.s.update(plan="key", cloud_provider="openai")
        d.setup.on = True  # as in the first start: it listens on this PC
        sheet = self.open(welcome.Welcome(d))
        self.hear("Next.")
        self.hear("Next.")
        self.assertEqual((sheet.i, sheet.next.isEnabled()), (1, False))
        self.hear("Back.")
        self.assertEqual(sheet.i, 0)


class Settings(Case):
    def test_speak_slower_as_the_ear_writes_it(self):
        for text in ("Speaks lower.", "Speak slower.", "Talk a bit slower."):
            d.s["voice_rate"] = 1
            self.assertIn("slower", self.hear(text), text)
            d.setup.reset()

    def test_the_voice(self):
        said = self.hear("Speak slower.")
        self.assertEqual(d.s["voice_rate"], -1)
        self.assertEqual(v.voice.rate, -1)
        self.assertFalse(BARE.search(said))
        self.hear("Keep it.")
        d.setup.late()
        self.assertEqual(d.s["voice_rate"], -1)
        self.hear("Speak louder.")
        self.assertEqual(d.s.get("voice_volume", 100), 100)

    def test_without_an_answer_it_goes_back(self):
        self.hear("Speak faster.")
        self.hear("Speak faster.")
        self.assertEqual(d.s["voice_rate"], 5)
        d.setup.until = 0
        d.setup.late()
        self.assertEqual((d.s["voice_rate"], v.voice.rate), (1, 1))
        self.assertIn("back", self.spoken[-1])

    def test_of_two_changes_in_a_row_both_go_back(self):
        self.hear("Speak slower.")
        self.hear("Wait longer.")
        d.setup.until = 0
        d.setup.late()
        self.assertEqual((d.s["voice_rate"], d.s["pause"]), (1, 0))
        self.assertIn("back", self.spoken[-1])

    def test_no_puts_it_back_at_once(self):
        self.hear("Speak faster.")
        self.hear("No.")
        self.assertEqual(d.s["voice_rate"], 1)

    def test_a_question_of_a_task_gets_the_yes(self):
        self.hear("Speak faster.")
        p.asked = "Shall I use the blue one?"
        self.replies = ["say Okay."]
        self.hear("Yes.")
        self.assertEqual(len(self.asked), 1)

    def test_how_long_a_pause_may_be(self):
        self.hear("Wait longer.")
        self.assertEqual(d.s["pause"], 1.0)
        self.hear("Wait longer.")
        self.assertEqual((d.s["pause"], self.again), (1.5, [1.0, 1.5]))
        self.hear("Keep it.")
        self.hear("Wait less.")
        self.hear("Wait less.")
        self.assertEqual(d.s["pause"], 0, "as it was at first")
        self.assertIn("already", self.hear("Wait less."))

    def test_a_worker_that_is_still_loading_gets_its_time(self):
        self.hear("Wait longer.")
        v.up = False
        d.setup.until = time.monotonic() - 1
        d.setup.late()
        self.assertEqual(d.s["pause"], 1.0)
        d.setup.until = time.monotonic() - 60
        d.setup.late()
        self.assertEqual(d.s["pause"], 0)

    def test_without_a_voice_it_only_shows(self):
        self.hear("Speak less.")
        self.hear("Keep it.")
        self.assertFalse(d.s["voice_replies"])
        self.hear("Speak more.")
        self.assertTrue(d.s["voice_replies"])

    def test_captions(self):
        panel = d.handsfree.panel
        size = panel.larger
        self.hear("Larger captions.")
        self.assertGreater(panel.larger, size)
        self.hear("Captions at the bottom.")
        self.assertEqual((d.s["caption_place"], panel.place), ("bottom", "bottom"))

    def test_start_with_windows(self):
        self.hear("Start with Windows.")
        self.assertEqual(self.registry.starts, [])
        self.hear("Yes.")
        self.assertEqual(len(self.registry.starts), 1)
        self.hear("Don't start with Windows.")
        self.hear("Yes.")
        self.assertEqual(self.registry.starts, [])

    def test_a_registry_that_refuses_is_told_in_plain_words(self):
        self.registry.broken = True
        self.hear("Start with Windows.")
        self.hear("Yes.")
        pump(0.7)
        self.assertNotIn("WinError", " ".join(self.spoken))
        self.assertIn("did not let me", " ".join(self.spoken))
        self.assertFalse(d.s.get("startup"))

    def test_words_for_apps_are_left_alone(self):
        self.hear("Open Paint.")
        self.assertEqual(self.runs, ["Open Paint."])

    def test_heard_but_not_allowed_to_act(self):
        d.s["foundry_direct_tasks"] = False
        self.assertIn("set up hands-free", self.hear("Tidy up my desktop please."))
        self.assertEqual(self.runs, [])


class Windows(Case):
    """Everything that Freefall itself opens."""

    def settings(self, page=0):
        sheet = d.sheet = settings.Settings(d, page)
        self.sheets.append(sheet)
        sheet.show()
        pump(0.05)
        self.spoken.clear()
        return sheet

    def test_open_settings_find_a_page_and_close(self):
        with patch.object(d, "open_settings") as opened:
            self.hear("Open settings.")
            self.assertFalse(opened.called, "those of Windows")
            self.assertEqual(self.runs, ["Open settings."])
            self.done()
            self.hear("Freefall settings.")
            self.assertTrue(opened.called)
        sheet = self.settings()
        self.hear("Safety.")
        self.assertEqual(sheet.names[sheet.now], "Safety")
        said = self.hear("Read it.")
        self.assertIn("Let Freefall draw on my screen: on", said)
        self.hear("Close.")
        self.assertFalse(sheet.isVisible())

    def test_every_way_to_say_close(self):
        for text in ("Close.", "Close it.", "Close settings.", "Go away.", "Exit."):
            sheet = self.settings()
            self.hear(text)
            self.assertFalse(sheet.isVisible(), text)
            p.halt()

    def test_close_right_after_it_closed_hits_no_other_window(self):
        for first in ("Go away.", "Close."):
            sheet = self.settings()
            self.hear(first)
            self.assertFalse(sheet.isVisible())
            p.steps.clear()
            self.assertIn("closed already", self.hear("Close."))
            self.assertEqual(p.steps, [])
            with patch.object(p, "hear") as plan:
                v.handle(dict(event="final", text="Close."))  # said once more it is meant
            self.assertTrue(plan.called)
            p.halt()

    def test_other_words_after_it_closed_go_on(self):
        for text in ("Go back.", "Leave it.", "Done."):
            self.settings()
            self.hear("Close.")
            with patch.object(p, "hear") as plan:
                v.handle(dict(event="final", text=text))
            self.assertTrue(plan.called, text)
            p.halt()

    def test_a_switch(self):
        self.settings(settings.Settings.names.index("Safety"))
        self.hear("Turn off let Freefall draw on my screen.")
        self.assertFalse(d.s["drawing"])
        self.assertIn("on", self.hear("Turn on let Freefall draw on my screen."))
        self.assertTrue(d.s["drawing"])

    def test_something_else_is_an_ordinary_request(self):
        self.settings()
        self.hear("Open Paint.")
        self.assertEqual(self.runs, ["Open Paint."])

    def test_the_run_entry_is_what_the_page_shows(self):
        d.s["startup"] = True
        sheet = self.settings()
        switch = next(b for b in sheet.findChildren(QAbstractButton) if "login" in b.text() or "sign in" in b.text())
        self.assertFalse(switch.isChecked())

    def test_a_yes_from_before_does_not_count(self):
        sheet = self.open(welcome.Welcome(d))
        sheet.plan, sheet.code = "key", "foundry"
        sheet.page(2)
        with patch.object(common, "SETTLE", 5):
            self.assertIn("again", self.hear("Yes."))
            self.assertTrue(sheet.isVisible())
        self.hear("Okay, I allow it.")
        self.assertEqual(sheet.result(), 1)

    def test_a_secret_is_never_read_out(self):
        d.s.update(plan="key", cloud_provider="gemini")
        sheet = self.settings(1)
        for field in sheet.findChildren(QLineEdit):
            if field.echoMode() == QLineEdit.Password:
                field.setText("marker-4711")
        self.assertNotIn("4711", self.hear("Read it."))

    def test_no_control_without_a_name(self):
        """Voice Access and Narrator call them by it."""
        d.s.update(plan="key", cloud_provider="gemini")
        sheets = [
            (settings.Settings(d), len(settings.Settings.names), lambda s, n: s.nav.button(n).setChecked(True)),
            (welcome.Welcome(d), 2, lambda s, n: s.page(n)),
        ]
        for sheet, count, go in sheets:
            self.sheets.append(sheet)
            for n in range(count):
                go(sheet, n)
                kinds = (
                    QAbstractButton,
                    QAbstractSlider,
                    QAbstractSpinBox,
                    QComboBox,
                    QLineEdit,
                    QListWidget,
                    QPlainTextEdit,
                )
                for w in (w for kind in kinds for w in sheet.findChildren(kind)):
                    if (
                        w.isHidden()
                        or isinstance(w.parentWidget(), (QComboBox, QAbstractSpinBox))
                        or type(w).__name__ == "QScrollBar"
                    ):
                        continue
                    name = w.accessibleName() or (w.text() if isinstance(w, QAbstractButton) else "")
                    self.assertRegex(name, "[A-Za-z]", (type(sheet).__name__, n, type(w).__name__))


class Help(Case):
    def test_examples_that_fit_the_app_in_front(self):
        page = winutil.Window(42, "Test", "fixture", 218, "msedge.exe", (0, 0, 900, 600))
        with patch.object(winutil, "info", return_value=page):
            browser = self.hear("What can I say?")
        note = self.hear("What can I say?")
        self.assertNotEqual(browser, note)
        self.assertIn("tab", browser)
        self.assertLessEqual(browser.count("“"), 7)
        self.assertGreater(len(self.shown[-1]), 12, "the whole list is on the screen")
        self.assertEqual(self.asked, [])

    def test_in_a_window_it_tells_about_the_window(self):
        self.open(welcome.Welcome(d))
        self.assertIn("next", self.hear("What can I say?"))


class SignIn(Case):
    ATS = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Accessibility"

    def test_it_reads_and_changes_nothing(self):
        self.registry.values["machine", self.ATS, "Configuration"] = "magnifierpane,voiceaccess"
        before = dict(self.registry.values)
        with patch.object(signin, "cameras", return_value=0):
            found = dict(signin.check())
        self.assertEqual(
            (found["Voice Access before sign-in"], found["face"], found["Freefall after sign-in"]), ("on", "off", "off")
        )
        self.assertEqual(self.registry.values, before)

    def test_what_nobody_can_read_is_not_guessed(self):
        with (
            patch.object(signin, "cameras", return_value=1),
            patch.object(self.registry, "OpenKey", side_effect=PermissionError),
        ):
            self.assertEqual({state for _, state in signin.check()}, {"can't tell"})

    def test_a_start_that_windows_switched_off_is_off(self):
        settings.startup(True)
        self.assertEqual(dict(signin.check())["Freefall after sign-in"], "on")
        self.registry.values[
            "user", r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run", "FreefallDesk"
        ] = b"\3" + bytes(11)
        self.assertEqual(dict(signin.check())["Freefall after sign-in"], "off")

    def test_the_page_is_opened_after_a_yes(self):
        with (
            patch.object(
                signin,
                "check",
                return_value=[
                    ("Voice Access before sign-in", "off"),
                    ("face", "off"),
                    ("PIN", "can't tell"),
                    ("Freefall after sign-in", "on"),
                ],
            ),
            patch.object(signin.os, "startfile", create=True) as opened,
        ):
            said = self.hear("Check my sign-in.")
            self.assertIn("can't tell", said)
            self.assertFalse(opened.called)
            self.hear("Yes.")
            self.assertEqual(opened.call_args[0], ("ms-settings:easeofaccess-speechrecognition",))

    def test_a_question_of_windows_is_named(self):
        v.up = False
        with patch.object(winutil, "input_desktop", return_value="Winlogon"):
            v.pump()
            v.away -= 3
            with patch.object(signin, "prompted", return_value=True):
                v.pump()
                v.pump()
            self.assertEqual(sum("administrator permission" in text for text in self.spoken), 1)
        v.pump()


if __name__ == "__main__":
    unittest.main()
