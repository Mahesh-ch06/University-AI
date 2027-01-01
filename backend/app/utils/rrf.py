"""Shared Reciprocal Rank Fusion (RRF) helpers for hybrid semantic + lexical retrieval."""

import functools
import re

# The two indexes cut the same handbook at different places, so one passage can come back twice with a different first
# line. Runs of eight words in common show that; 60% of the shorter text is a copy (measured on the index, docs/128).
_RUN = 8
_COPY = 0.6


def _words(item: dict) -> str:
    return re.sub(r"\W+", " ", (item.get("text") or "").lower()).strip()


def rrf_key(item: dict) -> str:
    """The whole normalised text. Its first 160 letters made one passage of the two halves of the hostel section."""
    return _words(item)


@functools.lru_cache(maxsize=2048)
def _runs(words: str) -> frozenset[tuple[str, ...]]:
    w = words.split()
    return frozenset(tuple(w[i:i + _RUN]) for i in range(len(w) - _RUN + 1))


def same_passage(a: dict, b: dict) -> bool:
    """Is one of two passages (nearly) a copy of the other?"""
    one, two = _words(a), _words(b)
    if one == two:
        return True
    x, y = _runs(one), _runs(two)
    return bool(x and y) and len(x & y) >= _COPY * min(len(x), len(y))


def rrf_fuse(
    *ranked_lists: list[dict],
    k: int = 60,
) -> tuple[dict[str, dict], dict[str, float]]:
    """Fuse multiple ranked hit lists into `(fused_by_key, scores_by_key)` using RRF.

    Copies count as one passage: the fuller text stays and takes over the details (source, page, …) only the other has.
    """
    fused: dict[str, dict] = {}
    scores: dict[str, float] = {}
    for hits in ranked_lists:
        counted: set[str] = set()
        for rank, item in enumerate(hits, start=1):
            key = rrf_key(item)
            if not key:
                continue
            if key not in fused:
                key = next((known for known, other in fused.items() if same_passage(item, other)), key)
            if key not in fused:
                fused[key] = dict(item)
            elif len(item.get("text") or "") > len(fused[key].get("text") or ""):
                fused[key] = {**fused[key], **item}
            else:
                fused[key] = {**item, **fused[key]}
            if key not in counted:              # two copies in one list are one find
                counted.add(key)
                scores[key] = scores.get(key, 0.0) + 1.0 / (k + rank)
    return fused, scores


def rrf_merge(
    *ranked_lists: list[dict],
    limit: int = 6,
    k: int = 60,
) -> list[dict]:
    """Merge ranked hit lists using RRF and return top `limit` entries with `rrf_score`."""
    fused, scores = rrf_fuse(*ranked_lists, k=k)
    ranked_keys = sorted(scores.keys(), key=lambda x: scores[x], reverse=True)
    out: list[dict] = []
    for key in ranked_keys[:limit]:
        entry = fused[key]
        entry["rrf_score"] = round(scores[key], 6)
        out.append(entry)
    return out
