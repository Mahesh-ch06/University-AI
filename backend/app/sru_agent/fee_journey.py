"""The fee evaluation agent (v4.11.0): from eligibility to a personalised final fee.

    eligibility result -> qualification confirmed -> special concessions offered -> special consideration
    (pending verification) -> academic scholarship (existing rules) -> hostel / transport -> final fee card

This is a planner, not a fixed script. The conversation state (conv_state["fee_eval"]) stores only the
student's SELECTIONS: programme, chosen concession and whether its proof is ready, whether they want the
scholarship checked, hostel and transport. Every amount is computed when it is shown, from the official fee
data (fees.calculate_fee) and the marks in the profile, so a change of marks, programme or hostel is reflected
at once and nothing stale or double-counted is carried.

Rules that never bend:
  * a special concession is never approved here: it is "pending verification" until the Admissions Office
    checks the proof, and it is kept out of the confirmed payable amount;
  * an academic scholarship comes only from the fee-card rules for the marks the student gave; marks that are
    a projection (exam not finished) make it an estimate, also kept out of the confirmed amount;
  * one concession at a time (choosing another replaces it), and the scholarship is deducted once;
  * the final card is shown only when the steps are done, or when the student asks for it (then the open
    steps are listed as such).

decide() is pure: it returns what to do; agent.py does the I/O (state, profile, scholarship steps, cards).
"""
from __future__ import annotations

import hashlib
import json
import re

from . import config, fee_intake, fee_plan, fees
from .counsellor_format import semester_tuition_line

KEY = "fee_eval"

PROGRAM_CHIPS = ["B.Tech CSE", "B.Tech ECE", "B.Tech AI & Robotics", "BBA"]
NONE_APPLY = "None of these apply"
SHOW_FEE = "Show my final fee"
RESUME = "↩️ Continue my fee estimate"
HOSTEL_CHOICES = [  # (chip, key); amounts are added to the chip label from the fee data
    ("AC 4-sharing", "ac_4"), ("AC 3-sharing", "ac_3"), ("AC 2-sharing", "ac_2"),
    ("Non-AC 4-sharing", "non_ac_4"), ("Non-AC 3-sharing", "non_ac_3"),
]
NO_HOSTEL = "No hostel, I'm a day scholar"

_YES = re.compile(r"^\s*(?:yes|yeah|yep|yup|sure|ok(?:ay)?|please|go\s+ahead|of\s+course|haa?n?|avunu|y|ha|haan|ji|"
                  r"kavali)\b",
                  re.IGNORECASE)
_NO = re.compile(r"^\s*(?:no|nope|nah|none|not\s+(?:now|yet|interested|needed|required)|skip|later|n|ledu|vaddu|nahi|"
                 r"nahin)\b",
                 re.IGNORECASE)
_PROOF_READY = re.compile(
    r"^\s*i(?:\s+have|[’']ve(?: got)?)\s+(?:it|them|both(?: documents| certificates)?|"
    r"(?:the |my )?(?:proof|documents?|certificates?))(?: ready)?[.! ]*$", re.I)

# The "Special Consideration" tile (and the student asking for it). "What special category concessions are
# there?" is an information question, answered with the concessions table, not an evaluation.
_SPECIAL = re.compile(r"\bspecial\s+considerations?\b", re.IGNORECASE)
_FINAL = re.compile(
    r"\b(?:final\s+fee|fee\s+summary|fee\s+card|final\s+(?:amount|payable|card)|show\s+my\s+(?:final\s+)?fee|"
    r"how\s+much\s+(?:will|would|do|should|must)\s+i\s+(?:have\s+to\s+)?pay|what\s+(?:will|would)\s+i\s+pay|"
    r"total\s+(?:i\s+)?pay(?:able)?|my\s+total\s+fee|fee\s+chart|fee\s+plan|"
    r"(?:full|complete|whole|entire|total)\s+fee\s+(?:chart|plan|breakdown|details)|"
    r"prepare\s+(?:my|the|a)\s+(?:full\s+|complete\s+|whole\s+)?fee|give\s+(?:me\s+)?(?:the\s+)?final)\b",
    re.IGNORECASE)
_PAY_Q = re.compile(r"how\s+much\b.{0,30}\b(?:will|would|do|should|must|have\s+to)\s+(?:i\s+)?(?:have\s+to\s+)?pay|"
                    r"what\s+(?:will|would)\s+i\s+pay", re.IGNORECASE)
_EXPLICIT_FINAL = re.compile(r"\b(?:final|summary|chart|plan|breakdown|total)\b", re.IGNORECASE)
_WRAP_UP = re.compile(r"^\s*(?:ok(?:ay)?\s+)?(?:thanks?|thank\s+you|thx|ty|bye|goodbye|that'?s\s+all|done|"
                      r"ok(?:ay)?|cool|got\s+it|fine)\b[\s!.]*$", re.IGNORECASE)
_CHANGE_CONCESSION = re.compile(r"\b(?:change|different|another|other|switch)\b.{0,20}\b(?:concession|consideration|category)\b",
                                re.IGNORECASE)
_REMOVE_CONCESSION = re.compile(r"\b(?:remove|drop|cancel|without|no)\b.{0,12}\b(?:concession|consideration)\b",
                                re.IGNORECASE)
_REMOVE_HOSTEL = re.compile(r"\b(?:remove|drop|without|no)\s+(?:the\s+)?hostel\b|\bday\s*scholar\b", re.IGNORECASE)
_CHANGE_HOSTEL = re.compile(r"\b(?:change|add|include|switch)\b.{0,12}\bhostel\b", re.IGNORECASE)
# "Find me the lowest fee" (v4.12.0): the agent takes the goal, shows its plan and runs every check itself.
_LOWEST = re.compile(
    r"\b(?:lowest|cheapest|minimum|least|lower|reduce|less)\b.{0,30}\b(?:fee|fees|cost|tuition|pay|amount)\b"
    r"|\b(?:maximum|max|best|highest|biggest)\s+(?:possible\s+)?(?:scholarship|discount|concession|saving)s?\b"
    r"|\bhow\s+(?:can|do|to)\s+(?:i\s+)?(?:pay\s+less|save\s+(?:on|money)|reduce\s+(?:my\s+)?fee)",
    re.IGNORECASE)
ENTRANCE_CHIPS = ["Add my EAPCET rank", "Add my JEE Main percentile", "No entrance exam"]
# "Continue my fee estimate", "okay, back to my estimate", "let's finish the scholarship check".
_CONTINUE = re.compile(
    r"\b(?:continue|resume|finish|complete|(?:back|return)\s+to)\s+(?:with\s+)?(?:my|the|that|our)\s+"
    r"(?:(?:b\.?\s?tech|cse|ece|eee|mba|bba|own)\s+)*(?:(?:fees?|scholarships?|tuition)(?:\s+(?:estimate|check|calculation|quote|details))?|"
    r"estimate|quote|calculation|assessment|scholarship\s+check)\b|"
    # "Resume fee estimate", "continue assessment". Not "complete fee details", which asks for the whole fee.
    r"\b(?:continue|resume|(?:back|return)\s+to)\s+(?:with\s+)?(?:(?:fees?|scholarship|tuition)\s+)?"
    r"(?:estimate|quote|calculation|assessment|check)\b", re.IGNORECASE)


def _pick(options: list[str], seed: str) -> str:
    return options[int(hashlib.md5(seed.encode()).hexdigest(), 16) % len(options)]


def _clip(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()[:160]


# ------------------------------------------------------------------------------------------ state
def new_state(program: str | None = None, origin: str = "fee", scholarship: str | None = None,
              hostel: str | None = None, transport: bool | None = None) -> dict:
    return {"active": True, "origin": origin, "program": program, "concession": None, "concession_decided": False,
            "proof": None, "scholarship": scholarship, "hostel": hostel, "transport": transport,
            "awaiting": None, "asked_text": None, "final_shown": False, "goal": None, "entrance": None}


def program_label(key: str | None, text: str | None = None, specialization: str | None = None) -> str | None:
    """The programme as the student chose it: "B.Tech CSE (Artificial Intelligence & Machine Learning)" when they
    named a specialisation, otherwise the programme alone, never the fee card's whole group of specialisations."""
    if not key:
        return None
    return fees.clean_program_name(key, specialization=specialization, user_text=text)


def _set_program(st: dict, key: str, text: str | None = None) -> None:
    """Record the programme and the name to show; a new choice replaces the old name."""
    if st.get("program") != key or fees.named_specialisation(key, text) or not st.get("program_label"):
        st["program_label"] = program_label(key, text)
    st["program"] = key


def has_marks(profile: dict, program: str | None = None) -> bool:
    p = profile or {}
    if fees.is_pg_program(program or p.get("program_interest")):
        return fees.pg_degree_percent(p) is not None
    return any(p.get(k) not in (None, "") for k in ("percent", "eapcet_rank", "jee_percentile", "ib_score"))


def _hostel_chips() -> list[str]:
    per_year = fees.hostel_per_year()
    return [f"{label} ({fees.inr(per_year[key])})" for label, key in HOSTEL_CHOICES if key in per_year]


def transport_choice(message: str) -> bool | None:
    text = message.casefold().replace("’", "'").strip(" .!")
    if "?" in text or re.search(r"\b(?:timings?|routes?|where|how|what)\b", text):
        return None
    if _NO.match(text) or re.search(
            r"\b(?:i(?:'ll| will)? (?:manage|arrange (?:my )?own)|(?:don'?t|do not) (?:need|want|require|use)"
            r" (?:a |the |university )?(?:bus|transport)|own transport|my own (?:bike|car)|bus vaddu)\b"
            r"|(?:बस नहीं|బస్సు వద్దు|பேருந்து வேண்டாம்)", text):
        return False
    if _YES.match(text) or re.search(
            r"\b(?:need|want|require|take|use)(?: the| a| university| campus)* (?:bus|transport(?:ation)?)\b"
            r"|^(?:university bus|bus|transportation|bus kavali)$|बस चाहिए|బస్సు కావాలి|பேருந்து வேண்டும்", text):
        return True
    return None


def _read_hostel(message: str) -> str | None:
    low = (message or "").lower()
    if re.search(r"\b(?:already have|have my own|arranged my own) (?:a |my )?(?:room|accommodation|place)"
                 r"|\b(?:don['’]?t|do not) (?:want|need|require) (?:a |the )?(?:hostel|accommodation)"
                 r"|hostel vaddu|హాస్టల్ వద్దు|हॉस्टल नहीं|விடுதி வேண்டாம்", low):
        return "none"
    if _REMOVE_HOSTEL.search(low) or re.search(r"\b(?:no\s+hostel|not\s+interested|day\s*scholar|stay\s+at\s+home|"
                                               r"local)\b", low):
        return "none"
    kind = "non_ac" if re.search(r"\bnon[\s-]?ac\b", low) else ("ac" if re.search(r"\bac\b|a/c", low) else None)
    if not kind:
        return None
    room = f"{kind}_{fees.room_sharing(low)}"
    return room if room in fees.hostel_per_year() else None     # e.g. no Non-AC 2-sharing on the fee card


def _cheapest_room() -> tuple[str, int]:
    per_year = fees.hostel_per_year()
    key = min(per_year, key=lambda k: (per_year[k], k))
    return fees.HOSTEL_LABELS.get(key, key), int(per_year[key])


def _read_entrance(message: str, awaiting: str | None) -> dict:
    """{'eapcet_rank': 18500} / {'jee_percentile': 96.5} from what the student typed (or {})."""
    low = (message or "").lower().replace(",", "")
    out = {}
    from .fee_intake import read_jee_rank
    jee_rank = read_jee_rank(message)
    if jee_rank:              # "JEE Main rank 850": a JEE rank, never an EAPCET rank or a percentile (13 Dec 2026)
        out["jee_rank"] = jee_rank[0]
        a, b = jee_rank[1]
        low = low[:a] + " " + low[b:]
    m = re.search(r"\b(?:eapcet|eamcet|emcet|ts\s*eapcet|ap\s*eapcet)\b\D{0,20}(\d{1,6})\b", low) \
        or re.search(r"\brank\D{0,10}(\d{1,6})\b|\b(\d{1,6})\s*(?:th\s+)?rank\b", low)
    if m:
        out["eapcet_rank"] = int(next(g for g in m.groups() if g))
    m = re.search(r"\bjee\b\D{0,20}(\d{1,2}(?:\.\d+)?)\b|(\d{1,2}(?:\.\d+)?)\s*(?:percentile|%ile)", low)
    if m and "eapcet_rank" not in out:
        out["jee_percentile"] = float(next(g for g in m.groups() if g))
    if not out and awaiting in ("eapcet_value", "jee_value"):
        m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*", low)
        if m:
            value = float(m.group(1))
            if awaiting == "eapcet_value" and value >= 1 and value == int(value):
                out["eapcet_rank"] = int(value)
            elif awaiting == "jee_value" and 0 < value <= 100:
                out["jee_percentile"] = value
    if out.get("jee_percentile") is not None and not (0 < out["jee_percentile"] <= 100):
        out.pop("jee_percentile")
    if out.get("eapcet_rank") is not None and not (1 <= out["eapcet_rank"] <= 400000):
        out.pop("eapcet_rank")
    return out


def plan_card(state: dict, profile: dict) -> dict:
    """The agent's visible plan for the lowest-fee goal: each step done / now / to do, with what it found."""
    program = state.get("program")
    key = fees.find_program(program) if program else None
    fee = None
    if key and has_marks(profile, program=key):
        merit = _merit(profile, program=key)
        fee = fees.calculate_fee(key, **{k: v for k, v in merit.items() if k != "board"},
                                 board=merit.get("board") or "state_board")
    aw = state.get("awaiting")
    steps = []

    def add(title, done, detail=None, now=False):
        steps.append({"title": title, "status": "done" if done else "now" if now else "todo", "detail": detail})

    add("Programme", bool(key), fees.short_name(key) if key else None, now=aw == "program")
    marks_done = has_marks(profile, program=key)
    add("Your marks and eligibility", marks_done,
        (fee or {}).get("scholarship_basis_text") if marks_done else None, now=aw == "scholarship_steps")
    routes_done = marks_done and (state.get("entrance") is not None or not (key and fee_intake._uses_entrance(key))
                                  or bool((profile or {}).get("eapcet_rank") or (profile or {}).get("jee_percentile")))
    best = None
    if fee and fee.get("status") == "ok":
        best = f"{fee.get('scholarship_percent', 0)}% from {fee.get('scholarship_basis_text') or 'your marks'}"
    add("Compare scholarship routes (board, EAPCET, JEE)", routes_done, best if routes_done else None,
        now=aw in ("entrance", "eapcet_value", "jee_value"))
    conc = state.get("concession")
    add("Special concessions", bool(state.get("concession_decided")),
        (f"{conc['label']} (pending proof)" if conc else "none apply") if state.get("concession_decided") else None,
        now=aw in ("concession", "proof"))
    hostel = state.get("hostel")
    add("Hostel or day scholar", hostel is not None and (hostel != "none" or state.get("transport") is not None),
        (fees.HOSTEL_LABELS.get(hostel, "") if hostel not in (None, "none") else
         "day scholar" if hostel == "none" else None),
        now=aw in ("hostel", "transport"))
    add("Your lowest fee", bool(state.get("final_shown")))
    if state.get("final_shown"):   # the student asked for the result early: open steps were skipped, not pending
        for step in steps:
            if step["status"] != "done":
                step.update(status="skipped", detail=step.get("detail") or "skipped: you can add it any time")
    return {"type": "agent_plan", "data": {"title": "Finding your lowest fee", "steps": steps}}


def _lowest_explanation(state: dict, profile: dict, data: dict) -> tuple[str, list[str]]:
    """What made the fee lowest, and the one change that would lower it further (if any)."""
    key = data["program_key"]
    merit = _merit(profile)
    fee = fees.calculate_fee(key, **{k: v for k, v in merit.items() if k != "board"},
                             board=merit.get("board") or "state_board")
    lines, chips = [], []
    considered = fee.get("scores_considered") or []
    if len(considered) > 1:
        routes = ", ".join(f"{c['score']} → {c['scholarship_percent']}%" for c in considered)
        lines.append(f"• **Scholarship:** I compared {routes}, and used the best: "
                     f"**{fee.get('scholarship_percent', 0)}%**.")
    elif fee.get("scholarship_percent"):
        lines.append(f"• **Scholarship:** {fee['scholarship_percent']}% from {fee.get('scholarship_basis_text')}.")
    picked = _selected_concessions(state)
    if len(picked) == 1:
        c = picked[0]
        lines.append(f"• **Concession:** {c['label']} (− {fees.inr(c['amount'])}/year) once your proof is verified.")
    elif picked:
        lines.append("• **Concessions:** " + " and ".join(c["label"] for c in picked)
                     + " (within the fee card's limits) once your proofs are verified.")
    hostel = state.get("hostel")
    if hostel not in (None, "none"):
        per_year = fees.hostel_per_year()
        cheapest_label, cheapest = _cheapest_room()
        if per_year.get(hostel, cheapest) > cheapest:
            lines.append(f"• 💡 A {cheapest_label} room would save **{fees.inr(per_year[hostel] - cheapest)}** a year.")
            chips.append(f"Switch to {cheapest_label.replace(', ', ' ')}")
    nxt = fee.get("next_scholarship_slab")
    if nxt and (profile or {}).get("is_projected"):
        lines.append(f"• 🎯 {nxt['requires']} in your final exam would give {nxt['scholarship_percent']}% "
                     f"({nxt['extra_saving_first_year']} less in the first year).")
    return "\n".join(lines), chips


# ------------------------------------------------------------------------------------------ amounts
_SWITCH = re.compile(r"\b(?:actually|instead|change(?:d)?\s+(?:it\s+)?(?:to|my\s+mind)|switch(?:ed)?\s+(?:it\s+)?to|"
                     r"i\s+(?:want|prefer|would\s+like)|no\s+wait|rather|make\s+it|not\s+\w+(?:\s+\w+)?,?\s+(?:but|i\s+want))\b",
                     re.IGNORECASE)


def _switched_program(message: str, current: str | None) -> str | None:
    """The programme the student switches to in this message, or None."""
    if not _SWITCH.search(message or "") or fee_intake.parse_details(message).get("qualifying_degree"):
        return None
    key = fee_intake.parse_details(message).get("program") or fees.find_program(message or "")
    key = fees.find_program(str(key)) if key else None
    if not key or key == fees.find_program(str(current or "")):
        return None
    return key


def marks_update_text(state: dict, profile: dict, seed: str = "") -> str:
    """One line: what the student's (new) marks mean for the scholarship on the programme being evaluated."""
    key = fees.find_program(str(state.get("program") or ""))
    if not key or state.get("scholarship") == "no" or not has_marks(profile, program=key):
        return ""
    merit = _merit(profile, program=key)
    fee = fees.calculate_fee(key, **{k: v for k, v in merit.items() if k != "board"},
                             board=merit.get("board") or "state_board")
    if fee.get("status") != "ok":
        return ""
    short = fees.short_name(key)
    pct = int(fee.get("scholarship_percent") or 0)
    projected = bool(profile.get("is_projected"))
    if pct <= 0:
        lead = f"The standard tuition applies for **{short}**."
    elif projected:
        lead = f"Your estimated scholarship for **{short}** is **{pct}%**, pending your final marksheet."
    else:
        lead = _pick([f"Your marks qualify for a **{pct}%** scholarship on **{short}**.",
                      f"For **{short}**, your merit scholarship is **{pct}%**."], seed + short)
    # A finished estimate already includes the recalculated tuition card.
    if state.get("final_shown"):
        return lead
    return lead + "\n\n" + semester_tuition_line(fee, projected=projected)


def _selected_concessions(state: dict | None) -> list[dict]:
    """Return selected special concessions (supports single `concession` or list `concessions`)."""
    if not state:
        return []
    concs = state.get("concessions")
    if isinstance(concs, list) and concs:
        return [c for c in concs if isinstance(c, dict)]
    single = state.get("concession")
    return [single] if isinstance(single, dict) else []


def _merit(profile: dict, program: str | None = None) -> dict:
    return fee_plan._merit_args(profile or {}, program=program)


def evaluate(state: dict, profile: dict) -> dict | None:
    """Everything the final card shows, computed now from the official fee data. None: unknown programme."""
    program = state.get("program")
    if not program or not fees.find_program(program):
        return None
    hostel = state.get("hostel") if state.get("hostel") not in (None, "none") else "none"
    transport = bool(state.get("transport"))
    merit = _merit(profile, program=program) if state.get("scholarship") != "no" else {}
    spec = fees.named_specialisation(program, state.get("program_label"))
    with_merit = fees.calculate_fee(program, hostel=hostel, transport=transport, specialization=spec,
                                    **{k: v for k, v in merit.items() if k != "board"},
                                    board=merit.get("board") or "state_board")
    base = fees.calculate_fee(program, hostel=hostel, transport=transport, specialization=spec)
    if with_merit.get("status") != "ok" or base.get("status") != "ok":
        return None
    num = fee_plan._num
    tuition = num(base["tuition_first_year"])
    pct = int(with_merit.get("scholarship_percent") or 0)
    merit_amount = num(with_merit.get("saving_first_year")) if pct else 0
    projected = bool((profile or {}).get("is_projected"))

    # Academic scholarship: from the fee-card rules for the marks given.
    if state.get("scholarship") == "no":
        sch = {"status": "not_requested", "label": "Not checked (you chose to skip it)", "amount": None}
    elif not has_marks(profile, program=program):
        sch = {"status": "not_evaluated", "label": "Not evaluated yet (marks not given)", "amount": None}
    elif pct <= 0:
        sch = {"status": "not_eligible", "label": "No merit slab for the marks given", "amount": None}
    elif projected:
        sch = {"status": "estimated", "label": f"{pct}% — estimate from your current marks; confirmed with the "
                                              f"final marksheet", "amount": fees.inr(merit_amount)}
    else:
        sch = {"status": "applied", "label": f"{pct}% merit scholarship (fee-card rules; checked against your "
                                            f"marksheet at admission)", "amount": fees.inr(merit_amount)}

    # Special consideration: never approved here.
    concs = _selected_concessions(state)
    conc = concs[-1] if concs else None
    conc_keys = [c.get("key") or c["label"] for c in concs]

    # Totals come straight from the engine: the confirmed fee (merit only once it is applied) and the fee if
    # every pending item (an estimated merit slab, special concessions) is approved.
    confirmed_fee = with_merit if sch["status"] == "applied" else base
    pending_fee = confirmed_fee
    if sch["status"] == "estimated" or concs:
        args = {k: v for k, v in merit.items() if k != "board"} if sch["status"] in ("applied", "estimated") else {}
        pending_fee = fees.calculate_fee(program, hostel=hostel, transport=transport, specialization=spec, board=merit.get("board") or
                                         "state_board", concessions=conc_keys, **args)

    eff_conc_amt = (
        num(pending_fee["concession_first_year"])
        if pending_fee.get("concession_first_year")
        else sum(int(c["amount"]) for c in concs)
    )
    if concs:
        proof = state.get("proof")
        # Approval is pending. Only categories counted by the engine belong next to the discounted amount.
        applied_names = [c["category"] for c in pending_fee.get("concessions_applied", [])]
        cat_label = " + ".join(applied_names or [c["label"] for c in concs])
        cons = {"status": "pending", "category": cat_label, "amount": fees.inr(eff_conc_amt),
                "label": ("Pending verification — proof ready to submit" if proof == "ready" else
                          "Pending verification — proof to be submitted")}
    elif state.get("concession_decided"):
        cons = {"status": "none", "category": None, "amount": None, "label": "None selected"}
    else:
        cons = {"status": "not_explored", "category": None, "amount": None, "label": "Not explored yet"}

    applied = merit_amount if sch["status"] == "applied" else 0
    confirmed = num(confirmed_fee["first_year_total_payable"])
    estimated = num(pending_fee["first_year_total_payable"])

    rows = [{"item": "Tuition fee (first year)", "amount": fees.inr(tuition), "kind": "fee"}]
    if sch["amount"]:
        rows.append({"item": f"Academic scholarship ({pct}%)", "amount": "− " + sch["amount"],
                     "kind": "discount" if sch["status"] == "applied" else "pending", "status": sch["status"]})
    if concs:
        rows.append({"item": f"Special consideration: {cons['category']}", "amount": "− " + cons["amount"],
                     "kind": "pending", "status": "pending"})
    notes = {"enrollment_fee": "one time", "other_fee": "per year",
             "hostel_registration_fee": "one time", "electricity_deposit": "one time",
             "caution_deposit": "one time, refundable"}
    for semester in (1, 2):
        for item in base[f"semester_{semester}"]["items"]:
            if item["kind"] != "tuition":
                note = f"Semester {semester}" if item["key"] == "exam_fee" else notes.get(item["key"])
                rows.append({"item": item["item"], "amount": item["amount"], "kind": "fee", "note": note})

    pending = []
    if sch["status"] == "estimated":
        pending.append(f"Academic scholarship {pct}%: confirmed with your final marksheet")
    if conc:
        pending.append(f"{cons['category']} ({cons['amount']}/year): verified by the Admissions Office after you "
                       "submit proof")
    if cons["status"] == "not_explored":
        pending.append("Special concessions: not explored yet")
    if sch["status"] == "not_evaluated":
        pending.append("Academic scholarship: share your marks to check it")
    if state.get("hostel") is None:
        pending.append("Hostel: not chosen yet")

    if sch["status"] in ("applied", "estimated"):
        category = f"Merit — {with_merit.get('scholarship_basis_text') or 'your marks'}, {pct}% slab"
    elif has_marks(profile, program=program) and state.get("scholarship") != "no":
        category = f"Standard fee — {with_merit.get('scholarship_basis_text') or 'your marks'}"
    else:
        category = "Standard fee"
    data = {
        "academic_year": base.get("academic_year") or config.ADMISSION_YEAR,
        "program_key": base.get("program_key"),
        "program": fees.short_name(base["program_key"]),
        "course": state.get("program_label") or program_label(base["program_key"]),
        "category": category,
        "rows": rows,
        "original_tuition": fees.inr(tuition),
        "tuition_after_merit": confirmed_fee["tuition_first_year_after_scholarship"],
        "transport_notice": fees.transport_fee_notice() if transport and state.get("guided_summary") else None,
        "concessions_counted": len(pending_fee.get("concessions_applied", [])),
        "scholarship": sch,
        "merit_percent": pct,
        "special_consideration": cons,
        "total_approved_concessions": fees.inr(applied),
        "payable_confirmed": fees.inr(confirmed),
        "payable_after_approval": fees.inr(estimated) if estimated != confirmed else None,
        "semesters": [{"semester": 1, **confirmed_fee["semester_1"]}, {"semester": 2, **confirmed_fee["semester_2"]}],
        "semesters_after_approval": ([{"semester": 1, **pending_fee["semester_1"]},
                                      {"semester": 2, **pending_fee["semester_2"]}]
                                     if estimated != confirmed else None),
        "course_total": confirmed_fee.get("full_course_total"),
        "duration_years": confirmed_fee.get("duration_years"),
        "flags": list(dict.fromkeys((with_merit.get("flags") or []) + (pending_fee.get("flags") or []))),
        "pending": pending,
        "combine_note": (fee_plan.COMBINE_NOTE.format(phone=config.ADMISSIONS_PHONE)
                         if conc and sch["status"] in ("applied", "estimated") else None),
        "source": base.get("source"),
    }
    data["semester_tuition"] = {
        "standard": _tuition_of(base["semester_1"]),
        "with_scholarship": _tuition_of(with_merit["semester_1"]) if pct else None,
        "confirmed": [_tuition_of(confirmed_fee["semester_1"]), _tuition_of(confirmed_fee["semester_2"])],
    }
    hostel_item = next((i for i in base["semester_1"]["items"] if i.get("key") == "hostel"), None)
    data["hostel_label"] = (re.sub(r"^Hostel\s*\((.*)\)$", r"\1", hostel_item["item"]) if hostel_item else None)
    data["share_text"] = share_text(data)
    data["snapshot_id"] = snapshot_id(data)
    return data


def _tuition_of(semester: dict) -> str | None:
    return next((i["amount"] for i in semester.get("items") or [] if i.get("kind") == "tuition"), None)


def snapshot_id(data: dict) -> str:
    """The same calculator result gives the same id: the fee stages (docs/99) are three views of ONE snapshot, so
    the chat marks an earlier fee card outdated only when the numbers changed, not when another stage is shown."""
    body = {k: v for k, v in data.items() if k not in ("share_text", "snapshot_id", "stage")}
    return hashlib.sha1(json.dumps(body, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:12]


def share_text(d: dict) -> str:
    lines = [f"SR University {d['academic_year']} fee summary: {d['course']}", f"Category: {d['category']}"]
    for r in d["rows"]:
        tag = " (pending)" if r.get("kind") == "pending" else ""
        lines.append(f"- {r['item']}: {r['amount']}{tag}")
    for sem in d.get("semesters") or []:
        lines.append(f"Semester {sem['semester']}: {sem['total']}")
    lines.append(f"First-year total (Semester 1 + Semester 2): {d['payable_confirmed']}")
    if d.get("payable_after_approval"):
        lines.append(f"After pending approvals (estimate): {d['payable_after_approval']}")
    lines.append(f"Confirm with the Admissions Office: {config.ADMISSIONS_PHONE}.")
    return "\n".join(lines)


# ------------------------------------------------------------------------------------------ the planner
def _ask(state: dict, awaiting: str, text: str, chips: list[str], cards: list | None = None) -> dict:
    state["awaiting"] = awaiting
    state["asked_text"] = _clip(text.split("\n")[-1])
    return {"kind": "reply", "text": text, "chips": chips, "cards": cards or [], "state": state}


def _concession_card(program: str | None, profile: dict | None = None, state: dict | None = None) -> dict:
    pct_now, sch_amt = 0, 0
    if program and profile and has_marks(profile, program=program) and (state or {}).get("scholarship") != "no":
        merit_now = _merit(profile, program=program)
        res_now = fees.calculate_fee(
            program,
            **{k: v for k, v in merit_now.items() if k != "board"},
            board=merit_now.get("board") or "state_board",
        )
        if res_now.get("status") == "ok":
            pct_now = int(res_now.get("scholarship_percent") or 0)
            sch_amt = fee_plan._num(res_now.get("saving_first_year")) if pct_now else 0
    return fee_plan.concession_card(
        program,
        in_evaluation=True,
        scholarship_percent=pct_now,
        scholarship_amount=sch_amt,
    )


def _concession_chips() -> list[str]:
    """The grouped card has its own "None of these apply" button; the full table needs the chip."""
    from app.services import app_settings
    return [SHOW_FEE] if app_settings.get("concession_picker") == "grouped" else [NONE_APPLY, SHOW_FEE]


def next_step(state: dict, profile: dict, lead: str = "", seed: str = "") -> dict:
    """What to do next for this student: the first open step, or the final card."""
    lead = (lead.strip() + "\n\n") if lead.strip() else ""
    program = state.get("program")
    # Special consideration: the categories come first (the programme is needed only for the amounts).
    consideration_first = state.get("origin") == "special_consideration" and not state.get("concession_decided")
    if not program and not consideration_first:
        return _ask(state, "program", lead + "Which programme should I work out the fee for?", PROGRAM_CHIPS)
    blocked = not_eligible(state, profile, lead) if program else None
    if blocked:
        return blocked             # no concession / hostel steps for a programme the student can't join
    if state.get("marks_first") and program and state.get("scholarship") == "yes" and not has_marks(profile, program=program):
        state["awaiting"] = "scholarship_steps"        # the chart asked for: marks first (v4.15.1)
        state["asked_text"] = None
        return {"kind": "scholarship_steps", "lead": lead, "state": state}
    if state.get("goal") == "lowest" and program:
        if not has_marks(profile, program=program):
            state["scholarship"] = "yes"
            state["awaiting"] = "scholarship_steps"
            state["asked_text"] = None
            return {"kind": "scholarship_steps", "lead": lead, "state": state}
        if state.get("entrance") is None and fee_intake._uses_entrance(fees.find_program(program)) \
                and not (profile or {}).get("eapcet_rank") and not (profile or {}).get("jee_percentile"):
            return _ask(state, "entrance",
                        lead + "Do you have an EAPCET rank or a JEE Main percentile? Sometimes it gives a bigger "
                               "scholarship than board marks, and I'll use whichever is better.",
                        ENTRANCE_CHIPS)
    if not state.get("concession_decided"):
        ask = _pick(["**Special Consideration** is a yearly fee concession for students in certain categories. Choose any "
                     "that apply to you, or select **None of these apply**. SRU checks the documents before approving one.",
                     "SRU has yearly **Special Consideration** concessions for certain categories, approved after a document "
                     "check. Choose any that apply to you, or select **None of these apply**."], seed)
        chips = [c for c in _concession_chips() if c != SHOW_FEE or not state.get("guided_summary")]
        return _ask(state, "concession", lead + ask, chips, [_concession_card(program, profile, state)])
    if not program:
        return _ask(state, "program", lead + "Which programme should I work out the fee for?", PROGRAM_CHIPS)
    conc = state.get("concession")
    if conc and state.get("proof") is None:
        selected = _selected_concessions(state)
        if len(selected) > 1 and program:
            snapshot = evaluate(state, profile)
            if snapshot and snapshot["concessions_counted"]:
                amount = snapshot["special_consideration"]["amount"]
                counted = snapshot["concessions_counted"]
                if counted < len(selected):
                    band = fees.concession_band_limit(program)
                    reason = (f"Together with your merit scholarship, both would exceed the {fees.inr(band)} "
                              "annual combination limit. " if band else "")
                    lead += f"{reason}Only one concession of **{amount} per year** can be considered.\n\n"
                else:
                    lead += f"Both may be considered together for **{amount} per year**, subject to approval.\n\n"
        question = ("The Admissions Office verifies proof before approving a concession. "
                    "Do you have the supporting documents?")
        return _ask(state, "proof", lead + question, ["Yes, I have them" if len(selected) > 1 else "Yes, I have it", "Not yet"])
    if state.get("scholarship") is None:
        if has_marks(profile, program=program):
            state["scholarship"] = "yes"          # already evaluated from the marks given: reuse, never re-ask
        else:
            return _ask(state, "scholarship",
                        lead + "Would you also like to check whether your 10+2 / Intermediate marks give you an "
                               "academic scholarship (up to 40% on tuition)?",
                        ["Yes, check my scholarship", "No, skip it"])
    if state.get("scholarship") == "yes" and not has_marks(profile, program=program):
        state["awaiting"] = "scholarship_steps"
        state["asked_text"] = None
        return {"kind": "scholarship_steps", "lead": lead, "state": state}
    if state.get("hostel") is None:
        return hostel_step(state, lead, seed)
    if state.get("hostel") == "none" and state.get("transport") is None:
        return _ask(state, "transport",
                    lead + "Would you like to use the university bus? " + fees.transport_fee_notice(),
                    ["Yes, I'll use the bus", "No, I'll manage"])
    # Guided controls affect the intake, never the student's choice of fee details.
    return final(state, profile, lead)


def hostel_step(state: dict, lead: str = "", seed: str = "") -> dict:
    """The hostel question (asked in order, or straight away when the student asks to add / change the hostel)."""
    if state.get("goal") == "lowest":
        cheapest = _cheapest_room()
        text = (f"Will you stay in the hostel? The lowest-cost room is **{cheapest[0]}** "
                f"({fees.inr(cheapest[1])} a year, meals included).")
    else:
        text = _pick(["Will you stay in the university hostel? Pick a room type to add it to your fee.",
                      "Do you want to add the hostel fee? Choose a room type (meals included).",
                      "Hostel or day scholar? Pick a room to include it."], seed)
    return _ask(state, "hostel", lead + text, _hostel_chips() + [NO_HOSTEL])


def not_eligible(state: dict, profile: dict, lead: str = "") -> dict | None:
    """v4.15.1: marks below the programme's official minimum. No fee summary, concession or hostel steps for a
    programme the student can't join: say so kindly, name the programmes their marks do meet (fee card), and offer
    a counsellor. None when the student is eligible or the marks / programme aren't known."""
    from . import eligibility
    program = state.get("program")
    pct = fees.pg_degree_percent(profile) if fees.is_pg_program(program) else (profile or {}).get("percent")
    if not program or pct in (None, ""):
        return None
    try:
        verdict = eligibility.assess(program, float(pct), (profile or {}).get("stream"))
    except (TypeError, ValueError):
        return None
    if verdict.get("eligible") is not False:
        return None
    if verdict["status"] == eligibility.BELOW and verdict["level"] == "ug" and profile.get("is_projected"):
        interim = fee_intake.format_ineligible_response({**profile, "level": "ug"}, {}, program)
        state.update(awaiting=None, asked_text=None, final_shown=False, blocked=None)
        return {"kind": "reply", "text": interim["text"], "chips": interim["chips"], "cards": [],
                "state": state, "provisional": True}
    stream = (profile or {}).get("stream")
    options = eligibility.alternatives(pct, stream, level=verdict["level"], exclude=program)
    text = (lead.strip() + "\n\n" if lead.strip() else "") + eligibility.explain(verdict)
    text += f"\n\nI can't show you a fee for {fees.short_name(program)} on these details."
    chips = [f"{row['name']} fees" for row in options[:2] if row["fit"] in {"matched", "marks"}]
    chips.append("Talk to a counsellor")
    state.update(awaiting=None, asked_text=None, final_shown=False, blocked=program)
    return {"kind": "reply", "text": text, "chips": chips, "cards": [], "state": state}


# Fee stages (docs/99, 14 Dec 2026): the student sees the fee step by step, every stage from one calculator snapshot.
#   1 tuition per semester (fee_tuition) -> 2 payment schedule (fee_schedule) -> 3 complete breakdown (fee_summary)
SCHEDULE_CHIP = "View payment schedule"
SCHOLARSHIP_CHIP = "My scholarship details"
ELIGIBILITY_CHIP = "Check additional eligibility"
BREAKDOWN_CHIP = "View complete fee breakdown"
LOAN_CHIP = "Education loan assistance"
STAGE_CARD = {1: "fee_tuition", 2: "fee_schedule", 3: "fee_summary"}
_SCHEDULE_Q = re.compile(
    r"\b(?:(?:view\s+(?:my\s+)?)?payment\s+(?:schedule|plan)|semester[\s-]*wise|sem[\s-]*wise|"
    r"semester\s+(?:split|break\s*-?\s*up|schedule)|(?:fee|payment)s?\s+(?:for\s+)?each\s+semester|"
    r"(?:my\s+|fee\s+)?instal+ments?|when\s+(?:do|should|will|must)\s+i\s+(?:have\s+to\s+)?pay)\b", re.IGNORECASE)
_BREAKDOWN_Q = re.compile(
    r"\b(?:(?:complete|full|whole|entire|detailed)\s+(?:fee\s+)?(?:break\s*-?\s*(?:down|up)|details|chart|summary)|"
    r"fee\s+break\s*-?\s*(?:down|up)|fee\s+chart|all\s+(?:the\s+)?charges)\b", re.IGNORECASE)
# "What's my total?": the first-year total is on the payment schedule (stage 2).
_TOTAL_Q = re.compile(
    r"\b(?:(?:my\s+|the\s+)?total\s+(?:fee|fees|amount|payable|cost)|total\s+(?:i\s+)?pay|first[\s-]*year\s+(?:total|fee|fees)|"
    r"(?:how\s+much|what)\b.{0,25}\b(?:in\s+total|altogether|overall)|full\s+amount)\b", re.IGNORECASE)
_SCHOLARSHIP_DETAILS_Q = re.compile(
    r"\b(?:my\s+)?scholarship\s+(?:details|explained|explanation|breakdown)\b|"
    r"\bhow\s+(?:was|is|did)\s+(?:my\s+|the\s+)?scholarship\b.{0,25}\b(?:calculated|worked?|decided|applied)\b|"
    r"\bexplain\s+(?:my\s+|the\s+)?scholarship\b", re.IGNORECASE)
_ADDITIONAL_Q = re.compile(r"\b(?:check\s+)?additional\s+(?:eligibility|concessions?|discounts?)\b", re.IGNORECASE)


_RESULT_WORDS = frozenset(
    "open view show see get give send display prepare me my i the a an of to for it this that its please can could you now again "
    "ok okay and then want need would like have full complete whole entire detailed total final fee fees breakdown break up down "
    "details chart summary estimate payment schedule plan semester wise".split())


def asks_for_result(message: str, state: dict | None) -> bool:
    """"Open the complete fee breakdown", typed while the student's estimate is open: the whole message asks for a view of
    that estimate, so it does what the button does. Any other word ("hostel", a course, "why") makes it a question."""
    words = re.findall(r"[^\W_]+", (message or "").casefold())
    return bool(state and state.get("program") and state.get("active") and words and set(words) <= _RESULT_WORDS
                and (_BREAKDOWN_Q.search(message) or _SCHEDULE_Q.search(message)))


def stage_card(data: dict, stage: int) -> dict:
    """The card for one stage. Every stage carries the whole snapshot (the same numbers), plus `stage`."""
    return {"type": STAGE_CARD.get(stage, "fee_tuition"), "data": {**data, "stage": stage}}


def final(state: dict, profile: dict, lead: str = "", stage: int | None = None) -> dict:
    """The student's fee. First the tuition per semester (stage 1); the chips open the payment schedule (2) and
    the complete breakdown (3). A refreshed fee (new hostel, marks, programme) stays at the stage last shown."""
    blocked = not_eligible(state, profile, lead)
    if blocked:
        return blocked
    data = evaluate(state, profile)
    if not data:
        state["program"] = None
        return _ask(state, "program", "I couldn't match that programme. Which one should I use?", PROGRAM_CHIPS)
    updated = bool(state.get("final_shown"))
    # A fee chart asked for before its details (marks, concessions) were known, and the lowest-fee goal, open at
    # the complete breakdown; a refreshed fee stays at the stage last shown; otherwise stage 1.
    wanted = 3 if (state.pop("chart_wanted", None) or state.get("goal") == "lowest") else None
    stage = stage or wanted or (state.get("fee_stage") if updated else None) or 1
    state["final_shown"] = True
    state["fee_stage"] = stage
    state["awaiting"] = None
    state["asked_text"] = None
    lead_text = lead.strip() + "\n\n" if lead.strip() else ""
    if stage == 3:
        return _breakdown(state, profile, data, lead_text, updated)
    if stage == 2:
        head = "Here's your updated payment schedule." if updated and state.get("fee_stage_shown", 0) >= 2 else \
            "Here's your payment schedule for the first year."
        state["fee_stage_shown"] = max(int(state.get("fee_stage_shown") or 0), 2)
        total = f"**{data['payable_confirmed']}** in total" + (" as things stand" if data.get("payable_after_approval")
                                                                 else "")
        return {"kind": "final", "text": f"{lead_text}{head[:-1]}: {total}.", "chips": [BREAKDOWN_CHIP, LOAN_CHIP],
                "cards": [stage_card(data, 2)], "state": state}
    state["fee_stage_shown"] = max(int(state.get("fee_stage_shown") or 0), 1)
    head = "Your updated tuition fee for Semester 1" if updated else "Your Semester 1 tuition"
    text = lead_text + f"{head} is **{data['semester_tuition']['confirmed'][0]}**"
    sch = data["scholarship"]
    pct_txt = (sch.get("label") or "").split(" ")[0]
    if sch["status"] == "applied":
        text += f" after your {pct_txt} scholarship."
    elif sch["status"] == "estimated":
        text += (f". Your {pct_txt} scholarship is an estimate until your final marksheet, so it isn't deducted "
                 "here yet.")
    else:
        text += "."
    chips = [SCHEDULE_CHIP, SCHOLARSHIP_CHIP]
    if data["special_consideration"]["status"] == "not_explored":
        chips.append(ELIGIBILITY_CHIP)
    return {"kind": "final", "text": text, "chips": chips, "cards": [stage_card(data, 1)], "state": state}


def _breakdown(state: dict, profile: dict, data: dict, lead_text: str, updated: bool) -> dict:
    """Stage 3: the complete fee breakdown, the existing fee summary card (v4.11.0)."""
    sch = data["scholarship"]
    pct_txt = sch["label"].split(" ")[0]
    if sch["status"] == "applied":
        with_sch = f"With your {pct_txt} scholarship (− {sch['amount']}), "
    elif sch["status"] == "estimated":
        with_sch = (f"Your {pct_txt} scholarship is an estimate until your final marksheet, so ")
    else:
        with_sch = ""
    # 15 Dec 2026 (owner): the fee is paid semester by semester, so the answer gives Semester 1 and Semester 2 first
    # and the first-year total after them, never the two semesters added up as one amount "payable now".
    sems = [s for s in data.get("semesters") or [] if s.get("total")]
    split = " and ".join(f"**{s['total']}** in Semester {s['semester']}" for s in sems)
    if split and data.get("payable_after_approval"):
        summary = (f"{with_sch}you'd pay {split} as things stand (first-year total **{data['payable_confirmed']}**), "
                   f"and **{data['payable_after_approval']}** for the first year if the pending items are approved.")
    elif split:
        summary = f"{with_sch}you pay {split}: a first-year total of **{data['payable_confirmed']}**."
    elif data.get("payable_after_approval"):
        summary = (f"{with_sch}you'd pay **{data['payable_confirmed']}** in the first year as things stand, and "
                   f"**{data['payable_after_approval']}** if the pending items are approved.")
    else:
        summary = f"{with_sch}your first-year total comes to **{data['payable_confirmed']}**."
    summary = summary[0].upper() + summary[1:]
    chips = [SCHEDULE_CHIP, SCHOLARSHIP_CHIP] if state.get("guided_summary") else []
    if data["special_consideration"]["status"] == "not_explored":
        chips.append("Explore special concessions")
    if state.get("hostel") in (None, "none"):
        chips.append("Add hostel to my fee")
    else:
        chips.append("Change hostel")
    chips += ["Documents needed for the concession" if state.get("concession") else "How do I apply for 2027-28?",
              "Talk to a counsellor"]
    head = "Here's your updated fee summary." if updated and state.get("fee_stage_shown", 0) >= 3 else \
        "Here's your complete fee breakdown." if state.get("fee_stage_shown") else "Here's your personalised fee summary."
    if state.get("guided_summary") and not updated:
        head = "Here’s your first-year estimate."
        summary = f"**{data['payable_confirmed']}** including mandatory charges"
        if data.get("payable_after_approval"):
            amount = data["special_consideration"].get("amount")
            pending = f" The **{amount}** special concession is pending." if amount else ""
            if sch["status"] == "estimated":
                pending += " The merit scholarship depends on your final marksheet."
            summary += (f" before approval.{pending} If the University approves all pending items, "
                        f"the estimated first-year total is **{data['payable_after_approval']}**.")
        else:
            summary += "."
    state["fee_stage_shown"] = 3
    if state.get("goal") == "lowest":
        head = "✓ Done. Here's your lowest first-year fee."
        how, extra_chips = _lowest_explanation(state, profile, data)
        if how:
            summary = summary + "\n\n" + how
        chips = (extra_chips + chips)[:4]
    return {"kind": "final", "text": lead_text + head + " " + summary, "chips": chips[:4],
            "cards": [stage_card(data, 3)], "state": state}


def scholarship_details(state: dict, profile: dict) -> dict:
    """'My scholarship details': how the scholarship works, in words a parent can follow. Every figure is the
    calculator's (the same snapshot as the fee card); the terms are the fee card's own."""
    data = evaluate(state, profile) or {}
    sch = data.get("scholarship") or {}
    tuition = data.get("semester_tuition") or {}
    lines = []
    if sch.get("status") in ("applied", "estimated"):
        pct_txt = sch["label"].split(" ")[0]
        basis = re.sub(r"^Merit — |, \d+% slab$", "", data.get("category") or "") or "the marks given"
        if sch["status"] == "applied":
            lines.append(f"• **Why you get it:** your marks ({basis}) fall in the **{pct_txt} merit slab** of SR "
                         f"University's {data.get('academic_year')} fee card.")
        else:
            lines.append(f"• **Why you get it:** your current marks ({basis}) point to the **{pct_txt} merit slab**. "
                         "It's an estimate until your final marksheet confirms it.")
        lines.append(f"• **What it reduces:** the tuition fee. Tuition per semester goes from **{tuition.get('standard')}** "
                     f"to **{tuition.get('with_scholarship')}**, which is {sch['amount']} less in the first year.")
        lines.append("• **What stays the same:** enrolment, examination and other university charges are paid in "
                     "full.")
        lines.append("• **Checked at admission:** the university verifies the marksheet before confirming it.")
        lines.append("• **Later years:** tuition fees are subject to an annual increase, irrespective of the "
                     "scholarship awarded.")
        head = "Here's how the scholarship works, in simple terms:"
    elif sch.get("status") == "not_evaluated":
        head = ("The scholarship depends on the Intermediate (or qualifying) marks, which I don't have yet. Share "
                "them and I'll check which slab applies.")
    elif sch.get("status") == "not_requested":
        head = "You chose to skip the scholarship check, so the fee shown is the standard tuition."
    else:
        head = (f"The marks given don't reach a merit slab on the {data.get('academic_year')} fee card, so the fee "
                "shown is the standard tuition.")
    cons = data.get("special_consideration") or {}
    if cons.get("status") == "pending":
        lines.append(f"• **Special consideration ({cons.get('category')}):** {cons.get('amount')} a year, pending "
                     "verification. It's added only after the Admissions Office approves your proof.")
    text = head + ("\n\n" + "\n".join(lines) if lines else "")
    chips = [SCHEDULE_CHIP]
    if cons.get("status") == "not_explored":
        chips.append(ELIGIBILITY_CHIP)
    chips.append("Talk to a counsellor")
    state["asked_text"] = None
    return {"kind": "reply", "text": text, "chips": chips, "cards": [], "state": state}


def _answering(state: dict, history_last: str | None) -> bool:
    """Is the student answering the question we asked last (not a question asked by something else since)?"""
    asked = state.get("asked_text")
    def normal(value: str) -> str:
        return re.sub(r"\s+", " ", re.sub(r"[*_`]", "", value or "")).strip().casefold()
    return bool(asked) and bool(history_last) and normal(asked) in normal(history_last)


def resolve_program(*candidates) -> str | None:
    for c in candidates:
        key = fees.find_program(str(c)) if c else None
        if key:
            return key
    return None


def _compatible_ctx_program(msg: str, ctx_prog: str | None, active_level: str | None = None) -> str | None:
    """Only reuse context programme if the message/active level doesn't conflict with its study level."""
    if not ctx_prog:
        return None
    target_lvl = fees.said_study_level(msg) or active_level
    prog_lvl = fees.program_level(ctx_prog)
    if target_lvl and not fees.find_program(msg) and prog_lvl and prog_lvl != target_lvl:
        return None
    return ctx_prog


def decide(message: str, state: dict | None, profile: dict, ctx: dict) -> dict | None:
    """What the fee agent does with this message, or None. Adds the visible plan for the lowest-fee goal."""
    result = _decide(message, state, profile, ctx)
    return with_plan(result, {**(profile or {}), **((result or {}).get("profile_updates") or {})})


def with_plan(result: dict | None, profile: dict) -> dict | None:
    """The lowest-fee goal shows the agent's plan above every step (one plan card, replaced each time)."""
    if not result or (result.get("state") or {}).get("goal") != "lowest":
        return result
    cards = [c for c in result.get("cards") or [] if c.get("type") != "agent_plan"]
    result["cards"] = [plan_card(result["state"], profile)] + cards
    return result


def _decide(message: str, state: dict | None, profile: dict, ctx: dict) -> dict | None:
    """What the fee agent does with this message, or None (not about the fee evaluation).

    ctx: program (the programme in this conversation), hostel / transport (last fee asked about),
    last_reply (the last assistant message), selected_concession, seed.
    """
    msg = message or ""
    seed = ctx.get("seed", "") + msg
    st = dict(state) if state else None
    active = bool(st and st.get("active"))
    active_level = ctx.get("active_level")
    said_lvl = fees.said_study_level(msg)
    named_msg_prog = fees.find_program(msg)
    compat_ctx_prog = _compatible_ctx_program(msg, ctx.get("program"), active_level)
    if active and st.get("program") and not named_msg_prog:
        st_lvl = fees.program_level(st.get("program"))
        if st_lvl and ((said_lvl and said_lvl != st_lvl) or (active_level and active_level != st_lvl and not _CONTINUE.search(msg))):
            return None
    aw0 = (st or {}).get("awaiting") if active else None
    picked_list = fee_plan.find_concessions(msg)
    picked = picked_list[-1] if picked_list else (fee_plan.find_concession(msg) or ctx.get("fuzzy_concession"))
    if not picked and aw0 == "concession":
        # at the concession step a described category counts ("SR Junior College student", "my sister studies at
        # SRU"): fee-card labels are long (12 Dec 2026), so an exact-label match alone missed these
        picked = fee_plan.infer_concession(msg)
    if picked and not picked_list:
        picked_list = [picked]

    # ---- entry points (work whether or not an evaluation is running) ---------------------------------------
    if _SPECIAL.search(msg) and not picked:
        st = st if active else new_state(resolve_program(compat_ctx_prog), "special_consideration")
        st.update(concession_decided=False)
        return next_step(st, profile, "", seed)

    if _LOWEST.search(msg) and not picked and not re.search(r"\b(?:hostel|mess|bus|transport)\b", msg, re.IGNORECASE):
        if not active:
            st = new_state(None, "lowest_fee", scholarship="yes")
            key = resolve_program(msg, compat_ctx_prog)
            if key:
                _set_program(st, key, msg if fees.find_program(msg) else ctx.get("program_text"))
        elif fees.find_program(msg):
            _set_program(st, fees.find_program(msg), msg)
        st.update(goal="lowest", final_shown=False)
        lead = "I'll work out the lowest fee you can get. Here's my plan, and I'll run each check myself."
        return next_step(st, profile, lead, seed)

    if picked and (aw0 == "concession"
                   or re.search(r"\b(?:apply|add|concession|consideration|select|choose|use)\b", msg, re.IGNORECASE)):
        if not active:
            st = new_state(resolve_program(compat_ctx_prog), "concession")
        named_text = re.sub(r'"[^"]*"', " ", msg)
        named = fees.find_program(named_text)   # "... to my B.Tech CSE fee" (not the label)
        if named:
            _set_program(st, named, named_text)
        existing = _selected_concessions(st)
        # fee card: two for UG and MBA (the 2nd only within the 40% band, checked by the engine), one for other PG
        max_allowed = fees.max_concessions_for(fees.find_program(st.get("program") or "") if st.get("program") else None)
        one_only = "only one special concession is permitted for this postgraduate programme"

        if len(picked_list) > 1:
            new_list = picked_list[:max_allowed]
            same_selection = {c["key"] for c in existing} == {c["key"] for c in new_list}
            st.update(concession=new_list[-1], concessions=new_list, concession_decided=True,
                      proof=st.get("proof") if same_selection else None)
            names = " and ".join(f"**{c['label']}** ({fees.inr(c['amount'])}/yr)" for c in new_list)
            extra = ("" if len(picked_list) <= max_allowed else
                     f" ({one_only[0].upper() + one_only[1:]}.)" if max_allowed == 1
                     else f" (At most {max_allowed} special concessions apply.)")
            lead = f"You selected {names}{extra}. Both are pending verification." if len(new_list) > 1 else f"{names}{extra}."
        elif any(c["label"] == picked["label"] for c in existing):
            lead = f"**{picked['label']}** is already in your evaluation; it's counted once."
        else:
            if max_allowed == 1 and existing:
                replaced = f" (it replaces {existing[0]['label']}; {one_only})"
                new_list = [picked]
            elif len(existing) >= max_allowed:
                replaced = f" (at most {max_allowed} special concessions apply, so it replaces {existing[0]['label']})"
                new_list = existing[-(max_allowed - 1):] + [picked] if max_allowed > 1 else [picked]
            else:
                replaced = ""
                new_list = existing + [picked]
            st.update(concession=picked, concessions=new_list, concession_decided=True, proof=None)
            lead = f"**{picked['label']}** offers {fees.inr(picked['amount'])} a year{replaced}. It isn't applied yet and needs verification."
        return next_step(st, profile, lead, seed)

    wants_final = bool(_FINAL.search(msg)) and not (
        not active and re.search(r"\b(?:hostel|mess|bus|transport|exam|application)\b", msg, re.IGNORECASE))
    inferred_prog = resolve_program(msg, compat_ctx_prog)
    if wants_final and not active and ctx.get("evaluate_first") and not has_marks(profile, program=inferred_prog) \
            and _PAY_Q.search(msg) and not _EXPLICIT_FINAL.search(msg):
        # v4.15.0: "how much do I pay for AI & Robotics?" from a student with no marks yet is a fee question: the
        # evaluation (marks -> scholarship -> concessions -> hostel) runs first, as for "AI & Robotics fees?".
        wants_final = False
        return None
    if not active and ctx.get("offer") == "fee_chart" and _YES.match(msg):
        wants_final = True          # "yes" to "shall I prepare your complete fee chart?"
    if wants_final:
        if active and st.get("guided_summary") and st.get("awaiting") and not st.get("final_shown"):
            if _BREAKDOWN_Q.search(msg):
                st["chart_wanted"] = True       # asked for early: it opens by itself after the last detail
            return next_step(st, profile, "Let’s finish your estimate with the remaining details.", seed)
        if active and st.get("awaiting") == "concession":
            st["concession_decided"] = True     # "show my final fee" instead of picking a category
        if not active:
            program = resolve_program(msg, compat_ctx_prog)
            st = new_state(program, "final_request", scholarship="yes" if has_marks(profile, program=program) else None,
                           hostel=ctx.get("hostel"), transport=ctx.get("transport"))
            if ctx.get("selected_concession"):
                st.update(concession=ctx["selected_concession"], concession_decided=True, proof="needed")
        elif fees.find_program(msg):
            _set_program(st, fees.find_program(msg), msg)
        if not st.get("program"):
            st["want_final"] = True
            ask_lvl = said_lvl or active_level
            prog_chips = ["MBA", "MCA", "M.Tech", "M.Sc"] if ask_lvl == "pg" else PROGRAM_CHIPS
            return _ask(st, "program", "Which programme should the fee summary be for?", prog_chips)
        chart_request = (ctx.get("offer") == "fee_chart" and _YES.match(msg)) or re.search(
            r"\b(?:fee\s+chart|prepare)\b", msg, re.IGNORECASE)
        missing_marks = not has_marks(profile, program=st.get("program")) and st.get("scholarship") != "no"
        if chart_request and (missing_marks or (not active and not st.get("concession_decided"))):
            # v4.15.1: the chart is the student's own fee, so its details come first (marks -> scholarship, special
            # concessions, hostel); a chart at the standard fee would be shown and then replaced.
            if missing_marks:
                st.update(scholarship="yes", marks_first=True)
            st["chart_wanted"] = True          # docs/99: once the details are in, the chart is the full breakdown
            need = (["your Intermediate marks (for the merit scholarship)"] if missing_marks else []) + \
                (["any special concession that applies to you"] if not st.get("concession_decided") else []) + \
                (["your hostel choice"] if not st.get("hostel") else [])
            lead = _pick(["To make your fee chart exact, I need a few details first: ",
                          "Happy to. A couple of quick details first, so the chart shows your real fee: ",
                          "Let's build it. First I'll need "], seed) + ", then ".join(need) + "."
            return next_step(st, profile, lead, seed)
        return final(st, profile, stage=3 if (chart_request or _BREAKDOWN_Q.search(msg)) else
                     2 if (_SCHEDULE_Q.search(msg) or _TOTAL_Q.search(msg)) else None)

    if active and st.get("final_shown") and st.get("program") and not picked and not fees.find_program(msg):
        if _BREAKDOWN_Q.search(msg):
            return final(st, profile, stage=3)
        if _SCHEDULE_Q.search(msg) or _TOTAL_Q.search(msg):
            return final(st, profile, stage=2)
        if _SCHOLARSHIP_DETAILS_Q.search(msg):
            return scholarship_details(st, profile)
        if _ADDITIONAL_Q.search(msg):
            st.update(concession_decided=False, proof=None)
            return next_step(st, profile, "", seed)

    about = _about_my_evaluation(msg, st if active else None, profile, ctx, seed)
    if about:
        return about

    if not active:
        return None

    # ---- while an evaluation is running ----------------------------------------------------------------------
    answering = _answering(st, ctx.get("last_reply"))
    aw = st.get("awaiting")

    # v4.15.0: a change of programme in the middle ("actually I want ECE", "change to AI and Robotics"): the
    # evaluation continues for the new programme (same marks, same selections), with what that changes.
    new_key = _switched_program(msg, st.get("program"))
    if new_key:
        _set_program(st, new_key, msg)
        sk = fees.short_name(new_key)
        lead = _pick([f"Sure, switching to **{sk}**.", f"No problem, let's go with **{sk}** instead.",
                      f"Okay, **{sk}** it is."], seed) + " " + marks_update_text(st, profile, seed)
        if st.get("final_shown") and not aw:
            return final(st, profile, lead)
        return next_step(st, profile, lead, seed)

    # v4.15.0: the student corrected their marks ("No, my marks are 671 out of 1000"). The new marks are already
    # the only marks on file (agent._sync_marks); say what they change, then ask the open step again. The "No"
    # in the correction is NOT an answer to the open step (it used to be read as "no concession").
    if ctx.get("marks_corrected") and aw != "scholarship_steps":
        lead = marks_update_text(st, profile, seed)
        if st.get("final_shown") and not aw:
            return final(st, profile, lead)
        return next_step(st, profile, lead, seed)

    if _CONTINUE.search(msg):
        if st.get("final_shown") and not aw:
            return final(st, profile)
        return next_step(st, profile, "Picking up where we left off.", seed)
    if _REMOVE_CONCESSION.search(msg) and st.get("concession"):
        old = st["concession"]["label"]
        st.update(concession=None, concessions=[], concession_decided=True, proof=None)
        return next_step(st, profile, f"Removed **{old}** from your evaluation.", seed)
    if _CHANGE_CONCESSION.search(msg) or re.search(r"\b(?:explore|show|see|check)\s+(?:the\s+)?(?:special\s+)?"
                                                   r"concessions?\b", msg, re.IGNORECASE):
        st.update(concession_decided=False, proof=None)
        return next_step(st, profile, "", seed)
    if _CHANGE_HOSTEL.search(msg) and not _read_hostel(msg):
        st.update(hostel=None, transport=None)
        return hostel_step(st, "", seed)     # what they asked for, not the next open step
    hostel_now = _read_hostel(msg)
    if hostel_now and (aw == "hostel" or re.search(r"\bhostel\b|\broom\b|\bsharing\b", msg, re.IGNORECASE)):
        st["hostel"] = hostel_now
        if hostel_now != "none":
            st["transport"] = False
        if aw == "hostel" and st.get("chart_wanted") and st.get("final_shown"):
            # The user already asked for an inclusive total. Keep unreviewed concessions pending.
            return final(st, profile, stage=3)
        if hostel_now == "none" and re.search(r"\b(?:bus|transport\w*|manage)\b", msg, re.I):
            st["transport"] = transport_choice(re.sub(r"^no hostel[, ]*", "", msg, flags=re.I))
        lead = ("I’ll leave hostel charges out." if hostel_now == "none" else
                f"Added the {fees.HOSTEL_LABELS[hostel_now]} hostel room.")
        return next_step(st, profile, lead, seed)

    if aw in ("entrance", "eapcet_value", "jee_value"):
        found = _read_entrance(msg, aw)
        if found:
            st["entrance"] = "given"
            merged = {**(profile or {}), **found}
            key = fees.find_program(st.get("program") or "")
            lead = "Got it."
            if key:
                merit = _merit(merged)
                fee = fees.calculate_fee(key, **{k: v for k, v in merit.items() if k != "board"},
                                         board=merit.get("board") or "state_board")
                routes = fee.get("scores_considered") or []
                if len(routes) > 1:
                    lead = ("I compared " + ", ".join(f"{r['score']} → {r['scholarship_percent']}%" for r in routes)
                            + f". The best is **{fee.get('scholarship_percent', 0)}%**, so I'll use that.")
            step = next_step(st, merged, lead, seed)
            step["profile_updates"] = found
            return step
        if re.search(r"add\s+my\s+eapcet|eapcet|eamcet", msg, re.IGNORECASE):
            return _ask(st, "eapcet_value", "Type your EAPCET rank (just the number).", [])
        if re.search(r"add\s+my\s+jee|\bjee\b", msg, re.IGNORECASE):
            return _ask(st, "jee_value", "Type your JEE Main percentile (for example 92.5).", [])
        if aw == "entrance" and (_NO.match(msg) or re.search(r"no\s+entrance|didn'?t\s+write|not\s+written|none",
                                                            msg, re.IGNORECASE)):
            st["entrance"] = "none"
            return next_step(st, profile, "Okay, board marks it is.", seed)
    if aw == "program":
        key = fees.find_program(msg)
        if key:
            _set_program(st, key, msg)
            if st.pop("want_final", False):
                return final(st, profile)            # they asked for the final fee: give it now
            return next_step(st, profile, f"Got it, **{fees.short_name(key)}**.", seed)
    elif aw == "concession" and (answering or re.search(r"none\s+of\s+(?:these|them)|doesn'?t\s+apply|"
                                                         r"don'?t\s+(?:have|qualify)", msg, re.IGNORECASE)):
        if re.search(r"none\s+of|doesn'?t\s+apply|don'?t\s+(?:have|qualify)|^\s*(?:no|none|nothing|nope|nah|na|"
                     r"ledu|kuch\s+nahi|nahi)\b|skip|not\s+applicable",
                     msg, re.IGNORECASE):
            # the list too: _selected_concessions() reads it first, so earlier picks would stay in the fee (v4.19.3)
            st.update(concession=None, concessions=[], concession_decided=True, proof=None)
            return next_step(st, profile, _pick(["No problem, no special concession then.",
                                                 "Okay, no special concession.",
                                                 "Got it, we'll skip the special concessions."], seed), seed)
        if re.search(SHOW_FEE, msg, re.IGNORECASE):
            st.update(concession_decided=True)
            return final(st, profile)
    elif aw == "proof" and answering:
        if _YES.match(msg) or _PROOF_READY.match(msg):
            st["proof"] = "ready"
            return next_step(st, profile, "Please keep your documents ready for verification during admission.", seed)
        if _NO.match(msg):
            st["proof"] = "needed"
            return next_step(st, profile, "You can submit your documents during admission. "
                                          "The concession stays pending until verification.", seed)
    elif aw == "scholarship" and answering:
        if _YES.match(msg) or re.search(r"check\s+my\s+scholarship", msg, re.IGNORECASE):
            st["scholarship"] = "yes"
            return next_step(st, profile, "", seed)
        if _NO.match(msg):
            st["scholarship"] = "no"
            return next_step(st, profile, "Okay, I'll leave the scholarship out.", seed)
    elif aw == "hostel" and answering:
        # Only a short answer decides this step. "Please call me" and other
        # side requests must reach their own handler, even after a room prompt.
        reply = re.sub(r"[, ]+(?:please|thanks|thank you)$", "", msg.strip(" .,!"), flags=re.I)
        if _NO.fullmatch(reply) or re.fullmatch(r"i(?:['’]ll| will) manage", reply, re.I):
            st["hostel"] = "none"
            return next_step(st, profile, "Okay, no hostel.", seed)
        if _YES.fullmatch(reply) or re.fullmatch(r"(?:i (?:need|want) )?(?:a )?(?:campus )?hostel(?: accommodation)?", reply, re.I):
            return _ask(st, "hostel", "Which room would you prefer? These annual fees include meals.",
                        _hostel_chips() + [NO_HOSTEL])
    elif aw == "transport" and answering:
        choice = transport_choice(msg)
        if choice is not None:
            st["transport"] = choice
            return next_step(st, profile, "", seed)

    # The conversation is winding down with the fee unfinished: offer to finish it (one tap).
    if _WRAP_UP.match(msg) and not st.get("final_shown") and aw and aw != "scholarship_steps":
        step = next_step(dict(st), profile, "", seed)
        if step["kind"] == "reply":
            step["text"] = ("You're welcome! Before you go — your fee estimate is almost ready.\n\n"
                            + step["text"])
            if not st.get("guided_summary") and SHOW_FEE not in step["chips"]:
                step["chips"] = step["chips"] + [SHOW_FEE]
            return step
    return None


# Questions ABOUT the student's own evaluation ("what documents do I need for it?", "is my concession approved?",
# "how much is my scholarship?"). Answered from what the student selected, then the open step is asked again,
# so a question never derails the evaluation and never sends the student to an unrelated flow.
_DOCS_Q = re.compile(r"\b(?:documents?|docs?|proofs?|certificates?|papers?)\b", re.IGNORECASE)
_CONCESSION_WORD = re.compile(r"\b(?:concessions?|considerations?|claim|categor(?:y|ies)|it|this|that)\b", re.IGNORECASE)
_APPROVED_Q = re.compile(r"\b(?:approved?|confirmed?|sanctioned|granted|guaranteed|sure)\b.{0,30}\b(?:concession|consideration|it)\b"
                         r"|\b(?:concession|consideration)\b.{0,30}\b(?:approved?|confirmed?|sanctioned|granted|guaranteed)\b"
                         r"|\bwill\s+i\s+(?:get|receive)\s+(?:the\s+|my\s+|this\s+)?(?:concession|consideration|discount)\b",
                         re.IGNORECASE)
_SCHOLARSHIP_Q = re.compile(r"\b(?:how\s+much|what(?:'s|\s+is)?)\b.{0,25}\b(?:my\s+)?scholarship\b|\bmy\s+scholarship\b",
                            re.IGNORECASE)


def _concession_effect(st: dict, profile: dict) -> str | None:
    """'₹2,80,000 → ₹2,65,000 in the first year' for the student's current selections, or None.

    The second figure is everything pending approved: the concession AND an academic scholarship that is still an
    estimate (marks so far). That case says so (14 Dec 2026 chat: "₹50,000 comes off your fee: ₹3,65,000 →
    ₹2,30,000" read as if the ₹1,35,000 difference were the concession alone)."""
    data = evaluate(st, profile) if st.get("program") else None
    if data and data.get("payable_after_approval"):
        move = f"**{data['payable_confirmed']} → {data['payable_after_approval']}** in the first year"
        if (data.get("scholarship") or {}).get("status") == "estimated":
            move += (f" (this also counts your {data['scholarship']['label'].split(' ')[0]} scholarship, "
                     "confirmed with your final marksheet)")
        return move
    return None


def _continue_or_close(st: dict, profile: dict, answer: str, chips: list[str], seed: str) -> dict:
    """After answering, carry on with the open step (or, when the summary is done, offer what fits)."""
    if st.get("awaiting") and st["awaiting"] != "scholarship_steps" and not st.get("final_shown"):
        step = next_step(st, profile, answer + "\n\nNow, back to your fee:", seed)
        return step
    st["asked_text"] = None
    return {"kind": "reply", "text": answer, "chips": chips, "cards": [], "state": st}


def _about_my_evaluation(msg: str, st: dict | None, profile: dict, ctx: dict, seed: str) -> dict | None:
    conc = (st or {}).get("concession") or ctx.get("selected_concession")
    # "Yes, I have the proof" is a statement about their concession, not a question about documents.
    if st and conc and st.get("concession") and re.search(
            r"\b(?:i\s+(?:have|got)|yes,?\s+i\s+have)\s+(?:the\s+|my\s+|a\s+)?(?:proof|documents?|certificate)",
            msg, re.IGNORECASE):
        st["proof"] = "ready"
        lead = f"Noted: your proof for **{conc['label']}** is ready."
        if st.get("final_shown"):
            return final(st, profile, lead)
        return next_step(st, profile, lead, seed)
    if _DOCS_Q.search(msg) and (_CONCESSION_WORD.search(msg) or conc) and not re.search(
            r"\b(?:admission|apply|application|join(?:ing)?\s+documents)\b", msg, re.IGNORECASE):
        if conc:
            amount = fees.inr(int(conc["amount"]))
            lines = [f"Yes. You've selected **{conc['label']}** ({amount} a year). To claim it, submit a "
                     "supporting document that proves this category to the Admissions Office when you join. "
                     "They verify it before the concession is approved."]
            effect = _concession_effect(st, profile) if st else None
            if effect:
                lines.append(f"Once it's approved, {amount} comes off your fee: {effect}.")
            else:
                lines.append(f"Once it's approved, {amount} comes off your tuition every year.")
            if (st or {}).get("proof") == "ready":
                lines.append("You said your proof is ready 👍. Keep it with your admission documents.")
            lines.append(f"The Admissions Office ({config.ADMISSIONS_PHONE}) confirms the exact document for "
                         "this category.")
            chips = (["Yes, I have the proof"] if (st or {}).get("proof") != "ready" else []) + \
                    ["Talk to a counsellor", SHOW_FEE]
            text = lines[0] + "\n\n" + "\n".join(lines[1:])
            if st:
                return _continue_or_close(st, profile, text, chips, seed)
            return {"kind": "info", "text": text, "chips": [c for c in chips if c != "Yes, I have the proof"],
                    "cards": []}
        text = ("Documents are needed only for a special concession: each one needs proof of its category, which "
                "the Admissions Office verifies before approving it. You haven't selected one yet. Want to check "
                "whether one applies to you?")
        chips = ["Explore special concessions", "Talk to a counsellor"]
        if st:
            return _continue_or_close(st, profile, text, chips, seed)
        return {"kind": "info", "text": text, "chips": chips, "cards": []}
    if not st:
        return None
    if _APPROVED_Q.search(msg) and conc:
        text = (f"Not yet: **{conc['label']}** is pending verification. It's approved by the Admissions Office "
                "after they check your proof, so I show it separately from your confirmed fee.")
        effect = _concession_effect(st, profile)
        if effect:
            text += f" If it's approved: {effect}."
        return _continue_or_close(st, profile, text, ["Documents needed for the concession", SHOW_FEE], seed)
    if _SCHOLARSHIP_Q.search(msg) and not _FINAL.search(msg) and st.get("program") \
            and has_marks(profile, program=st.get("program")):
        data = evaluate(st, profile)
        sch = (data or {}).get("scholarship") or {}
        if sch.get("amount"):
            text = f"Your academic scholarship is **{sch['label'].split(' ')[0]}**: − {sch['amount']} on the first-year tuition."
            if sch["status"] == "estimated":
                text += " It's an estimate until your final marksheet."
        else:
            text = f"No merit scholarship applies to the marks you gave ({sch.get('label', '').lower() or 'no slab'})."
        return _continue_or_close(st, profile, text, [SHOW_FEE, "Talk to a counsellor"], seed)
    return None


def resume_chip(state: dict | None, active_level: str | None = None) -> str | None:
    """The chip that brings the student back to an unfinished evaluation after a side question."""
    if state and state.get("active") and not state.get("final_shown") and state.get("awaiting") \
            and state.get("awaiting") != "scholarship_steps":
        if active_level and state.get("program") and fees.program_level(state.get("program")) != active_level:
            return None
        return RESUME
    return None


def after_scholarship(state: dict, profile: dict, assessment_text: str, eligible, seed: str = "",
                      specialization: str | None = None, program: str | None = None) -> dict:
    """See _after_scholarship; adds the visible plan for the lowest-fee goal, and keeps the specialisation the
    student chose in the scholarship steps (e.g. CSE with AI & ML) for the fee summary."""
    result = _after_scholarship(state, profile, assessment_text, eligible, seed, program=program)
    st = result.get("state") or {}
    if specialization and st.get("program"):
        st["program_label"] = program_label(st["program"], specialization=specialization)
        for c in result.get("cards") or []:
            if c.get("type") in STAGE_CARD.values():
                c["data"]["course"] = st["program_label"]
                c["data"]["share_text"] = share_text(c["data"])
                c["data"]["snapshot_id"] = snapshot_id(c["data"])
    return with_plan(result, profile)


def _after_scholarship(state: dict, profile: dict, assessment_text: str, eligible, seed: str = "",
                       program: str | None = None) -> dict:
    """The scholarship / eligibility result is in (the existing step-by-step flow finished).

    First time (the student came for the scholarship): confirm the qualification and introduce the special
    concessions before any fee card. Inside an evaluation: use the result and go on to the next open step.
    """
    st = dict(state or {})
    if st.get("goal") == "lowest":   # the agent asks about entrance scores itself, as a step
        assessment_text = re.sub(r"\s*Have an EAPCET rank or JEE Main percentile\? Share it and I'll check if it "
                                 r"gives more\.", "", assessment_text).strip()
    target_prog = fees.find_program(str(program)) if program else None
    if st.get("active"):
        if target_prog and st.get("program") and st["program"] != target_prog:
            if st.get("final_shown") or fees.is_pg_program(st.get("program")) != fees.is_pg_program(target_prog):
                # A finished evaluation (or one at the other study level, UG <-> PG) starts fresh here.
                st = new_state(target_prog, "eligibility", scholarship="yes")
                return _after_first_result(st, profile, assessment_text, eligible, seed)
            _set_program(st, target_prog)
        st["scholarship"] = "yes"
        if st.get("final_shown"):
            return final(st, profile, assessment_text)
        return next_step(st, profile, assessment_text, seed)
    program_key = resolve_program(target_prog, st.get("program"), (profile or {}).get("program_interest"))
    st = new_state(program_key, "eligibility", scholarship="yes")
    if (state or {}).get("program_label") and (not target_prog or target_prog == (state or {}).get("program")):
        st["program_label"] = (state or {}).get("program_label")
    return _after_first_result(st, profile, assessment_text, eligible, seed)


def _after_first_result(st, profile, assessment_text, eligible, seed):
    if eligible is True:
        # Meeting the fee card's minimum is not a guaranteed admission (documents and seats decide it).
        assessment_text = assessment_text.replace("\n\nYou also meet the minimum marks for it.", "")
        assessment_text += "\n\nYour score meets the minimum marks requirement."
    return next_step(st, profile, assessment_text, seed)
