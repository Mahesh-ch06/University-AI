"""Tests for PostgreSQL persistence and startup sync of verified exemplars."""

import uuid
from unittest.mock import AsyncMock, MagicMock, patch
import pytest

from app.models.exemplar import VerifiedExemplar
from app.services import admin_service, auto_seed


@pytest.mark.asyncio
async def test_promote_qa_exemplar_persists_to_postgres():
    msg_id = uuid.uuid4()
    mock_db = MagicMock()
    mock_db.get = AsyncMock(return_value=None)
    mock_db.add = MagicMock()
    mock_db.commit = AsyncMock()

    mock_svc = MagicMock()
    mock_svc.register_exemplar = AsyncMock(return_value=True)

    with patch("app.services.admin_service.ExemplarService", return_value=mock_svc):
        ok = await admin_service.promote_qa_exemplar(
            embeddings=MagicMock(),
            message_id=msg_id,
            question="Why SRU?",
            answer="Top research and placements.",
            db=mock_db,
        )

    assert ok is True
    mock_db.add.assert_called_once()
    added = mock_db.add.call_args[0][0]
    assert isinstance(added, VerifiedExemplar)
    assert added.id == msg_id
    assert added.question == "Why SRU?"
    assert added.answer == "Top research and placements."
    mock_db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_sync_persisted_exemplars_restores_missing_entries():
    id_existing = uuid.uuid4()
    id_missing = uuid.uuid4()
    rows = [
        VerifiedExemplar(id=id_existing, question="Q1", answer="A1"),
        VerifiedExemplar(id=id_missing, question="Q2", answer="A2"),
    ]

    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = rows
    mock_session = MagicMock()
    mock_session.execute = AsyncMock(return_value=mock_result)

    mock_ctx = MagicMock()
    mock_ctx.__aenter__ = AsyncMock(return_value=mock_session)
    mock_ctx.__aexit__ = AsyncMock(return_value=False)

    mock_col = MagicMock()
    mock_col.get.return_value = {"ids": [str(id_existing)]}
    mock_svc = MagicMock()
    mock_svc.get_collection = AsyncMock(return_value=mock_col)
    mock_svc.register_exemplar = AsyncMock(return_value=True)

    with patch("app.db.session.async_session_factory", return_value=mock_ctx), \
         patch("app.providers.factory.create_embedding_provider", return_value=MagicMock()), \
         patch("app.services.exemplar_service.ExemplarService", return_value=mock_svc):
        restored = await auto_seed.sync_persisted_exemplars()

    assert restored == 1
    mock_svc.register_exemplar.assert_awaited_once_with(id_missing, "Q2", "A2")
