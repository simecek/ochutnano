from alembic import context
from sqlalchemy import text
from sqlmodel import SQLModel

from app import models  # noqa: F401  (registers the tables)
from app.db import get_engine

# Any fixed number. Two copies of the app starting at once must not migrate at the same time.
MIGRATION_LOCK = 20261223

if context.is_offline_mode():
    raise SystemExit("Offline mode is not supported")

with get_engine().connect() as connection:
    context.configure(connection=connection, target_metadata=SQLModel.metadata)
    with context.begin_transaction():
        # Released automatically at the end of the transaction, so it also works through a pooler.
        connection.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": MIGRATION_LOCK})
        context.run_migrations()
