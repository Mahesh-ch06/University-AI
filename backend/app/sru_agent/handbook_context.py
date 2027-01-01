"""Contextual query enrichment and hybrid handbook/vector retrieval for the SRU agent."""

import asyncio
import re

from app.utils.rrf import rrf_merge, same_passage

from . import ai_guard, config, conversation, fees, knowledge, tools


def _has_word(text: str, *words: str) -> bool:
    for w in words:
        if re.search(r"\b" + re.escape(w) + r"\b", text):
            return True
    return False


def _contextual_query(
    message: str,
    history: list | None = None,
    active_topic: str | None = None,
    active_program: str | None = None,
    active_level: str | None = None,
) -> str:
    """Build a search query enriched with conversational context for follow-up questions."""
    low = (message or "").lower().strip()
    # Retrieve the rules and support services together, even on long turns.
    if re.search(r"\b(?:hostels?|residen\w*|campus|girls?|daughter)\b", low) and re.search(
            r"\b(?:safe\w*|secur\w*|supervis\w*|protection)\b", low):
        return message + " hostel security CCTV biometric curfew roll call warden emergency ambulance"
    # Keep each placement figure with its scope. Bare searches can rank the top-recruiter
    # cutoff above the general rule, or return a single school average without its source.
    terms = set(knowledge._tokens(low))
    placement = terms & {"placement", "recruitment", "recruiter", "package", "ctc", "lpa", "hiring"}
    requirements = {"cgpa", "gpa", "backlog", "eligibility", "eligible", "cutoff"}
    averages = {"average", "avg", "typical"}
    follow_up = active_topic == "placements" and terms <= requirements | averages | {
        "minimum", "required", "salary", "pay", "criteria", "then"}
    if placement or follow_up or (terms & averages and terms & {"salary", "pay"}):
        if terms & requirements:
            return message + " general campus placements minimum CGPA active backlogs"
        if terms & averages:
            return message + " current average package graduating engineering disciplines"
    if "internship" in terms and terms & {"compulsory", "mandatory", "required", "necessary", "optional"}:
        # A question about the degree, not about placement figures: the semester plans say where an internship counts.
        return message + " curriculum semester credits full-semester industry internship"
    words = low.split()

    if len(words) > 7 and not re.search(r"\b(?:it|this|that|these|those)\b", low):
        return message

    additions = []
    topic = active_topic
    msg_level = fees.said_study_level(message)
    target_level = msg_level or active_level
    msg_prog = fees.find_program(message or "")
    scoped_prog = msg_prog or (
        active_program
        if (active_program and (not target_level or fees.program_level(active_program) == target_level))
        else None
    )

    is_other_fee_inquiry = bool(
        re.search(
            r"\b(?:other\s+fees?|other\s+academic(?:\s*/\s*university|\s+university)?\s+charges?|other\s+charges?|annual\s+charges?|"
            r"university\s+charges?|additional\s+fees?|additional\s+charges?|enrolment\s+fee|enrollment\s+fee|application\s+form\s+fee|"
            r"specialisation\s+fee|specialization\s+fee|phd\s+fee|"
            r"fees?\s+(?:other\s+than|apart\s+from|besides|excluding|except)\s+(?:sem(?:ester)?\s+fee|tuition(?:\s+fee)?|course\s+fee)|"
            r"(?:other\s+than|apart\s+from|besides|excluding|except)\s+(?:sem(?:ester)?\s+fee|tuition(?:\s+fee)?|course\s+fee))\b",
            low,
        )
    )

    if is_other_fee_inquiry:
        additions.append(
            "Other fees and charges enrolment fee other academic university charges examination fee every semester specialisation fee"
        )
    elif msg_level == "pg" and not msg_prog:
        additions.append("postgraduate PG programmes MBA MCA M.Tech M.Sc eligibility fees scholarship")
    elif msg_level == "ug" and not msg_prog and not _has_word(low, "b.tech", "btech"):
        additions.append("undergraduate UG programmes B.Tech BBA BCA B.Sc B.Com B.Des eligibility fees")
    elif topic == "hostel" or _has_word(low, "hostel", "mess", "curfew", "warden", "ac", "non-ac", "sharing", "double", "table", "bed", "in-time"):
        if not _has_word(low, "hostel", "hostels"):
            additions.append("hostel accommodation")
        if _has_word(low, "double", "table"):
            additions.append("rooms sharing 3-sharing 4-sharing categories")
        if _has_word(low, "mess", "food", "dining", "meal", "included"):
            additions.append("mess dining Mega Dining Hall food included fee")
        if _has_word(low, "ac", "non-ac", "air"):
            additions.append("AC Non-AC room amenities power backup")
        if _has_word(low, "fee", "cost", "annual", "charge", "rent"):
            additions.append("hostel fees per year electricity deposit")
    elif topic == "placements" or _has_word(low, "placement", "package", "guarantee", "guaranteed", "lpa", "jobs"):
        if not _has_word(low, "placement", "placements"):
            additions.append("placements assistance career")
        if _has_word(low, "guarantee", "guaranteed", "98%", "100%"):
            additions.append("100% placement assistance policy readiness CSSP")
    elif (topic in ("btech", "programs") and target_level != "pg" and not (msg_prog and not msg_prog.startswith("btech_"))) or _has_word(low, "btech", "b.tech", "branch", "branches", "stream", "engineering", "ai"):
        if not _has_word(low, "b.tech", "btech", "engineering"):
            additions.append("B.Tech engineering programs branches")
        if _has_word(low, "ai"):
            additions.append("Artificial Intelligence AI CSE AI Robotics")
    elif topic in ("fee", "scholarship") or _has_word(low, "fee", "fees", "scholarship", "scholarships", "waiver", "concession", "eligible", "eligibility", "60%", "85%", "90%"):
        if _has_word(low, "scholarship", "scholarships", "concession", "waiver", "discount"):
            additions.append(
                "merit scholarships qualifying degree PG slabs"
                if target_level == "pg"
                else "merit scholarships fee concessions slabs intermediate cbse jee eapcet"
            )
        if scoped_prog:
            additions.append(str(scoped_prog))
        if _has_word(low, "eligible", "eligibility", "cutoff", "minimum"):
            additions.append("eligibility criteria minimum marks")

    if not additions and re.match(
        r"^\s*(?:yes|yeah|yep|yup|sure|ok(?:ay)?|please|go\s+ahead|tell\s+me|show\s+me|do\s+it)\W*$",
        low,
    ):
        last_bot = ""
        for item in reversed(history or []):
            if item.get("role") in ("assistant", "model") and (item.get("text") or "").strip():
                last_bot = item.get("text") or ""
                break
        if scoped_prog:
            additions.append(str(scoped_prog))
        if re.search(r"\b(?:tuition|fee|fees|scholarship|concession|cost)\b", last_bot, re.I):
            additions.append("annual tuition fee scholarship")
        elif re.search(r"\b(?:eligib|minimum|qualifying|marks)\b", last_bot, re.I):
            additions.append("eligibility criteria minimum marks")

    if additions:
        return message + " " + " ".join(additions)
    return message


def _is_fee_schedule_passage(item: dict) -> bool:
    """True when a retrieved chunk is purely a tuition/fee card table or FEE-001 figure block."""
    title = str(item.get("title") or "")
    text = str(item.get("text") or "")
    return bool(
        re.search(
            r"Tuition\s+Fee\s+Structure|Semester-wise\s+fee|tuition\s+fee\s+per\s+year|"
            r"Other\s+fees\s+and\s+charges|FACT-ID:\s*FEE-001|Undergraduate\s+\(UG\)\s+programs:\s+tuition\s+fee|"
            # the heading rows of these tables: the stored index and a shortened passage can lack the title above them
            r"\|\s*Standard\s+fee\s+per\s+year\s*\||\|\s*Tuition\s*/\s*semester\s*\||\|\s*Component\s*\|\s*Semester\s+1\s*\|",
            f"{title}\n{text}",
            re.IGNORECASE,
        )
    )


def _filter_fee_passages(items: list[dict], query: str) -> list[dict]:
    """Omit raw tuition schedule chunks when the user did not ask about fees/cost."""
    if not items or tools._EXPLICIT_FEE_ASK.search(query or ""):
        return items
    return [item for item in items if not _is_fee_schedule_passage(item)]


def _searches(query: str) -> list[str]:
    """What to look up: the whole question, then each part when it asks several things (all that are answered)."""
    parts = conversation.parts(query)[:conversation.MAX_ASKS]
    return list(dict.fromkeys([query, *(parts if len(parts) > 1 else [])]))


def _evidence(batches: list[list[dict]], query: str) -> list[dict]:
    """The passages the model reads, best first. `batches` has one ranked list per search, the whole question's first.

    The best passage of every part comes before the rest, and a passage found twice is taken once.
    """
    batches = [_filter_fee_passages(batch, query) for batch in batches]
    merged = rrf_merge(*batches, limit=sum(map(len, batches)))
    firsts = [next((m for m in merged if same_passage(m, batch[0])), batch[0]) for batch in batches[1:] if batch]
    most = config.AGENT_PASSAGES if len(batches) == 1 else max(config.AGENT_PASSAGES, min(8, 2 * (len(batches) - 1)))
    picked: list[dict] = []
    for item in [*firsts, *merged]:
        if len(picked) < most and not any(item is known or same_passage(item, known) for known in picked):
            picked.append(item)
    return ai_guard.screen_passages(picked, "handbook")


def _handbook_context(query: str) -> str:
    """Handbook passages for this query (and decomposed sub-questions), found by keyword search."""
    batches = []
    for q in _searches(query):
        try:
            batches.append(knowledge.search(q, k=6, min_score=1.0))
        except Exception:
            batches.append([])
    found = _evidence(batches, query)
    top = max((f.get("score", 0) for f in found), default=0) or 1.0
    return "\n\n".join(
        _passage_block(f["title"].split(" > ")[-1], f.get("source") or "SR University handbook", _excerpt(f["text"], query))
        for f in found
        if f.get("score", 0) >= 0.40 * top or len(batches) > 1
    )


def _excerpt(text: str, query: str) -> str:
    return knowledge.excerpt(text, query)


def recover_passage(query: str, passages: str, resolved: str = "") -> str:
    """At most one local lookup for missing concepts. Keep the existing budget and source IDs."""
    target = (resolved or query)[:300]
    if not target or _is_fee_schedule_passage({"text": target}):
        return passages
    words = set(knowledge._tokens(target))
    seen = set(knowledge._tokens(passages))
    missing = [w for w in sorted(words - seen) if len(w) >= 4 and w in knowledge._doc_freq and not w.isdigit()]
    if passages and not missing:
        return passages
    if not passages and not resolved:
        return passages
    anchors = [w for w in sorted(words & seen) if len(w) > 2 and not w.isdigit()]
    search = " ".join(missing[:5] + anchors[:2]) if passages else target
    results = _filter_fee_passages(knowledge.search(search, k=4, min_score=1.0), query)
    blocks = passages.split("\n\n[") if passages else []
    screened = ai_guard.screen_passages(results, "handbook")
    # An explicit limitation from the same document is stronger than a second overview.
    screened.sort(key=lambda h: not ((h.get("source") or "") in passages and
                  re.search(r"not stated|not covered|limitations?|exceptions?", h.get("title", ""), re.I)))
    for hit in screened:
        excerpt = _excerpt(hit["text"], search)
        matched = set(knowledge._tokens(excerpt))
        if passages and (not matched.intersection(missing) or not (matched & (words & seen) or (hit.get("source") and hit["source"] in passages))):
            continue
        if excerpt in passages:
            continue
        found = _passage_block(hit["title"].split(" > ")[-1], hit.get("source") or "SR University handbook", excerpt)
        # No extra model request. At most one secondary passage, replacing the lowest ranked of three.
        return "\n\n".join(p for p in ("\n\n[".join(blocks[:2]), found) if p)
    return passages


def _passage_block(title: str, source: str, text: str) -> str:
    """One passage for the model, with its id (citations.py): '[title | source: ... | id: Pa3f1]' then the text."""
    from .citations import passage_id
    return f"[{title} | source: {source} | id: {passage_id(title, text)}]\n{text}"


async def _hybrid_handbook_context(query: str) -> str:
    """The passages for a question and each of its parts, from the handbook's words and the index's meaning.

    The search service has already mixed both kinds (agent_knowledge_service). They used to be mixed with the keyword
    hits once more, which left no place for a passage that only the meaning search had found, such as an uploaded document.
    """
    if tools._knowledge_search is None:
        return _handbook_context(query)
    queries = _searches(query)
    found = await asyncio.gather(*(tools._knowledge_search(q) for q in queries), return_exceptions=True)
    batches = []
    for q, hits in zip(queries, found):
        if not isinstance(hits, list) or not hits:            # the service failed or found nothing: the handbook alone
            try:
                hits = knowledge.search(q, k=6, min_score=1.0)
            except Exception:
                hits = []
        batches.append(hits)
    return "\n\n".join(
        _passage_block((f.get("title") or "SRU Document").split(" > ")[-1],
                       f.get("source") or "SR University knowledge base", _excerpt(f.get("text") or "", query))
        for f in _evidence(batches, query)
    )


def recover_for_turn(message, passages, plan, turn):
    """Recover missing evidence for narrow or independent asks without another embedding call.

    Plan text selects local documents only. Keep all the original evidence and
    source IDs. Never look up a raw fee table to fill a gap about policy.
    """
    from . import card_budget, guidance
    from .lingo.normalize import understood
    needs = []
    if guidance.international(message):
        needs.append("IEP 3+1 2+2 pathways partner years" if not guidance.transfer_risk(message)
                     else "IEP brochure not stated credits transfer visa requirements")
    if re.search(r"\b(?:gym|fitness)\b", message, re.I) and re.search(r"\bhostels?\b", message, re.I):
        needs.append("hostel accommodation recreational spaces fitness gymnasium")
    if plan and plan.resolved:
        needs.append(plan.resolved)
    if plan and len(plan.asks) + len(plan.additional) > 1:
        needs.extend(a["ask"] for a in plan.asks)
        needs.extend(plan.additional)
    elif turn.multi:
        needs.extend(understood(part) for part in turn.asks[:6])
    elif turn.repeat or card_budget.focused(message) or knowledge.rare_words(message) - set(knowledge._tokens(passages)):
        # "What is IEP?" in a chat about placements: the search was widened with that topic and found only placements.
        needs.append(message)
    if not needs:
        return passages
    extra = []
    seen = set(knowledge._tokens(passages))
    for q in dict.fromkeys(needs):
        if len(extra) >= 2:
            break
        if not q or ai_guard.passage_is_suspicious(q):
            continue
        if _is_fee_schedule_passage({"text": q}):
            continue
        terms = {w for w in knowledge._tokens(q[:240]) if not w.isdigit() and len(w) >= 3}
        current = "\n".join([passages, *extra])
        missing = terms - seen
        if not missing:
            continue
        hits = _filter_fee_passages(knowledge.search(q[:240], k=4, min_score=1.0), message)
        for hit in ai_guard.screen_passages(hits, "handbook"):
            text = _excerpt(hit["text"], q)
            if any(same_passage({"text": text}, {"text": block.partition("]\n")[2]})
                   for block in re.split(r"\n\n(?=\[)", current)) or ai_guard.passage_is_suspicious(hit.get("title", "")):
                continue
            matches = set(knowledge._tokens(text + " " + hit["title"]))
            if not (matches & missing) or len(matches & terms) < min(2, len(terms)):
                continue
            seen.update(matches)
            extra.append(_passage_block(hit["title"].split(" > ")[-1], hit.get("source") or "SR University handbook", text))
            break
    return "\n\n".join(x for x in [passages, *extra] if x)
