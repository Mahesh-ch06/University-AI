"""The committed vector index holds the current handbook, and a current index is never re-embedded (Dec 2026).

The handbook changed (the application link) without a re-index, so the committed fingerprint no longer matched and
every Render start re-embedded the handbook on its ephemeral disk, losing the work at the next restart; three indexed
chunks still carried the old link. Start-up now asks the index itself (each chunk's source_file and source_version)
before re-embedding, and the first test fails whenever a handbook file changes without a re-index.

To re-index after editing backend/data/handbook/ (needs PostgreSQL and a Gemini key), see
docs/71-handbook-index-dec-2026.md.
"""
from __future__ import annotations

import asyncio
import re
import shutil
import sys
from pathlib import Path

import chromadb
import pytest

from app.config import settings
from app.db import chroma
from app.services import auto_seed
from app.services.rag_service import COLLECTION_NAME

BACKEND = Path(__file__).resolve().parents[1]
BUNDLED = BACKEND / "chroma_data"
HANDBOOK = settings.DATA_DIR / "handbook"
sys.path.insert(0, str(BACKEND))

from scripts.ingest_handbook_docs import HANDBOOK_DOCS, file_version  # noqa: E402

REINDEX_HINT = ("re-index the handbook and commit backend/chroma_data (docs/71-handbook-index-dec-2026.md)")


COMMITTED_FILES = ("chroma.sqlite3", "handbook.sha256")


def _committed_copy(dst: Path) -> Path:
    """Only the files git tracks, as a fresh checkout (CI, Render) has them: the vector segment folders that a local
    run leaves next to chroma.sqlite3 are not committed, and a copy with them hides vectors missing from the file."""
    dst.mkdir(parents=True)
    for name in COMMITTED_FILES:
        shutil.copy2(BUNDLED / name, dst / name)
    return dst


@pytest.fixture
def committed_index(tmp_path):
    """A copy of the committed index: opening the original would change it on disk."""
    copy = _committed_copy(tmp_path / "chroma_copy")
    return chromadb.PersistentClient(path=str(copy)).get_collection(COLLECTION_NAME)


def test_the_committed_index_holds_the_current_handbook(committed_index):
    problem = auto_seed.handbook_index_problem(committed_index, HANDBOOK)
    assert problem is None, f"{problem}: {REINDEX_HINT}"


def test_the_committed_fingerprint_matches_the_handbook():
    marker = (BUNDLED / "handbook.sha256").read_text(encoding="utf-8").strip()
    assert marker == auto_seed._handbook_fingerprint(HANDBOOK), REINDEX_HINT


def test_no_indexed_chunk_sends_students_to_the_old_application_site(committed_index):
    texts = committed_index.get(include=["documents"])["documents"]
    assert not [t for t in texts if "apply.sru.edu.in" in (t or "")]


def test_no_indexed_chunk_quotes_the_retired_bus_amount(committed_index):
    texts = committed_index.get(include=["documents"])["documents"]
    old_price = re.compile(r"(?:transportation fee \(university bus\)|bus fee)\s*\|?\s*₹30,000", re.I)
    assert not any(old_price.search(text or "") for text in texts)


def test_the_committed_index_has_nothing_the_start_up_clean_up_would_remove(tmp_path, monkeypatch):
    """Otherwise every start deletes those chunks again from the fresh copy of the index."""
    copy = _committed_copy(tmp_path / "startup_copy")
    monkeypatch.setattr(settings, "CHROMA_PERSIST_DIR", str(copy))
    monkeypatch.setattr(chroma, "_client", None)
    try:
        assert asyncio.run(auto_seed.retire_obsolete_fee_knowledge()) == 0, REINDEX_HINT
    finally:
        chroma._client = None


def test_every_committed_chunk_has_a_vector(committed_index):
    got = committed_index.get(include=["embeddings"])
    assert len(got["ids"]) and all(e is not None and len(e) for e in got["embeddings"])


# ---- start-up behaviour ------------------------------------------------------------------------------------------

@pytest.fixture
def volume(tmp_path, monkeypatch):
    vol = tmp_path / "volume" / "chroma_data"
    monkeypatch.setattr(settings, "CHROMA_PERSIST_DIR", str(vol))
    monkeypatch.setattr(chroma, "_client", None)
    yield vol
    chroma._client = None


def _index_handbook(collection, versions: dict[str, str] | None = None) -> None:
    """One chunk per registered handbook file, stamped as the ingestion stamps them."""
    versions = versions or {}
    for n, spec in enumerate(HANDBOOK_DOCS):
        path = HANDBOOK / spec["file"]
        if not path.exists():
            continue
        collection.upsert(ids=[f"hb-{n}"], embeddings=[[0.1 * (n + 1), 0.2, 0.3]], documents=[spec["title"]],
                          metadatas=[{"title": spec["title"][:100], "source_kind": "handbook",
                                      "source_file": spec["file"],
                                      "source_version": versions.get(spec["file"], file_version(path.read_bytes()))}])


def _collection():
    return chroma.get_chroma_client().get_or_create_collection(COLLECTION_NAME, metadata={"hnsw:space": "cosine"})


def _no_embedding_allowed(monkeypatch):
    import scripts.ingest_handbook_docs as ingest_mod

    async def must_not_run():
        raise AssertionError("the handbook was re-embedded although the index is current")
    monkeypatch.setattr(ingest_mod, "ingest_handbook", must_not_run)


def test_a_current_index_is_not_re_embedded_when_the_marker_is_stale(volume, monkeypatch):
    _index_handbook(_collection())
    marker = volume / "handbook.sha256"
    marker.write_text("0" * 64, encoding="utf-8")
    _no_embedding_allowed(monkeypatch)
    assert asyncio.run(auto_seed.refresh_handbook_if_changed()) is False
    assert marker.read_text(encoding="utf-8").strip() == auto_seed._handbook_fingerprint(HANDBOOK)


def test_a_current_index_is_not_re_embedded_when_the_marker_is_missing(volume, monkeypatch):
    _index_handbook(_collection())
    _no_embedding_allowed(monkeypatch)
    assert asyncio.run(auto_seed.refresh_handbook_if_changed()) is False
    assert (volume / "handbook.sha256").exists()


def test_an_edited_file_is_re_embedded(volume, monkeypatch):
    edited = HANDBOOK_DOCS[0]["file"]
    _index_handbook(_collection(), versions={edited: "0123456789abcdef"})
    assert auto_seed.handbook_index_problem(_collection(), HANDBOOK) == \
        f"{edited} is not indexed at its current version"
    import scripts.ingest_handbook_docs as ingest_mod
    calls = []

    async def fake_ingest():
        calls.append(1)
        _index_handbook(_collection())                  # stands in for the embedding refresh
    monkeypatch.setattr(ingest_mod, "ingest_handbook", fake_ingest)
    assert asyncio.run(auto_seed.refresh_handbook_if_changed()) is True
    assert calls == [1]
    assert asyncio.run(auto_seed.refresh_handbook_if_changed()) is False


def test_legacy_chunks_without_source_metadata_count_as_not_current(volume):
    collection = _collection()
    _index_handbook(collection)
    spec = HANDBOOK_DOCS[1]
    collection.upsert(ids=["legacy-1"], embeddings=[[0.9, 0.1, 0.1]], documents=["old text"],
                      metadatas=[{"title": spec["title"][:100], "document_id": "legacy"}])
    assert auto_seed.handbook_index_problem(collection, HANDBOOK) == \
        f"{spec['file']} still has chunks from an older index"


def test_an_empty_index_is_not_current(volume):
    assert auto_seed.handbook_index_problem(_collection(), HANDBOOK) == \
        f"{HANDBOOK_DOCS[0]['file']} is not indexed at its current version"


def test_placement_correction_suppresses_stale_vector_claims_and_preserves_school_figures(committed_index):
    from app.sru_agent.knowledge import without_retired_averages

    docs = committed_index.get(include=["documents"])["documents"]
    passages = "\n".join(without_retired_averages(doc) for doc in docs)
    for retired in ("graduating students is 6 LPA", "6 LPA** across graduating", "Average package: 6.5 LPA",
                    "Quote \"about 6 LPA\"", "average package of **6.5 LPA**"):
        assert retired not in passages
    assert "Civil Engineering**: average 6 LPA" in passages
    assert "highest 6 LPA; average 4 LPA" in passages
    assert "Top-10-percentile average: 21 LPA" in passages
