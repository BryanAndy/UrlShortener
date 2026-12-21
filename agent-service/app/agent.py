import json
import os
from typing import Any
import hashlib
from datetime import datetime, timezone
import asyncio

from dotenv import load_dotenv
# from openai import AsyncOpenAI

from app.gemini_client import client, GEMINI_MODEL
from app.prompts import SYSTEM_PROMPT
from app.tools import TOOLS, execute_tool
from app.tools import LLM_TOOL_DEFINITIONS
from app.memory import (
    find_memory_by_fingerprint,
    save_memory,
    search_relevant_memories,
    update_memory,
)


load_dotenv()


class AgentConfigurationError(RuntimeError):
    """Raised when required agent configuration is missing."""


class UrlShortenerAgent:
    """
    Reliability agent that uses an LLM to select diagnostic tools.

    The agent repeatedly:
    1. Sends the current investigation to the model.
    2. Checks whether the model requested any tools.
    3. Executes those tools.
    4. Returns the results to the model.
    5. Stops when the model produces a final answer.
    """

    def __init__(self):
       self.model = GEMINI_MODEL        
       self.max_steps = 6
    async def _ask_gemini(
	   self, 
        prompt: str,
    ) -> dict[str, Any]:
	
        """
        Ask Gemini for the next agent decision.
    
        Gemini must either request an allowlisted diagnostic tool
        or return a final diagnosis.
        """
    
        response = await self._generate_with_retry(
                        prompt
                    )
    
        text = (response.text or "").strip()
    
        # Gemini may occasionally wrap JSON in Markdown fences.
        if text.startswith("```"):
            lines = text.splitlines()
    
            if lines:
                lines = lines[1:]
    
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
    
            text = "\n".join(lines).strip()
    
        try:
            return json.loads(text)
    
        except json.JSONDecodeError:
            # Safe fallback: treat unexpected natural-language output
            # as a final answer rather than executing anything.
            return {
                "type": "final",
                "answer": text,
            }
    def _build_gemini_prompt(
        self,
        user_message: str,
        memories: list[dict[str, Any]],
        tool_observations: list[dict[str, Any]],
        ) -> str:

        memory_context = json.dumps(
            memories,
            indent=2,
            default=str,
        )

        observation_context = json.dumps(
            tool_observations,
            indent=2,
            default=str,
        )

        available_tools = list(TOOLS.keys())

        return f"""
            {SYSTEM_PROMPT}
            
            You are operating as an autonomous reliability investigation agent.
            
            USER REQUEST:
            {user_message}
            
            RELEVANT PERSISTENT MEMORIES:
            {memory_context}
            
            CURRENT TOOL OBSERVATIONS:
            {observation_context}
            
            AVAILABLE DIAGNOSTIC TOOLS:
            {available_tools}
            
            IMPORTANT RULES:
            
            1. Historical memory is context, not proof of the current root cause.
            2. Use current tools before making claims about current system health.
            3. You may only request tools listed in AVAILABLE DIAGNOSTIC TOOLS.
            4. Do not invent commands, tools, observations, metrics, or failures.
            5. Do not execute remediation. Remediation requires a separate
               human-approval workflow.
            6. Once you have enough current evidence, return a concise diagnosis.
            7. Return JSON ONLY.
            8. Never infer the specific technology behind a dependency unless
               current tool output identifies it.
            
            9. Do not infer database behavior, database load, or fallback traffic
               unless a diagnostic tool provides that evidence.
            
            10. Prefer "cache dependency" over a vendor or technology name when
                the provider is unknown.
            
            To request a tool:
            
            {{
                "type": "tool_call",
                "tool_name": "get_system_health"
            }}
            
            To finish:
            
            {{
                "type": "final",
                "answer": "Your evidence-based diagnosis here."
            }}
            """    
    @staticmethod
    def _contains_incident_signal(value: Any) -> bool:
        """
        Recursively inspect tool output for signals that something is wrong.
    
        This prevents normal healthy investigations from being stored
        as incidents.
        """
    
        unhealthy_states = {
            "unhealthy",
            "degraded",
            "failed",
            "down",
            "unavailable",
            "critical",
        }
    
        if isinstance(value, dict):
            for key, item in value.items():
                normalized_key = str(key).lower()
    
                if normalized_key == "status":
                    if str(item).lower() in unhealthy_states:
                        return True
    
                if normalized_key == "connected" and item is False:
                    return True
    
                if normalized_key == "error" and item:
                    return True
    
                if normalized_key == "errors" and item:
                    return True
    
                if UrlShortenerAgent._contains_incident_signal(item):
                    return True
    
        elif isinstance(value, list):
            return any(
                UrlShortenerAgent._contains_incident_signal(item)
                for item in value
            )
    
        return False


    @staticmethod
    def _build_incident_title(user_message: str) -> str:
        """
        Produce a short title without making another LLM request.
        """
    
        normalized = " ".join(user_message.split())
    
        if len(normalized) > 180:
            normalized = normalized[:177] + "..."
    
        return f"URL shortener incident: {normalized}"
    async def investigate(self, user_message: str) -> dict[str, Any]:
        """
        Investigate a URL-shortener problem using:
        - persistent memories
        - current diagnostic tools
        """
    
        memories = await search_relevant_memories(
            query=user_message,
            service_name="url-shortener",
            limit=5,
        )
    
        tool_observations: list[dict[str, Any]] = []
        tools_used: list[str] = []
        
        final_answer = None
        step_number = 0
        
        for step_number in range(1, 7):
        
            prompt = self._build_gemini_prompt(
                user_message=user_message,
                memories=memories,
                tool_observations=tool_observations,
            )
        
            decision = await self._ask_gemini(
                prompt
            )
        
            decision_type = decision.get("type")
        
            # Gemini wants to investigate further.
            if decision_type == "tool_call":
        
                tool_name = decision.get(
                    "tool_name"
                )
        
                # Safety boundary:
                # Gemini cannot invent executable tools.
                if tool_name not in TOOLS:
                    tool_observations.append(
                        {
                            "tool": tool_name,
                            "result": {
                                "success": False,
                                "error": (
                                    "Tool is not allowlisted."
                                ),
                            },
                        }
                    )
        
                    continue
        
                result = await execute_tool(
                    tool_name
                )
        
                tools_used.append(
                    tool_name
                )
        
                tool_observations.append(
                    {
                        "tool": tool_name,
                        "result": result,
                    }
                )
                
                print("TOOLS USED:", set(tools_used))
                print("TOOLS AVAILABLE:", set(TOOLS.keys()))
                print(
                    "ALL TOOLS USED:",
                    set(tools_used) == set(TOOLS.keys())
                )
                if set(tools_used) == set(TOOLS.keys()):
                    print("ENTERED FIX 3")
                    final_answer = await self._ask_gemini_for_final(
                    user_message=user_message,
                    memories=memories,
                    tool_observations=tool_observations,
                    )
                    
                    print("FINAL ANSWER CREATED:", final_answer)
                    break
                
                continue
        
            # Gemini believes it has enough evidence.
            if decision_type == "final":
        
                final_answer = decision.get(
                    "answer",
                    "Investigation completed.",
                )
        
                break
        
            # Unexpected decision format.
            tool_observations.append(
                {
                    "tool": "agent_control",
                    "result": {
                        "success": False,
                        "error": (
                            "Gemini returned an invalid "
                            "agent decision."
                        ),
                    },
                }
            )
            
        if final_answer is None:
            final_answer = (
                "The investigation reached its maximum "
                "number of steps before a final diagnosis."
            )
        memory_saved = False
        memory_action = None
        memory_id = None
        memory_error = None
        
        recommended_action = self._recommend_action(
            tool_observations
        )
        
        if self._contains_incident_signal(tool_observations):
            try:
                fingerprint = self._build_incident_fingerprint(
                    tool_observations
                )
        
                existing_memory = await find_memory_by_fingerprint(
                    service_name="url-shortener",
                    fingerprint=fingerprint,
                )
        
                now = datetime.now(
                    timezone.utc
                ).isoformat()
        
                if existing_memory:
                    details = dict(
                        existing_memory.get("details") or {}
                    )
        
                    details["incident_fingerprint"] = fingerprint
                    details["status"] = "diagnosed"
                    details["last_seen"] = now
                    details["occurrence_count"] = (
                        int(details.get("occurrence_count", 1)) + 1
                    )
                    details["latest_question"] = user_message
                    details["tools_used"] = tools_used
                    details["observations"] = tool_observations
        
                    updated_memory = await update_memory(
                        memory_id=str(existing_memory["id"]),
                        summary=final_answer,
                        details=details,
                    )
        
                    memory_id = str(updated_memory["id"])
                    memory_saved = True
                    memory_action = "updated"
        
                else:
                    details = {
                        "incident_fingerprint": fingerprint,
                        "status": "diagnosed",
                        "occurrence_count": 1,
                        "first_seen": now,
                        "last_seen": now,
                        "question": user_message,
                        "tools_used": tools_used,
                        "observations": tool_observations,
                    }
        
                    saved_memory = await save_memory(
                        memory_type="incident",
                        service_name="url-shortener",
                        title=self._build_incident_title(
                            user_message
                        ),
                        summary=final_answer,
                        details=details,
                    )
        
                    memory_id = str(saved_memory["id"])
                    memory_saved = True
                    memory_action = "created"
        
            except Exception as exc:
                memory_error = str(exc)
        return {
            "answer": final_answer,
            "tools_used": tools_used,
            "steps": step_number,
            "memories_loaded": len(memories),
            "memories_retrieved": [
                {
                    "id": str(memory["id"]),
                    "title": memory["title"],
                    "relevance_score": memory.get(
                        "relevance_score",
                        0,
                    ),
                }
                for memory in memories
            ],
            "recommended_action": recommended_action,

            "memory_saved": memory_saved,
            "memory_action": memory_action,
            "memory_id": memory_id,
            "memory_error": memory_error,
        }
    @staticmethod
    def _build_incident_fingerprint(
        tool_observations: list[dict[str, Any]],
    ) -> str:
        """
        Build a stable identifier for a recurring operational problem.
    
        Prefer strong failure signals such as a disconnected dependency.
        """
    
        signals: list[str] = []
    
        # Strongest signal: disconnected dependency.
        for observation in tool_observations:
            tool_name = observation.get("tool", "unknown")
    
            result = observation.get("result", {})
            data = result.get("data", {})
    
            if not isinstance(data, dict):
                continue
    
            if data.get("connected") is False:
                signals.append(
                    "|".join(
                        [
                            str(tool_name),
                            "connected=false",
                            str(data.get("provider", "")),
                            str(data.get("error", "")),
                        ]
                    )
                )
    
        # Fallback to explicit unhealthy statuses.
        if not signals:
            for observation in tool_observations:
                tool_name = observation.get("tool", "unknown")
    
                result = observation.get("result", {})
                data = result.get("data", {})
    
                if not isinstance(data, dict):
                    continue
    
                status = str(
                    data.get("status", "")
                ).lower()
    
                if status in {
                    "unhealthy",
                    "degraded",
                    "failed",
                    "down",
                    "unavailable",
                    "critical",
                }:
                    signals.append(
                        f"{tool_name}|status={status}"
                    )
    
        # Last-resort fingerprint.
        if not signals:
            signals.append("unknown-operational-incident")
    
        canonical = "||".join(sorted(signals))
    
        return hashlib.sha256(
            canonical.encode("utf-8")
        ).hexdigest()[:24]
    
    async def _ask_gemini_for_final(
            self,
            user_message: str,
            memories: list[dict[str, Any]],
            tool_observations: list[dict[str, Any]],
        ) -> str:

            prompt = f"""
        {SYSTEM_PROMPT}
        
        The diagnostic phase is complete.
        
        USER REQUEST:
        {user_message}
        
        RELEVANT PERSISTENT MEMORIES:
        {json.dumps(memories, indent=2, default=str)}
        
        CURRENT VERIFIED TOOL OBSERVATIONS:
        {json.dumps(tool_observations, indent=2, default=str)}
        
        Using ONLY the evidence above, provide the final diagnosis.
        
        Explain:
        - current system state,
        - strongest evidence,
        - likely root cause,
        - whether historical memory supports the diagnosis,
        - recommended next action.
        
        IMPORTANT EVIDENCE RULES:

        - Refer to the dependency as "cache" or "cache dependency"
          unless current tool output explicitly identifies a specific
          technology or provider.
        
        - Do not call the cache Redis unless current evidence explicitly
          says it is Redis.
        
        - Do not make claims about database load, database fallback,
          database health, or database bottlenecks unless a current tool
          directly observed them.
        
        - Historical memory may guide the investigation, but it is not
          proof of the current incident.
        
        - Clearly distinguish verified facts from hypotheses.
        
        - Do not invent infrastructure components that are not present
          in the current observations.
        
        Do not request additional tools.
        Do not claim remediation has already occurred.
        """
        
            response = await self._generate_with_retry(prompt)
        
            return (
                response.text
                or "Investigation completed."
            ).strip()
    
    @staticmethod
    def _recommend_action(
        tool_observations: list[dict[str, Any]],
    ) -> dict[str, Any] | None:
        """
        Determine whether the current evidence supports a safe,
        predefined remediation action.
    
        The LLM does not choose executable arbitrary commands.
        """
    
        for observation in tool_observations:
            if observation.get("tool") != "get_cache_status":
                continue
    
            result = observation.get("result", {})
            data = result.get("data", {})
    
            if not isinstance(data, dict):
                continue
    
            cache_status = str(
                data.get("status", "")
            ).lower()
    
            connected = data.get("connected")
    
            if (
                cache_status == "unhealthy"
                or connected is False
            ):
                return {
                    "action": "recover_cache",
                    "description": (
                        "Recover the cache dependency and restore "
                        "normal URL-shortener performance."
                    ),
                    "approval_required": True,
                }
    
        return None
    
    async def _generate_with_retry(
                self,
                prompt: str,
                max_attempts: int = 4,
            ):
        """
        Call Gemini with exponential backoff for temporary
        service-unavailable errors.
        """

        last_error = None
    
        for attempt in range(max_attempts):
            try:
                return await asyncio.to_thread(
                    client.models.generate_content,
                    model=GEMINI_MODEL,
                    contents=prompt,
                )
    
            except Exception as exc:
                last_error = exc
    
                error_text = str(exc).lower()
    
                temporary_error = (
                    "503" in error_text
                    or "unavailable" in error_text
                    or "high demand" in error_text
                )
    
                if not temporary_error:
                    raise
    
                if attempt == max_attempts - 1:
                    break
    
                delay_seconds = 2 ** attempt
    
                await asyncio.sleep(delay_seconds)
    
        raise last_error