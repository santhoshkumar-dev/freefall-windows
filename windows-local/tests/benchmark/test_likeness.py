"""Which name on the screen was meant when something similar was heard (ffdrive/likeness.py).

app/brain/python/python.exe -B tests/benchmark/test_likeness.py
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ffdrive import likeness as L  # noqa: E402


class Alike(unittest.TestCase):
    NAMES = [
        "Meera Shah",
        "Kaveen Anna",
        "Asha Rao",
        "Thirumalai Natarajan",
        "Aoife Byrne",
        "Woh Lamhe Woh Baatein",
        "Guzarish",
        "Kitna Pyaara Tujhe Rabne Banaya",
        "Hymn for the Weekend",
        "Join this channel",
        "View site information",
        "Maximize",
        "Subscribe",
        "Library",
        "Midnight Rain",
    ]
    CHATS = [
        "Weekend Trip Asha Rao",
        "Meena Iyer call me when you can",
        "Ravi Kumar the parcel is here",
        "Kaveen Anna did you eat",
        "Asha Rao see you tomorrow",
        "Noor ok",
    ]

    @staticmethod
    def alike(names, heard, *unsure):
        """`unsure`: the words it was not sure of; none means all of them."""
        return L.alike(
            names, [(word, 0.5 if not unsure or word.strip(".,?!") in unsure else 0.99) for word in heard.split()]
        )

    def test_which_names_are_meant(self):
        for heard, name in (
            ("Put the name Miras Shah into the form.", "Meera Shah"),
            ("Put the name Mirasha into the form.", "Meera Shah"),
            ("Open the chat with Kevin Anna.", "Kaveen Anna"),
            ("Send hi to Asharow on WhatsApp.", "Asha Rao"),
            ("Add Thyromaline Utrajan to the list.", "Thirumalai Natarajan"),
            ("Create a contact called AF burn.", "Aoife Byrne"),
            ("Play wo lam he wo bathian.", "Woh Lamhe Woh Baatein"),
            ("Play Gozerish.", "Guzarish"),
            ("Play Keatna P. R. Atugee Rabne Banea.", "Kitna Pyaara Tujhe Rabne Banaya"),
            ("Play him for the weekend.", "Hymn for the Weekend"),
        ):
            self.assertIn(name, self.alike(self.NAMES, heard), heard)

    def test_a_first_name_alone_and_a_name_in_front_of_a_message(self):
        for heard, unsure, name in (
            ("Open the chat with Asya.", "Asya", "Asha"),
            ("I mean with Nor.", "Nor", "Noor"),
            ("Open the chat with Minah instead.", "Minah", "Meena"),
            ("Tell Asherow that I will be late.", "Asherow", "Asha Rao"),
            ("Write to Kevin Anna.", "Kevin", "Kaveen Anna"),
        ):
            found = self.alike(self.CHATS, heard, unsure)
            self.assertIn(name, found, heard)
            self.assertFalse(
                [one for one in found if "call me" in one or "tomorrow" in one], "the message is no part of the name"
            )

    def test_letters_and_numbers_are_names_too(self):
        """“G” is spoken like the end of “Jaaye”, “2” like “Tu”, and the g and h in “high” are silent."""
        titles = [
            "Apna Bana Le",
            "Tu Mil Jaaye",
            "Tu Hi Haqeeqat",
            "Tum Hi Ho",
            "BbY WOW",
            "Tollywood Romance",
            "Library",
            "Player",
        ]
        for heard, unsure, name in (
            ("Play two milg.", ("milg",), "Tu Mil Jaaye"),
            ("Can you play 2 mil G?", ("2", "mil", "G"), "Tu Mil Jaaye"),
            ("Play to high hey Kikit on the screen.", ("high", "hey", "Kikit"), "Tu Hi Haqeeqat"),
            ("Play 90s Bollywood romance.", ("Bollywood",), "Tollywood Romance"),
        ):
            self.assertIn(name, self.alike(titles, heard, *unsure), heard)

    def test_a_name_that_only_sounds_the_same_is_looked_at_although_it_was_sure(self):
        self.assertEqual(
            L.alike(["Meera Shah", "Library"], [("Dear", 0.99), ("Mira,", 0.99), ("thank", 0.99), ("you.", 0.99)]),
            ["Meera"],
        )

    def test_what_was_heard_well_is_not_doubted(self):
        self.assertEqual(
            L.alike(self.NAMES, [(word, 0.99) for word in "Put the name Miras Shah into the form.".split()]), []
        )

    def test_ordinary_commands_bring_no_names(self):
        for heard in (
            "Scroll down.",
            "Close the window.",
            "Play the second one.",
            "Okay.",
            "Go back.",
            "Yes, send it.",
            "What is the weather tomorrow?",
        ):
            self.assertEqual(self.alike(self.NAMES, heard), [], heard)

    def test_only_a_few_are_offered_the_best_one_last(self):
        found = self.alike([f"Meera Sha{c}" for c in "bcdfgklmnp"] + ["Meera Shah"], "Open Mera Shah chat")
        self.assertLessEqual(len(found), 6)
        self.assertEqual(found[-1], "Meera Shah")


if __name__ == "__main__":
    unittest.main()
