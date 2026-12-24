"""A rush of visitors must not keep anyone waiting for an answer, or lose a save (docs/91, 24 Dec 2026)."""
import asyncio
import uuid

import pytest
from sqlalchemy import text

from app.config import settings
from app.db import session as db_session
from app.db.grouped import Grouped
from app.schemas.crm import Batch
from app.services import agent_profile_store as store
from app.services import crm_tracking
from app.sru_agent import memory

one_loop = pytest.mark.asyncio(loop_scope="session")
needs_postgres = pytest.mark.skipif("postgres" not in db_session.get_database_url(), reason="needs PostgreSQL")


async def _ask(engine):
    async with engine.connect() as conn:
        return (await conn.execute(text("SELECT 1"))).scalar()


@needs_postgres
@one_loop
async def test_only_an_idle_connection_is_tested_before_use(monkeypatch):
    engine = db_session._build_engine(db_session.get_database_url())
    db_session._check_idle_connections(engine)
    dialect, tested = engine.sync_engine.dialect, []
    real = dialect.do_ping
    monkeypatch.setattr(dialect, "do_ping", lambda c: tested.append(1) or real(c))
    try:
        assert [await _ask(engine) for _ in range(3)] == [1, 1, 1] and not tested
        monkeypatch.setattr(db_session, "IDLE_SECONDS", 0)
        assert await _ask(engine) == 1 and tested == [1]

        def closed(_connection):
            raise dialect.loaded_dbapi.InterfaceError("connection is closed")
        monkeypatch.setattr(dialect, "do_ping", closed)
        assert await _ask(engine) == 1              # the pool opened a new connection by itself
    finally:
        await engine.dispose()


@needs_postgres
@one_loop
async def test_a_visitor_who_leaves_during_a_query_harms_nobody_after():
    """The page is closed while the database is still working for it: the next student gets a working connection."""
    engine = db_session._build_engine(db_session.get_database_url())
    db_session._check_idle_connections(engine)

    async def slow():
        async with engine.connect() as conn:
            await conn.execute(text("SELECT pg_sleep(5)"))

    try:
        for _ in range(3):
            leaving = [asyncio.create_task(slow()) for _ in range(4)]
            await asyncio.sleep(0.1)
            for task in leaving:
                task.cancel()
            await asyncio.gather(*leaving, return_exceptions=True)
            assert await asyncio.gather(*(_ask(engine) for _ in range(6))) == [1] * 6
    finally:
        await engine.dispose()


@needs_postgres
@one_loop
async def test_reading_opens_no_transaction_and_the_next_user_has_one_again():
    async with db_session.async_session_factory() as db:
        await db_session.only_reading(db)
        raw = await (await db.connection()).get_raw_connection()
        assert (await db.execute(text("SELECT 1"))).scalar() == 1
        assert not raw.driver_connection.is_in_transaction()
    async with db_session.async_session_factory() as db:
        await db.execute(text("SELECT 1"))
        raw = await (await db.connection()).get_raw_connection()
        assert raw.driver_connection.is_in_transaction()


@pytest.mark.asyncio
async def test_details_asked_for_three_times_at_once_are_read_once(monkeypatch):
    reads, waiting, go, real = [], [], asyncio.Event(), memory._load_profile

    async def counted(session_id):
        waiting.append(1)
        return await real(session_id)

    monkeypatch.setattr(memory, "_load_profile", counted)

    async def load(session_id):
        reads.append(session_id)
        await go.wait()
        return {"program_interest": "B.Tech CSE", "marks": [1]}

    memory.set_profile_store(load, None)
    sid = uuid.uuid4().hex
    asked = [asyncio.create_task(memory.get_profile(sid)) for _ in range(3)]
    async with asyncio.timeout(5):
        while len(waiting) < 3:
            await asyncio.sleep(0)
    asked[0].cancel()                               # this visitor closed the page
    await asyncio.sleep(0)
    go.set()
    first, second = await asyncio.gather(*asked[1:])
    assert reads == [sid] and first == second == {"program_interest": "B.Tech CSE", "marks": [1]}
    assert first["marks"] is not second["marks"] and not memory._profile_loading


@pytest.mark.asyncio
async def test_a_failed_read_is_tried_again():
    answers = [OSError("down"), {"name": "Asha"}]

    async def load(_session_id):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    memory.set_profile_store(load, None)
    assert await memory.get_profile("first-" + uuid.uuid4().hex) == {}
    assert (await memory.get_profile("then-" + uuid.uuid4().hex))["name"] == "Asha"


@pytest.mark.asyncio
async def test_what_waits_for_its_turn_is_saved_together():
    groups, place = [], asyncio.Semaphore(0)

    class Place:
        async def __aenter__(self):
            await place.acquire()

        async def __aexit__(self, *_):
            place.release()

    async def save(*items):
        groups.append(items)
        if "bad" in items:
            raise ValueError("cannot be saved")

    together = Grouped(save, Place)
    early = [asyncio.create_task(together(n)) for n in (1, 2)]
    await asyncio.sleep(0)
    late, left = asyncio.create_task(together(3)), asyncio.create_task(together(4))
    await asyncio.sleep(0)
    assert not groups
    left.cancel()                                   # nobody waits for this one any more; it is saved all the same
    place.release()
    await asyncio.gather(*early, late)
    assert groups == [(1, 2, 3, 4)]
    results = await asyncio.gather(together(5), together("bad"), together(6), return_exceptions=True)
    assert [type(r) for r in results] == [type(None), ValueError, type(None)]
    assert groups[1:] == [(5, "bad", 6), (5,), ("bad",), (6,)]


@needs_postgres
@one_loop
async def test_details_and_chats_of_several_students_are_saved_together(monkeypatch):
    opened, real = [], store.async_session_factory
    monkeypatch.setattr(store, "async_session_factory", lambda: opened.append(1) or real())
    students = [uuid.uuid4().hex for _ in range(12)]
    chat, long_state = str(uuid.uuid4()), {"notes": "x" * 700, "step": 1}
    await asyncio.gather(*(store.save_profile(s, {"name": f"Student {i}", "city": "Warangal"}) for i, s in enumerate(students)),
                         store.save_conversation_state(students[0], chat, long_state))
    assert len(opened) == 1
    # a changed detail, a removed one and a shorter state; the other students keep theirs
    await asyncio.gather(store.save_profile(students[0], {"name": "Asha"}),
                         store.save_conversation_state(students[0], chat, {"step": 2}))
    assert len(opened) == 2
    assert await store.load_profile(students[0]) == {"name": "Asha"}
    assert await store.load_conversation_state(students[0], chat) == {"step": 2}
    assert await store.load_profile(students[7]) == {"name": "Student 7", "city": "Warangal"}


@needs_postgres
@one_loop
async def test_a_removed_chat_does_not_get_its_state_back(monkeypatch):
    monkeypatch.setattr(settings, "CRM_CLEANUP", True)
    removed, kept, sid = str(uuid.uuid4()), str(uuid.uuid4()), uuid.uuid4().hex
    async with db_session.async_session_factory() as db:
        columns = (await db.scalars(text("SELECT column_name FROM information_schema.columns WHERE "
                                         "table_name='crm_retired' AND is_nullable='NO' AND column_default IS NULL"))).all()
        assert columns == ["conversation_id"], columns
        await db.execute(text("INSERT INTO crm_retired(conversation_id) VALUES (cast(:id AS uuid))"), {"id": removed})
        await db.commit()
    await asyncio.gather(*(store.save_conversation_state(sid, chat, {"step": 1}) for chat in (removed, kept)))
    assert await store.load_conversation_state(sid, removed) == {}
    assert await store.load_conversation_state(sid, kept) == {"step": 1}


@pytest.mark.asyncio
async def test_saves_always_leave_a_connection_for_answers(monkeypatch):
    pooled = db_session._build_engine("postgresql+asyncpg://aws-0-eu-west-2.pooler.supabase.com:5432/test")
    monkeypatch.setattr(db_session, "engine", pooled)
    at_once, most = 0, 0

    async def save():
        nonlocal at_once, most
        async with db_session.saving_place():
            at_once += 1
            most = max(most, at_once)
            await asyncio.sleep(0)
            at_once -= 1

    await asyncio.gather(*(save() for _ in range(20)))
    assert most == pooled.pool.size() - 1 == 2


def _page(host, *kinds, visit=None):
    where = {"visit_id": visit or str(uuid.uuid4()), "page_url": f"https://{host}/", "channel": "page"}
    return Batch(events=[{"id": uuid.uuid4(), "kind": k, "attribution": where} for k in kinds])


@pytest.fixture
def host(monkeypatch):
    name = uuid.uuid4().hex + ".example.org"
    monkeypatch.setattr(settings, "CRM_HOSTS", name)
    monkeypatch.setattr(settings, "CRM_TRACKING", True)
    return name


async def _saved(host):
    async with db_session.async_session_factory() as db:
        return (await db.execute(text("SELECT count(*) FROM crm_events WHERE host=:h"), {"h": host})).scalar()


@needs_postgres
@one_loop
async def test_pages_arriving_together_are_saved_together(host, monkeypatch):
    opened, real = [], crm_tracking.async_session_factory
    monkeypatch.setattr(crm_tracking, "async_session_factory", lambda: opened.append(1) or real())
    pages = [_page(host, "seen", "open") for _ in range(25)]
    await asyncio.gather(*(crm_tracking.record(p) for p in pages), crm_tracking.record(pages[0]))
    assert await _saved(host) == 50 and len(opened) <= 2       # sent twice, counted once
    await crm_tracking.record(_page("somewhere-else.example.com", "seen"))
    assert len(opened) <= 2                                    # nothing of ours: the database is not asked


@needs_postgres
@one_loop
async def test_one_page_that_cannot_be_saved_does_not_cost_the_others(host, monkeypatch):
    real, bad = crm_tracking.ingest, _page(host, "seen")

    async def ingest(db, *batches):
        if bad in batches:
            raise ValueError("cannot be saved")
        await real(db, *batches)

    monkeypatch.setattr(crm_tracking, "ingest", ingest)
    good = [_page(host, "seen") for _ in range(4)]
    results = await asyncio.gather(*(crm_tracking.record(p) for p in [good[0], bad, *good[1:]]), return_exceptions=True)
    assert [type(r) for r in results] == [type(None), ValueError, type(None), type(None), type(None)]
    assert await _saved(host) == 4


@needs_postgres
@one_loop
async def test_a_page_that_closed_is_no_longer_live(host):
    stays, leaves = str(uuid.uuid4()), str(uuid.uuid4())
    await asyncio.gather(crm_tracking.record(_page(host, "heartbeat", visit=stays)),
                         crm_tracking.record(_page(host, "heartbeat", "close", visit=leaves)))
    async with db_session.async_session_factory() as db:
        live = {str(v) for v in (await db.execute(text("SELECT visit_id FROM crm_presence"))).scalars()}
    assert stays in live and leaves not in live
