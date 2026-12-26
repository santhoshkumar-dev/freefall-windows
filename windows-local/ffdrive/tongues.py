"""The languages that can be spoken, each mixed with English as people do, and the few commands in them that need no model.

"Notepad open करो" and "YouTube తెరువు" become the English commands that the fixed rules know. Everything else is understood by the model, which gets
the user's own words. Which language is chosen does not matter here: the words themselves tell. Tamil has a file of its own (tamil.py).
"""

from __future__ import annotations

import re
import unicodedata

from . import tamil

# code: (its name, how its speakers write it). They all share one ear (indic_ear.py).
LANGUAGES = {
    "en": ("English", "English"),
    "ta": ("Tamil", "தமிழ்"),
    "hi": ("Hindi", "हिन्दी"),
    "te": ("Telugu", "తెలుగు"),
    "kn": ("Kannada", "ಕನ್ನಡ"),
    "ml": ("Malayalam", "മലയാളം"),
    "bn": ("Bengali", "বাংলা"),
    "mr": ("Marathi", "मराठी"),
    "gu": ("Gujarati", "ગુજરાતી"),
    "pa": ("Punjabi", "ਪੰਜਾਬੀ"),
    "ur": ("Urdu", "اردو"),
    "or": ("Odia", "ଓଡ଼ିଆ"),
    "as": ("Assamese", "অসমীয়া"),
    "ne": ("Nepali", "नेपाली"),
    "bho": ("Bhojpuri", "भोजपुरी"),
    "mai": ("Maithili", "मैथिली"),
    "hne": ("Chhattisgarhi", "छत्तीसगढ़ी"),
    "bgc": ("Haryanvi", "हरियाणवी"),
    "kok": ("Konkani", "कोंकणी"),
    "sd": ("Sindhi", "سنڌي"),
    "ks": ("Kashmiri", "کٲشُر"),
    "doi": ("Dogri", "डोगरी"),
    "sa": ("Sanskrit", "संस्कृतम्"),
    "mni": ("Manipuri", "ꯃꯩꯇꯩꯂꯣꯟ"),
    "sat": ("Santali", "ᱥᱟᱱᱛᱟᱲᱤ"),
    "brx": ("Bodo", "बर'"),
    "bhb": ("Bhili", "भीली"),
}
# The letters of these languages with the signs that stand on them. For Python many of the signs are no part of a word.
LETTERS = "\u0600-\u060b\u060e-\u061a\u0620-\u06d3\u06d5-\u06ff\u0750-\u077f\u0900-\u0963\u0966-\u0dff\u1c50-\u1c7d\uaae0-\uaaef\uaaf2-\uaaff\uabc0-\uabea\uabec-\uabff"
OTHER = re.compile(f"[{LETTERS}]")
STOPS = "।॥۔؟،॰᱾᱿꯫"  # what ends a sentence there
END = rf"(?=$|[\s,.!?{STOPS}])"


def code(setting):
    """The language of a setting, which was "english" or "tamil" at first."""
    return (
        {"english": "en", "tamil": "ta"}.get(setting, setting)
        if {"english": "en", "tamil": "ta"}.get(setting, setting) in LANGUAGES
        else "en"
    )


def called(words):
    """The language that somebody names: "Hindi", "हिन्दी". "" for anything else."""
    words = _key(words).casefold()
    return next(
        (one for one, names in LANGUAGES.items() if words in (names[0].casefold(), _key(names[1]).casefold())), ""
    )


def _key(text):
    """For comparing: one way to write each letter, without the dot below that many leave out."""
    return re.sub(
        "[\u093c\u200c\u200d]",
        "",
        unicodedata.normalize("NFC", unicodedata.normalize("NFD", text).replace("\u093c", "")),
    )


def _words(text):
    """A list of phrases, divided by "|", as one pattern. Longer ones first."""
    return (
        "(?:"
        + "|".join(
            sorted(
                (re.escape(_key(one.strip())).replace(r"\ ", r"\s+") for one in text.split("|") if one.strip()),
                key=len,
                reverse=True,
            )
        )
        + ")"
    )


DO = _words(
    "करो|करें|करे|कर दो|करदो|कर दे|कर दीजिए|कीजिए|कीजिये|करिए|करना|कर|చేయి|చెయ్యి|చేయండి|చెయ్యండి|చెయ్|చేయ్|చేసేయ్|చేసేయి|చేసేయండి|ಮಾಡು|ಮಾಡಿ|ಮಾಡಿರಿ|ಮಾಡಿಬಿಡು|ಮಾಡಿಬಿಡಿ|"
    "ചെയ്യൂ|ചെയ്യ്|ചെയ്യുക|ചെയ്യണം|ചെയ്യു|করো|করুন|কর|করে দাও|করে দিন|করে দে|करा|करून दे|करून द्या|કરો|કર|કરી દો|કરી આપો|કરજો|ਕਰੋ|ਕਰ|ਕਰ ਦਿਓ|ਕਰ ਦੇ|ਕਰ ਦੋ|کرو|کریں|کر دو|کر دیں|کیجیے|کرنا|"
    "କର|କରନ୍ତୁ|କରିଦିଅ|କରି ଦିଅ|କରିଦିଅନ୍ତୁ|কৰক|কৰা|কৰি দিয়া|কৰি দিয়ক|गर|गर्नुहोस्|गर्नुस्|गरिदेऊ|गर्नू"
)
DID = _words("करके|कर के|करकर|చేసి|ಮಾಡಿ|ചെയ്ത്|ചെയ്തിട്ട്|করে|করেই|करून|કરીને|કરી ને|ਕਰਕੇ|ਕਰ ਕੇ|کرکے|کر کے|କରି|କରିକି|কৰি|गरेर")
GIVES = _words("দাও|দিন|দে|দিও|दे|द्या|ଦିଅ|ଦିଅନ୍ତୁ|দিয়া|দিয়ক|દો|આપો|ਦਿਓ|ਦੇ|दो|दीजिए|دو|دیں")  # “করে দাও” is still “do it”
OPENS = _words(
    "खोलो|खोलें|खोले|खोल दो|खोलिए|खोल|తెరువు|తెరవండి|తెరవు|ತೆರೆ|ತೆರೆಯಿರಿ|ತೆಗೆ|ತೆರೆಯಿ|തുറക്കൂ|തുറക്ക്|തുറക്കുക|খোলো|খুলুন|খোল|খুলে দাও|उघड|उघडा|ખોલો|ખોલ|ਖੋਲ੍ਹੋ|ਖੋਲੋ|ਖੋਲ੍ਹ|ਖੋਲ|کھولو|کھولیں|کھول دو|ଖୋଲ|ଖୋଲନ୍ତୁ|খোলক|খোলা|खोल्नुहोस्|खोल्नुस्"
)
OPENED = _words("खोलकर|खोल कर|खोलके|खोल के|తెరిచి|ತೆರೆದು|തുറന്ന്|খুলে|उघडून|ખોલીને|ਖੋਲ੍ਹ ਕੇ|ਖੋਲ ਕੇ|کھول کر|खोलेर|খুলি|ଖୋଲି")
OBJECT = r"(?:[-\s]?" + _words("को|ని|ను|ಅನ್ನು|ನ್ನು|ನ|നെ|എ|টা|টি|ला|ને|ਨੂੰ|کو|କୁ|ଟା|খন|টো|लाई") + ")?"
AND = _words(
    "और|फिर|और फिर|ఆ తర్వాత|తర్వాత|మరియు|ಮತ್ತು|ಆಮೇಲೆ|ನಂತರ|പിന്നെ|എന്നിട്ട്|আর|এবং|তারপর|आणि|मग|અને|પછી|ਅਤੇ|ਤੇ|ਫਿਰ|اور|پھر|ଓ|ଏବଂ|ତାପରେ|আৰু|তাৰপিছত|र|अनि|and|then|and then"
)
THIS = _words(
    "इसे|इसको|इस|यह|ये|దీన్ని|దీనిని|ఇది|ಇದನ್ನು|ಇದು|ഇത്|ഇതിനെ|এটা|এটি|এটাকে|हे|याला|આ|આને|ਇਸਨੂੰ|ਇਸ ਨੂੰ|ਇਹ|اسے|اس کو|یہ|ଏହାକୁ|ଏଇଟା|এইটো|এইখন|यो|यसलाई|this|this window|यह window|इस window को"
)
YES = _words(
    "हाँ|हां|जी|जी हाँ|जी हां|ठीक है|बिल्कुल|सही है|అవును|సరే|ఔను|అలాగే|ಹೌದು|ಸರಿ|ಆಯ್ತು|അതെ|ശരി|ആയിക്കോട്ടെ|হ্যাঁ|হ্যা|ঠিক আছে|हो|होय|ठीक आहे|बरं|હા|હાં|ઠીક છે|બરાબર|ਹਾਂ|ਹਾਂ ਜੀ|ਠੀਕ ਹੈ|ہاں|جی ہاں|جی|ٹھیک ہے|ହଁ|ଠିକ୍ ଅଛି|ଠିକ ଅଛି|হয়|हुन्छ|ठीक छ|हजुर"
)
SOUND = _words("volume|sound|the volume|आवाज़|आवाज|వాల్యూమ్|సౌండ్|శబ్దం|ಧ್ವನಿ|ಸೌಂಡ್|ശബ്ദം|আওয়াজ|সাউন্ড|અવાજ|ਆਵਾਜ਼|آواز|ଶବ୍ଦ|শব্দ")
SONG = _words("गाना|गाने|गीत|పాట|పాటలు|ಹಾಡು|പാട്ട്|গান|गाणं|गाणे|गाणी|ગીત|ગીતો|ਗਾਣਾ|ਗੀਤ|گانا|گانے|ଗୀତ|song|songs|music|म्यूजिक")
ONE = _words(
    "एक|कोई|कोई भी|कोई अच्छा|एक अच्छा|ఒక|ఏదైనా|ఏదైనా ఒక|ಒಂದು|ಯಾವುದಾದರೂ|ഒരു|ഏതെങ്കിലും|একটা|কোনো|কোনো একটা|एखादं|कोणतंही|એક|કોઈ|ਇੱਕ|ਕੋਈ|ایک|کوئی|ଗୋଟେ|ଗୋଟିଏ|এটা|एउटा|कुनै|a|any|some"
)
PLAYS = (
    "(?:"
    + _words(
        "चलाओ|चला दो|बजाओ|बजा दो|लगाओ|लगा दो|పెట్టు|పెట్టండి|వేయి|వెయ్యి|ಹಾಕು|ಹಾಕಿ|വെക്കൂ|വയ്ക്കൂ|വെക്ക്|ഇടൂ|ഇട്|চালাও|বাজাও|চালান|लाव|लावा|वाजव|वाजवा|વગાડો|ચલાવો|ਚਲਾਓ|ਲਗਾਓ|ਵਜਾਓ|چلاؤ|بجاؤ|لگاؤ|ବଜାଅ|ଚଲାଅ|বজাওক|বজোৱা|बजाऊ|बजाउनुहोस्"
    )
    + rf"|play {DO})"
)
WRITES = (
    "(?:"
    + _words(
        "लिखो|लिखिए|लिखें|लिखते जाओ|लिख|రాయి|రాయండి|ಬರೆ|ಬರೆಯಿರಿ|ಬರಿ|എഴുതൂ|എഴുതുക|എഴുത്|লেখো|লিখো|লিখুন|लिही|लिहा|લખો|લખ|ਲਿਖੋ|لکھو|لکھیں|ଲେଖ|ଲେଖନ୍ତୁ|লিখক|लेख|लेख्नुहोस्"
    )
    + rf"|(?:type|write|note) {DO})"
)
SAYING = _words(
    "मैं जो बोल रहा हूँ|मैं जो बोल रही हूँ|जो मैं बोल रहा हूँ|जो मैं बोल रही हूँ|मैं जो बोलूँ|मैं जो बोलूं|जो मैं बोलूँ|जो मैं बोलूं|मैं जो भी बोलूँ|मैं जो भी बोलूं|मैं जो कह रहा हूँ|मैं जो कह रही हूँ|जो मैं कह रहा हूँ|जो मैं कहूँ|मैं जो कहूँ|जो बोल रहा हूँ|जो बोलूं|"
    "నేను చెప్పేది|నేను చెప్పేదంతా|నేను చెప్తున్నది|నేను చెప్పింది|నేను మాట్లాడేది|ನಾನು ಹೇಳುವುದನ್ನು|ನಾನು ಹೇಳೋದನ್ನ|ನಾನು ಹೇಳೋದನ್ನು|ನಾನು ಹೇಳೋದು|ನಾನು ಮಾತಾಡೋದನ್ನ|ഞാൻ പറയുന്നത്|ഞാന്‍ പറയുന്നത്|ഞാൻ പറയുന്നതൊക്കെ|"
    "আমি যা বলছি|আমি যা বলি|আমি যা বলব|मी जे बोलतोय|मी जे बोलतेय|मी बोलतोय ते|मी बोलतेय ते|मी जे बोलतो|मी जे सांगतो|હું જે બોલું|હું જે બોલું છું|હું જે કહું|હું બોલું|ਮੈਂ ਜੋ ਬੋਲ ਰਿਹਾ ਹਾਂ|ਮੈਂ ਜੋ ਬੋਲ ਰਹੀ ਹਾਂ|ਜੋ ਮੈਂ ਬੋਲਾਂ|ਮੈਂ ਜੋ ਬੋਲਾਂ|"
    "میں جو بول رہا ہوں|میں جو بول رہی ہوں|جو میں بول رہا ہوں|میں جو کہہ رہا ہوں|جو میں بولوں|ମୁଁ ଯାହା କହୁଛି|মই যি কৈ আছোঁ|মই যি কওঁ|म जे भन्छु|म जे बोल्छु|मैले भनेको"
)
_THAT = rf"(?:[-\s,]+{_words('वो|वह|उसे|उसको|वही|सब|సో|అది|దాన్ని|ಅದನ್ನು|അത്|അതെല്ലാം|তা|সেটা|ते|તે|ਉਹ|وہ|اسے|ତାହା|সেয়া|त्यो|ని|ను')})*"
_SOFT = re.compile(
    rf"^(?:{_words('hey|ok|okay|please|freefall|free fall|प्लीज|प्लीज़|कृपया|ज़रा|थोड़ा|अभी|अब|अच्छा|सुनो|దయచేసి|కొంచెం|ఇప్పుడు|ప్లీజ్|ದಯವಿಟ್ಟು|ಸ್ವಲ್ಪ|ಈಗ|ಪ್ಲೀಸ್|ദയവായി|ഒന്ന്|ഇപ്പോൾ|പ്ലീസ്|দয়া করে|একটু|এখন|প্লিজ|जरा|आता|મહેરબાની કરીને|જરા|હવે|ਕਿਰਪਾ ਕਰਕੇ|ਜ਼ਰਾ|ਹੁਣ|براہ کرم|ذرا|پلیز|اب|ଦୟାକରି|ଟିକେ|অনুগ্ৰহ কৰি|অলপ|कृपया|अलि')}[\s,.!]+)+",
    re.I,
)
_LAST = re.compile(
    rf"(?:[\s,]+{_words('please|now|प्लीज|प्लीज़|ना|न|जी|यार|भाई|अभी|ప్లీజ్|అండి|రా|ಪ್ಲೀಸ್|ಅಲ್ವಾ|പ്ലീസ്|প্লিজ|তো|ना|પ્લીઝ|ને|ਜੀ|پلیز|sir|bro')})+$",
    re.I,
)
_LINKING = {
    "copy": "copy this",
    "cut": "cut this",
    "close": "close this",
    "minimize": "minimize this",
    "minimise": "minimize this",
    "maximize": "maximize this",
    "maximise": "maximize this",
    "select": "select all",
    "zoom": "zoom in",
    "scroll": "scroll down",
    "back": "go back",
    "reload": "refresh",
    "pause": "pause the music",
    "resume": "resume the music",
    "send": "yes send it",
}
_ENGLISH = re.compile(
    rf"(?:{THIS}\s+)?(stop|cancel|wait|continue|undo|redo|copy|paste|cut|select(?: all)?|refresh|reload|minimi[sz]e|maximi[sz]e|mute|unmute|zoom(?: in| out)?|scroll(?: down| up)?|close|go back|back|pause|resume|send|next song|new tab){OBJECT}\s+(?:open\s+)?{DO}",
    re.I,
)
_GO = _words("जाओ|चलो|जाइए|వెళ్ళు|వెళ్లు|వెళ్ళండి|పో|ಹೋಗು|ಹೋಗಿ|പോകൂ|പോ|പോകുക|যাও|যান|जा|જાઓ|જા|ਜਾਓ|جاؤ|جائیں|ଯାଅ|যাওক|जाऊ|जानुहोस्")
_DOWN, _UP = (
    _words("नीचे|కింద|కిందకి|కిందికి|క్రిందికి|ಕೆಳಗೆ|താഴേക്ക്|താഴെ|নিচে|নীচে|खाली|નીચે|ਹੇਠਾਂ|ਥੱਲੇ|نیچے|ତଳକୁ|তললৈ|तल"),
    _words("ऊपर|పైకి|పైన|ಮೇಲೆ|ಮೇಲಕ್ಕೆ|മുകളിലേക്ക്|മേലേക്ക്|উপরে|ওপরে|वर|ઉપર|ਉੱਪਰ|ਉਪਰ|اوپر|ଉପରକୁ|ওপৰলৈ|माथि"),
)
_BITS = rf"(?:\s+{_words('थोड़ा|और|थोड़ा और|కొంచెం|ఇంకా|ಸ್ವಲ್ಪ|ಇನ್ನೂ|കുറച്ച്|একটু|আরও|थोडा|अजून|થોડો|ਥੋੜ੍ਹਾ|تھوڑا|اور|ଟିକେ|অলপ|अलि')})*"


def _some(*ways):
    return re.compile("(?:" + "|".join(ways) + ")", re.I)


FIXED = [
    (_some(*said), plain)
    for plain, said in (
        (
            "stop dictation",
            (
                rf"dictation{OBJECT}\s+(?:(?:stop|end|off|finish) {DO}|{_words('बंद करो|बंद कर दो|रोको|ఆపు|ఆపండి|ನಿಲ್ಲಿಸು|ನಿಲ್ಲಿಸಿ|നിർത്തൂ|നിർത്ത്|বন্ধ করো|থামাও|बंद कर|बंद करा|थांबव|બંધ કરો|ਬੰਦ ਕਰੋ|بند کرو|ବନ୍ଦ କର|বন্ধ কৰক|बन्द गर')})",
            ),
        ),
        (
            "start dictation",
            (
                rf"dictation{OBJECT}\s+(?:(?:start|begin|on) {DO}|{_words('शुरू करो|చాలు చేయి|మొదలుపెట్టు|ಶುರು ಮಾಡು|തുടങ്ങൂ|শুরু করো|सुरू कर|सुरू करा|શરૂ કરો|ਸ਼ੁਰੂ ਕਰੋ|شروع کرو|ଆରମ୍ଭ କର|আৰম্ভ কৰক|सुरु गर')})",
            ),
        ),
        ("type what i am saying", (rf"{SAYING}{_THAT}\s+{WRITES}",)),
        (
            "wait",
            (
                _words(
                    "एक मिनट|एक मिनट रुको|थोड़ा रुको|ज़रा रुको|ठहरो|इंतज़ार करो|एक सेकंड|ఒక నిమిషం|ఒక్క నిమిషం|ఆగు|ఆగండి|ఉండు|ఉండండి|ಒಂದು ನಿಮಿಷ|ತಡಿ|ತಾಳು|ಇರು|ಇರಿ|ഒരു മിനിറ്റ്|നിൽക്കൂ|നിൽക്ക്|കാത്തിരിക്കൂ|এক মিনিট|একটু দাঁড়াও|দাঁড়াও|দাঁড়ান|অপেক্ষা করো|एक मिनिट|जरा थांब|"
                    "थोडं थांब|એક મિનિટ|ઊભા રહો|થોભો|રાહ જુઓ|ਇੱਕ ਮਿੰਟ|ਠਹਿਰੋ|ایک منٹ|ٹھہرو|انتظار کرو|ଗୋଟେ ମିନିଟ୍|ଟିକେ ରୁହ|ରୁହ|ଅପେକ୍ଷା କର|ৰ'ব|অলপ ৰ'ব|एक मिनेट|पर्ख|पर्खनुहोस्|एकछिन"
                ),
            ),
        ),
        (
            "stop",
            (
                _words(
                    "रुको|रुक जाओ|रुकिए|रुक|बंद करो|बंद कर दो|बस|बस करो|रोको|रोक दो|सब बंद करो|ఆపు|ఆపండి|ఆపేయ్|ఆపెయ్యి|ఆపేయి|చాలు|ನಿಲ್ಲಿಸು|ನಿಲ್ಲಿಸಿ|ನಿಲ್ಲು|ಸಾಕು|നിർത്തൂ|നിർത്ത്|നിർത്തുക|മതി|থামো|থামুন|থাম|বন্ধ করো|বন্ধ করুন|थांब|थांबा|थांबव|थांबवा|बंद कर|बंद करा|पुरे|રોકો|રોક|બંધ કરો|બંધ કર|બસ|અટકો|"
                    "ਰੁਕੋ|ਰੁਕ ਜਾਓ|ਰੋਕੋ|ਬੰਦ ਕਰੋ|ਬੱਸ|رکو|رک جاؤ|روکو|بند کرو|بس|ବନ୍ଦ କର|ବନ୍ଦ କରନ୍ତୁ|ଅଟକ|ଅଟକନ୍ତୁ|বন্ধ কৰক|বন্ধ কৰা|ৰখাওক|ৰওক|रोक|रोक्नुहोस्|बन्द गर|बन्द गर्नुहोस्|पुग्यो|रुक्नुहोस्"
                ),
            ),
        ),
        (
            "cancel",
            (
                _words(
                    "छोड़ो|छोड़ दो|रहने दो|వదిలేయ్|వదిలెయ్యి|ಬಿಡು|ಬಿಟ್ಟುಬಿಡು|വിട്ടേക്ക്|ছেড়ে দাও|বাদ দাও|सोडून दे|जाऊ दे|રહેવા દો|છોડો|ਰਹਿਣ ਦਿਓ|ਛੱਡੋ|چھوڑو|رہنے دو|ଛାଡ|এৰি দিয়ক|छोड"
                ),
            ),
        ),
        (
            "continue",
            (
                _words(
                    "जारी रखो|जारी रखें|चालू रखो|आगे बढ़ो|కొనసాగించు|కొనసాగించండి|ಮುಂದುವರಿಸು|ಮುಂದುವರಿಸಿ|തുടരൂ|തുടരുക|চালিয়ে যাও|চালিয়ে যান|चालू ठेव|चालू ठेवा|पुढे चालू ठेव|सुरू ठेवा|ચાલુ રાખો|ਜਾਰੀ ਰੱਖੋ|جاری رکھو|جاری رکھیں|ଜାରି ରଖ|চলাই যাওক|जारी राख|जारी राख्नुहोस्"
                ),
            ),
        ),
        (
            "yes send it",
            (
                rf"(?:(?:{YES}|yes)[\s,]+)?{_words('भेजो|भेज दो|भेजें|भेज दीजिए|పంపు|పంపండి|పంపించు|పంపించండి|ಕಳುಹಿಸು|ಕಳುಹಿಸಿ|ಕಳಿಸು|ಕಳಿಸಿ|അയക്കൂ|അയയ്ക്കൂ|അയക്ക്|পাঠাও|পাঠিয়ে দাও|পাঠান|पाठव|पाठवा|મોકલો|મોકલી દો|ਭੇਜੋ|ਭੇਜ ਦਿਓ|بھیجو|بھیج دو|ପଠାଅ|ପଠାନ୍ତୁ|পঠাওক|পঠিয়াওক|पठाऊ|पठाउनुहोस्')}",
            ),
        ),
        (
            "dont send it",
            (
                _words(
                    "मत भेजो|मत भेजना|పంపకు|పంపవద్దు|పంపొద్దు|ಕಳುಹಿಸಬೇಡ|ಕಳಿಸಬೇಡ|ಕಳುಹಿಸಬೇಡಿ|അയക്കരുത്|അയക്കണ്ട|পাঠিও না|পাঠাবে না|पाठवू नको|पाठवू नकोस|મોકલશો નહીં|ન મોકલો|ਨਾ ਭੇਜੋ|مت بھیجو|ପଠାଅ ନାହିଁ|নপঠাব|नपठाऊ"
                ),
            ),
        ),
        ("yes", (rf"{YES}(?:[\s,]+(?:{YES}|{DO}))*",)),
        (
            "no",
            (
                _words(
                    "नहीं|नही|ना|नहीं नहीं|मत करो|नहीं चाहिए|వద్దు|కాదు|లేదు|చేయొద్దు|చేయవద్దు|ಬೇಡ|ಇಲ್ಲ|ಅಲ್ಲ|ಮಾಡಬೇಡ|ಬೇಡಿ|വേണ്ട|ഇല്ല|അല്ല|ചെയ്യരുത്|না|লাগবে না|করো না|না না|नाही|नको|नकोस|करू नकोस|ના|નહીં|નહિ|નથી|ਨਹੀਂ|ਨਾ|نہیں|نہ|مت کرو|ନା|ନାହିଁ|ଦରକାର ନାହିଁ|নহয়|নালাগে|নাই|होइन|छैन|पर्दैन|नगर"
                ),
            ),
        ),
        (
            "do it again",
            (
                rf"{_words('फिर से|दोबारा|एक बार और|మళ్ళీ|మళ్లీ|ಮತ್ತೆ|ಇನ್ನೊಮ್ಮೆ|വീണ്ടും|ഒന്നുകൂടി|আবার|पुन्हा|परत|ફરીથી|ફરી|ਦੁਬਾਰਾ|ਫਿਰ ਤੋਂ|دوبارہ|پھر سے|ପୁଣି|আকৌ|फेरि')}(?: {DO})?",
            ),
        ),
        ("scroll down", (rf"{_DOWN}\s+(?:scroll(?: {DO})?|{_GO})", rf"scroll {_DOWN}(?: {DO})?")),
        ("scroll up", (rf"{_UP}\s+(?:scroll(?: {DO})?|{_GO})", rf"scroll {_UP}(?: {DO})?")),
        (
            "volume up",
            (
                rf"{SOUND}{OBJECT}{_BITS}\s+(?:{_words('बढ़ाओ|बढ़ा दो|तेज़ करो|ज़्यादा करो|పెంచు|పెంచండి|ಹೆಚ್ಚಿಸು|ಜಾಸ್ತಿ ಮಾಡು|ಜಾಸ್ತಿ ಮಾಡಿ|കൂട്ടൂ|കൂട്ട്|বাড়াও|বাড়ান|वाढव|वाढवा|વધારો|ਵਧਾਓ|بڑھاؤ|بڑھا دو|ବଢାଅ|বঢ়াওক|बढाऊ')}|(?:up|increase|high) {DO})",
            ),
        ),
        (
            "volume down",
            (
                rf"{SOUND}{OBJECT}{_BITS}\s+(?:{_words('कम करो|कम कर दो|घटाओ|धीमा करो|తగ్గించు|తగ్గించండి|ಕಡಿಮೆ ಮಾಡು|ಕಡಿಮೆ ಮಾಡಿ|കുറയ്ക്കൂ|കുറക്കൂ|കുറയ്ക്ക്|কমাও|কমান|कमी कर|कमी करा|ઘટાડો|ઓછો કરો|ਘਟਾਓ|ਘੱਟ ਕਰੋ|کم کرو|کم کر دو|କମାଅ|কমাওক|घटाऊ|कम गर')}|(?:down|reduce|decrease|low|less) {DO})",
            ),
        ),
        (
            "next song",
            (
                rf"{_words('अगला|अगली|తర్వాత|తర్వాతి|ಮುಂದಿನ|അടുത്ത|পরের|पुढचं|पुढचे|पुढील|આગલું|ਅਗਲਾ|اگلا|ପରବର୍ତ୍ତୀ|পিছৰ|अर्को|next')} {SONG}(?: {PLAYS})?",
            ),
        ),
        (
            "previous song",
            (
                rf"{_words('पिछला|పోయిన|ముందు|ಹಿಂದಿನ|മുമ്പത്തെ|আগের|मागचं|मागील|પાછલું|ਪਿਛਲਾ|پچھلا|ପୂର୍ବ|আগৰ|अघिल्लो|previous')} {SONG}(?: {PLAYS})?",
            ),
        ),
        (
            "pause the music",
            (
                rf"(?:{THIS} )?{SONG}{OBJECT}\s+(?:{_words('रोको|रोक दो|बंद करो|बंद कर दो|ఆపు|ఆపండి|ನಿಲ್ಲಿಸು|ನಿಲ್ಲಿಸಿ|നിർത്തൂ|നിർത്ത്|থামাও|বন্ধ করো|थांबव|बंद कर|बंद करा|બંધ કરો|રોકો|ਬੰਦ ਕਰੋ|ਰੋਕੋ|روکو|بند کرو|ବନ୍ଦ କର|বন্ধ কৰক|रोक|बन्द गर')}|(?:stop|pause) {DO})",
            ),
        ),
        (
            "close this",
            (
                rf"{THIS}\s+(?:{_words('बंद करो|बंद कर दो|मूसेय्|మూసివేయి|మూసేయ్|మూసేయి|ముయ్యి|ಮುಚ್ಚು|ಮುಚ್ಚಿ|അടയ്ക്കൂ|അടക്കൂ|അടയ്ക്ക്|বন্ধ করো|বন্ধ করুন|बंद कर|बंद करा|બંધ કરો|ਬੰਦ ਕਰੋ|بند کرو|ବନ୍ଦ କର|বন্ধ কৰক|बन्द गर')}|close {DO})",
            ),
        ),
        (
            "go back",
            (
                rf"{_words('पीछे|वापस|వెనక్కి|ಹಿಂದೆ|ಹಿಂದಕ್ಕೆ|പിന്നോട്ട്|തിരികെ|পিছনে|ফিরে|मागे|પાછળ|પાછા|ਪਿੱਛੇ|ਵਾਪਸ|پیچھے|واپس|ପଛକୁ|পিছলৈ|पछाडि|back')} (?:{_GO}|{DO})",
            ),
        ),
    )
]
NAME = r"(?P<name>[A-Za-z0-9][A-Za-z0-9\u00c0-\u024f .+&'’_-]{0,40}?)"  # never a word of the other language: "YouTube मत खोलो" says not to
_OPEN = re.compile(rf"{NAME}{OBJECT}\s+(?:(?:open|start|launch)\s+{DO}|{OPENS})", re.I)
_THEN = re.compile(
    rf"{NAME}{OBJECT}\s+(?:(?:(?:open|start|launch)\s+{DID}|{OPENED})(?!\s+{GIVES}{END})|(?:(?:open|start|launch)\s+{DO}|{OPENS})[\s,.]+{AND}){END}[\s,]*(?P<rest>.*)",
    re.I | re.S,
)
_SONGS = re.compile(rf"(?:{ONE}\s+)*{SONG}{OBJECT}\s+{PLAYS}", re.I)
_PLAY = re.compile(rf"(?P<song>[A-Za-z0-9][^{LETTERS}]*?)(?:[-\s]+{SONG})?{OBJECT}\s+{PLAYS}", re.I)
_QUESTIONS = _words(
    "क्या|कैसे|कैसा|कैसी|कहाँ|कहां|कौन|कब|क्यों|कितना|कितने|ఏమిటి|ఏంటి|ఎలా|ఎక్కడ|ఎవరు|ఎప్పుడు|ఎందుకు|ఎంత|ಏನು|ಹೇಗೆ|ಎಲ್ಲಿ|ಯಾರು|ಯಾವಾಗ|ಯಾಕೆ|ಎಷ್ಟು|എന്ത്|എന്താണ്|എങ്ങനെ|എവിടെ|ആര്|എപ്പോൾ|എത്ര|কী|কি|কেমন|কীভাবে|কোথায়|কে|কখন|কেন|কত|काय|कसं|कसा|कुठे|कोण|कधी|किती|"
    "શું|કેવી|કેમ|ક્યાં|કોણ|ક્યારે|કેટલું|ਕੀ|ਕਿਵੇਂ|ਕਿੱਥੇ|ਕੌਣ|ਕਦੋਂ|کیا|کیسے|کہاں|کون|کب|کیوں|کتنا|କଣ|କ'ଣ|କେମିତି|କେଉଁଠି|କିଏ|কেনেকৈ|ক'ত|কোন|के|कसरी|कति"
)
_VERBS = _words(
    "दिखाओ|बताओ|पढ़ो|सुनाओ|ढूंढो|ढूँढो|खोजो|भेजो|చూపించు|చెప్పు|చదువు|వెతుకు|పంపు|ತೋರಿಸು|ಹೇಳು|ಓದು|ಹುಡುಕು|ಕಳುಹಿಸು|കാണിക്കൂ|പറയൂ|വായിക്കൂ|തിരയൂ|അയക്കൂ|দেখাও|বলো|পড়ো|খোঁজো|পাঠাও|दाखव|सांग|वाच|शोध|पाठव|બતાવો|કહો|વાંચો|શોધો|મોકલો|ਦਿਖਾਓ|ਦੱਸੋ|ਪੜ੍ਹੋ|ਲੱਭੋ|دکھاؤ|بتاؤ|پڑھو|ڈھونڈو|ଦେଖାଅ|କୁହ|ପଢ|ଖୋଜ|দেখুৱাওক|কওক|পঢ়ক|বিচাৰক|देखाऊ|भन|पढ|खोज"
)
_WANTS = re.compile(rf"(?:^|[\s,.])(?:{DO}|{OPENS}|{PLAYS}|{WRITES}|{_VERBS}|{_QUESTIONS}){END}", re.I)
_GOES_ON = re.compile(
    rf"(?:^|\s)(?:{DID}|{OPENED}|{AND}|{_words('लेकिन|मगर|कि|మరియు|కానీ|అంటే|ಆದರೆ|പക്ഷേ|কিন্তু|पण|પણ|ਪਰ|لیکن|କିନ୍ତୁ|तर')})[\s.,…]*$"
)
_MY = _words("मेरा|मेरी|मेरे|నా|ನನ್ನ|എന്റെ|আমার|माझा|माझी|माझं|મારો|મારી|મારું|ਮੇਰਾ|ਮੇਰੀ|میرا|میری|ମୋର|ମୋ|মোৰ|मेरो|my|the")
_IS = _words("है|हैं|यह है|ये है|వచ్చి|ఉంది|ఇది|అంటే|ಆಗಿದೆ|ಇದು|ಅಂದ್ರೆ|ആണ്|ഇതാണ്|হলো|হল|হচ্ছে|आहे|છે|ਹੈ|ہے|ଅଟେ|ହେଉଛି|হ'ল|हो|is")
_PUTS = _words(
    "डालो|डाल दो|लिखो|పెట్టు|రాయి|ಹಾಕು|ಬರೆ|ഇടൂ|എഴുതൂ|দাও|লেখো|टाक|टाका|लिही|નાખો|લખો|ਪਾਓ|ਲਿਖੋ|ڈالو|لکھو|ଦିଅ|ଲେଖ|দিয়ক|লিখক|हाल|लेख"
)
_KIND = re.compile(
    r"\b(?:pass ?(?:word|code|phrase)|pin(?: number| code)?|otp|(?:verification |security )?code|cvv|card number)\b",
    re.I,
)
_DEEDS = re.compile(
    r"\b(?:re-?set|change|forgot|forget|save|show|update|delete|remove|open|copy|paste|manager|generate|create|new|settings?|send|resend)\b",
    re.I,
)
_FILL = re.compile(rf"(?<![{LETTERS}])(?:{_MY}|{_IS}|{_PUTS}|type\s+{DO}|enter\s+{DO}|{OBJECT[3:-2]}){END}", re.I)


def tidy(text):
    text = " ".join(_key(text).split()).strip(f" .,!?…{STOPS}")
    text = _SOFT.sub("", text)
    while (shorter := _LAST.sub("", text).rstrip(f" .,!?…{STOPS}")) != text and shorter:
        text = shorter
    return text


def plain(text):
    """The English command that this phrase is, or the phrase itself."""
    if tamil.TAMIL.search(text):
        return tamil.plain(text)
    if not OTHER.search(text) or len(text) > 400:
        return text
    said, whole = tidy(text), " ".join(_key(text).split()).strip(f" .,!?…{STOPS}")
    for alone in (whole, said):
        for pattern, english in FIXED:
            if pattern.fullmatch(alone):
                return english
    if m := _ENGLISH.fullmatch(said):
        return _LINKING.get(m[1].lower(), m[1].lower())
    if m := _OPEN.fullmatch(said):
        return f"open {m['name'].strip()}"
    if m := _THEN.match(said):
        rest = m["rest"].strip()
        return f"open {m['name'].strip()} and {plain(rest) if rest else ''}".rstrip()
    if _SONGS.fullmatch(said):
        return "play a song"
    if m := _PLAY.fullmatch(said):
        return f"play {m['song'].strip()}"
    return text


def secret(text):
    """A password or a code that is said in a sentence of another language, in the words by which it is kept on this PC: "my password is …"."""
    if tamil.TAMIL.search(text):
        return tamil.secret(text)
    if not OTHER.search(text) or not (kind := _KIND.search(text)):
        return text
    rest = " ".join(_key(f"{text[: kind.start()]} \n {text[kind.end() :]}").replace("\n", " ").split()).strip(
        f" .,!?{STOPS}"
    )
    left = " ".join(_FILL.sub(" ", rest).split()).strip(f" .,:-{STOPS}")
    if not left or _DEEDS.search(left) or re.search(rf"(?:^|\s)(?:{_QUESTIONS}|{_VERBS}|{DO}){END}", left):
        return text
    latin = " ".join(word for word in left.split() if not OTHER.search(word)).strip(" .,:-")
    if re.search(r"\d", latin) or left != rest and latin:
        return f"my {kind[0]} is {latin}"
    return f"my {kind[0]} is {left}" if left != rest and len(left.split()) < 4 else text


class _Any:
    def __init__(self, *ways):
        self.ways = ways

    def search(self, text):
        return next((found for way in self.ways if (found := way.search(_key(text)))), None)


WANTS = _Any(tamil.WANTS, _WANTS)  # something is wanted, or asked
GOES_ON = _Any(tamil.GOES_ON, _GOES_ON)  # a sentence cannot end like this
signs = tamil.signs
