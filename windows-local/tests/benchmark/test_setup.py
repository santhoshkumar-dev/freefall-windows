"""Freefall set up, changed and closed by voice alone: the first start, the settings, every window of its own, the sign-in check.

The window class is real, and so are the windows it opens. Microphone, speech worker, task process, model, saved keys and
the registry are stand-ins.

  python -B tests/benchmark/test_setup.py
"""
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import test_listening as L
from ffdesk import caption, common, continuous, pages, runtime, setup, signin
from ffdrive import cloud, winutil
from PySide6.QtWidgets import QAbstractButton, QAbstractSlider, QAbstractSpinBox, QApplication, QComboBox, QLineEdit, QListWidget, QPlainTextEdit

d, p, v, pump = L.d, L.p, L.v, L.pump
BARE = re.compile(r"\b(yes|no)\b", re.I)


class Registry:
    """As much of winreg as is used here. Nothing reaches the real one."""
    HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE, REG_SZ = "user", "machine", 1

    def __init__(self): self.values, self.broken = {}, False

    def CreateKey(self, hive, path):
        if self.broken:
            raise PermissionError("[WinError 5]")
        return self.Key(hive, path)

    def OpenKey(self, hive, path, *_):
        if not any(at[:2] == (hive, path) for at in self.values):
            raise FileNotFoundError(path)
        return self.Key(hive, path)

    class Key(tuple):
        def __new__(cls, *at): return super().__new__(cls, at)
        def __enter__(self): return self
        def __exit__(self, *_): pass

    def SetValueEx(self, key, name, _, kind, value): self.values[(*key, name)] = value

    def DeleteValue(self, key, name):
        if (*key, name) not in self.values:
            raise FileNotFoundError(name)
        del self.values[(*key, name)]

    def QueryValueEx(self, key, name):
        if (*key, name) not in self.values:
            raise FileNotFoundError(name)
        return self.values[(*key, name)], 1

    @property
    def starts(self): return [value for (_, path, _), value in self.values.items() if path.endswith("Run")]


class Case(L.Case):
    def setUp(self):
        super().setUp()
        self.kept, self.registry, self.keys = dict(d.s), Registry(), {"gemini", "foundry"}
        self.extra_patches = [patch.object(pages, "winreg", self.registry), patch.object(signin, "winreg", self.registry), patch.object(signin, "prompted", return_value=False),
                              patch.object(common, "protect", lambda w: None), patch.object(caption, "protect", lambda w: None), patch.object(runtime, "exclude_from_capture", lambda w: None),
                              patch.object(cloud, "credential", side_effect=lambda code, *a: "fixture" if code in self.keys else None),
                              patch.object(common, "SETTLE", 0), patch.object(setup, "SETTLE", 0), patch.object(v.voice, "tune", lambda: None, create=True),
                              patch.object(continuous.Continuous, "again", side_effect=lambda: self.again.append(d.s.get("pause")))]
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
        pump(.05)
        self.assertIs(QApplication.activeModalWidget(), sheet)
        return sheet

    def hear(self, text):
        """One phrase. What is said in answer."""
        before = len(self.spoken)
        super().hear(text)
        pump(.05)
        return " ".join(self.spoken[before:])


class FirstStart(Case):
    """From no settings file to the first spoken command."""

    def fresh(self, *keys, talk=(), look=lambda: None):
        v.toggle()
        self.keys = set(keys)
        with tempfile.TemporaryDirectory() as folder, patch.object(runtime, "SETTINGS_FILE", Path(folder) / "none.json"):
            fresh = runtime.load_settings()
        d.s.clear()
        d.s.update(fresh, auto_background=False, strict=True)
        d.mode_changed()
        self.spoken.clear()
        self.windows = 0

        def shown(sheet):
            """The window is on screen while somebody talks; whoever closes it ends that."""
            self.windows += 1
            self.open(sheet)
            for text in talk:
                self.hear(text)
            look()
            return sheet.result()
        with patch.object(pages.Onboarding, "exec", shown):
            return d.setup.first()

    def test_without_a_hand_when_a_key_is_there(self):
        self.assertTrue(self.fresh("gemini", talk=["Yes.", "Yes, allow it."]), "Freefall goes on")
        self.assertIsNone(QApplication.activeModalWidget(), "nothing is in the way")
        self.assertTrue(v.active)
        self.assertEqual((d.s["cloud_mode"], d.s["cloud_provider"], d.s["gemini_direct_tasks"], d.s["gemini_auto_drive"], d.s["gemini_live_start"], d.s["voice_replies"]),
                         ("Cloud", "gemini", True, True, True, True))
        self.assertEqual(self.registry.starts, [], "that needs an answer of its own")
        self.assertIn("sign in", self.spoken[-1])
        self.assertIn("Notepad", self.hear("Yes."))
        self.assertEqual(len(self.registry.starts), 1)
        self.assertIn("FreefallDesk.pyw", self.registry.starts[0])
        self.assertFalse(d.s.get("onboarded"), "first it has to work once")
        with patch.object(runtime.DriveConsent, "exec", side_effect=AssertionError("asked for already")):
            self.hear("Open Notepad.")
        self.assertEqual(self.runs, ["Open Notepad."])
        self.done()
        d.setup.watch()
        self.assertTrue(d.s["onboarded"])
        self.assertIn("It works", self.spoken[-1])
        self.assertEqual(self.asked, [], "no model was needed")

    def test_what_it_asks_for(self):
        self.fresh("gemini", talk=["Yes."])
        said = self.spoken[-1]
        for word in ("Google", "words", "screen", "picture", "money", "ask", "allow"):
            self.assertIn(word, said)
        for text in self.spoken:
            self.assertFalse(BARE.search(text), f"the answer would be taken for an echo: {text}")
            self.assertLess(len(text), 600)

    def test_a_plain_yes_does_not_allow_sending(self):
        self.fresh("gemini", talk=["Yes.", "Yes."])
        self.assertIn("allow", self.spoken[-1])
        self.assertNotEqual(d.s["cloud_mode"], "Cloud")
        self.assertFalse(d.s.get("gemini_direct_tasks"))

    def test_it_listens_on_this_pc_before_anything_is_allowed(self):
        def look():
            v.up = False
            v.pump()
            self.assertEqual((v.active, v.engine, d.s["cloud_mode"]), (True, "local", "Local"))
        self.fresh("gemini", look=look)
        self.assertFalse(v.active, "somebody closed the window by hand")

    def test_no_to_the_first_question_keeps_the_window(self):
        self.assertFalse(self.fresh("gemini", talk=["No."], look=lambda: self.assertIsNotNone(QApplication.activeModalWidget())))
        self.assertEqual((d.s["cloud_mode"], self.registry.starts, d.s.get("gemini_live_start")), ("Local", [], None))
        self.assertFalse(v.active, "nobody asked for a microphone")

    def test_a_no_that_was_misheard_can_be_taken_back(self):
        self.assertTrue(self.fresh("gemini", talk=["No.", "Set up hands-free.", "Yes, allow it."]))
        self.assertTrue(d.plan.enabled())

    def test_no_to_sending_changes_nothing(self):
        self.fresh("gemini", talk=["Yes.", "No."])
        self.assertEqual((d.s["cloud_mode"], d.s.get("gemini_direct_tasks")), ("Local", None))
        self.assertIn("set up hands-free", self.spoken[-1])

    def test_no_to_starting_with_windows(self):
        self.fresh("gemini", talk=["Yes.", "Yes, allow it."])
        self.hear("No, thanks.")
        self.assertEqual(self.registry.starts, [])
        self.assertIn("Notepad", self.spoken[-1])

    def test_closing_the_window_by_voice_does_not_end_freefall(self):
        for talk in (["Close."], ["Stop."]):
            self.assertTrue(self.fresh("gemini", talk=talk), talk)
            self.assertIsNone(QApplication.activeModalWidget())
            self.assertTrue(v.active)
            self.assertIn("set up hands-free", self.spoken[-1])
            d.setup.reset()

    def test_without_a_key_somebody_has_to_help_once(self):
        with patch.object(d, "open_settings") as opened:
            self.fresh(talk=["Yes.", "Yes, allow it."])
            self.assertIn("key", self.hear("No."))
            self.assertEqual(opened.call_args[0], (2,))
        d.setup.watch()
        self.assertNotIn("Try it", self.spoken[-1])
        self.keys.add("gemini")
        d.setup.watch()
        self.assertIn("Notepad", self.spoken[-1])

    def test_a_key_that_is_there_decides_who_plans(self):
        self.fresh("openai", talk=["Yes."])
        self.assertIn("OpenAI", self.spoken[-1])

    def test_another_provider_needs_another_yes(self):
        with patch.object(d, "open_settings"):
            self.fresh(talk=["Yes.", "Yes, allow it.", "No."])
        self.keys.add("openai")
        d.s["cloud_provider"] = v.provider = "openai"         # the helper chose another one
        d.setup.watch()
        self.assertIn("OpenAI", self.spoken[-1])
        self.assertFalse(d.s.get("openai_direct_tasks"))

    def test_the_next_start_goes_on_where_it_was(self):
        self.fresh("gemini", talk=["Yes.", "Yes, allow it."])
        self.hear("No.")
        kept = dict(d.s)
        d.setup.reset()
        v.toggle()
        d.s.update(kept)
        with patch.object(pages.Onboarding, "exec", side_effect=AssertionError("no window")):
            self.assertTrue(d.setup.first())
        self.assertIn("Notepad", self.spoken[-1])

    def test_a_yes_that_was_said_before_the_question(self):
        def look():
            v.handle(dict(event="hearing"))
            d.setup.put_question()
            v.handle(dict(event="quiet"))
            v.handle(dict(event="final", text="Yes."))
            self.assertIn("again", self.spoken[-1])
            self.assertTrue(d.setup.hello)
        self.fresh("gemini", look=look)

    def test_stopping_the_first_task_does_not_end_the_trial(self):
        self.fresh("gemini", talk=["Yes.", "Yes, allow it."])
        self.hear("No.")
        self.hear("Open Notepad.")
        self.hear("Stop.")
        self.hear("Open Notepad.")
        self.done()
        d.setup.watch()
        self.assertTrue(d.s.get("onboarded"))

    def test_silence_is_asked_again_and_is_no_answer(self):
        def look():
            first = self.spoken[-1]
            d.setup.since -= 60
            d.setup.watch()
            self.assertEqual(self.spoken.count(first), 2)
        self.fresh("gemini", look=look)
        self.assertEqual(d.s["cloud_mode"], "Local")

    def test_unclear_words_decide_nothing(self):
        self.fresh("gemini", talk=["Hello there.", "Mm-hmm."])
        self.assertEqual(d.s["cloud_mode"], "Local")
        self.assertIn("set everything up", self.spoken[-1])

    def test_the_words_for_freefall_itself_work_in_the_middle(self):
        self.fresh("gemini", talk=["Yes.", "Say that again."])
        self.assertIn("Google", self.spoken[-1])
        self.assertEqual(self.spoken[-1], self.spoken[-2])
        d.ears.reverse()                # a mode that is on may be asked before the others
        try:
            self.hear("Go to sleep.")
            self.assertTrue(v.asleep)
        finally:
            d.ears.reverse()
            v.asleep = False

    def test_it_can_be_slowed_down_in_the_middle(self):
        self.fresh("gemini", talk=["Speak slower."])
        self.assertLess(d.s["voice_rate"], 1)
        self.assertIn("set everything up", self.spoken[-1])

    def test_a_screen_saver_with_a_password_is_named(self):
        for name, value in (("ScreenSaveActive", "1"), ("ScreenSaverIsSecure", "1"), ("SCRNSAVE.EXE", "a.scr")):
            self.registry.values["user", r"Control Panel\Desktop", name] = value
        self.fresh("gemini", talk=["Yes.", "Yes, allow it."])
        self.assertIn("screen saver", self.spoken[-1])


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
        self.hear("Speak less.")
        self.hear("Wait longer.")
        d.setup.until = 0
        d.setup.late()
        self.assertEqual((d.s["voice_replies"], d.s["pause"]), (True, 0))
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
        size = panel.face.pixelSize()
        self.hear("Larger captions.")
        self.assertGreater(panel.face.pixelSize(), size)
        self.hear("Captions at the top.")
        self.assertEqual((d.s["caption_place"], panel.place), ("top", "top"))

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
        pump(.7)
        self.assertNotIn("WinError", " ".join(self.spoken))
        self.assertIn("did not let me", " ".join(self.spoken))
        self.assertFalse(d.s.get("startup"))

    def test_words_for_apps_are_left_alone(self):
        self.hear("Open Paint.")
        self.assertEqual(self.runs, ["Open Paint."])

    def test_heard_but_not_allowed_to_act(self):
        d.s["gemini_auto_drive"] = False
        self.assertIn("set up hands-free", self.hear("Tidy up my desktop please."))
        self.assertEqual(self.runs, [])
        self.hear("Set up hands-free.")
        self.hear("Yes, allow it.")
        self.assertTrue(d.plan.enabled())
        self.hear("No.")


class Windows(Case):
    """Everything that Freefall itself opens."""

    def settings(self, page=0):
        sheet = pages.Settings(d)
        self.open(sheet)
        sheet.nav.setCurrentRow(page)
        pump(.05)
        self.spoken.clear()
        return sheet

    def test_a_window_says_what_it_is(self):
        self.open(pages.History(d))
        self.assertIn("History", self.spoken[-1])
        self.assertIn("close", self.spoken[-1])

    def test_open_settings_find_a_page_and_close(self):
        with patch.object(d, "open_settings") as opened:
            self.hear("Open settings.")
            self.assertFalse(opened.called, "those of Windows")
            self.assertEqual(self.runs, ["Open settings."])
            self.done()
            self.hear("Freefall settings.")
            self.assertTrue(opened.called)
        sheet = self.settings()
        self.assertIn("Safety", self.hear("Safety."))
        self.assertEqual(sheet.nav.currentRow(), 3)
        said = self.hear("Read it.")
        self.assertIn("Automatic Drive: on", said)
        self.hear("Close.")
        self.assertFalse(sheet.isVisible())

    def test_every_way_to_say_close(self):
        for text in ("Close.", "Close it.", "Close settings.", "Go away.", "Cancel.", "Stop.", "Exit."):
            sheet = self.settings()
            self.hear(text)
            self.assertFalse(sheet.isVisible(), text)
            p.halt()

    def test_close_right_after_it_closed_hits_no_other_window(self):
        for first in ("Stop.", "Close."):
            sheet = self.settings()
            self.hear(first)
            self.assertFalse(sheet.isVisible())
            p.steps.clear()
            self.assertIn("closed already", self.hear("Close."))
            self.assertEqual(p.steps, [])
            with patch.object(p, "hear") as plan:
                v.handle(dict(event="final", text="Close."))        # said once more it is meant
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
        self.settings()
        self.hear("Turn off show the buddy.")
        self.assertFalse(d.s["buddy"])
        self.assertIn("on", self.hear("Turn on show the buddy."))
        self.assertTrue(d.s["buddy"])

    def test_what_would_make_it_deaf_or_open_is_asked_first(self):
        self.settings(5)
        said = self.hear("Turn on block cloud sharing.")
        self.assertFalse(d.s["private"])
        self.assertIn("hear", said)
        self.hear("No.")
        self.assertFalse(d.s["private"])
        d.s["foundry_direct_tasks"] = False
        self.settings(5)
        self.hear("Turn on send tasks directly to Foundry.")
        self.hear("Yes.")
        self.assertFalse(d.s["foundry_direct_tasks"], "what it allows has to be named")
        self.hear("Yes, allow it.")
        self.assertTrue(d.s["foundry_direct_tasks"])

    def test_the_run_entry_is_what_the_page_shows(self):
        d.s["startup"] = True
        sheet = self.settings()
        switch = next(b for b in sheet.findChildren(QAbstractButton) if "login" in b.text() or "sign in" in b.text())
        self.assertFalse(switch.isChecked())

    def consent(self, title="Review question", button="Send once"):
        sheet = common.Sheet(d, title, 400, 200)
        sheet.lay.addWidget(common.label("Send the text below to Google?", wrap=True))
        common.row(sheet.lay, common.btn("Cancel", sheet.reject), None, common.btn(button, sheet.accept, "run"))
        return self.open(sheet)

    def test_a_consent_is_read_out_and_answered(self):
        sheet = self.consent()
        self.assertIn("Send the text below to Google", self.spoken[-1])
        self.assertIn("Send once", self.hear("What does it say?"))
        self.hear("Hello?")
        self.assertTrue(sheet.isVisible())
        self.hear("Yes, please.")
        self.assertEqual(sheet.result(), 1)
        sheet = self.consent()
        self.hear("No.")
        self.assertEqual((sheet.isVisible(), sheet.result()), (False, 0))

    def test_a_consent_that_opens_something_has_to_be_named(self):
        sheet = self.consent("Sensitive data", "Allow once")
        self.hear("Yes.")
        self.assertTrue(sheet.isVisible())
        self.assertIn("allow", self.spoken[-1])
        self.hear("Don't allow it.")
        self.assertEqual(sheet.result(), 0)
        sheet = self.consent("Sensitive data", "Allow once")
        self.hear("Allow once.")
        self.assertEqual(sheet.result(), 1)

    def test_a_yes_from_before_does_not_count(self):
        with patch.object(common, "SETTLE", 5):
            sheet = self.consent()
            self.assertIn("again", self.hear("Yes."))
            self.assertTrue(sheet.isVisible())

    def test_drive_consent(self):
        sheet = self.open(runtime.DriveConsent(d))
        self.assertIn("mouse", self.spoken[-1])
        self.hear("Yes.")
        self.assertTrue(sheet.isVisible())
        self.hear("Yes, allow it.")
        self.assertEqual(sheet.result(), 1)
        sheet = self.open(runtime.DriveConsent(d))
        self.hear("Not now.")
        self.assertEqual((sheet.isVisible(), sheet.result()), (False, 0))

    def test_the_introduction_page_by_page(self):
        sheet = self.open(pages.Onboarding(d))
        for n in range(1, 5):
            self.hear("Next.")
            self.assertEqual(sheet.i, n)
        self.hear("Back.")
        self.assertEqual(sheet.i, 3)

    def test_history(self):
        with patch.object(pages, "runs", return_value=d.samples):
            sheet = self.open(pages.History(d))
        self.hear("Next.")
        self.assertEqual(sheet.list.currentRow(), 1)
        self.assertIn("Show me the search field", self.hear("Read it."))

    def test_practice(self):
        with patch.object(pages.Tutor, "exec", lambda sheet: self.open(sheet)):
            self.hear("Show me how it works.")
        sheet = self.sheets[-1]
        self.assertIn("Jev", self.spoken[-1])
        self.assertIn("Mira Chen", self.hear("Search for Mira."))
        self.hear("Show me.")
        self.assertEqual(sheet.practice.stage, 1)
        self.hear("Close.")
        self.assertFalse(sheet.isVisible())
        self.assertEqual((self.runs, self.asked), ([], []))

    def test_a_secret_is_never_read_out(self):
        d.s.update(cloud_mode="Cloud", cloud_provider="gemini")
        sheet = self.settings(2)
        for field in sheet.findChildren(QLineEdit):
            if field.echoMode() == QLineEdit.Password:
                field.setText("marker-4711")
        self.assertNotIn("4711", self.hear("Read it."))

    def test_the_window_for_a_file_can_be_left(self):
        from ffdesk.cloud_settings import Chooser
        sheet = Chooser(d, "Choose the settings file")
        sheet.setOption(Chooser.Option.DontUseNativeDialog)
        self.open(sheet)
        self.assertIn("choose", self.spoken[-1])
        self.hear("Close.")
        self.assertFalse(sheet.isVisible())

    def test_no_control_without_a_name(self):
        """Voice Access and Narrator call them by it."""
        d.s.update(cloud_mode="Cloud", cloud_provider="gemini")
        sheets = [(pages.Settings(d), 8, lambda s, n: s.nav.setCurrentRow(n)), (pages.Onboarding(d), 5, lambda s, n: s.page(n)), (pages.History(d), 1, lambda s, n: None)]
        for sheet, count, go in sheets:
            self.sheets.append(sheet)
            for n in range(count):
                go(sheet, n)
                kinds = QAbstractButton, QAbstractSlider, QAbstractSpinBox, QComboBox, QLineEdit, QListWidget, QPlainTextEdit
                for w in (w for kind in kinds for w in sheet.findChildren(kind)):
                    if w.isHidden() or isinstance(w.parentWidget(), (QComboBox, QAbstractSpinBox)) or type(w).__name__ == "QScrollBar":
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
        self.open(pages.Settings(d))
        self.assertIn("Privacy", self.hear("What can I say?"))


class SignIn(Case):
    ATS = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Accessibility"

    def test_it_reads_and_changes_nothing(self):
        self.registry.values["machine", self.ATS, "Configuration"] = "magnifierpane,voiceaccess"
        before = dict(self.registry.values)
        with patch.object(signin, "cameras", return_value=0):
            found = dict(signin.check())
        self.assertEqual((found["Voice Access before sign-in"], found["face"], found["Freefall after sign-in"]), ("on", "off", "off"))
        self.assertEqual(self.registry.values, before)

    def test_what_nobody_can_read_is_not_guessed(self):
        with patch.object(signin, "cameras", return_value=1), patch.object(self.registry, "OpenKey", side_effect=PermissionError):
            self.assertEqual({state for _, state in signin.check()}, {"can't tell"})

    def test_a_start_that_windows_switched_off_is_off(self):
        pages.startup(True)
        self.assertEqual(dict(signin.check())["Freefall after sign-in"], "on")
        self.registry.values["user", r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run", "FreefallDesk"] = b"\3" + bytes(11)
        self.assertEqual(dict(signin.check())["Freefall after sign-in"], "off")

    def test_the_page_is_opened_after_a_yes(self):
        with patch.object(signin, "check", return_value=[("Voice Access before sign-in", "off"), ("face", "off"), ("PIN", "can't tell"), ("Freefall after sign-in", "on")]), \
                patch.object(signin.os, "startfile", create=True) as opened:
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
