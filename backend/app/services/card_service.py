"""Card service — detects and generates structured interactive cards for rich UI rendering."""

import re
from app.services.video_service import (
    create_video_card,
    is_explicit_video_query,
    is_video_topic_query,
    should_display_videos,
)

COMPARISON_CSE_AIML = {
    "type": "comparison",
    "title": "Branch Comparison: CSE vs CSE (AI & ML)",
    "columns": [
        {
            "name": "B.Tech Computer Science (Core)",
            "badge": "Core Foundation",
            "focus": "Broad computing foundation: Algorithms, System Architecture, Operating Systems, Database Systems, and Full-Stack Engineering.",
            "careers": "Software Development Engineer (SDE), Cloud Architect, Systems Engineer, Backend Engineer.",
            "labs": "Advanced Computing Lab, Systems & Networks Lab, Open Source Studio.",
            "key_advantage": "Maximum career versatility across all sectors of software and tech industries.",
        },
        {
            "name": "B.Tech CSE (AI & Machine Learning)",
            "badge": "Specialized Tech",
            "focus": "Intelligent systems: Deep Learning, Natural Language Processing, Computer Vision, Generative AI, and MLOps.",
            "careers": "AI Engineer, Machine Learning Engineer, Data Scientist, NLP Specialist, Research Analyst.",
            "labs": "Center for Artificial Intelligence, NVIDIA GPU High-Performance Cluster.",
            "key_advantage": "Targeted industry readiness for high-demand AI roles from day one.",
        },
    ],
}

# ---- Fee cards: every amount is produced by the ONE fee engine (app/sru_agent/fees.py) --------------
# Nothing here is typed by hand. The cards used to carry their own figures (and split the other/exam fees
# across both semesters); they are now built from fee_policy_2027_28.json through fees.fee_schedule, the
# same calculator the chat, the admission flow and the website calculator use.
def _fees():
    from app.sru_agent import fees
    return fees


def _schedule_items(program_key: str, pct: float = 0, **options) -> tuple[list[dict], dict]:
    """Year-1 semester rows for a fee_breakdown card, straight from the engine."""
    f = _fees()
    plan = f.fee_schedule(program_key, pct, **options)
    y1 = plan["years"][0]
    items = []
    for sem in y1["semesters"]:
        n = sem["semester"]
        for it in sem["items"]:
            note = {"tuition": "Annual tuition split equally between the two semesters",
                    "enrollment_fee": "One-time, Year 1", "exam_fee": "Every semester",
                    "other_fee": "Annual, paid in Semester 1", "electricity_deposit": "One-time",
                    "hostel_registration_fee": "One-time", "caution_deposit": "One-time, refundable",
                    }.get(it["key"], "Optional" if it["kind"] == "optional" else "")
            items.append({"category": f"Semester {n}: {it['label']}", "amount": f.inr(it["amount"]),
                          "frequency": f"Semester {n}", "note": note})
        items.append({"category": f"Semester {n} payable", "amount": f.inr(sem["total"]),
                      "frequency": f"Semester {n}", "note": "Total for this semester", "is_total": True})
    items.append({"category": "First-year payable", "amount": f.inr(y1["total"]), "frequency": "Year 1",
                  "note": "Semester 1 + Semester 2", "is_total": True})
    return items, plan


def _build_btech_fee_table_card() -> dict:
    f = _fees()
    data = f.load_data()
    rows = []
    for key in ("btech_cse", "btech_ai_robotics", "btech_ece", "btech_iep", "btech_mech"):
        p = data["programs"][key]
        label = ("B.Tech Core (Mech / Civil / EEE / Biotech / Food Tech / Engg Physics)" if key == "btech_mech"
                 else f.short_name(key))
        rows.append({"category": f"Tuition: {label}", "amount": f"{f.inr(p['tuition_per_year'])} / Year",
                     "frequency": f"{f.inr(p['tuition_per_year'] / 2)} tuition per semester",
                     "note": f"+{f.inr(p['yearly_increase'])} a year from Year 2; minimum {p['min_percent']:g}% in Intermediate"})
    ch = data["charges"]
    rows += [
        {"category": "Enrollment fee", "amount": f.inr(ch["enrollment_fee"]["amount"]), "frequency": "One-time",
         "note": "Semester 1, Year 1"},
        {"category": "Other fee", "amount": f"{f.inr(ch['other_fee']['amount'])} / Year", "frequency": "Annual",
         "note": "Paid in Semester 1 of each year"},
        {"category": "Examination fee", "amount": f"{f.inr(ch['exam_fee']['amount'])} / Semester",
         "frequency": "Every semester", "note": "Every semester, every year"},
        {"category": "Specialisation fee (B.Tech CSE)", "amount": f"{f.inr(ch['specialization_fee']['amount'])} / Year",
         "frequency": "From Year 2", "note": "Only when a specialisation applies"},
    ]
    return {"type": "fee_breakdown", "title": f"B.Tech Tuition & Fee Components ({data['academic_year']})",
            "currency": "INR", "items": rows,
            "scholarship_note": "Merit scholarships (10% to 40%) reduce tuition only."}


def _build_cse_semester_card(hostel: str | None = None) -> dict:
    f = _fees()
    data = f.load_data()
    items, plan = _schedule_items("btech_cse", 0, hostel=hostel)
    with_h = f" + Hostel ({f.HOSTEL_LABELS.get(hostel)})" if hostel else ""
    note = ("Standard fee (no scholarship). Only tuition is split between semesters; the enrolment fee and the other "
            "charges are paid in Semester 1 and the examination fee every semester.")
    if hostel:
        note += " " + f.hostel_increase_note()
    y1 = plan["years"][0]
    semesters = [{"semester": s["semester"], "total": f.inr(s["total"]),
                  "items": [{"item": i["label"], "amount": f.inr(i["amount"]), "kind": i["kind"]} for i in s["items"]]}
                 for s in y1["semesters"]]
    return {"type": "fee_breakdown",
            "title": f"B.Tech CSE{with_h}: Semester-wise Fee, Year 1 ({data['academic_year']})",
            "currency": "INR", "items": items, "semesters": semesters, "first_year_total": f.inr(y1["total"]),
            "scholarship_note": note, "note_label": "Note"}


def _build_merit_scholarship_card() -> dict:
    f = _fees()
    data = f.load_data()
    ug = data["slab_sets"]["ug"]
    base = data["programs"]["btech_cse"]["tuition_per_year"]
    names = {"state_board": "Inter", "cbse": "CBSE/ICSE", "jee_percentile": "JEE", "eapcet_rank": "EAPCET", "ib": "IB"}
    items = []
    for pct in (40, 30, 25, 20, 15, 10):
        parts = []
        for kind, table in ug.items():
            hit = [s for s in table if s["percent"] == pct]
            if hit:
                parts.append(f"{names[kind]} {f._range_text(kind, hit[0])}")
        items.append({"category": f"{pct}% tuition scholarship",
                      "amount": f"{f.inr(base * (100 - pct) / 100)} / Year (CSE)",
                      "frequency": f"Save {f.inr(base * pct / 100)} / Year", "note": " | ".join(parts)})
    return {"type": "fee_breakdown", "title": f"Merit Scholarship Slabs, UG ({data['academic_year']})",
            "currency": "INR", "items": items,
            "scholarship_note": (f"Shown on B.Tech CSE tuition ({f.inr(base)} a year). Scholarships apply to tuition "
                                 "only, never to other charges. Standard fee from 55% for CSE/ECE and 50% for other "
                                 "programmes. Subject to marksheet verification.")}


BTECH_ACADEMIC_FEE_CARD = _build_btech_fee_table_card()
FEE_BREAKDOWN_CARD = BTECH_ACADEMIC_FEE_CARD
BTECH_CSE_SEMESTER_FEE_CARD = _build_cse_semester_card()
BTECH_CSE_WITH_HOSTEL_FEE_CARD = _build_cse_semester_card("ac_4")
BTECH_CSE_FEE_CARD = BTECH_CSE_SEMESTER_FEE_CARD

APPLICATION_AD_CARD = {
    "type": "application_ad",
    "sponsor_name": "SR University Admissions",
    "sponsor_logo": "/sru-logo.png",
    "image_url": "/early-bird-offer.png",
    "title": "Early Bird: 50% Off Online Application",
    "description": "Apply early for 2027-28 admissions. Save 50% on official application processing (pay ₹550 instead of ₹1,100).",
    "cta_text": "Apply Now ↗",
    "cta_url": "https://admission.sru.edu.in/",
}




MERIT_SCHOLARSHIP_CARD = _build_merit_scholarship_card()


# ---- Charge cards: built from app/sru_agent/fee_policy_2027_28.json (the fee card), never typed by hand.
def _fee_data() -> dict:
    from app.sru_agent import fees
    return fees.load_data()


def _inr(amount) -> str:
    from app.sru_agent import fees
    return fees.inr(amount)


def _build_transport_fee_card() -> dict:
    data = _fee_data()
    bus = data["charges"]["bus"]["amount"]
    return {
        "type": "fee_breakdown",
        "title": f"SR University Transport & Bus Fee ({data['academic_year']})",
        "currency": "INR",
        "items": [
            {
                "category": "University Bus: Tri-Cities (Warangal, Hanamkonda, Kazipet) and outstation routes",
                "amount": _inr(bus),
                "frequency": "Per Year",
                "note": "Optional; added to your fee only if you choose the bus. GPS-tracked fleet with pickup stops across the tri-cities",
            },
        ],
        "scholarship_note": "Transport in-charge: Mr. A. Keerthi Reddy (9640606408, transport@sru.edu.in).",
    }


def _build_hostel_fee_card() -> dict:
    from app.sru_agent import fees
    data = _fee_data()
    hostel = fees.hostel_per_year()
    ch = data["charges"]
    elec = ch["electricity_deposit"]
    up_to = data.get("hostel", {}).get("yearly_increase_up_to")
    # meals: the approved student-life handbook (pages 04 and 15); the fee card itself is silent on them
    meals = data.get("hostel", {}).get("includes") == "room with meals"
    amenities = ("4 meals daily in the 4,000-seat mega dining hall, 24/7 Wi-Fi, study areas & power backup"
                 if meals else "Optional")
    rooms = sorted(hostel.items(), key=lambda kv: kv[1])
    return {
        "type": "fee_breakdown",
        "title": f"SR University Residential Hostel & Dining Fees (Annual, {data['academic_year']})",
        "subtitle": "As the academic day comes to an end, the living and learning experience continues. "
                    "Separate hostels for boys and girls on campus; the same fees for both.",
        "currency": "INR",
        "items": [
            {"category": f"Boys Hostel / Girls Hostel ({fees.HOSTEL_LABELS.get(key, key)})", "amount": _inr(amount),
             "frequency": "Per Year", "note": amenities}
            for key, amount in rooms
        ] + [
            {"category": "Hostel registration fee", "amount": _inr(ch["hostel_registration_fee"]["amount"]),
             "frequency": "One-time", "note": "Paid once"},
            {"category": "Electricity deposit", "amount": f"{_inr(elec['non_ac'])} Non-AC / {_inr(elec['ac'])} AC",
             "frequency": "One-time", "note": "Paid once"},
            {"category": "Caution deposit (refundable)", "amount": _inr(ch["caution_deposit"]["amount"]),
             "frequency": "One-time", "note": "Refundable"},
        ],
        "scholarship_note": (
            ("Room and meals are included. " if meals else "")
            + f"Official {data['academic_year']} fee card. Hostel is optional."
            + (f" The hostel fee can increase by up to {_inr(up_to)} every year." if up_to else "")
        ),
    }


def _build_admission_fee_card() -> dict:
    data = _fee_data()
    ch = data["charges"]
    return {
        "type": "fee_breakdown",
        "title": "SR University One-Time Admission & Enrolment Fees",
        "currency": "INR",
        "items": [
            {
                "category": "Enrolment Fee (One-time)",
                "amount": _inr(ch["enrollment_fee"]["amount"]),
                "frequency": "One-time, at registration",
                "note": "Paid once with the first semester fee",
            },
        ],
        "scholarship_note": f"{data['academic_year']} fee card. Tuition and other charges are separate.",
    }


def _build_other_fees_card() -> dict:
    data = _fee_data()
    ch = data["charges"]
    return {
        "type": "fee_breakdown",
        "title": f"SR University Other Fees & Annual Charges ({data['academic_year']})",
        "subtitle": "Fee components other than tuition, from the official fee card",
        "currency": "INR",
        "items": [
            {"category": "Enrolment Fee", "amount": _inr(ch["enrollment_fee"]["amount"]),
             "frequency": "One-time", "note": "At registration"},
            {"category": "Examination Fee", "amount": _inr(ch["exam_fee"]["amount"]),
             "frequency": "Every semester", "note": "Every semester, every year"},
            {"category": "Other Academic / University Charges", "amount": _inr(ch["other_fee"]["amount"]),
             "frequency": "Per Year", "note": "Every year"},
            {"category": "Specialisation Fee", "amount": _inr(ch["specialization_fee"]["amount"]),
             "frequency": "Per Year, from Year 2", "note": "For those who take a specialisation; never in Year 1"},
            {"category": "Transportation Fee", "amount": _inr(ch["bus"]["amount"]),
             "frequency": "Per Year", "note": "Only if you take the bus; varies with distance"},
        ],
        "scholarship_note": (
            f"Hostel (optional): registration {_inr(ch['hostel_registration_fee']['amount'])}, electricity deposit "
            f"{_inr(ch['electricity_deposit']['non_ac'])} (Non-AC) / {_inr(ch['electricity_deposit']['ac'])} (AC) and "
            f"refundable caution deposit {_inr(ch['caution_deposit']['amount'])}, one-time. "
            "Merit scholarships apply to tuition only, never to these charges."
        ),
    }


def _build_exam_fee_card() -> dict:
    data = _fee_data()
    return {
        "type": "fee_breakdown",
        "title": "SR University Examination Fee",
        "currency": "INR",
        "items": [{"category": "Examination Fee", "amount": _inr(data["charges"]["exam_fee"]["amount"]),
                   "frequency": "Every semester", "note": f"Every semester, as on the {data['academic_year']} fee card"}],
    }


def _build_hostel_facilities_card() -> dict:
    return {
        "type": "hostel_facilities",
        "title": "SR University Residential Living & Campus Hostels",
        "subtitle": "Safe, vibrant, and disciplined residential living on campus",
        "room_types": [
            {
                "name": "2-Sharing, 3-Sharing & 4-Sharing AC",
                "amenities": "Air-conditioned comfort, dedicated study desk, ergonomic chair, personal wardrobe & power backup",
            },
            {
                "name": "3-Sharing & 4-Sharing Non-AC",
                "amenities": "Well-ventilated spacious rooms, dedicated study desk, ergonomic chair, personal wardrobe & 24/7 Wi-Fi",
            },
        ],
        "amenities": [
            {
                "icon": "wifi",
                "title": "High-Speed Wi-Fi",
                "desc": "24/7 campus fiber internet access across all rooms and study lounges",
            },
            {
                "icon": "dining",
                "title": "4,000-Seat Mega Dining",
                "desc": "4 wholesome meals/day (Breakfast, Lunch, Snacks, Dinner) with unlimited veg/non-veg buffet",
            },
            {
                "icon": "security",
                "title": "24/7 Security & CCTV",
                "desc": "Complete CCTV coverage, biometric attendance & dedicated security personnel",
            },
            {
                "icon": "medical",
                "title": "Health Center & Ambulance",
                "desc": "On-campus health clinic, resident nurses, 24/7 stationed ambulance & tie-up with Aaditya Hospital",
            },
            {
                "icon": "water",
                "title": "Purified RO & Hot Water",
                "desc": "RO stations on every floor; solar hot water supply (7:00–9:00 AM & 7:00–9:00 PM)",
            },
            {
                "icon": "sports",
                "title": "Gym & Indoor Sports",
                "desc": "Fitness center, indoor gymnasium, badminton, table tennis & recreation halls",
            },
        ],
        "rules_summary": [
            "Curfew In-Time: 9:00 PM (Mon–Fri) | 9:30 PM (Weekends & Holidays)",
            "Biometric Roll Call: 9:00 PM – 9:30 PM nightly across all blocks",
            "Digital Out-Pass: Required via Sruniv portal with parent SMS verification",
            "Zero Tolerance: 100% ragging-free campus, anti-substance policy & 10:00 PM silence hours",
        ],
    }


TRANSPORT_FEE_CARD = _build_transport_fee_card()

HOSTEL_FEE_CARD = _build_hostel_fee_card()

HOSTEL_FACILITIES_CARD = _build_hostel_facilities_card()

EXAM_FEE_CARD = _build_exam_fee_card()

ADMISSION_FEE_CARD = _build_admission_fee_card()
OTHER_FEES_CARD = _build_other_fees_card()


CURRICULUM_CARD = {
    "type": "curriculum",
    "title": "B.Tech CSE Curriculum Architecture",
    "structure": [
        {
            "category": "Program Core (PC)",
            "credits": "52 Credits",
            "courses": [
                "Data Structures & Algorithms",
                "Operating Systems",
                "Database Management Systems (DBMS)",
                "Computer Networks",
                "Software Engineering",
                "Computer Organization & Architecture",
            ],
        },
        {
            "category": "Program Electives & Specialization (PE)",
            "credits": "24 Credits",
            "courses": [
                "Deep Learning & Neural Networks",
                "Cloud Computing & DevOps",
                "Big Data Analytics",
                "Cyber Security & Cryptography",
                "Full Stack Web Development",
            ],
        },
        {
            "category": "Foundations & Sciences (BS / ES / HS)",
            "credits": "48 Credits",
            "courses": [
                "Linear Algebra & Calculus",
                "Digital Logic Design",
                "Object Oriented Programming (Python/C++)",
                "Professional Ethics & Communication",
            ],
        },
        {
            "category": "Hands-on Innovation & Projects (PR)",
            "credits": "16 Credits",
            "courses": [
                "SRiX Startup & Innovation Project",
                "Summer Industry Internship",
                "Major Capstone Project",
            ],
        },
    ],
}



# Campus visits are arranged by the admissions team (sru.edu.in/visit-us); SRU Buddy never books or
# confirms one (admissions brief, Nov 2026). This card shows whom to contact; it has no booking form.
CAMPUS_VISIT_CONTACT_CARD = {
    "type": "campus_visit_contact",
    "title": "Plan your campus visit with the admissions team",
    "subtitle": "Visits are arranged and confirmed by the SR University admissions team. Please contact them "
                "before you travel.",
    "address": "SR University, Ananthasagar, Hasanparthy, Warangal Urban 506371, Telangana",
    "phone": "833 100 4040",
    "mobile": "833 100 4040",
    "whatsapp": "https://wa.me/918331004040?text=Hi%2C%20I%20would%20like%20to%20visit%20the%20SR%20University%20campus.",
    "visit_page": "https://sru.edu.in/visit-us",
}
# Older name, kept so existing imports keep working.
CAMPUS_VISIT_FORM_CARD = CAMPUS_VISIT_CONTACT_CARD

CAMPUS_TOUR_CARD = {
    "type": "campus_tour",
    "title": "SR University — Next-Generation Living & Learning Campus",
    "subtitle": "Where every step connects with nature, and every breath brings a spark of inspiration.",
    "spots": [
        {
            "name": "Largest Lush Green Campus & Top Rankings",
            "desc": "170-acre vast lush green, master-planned campus for next-generation innovators; NIRF 91st in Engineering (top 100 for 4 years), 19th in QS Asia, 7th in THE India, and 6th in Research Quality.",
            "icon": "🌿",
        },
        {
            "name": "World-Class Faculty & 1,00,000+ Student Heritage",
            "desc": "Doctoral and postdoctoral faculty from IITs, NITs, and top global institutions; backed by Sri Rajeshwara Educational Society's 185 institutions with 1,00,000+ students and 17,000 teaching and non-teaching staff members.",
            "icon": "🎓",
        },
        {
            "name": "Academic & AI/Robotics Infrastructure",
            "desc": "Digital classrooms, Central Library, high-tech labs, industry setups for AI & robotics, project studios, and 80+ international collaborations.",
            "icon": "🏫",
        },
        {
            "name": "Hostels & 4,000-Seat Mega Dining Hall",
            "desc": "'As the academic day comes to an end, the living and learning experience continues.' AC/Non-AC rooms, 24/7 security, Wi-Fi, and 4,000-seat hygienic dining hall.",
            "icon": "🏠",
        },
        {
            "name": "Vibrant Campus Life & Sports",
            "desc": "20+ student clubs, 50+ annual events, cultural music festivals, expansive sports grounds, indoor arenas, and fitness zones.",
            "icon": "⚽",
        },
        {
            "name": "SRiX Startup & Innovation Exchange",
            "desc": "DST-supported incubator powering 171+ startups with maker spaces, rapid prototyping labs, mentoring, and ₹76+ Cr funding.",
            "icon": "🚀",
        },
    ],
}

PLACEMENT_EXCELLENCE_CARD = {
    "type": "placement_highlights",
    "title": "Three Consecutive Years of Excellence in Highest Packages & Internships",
    "subtitle": "SR University Campus Recruitment & Corporate Placement Highlights",
    "image_url": "/placements-three-years.png",
    "image_alt": "Three Consecutive Years of Excellence in Highest Packages & Internships",
    "superstars": [
        {
            "name": "B. Shiva Krishna",
            "role": "Software Engineer",
            "company": "Microsoft",
            "package": "51 LPA",
            "stipend": "₹1.25L / month",
            "batch": "Batch 2025",
            "year": "2024",
            "badge_color": "#10b981",
        },
        {
            "name": "Kencha Bhavana",
            "role": "Software Development Engineer",
            "company": "Amazon",
            "package": "46.38 LPA",
            "stipend": "₹1.10L / month",
            "batch": "Batch 2026",
            "year": "2025",
            "badge_color": "#0284c7",
        },
        {
            "name": "Mohammed Akramuddin",
            "role": "Associate Software Engineer",
            "company": "ServiceNow",
            "package": "49.30 LPA",
            "stipend": "₹0.80L / month",
            "batch": "Batch 2027",
            "year": "2026",
            "badge_color": "#6366f1",
        },
    ],
    "stats": [
        {"label": "Total Job Offers", "value": "1,300+", "note": "Till April and counting"},
        {"label": "Paid Internships", "value": "3,500+", "note": "Stipends up to ₹1.25L/month"},
        {"label": "Average Package", "value": "6 LPA", "note": "Across graduating cohorts"},
        {"label": "Highest Monthly Stipend", "value": "₹1.25L / mo", "note": "Microsoft (Batch 2025)"},
        {"label": "Top Recruiting MNCs", "value": "80+", "note": "Global tech & Fortune 500 recruiters"},
        {"label": "Placement Support", "value": "100%", "note": "One Student–One Job + Dream option"},
    ],
    "top_mnc_offers": [
        {"company": "Accenture", "offers": 254},
        {"company": "Cognizant", "offers": 165},
        {"company": "Brakes India", "offers": 66},
        {"company": "Capgemini", "offers": 57},
        {"company": "Virtusa", "offers": 48},
        {"company": "TCS", "offers": 45},
        {"company": "Savantis", "offers": 43},
        {"company": "Edufyi Tech", "offers": 38},
        {"company": "Infosys", "offers": 22},
    ],
    "marquee_offers": [
        {"student": "Thangallapally Nihal", "batch": "CSE 2025", "package": "44 LPA", "company": "Salesforce"},
        {"student": "Bijigiri Vignesh", "batch": "CSE 2025", "package": "44 LPA", "company": "ServiceNow"},
        {"student": "Ambati Krishna Sai", "batch": "CSE 2025", "package": "44 LPA", "company": "ServiceNow"},
        {"student": "Jonnadula Sahith", "batch": "CSE 2025", "package": "34.5 LPA", "company": "PayPal"},
        {"student": "Harsha Vardhan", "batch": "CSE 2025", "package": "34.5 LPA", "company": "PayPal"},
        {"student": "Repala Vignesh", "batch": "CSE 2025", "package": "25 LPA", "company": "Cisco"},
        {"student": "Suraram Hari Charan", "batch": "CSE 2026", "package": "19.75 LPA", "company": "JPMorgan Chase"},
        {"student": "Nadimadla Sanvitha", "batch": "ECE 2026", "package": "14.5 LPA", "company": "Flipkart"},
    ],
}

PROGRAMS_OFFERED_CARD = {
    "type": "programs_offered",
    "title": "Academic Programs & Degrees Offered by SR University",
    "subtitle": "Multidisciplinary Programs Across 6 Specialized Schools & Doctoral Studies",
    "schools": [
        {
            "name": "School of Computer Science & Artificial Intelligence",
            "short_name": "CS & AI",
            "icon": "💻",
            "highlight": "Cutting-edge curriculum in AI, Quantum Computing, and Advanced Cyber Systems",
            "programs": [
                {
                    "level": "Undergraduate (UG)",
                    "degrees": [
                        "B.Tech Computer Science & Engineering (Core)",
                        "B.Tech CSE — Artificial Intelligence & Machine Learning (AIML)",
                        "B.Tech CSE — Cyber Security",
                        "B.Tech CSE — Data Science",
                        "B.Tech CSE — AI & Precision Agriculture",
                        "B.Tech CSE — Gaming, AR & VR",
                        "B.Tech CSE — Robotics & Automation",
                        "B.Tech CSE — Quantum AI",
                        "B.Tech in Artificial Intelligence & Robotics",
                        "BCA (Bachelor of Computer Applications)",
                        "B.Sc Computer Science",
                        "B.Sc Mathematics",
                        "B.Sc (Hons) Mathematics & AI",
                    ],
                },
                {
                    "level": "Postgraduate (PG)",
                    "degrees": [
                        "M.Tech Computer Science & Engineering",
                        "M.Tech CSE — Artificial Intelligence & Machine Learning",
                        "M.Tech CSE — Data Science",
                        "M.Tech CSE — Cyber Security",
                        "MCA (Master of Computer Applications)",
                        "M.Sc Computer Science",
                        "M.Sc Statistics",
                    ],
                },
            ],
        },
        {
            "name": "School of Engineering",
            "short_name": "Engineering",
            "icon": "⚙️",
            "highlight": "NBA Tier-I accredited B.Tech CSE, ECE, EEE, ME and CE, with Smart Robotics & EV Testing Labs",
            "programs": [
                {
                    "level": "Undergraduate (UG)",
                    "degrees": [
                        "B.Tech Electronics & Communication Engineering (AIML / VLSI / Robotics)",
                        "B.Tech Electrical & Electronics Engineering (Renewable Energy / EV / Robotics)",
                        "B.Tech Mechanical Engineering (Robotics & Automation / Smart Manufacturing)",
                        "B.Tech Civil Engineering",
                    ],
                },
                {
                    "level": "Postgraduate (PG)",
                    "degrees": [
                        "M.Tech Embedded Systems",
                        "M.Tech Electronic Design Technology (EDT)",
                        "M.Tech VLSI System Design",
                        "M.Tech Power Electronics",
                        "M.Tech Advanced Manufacturing Systems (AMS)",
                        "M.Tech Thermal Engineering",
                        "M.Tech Construction Technology & Management (CTM)",
                    ],
                },
            ],
        },
        {
            "name": "Astra School of Business",
            "short_name": "Business",
            "icon": "📊",
            "highlight": "Modern Case-Study & Business Analytics Pedagogy with Global Networking",
            "programs": [
                {
                    "level": "Undergraduate (UG)",
                    "degrees": [
                        "BBA (General Management)",
                        "BBA (Finance, Operations, HR, Business Analytics, Marketing)",
                        "BBA (Hospitality & Event Management)",
                        "B.Com (Bachelor of Commerce)",
                    ],
                },
                {
                    "level": "Postgraduate (PG)",
                    "degrees": [
                        "MBA (Finance, Operations, HR, Business Analytics, Marketing)",
                        "MBA in Agri-Business Management",
                    ],
                },
            ],
        },
        {
            "name": "School of Agriculture",
            "short_name": "Agriculture",
            "icon": "🌾",
            "highlight": "ICAR-Accredited — 1st Private University in the Telugu States to achieve accreditation",
            "programs": [
                {
                    "level": "Undergraduate (UG)",
                    "degrees": [
                        "B.Sc. (Hons.) Agriculture (ICAR-Accredited)",
                        "B.Tech Food Technology",
                    ],
                },
                {
                    "level": "Postgraduate (PG)",
                    "degrees": [
                        "M.Sc. Agriculture (Agronomy)",
                        "M.Sc. Agriculture (Genetics & Plant Breeding)",
                        "M.Sc. Agriculture (Horticulture)",
                        "M.Sc. Agriculture (Plant Pathology)",
                        "M.Sc. Agriculture (Soil Science)",
                        "M.Sc. Agriculture (Agricultural Economics)",
                    ],
                },
            ],
        },
        {
            "name": "School of Design",
            "short_name": "Design",
            "icon": "🎨",
            "highlight": "Studio-Based Creative & Digital Prototyping Pathways with Industry Mentors",
            "programs": [
                {
                    "level": "Undergraduate (UG)",
                    "degrees": [
                        "B.Des Interior Design",
                        "B.Des Fashion Design",
                    ],
                },
            ],
        },
        {
            "name": "School of Sciences and Humanities",
            "short_name": "Sciences & Humanities",
            "icon": "🔬",
            "highlight": "Interdisciplinary Research in AI, Biotechnology & Space Engineering",
            "programs": [
                {
                    "level": "Undergraduate (UG)",
                    "degrees": [
                        "B.Sc (Physics, Chemistry, Biology)",
                        "B.Tech Biotechnology with AI",
                        "B.Tech Engineering Physics in AI / Robotics / Space Sciences",
                        "B.Tech Applied Chemistry in AI / Nano-Robotics / Drug Discovery",
                    ],
                },
                {
                    "level": "Postgraduate (PG)",
                    "degrees": [
                        "M.Sc Physics",
                        "M.Sc Chemistry",
                        "M.Sc Biotechnology & AI",
                        "M.A. English",
                    ],
                },
            ],
        },
        {
            "name": "Doctoral Studies & Research",
            "short_name": "Ph.D. Studies",
            "icon": "🎓",
            "highlight": "Full-Time & Part-Time Doctoral Research Across All Specializations",
            "programs": [
                {
                    "level": "Doctoral",
                    "degrees": [
                        "Ph.D. in Computer Science & Artificial Intelligence",
                        "Ph.D. in Engineering (ECE, EEE, Mechanical, Civil)",
                        "Ph.D. in Management & Business Studies",
                        "Ph.D. in Agricultural Sciences",
                        "Ph.D. in Basic Sciences & Humanities",
                    ],
                },
            ],
        },
    ],
}


# ---------------------------------------------------------------------------
# WELCOME QUICK-ACTION TILES (shown under the opening welcome message, each with an incentive badge).
# The opening message is built in the browser (frontend/src/pages/ChatPage.tsx, WELCOME_QUICK_ACTIONS
# in components/Cards.tsx); keep the two lists the same. Badges use verified facts only: fee card
# slabs (up to 40%), NIRF 2025 Engineering rank 91, placements page (highest 51 LPA, 150+ recruiters,
# 1,300+ offers).
# ---------------------------------------------------------------------------
WELCOME_ACTIONS_CARD = {
    "type": "welcome_actions",
    "heading": "⚡ Quick start",
    "items": [
        {
            "id": "calculate_scholarship",
            "icon": "calculator",
            "color": "green",
            "badge": "Up to 40% off",
            "title": "Calculate My Scholarship",
            "subtitle": "Instant fee estimate in a few steps",
            "prompt": "Calculate my scholarship",
        },
        {
            "id": "explore_programs",
            "icon": "graduation-cap",
            "color": "blue",
            "badge": "NIRF #91",
            "title": "Explore Programmes",
            "subtitle": "B.Tech, MBA, Agriculture & more",
            "prompt": "Explore programs offered at SR University",
        },
        {
            "id": "placements",
            "icon": "briefcase",
            "color": "purple",
            "badge": "₹51 LPA",
            "title": "Placements & Careers",
            "subtitle": "150+ recruiters, 1,300+ offers",
            "prompt": "Tell me about placements at SRU",
        },
        {
            # v4.11.0: was "How to Apply" (still answered when asked). Starts the fee evaluation agent's
            # special consideration flow (sru_agent/fee_journey.py).
            "id": "special_consideration",
            "icon": "heart",
            "color": "amber",
            "badge": "₹15K–₹50K/yr",
            "title": "Special Consideration",
            "subtitle": "Check concessions you may qualify for",
            "prompt": "Special consideration",
        },
    ],
}


# Chips after the personal greeting: different topics from the four welcome tiles, so nothing repeats.
POST_WELCOME_CHIPS = ("B.Tech CSE fees", "Hostel fees & facilities", "Placements at SRU", "Plan a campus visit")


# Session memory for shown cards to prevent repeating cards within the same session.
# Externalized to Redis (sru:shown_cards:{session_id}, TTL 24h) for multi-worker consistency.
_SESSION_SHOWN_CARDS: dict[str, set[str]] = {}
_SHOWN_CARDS_TTL = 86400


def _redis_cards_key(session_id: str) -> str:
    return f"sru:shown_cards:{session_id}"


def _get_agent_redis():
    try:
        from app.sru_agent import memory
        return memory.get_redis()
    except Exception:
        return None


def get_session_shown_cards(session_id: str) -> set[str]:
    """Retrieve the set of card types already shown in the given session."""
    if not session_id:
        return set()
    return _SESSION_SHOWN_CARDS.setdefault(session_id, set())


async def get_session_shown_cards_async(session_id: str) -> set[str]:
    """Retrieve shown card types from Redis (multi-worker safe) with local fallback."""
    if not session_id:
        return set()
    r = _get_agent_redis()
    if r is not None:
        try:
            members = await r.smembers(_redis_cards_key(session_id))
            if members:
                local = _SESSION_SHOWN_CARDS.setdefault(session_id, set())
                local.update(str(m) for m in members)
                return set(local)
        except Exception:
            pass
    return set(get_session_shown_cards(session_id))


def record_session_card(session_id: str, card_type: str) -> None:
    """Record that a card type has been shown in the session (sync + background Redis)."""
    if not (session_id and card_type):
        return
    _SESSION_SHOWN_CARDS.setdefault(session_id, set()).add(card_type)
    r = _get_agent_redis()
    if r is not None:
        try:
            from app.sru_agent import memory
            async def _push():
                key = _redis_cards_key(session_id)
                await r.sadd(key, card_type)
                await r.expire(key, _SHOWN_CARDS_TTL)
            memory.in_background(_push(), "shown_cards")
        except Exception:
            pass


async def record_session_card_async(session_id: str, card_type: str) -> None:
    """Record a shown card directly in Redis and local cache."""
    if not (session_id and card_type):
        return
    _SESSION_SHOWN_CARDS.setdefault(session_id, set()).add(card_type)
    r = _get_agent_redis()
    if r is not None:
        try:
            key = _redis_cards_key(session_id)
            await r.sadd(key, card_type)
            await r.expire(key, _SHOWN_CARDS_TTL)
        except Exception:
            pass


def clear_session_cards(session_id: str | None = None) -> None:
    """Clear session shown cards (for testing or session reset)."""
    if session_id:
        _SESSION_SHOWN_CARDS.pop(session_id, None)
        r = _get_agent_redis()
        if r is not None:
            try:
                from app.sru_agent import memory
                memory.in_background(r.delete(_redis_cards_key(session_id)), "clear_shown_cards")
            except Exception:
                pass
    else:
        _SESSION_SHOWN_CARDS.clear()


def generate_cards(
    user_message: str,
    answer: str,
    profile: dict | None = None,
    sources: list[dict] | None = None,
    semantic_videos: list[dict] | None = None,
    is_video_confirmed: bool = False,
    session_id: str | None = None,
    seen_card_types: set[str] | None = None,
    keyword_videos: bool = False,
) -> list[dict]:
    """Generate structured interactive cards based on message context and student profile."""
    cards = []
    msg_lower = user_message.lower()
    ans_lower = answer.lower()

    def _can_show(card_type: str) -> bool:
        if session_id and card_type in get_session_shown_cards(session_id):
            return False
        if seen_card_types and card_type in seen_card_types:
            return False
        return True

    def _mark_shown(card_type: str) -> None:
        if session_id:
            record_session_card(session_id, card_type)

    # 0. Branch / Programme comparison card (Shown at most once per session)
    # Dynamically compares the exact two SRU courses or specialisations queried (never substituting CSE core unasked).
    if any(k in msg_lower for k in ("vs", "v/s", "versus", "compare", "comparison", "difference", "which is better")) and not re.search(
        r"\b(?:fee|fees|cost|tuition)\b", msg_lower
    ):
        from app.sru_agent import comparisons as _comparisons

        pair = _comparisons.extract_targets(user_message)
        if pair and _can_show("comparison"):
            ta, tb = pair
            id_pair = {(ta["key"], ta.get("spec")), (tb["key"], tb.get("spec"))}
            if id_pair == {("btech_cse", None), ("btech_cse", "AIML")}:
                cards.append(COMPARISON_CSE_AIML)
            else:
                cards.append(_comparisons.build_comparison_card(ta, tb))
            _mark_shown("comparison")

    # 1. Fee breakdown card (Strict Category Scoping — show only what the user asks for)
    is_other_fee_query = bool(re.search(
        r"\b(?:other\s+fees?|other\s+academic(?:\s*/\s*university|\s+university)?\s+charges?|other\s+charges?|annual\s+charges?|"
        r"university\s+charges?|additional\s+fees?|additional\s+charges?|enrolment\s+fee|enrollment\s+fee|application\s+form\s+fee|"
        r"specialisation\s+fee|specialization\s+fee|phd\s+fee|"
        r"fees?\s+(?:other\s+than|apart\s+from|besides|excluding|except)\s+(?:sem(?:ester)?\s+fee|tuition(?:\s+fee)?|course\s+fee)|"
        r"(?:other\s+than|apart\s+from|besides|excluding|except)\s+(?:sem(?:ester)?\s+fee|tuition(?:\s+fee)?|course\s+fee))\b",
        msg_lower,
    ))

    is_transport_fee_query = any(k in msg_lower for k in ("bus", "transport", "commute", "van")) and any(
        k in msg_lower for k in ("fee", "fees", "cost", "charge", "price", "how much", "rate", "pass", "ticket")
    )
    is_hostel_fee_query = any(k in msg_lower for k in ("hostel", "mess", "boarding", "room rent")) and any(
        k in msg_lower for k in ("fee", "fees", "cost", "charge", "price", "how much", "rate", "package")
    )
    is_hostel_facilities_query = any(k in msg_lower for k in ("hostel", "hostels", "dorm", "accommodation", "boarding", "residential")) and not is_hostel_fee_query
    is_exam_fee_query = any(k in msg_lower for k in ("exam", "examination", "supply", "supplementary", "revaluation")) and any(
        k in msg_lower for k in ("fee", "fees", "cost", "charge", "how much")
    )
    is_admission_fee_query = any(
        k in msg_lower for k in ("admission fee", "enrollment fee", "one-time fee", "onetime fee", "registration fee")
    )
    is_scholarship_only_query = any(
        k in msg_lower for k in ("scholarship slab", "scholarship slabs", "merit scholarship details", "scholarship percentage", "scholarship criteria", "scholarship %", "merit scholarship")
    ) and not any(k in msg_lower for k in ("tuition fee", "fee structure", "how much fee", "complete fee"))

    is_cse_join_query = any(k in msg_lower for k in ("cse", "computer science")) and any(
        k in msg_lower for k in (
            "join", "want to join", "how to join", "admission", "take admission",
            "enroll", "enrol", "apply for cse", "apply cse", "seat in cse",
            "joining", "btech cse join", "select cse", "interested in cse", "opt cse", "choose cse"
        )
    )

    is_cse_fee_query = not is_other_fee_query and (
        any(k in msg_lower for k in ("cse", "computer science")) and (
            any(k in msg_lower for k in ("fee", "fees", "tuition", "cost", "charge", "how much", "breakdown", "per sem", "semester", "sem fee"))
            or (is_cse_join_query and bool(re.search(r"\b(?:fee\s+breakdown|per[-\s]?semester\s+fee)\b", ans_lower)))
        ) and not any(k in msg_lower for k in ("all branches", "complete fee", "other branches", "overall", "fee structure"))
        # a comparison with another programme ("cse vs ece fees") never gets a CSE-only card
        and not re.search(r"\b(?:vs|versus|compar\w*|difference)\b", msg_lower)
    )

    is_ad_query = any(k in msg_lower for k in (
        "50% off", "50% discount", "early bird", "application discount", "application fee discount",
        "sponsored", "discount on application", "cheap application", "coupon", "promo", "voucher", "early ad"
    )) or bool(re.search(r"\bad\b", msg_lower)) or (
        any(k in msg_lower for k in ("apply online", "how to apply", "application form", "apply now", "register online", "online application"))
        and not any(k in msg_lower for k in ("transport", "bus", "hostel", "admission fee", "one-time", "enrollment fee", "other fee"))
    )

    is_join_interest_query = (
        any(k in msg_lower for k in (
            "interested to join", "interested in joining", "want to join", "how to join",
            "how can i join", "like to join", "wishing to join", "planning to join",
            "join sru", "join sr university", "join sr", "join the university",
            "take admission in sru", "take admission at sru", "get admission in sru",
            "admission in sru", "admissions in sru", "admission at sru", "admission process",
            "how to get admission", "how do i get admission", "how can i get admission",
            "apply to sru", "apply at sru", "how to apply to sru", "apply for sru",
            "interested in admission", "interested in sru", "interested to study at sru",
            "want to study at sru", "enroll at sru", "enrol at sru", "seat in sru",
            "how to get a seat in sru", "admission open", "eligibility to join",
            "can i join sru", "can i get admission in sru", "admission procedure",
            "join btech", "join b.tech", "join mba", "join bba", "join mtech"
        )) or is_cse_join_query or (
            any(k in msg_lower for k in ("join", "take admission", "interested in joining", "want to join")) and
            any(k in msg_lower for k in ("sru", "sr university", "here", "college", "campus", "this university"))
        )
    ) and not is_admission_fee_query and not is_other_fee_query


    is_fee_with_hostel_query = any(k in msg_lower for k in (
        "with hostel", "including hostel", "plus hostel", "hostel and tuition",
        "tuition and hostel", "both tuition and hostel", "and hostel fee", "add hostel",
        "hostel fee included", "fee along with hostel", "along with hostel"
    )) or (
        any(k in msg_lower for k in ("hostel", "mess", "boarding")) and
        any(k in msg_lower for k in ("tuition", "cse fee", "btech fee", "b.tech fee", "total fee", "per sem"))
    )

    # The all-branch B.Tech table only when the student asks to see or compare every branch; a question
    # about one programme (or "fee details" with no programme) never gets another programme's figures.
    is_btech_fee_query = any(k in msg_lower for k in ("btech", "b.tech", "b tech", "engineering")) and any(
        k in msg_lower for k in ("fee", "fees", "tuition", "cost")) and any(
        k in msg_lower for k in ("all branches", "all b.tech", "all btech", "every branch", "branch wise",
                                 "branch-wise", "compare", "comparison", "each branch", "all the branches"))

    if is_other_fee_query:
        if _can_show("fee_breakdown"):
            cards.append(OTHER_FEES_CARD)
            _mark_shown("fee_breakdown")
    elif is_transport_fee_query:
        if _can_show("fee_breakdown"):
            cards.append(TRANSPORT_FEE_CARD)
            _mark_shown("fee_breakdown")
    elif is_fee_with_hostel_query:
        # User explicitly asked to include hostel in the fee breakdown
        if _can_show("fee_breakdown"):
            cards.append(BTECH_CSE_WITH_HOSTEL_FEE_CARD)
            _mark_shown("fee_breakdown")
    elif is_hostel_fee_query and not (is_cse_fee_query or is_btech_fee_query):
        # User asked purely for hostel fees
        if _can_show("fee_breakdown"):
            cards.append(HOSTEL_FEE_CARD)
            _mark_shown("fee_breakdown")
    elif is_hostel_facilities_query and not (is_cse_fee_query or is_btech_fee_query):
        # User asked for hostel facilities / living details
        if _can_show("hostel_facilities"):
            cards.append(HOSTEL_FACILITIES_CARD)
            _mark_shown("hostel_facilities")
    elif is_exam_fee_query:
        if _can_show("fee_breakdown"):
            cards.append(EXAM_FEE_CARD)
            _mark_shown("fee_breakdown")
    elif is_admission_fee_query:
        if _can_show("fee_breakdown"):
            cards.append(ADMISSION_FEE_CARD)
            _mark_shown("fee_breakdown")
    elif is_scholarship_only_query:
        if _can_show("fee_breakdown"):
            cards.append(MERIT_SCHOLARSHIP_CARD)
            _mark_shown("fee_breakdown")
    elif is_cse_fee_query:
        # User asked for CSE fee WITHOUT hostel (hostel not added)
        if _can_show("fee_breakdown"):
            cards.append(BTECH_CSE_SEMESTER_FEE_CARD)
            _mark_shown("fee_breakdown")
    elif is_btech_fee_query:
        if _can_show("fee_breakdown"):
            cards.append(BTECH_ACADEMIC_FEE_CARD)
            _mark_shown("fee_breakdown")
    # (No fallback card for other fee wording: "fee details" alone is answered by asking which programme.)


    # 2. Sponsored Early Bird Application Ad Card (media_1794676975023.png reference)
    # Shown at most once per session when student is interested in joining SRU
    from app.config import settings as _settings
    if _settings.SHOW_EARLY_BIRD_OFFER and (is_join_interest_query or is_ad_query or (is_cse_fee_query and any(k in msg_lower for k in ("join", "admission", "apply", "want", "breakdown")))) and not is_admission_fee_query:
        if _can_show("application_ad") and APPLICATION_AD_CARD not in cards:
            cards.append(APPLICATION_AD_CARD)
            _mark_shown("application_ad")

    # 2b. Curriculum card (Shown at most once per session)
    if any(k in msg_lower for k in ("curriculum", "syllabus", "subjects", "course structure", "credits")) and (
        "cse" in msg_lower or "computer science" in msg_lower or "engineering" in msg_lower
    ):
        if _can_show("curriculum"):
            cards.append(CURRICULUM_CARD)
            _mark_shown("curriculum")

    # 3. Academic Programs & Courses Offered card (Shown at most once per session)
    is_courses_query = any(
        k in msg_lower for k in (
            "course", "courses", "programs", "programmes", "what can i study",
            "what does sru offer", "courses offered", "programs offered",
            "degrees offered", "branches available", "what streams", "degrees",
            "schools and courses", "which courses", "all courses", "list of courses",
            "what to study", "fields of study", "specializations offered", "schools offered"
        )
    ) and not any(k in msg_lower for k in ("fee", "fees", "cost", "how much", "tuition", "vs", "compare", "curriculum", "syllabus"))
    if is_courses_query:
        if _can_show("programs_offered"):
            cards.append(PROGRAMS_OFFERED_CARD)
            _mark_shown("programs_offered")

    # 4. Placement Highlights card ("Three Consecutive Years of Excellence") - Shown at most once per session
    if any(k in msg_lower for k in ("placement", "placements", "highest package", "average package", "recruiters", "job offers", "internship", "internships", "superstar", "highest offer", "salary", "ctc", "highest ctc", "jobs", "career", "companies visiting", "recruitment")):
        if _can_show("placement_highlights"):
            cards.append(PLACEMENT_EXCELLENCE_CARD)
            _mark_shown("placement_highlights")

    # 4b. Campus visit: whom to contact (no booking form; visits are arranged by the admissions team)
    _visit_booking_triggers = (
        "book campus tour", "schedule campus visit", "how can i book a campus tour",
        "book a campus tour", "schedule visit", "book a visit", "book a tour",
        "schedule a tour", "schedule tour", "tour booking", "campus visit booking",
        "how to book a visit", "i want to book a visit", "i want to schedule a visit",
        "register for campus visit", "reserve a slot", "book my visit",
    )
    is_visit_booking_query = any(k in msg_lower for k in _visit_booking_triggers) and not any(k in msg_lower for k in ("fee", "fees", "cost", "vs", "compare"))
    if is_visit_booking_query:
        if _can_show("campus_visit_contact"):
            cards.append(CAMPUS_VISIT_CONTACT_CARD)
            _mark_shown("campus_visit_contact")

    # 5. Campus tour card (render static spot highlights if asking for about sru, campus walkthrough/tour, or facilities)
    is_video_query = (
        is_explicit_video_query(user_message)
        and is_video_topic_query(user_message)
    )
    if not is_video_query and not is_visit_booking_query and any(k in msg_lower for k in ("campus tour", "campus walkthrough", "see the campus", "visit the campus", "campus facilities", "about sru", "tell me about sru", "about sr university", "why sru", "why choose sru", "campus life", "overview of sru", "tell me about the university", "what is sru", "what is sr university", "describe sru")):
        if not any(k in msg_lower for k in ("fee", "cost", "vs")):
            if _can_show("campus_tour"):
                cards.append(CAMPUS_TOUR_CARD)
                _mark_shown("campus_tour")

    # 6. University YouTube Media Recommendations (Dense Semantic Search via ChromaDB)
    # Zero keyword matching: relevance is governed purely by ChromaDB semantic cosine distance.
    # Directly displayed for visual / campus / placement queries or when asked/confirmed.
    if semantic_videos is not None:
        is_explicit_req = is_video_query or is_explicit_video_query(user_message)
        should_show_videos = is_explicit_req or is_video_confirmed or should_display_videos(user_message)
        if should_show_videos:
            if semantic_videos:
                cards.append(create_video_card(semantic_videos, is_explicit=is_explicit_req))
    elif keyword_videos:
        # No embedding (the agent does not spend an AI call on videos): match on the videos' own
        # titles, categories and keywords instead.
        is_explicit_req = is_video_query or is_explicit_video_query(user_message)
        if is_explicit_req or is_video_confirmed or should_display_videos(user_message):
            from app.services.video_service import get_keyword_videos, is_about_sru_or_campus_query
            relevant_videos = get_keyword_videos(
                user_message, limit=2, prefer_campus=is_about_sru_or_campus_query(user_message))
            if not relevant_videos and is_explicit_req:
                relevant_videos = get_keyword_videos("campus tour", limit=2)
            if relevant_videos:
                cards.append(create_video_card(relevant_videos, is_explicit=is_explicit_req))

    return cards


def _TUITION(key: str) -> int:
    """Annual tuition from the fee policy (never typed here)."""
    return int(_fees().load_data()["programs"][key]["tuition_per_year"])


_ALL_FORM_PROGRAMS = [
    # Undergraduate Programmes (UG)
    {"key": "btech_cse", "name": "B.Tech Computer Science & Engineering (CSE)", "degree": "B.Tech", "level": "ug", "annual_tuition": _TUITION("btech_cse")},
    {"key": "btech_ai_robotics", "name": "B.Tech in Artificial Intelligence & Robotics", "degree": "B.Tech", "level": "ug", "annual_tuition": _TUITION("btech_ai_robotics")},
    {"key": "btech_ece", "name": "B.Tech Electronics & Communication (ECE)", "degree": "B.Tech", "level": "ug", "annual_tuition": _TUITION("btech_ece")},
    {"key": "btech_mech", "name": "B.Tech Mechanical Engineering", "degree": "B.Tech", "level": "ug", "annual_tuition": _TUITION("btech_mech")},
    {"key": "btech_civil", "name": "B.Tech Civil Engineering", "degree": "B.Tech", "level": "ug", "annual_tuition": _TUITION("btech_civil")},
    {"key": "btech_eee", "name": "B.Tech Electrical & Electronics (EEE)", "degree": "B.Tech", "level": "ug", "annual_tuition": _TUITION("btech_eee")},
    {"key": "bsc_agri", "name": "B.Sc (Hons.) Agriculture (ICAR Accredited)", "degree": "B.Sc", "level": "ug", "annual_tuition": _TUITION("bsc_agri")},
    {"key": "bba", "name": "BBA (Bachelor of Business Administration)", "degree": "BBA", "level": "ug", "annual_tuition": _TUITION("bba")},
    {"key": "bca", "name": "BCA (Bachelor of Computer Applications)", "degree": "BCA", "level": "ug", "annual_tuition": _TUITION("bca")},
    {"key": "bdes", "name": "B.Des (School of Design)", "degree": "B.Des", "level": "ug", "annual_tuition": _TUITION("bdes")},
    {"key": "bcom", "name": "B.Com (Bachelor of Commerce)", "degree": "B.Com", "level": "ug", "annual_tuition": _TUITION("bcom")},

    # Postgraduate Programmes (PG)
    {"key": "mba", "name": "MBA (Finance, Operations, HR, Business Analytics, Marketing)", "degree": "MBA", "level": "pg", "annual_tuition": _TUITION("mba")},
    {"key": "mba_agri", "name": "MBA in Agri-Business Management", "degree": "MBA", "level": "pg", "annual_tuition": _TUITION("mba_agri")},
    {"key": "mca", "name": "MCA (Master of Computer Applications)", "degree": "MCA", "level": "pg", "annual_tuition": _TUITION("mca")},
    {"key": "mtech", "name": "M.Tech CSE", "degree": "M.Tech", "level": "pg", "annual_tuition": _TUITION("mtech")},
    {"key": "msc", "name": "M.Sc Sciences & Agriculture", "degree": "M.Sc", "level": "pg", "annual_tuition": _TUITION("msc")},
]


def build_fee_scholarship_form_card(
    selected_program: str | None = None,
    selected_board: str | None = None,
    level: str | None = None,
    only_selected: bool = False,
) -> dict:
    """Constructs an interactive in-chat Fee & Scholarship Assessment Form card.

    Strictly scopes programs according to what the user selected or asked for:
    - If user selected/asked for a UG course: displays ONLY UG courses (or only the selected course).
    - If user selected/asked for a PG course: displays ONLY PG courses.
    - If only_selected is True: restricts the card strictly to what the user selected.
    """
    # Detect level from selected_program if not explicitly given
    if selected_program and not level:
        pg_keys = {"mba", "mba_agri", "mca", "mtech", "msc"}
        level = "pg" if (selected_program in pg_keys or selected_program.startswith("m")) else "ug"

    # Filter programs
    if only_selected and selected_program:
        filtered_progs = [p for p in _ALL_FORM_PROGRAMS if p["key"] == selected_program]
        if not filtered_progs:
            filtered_progs = [p for p in _ALL_FORM_PROGRAMS if p["level"] == (level or "ug")]
    elif level:
        filtered_progs = [p for p in _ALL_FORM_PROGRAMS if p["level"] == level]
    else:
        filtered_progs = list(_ALL_FORM_PROGRAMS)

    # Ensure selected program is in the filtered list
    active_prog = selected_program if (selected_program and any(p["key"] == selected_program for p in filtered_progs)) else (selected_program or None)

    return {
        "type": "fee_scholarship_form",
        "title": "Fee & Merit Scholarship Assessment Form",
        "subtitle": "Select your course and 10+2 board, then enter your marks or rank to calculate your exact net fee." if level != "pg" else "Select your postgraduate programme and enter your qualifying degree marks to calculate your fee & scholarship.",
        "level": level or "ug",
        "only_selected": only_selected,
        "selected_program": active_prog,
        "selected_board": selected_board or "ts_state_board",
        "programs": filtered_progs,
        "boards": [
            {"key": "ts_state_board", "label": "Telangana State Board (BIE TS)", "slab_key": "state_board"},
            {"key": "ap_state_board", "label": "Andhra Pradesh State Board (BIE AP)", "slab_key": "state_board"},
            {"key": "cbse", "label": "CBSE (Central Board)", "slab_key": "cbse"},
            {"key": "icse", "label": "ICSE / ISC (CISCE)", "slab_key": "cbse"},
            {"key": "other_state_board", "label": "Other State Boards (All Over India)", "slab_key": "state_board"},
            {"key": "nios", "label": "NIOS / National Open School", "slab_key": "cbse"},
            {"key": "ib", "label": "International Baccalaureate (IB)", "slab_key": "ib"},
        ] if level != "pg" else [
            {"key": "degree_university", "label": "Recognised University / College", "slab_key": "pg"},
        ],
    }


def build_counsellor_board_card(selected_board: str | None = None) -> dict:
    """Builds interactive board selection card for guided scholarship counselling."""
    return {
        "type": "counsellor_board_selection",
        "title": "Where did you complete your schooling / Intermediate education?",
        "subtitle": "Select the board under which you studied so I can use the appropriate academic assessment criteria.",
        "selected_board": selected_board,
        "options": [
            {"key": "ts_state_board", "label": "Telangana Intermediate (TSBIE)", "short": "TSBIE", "code": "TSBIE"},
            {"key": "ap_state_board", "label": "Andhra Pradesh Intermediate (BIEAP)", "short": "BIEAP", "code": "BIEAP"},
            {"key": "cbse", "label": "CBSE", "short": "CBSE", "code": "CBSE"},
            {"key": "icse", "label": "ISC / ICSE", "short": "ISC", "code": "ISC"},
            {"key": "other_state_board", "label": "Other State Board", "short": "Other State Board", "code": "Other"},
            {"key": "ib", "label": "International Baccalaureate (IB)", "short": "IB", "code": "IB"},
        ],
    }


_FORM_STAGE_OPTIONS = [
    {"key": "1st_year", "label": "Studying Intermediate 1st Year (Class 11)"},
    {"key": "2nd_year", "label": "Studying Intermediate 2nd Year (Class 12)"},
    {"key": "completed", "label": "Completed Intermediate / Class 12 (passed out)"},
]
_FORM_STREAM_OPTIONS = [
    {"key": "MPC", "label": "MPC (Maths, Physics, Chemistry)"},
    {"key": "BiPC", "label": "BiPC (Biology, Physics, Chemistry)"},
    {"key": "MEC", "label": "MEC / CEC / Other"},
]
_FORM_ENTRANCE_OPTIONS = [
    {"key": "none", "label": "No entrance score / not yet"},
    {"key": "tg_eapcet", "label": "TG EAPCET rank"},
    {"key": "ap_eapcet", "label": "AP EAPCET rank"},
    {"key": "jee_main", "label": "JEE Main percentile"},
]


def build_academic_details_form(
    mode: str,
    program_key: str | None,
    program_name: str | None,
    values: dict | None = None,
    show_stream: bool = False,
    show_entrance: bool = False,
    saved_summary: str | None = None,
) -> dict:
    """ONE form for the academic details an admission journey needs: board -> current status -> marks
    (+ 10+2 group when the programme names one, + an optional entrance score for B.Tech / B.Sc Agriculture).
    Values already known in this conversation are pre-filled. Submitting sends the details as structured data
    (``form`` on /api/v1/agent/stream), which the agent validates and evaluates (eligibility or scholarship)."""
    from app.sru_agent.fee_intake import get_max_marks

    values = dict(values or {})
    boards = build_counsellor_board_card()["options"]
    max_table = {b["key"]: {s["key"]: get_max_marks(b["key"], s["key"]) for s in _FORM_STAGE_OPTIONS} for b in boards}
    return {
        "type": "academic_details_form",
        "mode": "scholarship" if mode == "scholarship" else "eligibility",
        "program": program_key,
        "program_name": program_name,
        "title": "Your academic details",
        "subtitle": (f"For {program_name}. " if program_name else "") + "Already shared details are filled in; complete the rest and submit.",
        "boards": [{"key": b["key"], "label": b["label"]} for b in boards],
        "stages": _FORM_STAGE_OPTIONS,
        "max_marks_table": max_table,
        "show_stream": bool(show_stream),
        "streams": _FORM_STREAM_OPTIONS,
        "show_entrance": bool(show_entrance),
        "entrances": _FORM_ENTRANCE_OPTIONS,
        "values": {
            "board_key": values.get("board_key"),
            "academic_stage": values.get("academic_stage"),
            "raw_marks": values.get("raw_marks"),
            "max_marks": values.get("max_marks"),
            "percent": values.get("percent"),
            "stream": values.get("stream"),
            "entrance_type": ("tg_eapcet" if values.get("eapcet_rank") and values.get("admission_route") != "ap_eapcet"
                              else "ap_eapcet" if values.get("eapcet_rank") else
                              "jee_main" if values.get("jee_percentile") else None),
            "entrance_value": values.get("eapcet_rank") or values.get("jee_percentile"),
        },
        "saved_summary": saved_summary,
        "submit_label": "Calculate my scholarship" if mode == "scholarship" else "Check my eligibility",
    }


def build_counsellor_stage_card(board_label: str | None = None, selected_stage: str | None = None) -> dict:
    """Builds interactive academic stage card for guided scholarship counselling."""
    return {
        "type": "counsellor_stage_selection",
        "title": "Which year are you currently studying in?",
        "subtitle": f"Select your academic stage{' under ' + board_label if board_label else ''} so I can ask for the correct marks.",
        "board_label": board_label,
        "selected_stage": selected_stage,
        "options": [
            {
                "key": "1st_year",
                "label": "Intermediate 1st Year (11th)",
                "desc": "Currently in 1st year / completed 1st year exams",
            },
            {
                "key": "2nd_year",
                "label": "Intermediate 2nd Year (12th)",
                "desc": "Currently in 2nd year; preliminary assessment on completed 1st year marks",
            },
            {
                "key": "completed",
                "label": "Completed Intermediate (Passed out)",
                "desc": "Completed 10+2 / Intermediate with final examination score",
            },
        ],
    }


def build_counsellor_marks_card(
    board_key: str | None = None,
    stage_key: str | None = None,
    max_marks: int = 1000,
    board_label: str | None = None,
    default_val: float | None = None,
    title: str | None = None,
    subtitle: str | None = None,
    step_label: str = "Step 3: Academic Marks",
) -> dict:
    """Builds interactive marks input card with inline validation and continue button."""
    is_ib = board_key == "ib" or max_marks == 45
    unit = "/ 45" if is_ib else ("%" if max_marks <= 100 else f"/ {max_marks}")
    stage_name = "Intermediate 1st Year" if stage_key in ("1st_year", "2nd_year") else "Intermediate"
    default_title = (
        "What is your IB Diploma score (out of 45)?" if is_ib else f"What marks have you scored in {stage_name}?"
    )
    default_subtitle = (
        f"Enter your IB Diploma points out of 45 under {board_label or 'International Baccalaureate (IB)'}."
        if is_ib
        else (
            f"Enter your marks scored out of {max_marks} under {board_label or 'your board'}."
            if max_marks > 100
            else f"Enter your percentage scored under {board_label or 'your board'}."
        )
    )
    return {
        "type": "counsellor_marks_input",
        "step_label": step_label,
        "title": title or default_title,
        "subtitle": subtitle or default_subtitle,
        "board_key": board_key or "ts_state_board",
        "stage_key": stage_key or "completed",
        "max_marks": max_marks,
        "board_label": board_label,
        "unit": unit,
        "placeholder": "e.g. 38" if is_ib else (f"e.g. {int(max_marks * 0.88)}" if max_marks > 100 else "e.g. 88%"),
        "default_val": default_val,
    }


def build_counsellor_route_card(selected_route: str | None = None, program_title: str = "B.Tech",
                                step_label: str = "Step 5: Admission Route") -> dict:
    """Builds interactive admission route card for guided scholarship counselling."""
    return {
        "type": "counsellor_route_selection",
        "step_label": step_label,
        "title": f"Which admission route are you planning to use for {program_title}?",
        "subtitle": "Select your admission pathway so we can factor in any entrance rank scholarships.",
        "selected_route": selected_route,
        "options": [
            {"key": "tg_eapcet", "label": "TG EAPCET", "desc": "Telangana State Engineering Entrance (Ranks 1 to 20,000)"},
            {"key": "ap_eapcet", "label": "AP EAPCET", "desc": "Andhra Pradesh State Engineering Entrance (Ranks 1 to 20,000)"},
            {"key": "jee_main", "label": "JEE Main", "desc": "NTA JEE Main (50 to 95+ Percentile)"},
            {"key": "srsat", "label": "SR University SRSAT", "desc": "SR University Scholastic Aptitude Test"},
            {"key": "other", "label": "Other", "desc": "Other state or national entrance exam"},
            {"key": "not_decided", "label": "Not decided yet", "desc": "Assess based on 10+2 Intermediate marks alone"},
        ],
    }


# v4.19.1: the programme step asks the study level first, then lists only that level's programmes (a mixed list
# put MBA between B.Tech and BBA). (key, name sent when clicked, short label)
_LEVEL_PROGRAMS = {
    "ug": [
        ("btech_cse", "B.Tech Computer Science & Engineering (CSE)", "B.Tech CSE"),
        ("btech_ai_robotics", "B.Tech AI & Robotics (Artificial Intelligence & Robotics)", "AI & Robotics"),
        ("btech_ece", "B.Tech ECE (AIML, VLSI, Robotics)", "B.Tech ECE"),
        ("btech_mech", "B.Tech Mechanical / Civil / EEE", "Core Engineering"),
        ("bsc_agri", "B.Sc (Hons.) Agriculture (ICAR Accredited)", "B.Sc Agriculture"),
        ("bba", "Bachelor of Business Administration (BBA)", "BBA"),
        ("bca", "BCA (Bachelor of Computer Applications)", "BCA"),
        ("bdes", "B.Des (Bachelor of Design)", "B.Des"),
    ],
    "pg": [
        ("mba", "Master of Business Administration (MBA)", "MBA"),
        ("mba_agri", "MBA in Agri Business Management", "MBA Agri-Business"),
        ("mca", "MCA (Master of Computer Applications)", "MCA"),
        ("mtech", "M.Tech (all specialisations)", "M.Tech"),
        ("msc", "M.Sc (all specialisations)", "M.Sc"),
    ],
}
LEVEL_UG_LABEL, LEVEL_PG_LABEL = "Undergraduate (UG)", "Postgraduate (PG)"


def build_counsellor_level_card(step_label: str = "Preferred Programme") -> dict:
    """First half of the programme step: Undergraduate or Postgraduate (the click sends the option's label)."""
    return {
        "type": "counsellor_choice",
        "step_label": step_label,
        "title": "Which study level are you looking for?",
        "subtitle": "Choose Undergraduate (UG) or Postgraduate (PG) to see only the matching programmes.",
        "options": [
            {"key": "ug", "label": LEVEL_UG_LABEL,
             "desc": "After 10+2 / Intermediate: B.Tech, B.Sc Agriculture, BBA, BCA, B.Des"},
            {"key": "pg", "label": LEVEL_PG_LABEL, "desc": "After graduation: MBA, MCA, M.Tech, M.Sc"},
        ],
    }


def build_specialisation_card(program_key: str, step_label: str = "Choose a Specialisation") -> dict | None:
    """The specialisations of a one-fee programme (M.Tech, M.Sc) as a selection card, like the programme card.
    The click sends "M.Tech VLSI", which names the programme and the specialisation. None when there are none."""
    f = _fees()
    specs = f.specialisations(program_key)
    if not specs:
        return None
    short = f.short_name(program_key)
    tuition = f.inr(_TUITION(program_key))
    return {
        "type": "counsellor_program_selection",
        "title": f"Which {short} specialisation are you interested in?",
        "subtitle": f"The 2027-28 fee card lists one tuition fee for every {short} specialisation.",
        "step_label": step_label,
        "level": None,
        "selected_program": None,
        "programs": [{"key": f"{program_key}:{i}", "name": f"{short} {spec}", "short": spec, "annual_tuition": tuition}
                     for i, spec in enumerate(specs)],
    }


# Areas of study for the programme catalogue card. Every programme comes from the fee card data (fees.json); an
# area only groups them. A programme the fee card adds later and no area names is still shown, under "More programmes".
_CATALOGUE_AREAS = {
    "ug": (
        ("Engineering (B.Tech)", lambda k: k.startswith("btech_")),
        ("Computing & Sciences", lambda k: k in ("bca", "bsc_cs", "bsc_maths_ai", "bsc_physics", "bsc_chemistry")),
        ("Agriculture", lambda k: k == "bsc_agri"),
        ("Business, Hospitality & Commerce", lambda k: k in ("bba", "bba_specialised", "bsc_hospitality", "bcom")),
        ("Design", lambda k: k == "bdes"),
    ),
    "pg": (
        ("Engineering & Technology", lambda k: k == "mtech"),
        ("Computer Applications", lambda k: k == "mca"),
        ("Management", lambda k: k in ("mba", "mba_agri")),
        ("Sciences & Agriculture", lambda k: k == "msc"),
    ),
}
LEVEL_VIEW_MESSAGE = {"ug": "View UG programmes", "pg": "View PG programmes"}
# Button text for programmes whose short name is long. Each one is also what a tap sends, so it must resolve back to
# the same programme with no specialisation (tested). B.Tech CSE is plain "B.Tech CSE": the official name lists the
# specialisations, and a tap on it used to open the first one (AI & ML) instead of core CSE.
_CATALOGUE_LABELS = {
    "btech_engg_physics": "B.Tech Engineering Physics / Applied Chemistry",
    "btech_iep": "B.Tech IEP",
    "bsc_hospitality": "B.Sc Hospitality",
    "bba_specialised": "Specialised BBA",
    "bsc_cs": "B.Sc Computer Science",
    "bsc_maths_ai": "B.Sc Maths & AI",
    "mba_agri": "MBA Agri Business",
}


def catalogue_label(key: str) -> str:
    """The short button text for one programme in the programme list (also the message a tap sends)."""
    return _CATALOGUE_LABELS.get(key) or _fees().short_name(key)


def build_explore_level_card() -> dict:
    """Explore Programmes, first question: Undergraduate or Postgraduate (the click sends the option's label)."""
    return {
        "type": "counsellor_choice",
        "step_label": "Explore Programmes",
        "title": "Which study level are you looking for?",
        "subtitle": "Choose Undergraduate (UG) or Postgraduate (PG) to view the programmes offered at SR University.",
        "options": [
            {"key": "ug", "label": LEVEL_UG_LABEL,
             "desc": "After 10+2 / Intermediate: Engineering, Computing, Agriculture, Business, Design & Sciences"},
            {"key": "pg", "label": LEVEL_PG_LABEL,
             "desc": "After graduation: Engineering, Computer Applications, Management & Sciences"},
        ],
    }


def build_programme_catalogue_card(level: str) -> dict:
    """Every SR University programme of one study level (UG or PG) as simple buttons, under small area headings.

    Each button shows a short name (``label``) and a tap sends ``message`` (the same short name), which the chat
    answers with that programme's overview and what to explore next. ``switch`` shows the other level. No fees: the
    student asked what is offered."""
    level = "pg" if level == "pg" else "ug"
    f = _fees()
    data = f.load_data()
    keys = [k for k, p in data["programs"].items() if p.get("level", "ug") == level]

    def entry(k: str) -> dict:
        label = catalogue_label(k)
        return {"key": k, "name": data["programs"][k]["name"], "label": label, "message": label}

    groups, used = [], set()
    for label, belongs in _CATALOGUE_AREAS[level]:
        mine = [k for k in keys if belongs(k)]
        if mine:
            used.update(mine)
            groups.append({"label": label, "programs": [entry(k) for k in mine]})
    rest = [k for k in keys if k not in used]
    if rest:
        groups.append({"label": "More programmes", "programs": [entry(k) for k in rest]})
    other = "pg" if level == "ug" else "ug"
    return {
        "type": "programme_catalogue",
        "level": level,
        "academic_year": data.get("academic_year"),
        "title": "Undergraduate (UG) programmes" if level == "ug" else "Postgraduate (PG) programmes",
        "subtitle": "Tap a programme.",
        "count": len(keys),
        "groups": groups,
        "switch": {"level": other, "label": "Postgraduate (PG)" if other == "pg" else "Undergraduate (UG)",
                   "message": LEVEL_VIEW_MESSAGE[other]},
    }


def build_counsellor_program_card(selected_program: str | None = None, step_label: str = "Step 1: Preferred Programme",
                                  level: str | None = None) -> dict:
    """Programme selection card. With `level` ("ug" / "pg") only that level's programmes are listed."""
    if level in _LEVEL_PROGRAMS:
        rows = _LEVEL_PROGRAMS[level]
        subtitle = ("Undergraduate programmes. Choose one to view your exact fee and scholarship breakdown."
                    if level == "ug" else
                    "Postgraduate programmes. Choose one to view your exact fee and scholarship breakdown.")
    else:
        rows = [r for r in _LEVEL_PROGRAMS["ug"] if r[0] in ("btech_cse", "btech_ai_robotics", "btech_ece", "btech_mech")]
        rows += [_LEVEL_PROGRAMS["pg"][0]] + [r for r in _LEVEL_PROGRAMS["ug"] if r[0] in ("bba", "bsc_agri")]
        subtitle = "Choose a programme or degree to view your exact fee and scholarship breakdown."
    return {
        "type": "counsellor_program_selection",
        "title": "Which course are you considering?",
        "subtitle": subtitle,
        "step_label": step_label,
        "level": level if level in _LEVEL_PROGRAMS else None,
        "selected_program": selected_program or None,
        "programs": [{"key": k, "name": name, "short": short, "annual_tuition": _fees().inr(_TUITION(k))}
                     for k, name, short in rows],
    }



# ---- Hostel interest and regional personalization (docs/74) ---------------------------------------------------

HOME_STATE_QUESTION = ("May I know which state you're from? I'd love to help make your transition to "
                       "SR University more comfortable.")

HOME_AWAY_ACTIONS = (
    {"key": "new_home", "title": "Your New Home", "description": "Rooms, accommodation types, facilities and fees",
     "prompt": "Tell me about the hostel rooms, accommodation types, facilities and fees"},
    {"key": "comfort_food", "title": "Comfort & Food", "description": "Mess, dining, food and amenities",
     "prompt": "Tell me about the hostel mess, dining and amenities"},
    {"key": "community", "title": "Find Your Community", "description": "Clubs, campus life, events and support",
     "prompt": "What clubs, events and student support are there on campus?"},
    {"key": "journey", "title": "Plan Your Journey", "description": "Location, travel, arrival and hostel joining",
     "prompt": "How do I reach SR University and get ready to join the hostel?"},
)

_HOME_AWAY_MESSAGES = {
    "out_of_state": "Moving to a new state is a big step, and we're here to help you settle in at SR University.",
    "home": "Stay close to home and enjoy the comfort and convenience of living right on campus.",
    "international": "You're warmly welcome at SR University, and we're here to help you settle in.",
}


def build_home_state_form(selected: str | None = None, problem: str | None = None) -> dict:
    """The boxed 'Let's get to know you better' form: one searchable list of the 28 states, 8 union territories
    and Outside India. Submitted as structured data (``home_state`` on /api/v1/agent/stream)."""
    from app.sru_agent import home_states

    return {
        "type": "home_state_form",
        "title": "Let's get to know you better",
        "subtitle": "Personalized hostel assistance",
        "description": HOME_STATE_QUESTION,
        "label": "Home state",
        "placeholder": "Select your state",
        "options": home_states.options(),
        "selected": selected if home_states.by_name(selected) else None,
        "continue_label": "Continue",
        "later_label": "Maybe later",
        "privacy_note": "Used to personalize your university guidance.",
        "problem": problem,
    }


def build_home_away_card(state_name: str, greeting: str | None = None) -> dict:
    """'Your Home Away From Home': a symbolic journey from the student's home state to SR University, a short
    welcome, and four sections that each start a hostel / campus answer from the agent."""
    from app.sru_agent import home_states

    state = home_states.by_name(state_name)
    category = home_states.category(state) or "out_of_state"
    return {
        "type": "home_away_card",
        "title": "Your Home Away From Home",
        "subtitle": "A new place. New friendships. A new beginning.",
        "from": {"name": state.name if state else state_name, "code": state.code if state else "",
                 "label": "Your home" if category != "international" else "Your home country"},
        "to": {"name": "SR University", "place": "Warangal, Telangana"},
        "category": category,
        "message": _HOME_AWAY_MESSAGES[category],
        "greeting": greeting or "",
        "actions": [dict(a) for a in HOME_AWAY_ACTIONS],
        "change_label": "Change state",
        "change_prompt": "Change my home state",
    }
