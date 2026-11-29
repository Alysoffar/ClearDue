"""Pydantic input validation schemas for all 12 agent tools."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

from agent.state import UrgencyLevel


class GetOverdueInvoicesInput(BaseModel):
    min_days: int = Field(default=30, ge=0, description="Minimum days overdue filter.")


class GetClientHistoryInput(BaseModel):
    client_id: str = Field(..., min_length=1, description="Unique client identifier.")


class SendReminderEmailInput(BaseModel):
    invoice_id: str = Field(..., min_length=1, description="Target invoice ID.")
    tone: str = Field(..., description="Reminder tone: 'polite' or 'firm'.")
    message_body: str = Field(..., min_length=1, description="Email body to send.")


class FlagForAccountingInput(BaseModel):
    invoice_id: str = Field(..., min_length=1, description="Invoice, email, or responsibility ID to escalate.")
    risk_level: str = Field(..., description="Risk level: 'HIGH' or 'CRITICAL'.")
    reason: str = Field(..., min_length=1, description="Clear escalation reason.")


class GetIncomingFinancialEmailsInput(BaseModel):
    unread_only: bool = Field(default=True, description="Return only unread financial emails.")


class GetFinancialResponsibilitiesInput(BaseModel):
    pass


class AllocateFundsInput(BaseModel):
    responsibility_id: str = Field(..., min_length=1, description="Responsibility ID.")
    amount: float = Field(..., gt=0.0, description="Amount in USD to allocate.")
    priority: UrgencyLevel = Field(..., description="Urgency level: CRITICAL, HIGH, MEDIUM, or LOW.")
    rationale: str = Field(..., min_length=1, description="Justification for allocation.")


class ReplyToFinancialEmailInput(BaseModel):
    email_id: str = Field(..., min_length=1, description="Incoming email ID to reply to.")
    subject: str = Field(..., min_length=1, description="Reply email subject.")
    reply_body: str = Field(..., min_length=1, description="Reply email body.")
    linked_responsibility_id: Optional[str] = Field(default=None, description="Optional linked responsibility ID.")


class GetExpectedReceivablesForecastInput(BaseModel):
    pass


class UpdateResponsibilityUrgencyInput(BaseModel):
    responsibility_id: str = Field(..., min_length=1, description="Responsibility ID to re-score.")
    new_urgency: UrgencyLevel = Field(..., description="New urgency: CRITICAL, HIGH, MEDIUM, or LOW.")
    reason: str = Field(..., min_length=1, description="Trigger reason from email analysis.")


class StoreClientPromiseInput(BaseModel):
    client_id: str = Field(..., min_length=1)
    invoice_id: str = Field(..., min_length=1)
    promise_text: str = Field(..., min_length=1)
    promised_date: str = Field(..., description="ISO date YYYY-MM-DD.")


class RecallClientPromisesInput(BaseModel):
    client_id: str = Field(..., min_length=1)
    query: str = Field(default="", description="Semantic search query.")
