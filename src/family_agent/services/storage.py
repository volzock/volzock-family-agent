"""One pool per service. Connections never span a model call or a confirmation."""

import os
from functools import lru_cache

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool


@lru_cache
def pool():
    return ConnectionPool(
        os.environ["DATABASE_URL"],
        min_size=1,
        max_size=6,
        kwargs={"row_factory": dict_row},
        timeout=8,
        open=True,
    )


class StateDatabase:
    """Compatibility for the short DB-API statements in SessionStore and HitlStore."""

    def execute(self, query, args=()):
        with pool().connection() as conn:
            return conn.execute(query.replace("?", "%s"), args)

    def commit(self):
        # Each statement above has its own transaction.
        pass
