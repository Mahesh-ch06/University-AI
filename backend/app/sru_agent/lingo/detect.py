"""Which language and script a message is written in, and how sure we are (no model call).

Two signals, never Unicode alone:

1. Script. The letters of the message are counted per writing system (Telugu, Devanagari, Tamil, ...). A script
   shared by several languages (Devanagari: Hindi, Marathi, Nepali, Konkani, Sanskrit, Maithili, Bodo, Dogri,
   Bhojpuri; Bengali script: Bengali, Assamese, Manipuri; Perso-Arabic: Urdu, Kashmiri, Sindhi) is resolved with
   letters only one language uses (Assamese ৰ ৱ, Sindhi ڄ ڃ ٻ) and with grammar words ("आहे" is Marathi, "छ" Nepali).
2. Words. Indian languages typed in English letters ("hostel fees entha", "hostel ki fees kitni hai", "hostel chi
   fee kiti aahe", "hostel fee evlo") are recognised from everyday grammar and question words, after smoothing the
   spelling ("enthaa", "kitnii", "illla" -> the same word). Words shared by languages count for each of them, so a
   message whose only clue is shared ("entha" is Telugu and Malayalam) comes back with LOW confidence, and the
   resolver then keeps the conversation's language instead of guessing.

What this module cannot settle (a short Roman message with no clear clue) is left to the reply model, which reads
the whole conversation (see instruct.py); nothing here makes an extra model call.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .registry import ENGLISH, ROMAN

# ---- scripts -----------------------------------------------------------------------------------------------------
_SCRIPT_RANGES = (
    ("Deva", 0x0900, 0x097F), ("Beng", 0x0980, 0x09FF), ("Guru", 0x0A00, 0x0A7F), ("Gujr", 0x0A80, 0x0AFF),
    ("Orya", 0x0B00, 0x0B7F), ("Taml", 0x0B80, 0x0BFF), ("Telu", 0x0C00, 0x0C7F), ("Knda", 0x0C80, 0x0CFF),
    ("Mlym", 0x0D00, 0x0D7F), ("Arab", 0x0600, 0x06FF), ("Arab", 0x0750, 0x077F), ("Arab", 0xFB50, 0xFDFF),
    ("Arab", 0xFE70, 0xFEFF), ("Olck", 0x1C50, 0x1C7F), ("Mtei", 0xABC0, 0xABFF), ("Mtei", 0xAAE0, 0xAAFF),
)
# Script -> the language it means when nothing more specific is found
_SCRIPT_DEFAULT = {"Telu": "te", "Taml": "ta", "Knda": "kn", "Mlym": "ml", "Gujr": "gu", "Guru": "pa",
                   "Orya": "or", "Olck": "sat", "Mtei": "mni", "Beng": "bn", "Deva": "hi", "Arab": "ur"}


def script_counts(text: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for ch in text or "":
        cp = ord(ch)
        if ch.isascii():
            if ch.isalpha():
                counts[ROMAN] = counts.get(ROMAN, 0) + 1
            continue
        for code, lo, hi in _SCRIPT_RANGES:
            if lo <= cp <= hi:
                counts[code] = counts.get(code, 0) + 1
                break
    return counts


def dominant_script(text: str) -> str | None:
    counts = script_counts(text)
    native = {k: v for k, v in counts.items() if k != ROMAN}
    if native:
        return max(native, key=native.get)
    return ROMAN if counts.get(ROMAN) else None


def native_share(text: str) -> float:
    """Share of the letters that are not Roman (0..1)."""
    counts = script_counts(text)
    total = sum(counts.values())
    return 0.0 if not total else 1 - counts.get(ROMAN, 0) / total


# Grammar words that tell apart the languages sharing Devanagari / Bengali / Perso-Arabic script
_DEVA_MARKERS = {
    "mr": "आहे आहेत आहात आहोत नाही काय कसा कसे कशी किती मला तुम्ही तुम्हाला आम्ही सांगा मिळेल पाहिजे होईल करायचे "
          "मध्ये साठी आणि म्हणजे कोणत्या कुठे केव्हा घेण्यासाठी तुमचा तुमची तुमचे माझा माझी माझे तुमच्या माझ्या "
          "करा द्या झाली झाले झाला पुन्हा नेहमी काहीतरी चला नवीन विचारा जुने असताना किंवा",
    "ne": "छ छन् छैन हो होइन गर्नु गर्न मेरो तपाईं तपाईंलाई तपाईंको मलाई कति कस्तो कसरी कहाँ राम्रो पर्छ हुन्छ भयो "
          "तपाईंले मैले नयाँ सधैँ आफ्नो जुन त्यही अर्को हरेक",
    "sa": "अस्ति भवति किम् कथम् अहम् त्वम् भवान् वयम् सन्ति अत्र तत्र कुत्र एव च अपि",
    "kok": "आसा आसात कितें म्हाका तुका तुमी आमी जाता करता खंय कशें कितले",
    "mai": "अछि छथि छी अहाँ अहाँक हमर कोना कतेक किएक",
    "brx": "नोंथाङ आं दं मोनसे जोबथा बिसोर",
    "doi": "ऐ केह् तुस मिगी तुसें कियां ऐं",
    "bho": "बा बाटे बानी हमार रउआ रउरा तोहार कइसे का हो बाड़ी",
    "hi": "है हैं क्या कैसे कैसा कितनी कितना मुझे चाहिए बताओ बताइए मिलती मिलता होता होती में नहीं और भी",
}
_BENG_MARKERS = {
    "as": "আছে নাই কিমান কেনে কʼত মোৰ আপোনাৰ আপুনি হ'ব",
    "bn": "আছে নেই কত কেমন কোথায় আমার আপনার আপনি হবে চাই",
    "mni": "অদু অসি নং ঐ লৈ",
}
_ARAB_MARKERS = {"ur": "ہے ہیں کیا کیسے کتنی مجھے چاہیے نہیں اور کا کی کے سے آپ", "ks": "چھُ چھےٚ کیاہ",
                 "sd": "آهي ڪيئن ڇا",
                 "pa": "وچ دا دی دے نوں تسی تسیں تہاڈا تہاڈی تہاڈے تہانوں کیہ اے نال لئی ہور اجے کجھ جدوں ویلے ساڈا "
                       "ساڈی ایہ اوہ سکدے سکدا"}
# Word endings that only one Devanagari language uses (Nepali plural / postpositions / polite imperative)
_DEVA_SUFFIXES = {"ne": ("हरू", "लाई", "नुहोस्", "न्छ", "न्छु", "न्छौं", "न्छन्"), "mr": ("च्या", "ऱ्या")}
_MARATHI_LETTERS = re.compile(r"[ळऱ]")
_SINDHI_LETTERS = re.compile(r"[ڄڃٻڀٺٽڦڻڱڳڍڌڏڪ]")
_KASHMIRI_LETTERS = re.compile(r"[ۄٲۆؠٕ]")
_ASSAMESE_LETTERS = re.compile(r"[ৰৱ]")

# ---- words in English letters -----------------------------------------------------------------------------------
_ROMAN_WORDS: dict[str, str] = {
    "te": """cheppu cheppandi cheppara chepandi chepu cheppava cheppandii chepthanu cheptanu chepthara enti emiti em emi
          entra ela elaga undi unnayi unnaya unnara unnadi unnav unnaru unte untundi untadi untaya kavali kaavali kavala
          ledu leda ledhu ledha naku naaku meeru miru meru meeku miku nenu memu manam maaku ekkada akkada ikkada enduku enno
          endhuku eppudu eppudo epudu avutayi avuthayi avthayi avtayi entha enni avtundi avuthundi avutundi avvali cheyali cheyyali chesthe chestha chesanu chesi chestara
          kosam gurinchi inka kuda kooda telusukovali telusu teliyadu telusa avvadaniki kavadaniki chadavali chaduvu
          chaduvutunna istara isthara istaru vastundi vasthundi vastaya vasthaya baagundi bagundi garu emaina edaina
          ippudu appudu ayithe aithe kani kaani vachanu vachindi vachina chusi choosi chusanu oka okka lo tho nundi kada
          ga rendu cheyyochaa cheyocha cheyyocha pettali kattali kattala ivvandi ivvu ammayi abbayi intlo maa mee mana
          chala chaala koncham konchem tappakunda ante adi idi avunu ledandi sare saree batti matladu matladandi
          vellali vellochu evaru evari unnaya untaayi istharu ivvaru dorukutundi dorukuthunda dorukutunda dorukuthundi dorukutayi dorukuthayi dorakada kavalante
          untada untadha untayi vuntundi vuntadi vuntaya untunda vastey vasthe vaste chep
          avvala avvaala vadda vaddu unda undha undaa ena enaa aina ayina vachi vacchi vachhi chudocha chudochha
          chudachu choodocha cheyali cheyyali cheyyandi cheyandi bagunda baagunda bagundha ammayilu abbayilu pillalu pillala veru
          evaraina ekkadaina kudurutunda kudurthunda saripotunda saripothunda saripotundi saripothundi saripoda saripodha saripotaya saripoyinda pampinchali undali undocha udayam udayanne udayaanne poddunna
          poddunne sayantram saayantram sayantham madhyahnam gantalaki gantalaku gantalu gantaki varaku eppati vastunda
          vasthunda ivvara avutunda avuthunda vellocha vellochaa velloccha ravacha raavacha undacha undachu tinocha
          cheyochu avasarama""",
    "hi": """kya hai hain kaise kaisa kaisi mujhe muje chahiye chaiye kitna kitni kitne batao bataiye bataye kaha kahan
          nahi nahin mera meri mere aap apka apki aapka aapki kyu kyun karna karne padhai hoga hogi milega milegi milti
          milta sakta sakte sakti raha rahi tha thi bhi lekin accha acha achha theek thik yaar bhai kab kaun kuch hum
          humko tum tumhara wala wali hota hoti chahta chahti lagegi lagega lagta lagti rehna rehne kaisi samjhao
          bolo boliye jaankari jankari dijiye kijiye haan mein mujhko unka uska iska kitne aur karein rahein lein
          kisne kisko kiska kaafi kafi tumhe tumhein tumko banaya banayi dekhein paas maza kayse kaisey kese kesa kesi kaysa ka ki ke ko se me kay bulau bulaun bulaye bulana
          hamko humein hamein apko aapko apne aapne""",
    "mr": """aahe ahe aahet ahet aahat ahat kay kasa kashi kase kiti mala tumhi tumhala sanga sangal sangu kontya kuthe
          kevha pan ani mhanje ghenyasathi sathi madhe madhye milel milala milali milale karayche karaycha karaychi hoil nako pahije havay
          hava ithe tithe jaycha shikshan pravesh mazha majha mazhi majhi tumcha tumchi tumche aamhi amhi kahi kalel
          samjavun sangen ghya bagha hoto hote asel aslyas punha kiva kinva mhanu shakto shakta shakte karnyasathi
          ata aata nivda sapadla sapadli zala zhala zali jhali dya""",
    "ta": """enna epdi eppadi evlo evvalavu evalavu irukku irukka irukkum irukkeenga illa illai venum vendum sollunga
          sollu enga engu naan neenga unga enakku ungalukku panna pannanum pannunga aagum aaguma kidaikkuma kidaikkum
          theriyuma theriyum dhaan thaan vanakkam nandri romba konjam padikka padippu iruka sollungo seriya eppo
          yenna yethana ethana kudukkanum varuma varum pogalam paakalam vendam matrum ungaloda unga""",
    "kn": """enu yenu hege hegide eshtu estu ide idhe ideya beku beda maadi madi maadbeku helri heli helu nanage nimage
          neevu nivu naanu yaake yake elli yavaga hogbeku gottilla swalpa tumba chennagide aagutte aagatte kodi
          sigutte sigatta alli nalli banni namaskara illva illa barutte baratte hogi""",
    "ml": """enthu engane ethra evide undo undu venam venda parayu paranju ningal njan enikku ningalkku aano aanu
          cheyyam cheyyanam kittumo kittum sheri kollam nalla valare padikkan ethrayanu alle ille poyi varum thanne
          enthanu enganeya ethrayaanu undallo pattumo pattum eppo ippo ippol venamengilum maattam maattaam
          aayi parayaam parayam kazhiyum ningalude ente njangal pinne""",
    "bn": """kemon koto kothay keno ache achhe achen nei chai lagbe hobe korbo korte ami apni amar apnar bolun bolo
          jabe jodi kintu ekhane shekhane onek bhalo dhonnobad pabo porashona bhorti kivabe kibhabe notun ekta boro
          amra tomake tomar tumi sathe achhi korun korar theke""",
    "gu": """kem chho chhe shu ketla ketli ketlu kyare tame tamne mane joie joiye malse karvu karvanu nathi saru majama
          avjo kharu aapo batavo kevi kevo kai""",
    "pa": """kinni kinne kiwen kiven kithe kado tusi tuhanu mainu sanu chahida chahidi hega hegi dasso dass paaji
          kiddan vadiya lagdi lagda honi vich tuhada tuhadi tuhade tussi kujh layi huni sakda sakdi sakde kehde
          kehra kehri banaun lavo naal sakya reha""",
    "or": """kete kemiti kouthi kahinki achi achhi darkar karibi karibe mote apana tume dhanyabad heba hebe paiba
          padhiba""",
    "as": """kiman kene kot kiyo ase lagibo korim moi apuni mur apunar hobo""",
    "ne": """kati kasto kasari chha chhaina garnu garna mero tapai tapailai malai ramro parchha huncha hunchha""",
    "bho": """bani hamar rauwa raua tohar kahwa hamni bate batey""",
    "bgc": """konya thara mhara karre ghana chhora chhori tanne manne""",
    "tcy": """yaan encha ullar ullara ijji andu maata panle pandu enk dayeg olpa""",
}
# Short words that appear in several languages (or in English): they count for little on their own
_WEAK = set("""lo ga oka ka ki ke ko se ne la le kai ah aa hai ide ille illa undi ache nai pan ani ho kya mein
            hum tum ba mana maa mee em ala ella pora apni me kay""".split())
# No language of their own: greetings, yes / no, numbers, course and board names, common admission words
_NEUTRAL = set("""ok okay okk k kk yes no yeah yep nope hmm hm sure fine thanks thank ty tq done hi hii hiii hello
hlo helo hey heyy namaste namaskar namaskaram bro sir madam mam pls plz please
mpc bipc mec cec cse ece eee mech civil btech b tech mba bba bca mca msc mtech bsc bcom bdes agri agriculture ug pg
cbse icse isc ib ts ap telangana andhra state board intermediate inter completed passed out first second year st nd
eapcet jee main rank marks percent percentage hostel day scholar ac non sharing fee fees sru university college
admission admissions scholarship scholarships placement placements course courses campus bus transport mess food
room rooms ai ml ds it phd mbbs pharmacy law
vada naan chai baati""".split())       # the last line: dishes, asked about in every language

# A small English vocabulary: enough to tell an English sentence (or the English half of a mixed one) apart
_ENGLISH = set("""the a an is are was were be been am i you he she it we they my your our their me us him her them
what which who whom whose when where why how much many can could will would should shall may might do does did
have has had not and or but if then so because about for of to in on at by with from as into than this that these
those there here want need know tell please give get got show explain details information available
any some all more most also only just very really good best better like apply process eligible eligibility
cost price total per year annual semester charges structure facilities facility provide provided offer offers
students student study join joining after before between near nearby located location rooms seats seat deadline
last date start starts required documents interested looking help thanks thank hostel fee fees
pass entry parents parent name timing timings time times visit visiting allowed rules gate outing call number
see made app waste ace pine dash menu gotta break fast breakfast lunch dinner snack snacks item items list inform""".split())

# Words that mean "how much / what" etc. used for retrieval glossing live in normalize.py, not here.


def _smooth(word: str) -> str:
    """Spelling variations collapse to one form: 'enthaa'/'entha', 'kitnii'/'kitni', 'illla'/'illa', 'kyaa'/'kya'."""
    w = word.lower()
    w = re.sub(r"(.)\1+", r"\1", w)          # doubled letters
    w = w.replace("w", "v").replace("z", "j")
    w = re.sub(r"(?<=[^aeiou])h(?=[aeiou]?$)", "", w) if len(w) > 3 else w   # "chaiyeh" ~ "chaiye"
    return w


def _index() -> dict[str, dict[str, float]]:
    idx: dict[str, dict[str, float]] = {}
    for code, words in _ROMAN_WORDS.items():
        for w in words.split():
            weight = 0.35 if w in _WEAK else 1.0
            for form in {w, _smooth(w)}:
                idx.setdefault(form, {})
                idx[form][code] = max(idx[form].get(code, 0.0), weight)
    return idx


_IDX = _index()
_NEUTRAL_SMOOTH = {_smooth(w) for w in _NEUTRAL} | _NEUTRAL
_ENGLISH_SMOOTH = {_smooth(w) for w in _ENGLISH} | _ENGLISH
# "hai" is a greeting as the first word ("hai sir", "hai"), Hindi anywhere else ("placement kaisa hai")
_GREETING_FIRST = frozenset({"hai", "haii"})
# "ap"/"aap" followed by a postposition is the Hindi "you" ("ap ka naam", "ap ko"), not the AP state board
_HINDI_AP = frozenset({"ap", "aap"})
_HINDI_AP_NEXT = frozenset({"ka", "ki", "ke", "ko", "se", "ne", "kaise", "kya", "kab", "kaha", "kahan", "bhi", "log"})


_LISTED = frozenset(w for words in _ROMAN_WORDS.values() for w in words.split())
_LISTED_IN: dict[str, dict[str, float]] = {}
for _code, _words in _ROMAN_WORDS.items():
    for _w in _words.split():
        _LISTED_IN.setdefault(_w, {})[_code] = 0.35 if _w in _WEAK else 1.0
# Names and places whose spelling matches a smoothed lexicon word ("Ali" ~ Kannada "alli"): never a language clue
_NEVER_INDIC = frozenset({"ali", "ghana", "vic"})


# "ammayilaku" (for the girls), "abbayilaki", "ammayiki": the everyday Telugu word with a case ending
_TELUGU_ENDING = re.compile(r"^(.{4,}?)(?:la)?(?:ku|ki|ni|to|tho|lo|kosam)$")


def _telugu_stem(word: str) -> dict[str, float] | None:
    m = _TELUGU_ENDING.match(word)
    if not m or word in _ENGLISH:
        return None
    hits = _IDX.get(m[1]) or {}
    return {"te": 1.0} if hits.get("te", 0.0) >= 1.0 and len(hits) == 1 else None


def _lookup(word: str) -> dict[str, float] | None:
    """Lexicon hits for one word. A word of the English vocabulary counts only when a lexicon lists it as written
    ("me" in "sru me placement"), never through a smoothed spelling: "pass" is not Hindi "paas", "made" not Marathi
    "madhe", "menu" not Punjabi "mainu", "app" not Hindi "aap" (docs/75)."""
    if word in _NEVER_INDIC or (word in _ENGLISH and word not in _LISTED):
        return None
    # A word listed as written wins over another language's smoothed spelling: "ena" is Telugu, "enna" Tamil.
    return _LISTED_IN.get(word) or _IDX.get(word) or _telugu_stem(word) or _IDX.get(_smooth(word))


def is_common_word(word: str, languages: tuple[str, ...] = ("te", "hi")) -> bool:
    """True when `word` is an everyday word, not a name: in the small English vocabulary above, or a strong marker
    word of Roman Telugu / Hindi ("enti", "kaise", "ledu"). Used by names.check (docs/80) so "Nee Peru Enti" or
    "Kaisey Ho" is not saved as a student's name. Weak markers are left out: they include short words that are
    also given names."""
    w = (word or "").lower().strip(".,'!?")
    if not w:
        return False
    if w in _ENGLISH:
        return True
    hits = _IDX.get(w) or _IDX.get(_smooth(w)) or {}
    return any(hits.get(code, 0.0) >= 1.0 for code in languages)


@dataclass
class Detection:
    """language: a registry code, or None when the message has no language of its own ("ok", "92%", "hi").
    confidence: 0..1. mixed: the message mixes an Indian language with English (Tenglish, Hinglish...)."""
    language: str | None
    script: str | None
    confidence: float
    mixed: bool = False
    scores: dict = field(default_factory=dict)

    @property
    def confident(self) -> bool:
        return self.language is not None and self.confidence >= CONFIDENT


CONFIDENT = 0.7


def _marker_hits(text: str, markers: dict[str, str]) -> dict[str, int]:
    tokens = set(re.findall(r"[^\s\d.,!?;:()\"'।॥؟،]+", text))
    return {code: len(tokens & set(words.split())) for code, words in markers.items()}


def _native(text: str, script: str) -> Detection:
    share = native_share(text)
    mixed = 0.1 < share < 0.75
    if script == "Deva":
        hits = _marker_hits(text, _DEVA_MARKERS)
        for word in re.findall(r"[\u0900-\u097F]+", text):
            for code, endings in _DEVA_SUFFIXES.items():
                if len(word) > 3 and word.endswith(endings):
                    hits[code] = hits.get(code, 0) + 1
        if _MARATHI_LETTERS.search(text) and not hits.get("kok"):
            hits["mr"] = hits.get("mr", 0) + 1
        best = max(hits, key=hits.get)
        if hits[best] == 0:
            return Detection("hi", script, 0.75, mixed, hits)
        others = sorted(hits.values(), reverse=True)
        conf = 0.95 if hits[best] > others[1] else 0.6
        return Detection(best, script, conf, mixed, hits)
    if script == "Beng":
        if _ASSAMESE_LETTERS.search(text):
            return Detection("as", script, 0.9, mixed)
        hits = _marker_hits(text, _BENG_MARKERS)
        best = max(hits, key=hits.get)
        return Detection(best if hits[best] else "bn", script, 0.9 if hits[best] else 0.8, mixed, hits)
    if script == "Arab":
        if _SINDHI_LETTERS.search(text):
            return Detection("sd", script, 0.9, mixed)
        if _KASHMIRI_LETTERS.search(text):
            return Detection("ks", script, 0.85, mixed)
        hits = _marker_hits(text, _ARAB_MARKERS)
        if hits.get("pa", 0) > hits.get("ur", 0):
            return Detection("pa", script, 0.85 if hits["pa"] >= 2 else 0.6, mixed, hits)
        return Detection("ur", script, 0.85, mixed, hits)
    if script == "Knda":
        # Tulu and Kodava are also written in Kannada script; only clear Tulu grammar words switch it
        return Detection("kn", script, 0.9, mixed)
    return Detection(_SCRIPT_DEFAULT.get(script, "hi"), script, 0.95, mixed)


_ASKING_WORDS = frozenset("eppudu eppudo epudu ekkada enduku endhuku evaru avutayi avuthayi avthayi avutundi avuthundi".split())


def detect(message: str) -> Detection:
    """The language of this message. language=None: nothing of its own (keep the conversation's language)."""
    text = (message or "").strip()
    if not text:
        return Detection(None, None, 0.0)
    script = dominant_script(text)
    if script and script != ROMAN:
        return _native(text, script)
    words = re.findall(r"[a-zA-Z]+", text)
    if not words:
        return Detection(None, None, 0.0)
    lowered = [w.lower() for w in words]
    content = [w for i, w in enumerate(lowered)
               if not (w in _NEUTRAL or _smooth(w) in _NEUTRAL_SMOOTH or (i == 0 and w in _GREETING_FIRST))]
    if not content:
        return Detection(None, ROMAN, 0.0)
    scores: dict[str, float] = {}
    for a, b in zip(lowered, lowered[1:]):
        if a in _HINDI_AP and b in _HINDI_AP_NEXT:
            scores["hi"] = scores.get("hi", 0.0) + 1.0      # "ap ka", "ap ko": Hindi, not the AP state board
    english = 0
    for w in content:
        hit = _lookup(w)
        if hit:
            for code, weight in hit.items():
                scores[code] = scores.get(code, 0.0) + weight
        if w in _ENGLISH or (len(w) > 3 and _smooth(w) in _ENGLISH_SMOOTH):
            english += 1
    # "admission eppudu", "last date eppudu": one word that exists in one language only decides a short question
    asked = _ASKING_WORDS.intersection(content)
    if asked and len(content) <= 5 and scores and max(scores, key=scores.get) == "te" and len(scores) == 1:
        scores["te"] = max(scores["te"], 1.5)
    if not scores or max(scores.values()) < 0.7:
        # English (or a language we cannot see): sure when there are real English words
        if english >= 2 or (english >= 1 and len(content) <= 2):
            return Detection(ENGLISH, ROMAN, min(0.97, 0.6 + 0.12 * english), False, {"en": english})
        if len(content) >= 3 and english == 0:
            # several words, none English, none we know: an Indian language we cannot pin down
            return Detection(None, ROMAN, 0.2, False, {"unknown_roman": len(content)})
        return Detection(ENGLISH, ROMAN, 0.45, False, {"en": english})
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])
    best, top = ranked[0]
    second = ranked[1][1] if len(ranked) > 1 else 0.0
    indic_words = sum(1 for w in content if _lookup(w))
    # English sentence with one stray Indian word ("what is the hostel fee bro ok") stays English
    if english >= 4 and indic_words == 1 and top < 1.5:
        return Detection(ENGLISH, ROMAN, 0.65, False, {"en": english, **scores})
    margin = (top - second) / top
    strength = min(1.0, top / 1.5)
    confidence = round(0.35 + 0.6 * margin * strength + (0.1 if top >= 3 else 0.0), 2)
    if second and top - second < 0.35:
        confidence = min(confidence, 0.5)        # "entha" alone: Telugu or Malayalam
    mixed = english >= 2 or (english >= 1 and len(content) >= 4 and english / len(content) >= 0.25)
    return Detection(best, ROMAN, min(confidence, 0.97), mixed, {"en": english, **scores})
