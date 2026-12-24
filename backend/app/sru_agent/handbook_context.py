"""Contextual query enrichment and hybrid handbook/vector retrieval for the SRU agent."""

import asyncio
import re

from . import ai_guard, conversation, fees, knowledge, tools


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
            r"Other\s+fees\s+and\s+charges|FACT-ID:\s*FEE-001|Undergraduate\s+\(UG\)\s+programs:\s+tuition\s+fee",
            f"{title}\n{text}",
            re.IGNORECASE,
        )
    )


def _filter_fee_passages(items: list[dict], query: str) -> list[dict]:
    """Omit raw tuition schedule chunks when the user did not ask about fees/cost."""
    if not items or tools._EXPLICIT_FEE_ASK.search(query or ""):
        return items
    return [item for item in items if not _is_fee_schedule_passage(item)]


def _handbook_context(query: str) -> str:
    """Handbook passages for this query (and decomposed sub-questions), found by keyword search."""
    sub_questions = conversation.parts(query)[:conversation.MAX_ASKS]
    search_queries = [query]
    if len(sub_questions) > 1:
        search_queries.extend(sub_questions)

    found_by_id = {}
    per_sub_top: list[dict] = []
    for idx, q in enumerate(search_queries):
        try:
            results = _filter_fee_passages(knowledge.search(q, k=4, min_score=1.0), query)
            if idx > 0 and results:
                per_sub_top.extend(results[:1])
            for r in results:
                doc_key = r.get("title", "") + r.get("text", "")[:60]
                if doc_key not in found_by_id or r.get("score", 0) > found_by_id[doc_key].get("score", 0):
                    found_by_id[doc_key] = r
        except Exception:
            continue

    if not found_by_id:
        return ""

    max_passages = min(6, max(3, 2 * len(sub_questions))) if len(sub_questions) > 1 else 3
    picked: list[dict] = []
    seen_keys: set[str] = set()
    for item in per_sub_top + sorted(found_by_id.values(), key=lambda x: x.get("score", 0), reverse=True):
        doc_key = item.get("title", "") + item.get("text", "")[:60]
        if doc_key not in seen_keys:
            seen_keys.add(doc_key)
            picked.append(item)
            if len(picked) >= max_passages:
                break

    sorted_found = ai_guard.screen_passages(picked, "handbook")
    if not sorted_found:
        return ""
    top = max(f.get("score", 0) for f in sorted_found) or 1.0
    parts = [
        _passage_block(f["title"].split(" > ")[-1], f.get("source") or "SR University handbook", _excerpt(f["text"], query))
        for f in sorted_found
        if f.get("score", 0) >= 0.40 * top or len(sub_questions) > 1
    ]
    return "\n\n".join(parts)


def _excerpt(text: str, query: str, limit: int = 550) -> str:
    """Keep a contiguous, attributed window around the strongest matching line, including qualifiers."""
    if len(text) <= limit:
        return text
    tokens = set(knowledge._tokens(query))
    if not tokens:
        return text[:limit]
    prefixes = tuple(t for t in tokens if len(t) >= 3)
    best, start = 0, 0
    for line in re.finditer(r"[^\n]+", text):
        words = set(knowledge._tokens(line.group()))
        # Prefix matching covers abbreviations e.g. gym/gymnasium without expanding the token budget.
        score = sum(1 / (1 + knowledge._doc_freq.get(w, 0)) for w in words
                    if w in tokens or w.startswith(prefixes))
        if score > best:
            best, start = score, line.start()
    if start < limit and text.find("\n", start, limit) != -1:
        return text[:limit]
    first = max(0, min(start, len(text) - limit))
    if first and first < start:
        first = text.rfind("\n", first, start) + 1 or first
    return text[first:first + limit]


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
    """Hybrid RRF retrieval combining BM25 handbook search and ChromaDB vector search."""
    if tools._knowledge_search is None:
        return _handbook_context(query)

    sub_questions = conversation.parts(query)[:conversation.MAX_ASKS]
    search_queries = list(dict.fromkeys([query] + (sub_questions if len(sub_questions) > 1 else [])))

    bm25_per_q: list[list[dict]] = []
    for q in search_queries:
        try:
            bm25_per_q.append(knowledge.search(q, k=4, min_score=1.0))
        except Exception:
            bm25_per_q.append([])
    sem_batches = await asyncio.gather(
        *(tools._knowledge_search(q) for q in search_queries[:4]),
        return_exceptions=True,
    )

    bm25_hits = _filter_fee_passages([item for batch in bm25_per_q for item in batch], query)
    sem_hits = _filter_fee_passages(
        [item for batch in sem_batches if isinstance(batch, list) for item in batch],
        query,
    )

    if not sem_hits and not bm25_hits:
        return ""

    from app.utils.rrf import rrf_fuse, rrf_key

    fused, scores = rrf_fuse(sem_hits, bm25_hits, k=60)

    max_passages = min(6, max(3, 2 * len(sub_questions))) if len(sub_questions) > 1 else 3
    ranked: list[dict] = []
    seen_keys: set[str] = set()

    if len(sub_questions) > 1:
        for idx in range(1, len(search_queries)):
            sem_b = sem_batches[idx] if idx < len(sem_batches) and isinstance(sem_batches[idx], list) else []
            bm_b = bm25_per_q[idx] if idx < len(bm25_per_q) else []
            for item in (sem_b[:1] or bm_b[:1]):
                key = rrf_key(item)
                if key and key not in seen_keys:
                    seen_keys.add(key)
                    ranked.append(fused.get(key, dict(item)))

    for k in sorted(scores.keys(), key=lambda x: scores[x], reverse=True):
        if len(ranked) >= max_passages:
            break
        if k not in seen_keys:
            seen_keys.add(k)
            ranked.append(fused[k])

    ranked = ranked[:max_passages]
    ranked = ai_guard.screen_passages(ranked, "handbook")
    if not ranked:
        return ""
    return "\n\n".join(
        _passage_block((f.get("title") or "SRU Document").split(" > ")[-1],
                       f.get("source") or "SR University knowledge base", _excerpt(f.get("text") or "", query))
        for f in ranked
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
            text = _excerpt(hit["text"], q, limit=420)
            if text in current or ai_guard.passage_is_suspicious(hit.get("title", "")):
                continue
            matches = set(knowledge._tokens(text + " " + hit["title"]))
            if not (matches & missing) or len(matches & terms) < min(2, len(terms)):
                continue
            seen.update(matches)
            extra.append(_passage_block(hit["title"].split(" > ")[-1], hit.get("source") or "SR University handbook", text))
            break
    return "\n\n".join(x for x in [passages, *extra] if x)
