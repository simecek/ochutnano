from functools import lru_cache
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine
from sqlmodel import create_engine

from app.config import settings

ROOT = Path(__file__).resolve().parent.parent


@lru_cache
def get_engine() -> Engine:
    return create_engine(
        settings.sqlalchemy_url,
        # Neon goes to sleep after 5 idle minutes and drops connections: test them before use.
        pool_pre_ping=True,
        pool_size=3,
        max_overflow=2,
        connect_args={
            "connect_timeout": 15,
            # Neon's pooled address shares connections, so don't keep prepared statements on them.
            "prepare_threshold": None,
        },
    )


def migrate() -> None:
    """Bring the database up to date. Safe to run on every start."""
    config = Config(ROOT / "alembic.ini")
    config.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(config, "head")
