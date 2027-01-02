"""Short, exact answers to specific questions the open-question audit found answered badly (v4.15.1).

Every answer comes from the official 2027-28 fee card (fee_policy_2027_28.json: its programmes and `terms`), the verified
facts registry, or identifies the detail that needs university confirmation. Nothing is
added from general knowledge. answer() returns None when the message is not one of these questions.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from . import config, fact_service, fees


@dataclass
class QuickAnswer:
    text: str
    chips: list[str] = field(default_factory=list)
    cards: list = field(default_factory=list)
    # v4.19 (P0-5): True for answers chosen because the question NAMES something (the Ph.D., the Vice-Chancellor),
    # not because it asks for this fact. Such an answer is used only when it covers the question's own words.
    entity_rule: bool = False


def _phone() -> str:
    return config.ADMISSIONS_PHONE


def _fee_increase(message: str) -> QuickAnswer:
    data = fees.load_data()
    key = fees.find_program(message or "")
    terms = data.get("terms") or []
    rule = next((t for t in terms if "increase" in t.lower()), "")
    if key:
        p = data["programs"][key]
        inc = p.get("yearly_increase")
        line = (f"For **{fees.short_name(key)}** the {config.ADMISSION_YEAR} tuition is **{fees.inr(p['tuition_per_year'])}** a year, "
                f"rising by **{fees.inr(inc)}** each year of the course." if inc else "")
    else:
        line = ("Each programme's yearly increase is printed on the fee card (for example B.Tech CSE: "
                f"{fees.inr(data['programs']['btech_cse'].get('yearly_increase', 0))} a year).")
    text = (f"Yes. The official {config.ADMISSION_YEAR} fee card says: \"" + rule + "\" " + line +
            "\n\nFees for students admitted in later years are not published yet.")
    return QuickAnswer(text.strip(), ["Calculate my fee", "Scholarships", "Talk to a counsellor"])


def _fee_value(message: str) -> QuickAnswer:
    average = fact_service.engineering_average()
    average_text = f", an engineering average of **{average}**" if average else ""
    return QuickAnswer(
        "Most students at SR University pay well below the listed tuition:\n\n"
        "• **Merit scholarships up to 40%** of tuition, from Intermediate marks, EAPCET rank or JEE Main percentile\n"
        f"• **{_concessions_summary()}**, for example for siblings of current students, girl students from "
        "other states or sports achievers\n"
        f"• **Placements:** 1,300+ offers{average_text} and a high of ₹51 LPA (Microsoft, 2024)\n"
        "• **Recognition:** NIRF 91st in Engineering, NBA Tier-I B.Tech programmes, the first private university "
        "in Telangana and Andhra Pradesh with ICAR accreditation\n\n"
        "Shall I work out what you would actually pay?",
        ["Calculate my fee", "Special concessions", "Placements"])


def _scholarship_renewal(message: str) -> QuickAnswer:
    return QuickAnswer(
        "SR University hasn’t confirmed whether you need a minimum CGPA to renew "
        "your scholarship. A counsellor can check the renewal rules for your programme and admission year.",
        ["Scholarship slabs", "Calculate my scholarship", "Talk to a counsellor"])


_NON_ADMISSION_BACKLOG = re.compile(
    r"\b(?:placements?|placments?|placed|campus\s+interviews?|interviews?|drives?|recruiters?|hiring|"
    r"internships?|cgpa|arrears?|scholarships?|promot\w*|detain\w*|detention|"
    r"(?:1st|first|2nd|second|3rd|third|4th|fourth|final)\s+year|sem(?:ester)?\s*\d|"
    r"microsoft|amazon|tcs|infosys|accenture|cognizant|servicenow|cisco|wipro|capgemini|deloitte)\b",
    re.I,
)
_EXPLICIT_10_2 = re.compile(r"\b(?:inter|intermediate|12th|10\+2|class\s*12|join\s+sr)\b", re.I)


def _backlogs(message: str) -> QuickAnswer | None:
    if _NON_ADMISSION_BACKLOG.search(message or "") and not _EXPLICIT_10_2.search(message or ""):
        return None
    return QuickAnswer(
        "To join, you need to have **passed 10+2 / Intermediate** with the subjects and minimum marks your "
        "programme asks for. If you have backlogs, clear them in the supplementary exams first; your marks after "
        "passing are the ones that count for eligibility and the merit scholarship.\n\n"
        f"The Admissions Office can tell you the last date to submit your pass certificate ({_phone()}).",
        ["Check my eligibility", "How do I apply?", "Talk to a counsellor"])


def _naac(message: str) -> QuickAnswer:
    return QuickAnswer(
        "SR University reports **NBA Tier-I** for the B.Tech programmes (CSE, ECE, "
        "EEE, ME, CE), **ICAR** accreditation for the School of Agriculture and its B.Sc. (Hons.) Agriculture "
        "programme (the first private university in Telangana and Andhra Pradesh to get it at both levels) and "
        "**UGC 2(f)** recognition under the TS Private Universities "
        "Act 2018, with **NIRF 91st in Engineering**.\n\n"
        "We’re waiting for SR University to confirm its current NAAC grade.",
        ["Rankings", "Why choose SRU?", "Talk to a counsellor"])


def _valid_abroad(message: str) -> QuickAnswer:
    return QuickAnswer(
        "SR University is a **UGC-recognised** state private university (2(f), TS Private Universities Act 2018) and "
        "its B.Tech programmes are **NBA Tier-I** accredited, so its degrees are regular, recognised degrees. "
        "Whether a degree is accepted for a particular job or university abroad is decided by that country or "
        "institution (often through a credential evaluation).\n\n"
        "SRU also has 80+ international collaborations, with 2+2 / 3+1 pathways to partner universities in the "
        f"USA and New Zealand. The Admissions Office can advise on a specific country ({_phone()}).",
        ["Study abroad pathways", "Rankings", "Talk to a counsellor"])


def _weather(message: str) -> QuickAnswer:
    return QuickAnswer(
        "I can't check the weather, sorry. I'm SRU Buddy, here for SR University admissions: programmes, fees, "
        "scholarships, hostel and campus life. What would you like to know?",
        ["Programmes", "Calculate my fee", "Hostel life"])


def _full_form(message: str) -> QuickAnswer | None:
    """"What does SRU stand for?": the owner's answer of 1 Jan 2027, with the society and the official name."""
    from . import fact_service
    if not fact_service.get_fact("fact.about.full_form"):
        return None
    return QuickAnswer("**SRU** stands for **Sri Rajeshwara University**! 🎓\n\nThe **SR** comes from the **Sri Rajeshwara Educational "
                       "Society**, which established the university and has served education since **1976**. Officially, the name is "
                       "written **SR University**.", ["Why choose SRU?", "Rankings", "Leadership"])


_SRU = r"(?:s\.?\s?r\.?\s?u\.?|s\.?\s?r\.?(?:\s+universit\w*)?)(?!\w)"
# The name itself, and nothing that belongs to it: not "the full name of SRU's Vice-Chancellor" or "the meaning of SRU logo"
_ITSELF = (r"(?=\s*(?:$|[?.!,;:)\"]|(?:and|or|in|please|pls|plz|sir|madam|bro|enti|emiti|ante|kya|hai|cheppu\w*|cheppandi|bata\w*|means?)\b))")
_RULES = [
    (re.compile(rf"\bfull\s*(?:form|name)\s+(?:of|for)\s+(?:the\s+)?{_SRU}{_ITSELF}|\b{_SRU}\s*(?:ka|ki|yokka|di|ni)?\s*full\s*(?:form|name){_ITSELF}|"
                rf"\bexpand\s+{_SRU}{_ITSELF}|\bexpansion\s+(?:of|for)\s+{_SRU}{_ITSELF}|\b{_SRU}\s+(?:stands?|short)\s+for{_ITSELF}|"
                rf"\b(?:do|does|did)\s+(?:the\s+)?(?:letters?\s+)?{_SRU}\s+(?:stands?\s+for|means?){_ITSELF}|"
                rf"\bmeaning\s+of\s+(?:the\s+)?(?:name\s+|letters?\s+)?{_SRU}{_ITSELF}|\bwhat\s+is\s+(?:the\s+)?s\.?r\.?\s+in\s+{_SRU}{_ITSELF}|"
                rf"\b{_SRU}\s+(?:ka\s+)?matlab{_ITSELF}|"
                # the same question in Telugu and Hindi script
                r"(?:^|[\s,.!?])(?:SRU|S\.R\.U\.?|SR\s+University|ఎస్\s?\.?ఆర్\s?\.?యూ?|एस\s?\.?आर\s?\.?यू)\s*(?:(?:అంటే|యొక్క|కి|का|की|म्हणजे|चे)\s*)?"
                r"(?:పూర్తి\s+పేరు|ఫుల్\s?(?:ఫామ్|ఫార్మ్|ఫారం)|पूरा\s+नाम|पूर्ण\s+(?:नाम|नाव)|फुल\s?(?:फॉर्म|फार्म))"
                r"(?:\s+(?:ఏమిటి|ఏంటి|చెప్పండి|क्या|है|हैं|काय|आहे|बताइए|बताओ))*\s*[?.!।]*\s*$", re.I),
     _full_form),
    (re.compile(r"\b(?:will|do(?:es)?|is)\b.{0,30}\bfees?\b.{0,25}\b(?:increase|go\s+up|rise|hike|change)\b|"
                r"\bfees?\s+(?:increase|hike|rise)\b|\byearly\s+increase\b|\bincrease\s+(?:in|of)\s+fees?\b", re.I),
     _fee_increase),
    (re.compile(r"\bwhy\b.{0,25}\b(?:fees?|fee\s+structure|cost)\b.{0,20}\b(?:so\s+)?(?:high|costly|expensive|more)\b|"
                r"\b(?:fees?|cost)\b.{0,15}\b(?:too|very|so)\s+(?:high|costly|expensive)\b|\bworth\s+the\s+fees?\b", re.I),
     _fee_value),
    (re.compile(r"\b(?:lose|losing|keep|retain|renew\w*|continue|continued|every\s+year|all\s+(?:4|four)\s+years|"
                r"only\s+(?:for\s+)?(?:the\s+)?first\s+year|next\s+years?|second\s+year)\b.{0,40}\bscholarships?\b|"
                r"\bscholarships?\b.{0,40}\b(?:lose|losing|keep|retain|renew\w*|every\s+year|all\s+(?:4|four)\s+years|"
                r"only\s+(?:for\s+)?(?:the\s+)?first\s+year|next\s+year|if\s+(?:my\s+)?(?:marks|cgpa|grades)\s+(?:drop|fall|go\s+down))\b",
                re.I), _scholarship_renewal),
    (re.compile(r"\b(?:backlogs?|supplementary|supply|compartment|failed(?:\s+in)?)\b.{0,40}\b(?:inter|intermediate|12th|"
                r"join|admission|apply|eligib\w*)\b|\b(?:join|admission|apply|eligib\w*)\b.{0,40}\b(?:backlogs?|"
                r"supplementary|compartment)\b", re.I), _backlogs),
    (re.compile(r"\bnaac\b", re.I), _naac),
    (re.compile(r"\b(?:degree|certificate)s?\b.{0,30}\b(?:valid|recogni[sz]ed|accepted)\b.{0,30}\b(?:abroad|outside\s+india|"
                r"foreign|usa|us|uk|canada|australia|germany|other\s+countries)\b|\bvalid\s+abroad\b", re.I), _valid_abroad),
    (re.compile(r"\bweather\b|\btemperature\s+(?:today|now|outside)\b|\bwill\s+it\s+rain\b", re.I), _weather),
]


# ------------------------------------------------------------------ fees (2027-28 fee card)
def _data():
    return fees.load_data()


def _concessions_summary() -> str:
    """"15 special concessions (₹15,000 to ₹50,000 a year)", counted from the fee card."""
    items = _data().get("special_concessions") or []
    amounts = [int(c.get("amount") or 0) for c in items if c.get("amount")]
    span = f" ({fees.inr(min(amounts))} to {fees.inr(max(amounts))} a year)" if amounts else ""
    return f"{len(items)} special concessions{span}"


def _hostel_rooms() -> str:
    """Every room type on the fee card, dearest first: "AC 2-sharing ₹1,60,000, ..."."""
    h = fees.hostel_per_year()
    return ", ".join(f"{fees.HOSTEL_LABELS.get(k, k).replace(', ', ' ')} {fees.inr(v)}"
                     for k, v in sorted(h.items(), key=lambda kv: -kv[1]))


def _hostel_one_time() -> str:
    ch = _data()["charges"]
    e = ch["electricity_deposit"]
    return (f"registration fee {fees.inr(ch['hostel_registration_fee']['amount'])}, electricity deposit "
            f"{fees.inr(e['non_ac'])} (Non-AC) or {fees.inr(e['ac'])} (AC), and a refundable caution deposit of "
            f"{fees.inr(ch['caution_deposit']['amount'])}")


def _hostel_included(message: str) -> QuickAnswer:
    hostel = _data().get("hostel", {})
    up_to = hostel.get("yearly_increase_up_to")
    return QuickAnswer(
        "No. The hostel is **separate from tuition** and optional. Per year, for boys and girls "
        f"({config.ADMISSION_YEAR} fee card): {_hostel_rooms()}."
        # meals: the approved student-life handbook (the fee card is silent on them)
        + (" Meals are included in the hostel fee." if hostel.get("includes") == "room with meals" else "")
        + f" Paid once: hostel {_hostel_one_time()}."
        + (f" The hostel fee can increase by up to {fees.inr(up_to)} every year." if up_to else "")
        + " Day scholars pay no hostel fee.",
        ["Calculate my fee", "Hostel life", "Hostel deposits"])


def _per_semester(message: str, program: str | None = None) -> QuickAnswer | None:
    key = fees.find_program(message or "") or program or "btech_cse"
    if not key or key not in fees.load_data().get("programs", {}):
        return None
    r = fees.calculate_fee(key)
    extras = ", ".join(f"{i['item'].lower()} {i['amount']}" for i in r["semester_1"]["items"] if i["kind"] != "tuition")
    return QuickAnswer(
        f"For **{fees.short_name(key)}** ({config.ADMISSION_YEAR}, before any scholarship), tuition is **{r['per_semester_after_scholarship']} "
        f"per semester** ({r['tuition_first_year']} a year, split equally).\n\n"
        f"• **Semester 1:** {r['sem1_total_payable']} (tuition + {extras})\n"
        f"• **Semester 2:** {r['sem2_total_payable']} (tuition + examination fee)\n"
        f"• **First year:** {r['first_year_total_payable']}\n\n"
        "The Admissions Office can confirm your payment dates.",
        ["Calculate my fee", f"{fees.short_name(key)} fees", "Scholarships"])


def _course_total(message: str, program: str | None = None) -> QuickAnswer | None:
    key = fees.find_program(message or "") or program or "btech_cse"
    if not key or key not in fees.load_data().get("programs", {}):
        return None
    r = fees.calculate_fee(key)
    if not r.get("full_course_total"):
        return QuickAnswer(
            f"We’re waiting for SR University to confirm the duration of **{fees.short_name(key)}** "
            f"before estimating the full-course total. The first year comes to **{r['first_year_total_payable']}** "
            "before any scholarship.",
            ["Calculate my fee", "Scholarships"])
    rows = "\n".join(f"• Year {y['year']}: {y['total_payable']} (tuition {y['after_scholarship']})"
                      for y in r["year_by_year"])
    return QuickAnswer(
        f"**{fees.short_name(key)}** over {r['duration_years']} years ({config.ADMISSION_YEAR} fee card, before any scholarship, "
        f"day scholar):\n\n{rows}\n\n**Course total: {r['full_course_total']}.** Tuition rises by "
        f"{r['yearly_increase']} a year; the other charges are paid each year, the examination fee every semester and "
        f"the enrolment fee once. "
        f"Hostel is optional, and a merit scholarship (up to 40%) lowers the tuition.",
        ["Calculate my fee", "Scholarships", "Hostel fees"])


def _extra_charges(message: str) -> QuickAnswer:
    ch = _data()["charges"]
    return QuickAnswer(
        f"Everything on the {config.ADMISSION_YEAR} fee card besides tuition:\n\n"
        f"• **Once, at registration:** enrolment fee {fees.inr(ch['enrollment_fee']['amount'])}\n"
        f"• **Every semester:** examination fee {fees.inr(ch['exam_fee']['amount'])}\n"
        f"• **Every year:** other academic / university charges {fees.inr(ch['other_fee']['amount'])}\n"
        f"• **From Year 2, if you take a specialisation:** specialisation fee {fees.inr(ch['specialization_fee']['amount'])} a year\n"
        "• **Optional:** hostel by room "
        f"type ({_hostel_rooms()} a year), plus hostel {_hostel_one_time()}, paid once\n\n"
        "Merit scholarships reduce tuition only, never these charges.",
        ["Calculate my fee", "Hostel fees", "Scholarships"])


def _deposit(message: str) -> QuickAnswer:
    return QuickAnswer(
        f"The {config.ADMISSION_YEAR} fee card lists these one-time hostel charges: **{_hostel_one_time()}**. "
        f"The Admissions Office ({_phone()}) can confirm anything else the hostel asks for.",
        ["Hostel fees", "Calculate my fee"])


def _transport(message: str) -> QuickAnswer:
    """The unconfirmed bus charge, and only the transport details asked about (Dec 2026 beta audit:
    a bus question is a transport question, never a tuition card; the transport office, not the admissions line,
    confirms routes)."""
    from . import fact_service
    fact = fact_service.get_fact("fact.campus.transport")
    mail = ((fact.metadata or {}).get("contact_email") if fact else None) or "transport@sru.edu.in"
    text = (fees.transport_fee_notice() + " It’s optional. The transport department can confirm "
            f"routes and pickup points ({mail}).")
    return QuickAnswer(text, ["Bus routes", "Calculate my fee"])


def _not_on_fee_card(topic: str):
    def fn(message: str) -> QuickAnswer:
        return QuickAnswer(
            f"We’re waiting for SR University to confirm the {topic} for {config.ADMISSION_YEAR}. "
            f"You can also call the Admissions Office on {_phone()}.",
            ["Calculate my fee", "Talk to a counsellor"])
    return fn


# ------------------------------------------------------------------ contacts
def _contacts(message: str) -> QuickAnswer:
    from app.services import app_settings
    days = app_settings.get("office_days") or [0, 1, 2, 3, 4, 5]
    names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    span = f"{names[min(days)]}–{names[max(days)]}" if days == list(range(min(days), max(days) + 1)) else \
        ", ".join(names[d] for d in sorted(days))
    hours = f"{app_settings.get('office_hours_start') or '09:00'}–{app_settings.get('office_hours_end') or '18:00'}"
    # Asked for one detail ("admissions email id"): give that detail only (Dec 2026 beta audit, answer what was asked).
    one = _one_contact_detail(message, span, hours)
    if one:
        return QuickAnswer(one, ["Talk to a counsellor", "How do I apply?"])
    return QuickAnswer(
        "SR University Admissions:\n\n"
        f"• **Phone:** {_phone()}\n"
        f"• **Email:** {config.ADMISSIONS_EMAIL}\n"
        f"• **Campus visits (call or WhatsApp):** {config.CAMPUS_VISIT_PHONE}\n"
        f"• **Address:** {config.CAMPUS_ADDRESS}\n"
        f"• **Counsellors available:** {span}, {hours} (India time)\n"
        f"• **Apply online:** {config.APPLY_URL}",
        ["Talk to a counsellor", "Plan a campus visit", "How do I apply?"])


_DETAIL_WORDS = {
    "email": r"\be-?mail\b|\bmail\s*id\b",
    "whatsapp": r"\bwhats\s*app\b",
    "phone": r"\b(?:phone|mobile|helpline|call)\b|\bcontact\s+(?:number|no)\b",
    "address": r"\baddress\b|\bwhere\s+is\b|\blocation\b",
    "hours": r"\b(?:timings?|hours|open|working\s+days?|availab\w*|when|what\s+time)\b",
}


def _one_contact_detail(message: str, span: str, hours: str) -> str | None:
    asked = [k for k, rx in _DETAIL_WORDS.items() if re.search(rx, message or "", re.I)]
    if len(asked) != 1:
        return None
    lines = {
        "email": f"The Admissions Office email is **{config.ADMISSIONS_EMAIL}**.",
        "whatsapp": f"You can WhatsApp the Admissions Office: **https://wa.me/{config.ADMISSIONS_WHATSAPP}**.",
        "phone": (f"The Admissions Office number is **{_phone()}** (campus visits: **{config.CAMPUS_VISIT_PHONE}**)."),
        "address": f"The university is at **{config.CAMPUS_ADDRESS}**.",
        "hours": f"Counsellors are available **{span}, {hours}** (India time).",
    }
    return lines[asked[0]]


# ------------------------------------------------------------------ programmes
# 13 Dec 2026 (owner): "if we have it, it should mention we have it ... without, it should not". Whether a programme
# is offered is read from the fee card by programme_catalogue; the old fixed "not offered" list and its pivots are gone.
_RELATED = {"bsc_agri": ("msc:agri", "mba_agri"), "mba": ("mba_agri",), "mba_agri": ("mba",),
            "bba": ("bba_specialised",), "bba_specialised": ("bba",)}
_DEGREE_NAMES = {"btech": "B.Tech", "bsc": "B.Sc"}


def _card_names(key: str) -> list[str]:
    """A card entry's programme name(s): "B.Tech Engineering Physics ... / B.Tech Applied Chemistry ..." is two."""
    name = (_data()["programs"].get(key) or {}).get("name") or fees.short_name(key)
    parts = [p.strip() for p in name.split(" / ")]
    first = parts[0].split(" ")[0]
    return parts if len(parts) > 1 and all(p.split(" ")[0] == first for p in parts) else [name]


def _programme_list() -> str:
    groups = {"B.Tech": [], "Other UG": [], "PG": []}
    for k, p in _data()["programs"].items():
        names = _card_names(k) if " / " in (p.get("name") or "") else [fees.short_name(k)]
        if k.startswith("btech_"):
            groups["B.Tech"] += [n.replace("B.Tech ", "") for n in names]
        elif p.get("level") == "pg":
            groups["PG"] += [fees.short_name(k)]
        else:
            groups["Other UG"] += names
    return (f"• **B.Tech:** {', '.join(dict.fromkeys(groups['B.Tech']))}\n"
            f"• **Other undergraduate:** {', '.join(dict.fromkeys(groups['Other UG']))}\n"
            f"• **Postgraduate:** {', '.join(dict.fromkeys(groups['PG']))}, and Ph.D.")


def _spec_home(key: str, spec: str) -> str:
    """Where a specialisation sits in a card name: "M.Tech CSE" for Data Science, "M.Sc. Agriculture" for Horticulture."""
    name = (_data()["programs"].get(key) or {}).get("name") or ""
    for m in re.finditer(r"([^,()/]+?)\s*\(([^()]*)\)", name):
        if spec in [s.strip() for s in m.group(2).split(",")]:
            head = m.group(1).strip().rstrip(":")
            degree = fees.short_name(key).split(" ")[0]
            return head if head.startswith(degree.split(".")[0]) else f"{degree} {head}"
    return fees.short_name(key)


def _not_on_card_answer(message: str) -> QuickAnswer | None:
    from . import programme_catalogue as pc
    hit = pc.not_on_card(message)
    if not hit:
        return None
    year = config.ADMISSION_YEAR
    scope = " as a separate specialisation" if hit.kind == "specialisation" else ""
    text = f"We can’t confirm whether SR University offers **{hit.label}**{scope} for {year} yet."
    if hit.lead:
        text += f" {hit.lead}"
    if re.search(r"\b(?:fees?|cost|tuition|eligib\w*|seats?|cut\s*-?\s*off|admission)\b", message or "", re.I):
        text += f" You can also check with the Admissions Office on {_phone()}."
    if not hit.alternatives:
        if hit.label.startswith("MA "):
            return QuickAnswer(text, ["Talk to a counsellor"])
        return QuickAnswer(f"{text} What SRU offers:\n\n{_programme_list()}",
                           ["Programmes for MPC", "Programmes for BiPC", "Calculate my fee"])
    names = [pc.display_name(a) for a in hit.alternatives]
    chips = list(dict.fromkeys(f"{pc.chip_name(a)} fees" for a in hit.alternatives))
    closest = "the closest programme SRU offers is" if len(names) == 1 else "the closest programmes SRU offers are"
    text += (f" For {hit.career}, {closest} {pc.join_names(names)}.\n\n"
             "Would you like the fees or eligibility for " + ("it?" if len(names) == 1 else "one of these?"))
    return QuickAnswer(text, chips[:2] + ["Talk to a counsellor"])


_STUDY_MODE = re.compile(r"\b(?:weekend|part[\s-]*time|evening|night|online|distance|correspondence|executive)\b", re.I)


def _offered_answer(message: str) -> QuickAnswer | None:
    """"Do you have agriculture?": yes, with the card's name, duration and specialisations (nothing else)."""
    from . import programme_catalogue as pc
    if not pc.is_availability_question(message):
        return None
    got = pc.offered(message)
    if not got:
        return None
    progs, year = _data()["programs"], config.ADMISSION_YEAR
    key = got.keys[0]
    short = pc.chip_name(key)
    if (mode := _STUDY_MODE.search(message or "")) and progs[key].get("duration_years"):
        # "Is there a weekend MBA?": "Yes, SRU offers MBA" would confirm the weekend too.
        if key == "btech_cse" and not re.search(r"\b(?:cse|computer)\b", message, re.I):
            short = "B.Tech"                  # they asked about the degree, not about one branch
        way = re.sub(r"[\s-]+", "-" if mode[0].lower().startswith("part") else " ", mode[0].lower())
        return QuickAnswer(f"SR University lists **{short}** as a **{progs[key]['duration_years']}-year** programme on its {year} "
                           f"fee card. We can’t confirm {'an' if way[0] in 'aeiou' else 'a'} **{way}** option yet. "
                           f"You can also call the Admissions Office on {_phone()}.\n\nWould you like the eligibility for it?",
                           [f"{short} eligibility", f"{short} fees", "Talk to a counsellor"])
    if got.spec_miss:
        spec, others = got.spec_miss
        offered = ", ".join(fees.specialisations(key)) or "none"
        return QuickAnswer(f"**{short}** doesn't list **{spec}** as a specialisation on SR University's {year} fee card "
                           f"(its specialisations: {offered}). **{spec}** is listed under {pc.join_names(others)}.\n\n"
                           "Would you like the fees for one of these?",
                           [f"{others[0]} fees" if others else "Programmes offered", f"{short} fees", "Talk to a counsellor"])
    if got.unlisted_alias:
        return QuickAnswer(f"SR University offers **{pc.display_name(key)}**. We can’t confirm whether "
                           f"**{pc.alias_label(got.unlisted_alias)}** is a separate option for {year} yet. "
                           f"You can also call the Admissions Office on {_phone()}.",
                           [f"{short} fees", f"{short} eligibility", "Talk to a counsellor"])
    if got.degree and not re.match(r"\s*(?:do|does|is|are|any|can|will|have|has)\b", message or "", re.I) \
            and re.search(r"\b(?:programmes?|programs?|courses?|branches)\b", message or "", re.I):
        return None    # "B.Tech programmes offered" (welcome chip) is a listing request: the programme overview answers it
    if got.degree:
        names = [pc.display_name(k, full=True) if len(_card_names(k)) == 1 else n
                 for k in got.keys for n in _card_names(k)]
        label = _DEGREE_NAMES.get(got.degree, got.degree)
        return QuickAnswer(f"Yes. SR University offers these **{label}** programmes on its {year} fee card:\n\n• "
                           + "\n• ".join(dict.fromkeys(names)) + "\n\nWhich one would you like to know about?",
                           [pc.chip_name(k) for k in got.keys[:3]])
    if got.specialisation and len(got.keys) > 1:
        spec = got.specialisation
        listing = [k for k in got.keys if k in progs and spec in fees.specialisations(k)]
        named = [k for k in got.keys if k not in listing]
        parts = []
        if named:
            parts.append(f"SR University offers {pc.join_names([pc.display_name(k) for k in named])}")
        homes = pc.join_names([_spec_home(k, spec) for k in listing])
        parts.append(f"**{spec}** is a specialisation of {homes}" if listing else "")
        text = "Yes. " + (", and ".join(p for p in parts if p)) + f" ({year} fee card)."
        return QuickAnswer(text + "\n\nWhich one would you like the fees or eligibility for?",
                           [f"{pc.chip_name(k)} fees" for k in got.keys[:2]] + ["Talk to a counsellor"])
    part = pc.part_named(pc.real_key(key), message) if len(got.keys) == 1 else None
    key = pc.real_key(key)
    short = pc.chip_name(part or key)
    p = progs[key]
    years = p.get("duration_years")
    if got.specialisation and part == "msc:cs":
        text = f"Yes, SR University offers **{pc.display_name(part)}**"
    elif got.specialisation:
        text = (f"Yes. SR University offers **{_spec_home(key, got.specialisation)}** with the "
                f"**{got.specialisation}** specialisation ({year} fee card)")
    elif pc.unlisted_subject(key, message):
        subject = pc.unlisted_subject(key, message)
        listed = p["name"].replace("M.Tech ", "", 1) if key == "mtech" else ", ".join(fees.specialisations(key))
        return QuickAnswer(f"SR University offers **{short}** with these specialisations on its {year} fee card: "
                           f"{listed}. We can’t confirm whether **{subject}** is available yet. "
                           f"You can also call the Admissions Office on {_phone()}.",
                           [f"{short} fees", f"{short} eligibility", "Talk to a counsellor"])
    elif key == "mtech":
        text = f"Yes, SR University offers **M.Tech** in these specialisations: {p['name'].replace('M.Tech ', '', 1)}"
    elif part:
        text = f"Yes, SR University offers **{pc.display_name(part)}**"
    elif len(_card_names(key)) > 1 or not fees.specialisations(key):
        text = f"Yes, SR University offers {pc.join_names(_card_names(key))}"
    else:
        text = (f"Yes, SR University offers **{short}**, with these specialisations on the {year} fee card: "
                f"{', '.join(fees.specialisations(key))}")
    text += (f". {'They are' if len(_card_names(key)) > 1 and not part else 'It is'} **{years}-year** "
             f"programme{'s' if len(_card_names(key)) > 1 and not part else ''}." if years else ".").replace("is **", "is a **")
    text = text.replace(".**.", ".**")                 # "**B.Com.**." -> "**B.Com.**"
    related = [pc.display_name(a) for a in _RELATED.get(key, ()) if pc.real_key(a) in progs]
    if related:
        text += f" The card also lists {pc.join_names(related)}."
    return QuickAnswer(text + "\n\nWould you like the fees or eligibility for it?",
                       [f"{short} fees", f"{short} eligibility", "Talk to a counsellor"])


# The longest time allowed is another question than the course length: the academic regulations answer it (handbook 02).
_TIME_LIMIT = re.compile(r"\b(?:max(?:imum)?|longest|at\s+most|allowed|permitted|extend(?:ed|able)?|extension|"
                         r"within\s+how|time\s+limit|must\s+(?:i\s+)?(?:complete|finish)|backlogs?)\b", re.I)


def _duration(message: str) -> QuickAnswer | None:
    if _TIME_LIMIT.search(message or ""):
        return None
    key = fees.find_program(message or "") or ("btech_cse" if re.search(r"b\.?\s?tech|engineering", message or "", re.I) else None)
    if not key:
        return None
    p = _data()["programs"][key]
    if not p.get("duration_years"):
        return None
    name = "B.Tech" if key.startswith("btech_") and not fees.find_program(message or "") else fees.short_name(key)
    return QuickAnswer(f"**{name}** at SR University is a **{p['duration_years']}-year** programme"
                       + (" (8 semesters)." if p["duration_years"] == 4 else "."),
                       ["Fees", "Eligibility", "Placements"])


# v4.18.1: "PhD" / "M.Tech" in a question about something else (the library's plagiarism software, Shodhganga
# theses, journals, labs, hostels...) is not a question about the programme; leave it to the model and the knowledge.
_PG_OTHER_TOPIC = re.compile(r"librar|plagiar|shodh|thes[ie]s|dissertation|journal|repositor|software|e-?resources?|"
                             r"\bieee\b|delnet|j-?gate|publication|\bpapers?\b|supervisor|\bguides?\b|hostel|placement|"
                             r"\blabs?\b|laborator", re.I)


def _pg_research(message: str) -> QuickAnswer | None:
    d = _data()
    low = (message or "").lower()
    if _PG_OTHER_TOPIC.search(low):
        return None
    if "phd" in low or "ph.d" in low or "doctor" in low:
        from . import phd
        found = phd.read(message)                                  # docs/125
        return QuickAnswer(found.reply.text, list(found.reply.chips), entity_rule=True) if found and found.exact else None
    p = d["programs"]["mtech"]
    specs = fees.specialisations("mtech")
    return QuickAnswer(f"Yes. **M.Tech** (2 years) is offered in {', '.join(specs) if specs else 'several specialisations'}. "
                       f"{config.ADMISSION_YEAR} tuition: {fees.inr(p['tuition_per_year'])} a year. Eligibility: {p.get('eligibility_note')}.",
                       ["M.Tech fees", "Eligibility", "Talk to a counsellor"], entity_rule=True)


def _after_stream(message: str) -> QuickAnswer:
    """Which undergraduate programmes a student's 10+2 group allows, from the fee card's eligibility notes only:
    "open" when the note allows the group, "ask" when the note says "required subjects as per university norms"."""
    from . import eligibility
    stream = eligibility.parse_stream(message) or "MPC"
    matches = eligibility.alternatives(stream=stream, interest=message)
    open_ = [r["name"] for r in matches if r["fit"] in {"matched", "marks"}]
    ask = [r["name"] for r in matches if r["fit"] == "check"]
    # "commerce students" names the stream, not the B.Com programme ("can a commerce student do bcom" still names it)
    named = fees.find_program(re.sub(r"\b(?:commerce|arts|humanities)\b(?:\s+(?:students?|stream|group))?", " ",
                                     message or "", flags=re.I))
    lead = ""
    if named:
        nm = fees.short_name(named)
        if nm in open_:
            lead = f"Yes. **{nm}** is open to students with {stream}. "
        elif nm in ask:
            lead = (f"For **{nm}** the fee card lists \"required subjects as per university norms\", so the Admissions "
                    f"Office confirms whether {stream} qualifies ({_phone()}). ")
        else:
            need = _data()["programs"][named].get("eligibility_note") or "different subjects"
            lead = f"**{nm}** needs {need}, so it isn't open with {stream}. "
    if named and fees.short_name(named) in open_:
        return QuickAnswer(lead + "Would you like its fees or to check your eligibility with your marks?",
                           ["Check my eligibility", f"{fees.short_name(named)} fees", "Programmes offered"])
    text = lead + f"With **{stream}** in Intermediate, the {config.ADMISSION_YEAR} fee card allows these options subject to marks and document checks:\n\n• " + "\n• ".join(open_)
    if ask:
        text += ("\n\nTo confirm with the Admissions Office (the fee card says \"required subjects as per university "
                 "norms\"):\n\n• " + "\n• ".join(ask))
    text += "\n\nWould you like the fees or your eligibility for one?"
    return QuickAnswer(text, ["Check my eligibility", "Calculate my fee", "Programmes offered"])


_RULES += [
    (re.compile(r"\bhostel\s+fees?\b.{0,20}\b(?:included|include|part\s+of)\b|\b(?:included|include)\b.{0,25}\bhostel\b|"
                r"\btuition\b.{0,20}\bhostel\b.{0,15}\b(?:included|together|same)\b", re.I), _hostel_included),
    (re.compile(r"\b(?:fees?|tuition)\b.{0,25}\bper\s+sem(?:ester)?\b|\bper\s+sem(?:ester)?\s+fees?\b|"
                r"\bsemester\s+fees?\b", re.I), _per_semester),
    (re.compile(r"\b(?:total|full|complete|whole|entire)\b.{0,15}\b(?:fees?|cost)\b.{0,25}\b(?:4|four|3|three|2|two|all)\s+"
                r"years?\b|\b(?:4|four)\s+years?\s+(?:total\s+)?fees?\b|\bfees?\s+for\s+(?:all\s+)?(?:4|four)\s+years\b", re.I), _course_total),
    (re.compile(r"\bhidden\s+(?:charges?|fees?|costs?)\b|\b(?:other|extra|additional)\s+(?:charges?|fees?|costs?)\b|"
                r"\bany\s+other\s+fees?\b", re.I), _extra_charges),
    (re.compile(r"\bcaution\s+(?:deposit|money|fee)\b|\bsecurity\s+deposit\b|\bhostel\s+deposits?\b", re.I), _deposit),
    (re.compile(r"\b(?:transport|bus)\s+(?:fee|fees|charges?|cost)\b|\b(?:fee|fees|cost)\s+(?:for|of)\s+(?:the\s+)?"
                r"(?:bus|transport)\b", re.I), _transport),
    (re.compile(r"\b(?:instal+ments?|emi|pay\s+in\s+parts|part\s+payment)\b", re.I), _not_on_fee_card("instalment rule")),
    # Education loans are answered by the model from the PM-Vidyalaxmi verified fact (12 Dec 2026), not here.
    (re.compile(r"\b(?:phone|contact|mobile|whatsapp|helpline)\s*(?:number|no\.?|details|info)?\b.{0,25}\b(?:admissions?|"
                r"sru|university|office|college|counsell?or)\b|\b(?:admissions?|office|sru)\b.{0,20}\b(?:phone|contact|"
                r"email|e-?mail|whatsapp|number(?!\s+(?:one|1|two|three|\d))|address)\b|\bemail\s*(?:id)?\b.{0,15}\badmissions?\b|"
                r"^\W*(?:whatsapp|email|contact)\s*(?:number|no|id|details)?\W*$|\bwhere\s+is\s+(?:the\s+)?admissions?\s+office\b|"
                r"\boffice\s+(?:timings?|hours)\b|"
                # counsellor hours come from the admin settings, never from the model (Dec 2026 beta audit)
                r"\bcounsell?ors?\b.{0,20}\b(?:timings?|hours|available|availability|working\s+days?)\b|"
                r"\b(?:when|what\s+time|which\s+time)\b.{0,30}\b(?:counsell?ors?|admissions?\s+office)\b", re.I), _contacts),
    (re.compile(r"\b(?:duration|how\s+many\s+years|how\s+long)\b.{0,30}\b(?:b\.?\s?tech|btech|engineering|bba|bca|mba|mca|"
                r"b\.?\s?sc|b\.?\s?des|m\.?\s?tech|course|programme|program|degree)\b", re.I), _duration),
    (re.compile(r"\b(?:m\.?\s?tech|ph\.?\s?d|doctorate)\b", re.I), _pg_research),
    (re.compile(r"\b(?:courses?|programmes?|programs?|options|what\s+can\s+i\s+(?:do|study|join))\b.{0,30}\b(?:after|for|with)\b"
                r".{0,15}\b(?:mpc|bipc|pcb|pcm|mec|cec|hec|commerce|arts)\b|\b(?:mpc|bipc|mec|cec|hec)\s+(?:students?|courses?)\b|"
                r"\b(?:can|could)\s+(?:a|an)?\s*(?:mpc|bipc|pcb|mec|cec|hec|commerce|arts)\s+(?:student|students|stream)?\b.{0,25}"
                r"\b(?:join|do|take|study|get)\b|"
                # "im from bipc, can I join CSE?", "I have BiPC, am I eligible for B.Tech?"
                r"\b(?:mpc|bipc|pcb|pcm|mec|cec|hec)\b.{0,40}\b(?:can\s+i|could\s+i|am\s+i\s+eligible|eligible|allowed)\b|"
                # "can I join CSE with BiPC?"
                r"\b(?:can|could)\s+i\b.{0,40}\b(?:with|from|after|having|in)\s+(?:mpc|bipc|pcb|pcm|mec|cec|hec)\b", re.I),
     _after_stream),
]


# v4.15.1 (open-question audit): leadership, history, international students and lateral entry, read from the
# verified handbook files (data/handbook), so an update there updates the answer. None if a section is missing.
_HANDBOOK = Path(__file__).resolve().parents[2] / "data" / "handbook"


def _section(file: str, heading: str) -> list[str]:
    """The bullet lines under a '## ...heading' of a handbook file, without the markdown bullet."""
    try:
        text = (_HANDBOOK / file).read_text(encoding="utf-8")
    except OSError:
        return []
    m = re.search(r"^##\s+" + re.escape(heading) + r".*?$(.*?)(?=^##\s|\Z)", text, re.M | re.S)
    return [ln.strip()[2:].strip() for ln in (m.group(1).splitlines() if m else []) if ln.strip().startswith(("- ", "* "))]


def application_steps() -> str:
    """Use the numbered handbook process, with the portal link if the section moves."""
    try:
        source = (_HANDBOOK / "11_official_website_facts_nov2026.md").read_text(encoding="utf-8")
        section = source.split("## 5. How to apply", 1)[1].split("\n## ", 1)[0]
        steps = re.findall(r"^\d+\. .+$", section, re.M)
        if steps:
            return "\n".join(steps)
    except (IndexError, OSError):
        pass
    return f"Apply online at {config.APPLY_URL}."


def _leadership(message: str) -> QuickAnswer | None:
    people = _section("11_official_website_facts_nov2026.md", "2. Leadership")
    if not people:
        return None
    low = (message or "").lower()
    lead = ""
    if re.search(r"\bprincipal\b", low):
        lead = "Being a university, SRU doesn't have a principal; it's led by a Vice-Chancellor. "
    else:
        role = next((r for r, rx in (("Pro Vice-Chancellor", r"\bpro[- ]?vice[- ]?chancellor\b|\bpro[- ]?vc\b"),
                                      ("Vice-Chancellor", r"\bvice[- ]?chancellor\b|\bvc\b"),
                                      ("Pro-Chancellor", r"\bpro[- ]?chancellor\b"), ("Chancellor", r"\bchancellor\b"),
                                      ("Registrar", r"\bregistrar\b")) if re.search(rx, low)), None)
        line = next((p for p in people if role and p.startswith(f"**{role}:**")), None)
        if line:
            lead = f"SRU's {role} is {line.split(':**', 1)[1].strip()}. "
    if lead:
        pass
    elif re.search(r"\bfound(?:er|ers|ed)\b|\bstarted\b|\bowner\b|\bowns\b|\bchairman\b", low):
        # 15 Dec 2026, the owner's wording (handbook 20): founder, Founder and Chairman of the society, Chancellor
        lead = ("The founder of SR University is **Sri A. Varada Reddy**. He is the Founder and Chairman of the "
                "**Sri Rajeshwara Educational Society (SR Educational Academy)**, which established SRU and oversees "
                "its operations, and he started the group in **1976**. He also serves as SRU's **Chancellor**. ")
    others = [p for p in people if not (lead and p.split(":**", 1)[-1].strip() in lead)]
    text = lead + ("The rest of the leadership team:" if lead else "Here's who leads SRU:") + "\n\n• " + \
        "\n• ".join(others)
    return QuickAnswer(text, ["Why choose SRU?", "Rankings", "Programmes offered"], entity_rule=True)


def _history(message: str) -> QuickAnswer | None:
    facts = _section("11_official_website_facts_nov2026.md", "1. University identity")
    if not facts:
        return None
    text = ("SRU is young as a university, but its roots go back a long way:\n\n• " + "\n• ".join(facts[:3]) +
            "\n\nThe group was started by **Sri A. Varada Reddy**, who is SRU's Chancellor today.")
    return QuickAnswer(text, ["Why choose SRU?", "Rankings", "Leadership"])


def _international(message: str) -> QuickAnswer | None:
    facts = _section("12_strengths_faculty_and_visits_nov2026.md", "4. International partnerships")
    if not facts:
        return None
    text = ("Yes, SRU welcomes international students, and there's support for visas and settling in:\n\n• " +
            "\n• ".join(facts) + "\n\nInternational students also get a special concession of **₹15,000 a year** "
            f"({config.ADMISSION_YEAR}). For applications and visa questions, the International Affairs office can help; the Admissions "
            f"Office will connect you ({_phone()}, {config.ADMISSIONS_EMAIL}).")
    return QuickAnswer(text, ["Study abroad pathways", "Special concessions", "Talk to a counsellor"])


_NO_ECET = re.compile(
    r"\b(?:without|no|not\s+(?:written|qualified|cleared|taken|attempted)|didn'?t\s+(?:write|qualify|clear|take|attempt)|"
    r"missed|fail(?:ed)?\s+(?:in\s+)?)\b.{0,25}\becet\b|\becet\b.{0,25}\b(?:not|no|didn'?t|missed|failed|ledu|ledhu|"
    r"raayaledu|rayaledu|nahi|nahin)\b", re.I)


def _lateral(message: str) -> QuickAnswer | None:
    """B.Tech lateral entry, from the verified facts registry (fact.admissions.lateral_entry). Dec 2026 beta audit:
    "can I get admission without ECET?" was answered "Yes, you can!"; ECET is required, so that is never confirmed."""
    if re.search(r"\b(?:concessions?|discounts?|apply|applied|fees?)\b", message or "", re.I):
        return None          # a concession or fee request: the fee flow answers (with the ₹15,000 concession)
    from . import fact_service
    fact = fact_service.get_fact("fact.admissions.lateral_entry")
    if fact is None or not fact_service._is_active(fact):
        return None          # no approved fact: the model answers from the handbook, or says it can't verify
    meta = fact.metadata or {}
    contact = f"({_phone()}, {config.ADMISSIONS_EMAIL})"
    if meta.get("ecet_required") and _NO_ECET.search(message or ""):
        return QuickAnswer(
            "As stated by SR University's admissions team, **B.Tech lateral entry needs a qualifying ECET rank**, so I "
            "can't confirm lateral entry admission without ECET. The Admissions Office can tell you which options fit "
            f"your case {contact}.",
            ["Lateral entry details", "Talk to a counsellor"])
    concession = fees.inr(int(meta.get("lateral_concession_per_year") or 0)) if meta.get("lateral_concession_per_year") else None
    lines = [f"**B.Tech Lateral Entry** is for eligible diploma holders: you join the **second year** and complete "
             f"the degree in **{meta.get('duration_years', 3)} years ({meta.get('semesters', 6)} semesters)**.", ""]
    if meta.get("ecet_required"):
        lines.append("• **ECET:** a qualifying ECET rank is required (as stated by SRU's admissions team)")
    lines.append("• **Fees:** the same B.Tech tuition and concessions as regular students"
                 + (f", plus a **{concession} a year** lateral entry concession ({config.ADMISSION_YEAR} fee card)"
                    if concession else ""))
    lines.append("• **Confirmed by the Admissions Office:** the minimum diploma marks, which diploma branches can join "
                 f"which B.Tech branch, and the documents {contact}")
    return QuickAnswer("\n".join(lines), ["B.Tech programmes", "Calculate my fee", "Talk to a counsellor"])


_RULES += [
    (re.compile(r"\b(?:vice[- ]?chancellor|pro[- ]?chancellor|chancellor|registrar|principal|chairman|founder|"
                r"leadership)\b|\bpro[- ]?vc\b|\bwho\s+(?:is\s+(?:the\s+)?vc|founded|started|owns|runs)\b|\b(?:owner)\s+of\s+(?:sru|sr\s+"
                r"university|the\s+(?:college|university))\b", re.I), _leadership),
    (re.compile(r"\bhow\s+old\s+is\b|\bwhen\s+was\b.{0,25}\b(?:established|founded|started|set\s+up|started)\b|"
                r"\b(?:history|establishment\s+year|year\s+of\s+establishment)\b.{0,20}\b(?:sru|sr\s+university|"
                r"university|college)\b", re.I), _history),
    (re.compile(r"\bvisa\b|\b(?:foreign|international|overseas|nri)\s+(?:students?|applicants?|nationals?)\b", re.I),
     _international),
    (re.compile(r"\blateral\s+entry\b|\b(?:join|admission|direct\s+entry)\b.{0,15}\b(?:2nd|second)\s+year\b|"
                r"\bdiploma\s+(?:students?|holders?)\b.{0,30}\b(?:b\.?\s?tech|btech|engineering|join)\b|\becet\b", re.I),
     _lateral),
]


# v4.15.1 (real-model audit): questions the AI answered wrongly or with facts not in the sources. Each answer is
# built from the fee card (programme names, tuition, eligibility notes) or a handbook line, never typed in by hand.
def _programme_line(key: str, *, include_fee: bool = True) -> str:
    """'**B.Des (Design)**: ₹2,10,000 a year, open after 10+2 / Intermediate' (or fee omitted when unasked)."""
    p = _data()["programs"].get(key) or {}
    tuition = (p.get("tuition_per_year") or p.get("annual_tuition")) if include_fee else None
    fee = f"{fees.inr(int(tuition))} a year" if tuition else ""
    note = p.get("eligibility_note") or ""
    who = f"after {note}" if note else ""
    return f"**{p.get('name', key)}**" + (": " + ", ".join(x for x in (fee, who) if x) if fee or who else "")


def _hospitality(message: str) -> QuickAnswer | None:
    if "bsc_hospitality" not in _data()["programs"]:
        return None
    return QuickAnswer(
        "Yes! SRU's programme for hotels, hospitality and events is " + _programme_line("bsc_hospitality", include_fee=True) +
        f" ({config.ADMISSION_YEAR}).\n\nWant to check your eligibility or connect with Admissions?",
        ["Check my eligibility", f"How do I apply for {config.ADMISSION_YEAR}?", "Programmes offered"])


def _robotics(message: str) -> QuickAnswer | None:
    keys = [k for k, p in _data()["programs"].items() if "robot" in (p.get("name") or "").lower()]
    if not keys:
        return None
    dedicated = [k for k in keys if "and robotics" in (_data()["programs"][k].get("name") or "").lower()]
    lead = (f"Good choice to explore! SRU has a full **{_data()['programs'][dedicated[0]]['name']}** degree, and you "
            "can also take robotics as a specialisation in other branches. " if dedicated else "")
    text = (lead + "Your options:\n\n• " + "\n• ".join(_programme_line(k, include_fee=False) for k in keys) +
            "\n\nShall I check your eligibility for one of them, or tell you more about their labs & placements?")
    return QuickAnswer(text, ["Check my eligibility", f"How do I apply for {config.ADMISSION_YEAR}?", "Placements"])


_OTHER_INTEREST = re.compile(r"\b(?:biology|botany|zoology|physics|chemistry|cod(?:e|ing)|programming|computers?|writing|"
                             r"english|business|commerce|sports?|teaching|agriculture|law|music)\b", re.I)


def _design_interest(message: str) -> QuickAnswer | None:
    if "bdes" not in _data()["programs"] or _OTHER_INTEREST.search(message or ""):
        return None                 # "drawing and biology": both are answered, not only the one with a programme here
    return QuickAnswer(
        "SRU’s **School of Design** may suit you. It offers " + _programme_line("bdes", include_fee=False) +
        ". It's a 4-year design degree of its own, not part of engineering.\n\nWhich appeals to you more, interiors or fashion?",
        ["Check my eligibility", "How do I apply for 2027-28?", "Talk to a counsellor"])


def _entrance_test(message: str) -> QuickAnswer:
    lines = []
    from . import phd
    if test := phd.read("PhD entrance test"):
        lines.append(test.reply.text.split("\n\n")[0])
    named = re.search(r"\bsrsat\b", message or "", re.I)
    text = (("We’re waiting for SR University to confirm whether SRSAT applies to this intake. "
             if named else "") +
            "For undergraduate admission, SRU doesn't list an entrance test of its own: what counts is your 10+2 / "
            "Intermediate with the right subjects for the programme. Your scholarship is based on the best of your "
            "Intermediate marks, EAPCET rank or JEE Main percentile." +
            ("\n\n" + lines[0] if lines else "") +
            f"\n\nThe Admissions Office can confirm the latest process ({_phone()}).")
    return QuickAnswer(text, ["How do I apply?", "Check my eligibility", "Scholarships"])


def _without_entrance(message: str) -> QuickAnswer | None:
    if re.search(r"\d|%|\bfees?\b|\bscholarship", message or "", re.I):
        return None          # "cse fee with 85%, no JEE or EAPCET": a fee / scholarship calculation, not this
    return QuickAnswer(
        "Don't worry, you can still apply! SRU's eligibility is based on your 10+2 / Intermediate with the right "
        "subjects (for B.Tech: Maths, Physics, Chemistry); an EAPCET or JEE rank isn't listed as a requirement. A rank "
        "only helps with the scholarship, and your Intermediate marks count for that too, whichever is better.\n\n"
        f"The Admissions Office can confirm the steps for your programme ({_phone()}).",
        ["Check my eligibility", "Scholarships", "How do I apply?"])


def _ratio(message: str) -> QuickAnswer:
    try:
        text = (_HANDBOOK / "12_strengths_faculty_and_visits_nov2026.md").read_text(encoding="utf-8")
    except OSError:
        text = ""
    facts = [ln.strip()[2:] for ln in text.splitlines()
             if ln.strip().startswith("- ") and ("340 faculty" in ln or "316 of the 340" in ln)]
    text = "SRU hasn't published a student-teacher ratio, so I won't guess a number."
    if facts:
        text += " Here's what I can tell you about the faculty:\n\n• " + "\n• ".join(facts)
    return QuickAnswer(text, ["Faculty", "Labs", "Talk to a counsellor"])


def _age_limit(message: str) -> QuickAnswer:
    return QuickAnswer(
        "We’re waiting for SR University to confirm whether an age limit applies to your programme. "
        f"You can also call the Admissions Office on {_phone()}.",
        ["Check my eligibility", "How do I apply?"])


def _university_type(message: str) -> QuickAnswer | None:
    facts = _section("11_official_website_facts_nov2026.md", "1. University identity")
    if not facts:
        return None
    low = (message or "").lower()
    if "autonomous" in low:
        lead = ("SRU is a full university now, a **State Private University** that runs its own programmes and exams. "
                "\"Autonomous\" was the status of **SR Engineering College**, where it all started, from 2014.")
    elif "deemed" in low:
        lead = "No, it's not a deemed university. SRU is a **State Private University**."
    else:
        lead = "SRU is a **private** university (a State Private University), not a government one."
    text = (lead + "\n\n• " + "\n• ".join(facts[:2]) + "\n• It was set up under the Telangana State Private "
            "Universities Act, with **NBA Tier-I** accreditation for B.Tech CSE, ECE, EEE, Mechanical and Civil, and "
            "**ICAR** accreditation for Agriculture.")
    return QuickAnswer(text, ["Rankings", "Why choose SRU?", "Programmes offered"])


def _parent_visits(message: str) -> QuickAnswer:
    return QuickAnswer(
        "I don't have the exact visiting hours for parents, so it's best to check with the hostel office "
        f"({_phone()}). What I can tell you: nobody can enter a hostel of the opposite gender, and parents get "
        "daily attendance and mid-term marks by SMS, so they stay in the loop.",
        ["Hostel rules", "Hostel safety", "Hostel fees"])


_RULES += [
    (re.compile(r"\bhotel\s+management\b|\bhospitality\b(?!.{0,15}\bfees?\b)|\bcatering\s+(?:course|technology)\b|"
                r"\bevent\s+management\b(?!.{0,15}\bfees?\b)", re.I), _hospitality),
    (re.compile(r"\bwhat\s+is\s+(?:the\s+)?robotics\b|\brobotics\s+(?:course|courses|programmes?|programs?|branch(?:es)?|"
                r"degree)\b(?!.{0,15}\bfees?\b)|\b(?:courses?|programmes?|degree)\s+(?:in|on|for)\s+robotics\b|"
                r"\b(?:is\s+there|do\s+you\s+(?:have|offer))\s+(?:a\s+|any\s+)?robotics\b(?!\s+(?:club|society|team|lab|"
                r"competition|event))", re.I), _robotics),       # "is there a robotics club" is the clubs answer
    (re.compile(r"\b(?:i\s+)?(?:like|love|enjoy|interested\s+in|passion\s+for|want\s+to\s+do|into)\s+(?:design|designing|"
                r"drawing|art|fashion|interior)\b", re.I), _design_interest),
    (re.compile(r"\bsrsat\b|\bsru\s+(?:entrance|admission)\s+(?:test|exam)\b|\bentrance\s+(?:test|exam)\b.{0,30}"
                r"\b(?:sru|conducted|by\s+(?:the\s+)?(?:university|college))\b|\b(?:own|separate)\s+entrance\b", re.I),
     _entrance_test),
    (re.compile(r"\b(?:missed|without|no|not\s+written|didn'?t\s+(?:write|take|attempt|appear))\b.{0,20}"
                r"\b(?:eapcet|eamcet|ts\s*eapcet|ap\s*eapcet|jee)\b(?!.{0,20}\b(?:rank|percentile|score)\s*\d)", re.I),
     _without_entrance),
    (re.compile(r"\b(?:student|students)[- ](?:teacher|faculty)\s+ratio\b|\b(?:faculty|teacher)[- ]students?\s+ratio\b", re.I),
     _ratio),
    (re.compile(r"\bage\s+(?:limit|bar|criteria|restriction)s?\b|\b(?:maximum|minimum)\s+age\b|"
                r"\bhow\s+old\s+(?:should|must|do)\s+i\b", re.I), _age_limit),
    (re.compile(r"\bdeemed\b|\b(?:private|government|govt)\s+or\s+(?:private|government|govt)\b|"
                r"\bis\s+(?:sru|it|this|sr\s+university)\s+(?:a\s+)?(?:private|government|govt|autonomous|state)\b|"
                r"\bautonomous\b", re.I), _university_type),
    (re.compile(r"\bparents?\b.{0,25}\b(?:visit|meet|come|allowed|enter|stay)\b.{0,20}\b(?:hostels?|rooms?)\b|"
                r"\bhostel\s+visiting\s+(?:hours|timings?|time)\b|\bvisiting\s+(?:hours|timings?)\b.{0,15}\bhostels?\b",
                re.I), _parent_visits),       # a campus visit with parents is the visit flow, not this
]


# v4.15.1 (multi-question live test): everyday campus facts, read from the handbook lines (Gemini got the station
# distance and the condonation rule wrong when it wrote them itself).
def _lines(file: str, *needles: str) -> list[str]:
    """The handbook lines containing any of the needles (bullet marks removed), in file order."""
    try:
        text = (_HANDBOOK / file).read_text(encoding="utf-8")
    except OSError:
        return []
    out = []
    for ln in text.splitlines():
        if any(n.lower() in ln.lower() for n in needles):
            out.append(re.sub(r"^\s*[-*]\s+", "", ln).strip())
    return out


def _from_lines(lines: list[str], lead: str = "", tail: str = "", chips: list[str] | None = None) -> QuickAnswer | None:
    if not lines:
        return None
    body = lines[0] if len(lines) == 1 else "• " + "\n• ".join(lines)
    return QuickAnswer((lead + "\n\n" if lead else "") + body + (("\n\n" + tail) if tail else ""), chips or [])


def _num(pattern: str, text: str) -> str | None:
    m = re.search(pattern, text or "", re.I)
    return m.group(1) if m else None


# "Does it come to Kazipet station?" asks about the bus, not where the campus is.
_A_RIDE = re.compile(r"\b(?:bus(?:es)?|shuttle|vans?|it|they)\b.{0,25}\b(?:comes?|goes?|go|stops?|runs?|reach(?:es)?|pick\w*|drops?|starts?)\b|"
                     r"\b(?:pick\s*-?\s*up|bus\s+(?:stop|route)|routes?|shuttle)\b", re.I)


def _location(message: str) -> QuickAnswer | None:
    if _A_RIDE.search(message or ""):
        return None
    dist = " ".join(_lines("01_campus_life_and_facilities.md", "Distance: 14 km")[:1])
    addr = " ".join(_lines("09_verified_sru_facts.md", "Main Campus:")[:1])
    town = _num(r"Main Campus:\s*([^(]+?)\s*\(", addr)
    city, kzj, wgl = (_num(r"(\d+)\s*km from Hanumakonda", dist), _num(r"(\d+)\s*km from Kazipet", dist),
                      _num(r"(\d+)\s*km from Warangal Railway", dist))
    if not (town and city and kzj and wgl):
        return None
    if not re.search(r"\bwhere\b|\blocation\b|\baddress\b", message or "", re.I):
        # A distance: the ones that were asked about, not the whole address again.
        near = (("Hanumakonda", city, r"hanam?u?makonda|hanamkonda"), ("Kazipet Railway Station", kzj, r"kazipet"),
                ("Warangal Railway Station", wgl, r"warangal"))
        asked = [n for n in near if re.search(n[2], message, re.I)]
        if not asked and re.search(r"\b(?:railway|train)\b", message, re.I):
            asked = [near[1], near[2]]
        if asked:
            first, *rest = asked
            text = f"SRU is about **{first[1]} km** from {first[0]}" + "".join(f" and **{km} km** from {name}" for name, km, _ in rest)
            return QuickAnswer(text + ".", ["Transport", "Plan a campus visit", "Hostel life"])
    return QuickAnswer(
        f"SRU is at **{town}**, on the Warangal–Karimnagar highway. It's about **{city} km** from Hanumakonda, "
        f"**{kzj} km** from Kazipet Railway Station and **{wgl} km** from Warangal Railway Station. If you're flying "
        "in, the nearest big airport is Hyderabad's Rajiv Gandhi International.",
        ["Plan a campus visit", "Transport", "Hostel life"])


# "73%", "73 percent", "attendance is 73": the student's own figure in an attendance question
_PERCENT = re.compile(r"(?<![\d.,₹])(\d{1,3}(?:\.\d+)?)\s*(?:%|per\s?cent\b|percentage\b)", re.I)
_BARE_PERCENT = re.compile(r"\battendance\s+(?:is|of|at|only|just|around|about)?\s*(\d{2,3}(?:\.\d+)?)\b(?!\s*(?:days?|class\w*|hours?|periods?|st|nd|rd|th)\b)|"
                           r"(?<![\d.,₹])(\d{2,3}(?:\.\d+)?)\s+attendance\b", re.I)
# The figure is not the attendance they have: "CRT attendance", "73% in inter", "less than 75%", "miss 20%"
_ANOTHER_FIGURE = re.compile(r"\b(?:crt|placements?|training|hostel|scholarships?|marks?|cgpa|sgpa|score[ds]?|inter|intermediate|10th|12th|jee|eapcet|"
                             r"ph\.?\s?d|why|less|lower|below|under|takkuva|kam|short(?:age)?|lack\w*|miss\w*|skip\w*|bunk\w*|absen\w+|leaves?|"
                             r"relax\w*|waive\w*|exempt\w*)\b|<", re.I)
# They ask for the rule itself: "Is 75% attendance compulsory?"
_ASKS_THE_RULE = re.compile(r"\b(?:compulsory|mandatory|required?|requirement|minimum|must|need(?:ed|s)?|expect\w*)\b", re.I)
_IS_IT_ENOUGH = re.compile(r"\b(?:enough|suffic\w+|ok(?:ay)?|(?<!the )(?<!a )(?<!any )(?<!much )fine(?!\s+(?:for|if|amount|is|will|to|undi|entha|kitna))|allowed|accept\w*|permitted|safe|eligible|good|"
                           r"(?:can|could|may) i (?:\w+ )?(?:write|sit|attend|give|take|appear)|"
                           r"sari ?pot\w+|saripod\w*|chalu|parledu|ray[ao]ch\w*|kaa?fi|chalega|chalegi)\b", re.I)
_TURNED_ROUND = re.compile(r"\b(?:not|never|detained?|debar\w*|problem)\b|n['’]t\b", re.I)
_MINE = re.compile(r"\b(?:i|i['’]?m|i['’]ve|my|naa?|naaku|naku|mera|meri|mujhe)\b", re.I)


def _attendance_of(message: str, least: float) -> float | None:
    """The one attendance figure a student asks about; None without one, with two, or when the rule itself is asked."""
    if _ANOTHER_FIGURE.search(message) or _ASKS_THE_RULE.search(message) and not _IS_IT_ENOUGH.search(message):
        return None
    found = {float(n) for n in _PERCENT.findall(message)} or {float(a or b) for a, b in _BARE_PERCENT.findall(message)}
    found = found - {least} or found                       # "Is 73% enough if 75% is the minimum?"
    return found.pop() if len(found) == 1 and max(found) <= 100 else None


def _my_attendance(message: str) -> QuickAnswer | None:
    """"Is 73% attendance enough?": yes or no first, judged by the limits in the attendance policy."""
    policy = " ".join(_section("07_attendance_and_detention_policy.md", "1. Official Attendance Policy")
                      + _section("07_attendance_and_detention_policy.md", "2. Shortage of Attendance"))
    least = re.search(r"minimum of (\d+)% attendance", policy)
    condoned = re.search(r"attendance between \*\*(\d+)% and \d+%\*\* to be condoned", policy)
    mine = _attendance_of(message, float(least[1])) if least and condoned else None
    if mine is None:
        return None
    asked = bool(_IS_IT_ENOUGH.search(message)) and not _TURNED_ROUND.search(message)
    said, rule = f"**{mine:g}%**", f"at least **{least[1]}% attendance** in each course"
    chips = ["Attendance rule", "Exam pattern", "Backlogs"]
    if mine >= float(least[1]):
        if not asked and not _MINE.search(message):        # "Is there a prize for 100% attendance?"
            return None
        exactly = ", but it is exactly the minimum" if mine == float(least[1]) else ""
        return QuickAnswer(f"{'Yes, ' if asked else ''}{said} is enough{exactly}. You need {rule}.", chips)
    text = f"{'No, ' if asked else ''}{said} is not enough. You need {rule}"
    if mine >= float(condoned[1]):
        return QuickAnswer(f"{text}.\n\nIf you fell short for a genuine reason, such as serious illness, the Condonation Board may "
                           "still allow it, with proof and a fee. Without its approval, you can't write that course's "
                           "end-semester exam and you'd have to register for the course again.", chips)
    return QuickAnswer(f"{text}, and the Condonation Board can only consider **{condoned[1]}%** or more.\n\nBelow that, you can't "
                       "write that course's end-semester exam and you'd have to register for the course again.", chips)


def _attendance(message: str) -> QuickAnswer | None:
    if mine := _my_attendance(message):
        return mine
    if re.search(r"\b(?:crt|placements?|placed|campus drives?)\b", message, re.I):
        return None                                        # the training before placements has its own rule (90%)
    text = " ".join(_section("02_academic_regulations_and_examinations.md", "4. Attendance Policy"))
    least = re.search(r"minimum of (\d+)% attendance", text)
    waiver = re.search(r"up to (\d+)%\*\* at its discretion, so \*\*(\d+)% attendance", text)
    if not (least and waiver):
        return None
    return QuickAnswer(
        f"You need at least **{least[1]}% attendance** in each course.\n\nIf you fall short for a genuine reason, such as "
        f"serious illness, the Condonation Board can excuse up to **{waiver[1]}%**, so **{waiver[2]}%** is the lowest it can "
        "accept, with proof and a fee.",
        ["Exam pattern", "Backlogs", "Hostel rules"])


def _exams(message: str) -> QuickAnswer | None:
    if not _lines("02_academic_regulations_and_examinations.md", "Evaluation is based on Continuous Internal"):
        return None
    return QuickAnswer(
        "Each course is assessed in two parts: **continuous internal evaluation** during the semester (tests, "
        "assignments and so on) and an **end-semester exam**. Grades are on a 10-point scale.",
        ["Backlogs", "Grading"])


def _classes_start(message: str) -> QuickAnswer:
    return QuickAnswer("We’re waiting for SR University to confirm the start date for the new batch.",
                       ["How do I apply?", "Admission process", "Talk to a counsellor"])


def _wifi(message: str) -> QuickAnswer | None:
    if not _lines("01_campus_life_and_facilities.md", "100% Wi-Fi enabled"):
        return None
    return QuickAnswer("Yes! The whole campus is on Wi-Fi: hostels, classrooms, labs and the library.",
                       ["Hostel life", "Hostel fees", "Labs"])


def _vehicles(message: str) -> QuickAnswer | None:
    if re.search(r"\belectric(?:al)?\s+vehicles?\b|\bev\s+(?:course|speciali[sz]ation|branch)", message or "", re.I):
        return None       # "electric vehicles course" is B.Tech EEE's specialisation, not the campus vehicle rule
    if not _lines("01_campus_life_and_facilities.md", "Motorized vehicles", "Bicycles are allowed"):
        return None
    return QuickAnswer(
        "Bikes, scooters and cars aren't allowed inside the campus for students. You can park them outside the "
        "second gate (at your own risk). A **bicycle is fine**, though, and hostel students can keep theirs in the "
        "hostel.", ["Transport", "Hostel rules", "Hostel life"])


def _atm(message: str) -> QuickAnswer | None:
    bank = _num(r"(\w+\s+Bank)\s+ATM", " ".join(_lines("01_campus_life_and_facilities.md", "Bank ATM")[:1]))
    if not bank:
        return None
    return QuickAnswer(f"Yes, there's a **{bank} ATM** right at the main gate, open 24x7.",
                       ["Hostel life", "Campus facilities"])


_RAGGING_VICTIM = re.compile(
    r"\b(?:ragg\w*\s+(?:me|us|my|our)|(?:being|got|get|getting|was|were|am|are)\s+ragged|seniors?\s+(?:are|is|were|was)\s+"
    r"ragg\w*|help\s+me|scared|afraid)\b", re.I)
_ASKS_THE_FINE = re.compile(r"\b(?:fine[sd]?|jurmana)\b", re.I)
_RAGGING_REPORT = re.compile(r"\b(?:report\w*|complain\w*|what\s+(?:should|can|do)\s+i\s+do|whom\s+to\s+contact)\b", re.I)


def _ragging(message: str) -> QuickAnswer | None:
    mail = _num(r"`([^`]+)`", " ".join(_lines("04_hostels_rules_and_discipline_code.md", "Anti-Ragging Helpline")[:1]))
    if not _lines("04_hostels_rules_and_discipline_code.md", "Ragging is a criminal"):
        return None
    penalties = " ".join(_lines("04_hostels_rules_and_discipline_code.md", "fines ranging from")[:1])
    fine = _num(r"fines ranging from \*\*(₹[\d,]+ to ₹[\d,]+)\*\*", penalties)
    victim = bool(_RAGGING_VICTIM.search(message or ""))
    if victim or _RAGGING_REPORT.search(message or ""):
        # docs/79: a student reporting ragging gets support and the people to contact, not a policy statement
        incharge = _num(r"Incharge:\s*([^\n]+?)\s*\.?\s*$",
                        " ".join(_lines("04_hostels_rules_and_discipline_code.md", "Incharge:")[:1]))
        dean = _num(r"`([^`]+)`", " ".join(_lines("01_campus_life_and_facilities.md", "Dean Student Affairs")[:1]))
        lines = ["I'm sorry you're going through this. Ragging is a criminal offence, and you don't have to deal with "
                 "it alone. Please report it:" if victim else "Ragging is a criminal offence. To report it:"]
        if mail:
            lines.append(f"- **SRU Anti-Ragging Cell:** {mail}" + (f" (in charge: {incharge})" if incharge else ""))
        if dean:
            lines.append(f"- **Dean, Student Affairs:** {dean}, or your hostel warden")
        lines.append(f"- **National Anti-Ragging Helpline (UGC, toll-free, 24x7):** {config.ANTI_RAGGING_HELPLINE}")
        lines.append(f"\nIf you are in danger right now, call **{config.EMERGENCY_NUMBER}**.")
        return QuickAnswer("\n".join(lines), [])
    lead = f"The fine for ragging is **{fine}**. " if fine and _ASKS_THE_FINE.search(message or "") else ""   # fines are public (docs/133)
    with_fine = f"penalties that include fines of **{fine}**, " if fine and not lead else "penalties up to "
    return QuickAnswer(
        lead + "SRU has **zero tolerance** for ragging: it's a criminal offence under Supreme Court directives and UGC "
        f"regulations, with {with_fine}rustication and police prosecution."
        + (f" The Anti-Ragging Cell handles complaints at {mail}." if mail else ""),
        ["Hostel safety", "Hostel rules"])


def _library(message: str) -> QuickAnswer | None:
    from . import places
    if said := places.library_hours(message):             # "Is it open at 7 PM on Sunday?": yes or no first (docs/134)
        return QuickAnswer(said, ["Library e-resources", "Campus tour"])
    # v4.18.1: hours and size from the official University Library Profile 2025-26
    f = "16_university_library_profile_2025_26.md"
    line = lambda needle: " ".join(_lines(f, needle)[:1]).replace("**", "")
    wk = _num(r"Weekdays:\s*([^.]+?)\.?$", line("**Weekdays**"))
    we = _num(r"Saturdays, Sundays and holidays:\s*([^.]+?)\.?$", line("**Saturdays, Sundays and holidays**"))
    hall = _num(r"Reading Hall:\s*([^.]+?)\.?$", line("**Reading Hall**"))
    if not (wk and we):
        return None
    area = _num(r"plinth area of\s*([\d,]+ sq\. metres)", line("plinth area of"))
    size = f"It covers about **{area}** with a reading hall, reference section and digital library. " if area else ""
    return QuickAnswer(f"The library is open **{wk}** on weekdays and **{we}** on Saturdays, Sundays and holidays"
                       + (f"; the Reading Hall stays open **{hall}**. " if hall else ". ") + size.rstrip(), ["Library e-resources", "Wi-Fi", "Campus tour"])


def _campus_size(message: str) -> QuickAnswer | None:
    # 170+ acres: the handbook (01, 09, 10, 14) as confirmed by the university on 25 Nov 2026
    acres = _num(r"(\d+\+?)\s*acres", " ".join(_lines("01_campus_life_and_facilities.md", "acres")[:1]))
    if not acres:
        return None
    return QuickAnswer(f"SR University’s campus in Warangal spans **{acres} acres**.",
                       ["Campus facilities", "Student clubs", "Hostel life"])


_RULES += [
    (re.compile(r"\bhow\s+(?:big|large)\s+is\s+(?:the\s+)?(?:campus|university|sru|college)\b|\bcampus\s+(?:size|area)\b|"
                r"\bhow\s+many\s+acres\b|\bis\s+the\s+campus\s+(?:big|large|huge)\b", re.I), _campus_size),
    (re.compile(r"\blibrary\b.{0,25}\b(?:timings?|hours?|open|opens|close|closes|time|big|size)\b|"
                r"\b(?:timings?|hours?|when)\b.{0,20}\blibrary\b|\bhow\s+big\s+is\s+(?:the\s+)?library\b", re.I), _library),
    (re.compile(r"\bhow\s+far\b|\bdistance\b|\bwhere\s+is\s+(?:sru|sr\s+university|the\s+(?:campus|university|college)|"
                r"campus|college)\b|\bwhere\s+(?:is|are)\s+you\s+located\b|\b(?:sru|campus)\s+location\b|"
                r"\b(?:railway\s+station|kazipet|hanamkonda|hanumakonda)\b", re.I), _location),
    (re.compile(r"\battendance\b(?!.{0,20}\b(?:sms|sent\s+to\s+parents)\b)", re.I), _attendance),
    (re.compile(r"\bhow\s+(?:are|is)\s+(?:the\s+)?(?:exams?|examinations?)\b|\b(?:exam|evaluation|examination)\s+(?:pattern|"
                r"system|process)\b|\bgrading\s+system\b|\bhow\s+(?:are|is)\s+(?:students?\s+)?(?:evaluated|graded|assessed)\b",
                re.I), _exams),
    (re.compile(r"^(?:what(?:'s| is) (?:the )?)?(?:fee )?refund policy(?: if i (?:leave|withdraw|cancel))?"
                r"(?: before classes (?:start|begin))?[?.! ]*$", re.I), _not_on_fee_card("fee refund policy")),
    (re.compile(r"\bwhen\s+(?:do|will|does)\s+(?:the\s+)?class(?:es)?\s+(?:start|begin|commence)\b|\bclass(?:es)?\s+start"
                r"(?:\s+date)?\b|\bacademic\s+calendar\b", re.I), _classes_start),
    (re.compile(r"\bwi-?\s?fi\b|\binternet\b", re.I), _wifi),
    (re.compile(r"\b(?:bikes?|scooty|scooters?|two[- ]wheelers?|cars?|vehicles?|bicycles?|cycles?)\b", re.I), _vehicles),
    (re.compile(r"\batm\b|\bis\s+there\s+(?:a\s+)?bank\b", re.I), _atm),
    (re.compile(r"\bragg(?:ing|ed)?\b", re.I), _ragging),
]


# v4.15.1 (live chat): "Explore programmes" / "what courses do you offer" answered from the fee card, not by the model.
_PROGRAMME_GROUPS = [
    ("Engineering (B.Tech)", lambda k: k.startswith("btech_")),
    ("Computing", lambda k: k in ("bca", "bsc_cs")),
    ("Agriculture", lambda k: k == "bsc_agri"),
    ("Business & commerce", lambda k: k in ("bba", "bba_specialised", "bcom")),
    ("Design", lambda k: k == "bdes"),
    ("Hospitality", lambda k: k == "bsc_hospitality"),
    ("Sciences", lambda k: k in ("bsc_maths_ai", "bsc_physics", "bsc_chemistry")),
    ("Postgraduate", lambda k: k in ("mba", "mba_agri", "mca", "mtech", "msc")),
]


def _lakh(amount: int) -> str:
    return f"₹{amount / 100000:g} lakh"


def _programmes_overview(message: str) -> QuickAnswer | None:
    progs = _data()["programs"]
    if not progs or re.search(r"\bb\.?\s?tech|\bengineering\b|\bmba\b|\bbba\b|\bb\.?\s?sc\b|\bm\.?\s?tech\b|\bpg\b|"
                              r"\bpost\s*graduate|\bunder\s*graduate|\bagri", message or "", re.I):
        return None        # a family named ("B.Tech programmes offered"): its own overview answers
    return _overview_text(progs)


def _overview_text(progs: dict) -> QuickAnswer | None:
    lines, used = [], set()
    for label, belongs in _PROGRAMME_GROUPS:
        keys = [k for k in progs if belongs(k)]
        if not keys:
            continue
        used |= set(keys)
        fees_ = [int(progs[k].get("tuition_per_year") or progs[k].get("annual_tuition") or 0) for k in keys]
        fees_ = [f for f in fees_ if f]
        rng = (f"{_lakh(min(fees_))}" if min(fees_) == max(fees_) else f"{_lakh(min(fees_))}–{_lakh(max(fees_))}") \
            if fees_ else ""
        names = ", ".join(re.sub(r"^B\.Tech\s+", "", fees.short_name(k)) if label.startswith("Engineering")
                          else fees.short_name(k) for k in keys)
        lines.append(f"**{label}**" + (f" ({rng} a year)" if rng else "") + f": {names}")
    ug = sum(1 for p in progs.values() if p.get("level", "ug") == "ug")
    pg = sum(1 for p in progs.values() if p.get("level") == "pg")
    phd = ", plus the Ph.D"
    text = (f"SRU has **{ug} undergraduate** and **{pg} postgraduate** programmes for {config.ADMISSION_YEAR}{phd}. Here they are, "
            "with yearly tuition before any scholarship:\n\n• " + "\n• ".join(lines) +
            "\n\nWhich one catches your eye? I can check your eligibility or work out your fee for it.")
    card = None
    try:
        from app.services.card_service import PROGRAMS_OFFERED_CARD
        card = PROGRAMS_OFFERED_CARD
    except Exception:
        pass
    return QuickAnswer(text, ["Check my eligibility", "Calculate my fee", "Placements"], [card] if card else [])


def _day_scholar(message: str) -> QuickAnswer | None:
    routes = " ".join(_lines("01_campus_life_and_facilities.md", "**Routes**")[:1])
    towns = _num(r"tri-cities \(([^)]+)\)", routes)
    more = _num(r"neighboring towns:\s*([^.]+)\.", routes)
    if not towns:
        return None
    return QuickAnswer(
        "Yes, you can be a **day scholar**; the hostel is your choice. University buses run Monday to Friday across "
        f"the tri-cities ({towns})" + (f" and nearby towns like {more}" if more else "") +
        ". " + fees.transport_fee_notice(),
        ["Transport", "Hostel life", "Hostel fees"])


_RULES += [
    (re.compile(r"\b(?:stay|live)\s+(?:outside|off)[- ]?(?:the\s+)?campus\b|"
                r"\b(?:can|could|may)\s+i\s+be\s+a\s+day\s*scholar\b|\bday\s*scholars?\s+(?:allowed|possible|option)\b|"
                r"\b(?:is|are)\s+(?:there\s+)?day\s*scholars?\b|"
                r"\b(?:is|are)\s+(?:the\s+)?hostels?\s+(?:compulsory|mandatory|required|necessary|a\s+must)\b|"
                r"\b(?:must|have\s+to|should)\s+i\s+stay\s+in\s+(?:the\s+)?hostel\b|\bcommute\s+from\s+home\b", re.I),
     _day_scholar),
]


_SCHOLARSHIP_WORD = re.compile(r"\b(?:schol\w*|s[ck]h?ol[ae]?r?s?h?i?p\w*|merit\s+waiver|fee\s+waiver)\b", re.I)


_RANK_OFFER_ASK = re.compile(r"\b(?:schol\w*|benefits?|offers?|laptop|concession\w*|discount\w*|waiver|free|gift|"
                             r"fee|fees|eligible|qualify|get|what)\b|\?|^\s*(?:my\s+)?jee", re.I)


def _jee_rank_offers(message: str) -> QuickAnswer | None:
    """'JEE Main rank 850, what scholarship?': the fee card's JEE Main RANK offers, from the fee policy. Rank in the top
    1,000: Chancellor's Merit Scholarship (100% of tuition). Top 20,000: a free laptop. The card's merit slabs use the
    JEE Main PERCENTILE, so for any other rank that is what is asked for. A JEE rank is never read as an EAPCET rank
    (13 Dec 2026: "my jee main rank is 850" got the EAPCET slab)."""
    from . import fee_intake
    got = fee_intake.read_jee_rank(message)
    if not got or not _RANK_OFFER_ASK.search(message or ""):
        return None
    if fees.find_program(message or "") and fees.is_pg_program(fees.find_program(message or "")):
        return None
    rank = got[0]
    offers = {o["key"]: o for o in fees.jee_rank_offers(rank)}
    limits = fees.jee_rank_limits()
    chancellor, laptop = offers.get("chancellors_merit"), offers.get("qs_ranking_merit")
    year = config.ADMISSION_YEAR
    if chancellor:
        text = (f"JEE Main rank **{rank:,}** is within the top {limits.get('chancellors_merit', 0):,}, so on SR University's "
                f"{year} fee card you qualify for the **{chancellor['name']}: {chancellor['benefit']}**. Enrolment, "
                "examination and university charges (and hostel or bus, if you choose them) still apply.")
        if laptop:
            text += (f" The card also lists **{laptop['benefit']}** ({laptop['name']}) for JEE Main ranks in the top "
                     f"{limits.get('qs_ranking_merit', 0):,}; the Admissions Office confirms whether both are given together.")
        text += " Both are checked against your official JEE Main rank card. Which B.Tech branch are you considering?"
        return QuickAnswer(text, ["Calculate my fee", "B.Tech CSE", "Talk to a counsellor"])
    if laptop:
        text = (f"JEE Main rank **{rank:,}** is within the top {limits.get('qs_ranking_merit', 0):,}, so on SR University's "
                f"{year} fee card you qualify for **{laptop['benefit']}** ({laptop['name']}) when you enrol, checked "
                "against your official JEE Main rank card. Your merit scholarship on tuition comes from your "
                "**JEE Main percentile** or your 12th marks, whichever gives more. What is your JEE Main percentile?")
        return QuickAnswer(text, ["Calculate my fee", "Use my 12th marks", "Talk to a counsellor"])
    text = (f"JEE Main rank **{rank:,}** is outside the top {limits.get('qs_ranking_merit', 0):,} named on the {year} fee "
            "card for the free laptop (and the top "
            f"{limits.get('chancellors_merit', 0):,} for the Chancellor's Merit Scholarship). Your merit scholarship "
            "on tuition comes from your **JEE Main percentile** or your 12th marks, whichever gives more, up to 40%. "
            "What is your JEE Main percentile?")
    return QuickAnswer(text, ["Calculate my fee", "Use my 12th marks", "Special concessions"])


# The fee card's special offers (12 Dec 2026): Chancellor's Merit Scholarship (JEE Main rank top 1,000), the free
# laptop (QS Ranking Merit Scholarship, JEE Main rank top 20,000) and the Early Admission Special Gift (first 300).
_OFFER_LAPTOP = re.compile(r"\blaptops?\b.{0,40}\b(?:free|give|given|gives|offer\w*|scholarship|get|provide\w*|gift|jee)\b|"
                           r"\b(?:free|give|given|gives|offer\w*|get|provide\w*|gift)\b.{0,30}\blaptops?\b|"
                           r"\bqs\s+ranking\s+merit\b", re.I)
_OFFER_CHANCELLOR = re.compile(r"\bchancellor'?s?\s+(?:merit\s+)?scholarships?\b|\bchancellor'?s?\s+merit\b|"
                               r"\b(?:100\s*%|100\s+percent|hundred\s+percent|full|complete)\s+(?:tuition\s+)?"
                               r"(?:merit\s+)?(?:scholarship|fee\s+waiver|waiver)\b|\bfree\s+(?:education|tuition|seat)\b", re.I)
_OFFER_GIFT = re.compile(r"\b(?:special\s+)?gifts?\b.{0,40}\b(?:admission|admissions|early|first\s+300|join\w*)\b|"
                         r"\b(?:early\s+admission|first\s+300)\b.{0,40}\b(?:gift|offer|benefit)s?\b|"
                         r"\bspecial\s+gift\b", re.I)
_OFFER_ALL = re.compile(r"\bspecial\s+(?:scholarships?|offers?)\b|\b(?:any|what)\s+(?:special\s+)?offers?\b.{0,30}"
                        r"\b(?:admission|joining|students?|2027)\b", re.I)


def _offer(key: str) -> dict | None:
    return next((o for o in fees.special_scholarships() if o.get("key") == key), None)


def _special_offers(message: str) -> QuickAnswer | None:
    """'Do you give a free laptop?', 'what is the Chancellor's scholarship?', 'gift for early admission?': the fee
    card's special offers in its own wording. Only what was asked; a student's own JEE rank goes to _jee_rank_offers."""
    low = message or ""
    asks = [k for k, rx in (("qs_ranking_merit", _OFFER_LAPTOP), ("chancellors_merit", _OFFER_CHANCELLOR),
                            ("early_admission_gift", _OFFER_GIFT)) if rx.search(low)]
    if not asks and _OFFER_ALL.search(low):
        asks = ["chancellors_merit", "qs_ranking_merit", "early_admission_gift"]
    offers = [o for o in (_offer(k) for k in asks) if o]
    if not offers:
        return None
    year = config.ADMISSION_YEAR
    lines = [f"**{o['name']}**: {o['benefit']}, for {o['who']}." for o in offers]
    yes_no = re.match(r"\s*(?:do|does|is|are|any|can|will|did|have|has)\b", low, re.I) or re.search(r"\bany\b", low, re.I)
    # Every one of these offers has a condition (a JEE Main rank, the first 300 admissions): "Yes" alone overstates it
    text = (("Yes, for students who qualify. " if yes_no else "") + f"SR University's {year} fee card lists "
            + ("this offer:" if len(offers) == 1 else "these offers:")
            + "\n\n" + "\n".join(f"• {line}" for line in lines))
    keys = {o["key"] for o in offers}
    notes = []
    if "chancellors_merit" in keys:
        notes.append("The Chancellor's Merit Scholarship covers tuition only: the enrolment, examination and university "
                     "charges (and hostel or bus, if you choose them) still apply.")
    if keys & {"chancellors_merit", "qs_ranking_merit"}:
        notes.append("JEE Main ranks are checked against the official JEE Main rank card.")
    if "early_admission_gift" in keys:
        notes.append(f"The card doesn't say what the gift is; the Admissions Office ({_phone()}) can tell you.")
    text += "\n\n" + " ".join(notes) if notes else ""
    if keys & {"chancellors_merit", "qs_ranking_merit"}:
        text += ("\n\nIf you share your JEE Main rank, I can check "
                 + ("whether it applies to you." if len(offers) == 1 else "which of these applies to you."))
        return QuickAnswer(text, ["Calculate my fee", "Talk to a counsellor"])
    return QuickAnswer(text, ["How do I apply?", "Talk to a counsellor"])


_TWO_CONCESSIONS = re.compile(r"\b(?:two|2|multiple|both|more\s+than\s+one|second|another|combine\w*|club\w*|"
                              r"together)\b.{0,30}\bconcessions?\b|\bconcessions?\b.{0,30}\b(?:together|combine\w*|"
                              r"both|club\w*|at\s+once|at\s+the\s+same\s+time|two|2|multiple|more\s+than\s+one)\b", re.I)


def _concession_count(message: str) -> QuickAnswer | None:
    """'Can I get two concessions?': the fee card's rule, in its words (fee policy special_concession_note)."""
    if not _TWO_CONCESSIONS.search(message or ""):
        return None
    note = (_data().get("special_concession_note") or "").strip()
    if not note:
        return None
    return QuickAnswer(f"On SR University's {config.ADMISSION_YEAR} fee card, special category concessions are {note[0].lower()}"
                       f"{note[1:]}\n\nWould you like me to check the fee with your concessions?",
                       ["Special concessions", "Calculate my fee", "Talk to a counsellor"])


def _scholarship_for_score(message: str) -> QuickAnswer | None:
    """'eapcet rank 15000 scholarship', 'i have 95% in cbse what scholarship': the merit slab for the score given,
    from the fee policy (the UG slabs are the same for every programme). Asks nothing it doesn't need."""
    from . import fee_intake
    if fee_intake.read_jee_rank(message):
        return None                       # a JEE Main RANK: _jee_rank_offers answers it, never the EAPCET slab
    if not _SCHOLARSHIP_WORD.search(message or "") or fees.find_program(message or ""):
        return None
    d = fee_intake.parse_details(message)
    rank, jee, ib = d.get("eapcet_rank"), d.get("jee_percentile"), d.get("ib_score")
    pct = None if (jee is not None or rank is not None or ib is not None) else d.get("percent")
    if pct is None and rank is None and jee is None and ib is None:
        return None                       # raw marks without the total, or no score: the steps ask for it
    key = "btech_cse"                     # every UG programme uses the same slab table
    base = fees.load_data()["programs"][key]["tuition_per_year"]

    def slab(**score):
        return fees.scholarship_for(key, **score)["percent"]

    projected = " This is an estimate from your first-year marks; your final marks decide the slab." \
        if d.get("is_projected") else ""
    if rank is not None:
        what, got = f"EAPCET rank **{int(rank):,}**", slab(eapcet_rank=rank)
    elif jee is not None:
        what, got = f"JEE Main **{jee:g} percentile**", slab(jee_percentile=jee)
    elif ib is not None:
        what, got = f"IB score **{ib:g}**", slab(ib_score=ib)
    else:
        board = d.get("board")
        state, cbse = slab(percent=pct, board="state_board"), slab(percent=pct, board="cbse")
        if board == "cbse" or (board is None and state == cbse):
            what, got = f"**{pct:g}%**" + (" in CBSE / ICSE" if board == "cbse" else ""), cbse
        elif board == "state_board":
            what, got = f"**{pct:g}%** in Intermediate", state
        else:                             # board not given and the two tables differ: show both, never guess
            text = (f"With **{pct:g}%** the merit scholarship on tuition ({config.ADMISSION_YEAR} fee card) is **{state}%** if it's "
                    f"Intermediate (state board) or **{cbse}%** if it's CBSE / ICSE.{projected} Which board was it, and "
                    f"which programme are you considering? I'll work out your semester-wise fee.")
            return QuickAnswer(text, ["Intermediate (state board)", "CBSE / ICSE", "Calculate my fee"])
    if got:
        text = (f"With {what} you'd get a **{got}% merit scholarship** on tuition ({config.ADMISSION_YEAR} fee card).{projected} "
                "Which programme are you considering? I'll calculate your exact semester-wise fee and first-year total.")
    else:
        text = (f"{what[0].upper() + what[1:]} doesn't reach a merit scholarship slab on the {config.ADMISSION_YEAR} fee card, so "
                f"the standard fee applies.{projected} Another score (Intermediate %, JEE Main or EAPCET) or one of "
                f"SRU's {len(_data().get('special_concessions') or [])} special concessions may still lower your tuition. Which programme are you considering?")
    return QuickAnswer(text, ["Calculate my fee", "Special concessions", "Check my eligibility"])


# v4.19 (P0-5): a quick answer is used only when it covers what the question asks. "What fellowship do Ph.D. scholars
# get?" matched the Ph.D. rule and got the Ph.D. FEE; "What is the VC's salary?" got the VC's name. Every content word
# of the question (5+ letters, not a question or filler word) must appear in the answer, else the model answers with
# the knowledge base. This is one general check, not a list of exceptions per topic.
_FILLER = frozenset("""
about above after again against along also among another answer anyone anything around asked asking available
because before being below between campus could course courses details does doing during every explain first
follow found from give given going hello help here information infos interested into know known later least
let's like likely looking maybe might more most much need needs please provide question really right should since
someone something sorry still students student suggest tell thank thanks their there these thing things think
those through today under university until using very want wants what when where whether which while whose would
yours offer offers offered college colleges admission admissions program programs programme programmes study
apply join joining there's what's where's who's sir madam okay
""".split())
_EQUIV = {  # words a question uses and the words the answers use for the same thing
    "timing": ("hour", "time", "open", "am ", "pm"), "timings": ("hour", "time", "open", "am ", "pm"),
    "hours": ("time", "am ", "pm"), "open": ("hour", "time", "am ", "pm"), "close": ("hour", "time", "pm"),
    "price": ("fee", "₹"), "cost": ("fee", "₹"), "costs": ("fee", "₹"), "charges": ("fee", "₹"),
    "much": ("₹",), "fees": ("fee", "₹"), "tuition": ("fee", "₹"), "money": ("₹", "fee"),
    "valid": ("recogni", "ugc", "accept"), "recognised": ("recogni", "ugc"), "recognized": ("recogni", "ugc"),
    "abroad": ("abroad", "outside india", "foreign", "countr"), "naac": ("naac",),
    "founded": ("started", "1976"), "founder": ("started", "1976"), "owner": ("started", "group"),
    "leads": ("lead", "chancellor"), "heads": ("lead", "chancellor"), "leader": ("lead", "chancellor"),
    "leaders": ("lead", "chancellor"), "leadership": ("lead", "chancellor"), "principal": ("vice-chancellor",),
    "doctorate": ("ph.d",), "research": ("ph.d", "research"), "masters": ("m.tech",), "master": ("m.tech",),
}


def _stem5(word: str) -> str:
    return word[:5]


def _covers_question(message: str, text: str) -> bool:
    words = re.findall(r"[a-z][a-z'-]+", (message or "").lower())
    have = (text or "").lower()
    for w in words:
        w = w.strip("'-")
        if len(w) < 5 or w in _FILLER:
            continue
        if _stem5(w) in have or any(e in have for e in _EQUIV.get(w, ())):
            continue
        return False
    return True


def answer(message: str, profile: dict | None = None, conv_state: dict | None = None) -> QuickAnswer | None:
    """profile: the student's saved details. When marks or a programme are on file, a "what scholarship for this
    score?" question is left to the full calculation (which uses everything known), not answered for one score.
    v4.19: an answer that does not cover the question's own words is not used (the model answers instead)."""
    from .lingo.normalize import mentions_icar
    if mentions_icar(message):
        return None   # "I car gurinchi cheppandi" is ICAR, not the campus vehicle rule (12 Dec 2026 chats)
    from .education_loans import is_loan_question
    if is_loan_question(message):
        return None   # "fees too high, loan possible?": the model answers with the loan note (docs/94)
    got = _answer(message, profile, conv_state=conv_state)
    if got is not None and got.entity_rule and not _covers_question(message, got.text):
        return None
    return got


def _answer(message: str, profile: dict | None = None, conv_state: dict | None = None) -> QuickAnswer | None:
    from . import programme_catalogue
    if re.fullmatch(r"(?:what happens (?:in|during) (?:a |an )?|is there (?:a |an )?|do you have (?:a |an )?)"
                    r"(?:medical emergency|ambulance|health cent(?:re|er))(?: on campus)?[ ?.]*", message, re.I):
        return _from_lines(_lines("01_campus_life_and_facilities.md", "**Health Centre**:", "**Emergency Care**:"))
    na = _not_on_card_answer(message) if programme_catalogue.is_course_question(message) else None
    if na:
        return na
    yes = _offered_answer(message)
    if yes:
        return yes
    known = profile or {}
    st = conv_state or {}
    msg_level = fees.said_study_level(message)
    active_level = msg_level or st.get("active_level")
    rank_offers = None if active_level == "pg" else _jee_rank_offers(message)
    if rank_offers:
        return rank_offers
    offer = _special_offers(message) or _concession_count(message)
    if offer:
        return offer
    sch = None if (
        known.get("percent") not in (None, "")
        or known.get("program_interest")
        or active_level == "pg"
    ) else _scholarship_for_score(message)
    if sch:
        return sch
    msg_prog = fees.find_program(message or "")
    for rx, fn in _RULES:
        if rx.search(message or ""):
            if fn in (_per_semester, _course_total) and not msg_prog:
                cand = st.get("active_program") or known.get("program_interest")
                cand_key = fees.find_program(str(cand)) if cand else None
                if active_level == "pg" and (not cand_key or not fees.is_pg_program(cand_key)):
                    return None
                if active_level and cand_key and fees.program_level(cand_key) != active_level:
                    cand_key = None
                got = fn(message, program=cand_key)
            else:
                got = fn(message)
            if got:
                return got
    return None
