"""Alembic environment: migrations always run on a connection supplied by QuantCompile."""

from __future__ import annotations

from alembic import context
from sqlalchemy.engine import Connection

from quantcompile.persistence.models import Base

connection = context.config.attributes.get("connection")
if not isinstance(connection, Connection):
    raise RuntimeError("run migrations through quantcompile.persistence.database.migrate")

context.configure(
    connection=connection,
    target_metadata=Base.metadata,
    render_as_batch=True,
    transaction_per_migration=False,
)
with context.begin_transaction():
    context.run_migrations()
