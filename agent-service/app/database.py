import os
from typing import Any

import psycopg
from dotenv import load_dotenv


load_dotenv()


class DatabaseConfigurationError(RuntimeError):
    """Raised when required database configuration is missing."""


def get_database_url() -> str:
    """Return the CockroachDB connection string."""

    database_url = os.getenv("COCKROACH_DATABASE_URL")

    if not database_url:
        raise DatabaseConfigurationError(
            "COCKROACH_DATABASE_URL is missing from the .env file."
        )

    return database_url


async def test_database_connection() -> dict[str, Any]:
    """
    Connect to CockroachDB and return basic database information.

    This function performs a read-only query. It does not create,
    modify, or delete any data.
    """

    database_url = get_database_url()

    connection = await psycopg.AsyncConnection.connect(
        database_url,
        connect_timeout=10,
    )

    try:
        async with connection.cursor() as cursor:
            await cursor.execute(
                """
                SELECT
                    current_database(),
                    current_user,
                    now()
                """
            )

            row = await cursor.fetchone()

            if row is None:
                raise RuntimeError(
                    "CockroachDB returned no connection information."
                )

            database_name, database_user, database_time = row

            return {
                "connected": True,
                "database": database_name,
                "user": database_user,
                "database_time": database_time.isoformat(),
            }

    finally:
        await connection.close()