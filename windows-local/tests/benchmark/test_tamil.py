"""Tamil, and Tamil with English words in it: the commands that need no model, writing it down, and what has to stay on this PC.

python -B tests/benchmark/test_tamil.py
"""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ffdrive import dictate, indic_ear, launcher, local_ear, mind, spoken, tamil, tongues
from ffdrive.cloud import withheld

COMMANDS = [
    ("Notepad open பண்ணு", "open Notepad"),
    ("YouTube Music-ஐ open பண்ணுங்க.", "open YouTube Music"),
    ("YouTube திற", "open YouTube"),
    ("YouTube Music open பண்ணி ஒரு பாட்டு போடு", "open YouTube Music and play a song"),
    ("YouTube Music open பண்ணி Blinding Lights play பண்ணு", "open YouTube Music and play Blinding Lights"),
    ("Notepad open பண்ணி நான் சொல்றதை type பண்ணு", "open Notepad and type what i am saying"),
    ("Notepad open பண்ணி", "open Notepad and"),
    ("நிறுத்து", "stop"),
    ("Stop பண்ணு!", "stop"),
    ("கொஞ்சம் இரு", "wait"),
    ("சரி", "yes"),
    ("ஆமாம், பண்ணு", "yes"),
    ("வேண்டாம்", "no"),
    ("அனுப்பு", "yes send it"),
    ("அனுப்பாதே", "dont send it"),
    ("கீழே scroll பண்ணு", "scroll down"),
    ("மேலே போ", "scroll up"),
    ("sound கொஞ்சம் குறை", "volume down"),
    ("Volume கூட்டு", "volume up"),
    ("இதை close பண்ணு", "close this"),
    ("அடுத்த பாட்டு போடு", "next song"),
    ("பாட்டை நிறுத்து", "pause the music"),
    ("வணக்கம்-னு type பண்ணு", "type வணக்கம்"),
    ("dictation நிறுத்து", "stop dictation"),
    ("அதை அழி", "scratch that"),
    ("freefall, நிறுத்து", "stop"),
]
OTHERS = [
    "Notepad open பண்ணாதே",
    "YouTube open பண்ணிட்டியா",
    "இரண்டாவது பாட்டு போடு",
    "இந்த பாட்டு போடு",
    "சென்னையில் இன்று வானிலை எப்படி இருக்கு",
    "அவன் நேத்து ஊருக்கு போயிட்டான்",
    "Asha-க்கு message அனுப்பு",
    "Open Notepad",
    "நிறுத்தாதே",
    "சரி அதை விட்டுட்டு mail பாரு",
]


class Commands(unittest.TestCase):
    def test_commands(self):
        for said, want in COMMANDS:
            self.assertEqual(tamil.plain(said), want, said)

    def test_everything_else_stays_as_it_was_said(self):
        for said in OTHERS:
            self.assertEqual(tamil.plain(said), said)

    def test_the_fixed_rules_know_them(self):
        for said, where in (
            ("நிறுத்து", mind.STOP),
            ("Cancel பண்ணு", mind.STOP),
            ("ஒரு நிமிஷம் இரு", mind.HOLD),
            ("தொடரு", mind.GO),
            ("மறுபடியும் பண்ணு", mind.AGAIN),
        ):
            self.assertIn(mind.bare(said), where, said)
        self.assertTrue(all(mind.agreed(mind.bare(said)) for said in ("ஆமா", "சரி", "ஆமாம் அனுப்பு", "ஓகே")))
        self.assertTrue(all(mind.refused(mind.bare(said)) for said in ("இல்லை", "வேண்டாம்", "அனுப்ப வேண்டாம்")))
        for said, kind in (
            ("sound குறை", "volume"),
            ("undo பண்ணு", "press"),
            ("பாட்டை நிறுத்து", "media"),
            ("கீழே scroll பண்ணு", "run"),
            ("Notepad open பண்ணு", "run"),
        ):
            self.assertEqual([step.kind for step in mind.obvious(said) or ()], [kind], said)

    def test_letters_are_not_torn_apart(self):
        self.assertEqual(mind.bare("கடைக்குப் போகணும்."), "கடைக்குப் போகணும்")

    def test_opened_while_the_sentence_goes_on(self):
        with patch.object(launcher, "_start_apps", {}):
            for said, want in (
                ("YouTube Music open.", ""),
                ("YouTube Music open பண்ணி.", "youtube music"),
                ("YouTube Music open பண்ணி ஒரு.", "youtube music"),
                ("YouTube open பண்ணாதே", ""),
                ("YouTube open பண்ணிட்டியா", ""),
            ):
                self.assertEqual(mind.opening(said), want, said)
            self.assertTrue(mind.only_opens("YouTube open பண்ணு"))
            self.assertTrue(mind.FOLLOW.fullmatch(mind.after_opening("Notepad open பண்ணி நான் சொல்றத type பண்ணு")))

    def test_a_sentence_that_goes_on(self):
        self.assertTrue(local_ear.unfinished("Notepad open பண்ணி"))
        self.assertFalse(local_ear.unfinished("Notepad open பண்ணு"))


# What is said, and the English command. None: it stays as it was said, for the model
TONGUES = [
    ("Notepad open करो", "open Notepad"),
    ("YouTube खोलो", "open YouTube"),
    ("YouTube Music open करके एक गाना चलाओ", "open YouTube Music and play a song"),
    ("Notepad open करो और मैं जो बोल रहा हूँ वो type करो", "open Notepad and type what i am saying"),
    ("रुको।", "stop"),
    ("एक मिनट रुको", "wait"),
    ("हाँ, भेज दो", "yes send it"),
    ("ठीक है", "yes"),
    ("नहीं", "no"),
    ("आवाज़ थोड़ा कम करो", "volume down"),
    ("नीचे scroll करो", "scroll down"),
    ("इसे बंद करो", "close this"),
    ("गाना बंद करो", "pause the music"),
    ("undo कर दो", "undo"),
    ("मेरे लिए Delhi का मौसम बताओ", None),
    ("YouTube मत खोलो", None),
    ("YouTube open मत करो", None),
    ("Notepad open చేయి", "open Notepad"),
    ("YouTube Music open చేసి ఒక పాట పెట్టు", "open YouTube Music and play a song"),
    ("ఆపు", "stop"),
    ("సరే", "yes"),
    ("వద్దు", "no"),
    ("కిందకి scroll చేయి", "scroll down"),
    ("Notepad open చేసి నేను చెప్పేది type చేయి", "open Notepad and type what i am saying"),
    ("YouTube open చేయకు", None),
    ("ఇప్పుడు టైం ఎంత", None),
    ("Notepad open ಮಾಡಿ", "open Notepad"),
    ("YouTube open ಮಾಡಿ ಒಂದು ಹಾಡು ಹಾಕಿ", "open YouTube and play a song"),
    ("ನಿಲ್ಲಿಸಿ", "stop"),
    ("ಬೇಡ", "no"),
    ("YouTube open ಮಾಡಬೇಡಿ", None),
    ("YouTube open ചെയ്യൂ", "open YouTube"),
    ("നിർത്തൂ", "stop"),
    ("ശരി", "yes"),
    ("വേണ്ട", "no"),
    ("YouTube open ചെയ്ത് ഒരു പാട്ട് വെക്കൂ", "open YouTube and play a song"),
    ("YouTube open ചെയ്യരുത്", None),
    ("YouTube open করো", "open YouTube"),
    ("YouTube open করে দাও", "open YouTube"),
    ("YouTube open করে একটা গান চালাও", "open YouTube and play a song"),
    ("থামো", "stop"),
    ("হ্যাঁ", "yes"),
    ("না", "no"),
    ("YouTube open করো না", None),
    ("YouTube open कर", "open YouTube"),
    ("थांब", "stop"),
    ("नको", "no"),
    ("YouTube open करून एक गाणं लाव", "open YouTube and play a song"),
    ("YouTube ખોલો", "open YouTube"),
    ("બંધ કરો", "stop"),
    ("હા", "yes"),
    ("YouTube ਖੋਲ੍ਹੋ", "open YouTube"),
    ("ਰੁਕੋ", "stop"),
    ("ਨਹੀਂ", "no"),
    ("YouTube کھولو", "open YouTube"),
    ("رکو", "stop"),
    ("ہاں", "yes"),
    ("نہیں۔", "no"),
    ("YouTube open କର", "open YouTube"),
    ("ବନ୍ଦ କର", "stop"),
    ("YouTube open কৰক", "open YouTube"),
    ("নালাগে", "no"),
    ("YouTube खोल्नुहोस्", "open YouTube"),
    ("रोक", "stop"),
    ("हुन्छ", "yes"),
    ("Notepad open பண்ணு", "open Notepad"),
    ("Open Notepad", None),
    ("volume up करो", "volume up"),
    ("Blinding Lights चलाओ", "play Blinding Lights"),
    ("दूसरा गाना चलाओ", None),
]
SECRETS = [
    ("मेरा password है tiger77", "tiger77"),
    ("मेरा password tiger है", "tiger"),
    ("password tiger77 डालो", "tiger77"),
    ("OTP 482913 है", "482913"),
    ("నా password tiger77", "tiger77"),
    ("ನನ್ನ password tiger77", "tiger77"),
    ("എന്റെ password tiger77 ആണ്", "tiger77"),
    ("আমার password হলো tiger77", "tiger77"),
    ("माझा password tiger77 आहे", "tiger77"),
    ("મારો password tiger77 છે", "tiger77"),
    ("ਮੇਰਾ password tiger77 ਹੈ", "tiger77"),
    ("میرا password tiger77 ہے", "tiger77"),
    ("मेरा password है हाथी", "हाथी"),
    ("password reset करो", None),
    ("मेरा password क्या है", None),
    ("मैं password भूल गया", None),
    ("gmail password change करना है", None),
    ("Notepad खोलो", None),
]


class Tongues(unittest.TestCase):
    """The other languages of India."""

    def test_commands(self):
        for said, want in TONGUES:
            self.assertEqual(tongues.plain(said), want or said, said)

    def test_secrets_stay_here(self):
        for said, want in SECRETS:
            kept = tongues.secret(said)
            if want is None:
                self.assertEqual(kept, said)
            else:
                self.assertEqual(
                    (spoken.told(kept).text, bool(withheld(kept) or spoken.secret(kept))), (want, True), said
                )

    def test_ordinary_words_are_no_secret(self):
        for said in (
            "मुझे कल सुबह जल्दी उठना है",
            "ఈ రోజు వాతావరణం ఎలా ఉంది",
            "ಇವತ್ತು ಹವಾಮಾನ ಹೇಗಿದೆ",
            "ഇന്നത്തെ കാലാവസ്ഥ എങ്ങനെയുണ്ട്",
            "আজকের আবহাওয়া কেমন",
            "आज हवामान कसं आहे",
            "આજે હવામાન કેવું છે",
            "ਅੱਜ ਮੌਸਮ ਕਿਵੇਂ ਹੈ",
            "آج موسم کیسا ہے",
            "ଆଜି ପାଗ କେମିତି ଅଛି",
            "আজিৰ বতৰ কেনেকুৱা",
            "आजको मौसम कस्तो छ",
            "ᱱᱟᱣᱟ ᱠᱟᱛᱷᱟ",
            "ꯍꯧꯖꯤꯛ ꯀꯔꯤ ꯇꯧꯔꯤ",
        ):
            self.assertEqual((withheld(said), withheld(said, "Notepad"), spoken.secret(said)), ("", "", False), said)
            self.assertEqual(mind.bare(said).replace(" ", ""), said.replace(" ", ""), "no sign is lost")

    def test_the_fixed_rules_know_them(self):
        for said in (
            "रुको",
            "ఆపు",
            "ನಿಲ್ಲಿಸಿ",
            "നിർത്തൂ",
            "থামো",
            "थांबा",
            "બંધ કરો",
            "ਰੁਕੋ",
            "رکو",
            "ବନ୍ଦ କର",
            "বন্ধ কৰক",
            "बन्द गर",
        ):
            self.assertIn(mind.bare(said), mind.STOP, said)
        with patch.object(launcher, "_start_apps", {}):
            self.assertEqual(mind.opening("YouTube Music open करके एक."), "youtube music")
            self.assertEqual(mind.opening("YouTube मत खोलो", True), "")
            self.assertEqual(mind.opening("YouTube open করে দা"), "youtube")

    def test_names_of_languages(self):
        self.assertEqual(
            [tongues.called(one) for one in ("Hindi", "हिन्दी", "telugu", "English", "Klingon")],
            ["hi", "hi", "te", "en", ""],
        )
        self.assertEqual(
            [tongues.code(one) for one in ("english", "tamil", "hi", None, "xx")], ["en", "ta", "hi", "en", "en"]
        )
        self.assertEqual(len(tongues.LANGUAGES), 27)


class Written(unittest.TestCase):
    def test_what_is_written_down(self):
        for before, heard, want in (
            ("", "நான் நாளைக்கு office-க்கு வரேன்.", "நான் நாளைக்கு office-க்கு வரேன்."),
            ("வணக்கம்", "எப்படி இருக்கீங்க?", " எப்படி இருக்கீங்க?"),
            ("", "பால் அடுத்த வரி முட்டை", "பால்\nமுட்டை"),
            ("", "அன்புள்ள ஆஷா கமா புதிய வரி நலமா", "அன்புள்ள ஆஷா,\nநலமா"),
        ):
            self.assertEqual(dictate.written(heard, before), want)

    def test_words_are_found_again(self):
        text = "நான் நாளைக்கு வரேன்"
        self.assertEqual([text[a:b] for a, b in dictate.find(text, "நாளைக்கு")], ["நாளைக்கு"])

    def test_ordinary_tamil_is_no_secret(self):
        for said in (
            "நிறுத்து",
            "சென்னையில் இன்று வானிலை எப்படி இருக்கு",
            "நான் நாளைக்கு office-க்கு வரேன்",
            "Major shift 1 கொண்டு வந்தோம்",
            "YouTube Music open பண்ணி ஒரு பாட்டு போடு",
            "நீ ஒரு பை தா",
        ):
            self.assertEqual(
                (withheld(said), withheld(said, "Notepad open பண்ணு"), spoken.secret(said)), ("", "", False), said
            )

    def test_passwords_stay_here(self):
        for said, what, text in (
            ("என் password tiger77", "password", "tiger77"),
            ("என்னோட password வந்து tiger77.", "password", "tiger77"),
            ("password tiger77 போடு", "password", "tiger77"),
            ("என் OTP 482913", "code", "482913"),
            ("OTP என்னன்னா 482 913", "code", "482913"),
            ("என் gmail password வந்து blue sky 42-ன்னு type பண்ணு", "password", "bluesky42"),
            ("என் PIN 4821", "pin", "4821"),
            ("அப்புறம் இங்க என் password வந்து tiger77", "password", "tiger77"),
            ("இந்த page-ல என்னோட password tiger77", "password", "tiger77"),
            ("என்னோட password வந்து யானை", "password", "யானை"),
        ):
            kept = tamil.secret(said)
            self.assertTrue(withheld(kept) or spoken.secret(kept), (said, kept))
            told = spoken.told(kept)
            self.assertEqual((told.what, told.text), (what, text), said)
        for said in (
            "என் password மறந்துட்டேன்",
            "password reset பண்ணு",
            "password மாத்தணும்",
            "என் password என்ன",
            "code எழுது",
            "Notepad open பண்ணு",
        ):
            self.assertEqual(tamil.secret(said), said)


class LongOnes(unittest.TestCase):
    """Who says something long in Tamil makes pauses to think. The verb comes last, so before it everybody can tell that there is more."""

    def test_a_pause_is_only_a_pause(self):
        from ffdrive.local_ear import unfinished

        for text in (
            "என்னோட WhatsApp chat போய் Asha-க்கு",
            "அவ படம் பார்த்துட்டு இருக்கா அதுக்கு வந்து",
            "happy birthday அப்படின்னு",
            "எப்படி desktop-இல்",
            "அந்த folder-ஐ",
            "Notepad open பண்ணிட்டு",
            "அவள் வந்து பார்த்துட்டு",
        ):
            self.assertTrue(unfinished(text), text)
        for text in (
            "Asha-க்கு Hi அப்படின்னு message பண்ணு",
            "எப்போ free ஆவ அப்படின்னு கேளு",
            "அதை காட்டு",
            "இந்த பாட்டை நிறுத்து",
            "wallpaper மாத்து",
            "WhatsApp போ",
            "open Notepad",
            "நான் சாப்பிட்டேன்",
            "எப்படி colors மாத்துறது?",
        ):
            self.assertFalse(unfinished(text), text)

    def test_more_verbs_are_wishes(self):
        for text in ("அவகிட்ட கேளு", "அதை காமி", "ஒரு பூ வரை", "wallpaper மாத்து"):
            self.assertTrue(tamil.WANTS.search(text), text)


class Ear(unittest.TestCase):
    def ear(self, *texts):
        """The ear with a stand-in for the model."""
        one = object.__new__(indic_ear.Indic)
        one.words, one.language, left, one.heard = "", "ta", list(texts), []
        one.ask = lambda sound: (one.heard.append(len(sound)), left.pop(0))[1]
        return one

    def test_nobody_spoke(self):
        for noise in ("ம்", "ஹ்ம்.", "", "ம் ம்", "Hmm."):
            self.assertEqual(self.ear(noise).read(bytes(64000)), ("", 0.0), noise)

    def test_what_noise_is_in_the_other_languages(self):
        for language, noise in (("hi", "REDACTED"), ("te", "[REDACTED]."), ("gu", "100%"), ("kn", "10000")):
            one = self.ear(noise)
            one.language = language
            self.assertEqual(one.read(bytes(64000)), ("", 0.0), noise)
        one = self.ear("100%")
        self.assertEqual(one.read(bytes(64000))[0], "100%", "in Tamil somebody has said that")

    def test_names_as_they_are_written(self):
        with patch.object(launcher, "_start_apps", {}):
            self.assertEqual(self.ear("Open Spatify.").read(bytes(64000))[0], "Open Spotify.")
            self.assertEqual(self.ear("Spatify open பண்ணு").read(bytes(64000))[0], "Spotify open பண்ணு")
            self.assertEqual(self.ear("free fall, நிறுத்து").read(bytes(64000))[0], "Freefall, நிறுத்து")
            self.assertEqual(
                self.ear("Mira Shah-க்கு message அனுப்பு").read(bytes(64000), ["Settings", "Asha Rao"])[0],
                "Mira Shah-க்கு message அனுப்பு",
            )
            self.assertEqual(
                self.ear("Coper Moon play பண்ணு").read(bytes(64000), ["Copper Moon", "Silver Lines"])[0],
                "Copper Moon play பண்ணு",
            )

    def test_everyday_words_never_turn_into_a_name(self):
        shown = ["Mani", "Asha Rao", "Marc", "Tim Hill", "Mira", "Meera Shah", "Add to cart", "Ian"]
        for text in (
            "By the way, how many days does February have?",
            "Save it as a draft.",
            "Mark it as done.",
            "Add Priya to the studio team.",
            "Skip the ad.",
            "Open the chat with Meera Shah.",
        ):
            self.assertEqual(indic_ear.named(text, shown), text)
        for heard, meant in (
            ("open many", "open Mani"),
            ("open the chat with mark", "open the chat with Marc"),
            ("open Ashurao", "open Asha Rao"),
        ):
            self.assertEqual(indic_ear.named(heard, shown), meant)

    def test_english_is_written_as_english(self):
        for heard, right in (
            ("let s make it friday instead", "Let's make it friday instead."),
            ("tell her that i am on my way", "Tell her that I am on my way."),
            ("don t archive it i still need it", "Don't archive it I still need it."),
            ("what is the weather today", "What is the weather today?"),
            ("do it again", "Do it again."),
            ("how to cook rice", "How to cook rice."),
            ("when you are done close it", "When you are done close it."),
            ("is it raining", "Is it raining?"),
            ("asha@example.com", "asha@example.com"),
            ("Open github.com/asha", "Open github.com/asha"),
            ("4279", "4279"),
            ("Yes.", "Yes."),
        ):
            self.assertEqual(indic_ear.written(heard, True), right)
        self.assertEqual(indic_ear.written("i ll come, நாளைக்கு பார்க்கலாம்", True), "I'll come, நாளைக்கு பார்க்கலாம்")
        one = self.ear("open notepad")
        self.assertEqual(one.read(bytes(64000))[0], "open notepad", "it may be a part of a Tamil sentence")
        one = self.ear("t i g e r")
        one.language, one.asked = "en", lambda: True
        self.assertEqual(one.read(bytes(320000))[0], "t i g e r", "the letters of a password stay as they were said")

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
