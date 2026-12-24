"""Async SQLAlchemy engine and session factory."""

import asyncio
import time
from contextlib import asynccontextmanager
from weakref import WeakKeyDictionary

from sqlalchemy import event, exc
from sqlalchemy.engine import make_url

try:
    from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker, create_async_engine
except ImportError:
    from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, create_async_engine
    from sqlalchemy.orm import sessionmaker as async_sessionmaker

from app.config import settings


def get_database_url() -> str:
    url = (settings.DATABASE_URL or "").strip().strip('"').strip("'")
    if url.startswith("DATABASE_URL="):
        url = url[len("DATABASE_URL="):].strip().strip('"').strip("'")
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+asyncpg://", 1)
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+asyncpg://", 1)
    return url


def alembic_database_url() -> str:
    """The same cleaned URL for Alembic. Its config reader treats '%' as interpolation, so a URL-encoded password
    ('%26' for '&') must be written as '%%26' there."""
    return get_database_url().replace("%", "%%")


IDLE_SECONDS = 10


def _check_idle_connections(engine) -> None:
    """Test a pooled connection before use only when it has been idle. The built-in check (`pool_pre_ping`) asks the
    database three things before every use; with the database a continent away that took longer than the query itself
    and kept one of the few connections busy (docs/91). A connection used a moment ago needs no test."""
    pool_events, dialect = engine.sync_engine, engine.sync_engine.dialect

    def _loop():
        try:
            return id(asyncio.get_running_loop())
        except RuntimeError:
            return None

    @event.listens_for(pool_events, "checkin")
    def _used(_connection, record):
        record.info["used"] = (time.monotonic(), _loop())

    @event.listens_for(pool_events, "checkout")
    def _still_open(connection, record, _proxy):
        used_at, loop = record.info.get("used", (None, None))
        if used_at is not None and loop != _loop():
            raise exc.DisconnectionError()  # opened by an event loop that is gone (tests): it can never answer here
        if used_at is None or time.monotonic() - used_at < IDLE_SECONDS:
            return
        try:
            dialect.do_ping(connection)
        except dialect.loaded_dbapi.Error as error:
            raise exc.InvalidatePoolError() from error  # the pool opens a new one and tries again


def _run_statements_directly(engine) -> None:
    """Switch off PostgreSQL's JIT on each new connection. It compiles a large query to machine code before running it,
    which pays off after seconds of work. For the staff reports it only added about 0.4 s to every request (docs/120)."""
    if engine.dialect.name != "postgresql":
        return

    @event.listens_for(engine.sync_engine, "connect")
    def _no_jit(connection, _record):
        connection.run_async(lambda driver: driver.execute("SET jit = off"))


async def only_reading(db) -> None:
    """Call first in a session that only reads: no BEGIN and ROLLBACK around the query, each a trip of its own.

    A session on a connection that somebody else opened (the tests) stays in that connection's transaction."""
    if isinstance(getattr(db, "bind", None), AsyncConnection):
        return
    await db.connection(execution_options={"isolation_level": "AUTOCOMMIT"})


def _build_engine(database_url: str):
    url = make_url(database_url)
    connect_args = {}
    pool_size, max_overflow = 10, 20
    if url.get_backend_name() == "postgresql":
        if url.port == 6543:
            connect_args["prepared_statement_cache_size"] = 0
        elif url.port in (None, 5432) and (url.host or "").lower().rstrip(".").endswith(".pooler.supabase.com"):
            # Session mode holds a server slot even when our connection is idle.
            # Two workers plus two draining during a rollout share 15 slots (docs/91).
            pool_size, max_overflow = 3, 0
    elif url.get_backend_name() == "sqlite":
        connect_args["check_same_thread"] = False

    return create_async_engine(
        url,
        echo=settings.APP_DEBUG,
        hide_parameters=True,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_timeout=30,
        pool_recycle=1800,
        connect_args=connect_args,
    )


try:
    engine = _build_engine(get_database_url())
    _check_idle_connections(engine)
    _run_statements_directly(engine)
    async_session_factory = async_sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
except Exception:
    engine = None
    async_session_factory = None


_saving_slots: WeakKeyDictionary = WeakKeyDictionary()  # event loop -> how many saves may run at once


def _slots() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    if loop not in _saving_slots:
        pool = engine.pool if engine is not None else None
        most = pool.size() + max(0, getattr(pool, "_max_overflow", 0)) if hasattr(pool, "size") else 1
        _saving_slots[loop] = asyncio.Semaphore(max(1, most - 1))
    return _saving_slots[loop]


@asynccontextmanager
async def saving_place():
    """Wait for a turn to save something the student is not waiting for. These saves always leave one connection for
    answers. Without this a rush of visitors made them wait at the pool instead, where a save that got no connection
    within 30 seconds was dropped (docs/91). Never take one inside another."""
    async with _slots():
        yield


@asynccontextmanager
async def saving_session():
    """A session for a save made after the student has the answer."""
    async with saving_place():
        async with async_session_factory() as session:
            yield session


async def get_db() -> AsyncSession:
    """Dependency that yields a database session."""
    async with async_session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
