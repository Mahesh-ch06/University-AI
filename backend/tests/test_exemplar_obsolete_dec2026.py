"""Approved exemplars older than the 2027-28 fee card are never offered to the model (owner's 13 Dec 2026 audit).

Old cached answers in verified_exemplars said B.Tech needs "60% aggregate marks in Physics, Chemistry, and
Mathematics"; the fee card says 55% for CSE/ECE and 50% for the other branches. The agent adds a matching exemplar
to the prompt as an APPROVED EXEMPLAR ANSWER, so a stale one would steer the reply to the wrong minimum.
"""
from __future__ import annotations

import sqlite3
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.models.exemplar import VerifiedExemplar
from app.services import auto_seed
from app.services.exemplar_service import ExemplarService, is_obsolete_answer

STALE = ("To join our B.Tech program, you need to have passed your 10+2 or equivalent examination with a minimum of "
         "60% aggregate marks in Physics, Chemistry, and Mathematics.")
CURRENT = ("B.Tech needs 10+2 / Intermediate with Mathematics, Physics and Chemistry (MPC). The 2027-28 fee circular "
           "lists a minimum of **55%** for B.Tech CSE and ECE (and their specialisations) and **50%** for the other "
           "branches.")
INDEX = Path(__file__).resolve().parents[1] / "chroma_data" / "chroma.sqlite3"


def test_the_old_pcm_answer_is_obsolete_and_the_current_one_is_not():
    assert is_obsolete_answer(STALE)
    assert not is_obsolete_answer(CURRENT)
    assert not is_obsolete_answer("")
    assert not is_obsolete_answer(None)


def _service_with(collection) -> ExemplarService:
    svc = ExemplarService.__new__(ExemplarService)
    svc.embeddings = MagicMock()
    svc.embeddings.embed_single = AsyncMock(return_value=[0.1, 0.2])
    svc._chroma_client = MagicMock()
    svc._chroma_client.get_or_create_collection.return_value = collection
    svc._exemplar_count = 3
    svc._collection = None
    return svc


@pytest.mark.asyncio
async def test_retire_obsolete_scans_every_exemplar_and_keeps_the_rest():
    col = MagicMock()
    col.get.return_value = {"ids": ["a", "b", "c"],
                            "metadatas": [{"answer": STALE}, {"answer": CURRENT}, {"answer": STALE + " 2026"}]}
    svc = _service_with(col)
    assert await svc.retire_obsolete() == 2
    col.delete.assert_called_once_with(ids=["a", "c"])
    assert svc._exemplar_count == 1


@pytest.mark.asyncio
async def test_a_matching_but_obsolete_exemplar_is_never_offered():
    col = MagicMock()
    col.query.return_value = {"metadatas": [[{"question": "B.Tech eligibility?", "answer": STALE}]],
                              "distances": [[0.05]]}
    svc = _service_with(col)
    assert await svc.find_matching_exemplar("What is the eligibility for B.Tech?") is None
    col.query.return_value = {"metadatas": [[{"question": "B.Tech eligibility?", "answer": CURRENT}]],
                              "distances": [[0.05]]}
    assert (await svc.find_matching_exemplar("What is the eligibility for B.Tech?"))["answer"] == CURRENT


@pytest.mark.asyncio
async def test_sync_does_not_restore_an_obsolete_answer_from_postgres():
    stale_id, good_id = uuid.uuid4(), uuid.uuid4()
    rows = [VerifiedExemplar(id=stale_id, question="B.Tech eligibility?", answer=STALE),
            VerifiedExemplar(id=good_id, question="B.Tech eligibility?", answer=CURRENT)]
    result = MagicMock()
    result.scalars.return_value.all.return_value = rows
    session = MagicMock()
    session.execute = AsyncMock(return_value=result)
    ctx = MagicMock()
    ctx.__aenter__ = AsyncMock(return_value=session)
    ctx.__aexit__ = AsyncMock(return_value=False)
    col = MagicMock()
    col.get.return_value = {"ids": []}
    svc = MagicMock()
    svc.get_collection = AsyncMock(return_value=col)
    svc.register_exemplar = AsyncMock(return_value=True)
    with patch("app.db.session.async_session_factory", return_value=ctx), \
         patch("app.providers.factory.create_embedding_provider", return_value=MagicMock()), \
         patch("app.services.exemplar_service.ExemplarService", return_value=svc):
        assert await auto_seed.sync_persisted_exemplars() == 1
    svc.register_exemplar.assert_awaited_once_with(good_id, "B.Tech eligibility?", CURRENT)


def test_the_committed_index_holds_no_obsolete_exemplar():
    """Production serves the committed index, so a stale exemplar must not ship in it."""
    con = sqlite3.connect(f"file:{INDEX}?mode=ro", uri=True)
    try:
        answers = [row[0] for row in con.execute(
            "SELECT m.string_value FROM embedding_metadata m JOIN embeddings e ON e.id = m.id "
            "JOIN segments s ON e.segment_id = s.id JOIN collections c ON s.collection = c.id "
            "WHERE c.name = 'verified_exemplars' AND m.key = 'answer'")]
    finally:
        con.close()
    assert [a[:80] for a in answers if is_obsolete_answer(a)] == []
