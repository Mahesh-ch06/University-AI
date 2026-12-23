"""Low-cardinality analytics labels. Never aggregate free text or contact fields."""
import re

GENERAL = "General callback"
OTHER = "Other enquiries"
_RULES = (
    ("Placement median", r"\bmedian\b"),
    ("Students placed", r"\b(?:placed|hired|students selected)\b"),
    ("Internships", r"internship|stipend|ఇంటర్న్|इंटर्न"),
    ("Campus food", r"\bcanteens?\b|cafeteria|\bkiosks?\b|క్యాంటీన్|कैंटीन"),
    ("Hostel meals", r"\b(?:meals?|food|mess|menu)\b"),
    ("Hostel laundry", r"laundry|washing machine"),
    ("Hostel facilities", r"hostel|accommodation|హాస్టల్|हॉस्टल"),
    ("Campus visits", r"campus visit|visit.*campus|wheelchair|campus tour"),
    ("Seat availability", r"\bseats?\b"),
    ("Scholarships", r"scholarship|concession|స్కాలర్|छात्रवृत्ति"),
    ("Fees", r"\bfees?\b|tuition|ఫీజు|फीस"),
    ("Transport", r"transport|\bbus\b"),
    ("Placements", r"placement|package|\blpa\b|recruiter|ప్లేస్|प्लेस"),
    ("Admissions", r"admission|అడ్మిషన్|प्रवेश"),
    ("Programmes", r"course|programme|speciali[sz]ation"),
)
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
