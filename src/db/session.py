# ============================================
# Database Session Management
# Lazy initialization — engines created on first use
# ============================================
# NOTE: Async imports are deferred to avoid ImportError in Airflow,
# which pins SQLAlchemy 1.4 (no async_sessionmaker).
# ============================================

from __future__ import annotations

from collections.abc import AsyncGenerator
from functools import lru_cache
from typing import TYPE_CHECKING

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.config import get_settings
from src.db.models import Base

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


@lru_cache
def _get_async_engine():
    """Lazily create async engine on first use."""
    from sqlalchemy.ext.asyncio import create_async_engine

    settings = get_settings()
    return create_async_engine(
        settings.postgres.database_url,
        echo=settings.debug,
        pool_size=10,
        max_overflow=20,
    )


@lru_cache
def _get_async_session_factory():
    """Lazily create async session factory."""
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    return async_sessionmaker(
        bind=_get_async_engine(),
        class_=AsyncSession,
        expire_on_commit=False,
    )


@lru_cache
def _get_sync_engine():
    """Lazily create sync engine on first use."""
    settings = get_settings()
    return create_engine(
        settings.postgres.sync_database_url,
        echo=settings.debug,
        pool_size=5,
        max_overflow=10,
    )


@lru_cache
def _get_sync_session_factory():
    """Lazily create sync session factory."""
    return sessionmaker(bind=_get_sync_engine())


async def get_async_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency — provides async DB session."""
    from sqlalchemy.ext.asyncio import AsyncSession as _AsyncSession

    factory = _get_async_session_factory()
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


def get_sync_session():
    """Airflow/CLI dependency — provides sync DB session."""
    factory = _get_sync_session_factory()
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


async def init_db() -> None:
    """Create all tables. Called on app startup."""
    engine = _get_async_engine()
    async with engine.begin() as conn:  # type: ignore[attr-defined]
        await conn.run_sync(Base.metadata.create_all)


def init_db_sync() -> None:
    """Create all tables synchronously. Used by Alembic/CLI."""
    engine = _get_sync_engine()
    Base.metadata.create_all(bind=engine)
