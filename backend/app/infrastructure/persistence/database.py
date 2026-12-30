from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine
from sqlmodel import Session, SQLModel, create_engine

from app.config import get_settings
from app.infrastructure.persistence import models  # noqa: F401  (registra las tablas)
from app.infrastructure.persistence.migrations import normalize_database_url


@lru_cache
def get_engine() -> Engine:
    url = normalize_database_url(get_settings().database_url)
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    # Neon cierra las conexiones inactivas: sin pre_ping, la primera petición tras la pausa da 500.
    return create_engine(url, connect_args=connect_args, pool_pre_ping=True)


def init_db(engine: Engine | None = None) -> None:
    SQLModel.metadata.create_all(engine or get_engine())


def get_session() -> Iterator[Session]:
    with Session(get_engine()) as session:
        yield session
