"""The question about cookies: found by its buttons, and answered with the one that gives away least. No screen, no internet.

Run: app/brain/python/python.exe -B tests/benchmark/test_consent.py
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from ffdrive import consent  # noqa: E402

BUTTON, LINK, TEXT, GROUP = 50000, 50005, 50020, 50026


def row(kind, title, x, y, w, h, enabled=True):
    return dict(kind=kind, title=title, rect=(x, y, w, h), enabled=enabled, selected=False, value="")


PAGE = [
    row(BUTTON, "Close", 1466, 41, 46, 39),
    row(LINK, "Privacy Policy", 332, 843, 92, 21),
    row(BUTTON, "Play Silver Lines", 778, 358, 41, 40),
    row(LINK, "Cookies", 273, 678, 45, 17),
]
# As real pages give them to Windows. The first one does not say at all that it is about cookies.
SOUND = [
    *PAGE,
    row(BUTTON, "I accept", 1223, 653, 220, 49),
    row(BUTTON, "Reject all", 1223, 701, 220, 49),
    row(BUTTON, "Manage preferences, Opens the preference center dialog", 1223, 749, 220, 49),
]
STACK = [
    *PAGE,
    row(GROUP, "Privacy", 168, 733, 410, 179),
    row(
        TEXT,
        "By continuing to use this website, you agree that we can store cookies on your device.",
        192,
        757,
        350,
        52,
    ),
    row(BUTTON, "Necessary cookies only", 192, 858, 169, 30),
    row(BUTTON, "Customize settings, Opens the preference center dialog", 364, 858, 143, 30),
    row(BUTTON, "Close", 534, 733, 44, 45),
]
PAPER = [
    *PAGE,
    row(TEXT, "We use cookies and similar technologies for the following purposes:", 930, 457, 209, 59),
    row(TEXT, "Are you happy to accept cookies?", 448, 790, 228, 19),
    row(BUTTON, "Yes, I accept", 448, 868, 121, 42),
    row(BUTTON, "No, thank you", 581, 868, 131, 42),
    row(BUTTON, "Manage cookies", 723, 868, 145, 42),
]
CAMP = [
    *PAGE,
    row(TEXT, "We care about your privacy", 400, 500, 300, 30),
    row(BUTTON, "Accept necessary only", 740, 648, 180, 30),
    row(BUTTON, "Accept all", 940, 648, 120, 30),
]


def asks(*names, about="We use cookies to make this site better.", y=800):
    """A bar at the bottom with these buttons beside each other."""
    return [
        *PAGE,
        *([row(TEXT, about, 200, y - 60, 700, 40)] if about else []),
        *[row(BUTTON, name, 200 + 180 * n, y, 160, 40) for n, name in enumerate(names)],
    ]


class Refusal(unittest.TestCase):
    def name(self, rows):
        return (consent.refusal(rows) or dict(title=""))["title"]

    def test_real_pages(self):
        for rows, want in (
            (SOUND, "Reject all"),
            (STACK, "Necessary cookies only"),
            (PAPER, "No, thank you"),
            (CAMP, "Accept necessary only"),
            (PAGE, ""),
        ):
            self.assertEqual(self.name(rows), want)

    def test_what_the_button_may_be_called(self):
        for names, want in (
            (("Accept all", "Reject all", "More options"), 1),
            (("Accept", "Decline", "Customise"), 1),
            (("Accept All", "Reject All", "Manage Preferences"), 1),
            (("Accept", "Decline", "Manage cookie settings"), 1),
            (("Accept all", "Only necessary", "Cookie settings"), 1),
            (("Deny", "Customize", "Allow all"), 0),
            (("DISAGREE", "MORE OPTIONS", "AGREE"), 0),
            (("Continue without accepting", "Agree and close", "Learn more"), 0),
            (("Accept all", "Required only"), 1),
            (("Allow all cookies", "Use necessary cookies only", "Show details"), 1),
            (("Accept all cookies", "Reject non-essential cookies"), 1),
            (("Reject", "Accept", "Manage cookies"), 0),
            (("Accept all", "Essential cookies only"), 1),
            (("I agree", "I do not agree"), 1),
            (("Accept", "Refuse"), 1),
            (("Accept cookies", "Reject cookies"), 1),
            (("Got it", "Reject optional cookies"), 1),
            (("Reject additional cookies", "Accept additional cookies", "View cookies"), 0),
            (("OK", "Decline all"), 1),
            (("Only allow essential cookies", "Allow all cookies"), 0),
        ):
            self.assertEqual(self.name(asks(*names)), names[want], names)

    def test_what_is_no_refusal(self):
        for names in (
            ("Accept all",),
            ("Accept all", "Manage cookies"),
            ("Yes, I agree", "No, take me to settings"),
            ("Got it",),
            ("Accept", "Learn more"),
            ("Accept necessary and optional cookies", "Settings"),
        ):
            self.assertEqual(self.name(asks(*names)), "", names)

    def test_other_questions_are_left_alone(self):
        """An invitation, a suggested change, a filter in a shop: nobody answers these unasked."""
        for names, about in (
            (("Accept", "Decline", "More options"), "Lunch with the team on Friday at noon"),
            (("Accept all", "Reject all", "Preview"), "Review 12 suggested edits"),
            (("Accept", "Reject"), ""),
            (("Yes", "No, thank you"), "Do you want to get our newsletter?"),
            (("Required", "Essential", "New"), "Filter by"),
            (("Decline", "Accept", "Manage family group"), "You are invited to a family group"),
        ):
            self.assertEqual(self.name(asks(*names, about=about)), "", names)
        far = [
            *asks("Accept", "Decline", about="Lunch with the team on Friday"),
            row(TEXT, "This page uses cookies.", 200, 150, 500, 30),
        ]
        self.assertEqual(self.name(far), "", "the word stands somewhere else on the page")

    def test_a_button_that_can_not_be_pressed(self):
        self.assertEqual(self.name([dict(e, enabled=e["title"] != "Reject all") for e in SOUND]), "")


if __name__ == "__main__":
    unittest.main()
