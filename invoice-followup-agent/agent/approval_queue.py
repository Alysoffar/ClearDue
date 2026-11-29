"""Human-in-the-Loop (HITL) approval queue for high-stakes outbound communications."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal, Optional, Protocol
from uuid import uuid4

from agent.state import ApprovalItem

ApprovalActionType = Literal["FIRM_AR_NOTICE", "VENDOR_NEGOTIATION_REPLY"]
ApprovalResolution = Literal["APPROVE", "REJECT", "EDIT_AND_APPROVE"]


class ApprovalQueueProtocol(Protocol):
    """Abstract interface for HITL approval persistence."""

    def enqueue(
        self,
        action_type: ApprovalActionType,
        target_id: str,
        recipient: str,
        subject: str,
        draft_body: str,
        reason: str,
    ) -> ApprovalItem: ...

    def list_pending(self) -> list[ApprovalItem]: ...
    def approve(self, approval_id: str) -> ApprovalItem: ...
    def reject(self, approval_id: str) -> ApprovalItem: ...
    def edit_and_approve(self, approval_id: str, edited_body: str) -> ApprovalItem: ...
    def clear(self) -> None: ...


class InMemoryApprovalQueue:
    """Thread-safe in-memory HITL approval queue implementation."""

    def __init__(self) -> None:
        self._items: dict[str, ApprovalItem] = {}

    def _now_iso(self) -> str:
        return datetime.now(timezone.utc).isoformat()

    def enqueue(
        self,
        action_type: ApprovalActionType,
        target_id: str,
        recipient: str,
        subject: str,
        draft_body: str,
        reason: str,
    ) -> ApprovalItem:
        aid = f"HITL-{uuid4().hex[:8].upper()}"
        item = ApprovalItem(
            approval_id=aid,
            action_type=action_type,
            target_id=target_id,
            recipient=recipient,
            subject=subject,
            draft_body=draft_body,
            reason=reason,
            status="PENDING_APPROVAL",
            created_at=self._now_iso(),
        )
        self._items[aid] = item
        return item

    def list_pending(self) -> list[ApprovalItem]:
        return [item for item in self._items.values() if item.status == "PENDING_APPROVAL"]

    def _get(self, approval_id: str) -> ApprovalItem:
        if approval_id not in self._items:
            raise KeyError(f"Approval item '{approval_id}' not found.")
        return self._items[approval_id]

    def approve(self, approval_id: str) -> ApprovalItem:
        item = self._get(approval_id)
        updated = item.model_copy(update={"status": "APPROVED", "resolved_at": self._now_iso()})
        self._items[approval_id] = updated
        return updated

    def reject(self, approval_id: str) -> ApprovalItem:
        item = self._get(approval_id)
        updated = item.model_copy(update={"status": "REJECTED", "resolved_at": self._now_iso()})
        self._items[approval_id] = updated
        return updated

    def edit_and_approve(self, approval_id: str, edited_body: str) -> ApprovalItem:
        item = self._get(approval_id)
        updated = item.model_copy(
            update={"draft_body": edited_body, "status": "APPROVED", "resolved_at": self._now_iso()}
        )
        self._items[approval_id] = updated
        return updated

    def clear(self) -> None:
        self._items.clear()


_GLOBAL_QUEUE: InMemoryApprovalQueue = InMemoryApprovalQueue()


def get_approval_queue() -> InMemoryApprovalQueue:
    return _GLOBAL_QUEUE


def reset_approval_queue() -> None:
    _GLOBAL_QUEUE.clear()


def list_pending_approvals() -> list[dict[str, Any]]:
    """Return all PENDING_APPROVAL items as JSON-serializable dicts for FastAPI/UI."""
    return [item.model_dump() for item in _GLOBAL_QUEUE.list_pending()]


def resolve_approval(
    approval_id: str,
    decision: ApprovalResolution,
    edited_body: Optional[str] = None,
) -> dict[str, Any]:
    """Resolve a pending HITL approval item via APPROVE, REJECT, or EDIT_AND_APPROVE."""
    if decision == "APPROVE":
        return _GLOBAL_QUEUE.approve(approval_id).model_dump()
    if decision == "REJECT":
        return _GLOBAL_QUEUE.reject(approval_id).model_dump()
    if decision == "EDIT_AND_APPROVE":
        if not edited_body:
            raise ValueError("edited_body is required for EDIT_AND_APPROVE.")
        return _GLOBAL_QUEUE.edit_and_approve(approval_id, edited_body).model_dump()
    raise ValueError(f"Unsupported approval decision: {decision}")
