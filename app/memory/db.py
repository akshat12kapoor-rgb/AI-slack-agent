from collections.abc import Iterator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config.settings import get_settings
from app.memory.models import Base


def create_db_engine(database_url: str | None = None) -> Engine:
    url = database_url or get_settings().database_url
    return create_engine(url, pool_pre_ping=True)


_engine = create_db_engine()
SessionLocal = sessionmaker(bind=_engine, expire_on_commit=False)


def init_db(engine: Engine | None = None) -> None:
    Base.metadata.create_all(bind=engine or _engine)


def get_session() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
