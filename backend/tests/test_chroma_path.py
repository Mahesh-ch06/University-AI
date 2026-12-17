"""Finding 11 (Dec 2026 audit): an explicit absolute CHROMA_PERSIST_DIR was ignored.

The lookup kept only the directory NAME, so with a mounted volume /data/chroma_data and the repository's bundled
backend/chroma_data both present, the bundled one won: the index was read and written there while the handbook
fingerprint was written to the volume. Now an absolute path is used as given for reads, writes and the fingerprint.
"""
from __future__ import annotations

import asyncio
import hashlib
import sys
from pathlib import Path

import pytest

from app.config import settings
from app.db import chroma
from app.services import auto_seed

BACKEND = Path(__file__).resolve().parents[1]
BUNDLED = BACKEND / "chroma_data"


def _digest(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


@pytest.fixture
def volume(tmp_path, monkeypatch):
    vol = tmp_path / "data" / "chroma_data"            # same directory NAME as the bundled index
    monkeypatch.setattr(settings, "CHROMA_PERSIST_DIR", str(vol))
    monkeypatch.setattr(chroma, "_client", None)
    before = {p.name: _digest(p) for p in (BUNDLED / "chroma.sqlite3", BUNDLED / "handbook.sha256")}
    yield vol
    chroma._client = None
    after = {p.name: _digest(p) for p in (BUNDLED / "chroma.sqlite3", BUNDLED / "handbook.sha256")}
    assert after == before, "the bundled index must not be touched"


def test_both_directories_exist_and_the_configured_one_is_used(volume):
    assert (BUNDLED / "chroma.sqlite3").exists()        # the bundled index is there too
    assert chroma.persist_dir() == volume


def test_index_writes_and_reads_use_the_volume(volume):
    col = chroma.get_chroma_client().get_or_create_collection("audit_path_probe")
    col.add(ids=["probe-1"], embeddings=[[0.1, 0.2, 0.3]], documents=["synthetic probe"],
            metadatas=[{"source_kind": "test"}])
    assert (volume / "chroma.sqlite3").exists()
    import chromadb
    fresh = chromadb.PersistentClient(path=str(volume))                 # read back from the volume itself
    assert fresh.get_collection("audit_path_probe").get(ids=["probe-1"])["documents"] == ["synthetic probe"]


def test_the_handbook_fingerprint_is_written_beside_the_index_it_describes(volume, monkeypatch):
    sys.path.insert(0, str(BACKEND))
    import scripts.ingest_handbook_docs as ingest_mod

    async def fake_ingest():                                             # stands in for the embedding refresh
        chroma.get_chroma_client().get_or_create_collection("audit_path_probe").upsert(
            ids=["hb-1"], embeddings=[[0.3, 0.2, 0.1]], documents=["handbook chunk"])
    monkeypatch.setattr(ingest_mod, "ingest_handbook", fake_ingest)
    assert asyncio.run(auto_seed.refresh_handbook_if_changed()) is True
    marker = volume / "handbook.sha256"
    assert marker.exists()
    assert marker.read_text().strip() == auto_seed._handbook_fingerprint(settings.DATA_DIR / "handbook")
    assert chroma.get_chroma_client().get_collection("audit_path_probe").get(ids=["hb-1"])["ids"] == ["hb-1"]
    assert asyncio.run(auto_seed.refresh_handbook_if_changed()) is False     # unchanged: no second refresh


def test_render_startup_skips_automatic_handbook_reindex(monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.delenv("CHROMA_AUTO_INDEX_HANDBOOK_ON_RENDER", raising=False)
    monkeypatch.setattr(auto_seed, "_fingerprint_file", lambda: pytest.fail("must not inspect or reindex Chroma"))

    assert auto_seed._should_auto_index_handbook() is False
    assert asyncio.run(auto_seed.refresh_handbook_if_changed()) is False


def test_render_handbook_indexing_can_be_explicitly_enabled(monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.setenv("CHROMA_AUTO_INDEX_HANDBOOK_ON_RENDER", "true")

    assert auto_seed._should_auto_index_handbook() is True


def test_a_relative_setting_keeps_finding_the_bundled_index(monkeypatch):
    monkeypatch.setattr(settings, "CHROMA_PERSIST_DIR", "./chroma_data")
    assert chroma.persist_dir().resolve() == BUNDLED.resolve()
