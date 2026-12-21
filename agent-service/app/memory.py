import json
from typing import Any
import re


import psycopg
from psycopg.rows import dict_row

from app.database import get_database_url

STOP_WORDS = {
    "a",
    "an",
    "and",
    "are",
    "at",
    "be",
    "because",
    "for",
    "from",
    "how",
    "i",
    "in",
    "is",
    "it",
    "of",
    "on",
    "the",
    "to",
    "what",
    "when",
    "where",
    "why",
    "with",
}


TERM_EXPANSIONS = {
    "slow": {
        "latency",
        "performance",
        "delayed",
        "delay",
    },
    "latency": {
        "slow",
        "performance",
        "delay",
    },
    "redirect": {
        "redirects",
        "redirection",
    },
    "redirects": {
        "redirect",
        "redirection",
    },
    "cache": {
        "redis",
        "caching",
    },
    "redis": {
        "cache",
        "caching",
    },
    "database": {
        "db",
        "postgres",
        "postgresql",
    },
    "db": {
        "database",
        "postgres",
        "postgresql",
    },
    "error": {
        "errors",
        "failure",
        "failed",
        "exception",
        "unhealthy",
    },
    "failure": {
        "error",
        "failed",
        "unhealthy",
    },
}


def _extract_search_terms(query: str) -> set[str]:
    """
    Convert the user's question into useful retrieval terms.

    Example:
        "Why are redirects slow?"

    becomes roughly:
        {
            "redirects",
            "redirect",
            "redirection",
            "slow",
            "latency",
            "performance",
            "delay"
        }
    """

    words = set(
        re.findall(
            r"[a-zA-Z0-9_-]+",
            query.lower(),
        )
    )

    terms = {
        word
        for word in words
        if word not in STOP_WORDS and len(word) > 2
    }

    expanded_terms = set(terms)

    for term in terms:
        expanded_terms.update(
            TERM_EXPANSIONS.get(term, set())
        )

    return expanded_terms

def _score_memory(
    memory: dict[str, Any],
    search_terms: set[str],
) -> float:
    """
    Calculate how relevant one stored memory is to the current query.

    Matches in titles count more heavily than matches in summaries
    or structured details.
    """

    title = str(
        memory.get("title", "")
    ).lower()

    summary = str(
        memory.get("summary", "")
    ).lower()

    details = json.dumps(
        memory.get("details", {}),
        default=str,
    ).lower()

    score = 0.0

    for term in search_terms:
        if term in title:
            score += 4.0

        if term in summary:
            score += 2.0

        if term in details:
            score += 1.0

    return score

async def initialize_memory_table() -> None:
    """
    Create the persistent-memory table if it does not already exist.

    Running this function repeatedly is safe because it uses
    CREATE TABLE IF NOT EXISTS.
    """

    database_url = get_database_url()

    async with await psycopg.AsyncConnection.connect(
        database_url,
        connect_timeout=10,
    ) as connection:
        async with connection.cursor() as cursor:
            await cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS agent_memories (
                    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                    memory_type STRING NOT NULL,
                    service_name STRING NOT NULL,
                    title STRING NOT NULL,
                    summary STRING NOT NULL,
                    details JSONB NOT NULL DEFAULT '{}'::JSONB,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
                )
                """
            )

            await cursor.execute(
                """
                CREATE INDEX IF NOT EXISTS
                    agent_memories_service_created_idx
                ON agent_memories (
                    service_name,
                    created_at DESC
                )
                """
            )


async def save_memory(
    *,
    memory_type: str,
    service_name: str,
    title: str,
    summary: str,
    details: dict[str, Any],
) -> dict[str, Any]:
    """
    Save one persistent memory and return the stored record.
    """

    database_url = get_database_url()

    async with await psycopg.AsyncConnection.connect(
        database_url,
        connect_timeout=10,
        row_factory=dict_row,
    ) as connection:
        async with connection.cursor() as cursor:
            await cursor.execute(
                """
                INSERT INTO agent_memories (
                    memory_type,
                    service_name,
                    title,
                    summary,
                    details
                )
                VALUES (
                    %s,
                    %s,
                    %s,
                    %s,
                    %s::JSONB
                )
                RETURNING
                    id,
                    memory_type,
                    service_name,
                    title,
                    summary,
                    details,
                    created_at
                """,
                (
                    memory_type,
                    service_name,
                    title,
                    summary,
                    json.dumps(details),
                ),
            )

            row = await cursor.fetchone()

            if row is None:
                raise RuntimeError("CockroachDB did not return the saved memory.")

            return dict(row)


async def get_recent_memories(
    *,
    service_name: str,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """
    Retrieve the newest memories for a particular service.
    """

    database_url = get_database_url()

    safe_limit = max(1, min(limit, 100))

    async with await psycopg.AsyncConnection.connect(
        database_url,
        connect_timeout=10,
        row_factory=dict_row,
    ) as connection:
        async with connection.cursor() as cursor:
            await cursor.execute(
                """
                SELECT
                    id,
                    memory_type,
                    service_name,
                    title,
                    summary,
                    details,
                    created_at
                FROM agent_memories
                WHERE service_name = %s
                ORDER BY created_at DESC
                LIMIT %s
                """,
                (
                    service_name,
                    safe_limit,
                ),
            )

            rows = await cursor.fetchall()
            return [dict(row) for row in rows]

async def search_relevant_memories(
    *,
    query: str,
    service_name: str,
    limit: int = 5,
    candidate_limit: int = 100,
) -> list[dict[str, Any]]:
    """
    Retrieve a bounded set of memories from CockroachDB and rank
    them according to their relevance to the current investigation.

    This is the first retrieval implementation. A later version can
    replace the ranking layer with semantic/vector retrieval without
    changing the rest of the agent.
    """

    search_terms = _extract_search_terms(query)

    if not search_terms:
        return await get_recent_memories(
            service_name=service_name,
            limit=limit,
        )

    candidates = await get_recent_memories(
        service_name=service_name,
        limit=candidate_limit,
    )

    scored_memories: list[dict[str, Any]] = []

    for memory in candidates:
        relevance_score = _score_memory(
            memory,
            search_terms,
        )

        if relevance_score <= 0:
            continue

        ranked_memory = dict(memory)

        ranked_memory["relevance_score"] = relevance_score

        scored_memories.append(ranked_memory)

    scored_memories.sort(
        key=lambda memory: (
            memory["relevance_score"],
            memory["created_at"],
        ),
        reverse=True,
    )

    return scored_memories[:limit]

async def find_memory_by_fingerprint(
    *,
    service_name: str,
    fingerprint: str,
    candidate_limit: int = 100,
) -> dict[str, Any] | None:
    """
    Find an existing incident with the same fingerprint.

    For the hackathon version, we search recent memories in Python.
    This keeps the implementation simple and avoids another migration.
    """

    memories = await get_recent_memories(
        service_name=service_name,
        limit=candidate_limit,
    )

    for memory in memories:
        if memory.get("memory_type") != "incident":
            continue

        details = memory.get("details") or {}

        if details.get("incident_fingerprint") == fingerprint:
            return memory

    return None


async def update_memory(
    *,
    memory_id: str,
    summary: str,
    details: dict[str, Any],
) -> dict[str, Any]:
    """
    Update an existing persistent memory.
    """

    database_url = get_database_url()

    async with await psycopg.AsyncConnection.connect(
        database_url,
        connect_timeout=10,
        row_factory=dict_row,
    ) as connection:
        async with connection.cursor() as cursor:
            await cursor.execute(
                """
                UPDATE agent_memories
                SET
                    summary = %s,
                    details = %s::JSONB
                WHERE id = %s
                RETURNING
                    id,
                    memory_type,
                    service_name,
                    title,
                    summary,
                    details,
                    created_at
                """,
                (
                    summary,
                    json.dumps(details),
                    memory_id,
                ),
            )

            row = await cursor.fetchone()

            if row is None:
                raise RuntimeError(
                    f"Memory {memory_id} was not found."
                )

            return dict(row)
async def get_memory_by_id(
    memory_id: str,
) -> dict[str, Any] | None:
    """
    Retrieve one persistent memory by ID.
    """

    database_url = get_database_url()

    async with await psycopg.AsyncConnection.connect(
        database_url,
        connect_timeout=10,
        row_factory=dict_row,
    ) as connection:
        async with connection.cursor() as cursor:
            await cursor.execute(
                """
                SELECT
                    id,
                    memory_type,
                    service_name,
                    title,
                    summary,
                    details,
                    created_at
                FROM agent_memories
                WHERE id = %s
                """,
                (memory_id,),
            )

            row = await cursor.fetchone()

            return dict(row) if row else None