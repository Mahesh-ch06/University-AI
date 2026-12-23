"""Async SQLAlchemy engine and session factory."""

from sqlalchemy.engine import make_url

try:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
except ImportError:
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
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
        pool_pre_ping=True,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_timeout=30,
        pool_recycle=1800,
        connect_args=connect_args,
    )


try:
    engine = _build_engine(get_database_url())
    async_session_factory = async_sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
except Exception:
    engine = None
    async_session_factory = None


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
