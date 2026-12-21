from collections.abc import Awaitable, Callable
from typing import Any
import os
import httpx
from dotenv import load_dotenv

load_dotenv()

URL_SHORTENER_BASE_URL = os.getenv(
    "URL_SHORTENER_BASE_URL",
    "http://localhost:8080",
)

async def _get_url_shortener_json(
    path: str,
) -> dict[str, Any]:
    """
    Make a GET request to the real C# URL shortener.
    """

    url = f"{URL_SHORTENER_BASE_URL}{path}"

    async with httpx.AsyncClient(
        timeout=5.0,
    ) as client:
        response = await client.get(url)
        response.raise_for_status()

        return response.json()

async def _post_url_shortener_json(
    path: str,
) -> dict[str, Any]:
    """
    Make a POST request to the real C# URL shortener.
    """

    url = f"{URL_SHORTENER_BASE_URL}{path}"

    async with httpx.AsyncClient(
        timeout=5.0,
    ) as client:
        response = await client.post(url)
        response.raise_for_status()

        return response.json()
async def inject_cache_failure() -> dict[str, Any]:
    """
    Trigger the controlled demo cache failure
    in the C# URL shortener.
    """

    return await _post_url_shortener_json(
        "/internal/demo/cache/fail"
    )

async def recover_cache() -> dict[str, Any]:
    """
    Trigger the controlled demo cache recovery endpoint.

    IMPORTANT:
    This function is intentionally NOT exposed directly to the LLM.
    """

    return await _post_url_shortener_json(
        "/internal/demo/cache/recover"
    )

async def get_system_health() -> dict[str, Any]:
    """
    Retrieve overall health from the real C# URL shortener.
    """

    return await _get_url_shortener_json(
        "/internal/health"
    )

async def get_redirect_metrics() -> dict[str, Any]:
   """
    Retrieve redirect metrics from the real C# URL shortener.
   """

   return await _get_url_shortener_json(
        "/internal/metrics"
    )


async def get_cache_status() -> dict[str, Any]:
    """
    Retrieve cache health from the real C# URL shortener.
    """

    health = await _get_url_shortener_json(
        "/internal/health"
    )

    dependencies = health.get(
        "dependencies",
        {},
    )

    cache = dependencies.get(
        "cache",
        {},
    )

    return {
        "status": cache.get(
            "status",
            "unknown",
        ),
        "connected": cache.get(
            "connected",
            False,
        ),
        "source": "url-shortener-service",
    }

async def get_database_status() -> dict[str, Any]:
    """Return simulated primary database health information."""
    return {
        "status": "healthy",
        "active_connections": 84,
        "maximum_connections": 100,
        "average_query_latency_ms": 145,
        "cpu_percent": 79,
    }


async def get_recent_errors() -> dict[str, Any]:
    """Return simulated recent application errors."""
    return {
        "errors": [
            {
                "service": "redirect-service",
                "message": "Unable to connect to Redis",
                "count": 48,
            },
            {
                "service": "redirect-service",
                "message": "Falling back to primary database",
                "count": 45,
            },
        ]
    }


ToolFunction = Callable[[], Awaitable[dict[str, Any]]]


TOOLS: dict[str, ToolFunction] = {
    "get_system_health": get_system_health,
    "get_redirect_metrics": get_redirect_metrics,
    "get_cache_status": get_cache_status,
    }

LLM_TOOL_DEFINITIONS = [
    {
        "type": "function",
        "name": "get_system_health",
        "description": (
            "Get the overall health of the distributed URL shortener, "
            "including the redirect service, cache, and database."
        ),
        "parameters": {
            "type": "object",
            "properties": {},
            "required": [],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "get_redirect_metrics",
        "description": (
            "Get URL redirect performance metrics, including request volume, "
            "latency, error rate, and cache hit rate."
        ),
        "parameters": {
            "type": "object",
            "properties": {},
            "required": [],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "get_cache_status",
        "description": (
            "Get the health and connectivity status of the Redis cache."
        ),
        "parameters": {
            "type": "object",
            "properties": {},
            "required": [],
            "additionalProperties": False,
        },
    },
    ]

async def execute_tool(tool_name: str) -> dict[str, Any]:
    """
    Execute one of the registered tools by name.

    The agent will eventually use this function after the LLM
    requests a particular tool.
    """
    tool = TOOLS.get(tool_name)

    if tool is None:
        return {
            "success": False,
            "error": f"Unknown tool: {tool_name}",
        }

    try:
        result = await tool()

        return {
            "success": True,
            "tool": tool_name,
            "data": result,
        }
    except Exception as exc:
        return {
            "success": False,
            "tool": tool_name,
            "error": str(exc),
        }