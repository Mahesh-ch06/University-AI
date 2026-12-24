"""Questions about food on campus: what is asked, the checked facts for it, and what nobody has confirmed (docs/123).

"Do you have North Indian food?", "Is the canteen clean?", "What about juices?" have many forms and need a natural answer,
so the model writes it. This module reads the question and hands the model a short brief: only the facts for this question,
the one detail that is not known, what the student has said about their own food, and what this chat was already told.
The facts are in knowledge_base/verified_facts.json (metadata "dining"), the wording rules in prompts/dining_reply_v1.md, the
plain sentences for when the model can't be used in knowledge_base/dining_lines.json.

Exact confirmed answers (mess, cafeteria and kiosk hours, midnight orders) stay with places.py. A message that also asks
about something else (fees, buses, admission) goes the usual way, with note() so that the food part has the same facts.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.services.prompt_service import load_prompt

from . import campus_facts, fact_service, places, wording
from .lingo import normalize as lingo_normalize

KEY = "dining"
BOOK = "dining_lines"
PROMPT = "dining_reply_v1"

# ---- reading the question ----

_REGIONS = {
    "North Indian": r"north[\s-]?indian?", "South Indian": r"south[\s-]?indian?", "Telangana": r"telangana|hyderabad(?:i)?(?!\w* ?(?:chicken|dum|b[iy]+r))",
    "Andhra": r"andhra(?: pradesh)?|rayalaseema", "Maharashtrian": r"maharas(?:h)?tra|maharas(?:h)?trian|marathi|mumbai|pune", "Punjabi": r"punjab(?:i)?|amritsar",
    "Gujarati": r"gujrat(?:i)?|gujarat(?:i)?|gujju|ahmedabad", "Bengali": r"bengal(?:i)?|west bengal|kolkata", "Rajasthani": r"rajasthan(?:i)?|marwadi|jaipur",
    "Tamil": r"tamil(?: ?nadu)?|chettinad|chennai", "Kerala": r"kerala|malayali", "Karnataka": r"karnataka|kannada|udupi|bengaluru|bangalore",
    "Odia": r"odisha|orissa|odia", "Bihari": r"bihari?|litti", "Kashmiri": r"kashmiri?", "Goan": r"goan?", "Assamese": r"assam(?:ese)?|north[\s-]?east(?:ern)?|manipuri?",
    "Uttar Pradesh": r"uttar pradesh|lucknow(?:i)?|awadhi", "Madhya Pradesh": r"madhya pradesh|indori?", "Haryanvi": r"haryan(?:a|vi)", "Jharkhand": r"jharkhand", "Chhattisgarh": r"chhattisgarh",
    "Chinese": r"chinese", "Western": r"western|continental|italian", "international": r"international|african?|nepali?|nepalese|bangladeshi?|foreign(?:er)?s?",
}
_CONFIRMED_REGIONS = {"North Indian", "South Indian", "Telangana"}
_REGION = {name: re.compile(rf"\b(?:{pattern})\b", re.I) for name, pattern in _REGIONS.items()}

_DISH = re.compile(
    r"\b(pav ?bhaji|vada ?pav|misal(?: pav)?|poha|upma|pongal|uttapam|ut+ap+am|dosas?|dosai|idlis?|idly|vadas?|puris?|poori|rajma(?: (?:rice|chawal))?|chole(?: bhature?)?|"
    r"bhature?|dal makh?ani|dal|paneer(?: [a-z]+ masala| curry)?|naan|rotis?|chapatis?|chapathi|parat?thas?|parott?as?|dhokla|thepla|khakhra|undhiyu|pulao|pulav|biriyani|"
    r"b[iy]+r+[iy]*y?an+[iy]+|curd rice|fried rice|lemon rice|noodles|manchurian?|maggi|pasta|momos?|shawarma|samosas?|kachori|pani ?puri|gol ?gappa|chaat|puffs?|pizzas?|burgers?|"
    r"sandwich(?:es)?|french fries|fries|kebabs?|tandoori|omelett?e?s?|eggs?|chicken|mutton|fish|prawns?|gulab jamuns?|jalebi|rasgulla|rasmalai|sweets?|desserts?|cakes?|ice ?creams?|"
    r"litti chokha|dal baati|rasam|sambar|gongura|pesarattu|salads?|soups?)\b", re.I)
_DRINK = re.compile(
    r"\b((?:fresh )?(?:orange|water ?melon|mosambi|sweet lime|pine ?apple|mango|apple|grape|pomegranate|lemon|lime|sugar ?cane|carrot|papaya|fruit|seasonal)(?: fruit)? juices?|juices?|"
    r"milk ?shakes?|shakes?|smoothies?|lassi|butter ?milk|coffee|tea|chai|cool ?drinks?|cold ?drinks?|soft ?drinks?|beverages?|drinks|soda|lemonade|badam milk)\b|జ్యూస్\w*|जूस|రసం|शरबत|கரும்பு|ஜூஸ்", re.I)
_FOOD = re.compile(
    r"\b(?:foods?|eat|eating|meals?|dish(?:es)?|cuisines?|snacks?|breakfast|lunch|dinner|tiffins?|dining|hungry|menu|khaa?na|bhojan|jevan|tindi|thindi|tinadaniki|tinali|bhojanam|akali|aakali|bhook|bhukh|"
    r"vegetarian|non[\s-]?ve[gz](?:etarian)?|pure veg|veg food|fast ?food|quick bites?|swiggy|zomato)\b|ఆహారం|ఫుడ్|తిండి|భోజనం|తినడానికి|भोजन|खाना|खाने|नाश्ता|जेवण|जेवायला|உணவு|சாப்பாடு|ಊಟ|ಆಹಾರ|ഭക്ഷണം|খাবার|ખાવાનું|ભોજન|ਖਾਣਾ|ଖାଦ୍ୟ", re.I)
_CANTEEN = re.compile(places._VENUES["canteen"] + r"|\bfood courts?\b|\b(?:campus|college|university) (?:food|dining)\b", re.I)

_TOPICS: tuple[tuple[str, re.Pattern], ...] = tuple((name, re.compile(pattern, re.I)) for name, pattern in (
    ("places", r"\bwhere (?:can|do|could|should|to|all)\b.{0,30}\b(?:eat|food|lunch|breakfast|dinner|snacks?|meals?)\b|\bplaces? to eat\b|\beating (?:places?|options?|joints?)\b|\bfood (?:places?|outlets?|options? on campus)\b"),
    ("allergy", r"\ballerg\w*|\bintoleran\w*|\bgluten\b|\bcoeliac\b|\bceliac\b|\bdiabet\w*|\blactose\b|\b(?:medical|special) diet\w*|\bpeanuts?\b|\bnut[\s-]free\b|అలర్జీ|एलर्जी"),
    ("diet", r"\bjain\b|\bvegan\b|\bhalal\b|\bkosher\b|\beggless\b|\bsatt?vi[ck]\b|\b(?:no|without) (?:onion|garlic)\b|जैन"),
    ("additives", r"\borganic\w*|\bsugar[\s-]?free\b|\b(?:no|without|added) (?:added )?(?:sugar|preservatives?|colou?rs?)\b|\bpreservatives?\b|\b(?:freshly )?(?:squeezed|pressed)\b"),
    ("certificate", r"\bfssai\b|\biso\b|\bhaccp\b|\bcertif\w*|\blicen[cs]\w*|\binspect\w*|\baudit\w*|\b(?:hygiene|food|star) ratings?\b"),
    ("access", r"\bwheel ?chairs?\b|\bramps?\b|\bstep[\s-]free\b|\bdisab\w+|\baccessib\w+|\bdifferently[\s-]abled\b|\bspecially[\s-]abled\b|\bdivyang\w*"),
    ("green", r"\bplastics?\b|\bbio[\s-]?degrad\w*|\beco[\s-]?friendly\b|\bsustainab\w*|\bdisposables?\b|\b(?:steel|paper|leaf) plates?\b|\benvironment(?:al(?:ly)?)?[\s-](?:friendly|responsib\w+)"),
    ("payment", r"\bupi\b|\bg ?pay\b|\bgoogle pay\b|\bphone ?pe\b|\bpaytm\b|\bcash\b|\b(?:debit|credit|atm|meal|food) cards?\b|\bcards?\b|\bpay(?:ment)?(?: online| mode| method)?s?\b|\bcoupons?\b"),
    ("counters", r"\bseparate\b|\bsame (?:kitchen|counter|vessels?|utensils?)\b"),
    ("count", r"\bhow many\b(?! (?:students|people|seats|can)\b)|\bnumber of (?:canteens?|outlets?|stalls?|cafeterias?)\b"),
    ("seats", r"\bseat\w*|\bcapacity\b|\bhow (?:big|large|spacious|many (?:students|people))\b|\bcrowd\w*|\brush\b"),
    ("comfort", r"\ba\.?c\.?\b|\bair[\s-]?condition\w*|\bwi[\s-]?fi\b|\bcharging\b|\blounges?\b|\btv\b"),
    ("visitors", r"\bparents?\b|\bfamily\b|\bvisitors?\b|\bguests?\b|\brelatives?\b|\boutsiders?\b|\bmy (?:mother|father|mom|mum|dad|brother|sister|amma|nanna)\b(?!['’]s)"),
    ("outside", r"\boutside food\b|\bswiggy\b|\bzomato\b|\b(?:bring|carry|get) (?:my |our )?(?:own |home |outside )?(?:food|lunch|tiffin)\b|\blunch ?box\b|\bhome[\s-]?(?:cooked|made) food\b"),
    ("difference", r"\bdiffer\w*|\bvs\b|\bversus\b|\bcompar\w*|\bsame (?:as|food|menu|place|thing)\b|\bwhich (?:one )?is better\b"),
    ("price", places._ASPECTS[4][1] + r"|\baffordable\b|\bbudget\b|\brates?\b|\bdhara\b"),
    ("order", places._ASPECTS[0][1]),
    ("hours", r"\btimings?\b|\bwhat times?\b|\bwhen (?:is|are|does|do|will)\b|\bhours\b|\bopen(?:s|ing)?(?! to)\b|\bclos(?:e|es|ed|ing)\b|\beppudu\b|\btill\b|\buntil\b|టైమింగ్స్|సమయ\w*|ఎప్పుడు|समय|कब"),
    ("where", places._ASPECTS[6][1].replace(r"\bwhere(?:['’]s| is| are)?\b", r"\bwhere(?:['’]s| is| are| exactly)\b")),
    ("hygiene", r"\bhygien\w*|\bclean\w*|\bsafe(?:ty|ly)?\b|\bquality\b|\bneat\w*|\bstandards?\b|\bhealthy\b|\bfresh(?:ly)?\b(?! (?:\w+ ){0,2}juice)|\bsaaf\b|\bshubhram\w*|\bshubramga\b|శుభ్ర\w*|साफ|स्वच्छ"),
    ("social", r"\bhang ?outs?\b|\bhang(?:ing)? (?:out|around)\b|\brelax\w*|\bchill\w*|\bwith (?:my |our )?friends\b|\b(?:meet|sit)\w* (?:my |new |our )?friends\b|\bfree time\b|\bbetween (?:the )?(?:classes|lectures)\b|\batmosphere\b|\bambien[ct]e\b|\bvibes?\b|\btime ?pass\b"),
    ("people", r"\bday[\s-]?schol[ae]rs?\b|\bstaff\b|\bfaculty\b|\bteachers?\b|\bhostell?(?:er|ite)s?\b|\bhostel students?\b|\bevery(?:one|body)\b|\bopen to\b|\bwho (?:can|all)\b|\ball students\b|\bonly for\b"),
    ("quick", r"\bfast ?food\b|\bquick bites?\b|\bjunk food\b|\bsnacks?\b|\bstreet food\b"),
    ("meal", r"\bbreakfast\b|\blunch\b|\bdinner\b|\btiffins?\b|\bnashta\b|नाश्ता"),
    ("nonveg", places._NONVEG), ("veg", places._VEG + r"|\bvegetarian\b"),
    ("menu", places._ASPECTS[5][1] + r"|\boptions?\b|\bvariet(?:y|ies)\b|\bwhat all\b|\bwhat (?:kind|type|sort)s?\b|\bwhat(?: food)? (?:is|are) (?:available|there|served)\b"),
    ("taste", r"\btast(?:e|es|y)\b|\bhow(?:['’]s| is| are)\b|\bgood\b|\bnice\b|\bbest\b|\bworth\b|\bbagu\w*|\bbaaga\b|\bkaisa\b|\bkaisi\b|\bela (?:undi|untundi|untadi|untay\w*)\b|ఎలా|कैस[ाी]"),
    ("about", r"\b(?:tell me|details?|explain|describe|know about|about)\b|\bis there\b|\bdo you have an?\b|\bgurinchi\b|గురించి|बारे"),
))

# The message is (also) about something else, or about food nobody at SRU serves: the usual path answers it.
_OTHER = re.compile(
    r"\bfood[\s-]?(?:tech\w*|science|processing|engineering|safety officer)\b|\b(?:fees?|tuition|scholarships?|concessions?|loans?|admissions?|admitted|eligib\w*|appl(?:y|ication)|counsell?ing|cut ?off|ranks?|"
    r"rankings?|placements?|packages?|internships?|compan(?:y|ies)|bus(?:es)?|transport\w*|exams?|syllabus|curriculum|courses?|branch(?:es)?|programmes?|b\.?\s?tech|m\.?\s?tech|mba|bba|bca|b\.?\s?sc|cse|ece|eee|"
    r"librar(?:y|ies)|reading hall|gym\w*|sports?|cricket|clubs?|events?|fests?|laundry|labs?|laborator\w*|rooms?|warden|curfew|marks?|percent\w*|eamcet|jee|documents?|certificates? for|call me|callback|call back|"
    r"recipes?|calories?|cook(?:ing)?|restaurants?|hotels?|near ?by|warangal|hanamkonda|class(?:es)? (?:start|tim)\w*|lunch break|jobs?|part[\s-]time|vacanc\w*|contract|tender|(?:open|start|run|set up) (?:a|an|my|our)|complain\w*|poison\w*|ragging)\b|"
    r"\bdo you (?:eat|drink|like|love)\b|\byour (?:favou?rite|fav)\b|₹\s?\d[\d,]{4,}", re.I)
_BOT_PRICE = re.compile(r"₹\s?\d+|\brs\.? ?\d+|\b\d+ ?(?:rs|rupees|rupaye)\b", re.I)
_MORE = re.compile(r"\b(?:tell me more|more details?|what else|anything else|and then|inka|aur batao|aur kya)\b", re.I)
_ASKING = re.compile(r"[?？]|\b(?:what|which|how|is|are|do|does|can|will|any|where|when|who|tell|about|unda|undha|untunda|untayi|dorukutund\w*|milta|milega|hai kya|kya|enti|ela|show|explain)\b", re.I)


@dataclass(frozen=True)
class Meal:
    """One food question and everything needed to answer it."""
    places: tuple[str, ...]                 # canteen, cafeteria, kiosks, mess
    topics: tuple[str, ...]                 # what is asked, most specific first
    region: str | None = None
    item: str | None = None                 # the dish or drink as the student named it
    day: str | None = None
    diet: str | None = None                 # "Jain", "vegan", "halal"
    claim: str | None = None                # "30 rupees": a figure the student states
    student: dict = field(default_factory=dict)
    told: tuple[str, ...] = ()              # topics this chat has had
    shown: tuple[str, ...] = ()             # buttons this chat has already had, and what was tapped or typed


_GENERIC_DRINK = re.compile(r"(?:fresh |cool |cold |soft )?(?:fruit )?(?:juices?|beverages?|drinks?)|జ్యూస్\w*|जूस|ஜூஸ்", re.I)
_MEAL_NAMES = re.compile(r"\b(?:breakfast|lunch|dinner|tiffins?|meals?)\b", re.I)
_BROAD = ("about", "menu", "taste")      # asked beside something more exact, these add nothing


def _items(pattern: re.Pattern, text: str) -> str | None:
    """"burger and french fries": the dishes or drinks as the student named them, at most three."""
    names = list(dict.fromkeys(re.sub(r"\s+", " ", m[0]).strip().lower() for m in pattern.finditer(text)))
    exact = [n for n in names if not _GENERIC_DRINK.fullmatch(n)] or names
    return campus_facts.listed(exact[:3]) if exact else None


def _region(text: str) -> str | None:
    return next((name for name, pattern in _REGION.items() if pattern.search(text)), None)


def _user_texts(history: list, n: int = 8) -> list[str]:
    return [h.get("text") or "" for h in history or [] if h.get("role") == "user"][-n:]


_HOME = {name: re.compile(rf"\b(?:from|belongs? to|native (?:place )?(?:is|of)|maadi|home(?: ?town| state)? is)\s+(?:the\s+)?(?:{pattern})\b|\b(?:i(?:['’]?m| am)|we(?:['’]?re| are))\s+(?:an?\s+)?(?:{pattern})\b(?! (?:food|dish))|"
                          rf"\b(?:{pattern})\s+(?:se\s+(?:hu+n?|hoon|hain?)|nunchi)\b", re.I)
         for name, pattern in _REGIONS.items() if name not in ("Chinese", "Western", "North Indian", "South Indian")}
_DIETS = (("vegan", r"\b(?:i(?:['’]?m| am)|we are) (?:a )?(?:strict )?vegan\b"), ("Jain food", r"\b(?:i(?:['’]?m| am)|we are) (?:a )?jain\b"),
          ("vegetarian", r"\b(?:i(?:['’]?m| am)|we are|main|nenu) (?:a |an |also )?(?:pure |strict |only )?veg(?:etarian)?s?\b|\bi (?:only eat|eat only) veg\w*|\bi (?:don['’]?t|do not|never) eat (?:meat|non[\s-]?veg\w*|chicken|eggs?)\b"))
_AVOIDS = re.compile(r"\ballerg(?:ic|y) to ([a-z]+(?: (?:and|or) [a-z]+)?)|\b([a-z]+) allergy\b", re.I)


def about_student(message: str, history: list, saved: dict | None = None) -> dict:
    """What the student said about their own food: home region, diet, allergy. Their latest words win."""
    known = dict(saved or {})
    for text in [*_user_texts(history), message or ""]:
        if home := next((name for name, pattern in _HOME.items() if pattern.search(text)), None):
            known["home"] = home
        for name, pattern in _DIETS:
            if re.search(pattern, text, re.I):
                known["diet"] = name
                break
        if (found := _AVOIDS.search(text)) and (what := found[1] or found[2]) and what.lower() not in {"an", "any", "food", "have", "the", "of", "with", "my", "no", "about"}:
            known["allergy"] = what.lower()
    return known


def _before(state: dict, history: list) -> dict:
    """The last food question, while the chat is still on it: only a short "okay" may have come after it."""
    saved, said = state.get(KEY), _user_texts(history, 3)
    while said and len(said[-1].split()) <= 4 and places._ASIDE.match(said[-1]):
        said.pop()
    return saved if isinstance(saved, dict) and said and saved.get("said") == said[-1] else {}


def names_food(message: str) -> bool:
    text = lingo_normalize.understood(message or "")
    return bool(_CANTEEN.search(text) or places.venue(text) or _DISH.search(text) or _DRINK.search(text) or _FOOD.search(text))


_FROM_ASPECT = {"order": "order", "close": "hours", "open": "hours", "hours": "hours", "price": "price", "menu": "menu", "where": "where", "quality": "taste", "about": "about",
                "exists": "about", "which": "item"}


_COMPANY = re.compile(r"\b(?:swiggy|zomato)\b.{0,60}\b(?:recruit\w*|hir(?:e|es|ed|ing)|jobs?|intern\w*|compan(?:y|ies)|campus drive|works?|offers?)\b|"
                      r"\b(?:recruit\w*|hir(?:e|es|ed|ing)|jobs?|intern\w*|compan(?:y|ies)|work) .{0,60}\b(?:swiggy|zomato)\b", re.I)


def read(message: str, state: dict, history: list, *, source: str | None = "typed", asked: places.Asked | None = None) -> Meal | None:
    """The food question in this message, or None when it is not (only) about food on campus.
    asked: what places.py read from it, which also carries "I meant the canteen" and "How much?"."""
    if source not in ("typed", "button") or not 1 < len(message or "") <= 260:
        return None
    text = lingo_normalize.understood(message)
    if _OTHER.search(text) or _COMPANY.search(text):
        return None
    saved = _before(state, history)
    dish, drink = _DISH.search(text), _DRINK.search(text)
    for words in (message, text):                       # the student's own words first, then the English gloss
        where = [v for v in ("cafeteria", "kiosks", "mess") if re.search(places._VENUES[v], words, re.I)]
        if _CANTEEN.search(words):
            where.insert(0, "canteen")
        if where:
            break
    if re.search(r"\bhostels?\b", text, re.I) and "mess" not in where and "canteen" not in where and (_FOOD.search(text) or dish or drink):
        where.append("mess")                            # "Is Chinese food available in the hostel?"
    named = bool(where or dish or drink or _FOOD.search(text))
    topics = [name for name, pattern in _TOPICS if pattern.search(text)]
    named = named or bool({"diet", "allergy"} & set(topics))
    if "nonveg" in topics and "veg" in topics and not re.search(places._VEG, re.sub(places._NONVEG, " ", text, flags=re.I), re.I):
        topics.remove("veg")
    region = _region(text)
    if asked and set(asked.venues) & set(places._FOOD):
        where = where or [v for v in asked.venues if v in places._FOOD]
        topics = topics or [t for t in (_FROM_ASPECT.get(asked.aspect or ""),) if t]
        named = True
    if not named:
        # "Is it clean?", "And for day scholars?", "Tell me more": the same place as before
        if not saved or len(message.split()) > 12 or not (topics or region or _MORE.search(text)):
            return None
        where = list(saved.get("places") or ["canteen"])
    if named and not where and not (saved or _ASKING.search(text) or source == "button"):
        return None                                     # "I love biryani." is small talk
    item = _items(_DISH if dish else _DRINK, text) or (asked.item if asked and asked.item else None)
    if region and not (named or saved):
        return None
    if region:
        topics = ["regional", *topics]
    if drink:
        topics = ["drinks", *topics]
    if dish or (item and not drink):
        topics = ["biryani" if re.search(places._BIRYANI, item, re.I) else "item", *topics]
    if _MORE.search(text) and not topics:
        topics = ["menu", "people", "social"]
    if not where and not saved and not (dish or drink or region or {"diet", "allergy"} & set(topics)) and not _FOOD.search(_MEAL_NAMES.sub(" ", text)):
        return None                                     # "What about breakfast and lunch?": the mess times
    if where == ["mess"] and not saved and not region:
        return None                                     # the hostel guide answers the mess: its meals, times and rules
    if not where:
        where = list(saved.get("places") or []) if saved and "places" not in topics and not re.search(r"\bcampus\b", text, re.I) else ["canteen"]
    if topics[:1] == ["taste"] and len(topics) == 1 and where == ["canteen"] and not _CANTEEN.search(text) and not saved:
        where = ["canteen", "mess"]                      # "How is the food at SRU?"
    if "difference" in topics and len(where) == 1:
        where = ["canteen", "mess"]
    if where == ["mess"] and not (set(topics) - {"about", "people"}):
        topics = ["mess", *topics]
    topics = list(dict.fromkeys(topics))
    if len(topics) > 1:
        topics = [t for t in topics if t not in _BROAD[:2]] or topics[:1]
    if "counters" in topics:
        topics = [t for t in topics if t not in ("veg", "nonveg")]
    if "additives" in topics:
        topics = [t for t in topics if t != "drinks"]
    topics = topics or ["about"]
    claim = _BOT_PRICE.search(text)
    day = next((d for d, pattern in places._DAYS.items() if d != "daily" and re.search(pattern, text.casefold(), re.I)), None)
    diet = next((m[0].strip() for name, pattern in _TOPICS if name == "diet" and (m := pattern.search(text))), None)
    return Meal(tuple(dict.fromkeys(where)), tuple(topics[:4]), region, item, day, diet, claim[0] if claim else None,
                about_student(message, history, (state.get(KEY) or {}).get("student")), tuple((state.get(KEY) or {}).get("told") or ()),
                (*((state.get(KEY) or {}).get("shown") or ()), *(state.get("chips_shown") or ()), *_user_texts(history)))


def exact(asked: places.Asked) -> bool:
    """A question places.py answers exactly from a confirmed fact: hours, a midnight order, the library."""
    if not set(asked.venues) & set(places._FOOD):
        return True
    if asked.aspect == "order":
        return True
    if "canteen" in asked.venues:
        return False
    return asked.aspect in ("hours", "open", "close") or "mess" in asked.venues and bool(asked.meal or asked.day) and asked.aspect in (None, "menu")


# ---- the brief ----

_FACTS = {  # which stored facts belong to a question
    "about": ("about", "menu", "people"), "places": ("outlets", "hours", "people"), "menu": ("about", "menu"), "regional": ("regional", "about"), "drinks": ("drinks",), "item": ("menu",), "biryani": ("biryani",),
    "quick": ("menu",), "veg": ("menu",), "nonveg": ("menu", "biryani"), "meal": ("menu",), "price": ("menu",), "payment": (), "hours": ("hours",), "where": (), "hygiene": ("hygiene",),
    "certificate": ("hygiene",), "additives": ("drinks",), "allergy": ("menu",), "diet": ("menu",), "access": ("access",), "green": ("green",), "seats": (), "comfort": ("social",), "count": ("outlets",), "counters": ("menu",),
    "visitors": ("people",), "people": ("people", "menu"), "social": ("social", "menu"), "outside": ("people",), "order": ("night",), "difference": ("menu", "people", "mess", "mess_meals"),
    "taste": ("menu", "biryani", "hygiene"), "mess": ("mess", "mess_meals"),
}
_NOT_KNOWN = {
    "item": "whether {item} is on the menu; it depends on the day", "price": "the current price of {item}; prices differ by item", "payment": "which ways of paying the canteen accepts",
    "hours": "the canteen's own opening and closing times, and on which days any of these places opens", "where": "exactly where on campus the canteen stands; anyone at the campus entrance can point it out",
    "certificate": "any food safety certificate, licence, inspection or rating of the canteen", "allergy": "the ingredients of each dish and how it is prepared",
    "diet": "whether there is {item} food", "seats": "how many people the canteen seats", "comfort": "air conditioning, Wi-Fi or charging points in the canteen",
    "counters": "whether veg and non-veg have separate counters or kitchens", "visitors": "whether visitors may eat at the canteen: it is subject to the campus visitor guidelines, so they should ask when planning the visit; do not say that visitors are welcome or allowed",
    "outside": "the campus rule on bringing in or ordering outside food", "meal": "what the canteen serves at each meal and from what time", "count": "",
    "additives": "whether the juices are organic, sugar-free, without preservatives or pressed to order",
    "access": "whether the canteen has a ramp or step-free entrance", "green": "whether the canteen avoids single-use plastic or uses biodegradable plates", "biryani": "whether it is there on a particular day",
}


def _active(category: str) -> list:
    return [f for f in fact_service.get_all_facts() if (f.metadata or {}).get("dining") == category and f.verification_status != "unverified" and fact_service._is_active(f)]


def _confirmed(category: str) -> tuple[list[str], list[str]]:
    """(statements, fact ids) of one category; empty when nothing is confirmed."""
    details = campus_facts.canteen_details()
    if category == "biryani":
        dishes = campus_facts.listed([d["name"] for d in details.get("dishes") or []])
        return ([f"The canteen serves its famous {dishes}."], [campus_facts.FOOD]) if dishes else ([], [])
    if category == "night":
        order = details.get("order")
        return ([f"{order['who'].capitalize()} can order food from the canteen until {order['until']}, delivered to their {order['to']}."], [campus_facts.FOOD]) if order else ([], [])
    if category == "hours":
        fact = fact_service.get_fact(places._HOURS_FACT)
        hours = (fact.metadata or {}).get("places") or {} if fact and fact_service._is_active(fact) else {}
        lines = [f"The {name} {verb} open from {hours[key]['open']} to {hours[key]['close']}." for key, name, verb in
                 (("cafeteria", "Central Cafeteria", "is"), ("kiosks", "food kiosks", "are")) if key in hours]
        return lines, [places._HOURS_FACT] if lines else []
    if category == "mess_meals":
        fact = fact_service.get_fact("fact.hostel.dining_and_rooms")
        data = (fact.metadata or {}) if fact and fact_service._is_active(fact) else {}
        return ([f"The mess serves {data['meals_per_day']} meals a day in a {data['dining_capacity']:,}-seat dining hall, and these meals are included in the hostel fee."], [fact.fact_id]) if data.get("meals_per_day") else ([], [])
    facts = _active(category)
    return [f.statement for f in facts], [f.fact_id for f in facts]


_PLACE = {"cafeteria": "the Central Cafeteria", "kiosks": "the food kiosks"}


def elsewhere(meal: Meal) -> bool:
    """Only about the Central Cafeteria or the food kiosks: their hours are confirmed, what they serve is not."""
    return bool(meal.places) and set(meal.places) <= set(_PLACE)


def facts_for(meal: Meal) -> tuple[list[str], list[str], list[str]]:
    """(confirmed statements, what is not known, fact ids) for this question only."""
    wanted: list[str] = []
    in_mess = meal.places == ("mess",)
    for topic in meal.topics:
        wanted += _FACTS.get(topic, ())
    if in_mess:
        wanted = ["mess", "mess_meals", *(["hygiene"] if "hygiene" in wanted else [])]
    elif elsewhere(meal):
        wanted = ["outlets", "hours", *(["hygiene"] if "hygiene" in wanted else [])]      # never the canteen's menu
    elif "mess" in meal.places:
        wanted += ["mess"]
    if "mess" in meal.places and set(meal.topics) & {"taste", "hygiene"}:
        wanted.append("mess_says")
    if meal.region == "international":
        wanted.append("international")
    if {"cafeteria", "kiosks"} & set(meal.places):
        wanted.append("hours")
    if not in_mess and "menu" not in wanted and set(meal.topics) & {"payment", "where", "seats"}:
        wanted.append("about")
    lines, ids = [], []
    for category in dict.fromkeys(wanted):
        said, used = _confirmed(category)
        lines += said
        ids += used
    unknown = []
    for topic in meal.topics:
        if topic in ("access", "green") and _active(topic) or topic == "hours" and in_mess:
            continue
        item = meal.item or ""
        if topic == "drinks" and item and not _GENERIC_DRINK.fullmatch(item):
            unknown.append(f"whether {item} is there; varieties depend on the season and the day")
        elif topic == "regional" and meal.region not in _CONFIRMED_REGIONS and meal.region != "international" and not (in_mess and meal.region in ("Chinese", "Western")):
            unknown.append(f"whether {meal.region} dishes in particular are on the menu; regional dishes depend on the day")
        elif topic == "diet":
            unknown.append(_NOT_KNOWN["diet"].format(item=meal.diet or "that special diet"))
        elif topic == "price" and in_mess:
            continue                                    # included in the hostel fee
        elif topic == "price":
            unknown.append(_NOT_KNOWN["price"].format(item=item or "each dish"))
        elif text := _NOT_KNOWN.get(topic):
            unknown.append(text.format(item=item or "that dish"))
    if elsewhere(meal):
        name = _PLACE[meal.places[0]]
        unknown = [f"what {name} serves", *(u.replace("the canteen's own opening and closing times, and ", "").replace("the canteen", name) for u in unknown)]
    if in_mess:
        unknown = [u.replace("the canteen", "the mess") for u in unknown] + (["the mess menu of a particular day"] if set(meal.topics) & {"item", "menu", "meal", "regional", "drinks"} else [])
    if meal.day and meal.day != "daily":
        unknown.append("the menu on that day" if meal.day in ("today", "tomorrow") else "whether the menu or hours are different on that day")
    if meal.claim:
        unknown.append(f"the price the student mentions ({meal.claim})")
    return list(dict.fromkeys(lines)), list(dict.fromkeys(unknown)), list(dict.fromkeys(ids))


_LABEL = {"about": "what the canteen is", "menu": "the kinds of food", "regional": "regional food", "drinks": "juices and beverages", "people": "who can eat there", "hygiene": "hygiene",
          "social": "a place to relax and meet friends", "mess": "the hostel mess", "biryani": "the biryani", "price": "that prices are at the canteen", "hours": "the hours"}


def brief(meal: Meal) -> tuple[str, str]:
    """(the reply brief for the model, the facts its words are checked against)."""
    lines, unknown, _ = facts_for(meal)
    facts = "\n".join(f"- {line}" for line in lines) or "- (nothing beyond the canteen being on campus)"
    me = meal.student
    student = "; ".join([*([f"from the {me['home']} region or community"] if me.get("home") else []), *([f"eats {me['diet']}" if me["diet"] != "vegetarian" else "is vegetarian"] if me.get("diet") else []),
                         *([f"allergic to {me['allergy']}"] if me.get("allergy") else [])])
    told = "; ".join(_LABEL[t] for t in meal.told if t in _LABEL and t not in meal.topics)
    text = load_prompt(PROMPT) + f"\n\nCONFIRMED:\n{facts}"
    if unknown:
        text += "\n\nNOT KNOWN:\n" + "\n".join(f"- {u}" for u in unknown)
    if student:
        text += f"\n\nTHE STUDENT: {student}"
    if told:
        text += f"\n\nALREADY TOLD: {told}"
    return text, facts


def sources(meal: Meal) -> list[dict]:
    return [{"document_id": i, "title": "SRU hostel dining" if ".hostel." in i else "SRU campus timings" if i == places._HOURS_FACT else "SRU canteen and campus dining (Dec 2026)"}
            for i in facts_for(meal)[2]]


# ---- checking the model's words ----

_HEDGE = re.compile(r"\b(?:depends?|depending|may|might|can(?:not|['’]t| vary)|vary|varies|check|ask|confirm\w*|whether|if|not sure|don['’]t (?:have|know)|do not have|couldn['’]t|haven['’]t|hasn['’]t|isn['’]t|aren['’]t|no confirmed|"
                    r"subject to|menu|sometimes|usually|specific|particular|availability|seasonal|aadharapadi|batti|baatti|hisab|nirbhar|telidu|teliyadu|pata nahi)\b|ఆధారపడి|బట్టి|నిర్ధారి|మెనూ|తెలియ|निर्भर|मेन्यू|पता|पुष्टि|शायद", re.I)
_PROMISE = re.compile(r"\b100 ?%|\bcompletely safe\b|\btotally safe\b|\bperfectly safe\b|\babsolutely safe\b|\bguarantee[ds]?\b|\brisk[\s-]free\b|\balways (?:available|fresh|served)\b|\bsafe for (?:you|your)\b|\bplastic[\s-]free\b|"
                      r"\bfully accessible\b|\bworld[\s-]class\b", re.I)
_CLAIMS = re.compile(r"\b(?:fssai|iso|haccp|certified|certification|licensed|organic|sugar[\s-]free|preservatives?|allergen|nut[\s-]free|upi|g ?pay|google pay|phone ?pe|paytm|cash|debit|credit cards?|air[\s-]?condition\w*|wi[\s-]?fi|charging|"
                     r"wheel ?chair|ramps?|step[\s-]free|biodegradable|single[\s-]use|separate (?:counters?|kitchens?)|jain|vegan|halal|gluten)\b", re.I)
_NEGATES = re.compile(r"\b(?:not|no|can['’]?t|cannot|don['’]?t|doesn['’]?t|hasn['’]?t|haven['’]?t|isn['’]?t|without|unable|whether|if|check|ask|confirm\w*|depends?|ledu|nahi|telidu)\b|లేదు|తెలియ|నిర్ధారి|नहीं|पुष्टि", re.I)
_WELCOMES = re.compile(r"\b(?:visitors?|parents?|family|families|guests?|they)\b[^.!?]*\b(?:welcome|allowed|permitted|free to|can (?:also |certainly |definitely )?(?:eat|dine|enjoy|join|have))\b", re.I)
_DAILY = re.compile(r"\b(?:open|opens|operat\w+)\b[^.!?]*\b(?:daily|every ?day|all days|seven days|all week)\b|\bdaily\b[^.!?]*\bfrom \d", re.I)
_ELSEWHERE = re.compile(r"\b(?:cafeteria|kiosks?|tasty treat|meet and eat|bharat foods)\b", re.I)
_SERVES = re.compile(r"\b(?:multi[\s-]?cuisine|veg\w*|non[\s-]?veg\w*|traditional|fast food|quick bites|snacks?|juices?|beverages|biryani|indian)\b", re.I)
_ROOMY = re.compile(r"\b(?:spacious|roomy|large enough|big enough|plenty of (?:seat\w*|space|room)|(?:enough|ample) (?:seat\w*|space|room))\b", re.I)
_OFFICIAL = re.compile(r"\bconfirmed update\b|\b(?:is|are) not known\b|\b(?:has not|hasn['’]t|have not|haven['’]t) (?:yet )?(?:been )?confirmed\b|\bofficial information\b|"
                       r"\b(?:is|are) not (?:yet )?(?:specified|mentioned|listed|provided|published|available here)\b", re.I)
_DENIES = re.compile(r"\b(?:(?:do|does)(?:n['’]t| not) (?:have|offer|accept|take|provide|use)|there (?:is|are)(?: no|n['’]t(?: any)?)|(?:has|have|with) no)\s+(?:an? |any |the |separate |free )*" + _CLAIMS.pattern[2:], re.I)
_ADMISSION = re.compile(r"\b(?:your|chosen|preferred|which) (?:chosen |preferred )?(?:programme|program|course|branch)\b|\badmissions? (?:office|team|department|desk)\b|\b833 ?100 ?3030\b", re.I)
_OPENLY = re.compile(r"n['’]t\b|\bcannot\b|\bnot\b|\bno (?:details?|information)\b|\bwhether\b|\bledu\b|\bteliyadu\b|\btelidu\b|\bnahi\w*|\bpata\b|లేదు|తెలియ|नहीं", re.I)
_INCLUDED = re.compile(r"\binclu\w*|\bcover(?:s|ed)\b|\bpart of\b|\bshamil\b|\bkali[ps]\w*|కలి|शामिल", re.I)
_CLOCK = re.compile(r"\b\d{1,2}(?:[:.]\d\d)? ?[ap]\.?m\b", re.I)


_REFUSES = re.compile(r"\b(?:can(?:not|['’]t)?|able to) only (?:help|assist|answer)\b|\bonly (?:help|assist) (?:you )?with\b|\bcan(?:not|['’]t) help (?:you )?with\b|\boutside (?:what|my)\b", re.I)
_PURE = re.compile(r"\b(?:serves?|offers?|has|have|provides?|sells?|is)\b[^.!?\n]{0,25}\bpure(?:ly)?[\s-]+veg\w*", re.I)
_ADVISES = re.compile(r"\b(?:choose|pick|select|enjoy|try|have|eat|drink|go for|opt for|stick (?:to|with)|suitable|good (?:choice|option)s?)\b[^.!?]*"
                      r"\b(?:juices?|meals?|salads?|soups?|fast food|quick bites|snacks?|sweets?|desserts?|beverages?|biryani|refreshments)\b", re.I)
_OFTEN = re.compile(r"\b(?:frequently|regularly|often|usually|commonly|typically|generally) (?:be )?(?:served|available|offered|sold|prepared|on the menu)\b|"
                    r"\b(?:served|available|offered|sold|prepared|on the menu) (?:frequently|regularly|often|usually|most days)\b", re.I)
_FOR_ALL = re.compile(r"\bopen (?:to|for) (?:everyone|everybody|anyone|all(?! \w))\b", re.I)


def faults(words: str, meal: Meal) -> list[str]:
    """Statements in the model's words that the facts don't support. Any of them sends the plain checked sentence instead."""
    lines, _, _ = facts_for(meal)
    known = " ".join(lines).casefold()
    found = []
    if (promise := _PROMISE.search(words)) and not _NEGATES.search(_sentence(words, promise.start()).split(promise[0])[0]):
        found.append(f"promise: {promise[0]}")
    if "visitors" in meal.topics and (host := _WELCOMES.search(words)) and not re.search(r"\bsubject to\b|\bdepends?\b|\bcheck\b|\bconfirm\b|\bask\b", _sentence(words, host.start()), re.I):
        found.append(f"visitors: {host[0][:60]}")
    if (daily := _DAILY.search(words)) and not re.search(r"\bnot\b|n['’]t\b|\bwhether\b|\bif\b", _sentence(words, daily.start()), re.I):
        found.append(f"days: {daily[0][:60]}")
    if refused := _REFUSES.search(words):
        found.append(f"refusal: {refused[0]}")            # every question that reaches this step is about food on campus
    if (pure := _PURE.search(words)) and not _OPENLY.search(_sentence(words, pure.start())):
        found.append(f"kitchen: {pure[0][:60]}")          # vegetarian dishes, not a vegetarian-only kitchen
    if "allergy" in meal.topics and (advice := _ADVISES.search(words)):
        found.append(f"health: {advice[0][:60]}")         # what suits a medical condition is not ours to say
    if often := _OFTEN.search(words):
        found.append(f"days: {often[0]}")                 # nobody has said how often anything is on the menu
    if "hours" in meal.topics and "canteen" in meal.places:
        if not _OPENLY.search(words):
            found.append("hours: the canteen's own are not known")      # the cafeteria's hours alone would pass for the canteen's
        if re.search(r"\bmenu\b", words, re.I) and not {"item", "menu", "biryani", "drinks", "regional"} & set(meal.topics):
            found.append("hint: the menu, for a question about hours")
    if everyone := _FOR_ALL.search(words):
        found.append(f"visitors: {everyone[0]}")          # day scholars, hostel students and staff; visitors are not known
    if denied := _DENIES.search(words):
        found.append(f"denial: {denied[0]}")              # "not known" is not "there is none"
    if "difference" not in meal.topics and re.match(r"\s*[-*•]\s", words) and len(re.findall(r"^\s*[-*•]\s", words, re.M)) == 1:
        found.append("layout: one bullet point")
    if office := _ADMISSION.search(words):
        found.append(f"admission: {office[0]}")
    if official := _OFFICIAL.search(words):
        found.append(f"wording: {official[0]}")
    if (roomy := _ROOMY.search(words)) and roomy[0].casefold() not in known:
        found.append(f"size: {roomy[0]}")
    for place in _ELSEWHERE.finditer(words):
        around = _sentence(words, place.start())
        if not re.search(r"\bcanteen\b", around, re.I) and _SERVES.search(around) and not _OPENLY.search(around):
            found.append(f"menu of {place[0]}")
            break
    if (meal.claim or {"certificate", "comfort"} & set(meal.topics)) and not _OPENLY.search(words):
        found.append("claim: not answered")               # "My senior said 30 rupees" needs "I don't have the price list"
    if meal.places == ("mess",) and "price" in meal.topics and not _INCLUDED.search(words):
        found.append("price: the mess is included in the hostel fee")
    squeeze = lambda clock: re.sub(r"[\s.]", "", clock.casefold()).replace(":00", "")
    if extra := {squeeze(c) for c in _CLOCK.findall(words)} - {squeeze(c) for c in _CLOCK.findall(known)}:
        found.append(f"time: {sorted(extra)[0]}")
    if (price := _BOT_PRICE.search(words)) and price[0].casefold() not in known and not _NEGATES.search(_sentence(words, price.start())):
        found.append(f"price: {price[0]}")
    for claim in _CLAIMS.finditer(words):
        if claim[0].casefold() not in known and not _NEGATES.search(_sentence(words, claim.start())):
            found.append(f"claim: {claim[0]}")
    for dish in [*_DISH.finditer(words), *_DRINK.finditer(words)]:
        name = dish[0].casefold().rstrip("s")
        if name in known or _GENERIC_DRINK.fullmatch(dish[0]) or re.search(places._BIRYANI, name, re.I) and "biryani" in " ".join(_confirmed("biryani")[0]).casefold():
            continue
        around = _sentence(words, dish.start())
        if name not in (meal.item or "").casefold() and _DISH.fullmatch(dish[0]) and not _OPENLY.search(around):
            found.append(f"dish: {dish[0]} (not asked)")       # an example of the model's own, even with "it depends"
        elif not _HEDGE.search(around) and not _HEDGE.search(_sentence(words, dish.start(), after=1)):
            found.append(f"dish: {dish[0]}")
    return found


def _sentence(text: str, at: int, *, after: int = 0) -> str:
    """The sentence around a position; after=1 for the one that follows it."""
    spans, start = [], 0
    for end in [m.end() for m in re.finditer(r"[.!?।](?=\s|$)|\n", text)] + [len(text)]:
        spans.append((start, end))
        start = end
    index = next((i for i, (a, b) in enumerate(spans) if a <= at < b), len(spans) - 1) + after
    return text[slice(*spans[index])] if index < len(spans) else ""


# ---- without the model ----

_ON = {"today": "today", "tomorrow": "tomorrow", "weekend": "at weekends", "weekday": "on weekdays", "holiday": "on holidays", "festival": "on festival days"}


def plain(meal: Meal) -> tuple[str, bool]:
    """(a checked sentence for this question, whether it is in the student's language)."""
    lines, native = [], True
    book = wording.book(BOOK)["lines"]
    region = meal.region or ""
    if elsewhere(meal):
        name = "Central Cafeteria" if meal.places[0] == "cafeteria" else "food kiosks"
        hours = " ".join(line for line in _confirmed("hours")[0] if name in line)
        text, native = wording.line("elsewhere" if set(meal.topics) - {"about", "hours", "where", "count"} else "elsewhere_hours", book=BOOK, hours=hours)
        return text.strip(), native
    for topic in meal.topics:
        if topic in ("item", "biryani") and "price" in meal.topics:
            continue                                        # "How much is a dosa?" is about the price
        key = topic
        if topic == "item" and meal.item:
            key = "item"
        elif topic == "drinks" and meal.item and not _GENERIC_DRINK.fullmatch(meal.item):
            key = "drink_item"
        elif topic == "regional":
            key = "regional" if region in _CONFIRMED_REGIONS else "international" if region == "international" else "region_other"
        elif topic == "hours" and meal.day and meal.day != "daily":
            key = "hours_day"
        elif topic == "price":
            key = "price_mess" if meal.places == ("mess",) else "price_item" if meal.item else "price"
        elif topic == "taste" and "mess" in meal.places:
            key = "mess_taste" if meal.places == ("mess",) else "taste_both"
        if meal.places == ("mess",) and topic in ("mess", "about", "menu", "item", "regional", "drinks", "veg", "nonveg", "quick", "people"):
            key = "mess"
        if topic in ("access", "green") and (facts := _confirmed(topic)[0]):
            lines.append(facts[0])
            native = False
            continue
        if key not in book:
            continue
        text, ok = wording.line(key, book=BOOK, item=meal.item or "that dish", region=region, diet=meal.diet or "that kind of", hours=" ".join(_confirmed("hours")[0]),
                                day=_ON.get(meal.day or "", f"on {(meal.day or '').title()}"))
        lines.append(text)
        native = native and ok
        if len(lines) == 2 or key in ("about", "menu", "mess", "difference"):
            break
    if not lines:
        text, native = wording.line("about", book=BOOK)
        lines = [text]
    return " ".join(dict.fromkeys(lines)), native


# ---- after the answer ----

_CHIPS = {"menu": "Explore food options", "drinks": "Fresh juices & beverages", "mess": "Hostel food & mess", "life": "Campus life", "sports": "Sports facilities", "clubs": "Student clubs",
          "visit": "Book a campus visit", "rooms": "Hostel room options", "times": "Mess timings", "fees": "Hostel fees"}
_NEXT = {"about": ("menu", "drinks", "life"), "menu": ("drinks", "life"), "regional": ("drinks", "menu"), "item": ("menu", "drinks"), "biryani": ("menu", "drinks"), "drinks": ("menu", "life"),
         "quick": ("drinks", "menu"), "veg": ("menu", "drinks"), "nonveg": ("menu", "drinks"), "meal": ("menu",), "mess": ("times", "rooms"), "difference": ("times", "menu"), "social": ("menu", "sports", "clubs"),
         "visitors": ("visit",), "people": ("menu", "drinks"), "taste": ("menu", "drinks"), "hygiene": ("menu",), "price": ("menu",)}


def suggestions(meal: Meal) -> list[str]:
    """Two or three things worth reading next: never the subject just answered, one already covered, or a button seen before."""
    done = {*meal.told, *meal.topics} | ({"menu"} if "about" in meal.told else set())
    wanted = ("fees", "times") if meal.places == ("mess",) and "price" in meal.topics else _NEXT.get("mess" if meal.places == ("mess",) else meal.topics[0], ())
    keys = [k for k in wanted if k not in done] if not elsewhere(meal) else ["menu", "life"]
    if set(meal.places) & {"mess"} and meal.places != ("mess",) and "mess" not in done:
        keys.append("mess")
    return [c for k in keys if (c := _CHIPS[k]) not in meal.shown][:3]


def after(meal: Meal, message: str, chips: list[str], state: dict) -> dict:
    """The state to keep: which place is being talked about, what was told, and the student's own preferences."""
    told = list(dict.fromkeys([*meal.told, *meal.topics, *(["menu"] if "about" in meal.topics else [])]))[-20:]
    aspect = next((a for a, t in (("price", "price"), ("hours", "hours"), ("menu", "menu"), ("where", "where"), ("quality", "taste")) if t in meal.topics), "about")
    asked = places.Asked(meal.places, None if meal.item and aspect == "about" else aspect, meal.item, day=meal.day)
    return {KEY: {"said": message, "places": list(meal.places), "topics": list(meal.topics), "told": told, "student": meal.student,
                  "shown": list(dict.fromkeys([*(state.get(KEY) or {}).get("shown", ()), *chips]))[-12:]},
            places.KEY: {**asked.saved(), "said": message}}


def open_question(meal: Meal, message: str) -> str | None:
    """The unconfirmed detail for the staff list, with its place, or None when everything asked is known."""
    if not facts_for(meal)[1]:
        return None
    place = "the hostel mess" if meal.places == ("mess",) else "the SRU canteen"
    return f"{re.sub(r'[?.! ]+$', '', message.strip())} (about {place})?"


def answered(message: str, state: dict) -> bool:
    """This message had a food answer: nothing about admission or another subject is asked after it."""
    return (state.get(KEY) or {}).get("said") == message


def note(message: str) -> str:
    """The food facts for a message that also asks about something else; the main answer uses them. '' when no food is named."""
    if re.search(r"\bfood[\s-]?(?:tech\w*|science|processing|engineering)\b", message or "", re.I) or not names_food(message):
        return ""
    text = lingo_normalize.understood(message)
    if not _CANTEEN.search(text) and re.search(rf"{places._VENUES['mess']}|\bhostels?\b", text, re.I):
        if not (_region(text) or _DISH.search(text) or re.search(r"\b(?:menu|foods?|cuisines?|dish(?:es)?)\b", text, re.I)):
            return ""
        return "HOSTEL MESS: " + " ".join(_confirmed("mess")[0]) + " Whether a dish is served on a particular day depends on the mess menu."
    topics = [name for name, pattern in _TOPICS if name in ("hygiene", "social", "people", "price", "hours") and pattern.search(text)]
    meal = Meal(("canteen",), tuple(["menu", *(["regional"] if _region(text) else []), *(["drinks"] if _DRINK.search(text) else []), *topics]))
    lines, unknown, _ = facts_for(meal)
    return "CAMPUS CANTEEN: " + " ".join(lines) + (" Not known: " + "; ".join(u for u in unknown) + "." if unknown else "") + " Never name a dish as served unless it is named here, and do not rate the food yourself."
