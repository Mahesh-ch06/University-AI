"""Search the SR University handbook WITHOUT calling any AI service.

Why this exists: the vector search needs one Gemini "embedding" call for every question and one
per chunk when the server starts with an empty index. On the free Gemini tier that quota runs out,
the index stays empty, and the agent answers without the handbook. This module reads the handbook
files straight from disk and ranks passages with BM25 (plain keyword scoring), so the agent always
has its knowledge: on a cold start, in a brand-new chat, and when the AI quota is used up.

    from app.sru_agent import knowledge
    knowledge.search("hostel in-time for first years")  ->  [{"title", "text", "source", "score"}, ...]

To add knowledge: put a .md file in backend/data/handbook/ and restart (or call knowledge.reload()).
"""
import difflib
import functools
import math
import os
import re
from pathlib import Path

from . import config

_STOP = frozenset("""
a an the is are was were be been am do does did of in on at to for from with by as and or but if
then so it its this that these those there here i me my we our you your he she they them his her
what which who whom whose when where why how can could would should will shall may might must
tell know want need please pls give get show about any some all also just very much many more
sr sru university campus student students have has had not no yes
""".split())

# Words students use -> words the handbook uses. Applied to the QUESTION only.
_SYNONYMS = {
    "visa": ["transfer", "credits"],
    "fees": ["fee"], "fess": ["fee"], "cost": ["fee", "tuition"], "price": ["fee"], "tuition": ["fee"],
    "scholarships": ["scholarship"], "scholorship": ["scholarship"], "concession": ["scholarship", "concessions"],
    "discount": ["scholarship"], "waiver": ["scholarship"],
    "eamcet": ["eapcet"], "emcet": ["eapcet"], "emact": ["eapcet"], "eamect": ["eapcet"],
    "curfew": ["in-time", "intime", "timings", "hostel"], "intime": ["in-time", "hostel"],
    "hostel": ["hostels", "accommodation", "residential", "living", "rooms", "amenities", "mess", "warden", "curfew"],
    "hostels": ["hostel", "accommodation", "residential", "living", "rooms"],
    "timing": ["timings"], "outing": ["hostel", "outings"],
    "placements": ["placement", "package", "lpa"], "placement": ["package", "lpa", "recruiters"],
    "package": ["lpa", "placement"], "salary": ["lpa", "package", "placement"], "job": ["placement"],
    "jobs": ["placement"], "companies": ["recruiters", "placement"], "recruiters": ["placement"],
    "owner": ["chancellor", "founder", "society"], "founder": ["chancellor", "society", "established"],
    "chairman": ["chancellor"], "vc": ["vice", "chancellor"], "head": ["chancellor"],
    "bus": ["transport"], "buses": ["transport"], "transportation": ["transport"],
    "big": ["acres", "area"], "size": ["acres", "area"], "large": ["acres", "area"],
    "area": ["acres"], "spread": ["acres"], "acre": ["acres"],
    "ragging": ["anti-ragging", "discipline"], "safe": ["security", "safety"], "safety": ["security"],
    "food": ["dining", "mess"], "mess": ["dining"],
    "documents": ["certificates", "document"], "docs": ["certificates", "documents"],
    "certificates": ["documents"], "location": ["warangal", "ananthasagar", "address"],
    "address": ["warangal", "ananthasagar"], "located": ["warangal", "ananthasagar"],
    "ranking": ["nirf", "rank", "qs", "the", "icar"], "rankings": ["nirf", "rank", "qs", "the", "icar"], "rank": ["nirf", "ranking"],
    "best": ["ranking", "nirf", "the", "qs", "icar", "strengths"],
    "better": ["ranking", "nirf", "the", "qs", "strengths", "placements"],
    "compare": ["ranking", "nirf", "the", "qs", "strengths", "placements"],
    "vs": ["ranking", "nirf", "the", "qs", "strengths", "placements"],
    "tier": ["ranking", "nirf", "nba", "naac", "accreditation"],
    "tier3": ["ranking", "nirf", "nba", "naac", "accreditation"],
    "bad": ["ranking", "nirf", "strengths", "placements", "nba"],
    "worst": ["ranking", "nirf", "strengths", "placements", "nba"],
    "accreditation": ["nba", "naac", "ugc", "icar"], "approved": ["ugc", "aicte"], "valid": ["ugc", "recognised"],
    "recognised": ["ugc"], "recognized": ["ugc", "recognised"], "fake": ["ugc", "recognised"],
    "attendance": ["detention", "condonation"], "backlog": ["supplementary", "examination"],
    "exam": ["examination"], "exams": ["examination"], "grading": ["cgpa", "grade"],
    "phd": ["ph.d", "doctoral", "research"], "abroad": ["international", "iep"], "foreign": ["international"],
    "gym": ["gymnasium", "sports", "fitness"], "library": ["library"], "wifi": ["wi-fi"], "laundry": ["laundry"],
    "refund": ["refund", "withdrawal"], "cancel": ["refund", "withdrawal"], "loan": ["loan", "bank"],
    "branches": ["programs", "b.tech"], "courses": ["programs"], "course": ["program"],
    "cse": ["computer", "science"], "aiml": ["ai", "ml"], "eligibility": ["eligible", "minimum"],
    "cutoff": ["minimum", "eligibility"], "apply": ["application", "admission"], "admission": ["admissions"],
    "startup": ["srix", "incubation"], "incubator": ["srix"], "clubs": ["club", "student"],
    "girls": ["girls", "women"], "boys": ["boys"], "ac": ["ac"], "room": ["sharing", "hostel"],
    "mtech": ["m.tech"], "btech": ["b.tech"], "bsc": ["b.sc"], "msc": ["m.sc"], "bcom": ["b.com"],
    "bdes": ["b.des"], "degree": ["ugc", "recognised", "2(f)"], "runs": ["chancellor", "society"],
    "own": ["chancellor", "society", "sponsoring"], "owns": ["chancellor", "society", "sponsoring"],
    "management": ["chancellor", "society", "leadership"], "principal": ["vice-chancellor", "registrar"],
    "dean": ["leadership"], "process": ["apply", "register", "admission"], "steps": ["apply", "register"],
    "lab": ["labs", "laboratory", "laboratories", "research", "centre", "center", "facilities", "studios"],
    "labs": ["lab", "laboratory", "laboratories", "research", "centres", "centers", "facilities", "studios"],
    "laboratory": ["lab", "labs", "laboratories", "research", "facilities"],
    "laboratories": ["lab", "labs", "laboratory", "research", "facilities"],
    "research": ["centre", "center", "centers", "centres", "lab", "labs"],
    "double": ["sharing", "room", "hostel", "accommodation"],
    "table": ["sharing", "room", "bed"],
    "triple": ["sharing", "3-sharing", "room"],
    "quad": ["sharing", "4-sharing", "room"],
    "included": ["fee", "mess", "dining", "hostel"],
    "guaranteed": ["assistance", "placement", "policy"],
    "guarantee": ["assistance", "placement", "policy"],
}
_WORD = re.compile(r"[a-z0-9]+(?:[.\-][a-z0-9]+)*")

_chunks: list = []        # [{"title", "text", "source", "tokens": {term: count}, "length": int}]
_doc_freq: dict = {}
_avg_len = 1.0
# Each term maps to its matching passages and precomputed BM25 contribution.
_postings: dict[str, list[tuple[int, float]]] = {}
_loaded_from = None


def _handbook_dir():
    here = Path(__file__).resolve()
    candidates = [os.getenv("SRU_HANDBOOK_DIR"), here.parents[2] / "data" / "handbook",
                  here.parents[3] / "data" / "handbook", Path.cwd() / "data" / "handbook",
                  Path.cwd() / "backend" / "data" / "handbook"]
    for c in candidates:
        if c and Path(c).is_dir():
            return Path(c)
    return None


def _stem(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _tokens(text: str) -> list:
    out = []
    for word in _WORD.findall(text.lower()):
        for part in {word, *re.split(r"[.\-]", word)}:
            if part and part not in _STOP and (len(part) > 1 or part.isdigit()):
                out.append(_stem(part))
    return out


def _split(md: str, source: str) -> list:
    """Cut a markdown file into passages of one topic each, remembering the headings above them."""
    chunks, path, buf = [], [], []

    def flush():
        text = "\n".join(buf).strip()
        buf.clear()
        if len(text) < 40:
            return
        title = " > ".join(p for p in path if p)
        # long sections: cut at blank lines / fact bullets so one passage stays readable
        parts, current = [], ""
        for block in re.split(r"\n\s*\n|\n(?=- \*\*\[FACT-ID)", text):
            if current and len(current) + len(block) > 1500:
                parts.append(current)
                current = ""
            current = (current + "\n\n" + block).strip()
        if current:
            parts.append(current)
        for part in parts:
            if len(part) <= 1800:
                chunks.append({"title": title, "text": part, "source": source})
                continue
            # one very long bullet (a "fact" with many sub-points): cut at its sub-bullets and keep
            # the first line (the fact's label) on every piece
            lines = part.split("\n")
            head, piece = lines[0], ""
            for line in lines[1:]:
                if piece and len(piece) + len(line) > 1100 and re.match(r"^\s{0,4}[-*] ", line):
                    chunks.append({"title": title, "text": head + "\n" + piece.rstrip(), "source": source})
                    piece = ""
                piece += line + "\n"
            if piece.strip():
                chunks.append({"title": title, "text": head + "\n" + piece.rstrip(), "source": source})

    for line in md.splitlines():
        m = re.match(r"^(#{1,4})\s+(.*)", line)
        if m:
            flush()
            level = len(m.group(1))
            path[:] = path[:level - 1] + [""] * max(0, level - 1 - len(path)) + [m.group(2).strip(" #*")]
        elif not line.startswith("---") or buf:
            buf.append(line)
    flush()
    return chunks


# The archived handbook and its vector index predate the December 19 correction.
# Strip only the superseded claims before ranking. Keep school, percentile and high
# figures with their original sources. The new range has its own attributed passage.
def without_retired_averages(text: str) -> str:
    if not text or "average" not in text.lower():
        return text
    if "The average placement package across graduating students is 6 LPA." in text:
        return ""  # The standalone legacy FAQ has no other answer.
    text = text.replace("* **Average Package**: **6 LPA** across graduating engineering disciplines.", "")
    text = text.replace("**Overall Average Package**: **6 LPA** across graduating B.Tech batches ", "")
    text = text.replace("Average package: 6.5 LPA. ", "")
    return re.sub(r'^- The website shows an average package of \*\*6\.5 LPA\*\*; .*?never promise a package\.$',
                  "", text, flags=re.MULTILINE)


# Answers of the stored FAQ that the approved handbook or fee card has replaced (docs/128). The index itself is not rebuilt.
_REPLACED_ANSWERS = (
    "breakfast timings: 7:15 am",                       # 04, 09 and 15 say 7:30 to 8:30 AM
    "some programs require an entrance exam",           # fact.admissions.routes_and_entrance
    "i'll share the correct application fee",           # 08: the fee card lists none for UG and PG
    "astra school of business is headed by dr. gurunadham goli",      # 12 and the faculty pages: Prof. Damarla Ramesh Babu
    "cafeteria is open throughout the day",             # 04 and 09: 8:30 AM to 6:00 PM
    "most cafeteria outlets accept upi",                # docs/123: payment methods are not confirmed
    "may also provide vegan",                           # docs/123: vegan food is not confirmed
)


def still_valid(text: str) -> str:
    """A stored text without what has been corrected since; "" when nothing else is left of it."""
    plain = re.sub(r"\s+", " ", (text or "").lower().replace("’", "'"))
    return "" if any(old in plain for old in _REPLACED_ANSWERS) else without_retired_averages(text)


def reload(directory=None) -> int:
    """(Re)read the handbook from disk. Returns the number of passages indexed."""
    global _chunks, _doc_freq, _avg_len, _loaded_from, _postings
    default = _handbook_dir()
    directory = Path(directory) if directory else default
    # Restoring the normal index after a temporary corpus must restore its supplements too.
    supplement = Path(__file__).with_name("knowledge_base") if directory == default else None
    chunks = []
    if directory and directory.is_dir():
        # Approved updates ship alongside verified facts, independent of the persisted embeddings.
        paths = sorted(directory.glob("*.md"))
        if supplement:
            paths.extend(sorted(supplement.glob("*.md")))
        for path in paths:
            try:
                text = path.read_text(encoding="utf-8")
                chunks += _split(without_retired_averages(text) if supplement else text, path.name)
            except OSError:
                continue
    doc_freq = {}
    for chunk in chunks:
        counts = {}
        for tok in _tokens(chunk["text"]) + _tokens(chunk["title"]) * 3:  # headings count three times
            counts[tok] = counts.get(tok, 0) + 1
        chunk["tokens"], chunk["length"] = counts, sum(counts.values())
        for tok in counts:
            doc_freq[tok] = doc_freq.get(tok, 0) + 1
    avg_len = (sum(c["length"] for c in chunks) / len(chunks) if chunks else 0) or 1.0
    idf = {term: math.log(1 + (len(chunks) - df + 0.5) / (df + 0.5)) for term, df in doc_freq.items()}
    postings = {}
    for i, chunk in enumerate(chunks):
        norm = 1.2 * (0.25 + 0.75 * chunk["length"] / avg_len)
        for term, tf in chunk["tokens"].items():
            postings.setdefault(term, []).append((i, idf[term] * tf * 2.2 / (tf + norm)))
    _chunks, _doc_freq, _avg_len, _postings = chunks, doc_freq, avg_len, postings
    _closest_known.cache_clear()
    _loaded_from = directory
    return len(chunks)


def _ensure_loaded():
    if _loaded_from is None:
        reload()


@functools.lru_cache(maxsize=4096)
def _closest_known(term: str) -> str | None:
    """v4.19 (P0-4): a misspelt word ("higest", "pakage", "librery") mapped to the closest word the handbook uses.
    Only words the handbook does not contain at all, of 4+ letters, with a close match (similarity >= 0.8)."""
    if len(term) < 4 or not term.isalpha() or term in _doc_freq or not _doc_freq:
        return None
    close = difflib.get_close_matches(term, [t for t in _doc_freq if t[:1] == term[:1] and t.isalpha()], n=1,
                                      cutoff=0.8)
    return close[0] if close else None


def query_terms(question: str) -> list:
    """The question's keywords plus the handbook's words for them (and, for a misspelt word, the closest one)."""
    _ensure_loaded()
    terms = []
    for word in _WORD.findall((question or "").lower()):
        base = _stem(word)
        if word in _STOP and word not in _SYNONYMS:
            continue
        if base not in _STOP:
            terms.append(base)
            fixed = None if (word in _SYNONYMS or base in _SYNONYMS) else _closest_known(base)
            if fixed:
                terms.append((fixed, 0.9))
        for extra in _SYNONYMS.get(word, []) + _SYNONYMS.get(base, []):
            terms += [(_stem(t), 0.6) for t in _WORD.findall(extra)]
    weighted = {}
    for t in terms:
        term, weight = (t, 1.0) if isinstance(t, str) else t
        weighted[term] = max(weighted.get(term, 0), weight)
    return list(weighted.items())


def search(question: str, k: int = 4, min_score: float = 0.0) -> list:
    """Best handbook passages for a question: [{"title", "text", "source", "score"}], best first."""
    _ensure_loaded()
    terms = query_terms(question)
    if not terms or not _chunks:
        return []
    chunks, postings = _chunks, _postings
    scores, hits = {}, {}
    for term, weight in terms:
        for i, contribution in postings.get(term, ()):
            scores[i] = scores.get(i, 0.0) + weight * contribution
            hits[i] = hits.get(i, 0.0) + weight
    # Preserve the previous coverage bonus and stable document order for ties.
    count = max(1, sum(weight == 1.0 for _, weight in terms))
    scored = [(scores[i] * (0.6 + 0.4 * min(1.0, hits[i] / count)), chunks[i]) for i in sorted(scores)]
    scored.sort(key=lambda pair: -pair[0])
    return [{"title": c["title"], "text": c["text"], "source": c["source"], "score": round(s, 2)}
            for s, c in scored[:k] if s >= min_score]


_TABLE_RULE = re.compile(r"\s*\|?[\s:|-]*-{3,}[\s:|-]*")
_MORE_ROWS = "(Part of a longer table: it has more rows than these.)\n"


def _pieces(text: str) -> list[str]:
    """Lines, each with its line break; a very long paragraph sentence by sentence. Joined again they are the text."""
    out = []
    for line in text.splitlines(keepends=True):
        long_paragraph = len(line) > 400 and not line.lstrip().startswith("|")
        out += re.split(r"(?<=[.!?।;]\s)", line) if long_paragraph else [line]
    return [piece for piece in out if piece]


def excerpt(text: str, question: str, limit: int | None = None) -> str:
    """A passage in at most `limit` characters (AGENT_PASSAGE_CHARS): all of it, or whole lines around the question's words.

    A long table keeps its heading row and the rows that match the question best, so "M.Tech | 8 semesters" never
    arrives without "Maximum duration", and the needed row is not lost to the rows above it.
    """
    limit = limit or config.AGENT_PASSAGE_CHARS
    if len(text or "") <= limit:
        return text or ""
    _ensure_loaded()
    lines = _pieces(text)
    asked = set(_tokens(question))
    starts = tuple(t for t in asked if len(t) >= 3)           # "gym" also finds "gymnasium"
    worth = [sum(1 / (1 + _doc_freq.get(w, 0)) for w in set(_tokens(line)) if w in asked or w.startswith(starts))
             for line in lines]
    best = max(range(len(lines)), key=worth.__getitem__)
    kept: set[int] = set()
    left = limit

    def take(order, *, any_that_fits: bool = False) -> None:
        nonlocal left
        for i in order:
            if i in kept:
                continue
            if len(lines[i]) <= left:
                kept.add(i)
                left -= len(lines[i])
            elif not any_that_fits:
                return

    def in_table(i: int) -> bool:
        return 0 <= i < len(lines) and lines[i].lstrip().startswith("|")

    top = end = best
    while in_table(top - 1):
        top -= 1
    while in_table(end):
        end += 1                                              # the first line below the table
    if worth[best] and end - top > 2 and in_table(best) and _TABLE_RULE.fullmatch(lines[top + 1].strip()):
        left -= len(_MORE_ROWS) + 1
        rows = range(top + 2, end)
        take([top, top + 1, max(best, top + 2)])
        take(range(top - 1, max(-1, top - 3), -1))            # the line that says what the table is about
        take(sorted(rows, key=lambda i: (-worth[i], abs(i - best))), any_that_fits=True)
        if not kept.issuperset(rows):
            last = max(kept.intersection(rows), default=top + 1)
            lines[last] = lines[last].rstrip("\n") + "\n" + _MORE_ROWS
    else:
        top, end = (0 if sum(map(len, lines[:best + 1])) <= limit else best), best
    take(range(end, len(lines)) if end > best else range(top, len(lines)))       # what follows: notes, conditions
    take(range(top - 1, -1, -1))
    return "".join(lines[i] for i in sorted(kept)).strip("\n") or text[:limit]


def rare_words(question: str, most: int = 20) -> set[str]:
    """The words of a question that only a few handbook passages have: what it is really about."""
    _ensure_loaded()
    return {w for w in _tokens(question) if len(w) >= 3 and not w.isdigit() and 0 < _doc_freq.get(w, 0) <= most}


def size() -> int:
    _ensure_loaded()
    return len(_chunks)
