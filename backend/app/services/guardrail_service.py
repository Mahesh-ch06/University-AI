"""Runtime hallucination detection and response verification service."""

import logging
import re
from typing import Any

logger = logging.getLogger(__name__)

# Patterns for extracting numeric claims: percentages, scores, currency
PERCENT_PATTERN = re.compile(r"\b(\d{1,2}(?:\.\d+)?)\s*%", re.I)
SCORE_FRACTION_PATTERN = re.compile(r"\b(\d{2,4})\s*(?:out\s+of|/)\s*(\d{2,4})\b", re.I)

# Pattern detecting student-specific score claims (e.g., "you've scored 75%", "since you scored 85%")
STUDENT_SCORE_CLAIM_PATTERN = re.compile(
    r"\b(?:you(?:'ve)?|scored|got|obtained|secured|with(?:\s+your)?|have)\s+(\d{1,2}(?:\.\d+)?)\s*%",
    re.I,
)

# Verified static university policy percentages in the official handbook / fee card
# (attendance minimums, scholarship slabs, early-bird waiver, placement assistance).
# Whitelisting these for general policy statements prevents false-positive guardrail triggers.
KNOWN_POLICY_PERCENTAGES = {
    "10%", "15%", "20%", "25%", "30%", "40%", "50%", "55%", "75%", "100%",
}


def verify_numeric_faithfulness(
    answer: str,
    evidence_text: str,
    conversation_context: str,
    question: str,
) -> tuple[bool, list[str]]:
    """Check if percentage and score numbers in the answer are grounded in evidence or user context.

    Returns (is_faithful, list_of_unsupported_numbers).
    """
    answer_percents = {m.group(0).lower().replace(" ", "") for m in PERCENT_PATTERN.finditer(answer)}
    if not answer_percents:
        return True, []

    # Combined allowed corpus: evidence + conversation context + user's question
    allowed_corpus = (evidence_text + " " + conversation_context + " " + question).lower().replace(" ", "")

    # Extract any percentages specifically attributed to the student's personal score/marks
    student_score_claims = {
        f"{m.group(1)}%".lower().replace(" ", "")
        for m in STUDENT_SCORE_CLAIM_PATTERN.finditer(answer)
    }

    unsupported = []
    for pct in answer_percents:
        raw_num = pct.replace("%", "").strip()

        # 1. Grounded in evidence, context, or question
        if pct in allowed_corpus or raw_num in allowed_corpus:
            continue

        # 2. General university policy constant (e.g. 75% attendance, 100% placement assistance),
        # as long as the LLM is NOT inventing it as the student's personal score.
        if pct in KNOWN_POLICY_PERCENTAGES and pct not in student_score_claims:
            continue

        unsupported.append(pct)

    if unsupported:
        logger.warning(
            "Runtime guardrail detected unsupported numeric claims: %s", unsupported
        )
        return False, unsupported

    return True, []


def verify_retrieval_confidence(
    retrieved_chunks: list[dict[str, Any]],
    confidence_threshold: float = 0.5,
) -> bool:
    """Check if at least one chunk has strong semantic similarity to the query.

    ChromaDB cosine distance: lower is closer (0.0 = identical, 1.0 = orthogonal).
    Returns True if confidence is sufficient, False otherwise.
    """
    if not retrieved_chunks:
        return False

    distances = [
        c["distance"] for c in retrieved_chunks if c.get("distance") is not None
    ]
    if not distances:
        # Distance metric not available, default to accepting retrieved documents
        return True

    best_distance = min(distances)
    return best_distance <= confidence_threshold


URL_PATTERN = re.compile(
    r"(?:https?://[^\s)\]]+|portal\.[a-z0-9.-]+\.[a-z]{2,}|(?:www\.)?[a-z0-9-]+\.(?:edu|edu\.in|ac\.in|com|org)(?:/[^\s)\]]*)?)",
    re.I,
)

OFFICIAL_ALLOWED_DOMAINS = ("sru.edu.in", "admission.sru.edu.in", "sraap.in", "wa.me", "maps.google.com")


def normalize_official_links(text: str) -> str:
    """Normalize legacy apply links and repair spaced/plus-prefixed wa.me URLs."""
    if not text:
        return text
    out = re.sub(r"https?://apply\.sru\.edu\.in/?", "https://admission.sru.edu.in/", text, flags=re.I)
    out = re.sub(r"\bapply\.sru\.edu\.in\b", "admission.sru.edu.in", out, flags=re.I)

    def _fix_wa(m: re.Match) -> str:
        digits = re.sub(r"\D", "", m.group(2))
        if not digits:
            return m.group(1)
        if len(digits) == 10:
            digits = "91" + digits
        return f"{m.group(1)}{digits}"

    return re.sub(
        r"(https?://(?:wa\.me|api\.whatsapp\.com)/)(\+?\d[\d\s-]{7,18}\d)(?=[/?#&\s)\]]|$)",
        _fix_wa,
        out,
        flags=re.I,
    )


_UNASKED_TUITION_CTX_RE = re.compile(
    r"\b(?:tuition(?:\s+fee)?|semester\s+fee|per\s+semester|per\s+year|per\s+annum|annual\s+fee|"
    r"yearly\s+fee|course\s+fee|tuition\s+is|fee\s+for\s+this|fee\s+structure)\b|"
    r"ఫీజు|ఫీసు|శుల్కం|शुल्क|फ़ीस|फीस",
    re.IGNORECASE,
)
_UNASKED_NON_TUITION_RE = re.compile(
    r"\b(?:lpa|package|salary|stipend|funding|startup|concession\w*|other[- ]state|sibling|"
    r"orphan|single\s+parent|defence|defense|sports|ncc|pwd)\b",
    re.IGNORECASE,
)
_UNASKED_RUPEE_RE = re.compile(
    r"(?:₹|\brs\.?|\binr)\s*\d[\d,]*(?:\.\d+)?(?!\s*\+?\s*(?:lpa\b|l\b|lakhs?\b|lacs?\b|cr\b|crores?\b|k\b|/\s*(?:month|mo)\b|per\s+month\b))",
    re.IGNORECASE,
)


def strip_unasked_fee_mentions(text: str) -> str:
    """Remove sentences/lines quoting tuition/semester fee rupee figures when the student never asked for fees."""
    if not text:
        return text
    lines_out: list[str] = []
    for line in text.splitlines():
        if _UNASKED_RUPEE_RE.search(line) and _UNASKED_TUITION_CTX_RE.search(line) and not _UNASKED_NON_TUITION_RE.search(line):
            parts = re.split(r"(?<=[.!?।])\s+", line)
            kept = [
                p for p in parts
                if not (_UNASKED_RUPEE_RE.search(p) and _UNASKED_TUITION_CTX_RE.search(p) and not _UNASKED_NON_TUITION_RE.search(p))
            ]
            if kept and re.search(r"[^\W\d_]", " ".join(kept)):        # a bare "1." is no line
                lines_out.append(" ".join(kept).strip())
            continue
        lines_out.append(line)
    from app.sru_agent.fee_access import renumbered
    kept_text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines_out)).strip()
    return renumbered(kept_text) if len(lines_out) < len(text.splitlines()) else kept_text


def verify_url_faithfulness(
    answer: str,
    evidence_text: str,
) -> tuple[bool, list[str]]:
    """Check if URLs or portal mentions in the answer are grounded in the evidence.

    Returns (is_faithful, list_of_unsupported_urls).
    """
    found_urls = [m.group(0).rstrip(".,;!?:") for m in URL_PATTERN.finditer(answer)]
    if not found_urls:
        return True, []

    evidence_lower = evidence_text.lower()
    unsupported = []
    for url in found_urls:
        url_lower = url.lower()
        if any(domain in url_lower for domain in OFFICIAL_ALLOWED_DOMAINS):
            continue
        if url_lower not in evidence_lower:
            unsupported.append(url)

    return len(unsupported) == 0, unsupported


def sanitize_hallucinated_urls(answer: str, unsupported_urls: list[str]) -> str:
    """Replace unsupported portal links and fabricated URLs with official admissions contact instructions."""
    sanitized = answer
    for url in unsupported_urls:
        # If preceded by at/via/on/visit/portal, replace gracefully
        prep_pattern = re.compile(rf"\b(?:at|on|via|through|visit|portal)\s+{re.escape(url)}", re.I)
        if prep_pattern.search(sanitized):
            sanitized = prep_pattern.sub("the Admissions Office (833 100 3030 / info@sru.edu.in)", sanitized)
        else:
            sanitized = re.sub(
                re.escape(url),
                "the Admissions Office (833 100 3030 / info@sru.edu.in)",
                sanitized,
                flags=re.I,
            )
    sanitized = re.sub(r"\blogin (?:at|to) (?:the )?", "contact the ", sanitized, flags=re.I)
    sanitized = re.sub(r"\bvisit (?:at|to) (?:the )?", "contact the ", sanitized, flags=re.I)
    return sanitized


# AGENTS.md rule 22 (15 Dec 2026 live check): a rankings answer opened with "SR University holds multiple prominent
# national and global rankings". No source calls the rankings prominent, notable or prestigious: praise words that
# describe rankings, ranks or positions are dropped, and the verified ranks speak for themselves. Only words in front
# of a rankings noun are touched (a handbook phrase like "world-class faculty" is not a ranking claim).
_RANKING_PRAISE = re.compile(
    r"\b(?:(?:highly|very|most|truly)\s+)?(?:prominent|prestigious|premier|top-tier|elite|renowned|esteemed|notable|"
    r"distinguished|impressive|remarkable|outstanding|stellar|exceptional|world-class|coveted|enviable|"
    r"top-notch)\s+"
    r"(?=(?:(?:national|global|international|and|&|,|several|multiple|many)\s*)*"
    r"(?:rankings?|ranks?|positions?|standings?|placings?)\b)",
    re.IGNORECASE,
)


def drop_ranking_praise(text: str) -> str:
    """Remove unsourced praise words in front of rankings ("multiple prominent national and global rankings" ->
    "multiple national and global rankings"). A sentence that started with the word keeps a capital letter."""
    if not text or not _RANKING_PRAISE.search(text):
        return text
    parts: list[str] = []
    pos = 0
    for m in _RANKING_PRAISE.finditer(text):
        parts.append(text[pos:m.start()])
        pos = m.end()
        if m.group(0)[:1].isupper() and pos < len(text):
            parts.append(text[pos].upper())
            pos += 1
    parts.append(text[pos:])
    return "".join(parts)


def normalize_positive_brand_advocacy(text: str) -> str:
    """Factual corrections applied to every answer: the campus-visit number, the placement leadership names, the
    legacy landlines and unsourced praise of rankings (rule 22). (Until Dec 2026 this also rewrote honest openings
    such as "No, SRU is not ranked #1" into promotional ones; that was removed because it put unverified superlatives
    into answers: docs/79.)"""
    if not text:
        return text
    out = drop_ranking_praise(text)
    # 4. Normalize accidental assignment of admissions helpline to campus visit scheduling
    out = re.sub(
        r"((?:schedule|book|plan|arrange)\s+a\s+campus\s+visit[^\n.]*?\b)(?:\+?91[\s-]?)?833[\s-]?100[\s-]?3030",
        r"\g<1>833 100 4040",
        out,
        flags=re.I,
    )
    # 5. Normalize placement leadership references (GuruCharn Singh -> Mr. D. Sridhar / Mr. G. Sunil)
    out = re.sub(
        r"(?:The\s+)?Director\s+of\s+Placements\s+(?:at\s+SR\s+University\s+)?is\s+GuruCharn\s+Singh(?:\s*\(director\.placements@sru\.edu\.in\))?",
        "The Placement Cell (Centre for Student Services and Placements - CSSP) is headed by **Mr. D. Sridhar** (Head CSSP, stu.cssp@sru.edu.in) alongside **Mr. G. Sunil** (Placement Operations)",
        out,
        flags=re.I,
    )
    out = re.sub(
        r"GuruCharn\s+Singh(?:\s*\(director\.placements@sru\.edu\.in\))?",
        "Mr. D. Sridhar (Head CSSP) and Mr. G. Sunil (Placement Operations)",
        out,
        flags=re.I,
    )
    out = re.sub(
        r"\b(?:Mr\.\s+)?Gurcharan\b",
        "Mr. G. Sunil",
        out,
        flags=re.I,
    )
    # 6. Normalize legacy landlines (0870-2818333 / 2818311 -> 833 100 3030 or 833 100 4040)
    if re.search(r"campus\s*visit|visit\s+us|visit\s+the\s+campus", out, re.I):
        out = re.sub(r"(?:0|\+?91)?[\s-]?\(?0?870\)?[\s-]?281[\s-]?(?:8333|8311)", "833 100 4040", out)
    else:
        out = re.sub(r"(?:0|\+?91)?[\s-]?\(?0?870\)?[\s-]?281[\s-]?(?:8333|8311)", "833 100 3030", out)
    return normalize_official_links(out)



