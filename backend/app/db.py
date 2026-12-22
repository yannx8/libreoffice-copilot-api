from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.engine import Connection

from .settings import get_settings

engine = create_engine(
    get_settings().database_url.get_secret_value(),
    pool_pre_ping=True,
    hide_parameters=True,
    connect_args={"connect_timeout": 3},
)


def get_connection() -> Iterator[Connection]:
    """One connection per request. Services commit explicitly; anything uncommitted is rolled back."""
    with engine.connect() as conn:
        yield conn
