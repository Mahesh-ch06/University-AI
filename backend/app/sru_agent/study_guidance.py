"""Read-only course exploration for public chat.

A subject in the catalogue is separate from the applicant's saved programme.
Each recognised question must be covered in full, including multi-line questions.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from . import campus_facts, eligibility, fees
from .focused_answers import Reply, _source

_CURRICULUM = _source("06_curricula_and_course_structures.md", "SRU programmes and R23 course examples")
_PATHWAYS = _source("22_academic_pathways.md", "SRU academic pathways")
_RESEARCH = _source("03_phd_and_research_regulations.md", "SRU Ph.D. regulations")
_VISITS = _source("12_strengths_faculty_and_visits_nov2026.md", "SRU faculty directory · November 2026")
_CAMPUS = _source("01_campus_life_and_facilities.md", "SRU campus facilities")
_IEP = _source("17_international_engineering_programme_iep_2026.md", "International Engineering Programme")
_HOSTEL = _source("04_hostels_rules_and_discipline_code.md", "SRU residence and dining")
_ELIGIBILITY = ("Eligibility criteria", "Scholarship slabs")
_ME = "btech_mech"
_CSE = "btech_cse"


@dataclass(frozen=True)
class Guide:
    area: str
    reply: Reply



def _bba_branches() -> str:
    """BBA options from the fee-policy programme list, so the reply cannot drift from the data."""
    programs = fees.load_data()["programs"]
    general, specialised = programs["bba"], programs["bba_specialised"]
    areas = re.search(r"\(([^)]+)\)", specialised["name"])[1].split(", ")
    listed = ", ".join(areas[:-1]) + " and " + areas[-1] if len(areas) > 1 else areas[0]
    return (f"SRU offers the {general['duration_years']}-year **BBA** and a {specialised['duration_years']}-year "
            f"**BBA with specialisations** in {listed}. Which area interests you?")

def _policy() -> dict:
    policy = fees.load_data()
    return _source(policy["policy_id"], policy["source"])


def _course(key: str, text: str, chips: tuple[str, ...] = _ELIGIBILITY) -> Guide:
    return Guide(key, Reply(text, (_policy(), _CURRICULUM), chips=chips))


def _slabs(key: str) -> Guide | None:
    policy = fees.load_data()
    group = policy["slab_sets"][policy["programs"][key]["slab_set"]]
    state, cbse = group.get("state_board"), group.get("cbse")
    if fees.is_pg_program(key) or not state or not cbse:
        return None
    lines = [f"**{fees.short_name(key)} · {policy['academic_year']}**\n",
             "These are the minimum Intermediate scores for each tuition scholarship.\n",
             "| Tuition reduction | State board | CBSE |", "|---|---|---|"]
    by_rate = {r["percent"]: r["min"] for r in cbse}
    if by_rate.keys() != {r["percent"] for r in state}:
        return None
    lines.extend(f"| {r['percent']}% | {r['min']}% | {by_rate[r['percent']]}% |" for r in state)
    lines.append("\nThe highest qualifying band applies, subject to verification. Would you like an estimate?")
    return Guide(key, Reply("\n".join(lines), (_policy(),),
                            chips=(f"Calculate my scholarship for {fees.short_name(key)}",)))


def _engineering(q: str, area: str) -> Guide | None:
    if re.fullmatch(r"(?:school of engineering )?(?:btech )?(?:eee )?electric ve(?:ch|h)icles?", q):
        from .admission_answers import _programme_overview
        text = _programme_overview("btech_eee", "B.Tech Electric Vehicles")
        return _course("btech_eee", text) if text else None
    if re.fullmatch(r"mtech (?:in )?(?:cse|eee|ece|ce|me)", q):
        from .admission_answers import _programme_overview
        text = _programme_overview("mtech", q)
        return _course("mtech", text, ("Eligibility criteria", "M.Tech tuition")) if text else None
    if re.fullmatch(r"(?:btech )?(?:me|mechanical(?: engineering)?) robotics and automation(?: course details)?", q):
        intro = "**Robotics and Automation** is a specialisation in **B.Tech Mechanical Engineering**."
        if "details" in q or area == _ME:
            intro += ("\n\nThe R23 curriculum combines thermodynamics and product design with robot sensors, "
                      "ROS (Robot Operating System) and collaborative robot safety.")
        return _course(_ME, intro + "\n\nWhich part would you like to explore?",
                       ("Mechanical course details", "Eligibility criteria", "Scholarship slabs", "Mechanical placements"))
    if re.fullmatch(r"how many btech speciali[sz]ations (?:are available|does sru offer)", q):
        programs = fees.load_data()["programs"]
        counts = {fees.short_name(key): len(fees.specialisations(key)) for key in programs
                  if key.startswith("btech_") and key != "btech_iep" and fees.specialisations(key)}
        return Guide("engineering", Reply(
            f"SRU lists **{sum(counts.values())} specialisation options** across these B.Tech branches. "
            "A track offered by two branches counts once in each.\n\n"
            + "\n".join(f"- {name} · {count}" for name, count in counts.items()),
            (_policy(),), chips=("B.Tech courses", "B.Tech CSE courses", "B.Tech ECE courses")))
    if q in {"me mechanical engineering", "mechanical course details", "btech mechanical engineering course details"}:
        return _course(_ME, "**B.Tech Mechanical Engineering** covers machine design, manufacturing and heat transfer. "
                       "Do you prefer building robots or improving production processes?",
                       ("ME Robotics and Automation", "Smart Manufacturing"))
    if q == "smart manufacturing" and area == _ME:
        return _course(_ME, "Mechanical Engineering’s **Smart Manufacturing** track covers 3D printing, additive "
                       "manufacturing, production data and digital supply chains in the R23 curriculum.")
    q = re.sub(r"^btech (cse|ece) (courses|branches|programmes)$", r"btech \2 in \1", q)
    catalogue = re.fullmatch(r"(?:(?:what|which|list|show me|show|tell me)(?: all)? )?(?:are )?(?:the )?(?:available )?"
                             r"(?:(?:btech|engineering) (?:courses|programmes|programs|branches)|"
                             r"(?:courses|programmes|programs|branches)(?: are)?(?: (?:available|offered|there))? in (?:btech|engineering))"
                             r"(?: are)?(?: (?:there|available|offered))?(?: (?:do|does|can|could) (?:i|we|you|sru|students?)"
                             r"(?: (?:have|offer|choose|take|join|study|pick|select|get|do))?(?: from)?)?"
                             r"(?: in (?:the )?(computer science|cse|ece)(?: department)?)?", q)
    if catalogue:
        if not catalogue[1]:
            programmes = [p["name"].split(" (")[0] for k, p in
                          fees.load_data()["programs"].items() if k.startswith("btech_")]
            return Guide("engineering", Reply("These are the **B.Tech options for 2027–28**:\n\n- " + "\n- ".join(programmes)
                         + "\n\nWhich branch interests you?", (_policy(),),
                         chips=("B.Tech CSE", "B.Tech ECE", "B.Tech Mechanical")))
        key = "btech_ece" if catalogue[1] == "ece" else _CSE
        return _course(key, f"**{fees.short_name(key)}** offers these specialisations for 2027–28.\n\n- "
                       + "\n- ".join(fees.specialisations(key)) + "\n\nWhich one would you like to explore?",
                       ("VLSI careers", "ECE subjects") if key == "btech_ece"
                       else ("CSE AIML subjects", "CSE Cybersecurity", "Data Science"))
    if re.fullmatch(r"(?:what (?:are the )?)?(?:available )?speciali[sz]ations in eee", q):
        return _course("btech_eee", "**EEE** offers " + " and ".join(fees.specialisations("btech_eee")) + ".")
    if q in {"difference between eee and renewable energy", "eee vs renewable energy"}:
        return _course("btech_eee", "**EEE** covers circuits, machines and power transmission. **Renewable Energy** "
                       "is an EEE specialisation. R23 examples include wind power, solar PV and smart grids.")
    if q in {"what is vlsi and what career opportunities are available", "vlsi careers", "what is vlsi"}:
        return _course("btech_ece", "**VLSI** means very-large-scale integration, combining many transistors on a "
                       "chip. CMOS design, low-power circuits and testing can lead towards chip design or verification.")
    if re.fullmatch(r"(?:does (?:sr university|sru) offer )?(?:btech )?ece (?:with )?robotics and automation", q):
        return _course("btech_ece", "Yes. SRU offers **Robotics and Automation** under B.Tech ECE.")
    if q in {"what subjects are taught in electronics and communication engineering", "ece subjects"}:
        return _course("btech_ece", "The R23 **ECE** core includes signals and systems, analogue circuits, "
                       "digital electronics and electromagnetic waves.", ("VLSI careers", "B.Tech ECE courses"))
    if re.fullmatch(r"difference between (?:regular )?civil(?: engineering)? and civil (?:with )?robotics and automation", q):
        return Guide("civil", Reply("Civil Engineering focuses on structures and infrastructure. For 2027–28, "
                     "SRU lists **Robotics and Automation** under Mechanical, ECE and CSE. We don’t have a confirmed "
                     "update on a Civil robotics track yet.", (_policy(),), chips=("ME Robotics and Automation",)))
    if q in {"what is btech food technology", "btech food technology course details"}:
        return _course("btech_food_tech", "**B.Tech Food Technology** focuses on how food is processed, preserved "
                       "and tested for quality. SRU lists it as a four-year degree.")
    if re.fullmatch(r"(?:what is )?applied chemistry with ai (?:nano)?robotics and drug discovery", q):
        return _course("btech_engg_physics", "SRU calls this **B.Tech Applied Chemistry with AI, Nanorobotics "
                       "and Drug Discovery**. It connects chemistry with computational methods for exploring "
                       "potential medicines. Both PCM and PCB are listed entry routes.")
    return None


def _computing(q: str) -> Guide | None:
    if re.fullmatch(r"(?:difference between )?(?:btech )?(?:regular )?cse (?:vs|and) cse (?:with )?aiml|"
                    r"(?:what subjects will i study in )?cse (?:with )?aiml(?: subjects)?|"
                    r"which speciali[sz]ation should i choose (?:if i want )?to become an ai engineer", q):
        return _course(_CSE, "**Core CSE** gives you a broad software foundation. For AI engineering, consider "
                       "**CSE AIML**. The R23 track adds statistical machine learning and generative AI, with "
                       "electives such as computer vision, deep learning and natural language processing.",
                       ("CSE career options", "Data Science", "CSE Cybersecurity"))
    if re.fullmatch(r"(?:difference between )?cse cyber ?security(?: (?:and|vs) (?:regular )?cse)?", q):
        return _course(_CSE, "**Core CSE** covers programming, networks and software engineering. "
                       "**CSE Cyber Security** focuses on protecting systems and data. R23 electives include "
                       "secure coding and digital forensics.", ("CSE Cybersecurity careers", "CSE career options"))
    if re.fullmatch(r"(?:what (?:are the )?career opportunities (?:are available )?after (?:completing )?)?"
                    r"(?:btech )?cse(?: cyber ?security)?(?: careers?| career options)?", q) and "career" in q:
        roles = ("security analysis, incident response and digital forensics" if "security" in q
                 else "software development, data analysis, testing and systems engineering")
        return _course(_CSE, f"You could explore **{roles}**. Which of these areas would you like to practise "
                       "through a project?", ("CSE AIML subjects", "CSE Cybersecurity", "Data Science"))
    if re.fullmatch(r"(?:what is )?data science(?: and what will i learn in this speciali[sz]ation)?", q):
        return _course(_CSE, "**Data Science** uses data to answer questions and make predictions. "
                       "SRU’s R23 CSE track covers visualisation, business intelligence and advanced analytics. "
                       "Electives include Python data analysis and pattern recognition.", ("CSE AIML subjects", "CSE career options"))
    if re.fullmatch(r"(?:what is )?cse robotics and automation", q):
        return _course(_CSE, "**CSE Robotics and Automation** approaches robots through software, algorithms and "
                       "control logic. If you prefer machine design, compare it with Mechanical Robotics.",
                       ("ME Robotics and Automation", "B.Tech CSE courses"))
    if re.fullmatch(r"(?:what is )?quantum (?:computing and )?ai(?: is it available as a btech programme)?", q):
        return _course(_CSE, "**Quantum AI** explores using quantum computing methods for AI problems. "
                       "At SRU it’s a specialisation within B.Tech CSE.", ("B.Tech CSE courses", "CSE AIML subjects"))
    if re.fullmatch(r"which cse speciali[sz]ation is suitable for (?:someone interested in )?software development", q):
        return _course(_CSE, "For general software development, start with **core CSE**. Data structures, operating "
                       "systems and software engineering support many developer roles. Which field interests you?",
                       ("CSE AIML subjects", "CSE Cybersecurity", "Data Science"))
    if re.fullmatch(r"can (?:i|a student) (?:without prior programming knowledge join cse|join cse without (?:prior )?programming knowledge)", q):
        minimum = fees.load_data()["programs"][_CSE]["min_percent"]
        return _course(_CSE, f"Yes. The listed entry requirement is **{minimum}% in Intermediate with MPC**. "
                       "Prior coding experience isn’t required. R23 starts with problem solving using Python, C or Java.")
    if re.fullmatch(r"bca (?:with )?cloud computing(?: course)?(?: details)?", q):
        return _course("bca", "**Cloud Computing** is a subject in SRU’s three-year BCA, alongside programming, "
                       "databases and web development. The current degree title is **BCA**.")
    if q in {"bca careers", "career options after bca"}:
        return _course("bca", "BCA subjects include Java, web programming and databases. "
                       "You could explore junior developer, web developer or database support roles. "
                       "Which area interests you most?", ("BCA course details", "Placement training"))
    if (re.search(r"\b(?:bachelor of computer applications|bca)\b", q)
            and set(q.split()) <= set("please tell me about give show explain the bachelor of computer applications "
                                      "bca course and details placements placement eligibility criteria".split())
            and "placement" in q and "eligibility" in q and ("course" in q or "details" in q or "and" in q)):
        return Guide("bca", Reply(
            "**BCA** covers programming, databases, web development and cloud computing.\n\n"
            + eligibility.rule_text("bca", invite_check=False)
            + "\n\n**Placements**\nCSSP offers aptitude practice, technical training and interview preparation. "
              "Each employer sets its own selection criteria. Would you like to explore BCA careers?",
            (_policy(), _CURRICULUM, _source("05_career_and_placement_policy.md", "Placement preparation")),
            chips=("BCA careers", "Placement training")))
    if q in {"mca", "mca subjects", "mca course details"}:
        return _course("mca", "SRU’s **two-year MCA** covers advanced data structures, databases, software "
                       "engineering, AI and cloud computing. R23 includes a full-semester major project.",
                       ("MCA eligibility criteria", "MCA placements"))
    return None


def _schools(q: str, area: str) -> Guide | None:
    if q in {"school of design", "what design programmes are available", "design programmes", "bdes"}:
        names = " and ".join(fees.specialisations("bdes"))
        return _course("bdes", f"SRU’s four-year **B.Des** offers **{names}**. "
                       "Would you like to check the entry requirements or explore Fashion Design?",
                       ("Eligibility criteria", "Fashion Design", "Scholarship slabs"))
    if re.fullmatch(r"(?:what is (?:the )?bachelor degree of |bdes )?fashion design(?:ing)?", q):
        return _course("bdes", "**Fashion Design** is a specialisation in SRU’s four-year Bachelor of Design "
                       "(B.Des). It focuses on clothing and creative design. Would you like to check eligibility?",
                       ("Eligibility criteria", "Scholarship slabs"))
    if area == "bdes" and re.fullmatch(r"how many seats are avail[a]?ble|seats available", q):
        return Guide(area, Reply("We don’t have a confirmed update on remaining B.Des seats from SR University yet."))
    if q in {"school of sciences and humanities", "sciences and humanities"}:
        return Guide("sciences", Reply("The **School of Sciences and Humanities** had 80 faculty profiles in "
                     "November 2026. Are you looking for science degrees or communication courses?",
                     (_VISITS,), chips=("Science degrees", "Communication courses")))
    if area == "sciences" and q in {"indetailed course discipline", "course disciplines", "science degree details"}:
        return Guide(area, Reply("**Physics** explores matter and energy. **Chemistry** focuses on substances "
                     "and reactions. **Mathematics and AI** combines mathematical modelling with computing. "
                     "Do you prefer laboratory experiments or solving problems with data?", (_policy(),),
                     chips=("View UG programmes", "Communication courses")))
    if area == "sciences" and q in {"what are the courses available in this department", "science degrees",
                                    "courses"}:
        names = [fees.load_data()["programs"][key]["name"] for key in ("bsc_physics", "bsc_chemistry", "bsc_maths_ai")]
        return Guide(area, Reply("SRU’s science degree options include **" + ", ".join(names) +
                     "**. Would you like to compare them?", (_policy(),),
                     chips=("Science degree details", "Communication courses", "View PG programmes")))
    if q == "communication courses":
        return Guide("sciences", Reply("R23 includes **Language Skills** and **Life Skills** in first-year "
                     "engineering. BBA includes **Business Communication**. Are you looking for a degree or "
                     "a subject within a programme?", (_CURRICULUM,), chips=("View UG programmes", "View PG programmes")))
    if q in {"post graduate careers", "postgraduate careers", "pg career options"}:
        return Guide("pg", Reply("Which field are you considering? For example, an MCA can lead towards software "
                     "development and an MBA towards management. I can help compare the options.", (_CURRICULUM,),
                     chips=("MCA course details", "View PG programmes")))
    if q in {"study abroad", "study abroad university", "iep universities"}:
        return Guide("btech_iep", Reply("SRU’s **International Engineering Programme** for CSE and ECE begins in "
                     "Warangal and finishes in the US. With **2+2**, you spend two years at each university. "
                     "With **3+1**, you spend the final year in the US. Which pathway interests you?",
                     (_IEP,), chips=("2+2 universities", "3+1 universities")))
    if area == "btech_iep" and q in {"2+2 universities", "3+1 universities"}:
        names = ("Saint Louis University and the University of New Haven" if q.startswith("2")
                 else "UMass Lowell and the University of Missouri")
        return Guide(area, Reply(f"SRU’s IEP partners for **{q[:3]}** include {names}. "
                                 "Confirm your transfer conditions with International Affairs.", (_IEP,)))
    if re.fullmatch(r"(?:(?:astra )?school of business |bba )?(?:ibap|3\+2)(?: programme)?", q):
        return Guide("ibap", Reply("**BBA IBAP** is a 3+2 pathway. Spend three years at SRU for the BBA, "
                     "then two at UMass Lowell in the US for an MBA or an MS in Finance or Business Analytics.",
                     (_PATHWAYS,), chips=("View UG programmes", "View PG programmes")))
    if q in {"what are the faculty achievements", "faculty achievements"}:
        return Guide("faculty", Reply("In November 2026, **316 of 340** SRU faculty profiles listed a Ph.D. "
                     "Which department or faculty member’s research or awards should we look at?", (_VISITS,)))
    if re.fullmatch(r"(?:msc agriculture (?:branches|specialisations)(?: list)?|school of agriculture(?: all branches)?)", q):
        tracks = [name for name in fees.specialisations("msc") if name != "Computer Science"]
        text = "**M.Sc. Agriculture** offers " + ", ".join(tracks) + "."
        if "school" in q:
            text += " SRU also offers **B.Sc. (Hons.) Agriculture** and **MBA in Agri Business Management**."
        return _course("agriculture", text, ("M.Sc. Agronomy", "Agriculture practical training", "Agriculture careers"))
    if q in {"msc agronomy", "agronomy", "msc agriculture agronomy"}:
        return Guide("agriculture", Reply("**Agronomy** is a two-year M.Sc. Agriculture specialisation. "
                     "It focuses on crop production, soil and field management. Which part interests you?",
                     (_CURRICULUM, _PATHWAYS), chips=("Agriculture practical training", "Agriculture careers")))
    if q in {"bsc agriculture", "bsc hons agriculture"}:
        return _course("bsc_agri", "**B.Sc. (Hons.) Agriculture** is a four-year degree covering agronomy, "
                       "horticulture, soil science and plant breeding. Would you like to explore field work or careers?",
                       ("Agriculture practical training", "Agriculture careers", "Eligibility criteria"))
    if (q in {"agriculture practical training", "faculty labs or career opportunities of school of agriculture",
              "agriculture careers", "what career opportunities are available after agriculture"} or
            area in {"agriculture", "bsc_agri"} and q in {"faculty labs or career opportunities",
            "how will be the practical and training of this department", "practical training", "career opportunities"}):
        details = []
        if "faculty" in q:
            details.append("In November 2026, SRU listed **19 Agriculture faculty**, 16 with PhDs.")
        if "career" not in q or "labs" in q:
            details.append("Students can explore field work on a **50+ acre experimental farm** with polyhouses, "
                           "a weather station and labs for soil science, agronomy and plant pathology.")
        if "career" in q:
            details.append("Career paths include crop research, agricultural extension and agribusiness.")
        return Guide("agriculture", Reply("\n\n".join(details), (_PATHWAYS,),
                     chips=("M.Sc. Agriculture branches", "B.Sc Agriculture placements")))
    return None


def _research(q: str, area: str) -> Guide | None:
    if re.fullmatch(r"(?:cse)?phd(?:program(?:me)?)?parttime|parttimephd(?:incse)?", q.replace(" ", "")):
        return Guide("phd", Reply("For a **part-time Ph.D.**, SRU requires employment at a recognised institution "
                     "or industry and an employer NOC releasing you for coursework. Are you checking eligibility "
                     "or funding?", (_RESEARCH,), chips=("PhD eligibility", "PhD assistantships")))
    if re.fullmatch(r"difference between phd (?:application form )?chancellor fellowship(?: program)?"
                     r"(?: only for cse)?(?: apply here)?(?: and)? phd (?:application form )?full time (?:and )?part time", q):
        return Guide("phd", Reply("The regular **Ph.D.** application covers full-time and employed part-time study. "
                     "The **Chancellor Fellowship** form you mention is labelled for CSE. We don’t have a confirmed "
                     "update on that fellowship’s award or eligibility terms yet.", (_RESEARCH,),
                     chips=("PhD assistantships", "PhD eligibility")))
    if q in {"phd assistantships", "what is the targeted financial assistantships", "phd financial assistantships"}:
        return Guide("phd", Reply("SRU offers competitive **monthly assistantships** to full-time Ph.D. scholars. "
                     "They normally run for three years and require eight hours of teaching or lab assistance "
                     "each week, progress reports and satisfactory teaching feedback. An award is separate from admission.",
                     (_RESEARCH,), chips=("PhD eligibility", "Part-time PhD")))
    if q == "phd eligibility" or area == "phd" and q in {"is there any eligibility criteria for this",
                                                        "eligibility criteria", "eligibility"}:
        return Guide("phd", Reply("One Ph.D. entry route is a qualifying **master’s with 55% aggregate** or "
                     "equivalent, with category relaxations. Selection weighs the qualifying exam at 70% and "
                     "the interview and proposal at 30%. Assistantships are competitive and for full-time scholars.",
                     (_RESEARCH,), chips=("PhD assistantships", "Part-time PhD")))
    if re.fullmatch(r"(?:is )?masters? in cse and (?:post graduation )?mtech (?:the )?same|masters? in cse vs mtech", q):
        return Guide("mtech", Reply("An **M.Tech in CSE** is one type of master’s degree. The term “master’s in "
                     "computer science” is broader and can also mean an M.Sc. SRU’s two-year M.Tech CSE offers "
                     "Data Science and AIML.", (_PATHWAYS, _CURRICULUM), chips=("M.Tech CSE", "View PG programmes")))
    return None


def _campus(q: str, state: dict) -> Guide | None:
    if re.fullmatch(r"(?:campus )?sports(?: and (?:fitness|firness))?(?: facilities)?", q) \
            and (facilities := campus_facts.sports_sentence()):   # SRU's list, and where the sports area and the gym are
        return Guide("campus", Reply(facilities + " There’s also a **400 m running track**. "
                     "Do you prefer indoor or outdoor activities?",
                     (campus_facts.SPORTS_SOURCE, _CAMPUS), chips=("Indoor sports", "Outdoor sports")))
    if q in {"indoor sports", "outdoor sports"}:
        names = campus_facts.indoor() if q.startswith("indoor") else campus_facts.outdoor()
        if names:
            where = campus_facts.location()
            detail = (f"**Indoor sports:** {campus_facts.listed(names)}"
                      + (f", in the sports area **{where}**, along with the gym." if where else ".")
                      if q.startswith("indoor") else
                      f"**Outdoor sports:** {campus_facts.listed(names)}. There’s also a 400 m running track and "
                      "cricket practice nets.")
            return Guide("campus", Reply(detail, (campus_facts.SPORTS_SOURCE, _CAMPUS)))
    if q in {"how safe is the campus", "campus safety", "is the campus safe"}:
        return Guide("campus", Reply("SRU has **24-hour security staff** and CCTV across the academic blocks, "
                     "hostels and gates. Are you asking about residence rules or getting to campus?",
                     (_CAMPUS,), chips=("Hostel rules", "Campus directions")))
    if q in {"what is the hostel fee and food quality", "hostel fees and food", "hostel fee and food quality"}:
        prices = fees.load_data()["hostel"]["per_year"].values()
        return Guide("hostel", Reply(f"The **2027–28 hostel fee** ranges from **{fees.inr(min(prices))} to "
                     f"{fees.inr(max(prices))} per year** depending on room type. Meals are included. "
                     "SRU describes nutritionist-planned vegetarian and non-vegetarian menus. "
                     "Which room type are you considering?", (_policy(), _HOSTEL),
                     chips=("AC hostel fees", "Non-AC hostel fees")))
    if re.fullmatch(r"what is the total (?:four|4) year fee", q):
        key = state.get("active_program")
        if key and fees.load_data()["programs"].get(key, {}).get("duration_years") == 4:
            fee = fees.calculate_fee(key)
            if fee.get("full_course_total"):
                return Guide(key, Reply(f"**{fee['program']}** totals **{fee['full_course_total']}** for standard "
                             f"four-year entry ({fee['academic_year']}), before scholarships and excluding hostel "
                             "and transport. Lateral entry follows a different schedule.", (_policy(),),
                             chips=("Scholarship slabs", "Calculate my scholarship")))
    return None


def _normalise(text: str) -> str:
    text = re.sub(r"(?<=\w)\.(?=\w)", "", text.casefold()).replace("&", " and ")
    text = " ".join(re.findall(r"\w+|\+", text))
    text = text.replace(" + ", "+").replace("acheivements", "achievements").replace("carrers", "careers")
    text = text.replace("graducate", "graduate").replace("gradution", "graduation")
    text = re.sub(r"\b(?:artificial intelligence|ai) (?:and )?(?:machine learning|ml)\b", "aiml", text)
    text = re.sub(r"^(?:what is )?(?:the )?(?=difference between)", "", text)
    return re.sub(r" (?:at|in) (?:sr university|sru)$", "", text)


def _one(q: str, area: str, state: dict) -> Guide | None:
    if area in fees.load_data()["programs"]:
        if q in {"eligibility", "eligibility criteria", "eligible criteria", "entry requirements"}:
            return Guide(area, Reply(eligibility.rule_text(area, invite_check=False), (_policy(),),
                         chips=(f"Check {fees.short_name(area)} eligibility",)))
        if re.fullmatch(r"(?:what are the )?scholarship slabs?(?: available)?(?: for (?:this|the) programme)?", q):
            return _slabs(area)
        if q in {"checking", "just checking"}:
            return Guide(area, Reply(f"What would you like to check for **{fees.short_name(area)}**?",
                                     (_policy(),), chips=_ELIGIBILITY))
    if q in {"how can i train you more", "how can i train you", "how have you been trained",
             "how you have been trained", "how are you trained"}:
        return Guide("help", Reply("I use SR University’s information and calculators to answer questions. "
                     "You can correct me here or use the feedback option. A chat message doesn’t change university policy."))
    if q in {"who developed you", "who built you", "who created you"}:
        from .conduct import IDENTITY_LINE
        return Guide("help", Reply(IDENTITY_LINE + " I don’t have a confirmed update on the development team yet."))
    if q in {"what scholarship will my child receive", "which scholarship can my child get"}:
        return Guide("family", Reply("Let’s check your child’s scholarship separately. Which programme and "
                     "board are they studying under? The estimate needs their own final result."))
    if area == "family" and re.fullmatch(r"(?:he|she|they) (?:got|scored) (?:100|\d{1,2})", q):
        return Guide("family", Reply(f"Does **{q.split()[-1]}** mean a percentage or marks out of a total? "
                     "Which course and board should I use for your child?"))
    if re.fullmatch(r"i completed bipc can i join cse biotechnology or agriculture", q):
        p = fees.load_data()["programs"]
        return Guide("bipc", Reply(f"With **BiPC**, you can consider **B.Tech Biotechnology** "
                     f"({p['btech_biotech']['min_percent']}% minimum) and **B.Sc. (Hons.) Agriculture** "
                     f"({p['bsc_agri']['min_percent']}%). **CSE** requires MPC and {p[_CSE]['min_percent']}%. "
                     "Final admission depends on document checks and seat availability.", (_policy(),),
                     chips=("B.Tech Biotechnology eligibility", "B.Sc Agriculture")))
    return _engineering(q, area) or _computing(q) or _schools(q, area) or _research(q, area) or _campus(q, state)


def read(message: str, state: dict, history: list, *, source: str) -> Guide | None:
    if source not in {"typed", "button"} or len(message) > 750 or not fees.load_data().get("verified"):
        return None
    if "%" in message:
        # Evaluate only the stated academic threshold, without treating postgraduate
        # marks as a fresh Intermediate result or deciding equivalence or admission.
        master = re.fullmatch(
            r"i have (?:a )?master(?:['’]?s)? degree(?: from [a-z. ]{2,80})? with (?:the )?"
            r"(\d{1,2}(?:\.\d+)?|100)%[., ]+(?:what are (?:the|my) possibilities of|can i (?:apply for|pursue)) "
            r"(?:a )?ph\.?d\.? in cse(?: (?:at )?(?:sru|sr university))?[.?! ]*", message.strip(), re.I)
        if master and float(master[1]) >= 55:
            return Guide("phd", Reply(f"**{master[1]}%** clears the **55%** threshold for a qualifying master’s "
                         "degree. For a CSE Ph.D., SRU must still check your degree and subject. Selection also "
                         "depends on the qualifying exam, interview and research proposal.", (_RESEARCH,),
                         chips=("PhD eligibility", "PhD assistantships")))
        return None
    if re.search(r"[@₹%]|https?://|[^\x00-\x7f‘’“”–—]", message, re.I):
        return None
    area = state.get("study_focus") or ""
    q = _normalise(message)
    # Resolve public choices emitted by this guide without invoking a model. Fee
    # data still passes through the same contact check as typed estimates.
    if source == "button":
        if q in {"ac hostel fees", "non ac hostel fees", "hostel fees"}:
            from .admission_answers import _room_lines
            return Guide("hostel", Reply(_room_lines(q) + " Would you like to compare room facilities?",
                         (_policy(),), chips=("Hostel facilities", "Hostel rules")))
        if q == "mtech tuition":
            fee = fees.calculate_fee("mtech")
            if fee.get("status") == "ok":
                return Guide("mtech", Reply(f"**M.Tech** tuition for the first year is **{fee['tuition_first_year']}** "
                             f"({fee['academic_year']}) before scholarships. Mandatory charges and accommodation "
                             "are separate.", (_policy(),), chips=("Eligibility criteria", "M.Tech placements")))
        if q == "hostel rules":
            from .campus_guide import residence_hours
            hours = residence_hours("hostel curfew")
            if hours:
                return Guide("hostel", Reply(hours, (_HOSTEL,), chips=("Hostel facilities", "Mess timings")))
        if q == "university bus routes":
            from .focused_answers import _routes
            return Guide("campus", _routes(overview=True))
        if q == "campus directions":
            from .focused_answers import _conversation_detail
            if directions := _conversation_detail(q, ""):
                return Guide("campus", directions)
        if q == "explore other programmes":
            return Guide("branches", Reply("Which level would you like to explore?",
                         chips=("View UG programmes", "View PG programmes")))
    if q == "bba branches":
        return Guide("bba", Reply(_bba_branches(), (_CURRICULUM,), chips=_ELIGIBILITY))
    if q == "ba courses":
        return Guide("arts", Reply("SR University hasn’t confirmed a BA intake for "
                     f"{fees.load_data()['academic_year']} yet. Would you like to explore other undergraduate courses?",
                     (_policy(),), chips=("View UG programmes",)))
    if re.fullmatch(r"notfor[a-z]{2,30}givemefor(?:the)?cse", q.replace(" ", "")):
        return Guide("clarify", Reply("Which CSE programme do you mean?",
                     chips=("B.Tech CSE courses", "M.Tech CSE", "Part-time PhD")))
    if q in {"no", "no thanks", "nope"}:
        prior = next((h["text"] for h in reversed(history) if h.get("role") == "user"), "")
        if (not state.get("offer") and not state.get("gate_pending") and not state.get("update_offer")
                and not (state.get("fee_intake") or {}).get("waiting_for") and not state.get("fee_eval")
                and not (state.get("dialogue") or {}).get("step")
                and (area == "dismissed" or _normalise(prior) in {"hi", "hello", "hey"})):
            return Guide("dismissed", Reply("Of course. I’m here if you need anything else." if area != "dismissed"
                                            else "Take your time."))
        return None
    if (q in {"mca", "bdes", "bsc agriculture", "data science", "agronomy", "mtech cse", "mtech eee",
              "mtech ece", "mtech me", "mtech ce"} or q.startswith("mtech in ")) and (
            source == "button" or (state.get("fee_intake") or {}).get("waiting_for")
            or (state.get("dialogue") or {}).get("step") not in (None, "program_aspect")
            or state.get("fee_eval") or state.get("fee_tree_step")):
        return None
    if re.fullmatch(r"(?:whatarethe)?branchesavail(?:a)?ble|availablebranches", q.replace(" ", "")):
        return Guide("branches", Reply("Would you like to see engineering branches or browse by degree level?",
                     chips=("B.Tech courses", "View UG programmes", "View PG programmes")))
    if re.fullmatch(r"does (?:sr university|sru) offer gaming and ar vr speciali[sz]ation(?: what skills will i learn)?", q):
        return Guide("gaming", Reply("We don’t have a confirmed update on a Gaming and AR/VR specialisation for "
                     "2027–28 yet. For this field, useful skills include 3D modelling, programming and interaction "
                     "design.", (_policy(),), chips=("B.Tech CSE courses",)))
    parts = [p.strip() for p in re.split(r"[?\n]+", message) if p.strip()]
    if len(parts) < 2 or "?" not in message or re.fullmatch(r"what is quantum (?:computing and )?ai is it available as a btech programme", q):
        return _one(q, area, state)
    if len(parts) > 6:
        return None
    replies = []
    for part in parts:
        item = _engineering(_normalise(part), area) or _computing(_normalise(part))
        if not item:
            return None
        replies.append(item)
    refs = {s["document_id"]: s for item in replies for s in item.reply.sources}
    areas = {item.area for item in replies}
    return Guide(areas.pop() if len(areas) == 1 else "engineering",
                 Reply("\n\n".join(item.reply.text for item in replies), tuple(refs.values()),
                       chips=tuple(dict.fromkeys(f"{fees.short_name(item.area)} eligibility" for item in replies))))
