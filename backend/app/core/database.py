from collections.abc import Generator
from typing import Any, Optional

from app.core.config import settings

_engine = None
_SessionLocal = None


def get_engine():
    global _engine, _SessionLocal
    if _engine is None:
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        _engine = create_engine(settings.database_url, pool_pre_ping=True, future=True)
        _SessionLocal = sessionmaker(bind=_engine, autoflush=False, autocommit=False)
    return _engine


def get_session() -> Generator[Optional[Any], None, None]:
    """Yield a SQLAlchemy session when running against PostgreSQL, or None in demo mode."""
    if settings.tracker_use_inmemory_demo:
        yield None
        return
    get_engine()
    assert _SessionLocal is not None
    db = _SessionLocal()
    try:
        yield db
    finally:
        db.close()
