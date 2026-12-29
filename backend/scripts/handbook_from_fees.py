"""Build the fee and scholarship pages of the handbook from the fee file.

The handbook used to carry hand-typed fee facts that had drifted away from the official fee card
(wrong PG fees and slabs, special concessions that do not exist). These pages are now GENERATED
from backend/app/sru_agent/fee_policy_2027_28.json, so the knowledge base, the chat and the calculator
all say the same thing. Run through `python scripts/export_fee_config.py`.
"""
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from app.sru_agent import fees  # noqa: E402

HANDBOOK_DIRS = [BACKEND / "data" / "handbook", BACKEND.parent / "data" / "handbook"]
FEE_PAGE = "08_admissions_fees_scholarships_and_eligibility.md"
FACTS_PAGE = "09_verified_sru_facts.md"
BEGIN, END = "<!-- FEES:BEGIN (generated from fee_policy_2027_28.json, do not edit by hand) -->", "<!-- FEES:END -->"
_EXAMS = (("state_board", "Intermediate / State Board %"), ("cbse", "CBSE / ICSE %"),
          ("jee_percentile", "JEE Main percentile"), ("eapcet_rank", "TG / AP EAPCET rank"),
          ("ib", "IB Diploma score (out of 45)"))


def _rng(kind, slab):
    return fees._range_text(kind, slab)


def _slab_rows(data, set_name):
    slab_set = data["slab_sets"][set_name]
    percents = sorted({s["percent"] for table in slab_set.values() for s in table})
    rows = []
    for pct in percents:
        cells = []
        for kind, _label in _EXAMS:
            hit = [s for s in slab_set.get(kind, []) if s["percent"] == pct]
            cells.append(_rng(kind, hit[0]) if hit else "not applicable")
        rows.append((pct, cells))
    return percents, rows


def _program_table(data, level):
    programs = [(k, p) for k, p in data["programs"].items() if p.get("level", "ug") == level]
    percents = sorted({s["percent"] for t in data["slab_sets"][level].values() for s in t})
    head = ("| Program | Standard fee per year | " + " | ".join(f"With {p}% scholarship" for p in percents)
            + " | Increase every year (same for all students) | Duration |")
    lines = [head, "|---|---:|" + "---:|" * len(percents) + "---:|---|"]
    for _key, p in programs:
        fee = p["tuition_per_year"]
        cells = " | ".join(fees.inr(round(fee * (100 - pct) / 100)) for pct in percents)
        years = f"{p['duration_years']} years" if p.get("duration_years") else "ask Admissions"
        lines.append(f"| **{p['name']}** | **{fees.inr(fee)}** | {cells} | {fees.inr(p['yearly_increase'])} | {years} |")
    return "\n".join(lines)


def _slab_table(data, level):
    _percents, rows = _slab_rows(data, level)
    used = [(i, label) for i, (kind, label) in enumerate(_EXAMS) if data["slab_sets"][level].get(kind)]
    if level == "pg":
        used = [(0, "Qualifying degree %")]
    lines = ["| Scholarship on tuition | " + " | ".join(label for _i, label in used) + " |",
             "|---:|" + "---|" * len(used)]
    for pct, cells in rows:
        lines.append(f"| **{pct}%** | " + " | ".join(cells[i] for i, _l in used) + " |")
    return "\n".join(lines)


def _concessions(data):
    lines = ["| No. | Category | Concession per year |", "|---:|---|---:|"]
    for i, c in enumerate(data["special_concessions"], 1):
        lines.append(f"| {i} | {c['label']} | {fees.inr(c['amount'])} |")
    return "\n".join(lines)


def _semester_table(data) -> str:
    lines = ["| Programme | Min. marks | Tuition / semester | Semester 1 | Semester 2 | Year 1 | Full course |",
             "|---|---:|---:|---:|---:|---:|---:|"]
    for key, p in data["programs"].items():
        r = fees.calculate_fee(key)
        minimum = f"{p['min_percent']:g}%" + ("" if p.get("min_percent_confirmed", True) else " (to be confirmed)")
        lines.append(f"| {p['name']} | {minimum} | {r['per_semester_after_scholarship']} | {r['sem1_total_payable']} | "
                     f"{r['sem2_total_payable']} | {r['first_year_total_payable']} | {r.get('full_course_total') or 'n/a'} |")
    return "\n".join(lines)


def _worked_example() -> str:
    r = fees.calculate_fee("btech_cse", percent=95)
    rows = ["| Component | Semester 1 | Semester 2 |", "|---|---:|---:|"]
    s1 = {i["key"]: i["amount"] for i in r["semester_1"]["items"]}
    s2 = {i["key"]: i["amount"] for i in r["semester_2"]["items"]}
    for i in r["semester_1"]["items"]:
        rows.append(f"| {i['item']} | {i['amount']} | {s2.get(i['key'], '—')} |")
    rows.append(f"| **Total** | **{r['sem1_total_payable']}** | **{r['sem2_total_payable']}** |")
    return ("\n".join(rows) + f"\n\nFirst year: **{r['first_year_total_payable']}**. Optional charges (hostel, bus) "
            "are not included.")


def _hostel_rows(hostel: dict) -> str:
    lines = ["| Room type | Fee per year |", "|---|---:|"]
    for key, label in fees.HOSTEL_LABELS.items():
        if key in hostel:
            lines.append(f"| {label} | {fees.inr(hostel[key])} |")
    return "\n".join(lines)


def _hostel_one_time_rows(data: dict) -> str:
    ch = data["charges"]
    lines = ["| One-time hostel charge | Amount |", "|---|---:|"]
    for key in data.get("hostel", {}).get("one_time", ()):
        c = ch.get(key) or {}
        if "ac" in c and "non_ac" in c:
            lines.append(f"| {c['label']}, Non-AC room | {fees.inr(c['non_ac'])} |")
            lines.append(f"| {c['label']}, AC room | {fees.inr(c['ac'])} |")
        elif c:
            lines.append(f"| {c['label']} | {fees.inr(c['amount'])} |")
    return "\n".join(lines)


def _special_scholarships() -> str:
    return "\n".join(f"- **{s['name']}**: {s['benefit']}, for {s['who']}." for s in fees.special_scholarships())


def render_fee_page() -> str:
    d = fees.load_data()
    year, hostel, ch = d["academic_year"], fees.hostel_per_year(), d["charges"]
    rules = d.get("special_concession_rules", {})
    return f"""# SR University: Admissions, Fees & Scholarships ({year})

> **Source:** {d['source']}.
> **This page is generated** from `backend/app/sru_agent/fee_policy_2027_28.json`. Do not edit it by hand:
> change the fee file and run `python scripts/export_fee_config.py`.
> **Currency:** Indian Rupees (₹). Tuition is per year and is split equally between the two semesters; the other
> charges are placed in the semester the policy names (see section 3).

---

## 1. Undergraduate (UG) programs: tuition fee per year, {year}

The scholarship percentage is applied to the standard fee. The yearly increase is the same amount
for every student, with or without a scholarship.

{_program_table(d, 'ug')}

### Who gets which UG merit scholarship ({year})

Only ONE scholarship applies: the best one among the student's scores. Scholarships are not added together.
The standard fee (no scholarship) is for Intermediate 55 to 59.9% in B.Tech CSE and ECE, and 50 to 59.9% in other programs.

{_slab_table(d, 'ug')}

- An EAPCET rank above 20,000 does not earn a rank-based scholarship. The student's Intermediate, CBSE/ICSE, JEE or IB score may still earn one.

### Special scholarships on the {year} fee card

{_special_scholarships()}

---

## 2. Postgraduate (PG) programs: tuition fee per year, {year}

{_program_table(d, 'pg')}

### Who gets which PG merit scholarship ({year})

PG scholarships depend only on the percentage in the qualifying degree. The standard fee is for 50 to 59.9%.

{_slab_table(d, 'pg')}

---

## 3. Other fees and charges ({year})

| Fee | Amount | When it is paid |
|---|---:|---|
| {ch['enrollment_fee']['label']} | {fees.inr(ch['enrollment_fee']['amount'])} | One time, at registration (Semester 1 of Year 1) |
| {ch['exam_fee']['label']} | {fees.inr(ch['exam_fee']['amount'])} | Every semester |
| {ch['other_fee']['label']} | {fees.inr(ch['other_fee']['amount'])} | Every year, whole in Semester 1 (not split) |
| {ch['specialization_fee']['label']} | {fees.inr(ch['specialization_fee']['amount'])} | Every year from Year 2, for those who take a specialisation; never in Year 1 |
| {ch['bus']['label']} | To be confirmed | Optional; the transport department confirms it at the time of joining; not included in fee estimates |

Merit scholarships reduce tuition only; they never apply to these charges. There is no separate "admission fee".
The {year} fee card lists no application form fee for UG and PG; the Admissions Office confirms it. The Ph.D. has its own fees; contact the PhD office (9618027788).
Hostel charges are in section 5.

### Semester-wise fee, Year 1 (standard fee, day scholar)

Calculation order: base tuition → merit scholarship → yearly increase (from Year 2) → special concessions → tuition
split equally between the semesters → charges placed by the policy → semester payables → first-year and course totals.

{_semester_table(d)}

**Worked example (from the fee card): B.Tech CSE with 95% in Intermediate → 30% scholarship.**

{_worked_example()}

---

## 4. Special category concessions (all courses, per year, {year})

The fee card lists exactly {len(d['special_concessions'])} categories. Each applies per academic year, subject to verification and approval of supporting documents.

{_concessions(d)}

- **How many can be combined:** for all UG and MBA programmes, at most {rules.get('max_concessions', 2)} special category
  concessions; the second applies only if the overall fee stays within the {rules.get('second_concession_band_percent', 40)}% scholarship
  band. For all other PG programmes, only {rules.get('max_concessions_pg', 1)} special category concession is permitted.
- State-level sports is **not** on the list. Only national-level and international-level sports achievers are.
- There is no general concession for "all girl students": the two girl-student categories are "Only girl child from
  Telangana (no male siblings)" and "Girl students from states other than Telangana".
- Siblings of students currently enrolled at SR University are in the alumni category.

### Administrative terms printed on the fee card
{chr(10).join('- ' + t for t in d['terms'])}

---

## 5. Hostel accommodation (optional, per year)

From the {year} fee card ("Hostel fee particulars for boys and girls"). The same fees apply to boys and girls, and
hostel is added to a fee only when the student chooses it.

{_hostel_rows(hostel)}

{_hostel_one_time_rows(d)}

- {fees.hostel_increase_note().split(';')[0]}.
- The approved student-life handbook says meals are included in the hostel fee: 4 meals a day (breakfast, lunch,
  evening snacks, dinner) in the 4,000-seat dining hall, vegetarian and non-vegetarian.
- **Facilities**: 24/7 Wi-Fi, study areas, ambulance on campus, power backup.

---

## 6. Rankings and accreditations

{chr(10).join(f"- **{r['body']}**: {r['claim']}." for r in d['rankings'])}

---

## 7. Official admissions contacts

- **Admissions Helpline**: 833 100 3030 (+91 833 100 3030). Not for the Ph.D.: PhD office 9618027788, PDF (post-doctoral) office 8008826673
- **Campus Visit Number**: 833 100 4040 (+91 833 100 4040)
- **Email**: `admissions@sru.edu.in` / `info@sru.edu.in`
- **Application Portal**: [https://admission.sru.edu.in/](https://admission.sru.edu.in/)
- **Official Website**: [https://www.sru.edu.in](https://www.sru.edu.in)
- **Campus Address**: SR University, Ananthasagar, Hasanparthy, Warangal, Telangana 506371.

---

## 8. Not on the fee card (ask the Admissions Office)

The application form fee, the list of documents required at admission, the fee refund policy,
payment dates and instalment rules, and scholarship continuation rules are not printed on the {year} fee card.
The agent must say these are confirmed by the Admissions Office rather than state them.
"""


def render_facts_sections() -> str:
    """Sections 3 and 4 of the verified-facts page."""
    d = fees.load_data()
    year = d["academic_year"]
    ug = [(k, p) for k, p in d["programs"].items() if p.get("level", "ug") == "ug"]
    pg = [(k, p) for k, p in d["programs"].items() if p.get("level") == "pg"]
    line = lambda p: (f"  - **{p['name']}**: **{fees.inr(p['tuition_per_year'])} per year** "
                      f"({fees.inr(p['tuition_per_year'] / 2)} per semester); increases by "
                      f"{fees.inr(p['yearly_increase'])} every year for every student.")
    ch = d["charges"]
    groups = {}
    for c in d["special_concessions"]:
        groups.setdefault(c["amount"], []).append(c["label"])
    conc = "\n".join(f"    - **{fees.inr(a)} per year**: " + "; ".join(labels) + "."
                     for a, labels in sorted(groups.items(), reverse=True))
    slabs = lambda level: "\n".join(
        f"    - **{pct}% scholarship**: " + " | ".join(
            f"{label}: {cells[i]}" for i, (kind, label) in enumerate(_EXAMS)
            if d["slab_sets"][level].get(kind)) for pct, cells in _slab_rows(d, level)[1])
    return f"""{BEGIN}
## 3. Tuition Fee Structure ({year})

- **[FACT-ID: FEE-001] [STATUS: VERIFIED] [SOURCE: official {year} fee card of 12 Dec 2026, via fee_policy_2027_28.json]**
  - **Scoping rule**: when asked about a fee, state only the fee for the program or item asked about.
  - **Undergraduate programs (tuition per year)**:
{chr(10).join(line(p) for _k, p in ug)}
  - **Postgraduate programs (tuition per year)**:
{chr(10).join(line(p) for _k, p in pg)}
  - **Other fees**: enrolment fee {fees.inr(ch['enrollment_fee']['amount'])} (one-time, at registration); examination fee {fees.inr(ch['exam_fee']['amount'])} every semester; other academic / university charges {fees.inr(ch['other_fee']['amount'])} per year (Semester 1); transportation fee (university bus) confirmed at the time of joining; not included in fee estimates; specialisation fee {fees.inr(ch['specialization_fee']['amount'])} per year from Year 2 for those who take a specialisation. The fee card lists no application form fee for UG and PG. The Ph.D. has its own fees (PhD office: 9618027788).
  - **Hostel (optional, per year, boys and girls)**: {'; '.join(f"{fees.HOSTEL_LABELS[k]} {fees.inr(v)}" for k, v in fees.hostel_per_year().items())}. One-time: hostel registration fee {fees.inr(ch['hostel_registration_fee']['amount'])}, electricity deposit {fees.inr(ch['electricity_deposit']['non_ac'])} (Non-AC) / {fees.inr(ch['electricity_deposit']['ac'])} (AC), refundable caution deposit {fees.inr(ch['caution_deposit']['amount'])}. The hostel fee can increase by up to {fees.inr(d['hostel']['yearly_increase_up_to'])} every year.
  - Only tuition is split equally between the two semesters; merit scholarships reduce tuition only. Example: B.Tech CSE standard fee is Semester 1 {fees.calculate_fee('btech_cse')['sem1_total_payable']}, Semester 2 {fees.calculate_fee('btech_cse')['sem2_total_payable']}, Year 1 {fees.calculate_fee('btech_cse')['first_year_total_payable']}.
  - There is no separate admission fee on the {year} fee card.

---

## 4. Merit Scholarships & Special Category Concessions ({year})

- **[FACT-ID: FEE-002] [STATUS: VERIFIED] [SOURCE: official {year} fee card of 12 Dec 2026, via fee_policy_2027_28.json]**
  - Only the best single scholarship applies; scholarships are never added together. The scholarship is applied to the standard fee and is subject to marksheet verification.
  - **Undergraduate merit scholarship slabs**:
{slabs('ug')}
  - An EAPCET rank above 20,000 earns no rank-based scholarship (the student's board %, JEE or IB score may still earn one).
  - **Postgraduate merit scholarship slabs (percentage in the qualifying degree)**:
{chr(10).join(f"    - **{pct}% scholarship**: {cells[0]}" for pct, cells in _slab_rows(d, 'pg')[1])}
  - **{len(d['special_concessions'])} special category concessions (per year, all courses, subject to document verification)**:
{conc}
  - UG and MBA: at most two concessions together, the second only if the overall fee stays within the 40% scholarship band. Other PG programmes: only one.
  - **Special scholarships**: {' '.join(f"{x['name']}: {x['benefit']}, for {x['who']}." for x in fees.special_scholarships())}
  - State-level sports is NOT on the list. There is no concession for "all girl students", North-East domicile, teachers' children, COVID-affected students or partner organisations: those are not on the fee card.
{END}"""


def write_all() -> list:
    """Write both handbook copies. Returns the paths written."""
    written = []
    for directory in HANDBOOK_DIRS:
        if not directory.is_dir():
            continue
        (directory / FEE_PAGE).write_text(render_fee_page(), encoding="utf-8")
        written.append(directory / FEE_PAGE)
        facts = directory / FACTS_PAGE
        if facts.exists():
            text = facts.read_text(encoding="utf-8")
            facts.write_text(replace_facts_sections(text), encoding="utf-8")
            written.append(facts)
    return written


def replace_facts_sections(text: str) -> str:
    block = render_facts_sections()
    if "<!-- FEES:BEGIN" in text:
        return re.sub(r"<!-- FEES:BEGIN[^>]*-->.*?" + re.escape(END), lambda _m: block, text, flags=re.S)
    # first run: replace the old hand-typed sections 3 and 4
    start = text.index("## 3. Tuition Fee Structure")
    end = text.index("## 5. Campus Placements")
    return text[:start] + block + "\n\n---\n\n" + text[end:]
