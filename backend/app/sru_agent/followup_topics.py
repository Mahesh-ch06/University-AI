"""Low-cardinality analytics labels. Never aggregate free text or contact fields."""
import re

GENERAL = "General callback"
OTHER = "Other enquiries"
BUDDY = "SRU Buddy"
_RULES = (
    (BUDDY, r"\bwho\b.{0,30}\bstudent ambassadors?\b|\bbuil[td]\b.{0,60}\bstudent ambassadors?\b|\bstudent ambassadors?\b.{0,60}\bbuil[td]\b|"
            r"\b(?:built|made|created|developed)\s+(?:you|(?:sru\s+)?buddy|this\s+(?:website|app|chat\s?bot))\b"),
    ("Placement median", r"\bmedian\b"),
    ("Students placed", r"\b(?:placed|hired|students selected)\b"),
    ("Internships", r"internship|stipend|ఇంటర్న్|इंटर्न"),
    ("Campus food", r"\bcanteens?\b|cafeteria|\bkiosks?\b|క్యాంటీన్|कैंटीन"),
    ("Hostel meals", r"\b(?:meals?|food(?!\s*tech)|mess|menu|breakfast|lunch|dinner|chicken|non[- ]?veg(?:etarian)?)\b"),
    ("Hostel laundry", r"laundry|washing machine"),
    ("Campus life", r"\b(?:gym|cricket|badminton|swimming|wi-?fi|parking)\b"),
    ("Hostel facilities", r"hostel|accommodation|హాస్టల్|हॉस्टल"),
    ("Campus visits", r"campus visit|visit.*campus|wheelchair|campus tour"),
    ("Seat availability", r"\bseats?\b"),
    ("Scholarships", r"scholarship|concession|స్కాలర్|छात्रवृत्ति"),
    ("Fees", r"\bfees?\b|tuition|ఫీజు|फीस"),
    ("Transport", r"transport|\bbus\b"),
    ("Placements", r"placement|package|\blpa\b|recruiter|ప్లేస్|प्लेस"),
    ("Admissions", r"admission|అడ్మిషన్|प्रवेश"),
    ("Programmes", r"course|programme|speciali[sz]ation"),
    ("Campus life", r"\b(?:biryani|juice|coffee|tea|snacks?|dish(?:es)?|sports?(?!\s+quota)|library|reading hall|"
                    r"clubs?|events?|fests?|atm|stationery|shops?|store)\b|బిర్యానీ|बिरयानी"),
)
# Everyday details. The answer says when one is not confirmed, and that is enough: nobody is offered a phone call about
# the biryani (SRU, 23 Dec 2026). A student who asks for a call still gets one, and staff still see the question.
EVERYDAY = {"Campus food", "Hostel meals", "Hostel laundry", "Campus life", BUDDY}
TOPICS = {GENERAL, OTHER, "Placement averages", *(label for label, _ in _RULES)}


def classify(question: str, active: str | None = None, answer: str = "") -> str:
    if question == "General admissions callback":
        return GENERAL
    label = next((name for name, pattern in _RULES if re.search(pattern, question, re.I)), OTHER)
    if label == OTHER and len(question.split()) <= 6 and (
        active == "placements" or re.search(r"placement|\blpa\b|average package", answer, re.I)
    ):
        label = "Placements"
    if label == "Placements" and re.search(r"\b(?:average|avg)\b", question + " " + answer, re.I):
        return "Placement averages"
    return label
