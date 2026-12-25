"""Tamil, and Tamil with English words in it: the commands that need no model, writing it down, and what has to stay on this PC.

  python -B tests/benchmark/test_tamil.py
"""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ffdrive import dictate, indic_ear, launcher, local_ear, mind, spoken, tamil
from ffdrive.cloud import withheld

COMMANDS = [("Notepad open பண்ணு", "open Notepad"), ("YouTube Music-ஐ open பண்ணுங்க.", "open YouTube Music"), ("YouTube திற", "open YouTube"), ("YouTube Music open பண்ணி ஒரு பாட்டு போடு", "open YouTube Music and play a song"),
            ("YouTube Music open பண்ணி Blinding Lights play பண்ணு", "open YouTube Music and play Blinding Lights"), ("Notepad open பண்ணி நான் சொல்றதை type பண்ணு", "open Notepad and type what i am saying"),
            ("Notepad open பண்ணி", "open Notepad and"), ("நிறுத்து", "stop"), ("Stop பண்ணு!", "stop"), ("கொஞ்சம் இரு", "wait"), ("சரி", "yes"), ("ஆமாம், பண்ணு", "yes"), ("வேண்டாம்", "no"), ("அனுப்பு", "yes send it"),
            ("அனுப்பாதே", "dont send it"), ("கீழே scroll பண்ணு", "scroll down"), ("மேலே போ", "scroll up"), ("sound கொஞ்சம் குறை", "volume down"), ("Volume கூட்டு", "volume up"), ("இதை close பண்ணு", "close this"),
            ("அடுத்த பாட்டு போடு", "next song"), ("பாட்டை நிறுத்து", "pause the music"), ("வணக்கம்-னு type பண்ணு", "type வணக்கம்"), ("dictation நிறுத்து", "stop dictation"), ("அதை அழி", "scratch that"), ("freefall, நிறுத்து", "stop")]
OTHERS = ["Notepad open பண்ணாதே", "YouTube open பண்ணிட்டியா", "இரண்டாவது பாட்டு போடு", "இந்த பாட்டு போடு", "சென்னையில் இன்று வானிலை எப்படி இருக்கு", "அவன் நேத்து ஊருக்கு போயிட்டான்", "Asha-க்கு message அனுப்பு", "Open Notepad", "நிறுத்தாதே", "சரி அதை விட்டுட்டு mail பாரு"]


class Commands(unittest.TestCase):
    def test_commands(self):
        for said, want in COMMANDS:
            self.assertEqual(tamil.plain(said), want, said)

    def test_everything_else_stays_as_it_was_said(self):
        for said in OTHERS:
            self.assertEqual(tamil.plain(said), said)

    def test_the_fixed_rules_know_them(self):
        for said, where in (("நிறுத்து", mind.STOP), ("Cancel பண்ணு", mind.STOP), ("ஒரு நிமிஷம் இரு", mind.HOLD), ("தொடரு", mind.GO), ("மறுபடியும் பண்ணு", mind.AGAIN)):
            self.assertIn(mind.bare(said), where, said)
        self.assertTrue(all(mind.agreed(mind.bare(said)) for said in ("ஆமா", "சரி", "ஆமாம் அனுப்பு", "ஓகே")))
        self.assertTrue(all(mind.refused(mind.bare(said)) for said in ("இல்லை", "வேண்டாம்", "அனுப்ப வேண்டாம்")))
        for said, kind in (("sound குறை", "volume"), ("undo பண்ணு", "press"), ("பாட்டை நிறுத்து", "media"), ("கீழே scroll பண்ணு", "run"), ("Notepad open பண்ணு", "run")):
            self.assertEqual([step.kind for step in mind.obvious(said) or ()], [kind], said)

    def test_letters_are_not_torn_apart(self):
        self.assertEqual(mind.bare("கடைக்குப் போகணும்."), "கடைக்குப் போகணும்")

    def test_opened_while_the_sentence_goes_on(self):
        with patch.object(launcher, "_start_apps", {}):
            for said, want in (("YouTube Music open.", ""), ("YouTube Music open பண்ணி.", "youtube music"), ("YouTube Music open பண்ணி ஒரு.", "youtube music"), ("YouTube open பண்ணாதே", ""), ("YouTube open பண்ணிட்டியா", "")):
                self.assertEqual(mind.opening(said), want, said)
            self.assertTrue(mind.only_opens("YouTube open பண்ணு"))
            self.assertTrue(mind.FOLLOW.fullmatch(mind.after_opening("Notepad open பண்ணி நான் சொல்றத type பண்ணு")))

    def test_a_sentence_that_goes_on(self):
        self.assertTrue(local_ear.unfinished("Notepad open பண்ணி"))
        self.assertFalse(local_ear.unfinished("Notepad open பண்ணு"))


class Written(unittest.TestCase):
    def test_what_is_written_down(self):
        for before, heard, want in (("", "நான் நாளைக்கு office-க்கு வரேன்.", "நான் நாளைக்கு office-க்கு வரேன்."), ("வணக்கம்", "எப்படி இருக்கீங்க?", " எப்படி இருக்கீங்க?"),
                                    ("", "பால் அடுத்த வரி முட்டை", "பால்\nமுட்டை"), ("", "அன்புள்ள ஆஷா கமா புதிய வரி நலமா", "அன்புள்ள ஆஷா,\nநலமா")):
            self.assertEqual(dictate.written(heard, before), want)

    def test_words_are_found_again(self):
        text = "நான் நாளைக்கு வரேன்"
        self.assertEqual([text[a:b] for a, b in dictate.find(text, "நாளைக்கு")], ["நாளைக்கு"])

    def test_passwords_stay_here(self):
        for said, what, text in (("என் password tiger77", "password", "tiger77"), ("என்னோட password வந்து tiger77.", "password", "tiger77"), ("password tiger77 போடு", "password", "tiger77"), ("என் OTP 482913", "code", "482913"),
                                 ("OTP என்னன்னா 482 913", "code", "482913"), ("என் gmail password வந்து blue sky 42-ன்னு type பண்ணு", "password", "bluesky42"), ("என் PIN 4821", "pin", "4821"), ("என்னோட password வந்து யானை", "password", "யானை")):
            kept = tamil.secret(said)
            self.assertTrue(withheld(kept) or spoken.secret(kept), (said, kept))
            told = spoken.told(kept)
            self.assertEqual((told.what, told.text), (what, text), said)
        for said in ("என் password மறந்துட்டேன்", "password reset பண்ணு", "password மாத்தணும்", "என் password என்ன", "code எழுது", "Notepad open பண்ணு"):
            self.assertEqual(tamil.secret(said), said)


class Ear(unittest.TestCase):
    def ear(self, *texts):
        """The ear with a stand-in for the model."""
        one = object.__new__(indic_ear.Indic)
        one.words, left, one.heard = "", list(texts), []
        one.ask = lambda sound: (one.heard.append(len(sound)), left.pop(0))[1]
        return one

    def test_nobody_spoke(self):
        for noise in ("ம்", "ஹ்ம்.", "", "ம் ம்", "Hmm."):
            self.assertEqual(self.ear(noise).read(bytes(64000)), ("", 0.0), noise)

    def test_names_as_they_are_written(self):
        with patch.object(launcher, "_start_apps", {}):
            self.assertEqual(self.ear("Open Spatify.").read(bytes(64000))[0], "Open Spotify.")
            self.assertEqual(self.ear("Spatify open பண்ணு").read(bytes(64000))[0], "Spotify open பண்ணு")
            self.assertEqual(self.ear("free fall, நிறுத்து").read(bytes(64000))[0], "Freefall, நிறுத்து")
            self.assertEqual(self.ear("Mira Shah-க்கு message அனுப்பு").read(bytes(64000), ["Settings", "Asha Rao"])[0], "Mira Shah-க்கு message அனுப்பு")
            self.assertEqual(self.ear("Coper Moon play பண்ணு").read(bytes(64000), ["Copper Moon", "Silver Lines"])[0], "Copper Moon play பண்ணு")

    def test_a_secret_is_known_by_its_tamil_name(self):
        self.assertIn("password", self.ear("என் கடவுச்சொல் tiger77").read(bytes(64000))[0])

    def test_short_and_long_sound(self):
        one = self.ear("நிறுத்து")
        one.read(bytes(6400))
        self.assertEqual(one.heard, [16000], "a very short one gets silence behind it")
        one = self.ear("ஒன்று", "இரண்டு")
        self.assertEqual(one.read(bytes(32000 * 40))[0], "ஒன்று இரண்டு")
        self.assertTrue(all(n <= 28 * 16000 for n in one.heard))


if __name__ == "__main__":
    unittest.main()
