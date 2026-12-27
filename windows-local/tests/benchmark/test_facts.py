"""Days, times and numbers that go into a calendar or into an answer: they come from what was read, and a form is looked over before it is saved.
python tests/benchmark/test_facts.py   Nothing on the screen is touched and no model is asked."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parent)]
from ffdrive import agent, eyes, listed, uia, winutil  # noqa: E402
from ffdrive.listed import BUTTON, COMBO, EDIT, OPTION, TEXT  # noqa: E402
from test_listed import control  # noqa: E402

WIN = winutil.Window(5, "Calendar", "x", 7, "msedge.exe", (0, 0, 1000, 800))
FORM = [
    control("Add title", EDIT, value="Rovers v United"),
    control("Start date", EDIT, value="20 January 2027"),
    control("Start time", COMBO, value="8:30am"),
    control("Save", BUTTON),
]


class Facts(unittest.TestCase):
    def eye(self, rows, answers=(), entered=(), story=()):
        self.asked, answers = [], iter(answers)

        def ask(text, **more):
            self.asked.append((more.get("use"), text))
            return next(answers)

        one = eyes.Eyes(
            lambda *a, **k: None, lambda: False, ear=eyes.Quiet(), ask=ask, confirm=None, apps=(), task="Keep the match"
        )
        one.ask, one._check = ask, lambda: None
        one.t = NS(
            orders=[],
            whole=True,
            did=[],
            typed=[],
            listing=rows,
            rows=rows,
            win=WIN,
            moved=False,
            agreed="",
            still=False,
            sure=False,
        )
        one.entered, one.story = dict(entered), list(story)
        return one

    def click(self, one, name="Save"):
        with (
            patch.object(agent.Agent, "on_click", lambda *a: "clicked"),
            patch.object(one, "page_address", lambda w: ""),
        ):
            return one.on_click(listed.parse(f"click {name} #4", see=True)[0])


class Saving(Facts):
    ENTERED = {"Add title": "Rovers v United"}

    def test_a_wrong_day_is_not_saved(self):
        one = self.eye(
            FORM, ["wrong: Start date has 20 January, it should be 21 January, as it was read"], self.ENTERED
        )
        self.assertEqual(self.click(one), eyes.AGAIN)
        self.assertIn("it should be 21 January", one.story[-1])
        self.assertEqual(self.asked[0][0], "proof")
        self.assertIn("20 January 2027", self.asked[0][1])

    def test_the_same_form_is_not_asked_about_twice_and_the_user_decides_in_the_end(self):
        one = self.eye(FORM, ["wrong: the day"], self.ENTERED)
        self.assertEqual([self.click(one) for _ in range(3)], [eyes.AGAIN] * 3)
        self.assertEqual(self.click(one)["status"], "asked")
        self.assertEqual(len(self.asked), 1)

    def test_a_right_one_is_saved(self):
        self.assertEqual(self.click(self.eye(FORM, ["ok"], self.ENTERED)), "clicked")
        self.assertEqual(len(self.asked), 1)

    def test_nobody_is_asked_where_nothing_can_be_wrong(self):
        for rows, entered, name in (
            (FORM, {}, "Save"),  # nothing was filled in
            (FORM, self.ENTERED, "Add location"),
            ([control("Add an item", EDIT, value="milk"), control("Add", BUTTON)], {"Add an item": "milk"}, "Add"),
            ([control("User", EDIT, value="a1"), control("Password", EDIT, sealed=True)], {"User": "a1"}, "Submit"),
            ([control("Create", BUTTON)], self.ENTERED, "Create"),  # that form is gone
        ):
            self.assertEqual(self.click(self.eye(rows, [], entered), name), "clicked", name)
            self.assertEqual(self.asked, [])


class Telling(Facts):
    PAGE = [control("20 Jan 12:00 PM Rovers v United", TEXT), control("21 Jan 1:30 AM Rovers v United", TEXT)]

    def test_times_from_a_search_are_read_first(self):
        one = self.eye(self.PAGE)
        self.assertFalse(one.unread("At 1:30 AM on 21 January"), "nothing was looked up")
        one.looked_up = True
        self.assertTrue(one.unread("At 12:00 PM on 20 January"))
        self.assertFalse(one.unread("At 12:00 PM on 20 January"), "only once")

    def test_after_reading_only_what_stands_nowhere_is_doubted(self):
        one = self.eye(self.PAGE)
        one.looked_up, one.found_out = True, "21 Jan 1:30 AM"
        self.assertFalse(one.unread("At 1:30 AM on 21 January"))
        self.assertTrue(one.unread("At 8:45 PM on 21 January"))
        self.assertIn("45", one.story[-1])

    def test_an_answer_without_times_goes_out_at_once(self):
        one = self.eye(self.PAGE)
        one.looked_up = True
        self.assertFalse(one.unread("The search page is open."))


class Choosing(unittest.TestCase):
    def test_which_choice_is_meant(self):
        for want, offers, name in (
            ("12:00 pm", ["11:45am", "12:00pm"], "12:00pm"),
            ("2:30am", ["2:15am (45 mins)", "2:30am (1 hr)"], "2:30am (1 hr)"),
            ("1:30am", ["11:30am"], ""),
            ("1", ["1:30am"], ""),
            ("Asha", ["Asha Rao", "Asha Iyer"], ""),
        ):
            self.assertEqual(agent.choice(want, offers), name, want)

    def picked(self, option, held, shown, hidden=()):
        """Choose in a list that shows a few of its choices. -> (what came of it, what was scrolled to)"""
        field, seen, rolled = control("Start time", COMBO, value="1:00am"), list(shown), []
        job = agent.Agent(lambda *a, **k: None, lambda: False, ask=None, confirm=None, apps=(), task="x")
        opened, value = [], ["1:00am"]

        def press(win, row):
            if row["kind"] == OPTION:
                value[0] = held
            opened.append(row["title"])
            return True

        def into_view(win, kind, name, rect):
            rolled.append(name)
            seen[:] = [name]
            return True

        job.window, job.press_on, job.changed = lambda: WIN, press, lambda *a: True
        job.read = lambda win: [dict(field, value=value[0]), *(control(x, OPTION) for x in (seen if opened else ()))]
        with (
            patch.object(uia, "names", lambda win, kind: [*shown, *hidden]),
            patch.object(uia, "into_view", into_view),
            patch.object(winutil, "window_at", lambda x, y: WIN),
            patch.object(winutil, "key_tap", lambda *a: None),
        ):
            return job.choose(WIN, field, option), rolled

    def test_one_that_is_scrolled_away_is_found(self):
        self.assertEqual(self.picked("12:00pm", "12:00pm", ["8:00am", "8:30am"], ["12:00pm"]), (True, ["12:00pm"]))

    def test_one_with_more_words_and_one_that_is_nowhere(self):
        self.assertEqual(self.picked("2:30am", "2:30am", ["2:00am (30 mins)", "2:30am (1 hr)"]), (True, []))
        self.assertEqual(self.picked("9:10am", "", ["8:00am", "8:30am"], ["9:00am"]), (False, []))

    def test_another_time_is_not_taken_for_it(self):
        self.assertIs(self.picked("1:30am", "11:30am", ["1:30am"])[0], False)


if __name__ == "__main__":
    unittest.main()
