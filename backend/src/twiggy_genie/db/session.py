from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from twiggy_genie.core.config import get_settings

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def get_engine() -> AsyncEngine:
    """Create the async engine lazily, on first use.

    Importing this module must not require DATABASE_URL or any other
    configuration, so tests, CLI help, and Alembic scaffolding can import
    the application safely.
    """
    global _engine, _session_factory
    if _engine is None:
        settings = get_settings()
        _engine = create_async_engine(
            settings.database_url.get_secret_value(),
            pool_pre_ping=True,
            pool_size=5,
            max_overflow=5,
        )
        _session_factory = async_sessionmaker(
            bind=_engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    get_engine()
    assert _session_factory is not None  # noqa: S101 - set together with _engine
    return _session_factory


def reset_engine() -> None:
    """Drop cached engine/factory (used by tests)."""
    global _engine, _session_factory
    _engine = None
    _session_factory = None


async def get_db():
    async with get_session_factory()() as session:
        yield session
