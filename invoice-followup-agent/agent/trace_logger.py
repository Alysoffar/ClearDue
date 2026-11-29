"""Structured JSON trace logger supporting guardrails, priority upgrades, and HITL events."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Optional

from agent.state import TraceEvent, TracePhase


class TraceLogger:
    """Records structured, JSON-serializable execution traces for the agent."""

    def __init__(self) -> None:
        self._steps: list[dict[str, Any]] = []

    def _now_iso(self) -> str:
        return datetime.now(timezone.utc).isoformat()

    def log(
        self,
        phase: TracePhase,
        output: str | dict[str, Any],
        tool_name: Optional[str] = None,
        tool_input: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Append a validated TraceEvent and return it as a JSON-serializable dict."""
        event = TraceEvent(
            step=len(self._steps) + 1,
            timestamp=self._now_iso(),
            phase=phase,
            tool_name=tool_name,
            tool_input=tool_input,
            output=output,
        )
        entry = event.model_dump()
        self._steps.append(entry)
        return entry

    def log_thought(self, thought: str) -> dict[str, Any]:
        return self.log(phase="THOUGHT", output=thought)

    def log_tool_call(self, tool_name: str, tool_input: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        return self.log(phase="TOOL_CALL", tool_name=tool_name, tool_input=tool_input or {}, output=f"Invoking {tool_name}")

    def log_observation(
        self, tool_name: str, output: str | dict[str, Any], tool_input: Optional[dict[str, Any]] = None
    ) -> dict[str, Any]:
        return self.log(phase="OBSERVATION", tool_name=tool_name, tool_input=tool_input, output=output)

    def log_guardrail(
        self, message: str, tool_name: Optional[str] = None, tool_input: Optional[dict[str, Any]] = None
    ) -> dict[str, Any]:
        return self.log(phase="GUARDRAIL", tool_name=tool_name, tool_input=tool_input, output=message)

    def log_priority_upgraded(self, resp_id: str, old_urgency: str, new_urgency: str, reason: str) -> dict[str, Any]:
        return self.log(
            phase="PRIORITY_UPGRADED",
            tool_name="update_responsibility_urgency",
            tool_input={"responsibility_id": resp_id, "new_urgency": new_urgency},
            output=f"Upgraded {resp_id} from {old_urgency} to {new_urgency}: {reason}",
        )

    def log_hitl_queued(self, approval_item: dict[str, Any]) -> dict[str, Any]:
        return self.log(
            phase="HITL_QUEUED",
            tool_name=approval_item.get("action_type"),
            tool_input={"target_id": approval_item.get("target_id")},
            output=approval_item,
        )

    def log_final_action(self, summary: str | dict[str, Any]) -> dict[str, Any]:
        return self.log(phase="FINAL_ACTION", output=summary)

    def get_trace(self) -> list[dict[str, Any]]:
        return list(self._steps)

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self._steps, indent=indent, default=str)

    def clear(self) -> None:
        self._steps.clear()
