from alembic import context
from sqlalchemy import Connection, create_engine

from grip.db.models import Base
from grip.settings import Settings


def run(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


connection = context.config.attributes.get("connection")
if connection is not None:
    run(connection)
else:
    engine = create_engine(Settings().database_url)
    with engine.connect() as own_connection:
        run(own_connection)
