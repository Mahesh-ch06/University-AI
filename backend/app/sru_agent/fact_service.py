"""Fact Service: Retrieves versioned, verified university facts with provenance and validity metadata."""

from __future__ import annotations
import json
import logging
import re
from datetime import date
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from app.sru_agent.policy_models import FactCategory, VerifiedFact

log = logging.getLogger("sru_agent.facts")
_FACTS_FILE = Path(__file__).parent / "knowledge_base" / "verified_facts.json"

_facts_registry: Dict[str, VerifiedFact] = {}
_version: str = "2027-28.1"
_academic_year: str = "2027-28"


def _load_facts() -> None:
    global _facts_registry, _version, _academic_year
    if not _FACTS_FILE.exists():
        log.warning("Verified facts file does not exist: %s", _FACTS_FILE)
        return
    try:
        with open(_FACTS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        _version = data.get("version", "2027-28.1")
        _academic_year = data.get("academic_year", "2027-28")
        raw_facts = data.get("facts", [])
        new_reg = {}
        for item in raw_facts:
            try:
                fact = VerifiedFact(**item)
                new_reg[fact.fact_id] = fact
            except Exception as e:
                log.error("Failed to parse fact: %s - %s", item.get("fact_id"), e)
        _facts_registry = new_reg
        log.info("Loaded %d verified university facts for year %s (version %s)", len(_facts_registry), _academic_year, _version)
    except Exception as exc:
        log.exception("Error loading verified facts: %s", exc)


def get_fact(fact_id: str) -> Optional[VerifiedFact]:
    """Retrieve an atomic verified fact by its identifier."""
    if not _facts_registry:
        _load_facts()
    return _facts_registry.get(fact_id)


def get_facts_by_ids(fact_ids: List[str]) -> List[VerifiedFact]:
    """Retrieve a list of verified facts by their IDs."""
    if not _facts_registry:
        _load_facts()
    results = []
    for fid in fact_ids:
        f = _facts_registry.get(fid)
        if f:
            results.append(f)
    return results


def get_facts_by_category(category: FactCategory | str) -> List[VerifiedFact]:
    """Retrieve all active verified facts belonging to a category."""
    if not _facts_registry:
        _load_facts()
    cat_str = category.value if isinstance(category, FactCategory) else str(category).lower()
    return [f for f in _facts_registry.values() if f.category.value == cat_str]


def get_all_facts() -> List[VerifiedFact]:
    """Return all registered verified facts."""
    if not _facts_registry:
        _load_facts()
    return list(_facts_registry.values())


def format_evidence_block(facts: List[VerifiedFact]) -> str:
    """Format verified facts into a clean markdown evidence block for guided prompts."""
    if not facts:
        return "No specific fact evidence specified."
    lines = []
    for idx, f in enumerate(facts, start=1):
        lines.append(f"[{f.fact_id}] ({f.academic_year} | Source: {f.source}):\n  {f.statement}")
    return "\n".join(lines)


# ---------------------------------------------------------------- question-aware retrieval
# Which part of the university a question is about. A question can touch several aspects ("rankings and
# placements"); a broad one ("why SRU?") touches none and gets the strongest facts across aspects.
ASPECT_WORDS: Dict[str, tuple] = {
    "rankings": ("rank", "nirf", "qs ", "qs asia", "times higher", "the world", "top 100", "top 1000",
                 "number one", "no.1", "no 1", "#1", "rated", "position", "best university", "global",
                 "tier 3", "tier-3", "other college", "other universit", "better than", "worth joining",
                 # 15 Dec 2026 (owner's 2025-26 list): subject, Asia, SDG and green rankings
                 "sdg", "sustainable development", "impact rating", "greenmetric", "green metric", "subject ranking",
                 "achievement",
                 # "rank" as it is written in Telugu, Hindi, Marathi, Tamil, Kannada, Malayalam and Bengali letters
                 "ర్యాంక", "రాంక", "रैंक", "रँक", "ரேங்க", "ರ್ಯಾಂಕ", "റാങ്ക", "র‍্যাঙ্ক", "র্যাঙ্ক"),
    "accreditation": ("accredit", "nba", "icar", "ugc", "naac", "recogni", "approved", "valid degree",
                      "legit", "fake"),
    "placements": ("placement", "package", "lpa", "salary", "job", "recruit", "compan", "hire", "job offer", "offers",
                   "offer letter",
                   "roi", "return on investment", "worth"),
    "research": ("research", "paper", "publication", "patent", "journal", "phd"),
    "innovation": ("startup", "start-up", "srix", "incubat", "innovation", "entrepreneur"),
    "international": ("international", "abroad", "foreign", "exchange", "collaborat", "partner universit",
                      "2+2", "3+1", "usa", "new zealand", "iep", "america"),
    "campus": ("campus", "club", "sport", "fest", "event", "student life", "facilit", "lab", "green", "warangal"),
    "academics": ("curriculum", "industry", "project", "internship", "teaching", "mentor", "skill"),
    "scholarships": ("scholarship", "concession", "discount", "waiver", "afford", "higher", "expensive", "costly"),
    "about": ("youngest", "history", "established", "founded", "too new", "too young", "new university",
              "founder", "chairman", "who started"),
    # Dec 2026 (beta audit): admission routes and the bus are topics of their own, so a question about them gets
    # their facts and never the university highlights.
    "admission_routes": ("management quota", "management seat", "quota", "entrance", "lateral", "diploma",
                         "polytechnic", "ecet", "refund", "cancel", "withdraw", "direct admission", "donation",
                         "capitation", "eamcet", "eapcet"),
    "transport": ("bus", "buses", "transport", "bus route", "pickup", "pick up", "pick-up", "boarding point",
                  "day scholar", "commute"),
    # 12 Dec 2026 chats: loan questions got invented bank tie-ups; they now get the PM-Vidyalaxmi fact.
    "loans": ("loan", "bank loan", "bank tie", "tie up with bank", "tie-up with bank", "tie ups with bank",
              "tie-ups with bank", "vidyalaxmi", "vidya laxmi", "vidyalakshmi", "vidya lakshmi", "vidhya laxmi",
              "vidhyalaxmi", "vidhya lakshmi", "vidhyalakshmi", "qhei", "collateral", "interest subvention", "emi ",
              # docs/94: financial assistance beyond loans, and the native-script gloss "(loan)"
              "fee reimbursement", "reimbursement", "epass", "e-pass", "e pass", "csis", "pm-usp", "pm usp",
              "interest subsidy", "financial assistance", "government scheme", "govt scheme",
              "government scholarship", "govt scholarship", "karza", "karz "),
}
_PRECISE_ASPECTS = {"admission_routes", "transport"}
_WORD = re.compile(r"[a-z0-9+#.]+")
# A broad question about the university ("why SRU?", "tell me about SRU"): the only kind that gets the strongest
# facts across aspects when it names no aspect. Any other question with no aspect and no matching fact gets none
# (Dec 2026 beta audit: "is there a management quota?", abuse and "Haha" were given rankings and packages).
_BROAD_QUERY = re.compile(
    r"\bwhy\b.{0,40}\b(?:sru|sr\s*u(?:niversity)?|this\s+(?:university|college)|join|choose|study|prefer)\b|"
    r"\b(?:about|overview\s+of|introduce)\s+(?:sru|sr\s*university|the\s+(?:university|college)|your\s+(?:university|college))\b|"
    r"\b(?:is|how\s+is|how\s+good\s+is)\s+(?:sru|sr\s*university)\b(?:\s+(?:good|worth|reputed|a\s+good))?|"
    r"\b(?:highlights?|achievements?|strengths?|special\s+about|unique\s+about|stand\s+out)\b",
    re.IGNORECASE,
)
# "Will you recommend me to join SRU?", "should I join SRU?", "is SRU worth joining?", "is SRU a good choice?":
# the student is deciding whether to join. It is a broad question (the strongest verified facts across aspects),
# answered directly (Dec 2026: it got no facts and a "which programme?" question instead of an answer).
_SRU = r"(?:sru|sr\s*u(?:niversity)?|s\.\s*r\.\s*university|this\s+(?:university|college)|your\s+(?:university|college))"
_JOIN_VERB = (r"(?:join|choose|select|pick|prefer|opt\s+for|go\s+(?:for|to|with)|take\s+admission\s+(?:in|at)|"
              r"get\s+admission\s+(?:in|at)|study\s+(?:at|in))")
_JOIN_DECISION = re.compile(
    r"\b(?:will|would|do|can|could|shall)\s+(?:you|u|ya)\s+(?:recommend|suggest|advise)\s+(?:me\s+)?(?:to\s+)?"
    r"(?:" + _JOIN_VERB + r"\s+)?" + _SRU + r"\b|"
    r"\b(?:recommend|suggest)\s+(?:me\s+)?" + _SRU + r"\b|"
    r"\b(?:should|shall|can|must)\s+i\s+(?:really\s+)?" + _JOIN_VERB + r"\s+" + _SRU + r"\b|"
    r"\b(?:is|was)\s+(?:it\s+)?(?:joining\s+|choosing\s+)?" + _SRU + r"\s+(?:a\s+|the\s+)?(?:good|right|smart|wise|safe|correct|better)\s+"
    r"(?:choice|option|decision|idea|college|university|place|move)\b|"
    r"\b(?:joining|choosing)\s+" + _SRU + r"\s+(?:is\s+)?(?:a\s+)?(?:good|right|wise|smart|correct)\b|"
    r"\bworth\s+(?:it\s+to\s+)?(?:joining|choosing|join|choose)\s+" + _SRU + r"\b|"
    r"\b" + _SRU + r"\s+(?:is\s+)?worth\s+(?:it|joining|choosing)\b",
    re.IGNORECASE,
)


def is_join_decision(question: str, *, standalone: bool = False) -> bool:
    """True for "will you recommend me to join SRU?", "should I join SRU?", "is SRU worth joining?" and the like."""
    q = question or ""
    # "Why should I choose SRU?" asks for reasons, not a yes or no: it stays a plain broad question.
    match = _JOIN_DECISION.fullmatch if standalone else _JOIN_DECISION.search
    return bool(match(q)) and not re.search(r"\bwhy\b", q, re.IGNORECASE)


_DEFENSE_QUERY = re.compile(
    r"\b(?:higher|expensive|costly|worth\s+(?:it|joining|the\s+fee)|other\s+(?:universit|colleg)\w*|"
    r"better\s+than|tier[- ]?[23]|too\s+(?:new|young)|warangal|why\s+not)\b",
    re.IGNORECASE,
)


def _is_active(fact: VerifiedFact, today: Optional[date] = None) -> bool:
    """Usable in an answer: not marked unverified, and within its validity window."""
    if fact.verification_status == "unverified":
        return False
    try:
        return date.fromisoformat(fact.valid_until) >= (today or date.today())
    except ValueError:
        return True


_CLAUSE = re.compile(r"(?<=[.!?])\s+|\n+")
_SMALL = frozenset("the and for with from are has have this that its their can sru university campus students student".split())


def _content(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", (text or "").casefold()) if len(w) > 2 and w not in _SMALL}


def without_expired(text: str, today: Optional[date] = None) -> str:
    """The same passage without the sentences that repeat an expired fact.

    The handbook, its keyword index and the vector index each hold their own copy of a fact. When the university lets a
    fact run out, the copies run out with it: a sentence is dropped when nearly all of its words are the expired fact's
    and it isn't also stated by a fact that is still in force."""
    if not _facts_registry:
        _load_facts()
    ended = [f for f in _facts_registry.values() if f.verification_status != "unverified" and not _is_active(f, today)]
    if not ended or not text:
        return text
    old = [_content(c) for f in ended for c in _CLAUSE.split(f.statement) if len(_content(c)) >= 4]
    current = [_content(f.statement) for f in _facts_registry.values() if _is_active(f, today)]

    def repeats(sentence: str) -> bool:
        words = _content(sentence)
        return len(words) >= 4 and any(len(words & o) >= 0.7 * min(len(words), len(o)) for o in old) and not any(
            len(words & c) >= 0.9 * len(words) for c in current)

    lines = []
    for line in text.split("\n"):
        kept = [s for s in re.split(r"(?<=[.!?])\s+", line) if not repeats(s)]
        if kept and any(_content(s) for s in kept) or not line.strip():
            lines.append(" ".join(kept))
    return "\n".join(lines).strip()


PLACEMENT_PACKAGES = "fact.placements.packages_and_averages"


def reported_campus_rate() -> VerifiedFact | None:
    """The campus placement headline has no stated cohort. Never use it for a programme or batch."""
    fact = get_fact("fact.placements.reported_campus_rate")
    if fact and _is_active(fact) and fact.metadata.get("overview"):
        return fact
    return None


def engineering_average(metadata: dict | None = None) -> str:
    """Use the current engineering range only when both bounds are available."""
    if metadata is None:
        fact = get_fact(PLACEMENT_PACKAGES)
        if not fact or not _is_active(fact):
            return ""
        metadata = fact.metadata or {}
    low, high = metadata.get("average_lpa_min"), metadata.get("average_lpa_max")
    if not isinstance(low, (int, float)) or not isinstance(high, (int, float)) or not 0 < low <= high:
        return ""
    return f"₹{low:g}–{high:g} LPA" if low != high else f"₹{low:g} LPA"


def detect_aspects(question: str) -> List[str]:
    """The aspects a question asks about, in the order they appear."""
    q = f" {(question or '').lower()} "
    found = []
    for aspect, words in ASPECT_WORDS.items():
        # A word counts only where a word starts: "available" and "syllabus" are not "lab", "frankly" is not "rank".
        hits = [re.search(r"(?<![a-z0-9])" + re.escape(w), q) for w in words]
        positions = [m.start() for m in hits if m]
        if positions:
            found.append((min(positions), aspect))
    aspects = [a for _, a in sorted(found)]
    if _DEFENSE_QUERY.search(question or ""):
        for pillar in ("scholarships", "placements", "rankings", "innovation", "research", "accreditation", "campus"):
            if pillar not in aspects:
                aspects.append(pillar)
    return aspects


def retrieve(question: str, k: int = 4, exclude: Iterable[str] = (), aspects: Optional[List[str]] = None,
             today: Optional[date] = None, broad: Optional[bool] = None) -> List[VerifiedFact]:
    """The verified facts that answer this question, best first.

    * only active facts (not unverified, not expired);
    * facts of the aspects asked about come first; a fact merely sharing a word with the question
      (keyword-similar but about something else) is not returned when the question names an aspect;
    * a broad question (`broad`, or "why SRU?" / "about SRU" wording) gets the highest-priority facts, one per
      aspect before any aspect repeats; any other question naming no aspect gets only facts whose tags it
      matches, and none when nothing matches;
    * facts in `exclude` (already told in this conversation) are used only when nothing new is left.
    """
    if not _facts_registry:
        _load_facts()
    asked = aspects if aspects is not None else detect_aspects(question)
    words = set(_WORD.findall((question or "").lower()))
    seen = set(exclude or ())
    pool = [f for f in _facts_registry.values() if _is_active(f, today) and (f.metadata or {}).get("short")]

    def score(f: VerifiedFact) -> float:
        meta = f.metadata or {}
        tags = [t.lower() for t in meta.get("tags", [])]
        # "the" is the THE ranking only when written as the acronym (any sentence has the word "the")
        overlap = sum(1 for t in tags if (t in words and (t != "the" or re.search(r"\bTHE\b", question or "")))
                      or (" " in t and t in (question or "").lower()))
        return overlap * 2 + float(meta.get("priority", 0)) / 10

    if asked:
        ranked = [f for f in pool if (f.metadata or {}).get("aspect") in asked]
        # A policy topic answers the one rule asked about: a management quota question is not given the refund rule.
        precise = [f for f in ranked if f.metadata["aspect"] in _PRECISE_ASPECTS]
        if any(score(f) >= 2 for f in precise):
            ranked = [f for f in ranked if f.metadata["aspect"] not in _PRECISE_ASPECTS or score(f) >= 2]
        ranked.sort(key=lambda f: (asked.index(f.metadata["aspect"]) if len(asked) > 1 else 0, -score(f)))
        if len(asked) > 1:   # interleave the aspects so each one asked about is covered
            by_aspect = {a: [f for f in ranked if f.metadata["aspect"] == a] for a in asked}
            ranked = []
            while any(by_aspect.values()):
                for a in asked:
                    if by_aspect[a]:
                        ranked.append(by_aspect[a].pop(0))
    else:
        if broad is None:
            broad = bool(_BROAD_QUERY.search(question or "")) or is_join_decision(question)
        if not broad:
            pool = [f for f in pool if score(f) >= 2]    # at least one tag of the fact is in the question
        ordered = sorted(pool, key=lambda f: -score(f))
        ranked, used_aspects = [], set()
        for f in ordered:                       # one per aspect first ...
            if f.metadata["aspect"] not in used_aspects:
                ranked.append(f)
                used_aspects.add(f.metadata["aspect"])
        ranked += [f for f in ordered if f not in ranked]   # ... then the rest
    fresh = [f for f in ranked if f.fact_id not in seen]
    # New facts first; when only a few are left, top up with ones already told (at least 3 in all).
    told = [f for f in ranked if f.fact_id in seen]
    want = max(min(3, len(ranked)), len(fresh[:k]))
    return (fresh + told)[:max(want, 1) if fresh else k]


def format_facts_for_prompt(facts: List[VerifiedFact], *, lead_with_rank: bool = True) -> str:
    """Facts for the model, each with its status, so a university-reported claim is attributed."""
    lines = []
    for f in facts:
        label = "verified" if f.verification_status == "verified" else "as stated by SRU - attribute it"
        lines.append(f"- [{f.fact_id} | {label} | source: {f.source}] {f.statement}")
    if lead_with_rank and any(getattr(f.category, "value", f.category) == "rankings" for f in facts):
        lines.append(RANKINGS_RULE)
    return "\n".join(lines)


# 14 Dec 2026 chat: "SR University holds top national and global rankings, including the 91st rank..." turned SRU's
# own description into a claim (AGENTS.md rule 22). Sent with the ranking facts, not in the static prompt.
# 24 Dec 2026: "World University Rankings 2027: 7th ..." was read as 7th in the world, so a national place is never
# written beside the ranking's name or in one sentence with a global band (docs/121).
RANKINGS_RULE = ("RANKINGS: for each ranking write its full name and year, then every result on its own bullet: global (or "
                 "Asia) first, national after it, in this form: 'According to the <ranking name and year>:' (with several "
                 "rankings, each name as a '### ' heading instead) / '- **Global ranking:** <band> worldwide.' "
                 "(an Asian ranking: '- **Asia ranking:** <band> in Asia.') / "
                 "'- **National category ranking:** <place> among <exact category> "
                 "in India, as reported by SR University.' Keep the exact category and 'as reported by SR University' where "
                 "the facts have them. Never put a national place next to the ranking's name or in one sentence with a "
                 "global or Asia band, never put two rankings in one sentence, and never give a place without saying in which "
                 "area and category. A place 'as reported by SR University' is SR University's statement: asked who gave "
                 "it, say that. Asked for a rank within a state or a city, say first: 'I don’t have a rank for SR University within "
                 "<place>.' Give no rank of another university that is not in the facts, and join 'only' or 'first' to nothing "
                 "but what the facts say it of. If the student "
                 "takes a national place for a world rank, correct it first. Give only the rankings the question is about. "
                 "Never sum them up as 'top', 'leading' or 'top national and global' rankings; SRU's own description of "
                 "itself stays attributed ('SRU describes itself as...').")


# Preload on import
_load_facts()
