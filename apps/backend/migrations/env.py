from alembic import context
from app.db import Base, engine
from app import models  # noqa: F401; register domain metadata for autogeneration

if context.is_offline_mode():
    raise RuntimeError("Use online migrations; database credentials are read from environment")
else:
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()
