"""Numbers and addresses as the ear writes them: "three hundred and forty-eight" is 348, "the second one" stays.

app/brain/python/python.exe -B tests/benchmark/test_numerals.py
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ffdrive.cloud import withheld
from ffdrive.numerals import addresses, numerals


class Numerals(unittest.TestCase):
    def same(self, *pairs):
        for said, written in pairs:
            with self.subTest(said):
                self.assertEqual(numerals(said), written)

    def untouched(self, *texts):
        self.same(*((text, text) for text in texts))

    def test_large_numbers(self):
        self.same(
            (
                "The order number is four hundred and seventy-one thousand one hundred and eight.",
                "The order number is 471108.",
            ),
            ("Calculate three hundred and forty-eight times twenty-seven.", "Calculate 348 times 27."),
            ("They charged us for four hundred and twelve units.", "They charged us for 412 units."),
            ("room two hundred and seven", "room 207"),
            ("One Hundred and One Dalmatians", "101 Dalmatians"),
            ("twelve hundred", "1200"),
            ("one thousand two hundred", "1200"),
            ("one hundred fifty thousand", "150000"),
            ("two million people", "2 million people"),
            ("a hundred and fifty rupees", "150 rupees"),
            ("two million five hundred thousand", "2500000"),
        )

    def test_from_ten_on_they_are_digits(self):
        self.same(
            ("Set the volume to thirty-five percent.", "Set the volume to 35 percent."),
            ("under forty dollars", "under 40 dollars"),
            ("I will be ten minutes late.", "I will be 10 minutes late."),
            ("Twelve.", "12."),
            ("a twenty-minute walk", "a 20-minute walk"),
            ("twenty or thirty", "20 or 30"),
            ("Thirty five", "35"),
        )

    def test_small_ones_and_words_that_only_look_like_numbers_stay(self):
        self.untouched(
            "Play the second one.",
            "No one is there.",
            "One of them, please.",
            "Press right five times.",
            "one o'clock",
            "Two.",
            "Yes, keep both.",
            "the first two products",
            "one or two",
            "a hundred",
            "hundreds of people",
            "thousands",
            "the twenty-fourth of December",
            "half past two",
            "fifty-fifty",
            "two three-bedroom flats",
            "Someone tense often shuns heights.",
            "Oh one more thing.",
            "a thousand times",
            "",
        )

    def test_a_code_read_out_is_digits_which_the_guard_of_secrets_knows(self):
        self.same(
            ("My PIN is four four seven one.", "My PIN is 4471."),
            ("Four eight two nine one three.", "482913."),
            ("double four seven one", "4471"),
            ("zero oh seven", "007"),
            ("one two three", "123"),
            ("forty-seven eleven oh eight", "471108"),
            ("four thousand four hundred and seventy-one", "4471"),
        )
        for said in (
            "My PIN is four four seven one.",
            "The code is eight two nine one three.",
            "My PIN is four thousand four hundred and seventy-one.",
        ):
            self.assertTrue(withheld(numerals(said)), said)

    def test_the_time_of_day(self):
        self.same(
            (
                "The meeting is at three forty-five in room two hundred and seven.",
                "The meeting is at 3:45 in room 207.",
            ),
            ("Wake me at six thirty.", "Wake me at 6:30."),
            ("at twelve oh five", "at 12:05"),
            ("until ten fifteen", "until 10:15"),
            ("three fifteen p.m.", "3:15 p.m."),
            ("at nineteen thirty", "at 19:30"),
        )

    def test_years_and_numbers_read_in_pairs(self):
        self.same(
            ("in nineteen eighty-four", "in 1984"),
            ("in twenty twenty-six", "in 2026"),
            ("nineteen oh five", "1905"),
            ("flight three forty-five", "flight 345"),
            ("Catch twenty-two", "Catch 22"),
        )

    def test_decimals_and_sums(self):
        self.same(
            ("three point five", "3.5"),
            ("zero point two five", "0.25"),
            ("twenty-one point five degrees", "21.5 degrees"),
            ("What is fifteen times four?", "What is 15 times 4?"),
            ("two plus two", "2 plus 2"),
            ("ten divided by five", "10 divided by 5"),
            ("five percent", "5 percent"),
        )

    def test_digits_that_are_there_already_stay(self):
        self.untouched("Calculate 348 times 27.", "The meeting is at 3:45 in Room 207.", "482 913.", "in 2027")


class Addresses(unittest.TestCase):
    def test_a_website(self):
        for said, written in (
            ("Go to todo MVC dot com.", "Go to todomvc.com."),
            ("Open the site example dot org, please.", "Open the site example.org, please."),
            ("Open www dot example dot co dot uk", "Open www.example.co.uk"),
            ("Go to news dot bbc dot co dot uk.", "Go to news.bbc.co.uk."),
        ):
            self.assertEqual(addresses(said), written)

    def test_an_email_address(self):
        for said, written in (
            ("My email is mira dot shah at example dot com.", "My email is mira.shah@example.com."),
            ("Send a mail to anna at example dot org.", "Send a mail to anna@example.org."),
            ("My mail is asha at sign example dot com", "My mail is asha@example.com"),
            ("Asha at example dot com.", "asha@example.com."),
            ("No, asha at example dot com.", "No, asha@example.com."),
            ("Meet me at example dot com.", "Meet me at example.com."),
        ):
            self.assertEqual(addresses(said), written)

    def test_other_dots_stay(self):
        for text in (
            "Dot com bubble",
            "Put a dot in the middle.",
            "Connect the dots, come on.",
            "Tap the red dot comma then stop.",
            "Go to example.com.",
        ):
            self.assertEqual(addresses(text), text)


if __name__ == "__main__":
    unittest.main()
