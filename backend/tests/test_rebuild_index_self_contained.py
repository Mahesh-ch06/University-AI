"""The committed chroma.sqlite3 must hold every vector on its own (Dec 2026).

Only chroma.sqlite3 is committed. After the 13 Dec re-index, Chroma had moved the handbook vectors into its local
segment folders, so CI's fresh checkout failed with "Error finding id" and Render would have lost the vector search.
scripts/rebuild_handbook_index.py now checks the file alone and, if needed, rewrites it as a clean copy.
"""
from __future__ import annotations

import json
import shutil
import sqlite3
import sys
from pathlib import Path

import chromadb
import numpy as np
import pytest
from chromadb.api.shared_system_client import SharedSystemClient

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from scripts.rebuild_handbook_index import (
    SQLITE,
    make_self_contained,
    sqlite_alone_problem,
)

# More than Chroma's default sync threshold (1,000), so it moves the vectors out of the file into segment folders.
N = 1200


def _vector(i: int) -> list[float]:
    return [float(i % 7) + 1.0, 1.0, float(i % 3), float(i % 11) / 10]


def _build(index_dir: Path) -> None:
    client = chromadb.PersistentClient(path=str(index_dir))
    coll = client.create_collection("probe_docs", metadata={"hnsw:space": "cosine"}, embedding_function=None)
    for start in range(0, N, 100):
        ids = range(start, start + 100)
        coll.add(ids=[f"c{i}" for i in ids], embeddings=[_vector(i) for i in ids],
                 documents=[f"chunk {i}" for i in ids], metadatas=[{"source_file": f"{i % 18:02d}.md"} for i in ids])
    small = client.create_collection("probe_small", embedding_function=None)
    small.add(ids=["s1"], embeddings=[[0.5, 0.5, 0.5, 0.5]], documents=["one"])


def _everything(index_dir: Path) -> dict:
    SharedSystemClient.clear_system_cache()      # a fresh client, as a new process would open the folder
    client = chromadb.PersistentClient(path=str(index_dir))
    out = {}
    for col in client.list_collections():
        name = getattr(col, "name", col)
        coll = client.get_collection(name)
        got = coll.get(include=["embeddings", "documents", "metadatas"])
        out[name] = {"meta": coll.metadata,
                     "rows": {i: (d, m, [float(x) for x in e])
                              for i, d, m, e in zip(got["ids"], got["documents"], got["metadatas"], got["embeddings"])}}
    return out


def _same(a: dict, b: dict) -> bool:
    """Same collections, settings, ids, texts and metadata; vectors equal up to float32 rounding (6.0 vs 5.999999)."""
    if a.keys() != b.keys():
        return False
    for name in a:
        ra, rb = a[name]["rows"], b[name]["rows"]
        if a[name]["meta"] != b[name]["meta"] or ra.keys() != rb.keys():
            return False
        for k in ra:
            if ra[k][:2] != rb[k][:2] or not np.allclose(ra[k][2], rb[k][2], rtol=1e-5, atol=1e-6):
                return False
    return True


@pytest.fixture
def index(tmp_path):
    index_dir = tmp_path / "chroma_data"
    _build(index_dir)
    yield index_dir
    SharedSystemClient.clear_system_cache()


def test_a_file_whose_vectors_moved_to_segment_folders_is_detected(index):
    assert any(p.is_dir() for p in index.iterdir())          # Chroma wrote segment folders
    problem = sqlite_alone_problem(index / SQLITE)
    assert problem and "probe_docs" in problem


def test_the_clean_copy_holds_every_vector_and_changes_nothing_else(index, tmp_path):
    before = _everything(index)
    assert make_self_contained(index) is None
    assert sqlite_alone_problem(index / SQLITE) is None
    assert not [p for p in index.iterdir() if p.is_dir()]   # the old segment folders are gone

    # exactly what a fresh checkout has: the file alone
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    shutil.copy2(index / SQLITE, checkout / SQLITE)
    after = _everything(checkout)
    assert _same(after, before)
    assert len(after["probe_docs"]["rows"]) == N
    assert after["probe_docs"]["meta"] == {"hnsw:space": "cosine"}


def test_the_clean_copy_keeps_chromas_usual_purge_setting(index):
    assert make_self_contained(index) is None
    db = sqlite3.connect(index / SQLITE)
    (raw,) = db.execute("SELECT config_json_str FROM embeddings_queue_config WHERE id = 1").fetchone()
    db.close()
    assert json.loads(raw)["automatically_purge"] is True


def test_the_clean_copy_answers_vector_queries(index, tmp_path):
    assert make_self_contained(index) is None
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    shutil.copy2(index / SQLITE, checkout / SQLITE)
    SharedSystemClient.clear_system_cache()
    coll = chromadb.PersistentClient(path=str(checkout)).get_collection("probe_docs")
    hit = coll.query(query_embeddings=[_vector(5)], n_results=1, include=["embeddings"])
    assert np.allclose(hit["embeddings"][0][0], _vector(5), rtol=1e-5)


def test_a_self_contained_file_is_reported_as_such(tmp_path):
    index_dir = tmp_path / "small"
    client = chromadb.PersistentClient(path=str(index_dir))
    client.create_collection("probe_few", embedding_function=None).add(ids=["a"], embeddings=[[1.0, 0.0]], documents=["a"])
    assert sqlite_alone_problem(index_dir / SQLITE) is None
