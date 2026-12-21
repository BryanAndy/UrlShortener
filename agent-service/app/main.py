from typing import Any, Literal
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from fastapi.responses import FileResponse
from app.agent import AgentConfigurationError, UrlShortenerAgent
from app.tools import (
    TOOLS,
    execute_tool,
    get_cache_status,
    inject_cache_failure,
    get_redirect_metrics,
    recover_cache,
)

from app.database import (
    DatabaseConfigurationError,
    test_database_connection,
)

from app.memory import (
    get_memory_by_id,
    get_recent_memories,
    initialize_memory_table,
    save_memory,
    update_memory,
)

from app.gemini_client import (
    client,
    GEMINI_MODEL,
)

app = FastAPI(
    title="URL Shortener Reliability Agent",
    description=(
        "A Python agent that investigates a distributed URL shortener "
        "and stores persistent memories in CockroachDB."
    ),
    version="0.2.0",
)

class RemediationRequest(BaseModel):
    action: Literal["recover_cache"]
    approved: bool
    memory_id: str

class InvestigationRequest(BaseModel):
    message: str = Field(
        min_length=3,
        max_length=2000,
        description="The operational question for the reliability agent.",
    )

class MemoryCreateRequest(BaseModel):
    memory_type: str = Field(
        min_length=2,
        max_length=50,
    )
    service_name: str = Field(
        default="url-shortener",
        min_length=2,
        max_length=100,
    )
    title: str = Field(
        min_length=3,
        max_length=250,
    )
    summary: str = Field(
        min_length=3,
        max_length=2000,
    )
    details: dict[str, Any] = Field(default_factory=dict)

@app.get("/health")
async def health_check() -> dict[str, str]:
    """Return the current health of the agent service."""
    return {
        "status": "healthy",
        "service": "url-shortener-agent",
        "version": "0.2.0",
    }


@app.get("/debug/tools")
async def list_tools() -> dict[str, list[str]]:
    """List the tools currently available to the agent."""
    return {
        "tools": list(TOOLS.keys()),
    }


@app.get("/debug/tools/{tool_name}")
async def test_tool(tool_name: str) -> dict[str, Any]:
    """Manually execute one agent tool."""
    result = await execute_tool(tool_name)

    if not result["success"]:
        raise HTTPException(
            status_code=404,
            detail=result["error"],
        )

    return result

@app.get("/")
async def demo_ui():
    return FileResponse(
        "app/static/index.html"
    )

@app.post("/agent/investigate")
async def investigate(
    request: InvestigationRequest,
) -> dict[str, Any]:
    """
    Ask the reliability agent to investigate the URL shortener.
    """

    try:
        agent = UrlShortenerAgent()
        return await agent.investigate(request.message)

    except AgentConfigurationError as exc:
        raise HTTPException(
            status_code=500,
            detail=str(exc),
        ) from exc

    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Agent request failed: {exc}",
        ) from exc
@app.post("/demo/cache/fail")
async def demo_cache_fail():
    return await inject_cache_failure()


@app.post("/demo/reset")
async def demo_reset():
    return await recover_cache()

@app.get("/debug/database")
async def test_database() -> dict[str, Any]:
    """Verify that the agent can connect to CockroachDB."""

    try:
        return await test_database_connection()

    except DatabaseConfigurationError as exc:
        raise HTTPException(
            status_code=500,
            detail=str(exc),
        ) from exc

    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"CockroachDB connection failed: {exc}",
        ) from exc

@app.get("/debug/gemini")
async def debug_gemini():
    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=(
            "Reply with exactly: "
            "Gemini reliability agent ready"
        ),
    )

    return {
        "model": GEMINI_MODEL,
        "response": response.text,
    }

@app.post("/debug/memory/initialize")
async def initialize_memory() -> dict[str, str]:
    """Create the agent memory table in CockroachDB."""

    try:
        await initialize_memory_table()

        return {
            "status": "ready",
            "table": "agent_memories",
        }

    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Memory initialization failed: {exc}",
        ) from exc


@app.post("/debug/memories")
async def create_memory(
    request: MemoryCreateRequest,
) -> dict[str, Any]:
    """Manually save a memory for development testing."""

    try:
        return await save_memory(
            memory_type=request.memory_type,
            service_name=request.service_name,
            title=request.title,
            summary=request.summary,
            details=request.details,
        )

    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Saving memory failed: {exc}",
        ) from exc


@app.get("/debug/memories")
async def list_memories(
    service_name: str = "url-shortener",
    limit: int = 10,
) -> dict[str, Any]:
    """Retrieve recently stored agent memories."""

    try:
        memories = await get_recent_memories(
            service_name=service_name,
            limit=limit,
        )

        return {
            "count": len(memories),
            "memories": memories,
        }

    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Retrieving memories failed: {exc}",
        ) from exc

@app.post("/agent/remediate")
async def remediate(
    request: RemediationRequest,
) -> dict[str, Any]:
    """
    Execute an approved remediation, verify its effect,
    and persist the outcome into the incident memory.
    """

    if not request.approved:
        return {
            "executed": False,
            "verified": False,
            "action": request.action,
            "memory_id": request.memory_id,
            "reason": "Explicit approval was not provided.",
        }

    try:
        memory = await get_memory_by_id(
            request.memory_id
        )

        if memory is None:
            raise HTTPException(
                status_code=404,
                detail="Incident memory was not found.",
            )

        # 1. Execute allowlisted remediation.
        if request.action == "recover_cache":
            action_result = await recover_cache()
        else:
            raise HTTPException(
                status_code=400,
                detail="Unsupported remediation action.",
            )

        # 2. Verify current state AFTER remediation.
        cache_after = await get_cache_status()
        metrics_after = await get_redirect_metrics()

        cache_status = str(
            cache_after.get("status", "")
        ).lower()

        cache_connected = cache_after.get(
            "connected"
        )

        p95_latency = metrics_after.get(
            "p95LatencyMs"
        )

        cache_recovered = (
            cache_status == "healthy"
            and cache_connected is True
        )

        performance_recovered = (
            isinstance(p95_latency, (int, float))
            and p95_latency < 500
        )

        recovery_succeeded = (
            cache_recovered
            and performance_recovered
        )

        now = datetime.now(
            timezone.utc
        ).isoformat()

        # 3. Update existing memory.
        details = dict(
            memory.get("details") or {}
        )

        remediation_history = list(
            details.get(
                "remediation_history",
                [],
            )
        )

        remediation_history.append(
            {
                "action": request.action,
                "approved": True,
                "executed_at": now,
                "execution_result": action_result,
                "verification": {
                    "cache": cache_after,
                    "metrics": metrics_after,
                },
                "outcome": (
                    "successful"
                    if recovery_succeeded
                    else "failed"
                ),
            }
        )

        details.update(
            {
                "status": (
                    "resolved"
                    if recovery_succeeded
                    else "remediation_failed"
                ),
                "last_action": request.action,
                "last_action_at": now,
                "last_outcome": (
                    "successful"
                    if recovery_succeeded
                    else "failed"
                ),
                "remediation_history": remediation_history,
            }
        )

        if recovery_succeeded:
            details["resolved_at"] = now

        updated_memory = await update_memory(
            memory_id=request.memory_id,
            summary=memory["summary"],
            details=details,
        )

        return {
            "executed": True,
            "verified": True,
            "action": request.action,
            "memory_id": str(
                updated_memory["id"]
            ),
            "action_result": action_result,
            "verification": {
                "cache": cache_after,
                "metrics": metrics_after,
            },
            "recovery_succeeded": recovery_succeeded,
            "incident_status": details["status"],
        }

    except HTTPException:
        raise

    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=(
                "Remediation or verification failed: "
                f"{exc}"
            ),
        ) from exc