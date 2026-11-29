"""Pydantic domain models and LangGraph AgentState definition."""

from __future__ import annotations

from typing import Annotated, Any, Literal, Optional
from typing_extensions import TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field

AgentMode = Literal["full", "ar_only", "inbox_allocation_only"]
UrgencyLevel = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]
EmailCategory = Literal["VENDOR_BILL", "CLIENT_REPLY", "PAYMENT_CONFIRMATION", "DISPUTE", "URGENT_DEMAND"]
TracePhase = Literal[
    "THOUGHT",
    "TOOL_CALL",
    "OBSERVATION",
    "GUARDRAIL",
    "PRIORITY_UPGRADED",
    "HITL_QUEUED",
    "FINAL_ACTION",
]


class Invoice(BaseModel):
    invoice_id: str
    client_id: str
    client_name: str
    client_email: str
    amount: float = Field(ge=0.0)
    due_date: str
    days_overdue: int = Field(ge=0)
    status: str = "OVERDUE"
    last_contacted_days_ago: Optional[int] = None


class FinancialEmail(BaseModel):
    email_id: str
    sender: str
    subject: str
    body: str
    received_at: str
    unread: bool = True
    linked_responsibility_id: Optional[str] = None
    suggested_category: Optional[EmailCategory] = None


class Responsibility(BaseModel):
    responsibility_id: str
    title: str
    counterparty_email: str
    amount: float = Field(ge=0.0)
    due_date: str
    urgency_level: UrgencyLevel
    status: str = "PENDING"
    allocated_amount: float = Field(default=0.0, ge=0.0)


FinancialResponsibility = Responsibility


class AllocationDecision(BaseModel):
    responsibility_id: str
    title: str
    priority: UrgencyLevel
    requested_amount: float = Field(ge=0.0)
    allocated_amount: float = Field(ge=0.0)
    rationale: str
    status: Literal["FUNDED", "PARTIALLY_FUNDED", "UNFUNDED", "BLOCKED"]


class ApprovalItem(BaseModel):
    approval_id: str
    action_type: Literal["FIRM_AR_NOTICE", "VENDOR_NEGOTIATION_REPLY"]
    target_id: str
    recipient: str
    subject: str
    draft_body: str
    reason: str
    status: Literal["PENDING_APPROVAL", "APPROVED", "REJECTED"] = "PENDING_APPROVAL"
    created_at: str
    resolved_at: Optional[str] = None


class PromiseRecord(BaseModel):
    promise_id: str
    client_id: str
    invoice_id: str
    promise_text: str
    promised_date: str
    created_at: str
    is_broken: bool = False


class ActionRecord(BaseModel):
    action_type: str
    target_id: str
    details: dict[str, Any] = Field(default_factory=dict)
    timestamp: str


class TraceEvent(BaseModel):
    step: int = Field(ge=1)
    timestamp: str
    phase: TracePhase
    tool_name: Optional[str] = None
    tool_input: Optional[dict[str, Any]] = None
    output: str | dict[str, Any]


TraceStep = TraceEvent


class AgentState(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    mode: AgentMode
    available_balance: float
    overdue_invoices: list[dict[str, Any]]
    incoming_emails: list[dict[str, Any]]
    financial_responsibilities: list[dict[str, Any]]
    allocations: list[dict[str, Any]]
    actions_taken: list[dict[str, Any]]
    pending_approvals: list[dict[str, Any]]
    trace: list[dict[str, Any]]
    summary: str
