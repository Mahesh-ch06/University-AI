"""Find the requested subjects before selecting workflows or retrieving evidence.

A closed list of *whole subjects* can be answered directly from audited facts.
Anything more specific retains the original wording for model-first retrieval.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from . import fact_service
from .policy_models import VerifiedFact
from .followups import topic_of

# Discourse markers introduce a question. A first-person introduction can precede
# it, but a second question, constraint or request must never be discarded.
_INTRO = re.compile(r"^(?:hi[, ]+|hello[, ]+)?(?:i['’]m|i am|we are) (?:new|curious|interested)\b[^?!.;]*[.!]\s+", re.I)
_INFO = re.compile(
    r"^(?:please\s+)?(?:(?:can|could|would) you (?:please )?)?"
    r"(?:tell me (?:more )?about|describe|explain|give me (?:an? )?overview of|"
    r"i(?:['’]d like| want) to (?:know|learn) about|what about|what (?:is|are)|what['’]s)\s+", re.I)
_QUESTION = re.compile(r"^(?:what|when|where|who|which|why|how|is|are|does|do|will|can i|could i)\b", re.I)
# Separate requests, including a transaction following a shared question.
_CLAUSE = re.compile(
    r"(?:[?!;]\s*|(?<=\.)\s+(?=(?:can|could|what|how|who|which|please|tell|i |do |is |are |where|when|book|schedule|call)\b)|(?:,\s*|\s+(?:and|then|also)\s+)(?:and\s+)?(?:then\s+|also\s+)?"
    r"(?=(?:please\s+)?(?:call me|book (?:a|my|the)|schedule (?:a|my|the)|calculate my|"
    r"check my eligibility|what (?:is|are)|who (?:is|are)|how (?:can|do)|tell me about)\b))", re.I)
_ACTION = re.compile(
    r"^(?:(?:and|then|also|please|can you|could you|would you|i want to|i['’]d like to)\s+)*"
    r"(?:(?:call|ring|contact|phone) (?:me|us)|(?:ask|have) .{0,30} (?:to )?(?:call|ring) me|"
    r"(?:request|arrange|i (?:need|want)) (?:a |an )?(?:callback|call back)|book\b|schedule\b|plan (?:a|my) (?:campus )?visit|"
    r"calculate my|check my eligibility|talk to|connect me|cancel\b|update my|share my)", re.I)
_LIST = re.compile(r"\s*(?:,\s*(?:and\s+)?|\s+(?:and|as well as|plus)\s+|\s+&\s+)\s*", re.I)
_TAIL = re.compile(r"(?:,\s*(?:and\s+)?[a-z]?|\s+(?:and|or)(?:\s+[a-z])?|\s*…|\.{3})\s*$", re.I)


@dataclass(frozen=True)
class QuestionPlan:
    parts: tuple[str, ...]
    actions: tuple[str, ...]
    facts: tuple[VerifiedFact, ...]
    explicit_question: bool
    informational: bool
    unfinished: bool

    def overview(self) -> tuple[str, list[str], list[dict]]:
        sections = [f"**{f.metadata['title']}**\n{f.statement}" for f in self.facts]
        chips = [*self.actions, *(f.metadata["followup"] for f in self.facts)]
        if self.unfinished:
            sections.append("Your last thought looks cut off. What else did you want to know?")
        if self.actions:
            sections.append("When you're ready, choose the next step below.")
        sources = [{"document_id": f.fact_id, "title": f.metadata["title"], "page_url": f.source}
                   for f in self.facts]
        return "\n\n".join(sections), chips[:4], sources


def analyze(message: str) -> QuestionPlan:
    text = message.strip()
    intro = _INTRO.match(text)
    if intro and text[intro.end():].strip() and not re.search(r"\b(?:but|need|book|schedule|call|want|only|except)\b|\d", intro[0], re.I):
        text = text[intro.end():]
    tail = _TAIL.search(text)
    if tail:
        text = text[:tail.start()]
    index = fact_service.overview_index()
    parts, actions, facts = [], [], {}
    inquiry = False
    complete = True
    for clause in filter(None, (s.strip(" .,") for s in _CLAUSE.split(text))):
        if _ACTION.match(clause):
            actions.append(clause)
            continue
        heading = _INFO.match(clause)
        inquiry |= bool(heading or _QUESTION.match(clause))
        body = clause[heading.end():] if heading else clause
        body = re.sub(r"\s+(?:like|at (?:sru|sr university))$", "", body, flags=re.I)
        subjects = _LIST.split(body)
        hits = [index.get(re.sub(r"^(?:the|your)\s+", "", s.lower())) for s in subjects]
        if all(hits):
            parts.extend(subjects)
            for fact in hits:
                facts[fact.fact_id] = fact
        else:
            # Keep qualifiers, degree names and unknown subjects in the original clause.
            topics = [topic_of(s) for s in subjects]
            if len(set(topics)) > 1 and "default" not in topics:
                parts.extend(subjects)
            else:
                parts.append(clause)
            complete = False
    return QuestionPlan(tuple(parts), tuple(actions), tuple(facts.values()) if complete else (),
                        inquiry, bool(parts) and (inquiry or complete), bool(tail))
