from alembic import context
from sqlalchemy import create_engine

import app.models  # noqa: F401
from app.config import get_settings
from app.database.session import Base

config = context.config
url = config.attributes.get("url") or get_settings().database_url
# LangGraph owns its checkpoint tables; keep autogenerate away from them.
IGNORED = {"checkpoints", "checkpoint_blobs", "checkpoint_writes", "checkpoint_migrations"}


def include_name(name, type_, parent_names):
    return not (type_ == "table" and name in IGNORED)


with create_engine(url).connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata, include_name=include_name)
    with context.begin_transaction():
        context.run_migrations()
