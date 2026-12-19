import os

from alembic import context
from sqlalchemy import create_engine

engine = create_engine(os.environ["DATABASE_URL"].replace("postgresql://", "postgresql+psycopg://"))
with engine.begin() as conn:
    conn.exec_driver_sql(
        "SET LOCAL search_path TO " + conn.dialect.identifier_preparer.quote(os.environ["SERVICE"])
    )
    context.configure(connection=conn, version_table_schema=os.environ["SERVICE"])
    context.run_migrations()
