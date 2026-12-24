"""Is programme X offered? One answer, read from the official 2027-28 fee card (docs/93).

13 Dec 2026 (owner): "whenever user asks, if we have it, it should mention we have it. Like someone asked, we
have agriculture. It said that no." and "look into the new programs and delete all the previous". So:

- a programme on the fee card (or one of its listed specialisations) is answered "Yes, SR University offers ...";
- a programme that is not on the card is answered plainly, with the closest programmes that are on it;
- the model is told the same (``model_note``), so it never confirms a programme the card does not list (M.Sc
  Physics, B.Tech IT...) or denies one that it does (agriculture).

Everything is read from ``fee_policy_2027_28.json`` through ``fees``: no programme names are kept here except the
ones that are NOT on the card.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import fees


@dataclass(frozen=True)
class NotOnCard:
    label: str                          # what the student asked for, as a readable name
    alternatives: tuple[str, ...]       # closest programmes on the card (keys, or "key:part" for one half of a name)
    career: str = ""                    # "biology, healthcare and drug-discovery careers"
    kind: str = "programme"             # "programme" | "specialisation"
    lead: str = ""                      # an extra true sentence (online: "SRU's programmes are full-time ...")
    plural: bool = False                # "Online programmes aren't ..."


@dataclass(frozen=True)
class Offered:
    keys: tuple[str, ...]               # programmes on the card that answer the question
    specialisation: str | None = None   # the card specialisation the student named, if any
    degree: str | None = None           # "btech", "bsc"...: the student named only a degree
    unlisted_alias: str | None = None   # "bba fintech": a name the card does not print under that programme
    spec_miss: tuple[str, list[str]] | None = field(default=None)   # ("Robotics and Automation", [...])


# Alternatives that are one half of a two-programme card entry ("B.Tech Engineering Physics ... / B.Tech Applied
# Chemistry ...", "M.Sc. (Computer Science) / M.Sc. Agriculture (...)").
_PART = {"btech_engg_physics:physics": ("btech_engg_physics", 0), "btech_engg_physics:chemistry": ("btech_engg_physics", 1),
         "msc:cs": ("msc", 0), "msc:agri": ("msc", 1)}

_ALT_OF = {v: k for k, v in _PART.items()}
_LIFE_SCIENCE = ("btech_biotech", "btech_engg_physics:chemistry", "btech_food_tech", "bsc_agri")
_BIO_CAREERS = "biology, healthcare and life-science careers"

# Not on the 2027-28 fee card. Patterns run on fees' normalised text (lower case, dots removed, "b.tech" -> "btech").
# Order matters: the more specific entries (MBA/BBA/B.Sc/M.Sc/M.Tech variants) come before single words.
_NOT_ON_CARD: tuple[tuple[str, NotOnCard], ...] = (
    (r"\bmba (?:in )?(?:health ?care|hospital|pharma\w*|international business|tourism|travel|aviation|banking|"
     r"insurance|it|systems|event management)\b",
     NotOnCard("This MBA specialisation", ("mba", "mba_agri"), "management careers", "specialisation")),
    (r"\bbba (?:in )?(?:aviation|logistics|tourism|international business|it|banking)\b",
     NotOnCard("This BBA specialisation", ("bba_specialised", "bba", "bsc_hospitality"), "management careers", "specialisation")),
    (r"\bmtech (?:in )?(?:structural|software|geotech\w*|transportation|highway|environmental|cad ?cam|machine design|"
     r"power systems?|communication|digital communication|cyber ?security|robotics|renewable|electric vehicles?|"
     r"water resources|chemical|biotech\w*|computer networks?|cloud|iot|nano\w*|production)\b",
     NotOnCard("This M.Tech specialisation", ("mtech",), "postgraduate engineering", "specialisation")),
    (r"\bmsc (?:in )?(?:physics|chemistry|organic chemistry|maths|mathematics|statistics|biotech\w*|micro\w*|biochem\w*|"
     r"zoology|botany|data science|it|information technology|food science|forensic\w*|psychology|electronics|"
     r"nutrition|environmental science|geology)\b",
     NotOnCard("This M.Sc subject", ("msc:cs", "msc:agri"), "postgraduate science", "programme")),
    (r"\bbsc (?:in )?(?:hons )?(?:biotech\w*|micro\w*|biochem\w*|genetics|zoology|botany|forensic\w*)\b",
     NotOnCard("This B.Sc subject", ("btech_biotech", "bsc_agri", "bsc_chemistry"), _BIO_CAREERS)),
    (r"\bbsc (?:in )?(?:hons )?(?:statistics|data science|it|information technology)\b",
     NotOnCard("This B.Sc subject", ("bsc_maths_ai", "bsc_cs", "bca"), "computing and data careers")),
    (r"\bbsc (?:in )?(?:hons )?(?:nutrition|food science|home science)\b",
     NotOnCard("This B.Sc subject", ("btech_food_tech", "bsc_agri"), "food and nutrition careers")),
    (r"\bbsc (?:in )?(?:hons )?(?:horticulture|forestry)\b",
     NotOnCard("This B.Sc subject", ("bsc_agri", "msc:agri"), "agriculture careers")),
    (r"\bbsc (?:in )?(?:hons )?(?:electronics)\b",
     NotOnCard("This B.Sc subject", ("btech_ece", "bsc_physics"), "electronics careers")),
    (r"\bbsc (?:in )?(?:hons )?(?:fashion|animation)\w*",
     NotOnCard("This B.Sc subject", ("bdes",), "design careers")),
    (r"\bbsc (?:in )?(?:hons )?(?:psychology|nursing)\b",
     NotOnCard("This B.Sc subject", ())),
    (r"\bforensic science\b", NotOnCard("Forensic science", ("btech_biotech", "bsc_chemistry"), _BIO_CAREERS)),
    (r"\bpharm\w*|\bpharm d\b", NotOnCard("Pharmacy (B.Pharm / Pharm.D)", _LIFE_SCIENCE,
                                          "biology, healthcare and drug-discovery careers")),
    (r"\bmbbs\b|\bbds\b|\bdental\b|\bbams\b|\bbhms\b|\bmedical (?:course|degree|seat)s?\b|\bmedicine\b",
     NotOnCard("MBBS / medicine", _LIFE_SCIENCE, _BIO_CAREERS)),
    (r"\bphysiotherapy\b|\bbpt\b|\bparamedical\b|\ballied health\b|\boptometry\b|\blab technician\b",
     NotOnCard("Physiotherapy / paramedical courses", _LIFE_SCIENCE, _BIO_CAREERS, plural=True)),
    (r"\bnursing\b|\bgnm\b", NotOnCard("Nursing", ("btech_biotech", "btech_food_tech", "btech_engg_physics:chemistry",
                                                   "bsc_agri"), "biology and health-science careers")),
    (r"(?<!in )\blaw\b|\bllb\b|\bllm\b", NotOnCard("Law (LLB)", ())),
    (r"\bb ?arch\b|(?<!computer )(?<!campus )\barchitecture\b",
     NotOnCard("Architecture (B.Arch)", ("bdes", "btech_civil"), "design and built-environment careers")),
    (r"\bonline (?:course|degree|programme|program|class)e?s?\b|\bdistance (?:education|learning|course|mode|degree)s?\b|"
     r"\bcorrespondence\b|\bopen university\b",
     NotOnCard("Online / distance programmes", (), lead="SRU's programmes are full-time and on campus.", plural=True)),
    (r"\bdiploma (?:course|programme|program)s?\b|\bpolytechnic (?:course|programme|program)s?\b",
     NotOnCard("Diploma / polytechnic programmes", (), plural=True)),
    (r"\binformation technology\b|\bbtech (?:in )?it\b|\bit (?:branch|engineering)\b",
     NotOnCard("B.Tech Information Technology (IT)", ("btech_cse", "bca", "bsc_cs"), "software and IT careers")),
    (r"\bchemical engineering\b|\bbtech (?:in )?chemical\b|\bchemical branch\b",
     NotOnCard("B.Tech Chemical Engineering", ("btech_engg_physics:chemistry", "btech_biotech", "btech_food_tech"),
               "chemistry-based engineering careers")),
    (r"\baero(?:nautical|space|nautics)?\b|\baviation\b",
     NotOnCard("Aeronautical / aerospace engineering", ("btech_engg_physics:physics", "btech_mech"),
               "aerospace and space careers")),
    (r"\bautomobile\b|\bautomotive\b", NotOnCard("Automobile engineering", ("btech_mech", "btech_eee"),
                                                 "automotive careers")),
    (r"\bmechatronics\b", NotOnCard("Mechatronics", ("btech_ai_robotics", "btech_mech"),
                                    "robotics and automation careers")),
    (r"\bbiomedical\b", NotOnCard("Biomedical engineering", ("btech_biotech", "btech_ece"),
                                  "healthcare-technology careers")),
    (r"\binstrumentation\b|\beie\b", NotOnCard("Electronics and Instrumentation", ("btech_ece", "btech_eee"),
                                               "electronics careers")),
    (r"(?<!data )\bmining\b", NotOnCard("Mining engineering", ("btech_civil", "btech_mech"), "engineering careers")),
    (r"\bpetroleum\b", NotOnCard("Petroleum engineering", ("btech_mech", "btech_engg_physics:chemistry"),
                                 "engineering careers")),
    (r"\bmarine engineering\b|\bnaval\b", NotOnCard("Marine engineering", ("btech_mech",), "engineering careers")),
    (r"\bmetallurg\w*", NotOnCard("Metallurgical engineering", ("btech_mech", "btech_engg_physics:chemistry"),
                                  "engineering careers")),
    (r"\btextile\b", NotOnCard("Textile engineering", ("btech_mech", "bdes"), "engineering and design careers")),
    (r"\bagricultur\w* engineering\b|\bbtech (?:in )?agri\w*|\bprecision agriculture\b",
     NotOnCard("B.Tech in agriculture (including CSE with AI & Precision Agriculture)",
               ("bsc_agri", "btech_food_tech", "msc:agri", "mba_agri"), "agriculture careers")),
    (r"\bcloud computing\b|\biot\b|\binternet of things\b|\bblockchain\b|\bfull ?stack\b|\bgaming\b|"
     r"\bgame (?:design|development)\b|\bar ?vr\b|\bar (?:and|&) vr\b",
     NotOnCard("This field", ("btech_cse", "btech_ece"), "computing careers", "specialisation")),
    (r"\bjournalism\b|\bmass comm\w*|\bmedia studies\b|\bfilm making\b|\bfilm making\b|\banimation\b|\bvfx\b|"
     r"\bfine arts\b|\bbfa\b",
     NotOnCard("Journalism / media / fine arts", ("bdes", "bba"), "creative and media careers")),
    (r"\bpsychology\b", NotOnCard("Psychology", ())),
    (r"\bba (?:in )?(?:english|economics|history|psychology|telugu|hindi|political science|sociology|journalism|"
     r"literature)\b|\bbachelor of arts\b|(?<!and )(?<!& )\bhumanities\b|\barts (?:course|degree|stream|group)s?\b|\bba course\b",
     NotOnCard("This BA subject", ("bba", "bcom", "bdes"), "arts, business and commerce careers")),
    (r"\bma (?:in )?(?:english|economics|history|psychology|telugu|hindi|political science|sociology|journalism|"
     r"literature)\b|\bmaster of arts\b", NotOnCard("This MA subject", ())),
    (r"\bm ?com\b|\bmaster of commerce\b", NotOnCard("M.Com", ("mba",), "postgraduate business careers")),
)

# The subject the student named, for the label of a B.Sc / M.Sc / M.Tech / MBA / BBA variant ("M.Sc Physics").
_VARIANT = re.compile(r"\b(mba|bba|mtech|msc|bsc|ma|ba) (?:in )?(?:hons )?([a-z][a-z& ]{1,30}?)(?= (?:course|programme|program|"
                      r"degree|available|offered|offer|at|in|is|are|do|does|for|fees?|admission|eligibility|unda|undha|hai|kya)\b|"
                      r"\s*$)")
_DEGREE_LABEL = {"mba": "MBA", "bba": "BBA", "mtech": "M.Tech", "msc": "M.Sc", "bsc": "B.Sc", "ma": "MA", "ba": "BA"}
_DEGREE_KEY = {"mba": "mba", "bba": "bba", "mtech": "mtech", "msc": "msc"}

# A campus facility, club or event, not a programme: "is there a pharmacy on campus", "music club", "law against
# ragging". Skipped unless a course word is also there ("law course on campus").
_NON_COURSE = re.compile(r"\b(?:club|clubs|society|team|fest|festival|events?|competitions?|band|studio|hall|ground|"
                         r"court|gym|facility|facilities|shop|store|clinic|hospital|dispensary|hostel|campus|near|nearby|"
                         r"canteen|mess|ambulance|first aid|doctors?|library|books?|journals?|magazine|room|centre|"
                         r"center|lab|labs|ragging|rules?|act|order|network|wifi|signal)\b")
_COURSE_WORD = re.compile(r"\b(?:course|courses|degree|degrees|programme|programmes|program|programs|branch|branches|"
                          r"stream|speciali[sz]ation|study|studies|studying|admission|admissions|seat|seats|bachelor|"
                          r"master|ug|pg|btech|bsc|msc|mtech|mba|bba|ba|ma|llb|engineering|diploma|join|joining)\b")

# "Do you have X?", "is X available?", "X unda?" (Telugu), "X hai kya?" (Hindi).
_AVAILABILITY = re.compile(
    r"\b(?:do|does)\s+(?:you|u|ur|sru|sr\s*u|sr\s+university|the\s+(?:university|college)|your\s+(?:university|college))"
    r"\s+(?:guys\s+)?(?:have|offer|provide|run|teach|conduct)\b|"
    r"\b(?:is|are)\s+there\b|\b(?:available|availability|offered|offering|offers?)\b|"
    r"\b(?:u|you)\s+(?:have|got)\b|\bhave\s+you\s+got\b|"
    r"\bund(?:a|aa|i|ha|hi)\b|\bunnaya\b|\bunnai\b|\bhai\s*(?:kya|na)\b|\bhe\s*kya\b|\bmil(?:ta|ega|egi)\b|"
    r"\bany\s+\w+(?:\s+\w+)?\s+(?:course|programme|program|degree|branch)s?\b", re.IGNORECASE)
# Anything else asked in the same message (fees, eligibility, placements, "which ..."): the model answers that,
# with the programme check in its notes.
_OTHER_ASK = re.compile(
    r"\b(?:fees?|cost|tuition|price|scholarships?|concessions?|eligib\w*|criteria|placements?|packages?|salary|"
    r"salaries|hostel|cut\s*-?\s*off|ranks?|seats?|intake|syllabus|curriculum|subjects?|duration|how|what|why|when|"
    r"which|where|who|compare|vs|versus|better|best|scope|future|careers?|jobs?|labs?|faculty|apply|documents?|"
    r"deadline|last\s+date|entrance|exam|minimum|marks|percentage|lateral|quota|nri|loan|refund|bus|transport|"
    r"students?|bipc|mpc|pcb|pcm|mec|cec|hec|can\s+i|eligible|after)\b",
    re.IGNORECASE)
# The broad gate for a "not on the card" answer (as before v4.21): any course-ish question naming it.
_COURSE_ASK = re.compile(r"\b(?:do\s+you|do\s+u|is\s+there|are\s+there|does\s+sru|offer\w*|available|have|course|"
                         r"courses|programme|program|admission|degree|branch|study|studying|join|joining|seats?|fees?|"
                         r"unda|undha|hai\s*kya)\b", re.IGNORECASE)

# Names the card does not print under a programme it does list: answered "SRU offers X; the card doesn't name Y".
_UNLISTED_ALIASES = {"bba fintech": "bba_specialised",
                     "bba digital marketing": "bba_specialised", "bba hospitality and event management": "bba",
                     "bba hospitality": "bba"}
# Everyday names for a card programme that are not its aliases.
# ("hotel management" keeps its own quick answer with the fee: quick_facts._hospitality)
_SYNONYMS = ((r"\bbsc computers?\b", "bsc_cs"),
             (r"\bbsc maths?\b|\bbsc mathematics\b", "bsc_maths_ai"))
_DEGREE_ONLY = ((r"\bbtech\b|\bengineering\b", "btech"), (r"\bbsc\b", "bsc"))


def _norm(message: str) -> str:
    return fees._normalise(message or "")


# A facility named with a degree ("library for MBA", "wifi in the B.Tech block", "hostel for B.Tech") is about the
# facility: only a course noun ("course", "programme", "branch") makes it a programme question again.
_FACILITY = re.compile(r"\b(?:hostels?|canteen|mess|gym|library|rooms?|bus|buses|transport|wifi|clubs?|fest|events?|"
                       r"ground|block|placements?|labs?|uniform|timings?|holidays?|exams?)\b")
_COURSE_NOUN = re.compile(r"\b(?:course|courses|degree|degrees|programme|programmes|program|programs|branch|branches|"
                          r"stream|speciali[sz]ation|speciali[sz]ations)\b")


def _course_context_ok(low: str) -> bool:
    if _FACILITY.search(low) and not _COURSE_NOUN.search(low):
        return False
    return not _NON_COURSE.search(low) or bool(_COURSE_WORD.search(low))


# Words after a degree that name no subject: "is MBA available", "MBA course at SRU".
_NOT_A_SUBJECT = {"available", "availble", "avilable", "offered", "offer", "offers", "course", "courses", "programme",
                  "program", "programs", "programmes", "there", "here", "sru", "now", "this", "that", "year", "college",
                  "university", "seat", "seats", "admission", "admissions", "degree", "please", "pls", "ok", "also",
                  "too", "or", "and", "not", "unda", "undha", "hai", "kya", "at", "in", "the", "a", "an", "for", "is"}


def unlisted_subject(key: str, message: str) -> str | None:
    """'do you have M.Tech network security' -> 'Network Security': the subject named after a degree that is neither
    in the card programme's name nor one of its specialisations. None when nothing (or only filler) follows."""
    low = _norm(message)
    m = _VARIANT.search(low)
    if not m or _DEGREE_KEY.get(m.group(1)) != key.split("_")[0]:
        return None
    words = [w for w in m.group(2).split() if w not in _NOT_A_SUBJECT]
    if not words:
        return None
    subject = " ".join(words)
    name = (fees.load_data()["programs"].get(key, {}).get("name") or "").lower()
    if subject in name or fees.named_specialisation(key, subject) or fees.named_specialisation(key, message):
        return None
    return subject.title()


def not_on_card(message: str) -> NotOnCard | None:
    """The programme the student named that is NOT on the 2027-28 fee card, or None."""
    low = _norm(message)
    if not low.strip() or not _course_context_ok(low):
        return None
    for pattern, hit in _NOT_ON_CARD:
        if re.search(pattern, low):
            if hit.label.startswith("This "):
                m = _VARIANT.search(low)
                subject = (f"{_DEGREE_LABEL[m.group(1)]} {m.group(2).strip().title()}" if m else
                           re.search(pattern, low).group(0).strip().title())
                if not m and hit.label.endswith(("BA subject", "MA subject")):
                    subject = "BA (Bachelor of Arts)" if "BA" in hit.label else "MA (Master of Arts)"
                hit = NotOnCard(subject.replace("Hons ", ""), hit.alternatives, hit.career, hit.kind, hit.lead,
                                hit.plural)
            return hit
    return None


def _spec_pattern(spec: str) -> str:
    return fees._BTECH_SPEC_WORDS.get(spec) or fees._SPEC_WORDS.get(spec) or re.escape(spec.lower())


def _named_spec(low: str) -> tuple[str, tuple[str, ...]] | None:
    """(card specialisation, programmes that list it or carry it in their name) named in the text."""
    progs = fees.load_data()["programs"]
    for key in progs:
        for spec in fees.specialisations(key):
            if spec in ("CSE", "Computer Science"):
                continue
            pat = _spec_pattern(spec)
            if not re.search(rf"(?<![a-z])(?:{pat})(?![a-z])", low):
                continue
            listing = [k for k in progs if any(s == spec for s in fees.specialisations(k))]
            by_name = []
            for k in progs:
                if fees.specialisations(k) or k in listing:
                    continue
                for idx, part in enumerate(progs[k]["name"].split(" / ")):
                    if re.search(rf"(?<![a-z])(?:{pat})", part.lower()):
                        by_name.append(_ALT_OF.get((k, idx), k))
                        break
            return spec, tuple(dict.fromkeys(by_name + listing))
    return None


def offered(message: str) -> Offered | None:
    """The card programme(s) the student named, or None. Call ``not_on_card`` first."""
    low = _norm(message)
    if not _course_context_ok(low):
        return None              # "is there a robotics club?" is about the club
    progs = fees.load_data()["programs"]
    key = fees.find_program(message or "")
    for alias, akey in _UNLISTED_ALIASES.items():
        if f" {alias} " in low and akey in progs:
            return Offered((akey,), unlisted_alias=alias)
    if key:
        miss = fees.specialisation_not_offered(key, message)
        if miss:
            return Offered((key,), spec_miss=miss)
        spec = fees.named_specialisation(key, message) or (fees.named_specialisation(key, low) if key else None)
        if spec is None and key.startswith("btech_"):
            spec = next((s for s in fees.specialisations(key)
                         if re.search(rf"(?<![a-z])(?:{_spec_pattern(s)})(?![a-z])", low)), None)
        # a specialisation alias alone ("data science", "vlsi") belongs to several programmes: name them all
        degree_named = any(re.search(rx, low) for rx, _ in _DEGREE_ONLY) or re.search(
            r"\b(?:mtech|msc|mba|bba|bca|mca|bcom|bdes)\b", low)
        if spec and not degree_named:
            found = _named_spec(low)
            if found and found[0] == spec and len(found[1]) > 1:
                return Offered(found[1], specialisation=spec)
        return Offered((key,), specialisation=spec)
    for rx, skey in _SYNONYMS:
        if re.search(rx, low) and skey in progs:
            return Offered((skey,))
    found = _named_spec(low)
    if found:
        return Offered(found[1], specialisation=found[0])
    for rx, degree in _DEGREE_ONLY:
        if re.search(rx, low):
            keys = tuple(k for k in progs if k.startswith(degree + "_"))
            if keys:
                return Offered(keys, degree=degree)
    return None


# "Is there a dress code for MBA?", "Is there any bond in CSE?": the course is only where the thing is asked about.
_A_THING_FOR = re.compile(r"\b(?:is|are|do\s+you\s+have)\s+(?:there\s+)?(?:(?:a|an|any|some|the)\s+)?(?P<thing>[a-z][a-z \-]{2,40}?)\s+(?:for|in|during)\s+", re.I)
_A_COURSE_WORD = re.compile(r"\b(?:courses?|programmes?|programs?|degrees?|branch(?:es)?|speciali[sz]ations?|streams?|seats?|vacanc\w*|options?|admissions?|"
                            r"intake|availability|chance|a\.?i|ml|ai\s?ml|artificial\s+intelligence|machine\s+learning|combined|dual|integrated|weekend|evening|online|part[ -]time)\b", re.I)


def is_availability_question(message: str) -> bool:
    """A pure "do you have X?" question: nothing else (fees, eligibility, "which ...") asked with it."""
    text = message or ""
    if not _AVAILABILITY.search(text) or _OTHER_ASK.search(text):
        return False
    if (about := _A_THING_FOR.search(text)) and not _A_COURSE_WORD.search(about["thing"]) and not offered(about["thing"]) \
            and offered(text[about.end():]) and not getattr(offered(text), "specialisation", None):
        return False
    return len(re.findall(r"[a-z0-9]+", text.lower())) <= 16


def is_course_question(message: str) -> bool:
    return bool(_COURSE_ASK.search(message or ""))


# ------------------------------------------------------------------ names
def alias_label(alias: str) -> str:
    """'bba fintech' -> 'BBA Fintech' (degree in capitals, subject in title case)."""
    first, _, rest = alias.partition(" ")
    degree = {"bba": "BBA", "mba": "MBA", "bsc": "B.Sc", "msc": "M.Sc", "btech": "B.Tech", "mtech": "M.Tech",
              "bca": "BCA", "mca": "MCA", "bcom": "B.Com", "bdes": "B.Des"}.get(first)
    return f"{degree} {rest.title()}".strip() if degree else alias.title()


def display_name(alt: str, full: bool = False) -> str:
    """The programme as the card names it, short enough for a sentence (full: with every specialisation)."""
    progs = fees.load_data()["programs"]
    if alt in _PART:
        key, idx = _PART[alt]
        parts = [p.strip() for p in progs[key]["name"].split(" / ")]
        return parts[idx] if idx < len(parts) else fees.short_name(key)
    if alt == "bsc_agri":
        return f"{fees.short_name(alt)} (ICAR-accredited)"
    name = progs[alt]["name"]
    specs = fees.specialisations(alt)
    if not specs and " / " not in name and len(name) <= 48:
        return name.rstrip(".")
    short = fees.short_name(alt)
    return (f"{short} ({', '.join(specs)})" if specs and (full or len(specs) <= 3) and "(" not in short
            and alt not in ("mtech", "msc") else short)


def chip_name(alt: str) -> str:
    """A short name for a suggestion chip: "B.Tech Applied Chemistry", "B.Sc Hospitality"."""
    if alt in ("msc:cs", "msc:agri"):
        return "M.Sc Computer Science" if alt == "msc:cs" else "M.Sc Agriculture"
    if alt in _PART:
        return display_name(alt).split(" with ")[0].split(" (")[0]
    return {"bsc_hospitality": "B.Sc Hospitality", "bsc_cs": "B.Sc Computer Science",
            "bsc_maths_ai": "B.Sc Mathematics and AI", "bba_specialised": "BBA specialisations",
            "btech_iep": "B.Tech IEP", "mba_agri": "MBA Agri Business", "btech_engg_physics": "B.Tech Engineering Physics",
            }.get(alt, fees.short_name(alt))


def part_named(key: str, message: str) -> str | None:
    """The half of a two-programme card entry the student named: "applied chemistry" -> "btech_engg_physics:chemistry"."""
    low = _norm(message)
    for alt, (k, idx) in _PART.items():
        if k != key:
            continue
        part = fees.load_data()["programs"][k]["name"].split(" / ")[idx]
        words = re.sub(r"^\S+\s*", "", part).split(" with ")[0].split(" (")[0].strip(" ()").lower()
        if words and f" {words} " in low:
            return alt
    return None


def real_key(alt: str) -> str:
    return _PART[alt][0] if alt in _PART else alt


def join_names(names: list[str]) -> str:
    names = [f"**{n}**" for n in dict.fromkeys(names)]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def model_note(message: str) -> str | None:
    """A turn note for the model when the student names a programme that is not on the card."""
    hit = not_on_card(message)
    if not hit:
        return None
    if not hit.alternatives:
        return (f"- PROGRAMME CHECK: {hit.label} is not listed on the current fee card. "
                "Ask Admissions to confirm availability. Do not infer fees or suggest an unrelated degree.")
    alts = ", ".join(display_name(a) for a in hit.alternatives)
    what = "a separate programme or specialisation" if hit.kind == "specialisation" else "a programme"
    return (f"- PROGRAMME CHECK (official 2027-28 fee card): {hit.label} is NOT on SR University's fee card as {what}. "
            f"Say availability needs university confirmation. Do not mention missing sources. "
            f"Never guess fees, eligibility or curriculum and never say SRU offers it. The "
            f"closest programmes on the card: {alts}. Offer those (one short line each) or the Admissions Office.")
