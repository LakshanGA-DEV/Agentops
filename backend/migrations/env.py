"""Alembic environment. The database address always comes from AGENTOPS_DATABASE_URL, never from a file."""

from alembic import context

from agentops_server import models  # noqa: F401  (registers the tables)
from agentops_server.config import get_settings
from agentops_server.db import Base, UTCDateTime, make_engine

target_metadata = Base.metadata


def render_item(type_: str, obj: object, autogen_context: object) -> str | bool:
    """Write our UTC column type as a plain DateTime, so migrations do not import application code."""
    if type_ == "type" and isinstance(obj, UTCDateTime):
        return "sa.DateTime(timezone=True)"
    return False


options = {"target_metadata": target_metadata, "render_as_batch": True, "render_item": render_item}

if context.is_offline_mode():
    context.configure(url=get_settings().db_url, literal_binds=True, **options)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = make_engine(get_settings().db_url)
    with engine.connect() as connection:
        sqlite = connection.dialect.name == "sqlite"
        if sqlite:
            # SQLite changes a column by rebuilding its table. With foreign keys on, dropping the old copy would
            # cascade and delete every dependent row. This setting only works outside a transaction.
            connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
            connection.commit()
        context.configure(connection=connection, **options)
        with context.begin_transaction():
            context.run_migrations()
        if sqlite:
            broken = connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
            if broken:
                raise RuntimeError(f"The migration left {len(broken)} broken references. Restore your backup.")
    engine.dispose()
