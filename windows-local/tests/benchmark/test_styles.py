"""How Freefall writes: its answers and what it types for the user, in their language, in its own letters or in English ones (Tanglish, Hinglish).

python -B tests/benchmark/test_styles.py
"""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ffdesk import runtime, setup  # noqa: F401
from ffdrive import styles, tongues


class Styles(unittest.TestCase):
    def test_every_language_has_both_ways_to_write_it(self):
        for code in tongues.LANGUAGES:
            if code != "en":
                self.assertTrue(styles.known(code) and styles.known(code + "-latn"), code)
        self.assertTrue(styles.known("") and styles.known("en"))
        self.assertFalse(styles.known("en-latn") or styles.known("xx") or styles.known("xx-latn"))

    def test_as_people_call_them(self):
        for said, want in (
            ("Tanglish", "ta-latn"),
            ("thanglish", "ta-latn"),
            ("tang lish", "ta-latn"),
            ("Hinglish", "hi-latn"),
            ("Roman Urdu", "ur-latn"),
            ("Tamil in English letters", "ta-latn"),
            ("Tamil", "ta"),
            ("தமிழ்", "ta"),
            ("pure Tamil", "ta"),
            ("English", "en"),
            ("Kanglish", "kn-latn"),
            ("Marathi in English letters", "mr-latn"),
            ("Klingon", None),
            ("capital letters", None),
        ):
            self.assertEqual(styles.called(said), want, said)

    def test_what_the_model_is_told(self):
        self.assertEqual(styles.told("", ""), "", "nothing was chosen: as before")
        both = styles.told("ta-latn", "ta-latn")
        self.assertIn("Tanglish", both)
        self.assertIn("English letters", both)
        self.assertIn("anuppitten", both, "an example says more than a rule")
        apart = styles.told("en", "hi-latn")
        self.assertLess(apart.index("English"), apart.index("Hinglish"))
        self.assertIn("exact words", apart)
        self.assertNotIn("typ", styles.told("ta", "").partition(".")[2], "only the answers were chosen")
        self.assertIn("தமிழ்", styles.told("ta", ""))

    def test_the_list_begins_with_the_language_that_is_spoken(self):
        some = styles.choices("ta")
        self.assertEqual([code for code, _ in some[:4]], ["", "en", "ta-latn", "ta"])
        self.assertIn("hi-latn", [code for code, _ in some])
        self.assertEqual(len({code for code, _ in some}), len(some))
        self.assertEqual([code for code, _ in styles.choices("en")[:3]], ["", "en", "hi-latn"])


class Tone(unittest.TestCase):
    def test_what_the_model_is_told(self):
        self.assertEqual(styles.told("", "", ""), "", "the normal way needs no word")
        for key in styles.TONES:
            line = styles.told("", "", key)
            self.assertEqual(bool(line), bool(key))
            self.assertTrue(
                not key
                or "what you write to other people is not meant" in line
                and "what you do stays the same" in line,
                key,
            )
        self.assertLess(
            styles.told("ta-latn", "", "friendly").index("friend"),
            styles.told("ta-latn", "", "friendly").index("Tanglish"),
        )

    def test_in_their_own_words(self):
        line = styles.tone("own:  Call me boss,\nand “no” jokes ")
        self.assertIn('“Call me boss, and "no" jokes”', line)
        self.assertEqual(styles.tone("own:"), "")
        self.assertLess(len(styles.tone("own:" + "x" * 5000)), 700)
        self.assertEqual(styles.tone("nonsense"), "")


class Said(unittest.TestCase):
    def test_what_is_a_wish_for_good(self):
        for said, want in (
            ("reply to me in Tanglish", ("answers_in", "ta-latn")),
            ("answer me in hinglish", ("answers_in", "hi-latn")),
            ("always answer in English", ("answers_in", "en")),
            ("answer in Tamil from now on", ("answers_in", "ta")),
            ("type my messages in Tanglish", ("types_in", "ta-latn")),
            ("always type in Tanglish", ("types_in", "ta-latn")),
            ("write messages in hinglish from now on", ("types_in", "hi-latn")),
            ("answer me in my language", ("answers_in", "")),
            # these are about the chat in front, only this time
            ("reply in Tanglish", None),
            ("reply to him in Tanglish", None),
            ("type hello in Tamil", None),
            ("answer in Klingon from now on", None),
            ("write a mail in English", None),
            ("type in Tanglish", None),
        ):
            self.assertEqual(styles.wish(said), want, said)

    def test_a_tone(self):
        for said, want in (
            ("talk to me like a friend", "friendly"),
            ("be more friendly", "friendly"),
            ("Please be professional", "professional"),
            ("answer me in a formal tone", "professional"),
            ("keep your answers short", "short"),
            ("your answers are too long", "short"),
            ("Make your answers shorter please", "short"),
            ("be funny with me", "playful"),
            ("talk normally again", ""),
            ("use a friendly tone with me", "friendly"),
            ("from now on talk to me professionally", "professional"),
            ("speak to me in a friendly way", "friendly"),
        ):
            self.assertEqual(styles.wish(said), ("tone", want), said)
        for said in (
            "reply in a friendly tone",
            "write her a friendly message",
            "be quiet",
            "send a short answer",
            "talk to Asha",
            "make it shorter",
            "answer the call",
            "use a formal tone in the mail",
            "be careful",
            "talk to me about cars",
        ):
            self.assertIsNone(styles.wish(said), said)

    def test_the_setting_changes(self):
        said = []
        d = NS(
            s={},
            preview=None,
            own=NS(question=None),
            pending_q=None,
            plan=NS(asked=""),
            save=lambda: None,
            listener=NS(far=lambda: "", paid=False),
        )
        one = setup.Setup.__new__(setup.Setup)
        one.d, one.old, one.tell = d, None, lambda text, *_: said.append(text)
        changed = {}
        from unittest.mock import patch
        from ffdesk import settings

        with patch.object(settings, "update", lambda d, key, value: changed.__setitem__(key, value)):
            one.hear("Reply to me in Tanglish")
            one.hear("always type in Hinglish")
        self.assertEqual(changed, dict(answers_in="ta-latn", types_in="hi-latn"))
        self.assertIn("Tanglish", said[0])


if __name__ == "__main__":
    unittest.main()
