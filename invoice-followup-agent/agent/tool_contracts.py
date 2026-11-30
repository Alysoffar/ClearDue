"""LangChain @tool wrappers delegating to backend.tools when available or mock_store otherwise."""

from __future__ import annotations

from typing import Any, Callable, Optional

from langchain_core.tools import tool

from agent import mock_store
from agent.mock_store import get_mock_store, reset_mock_store
from agent.state import UrgencyLevel
from agent.tool_schemas import (
    AllocateFundsInput,
    FlagForAccountingInput,
    GetClientHistoryInput,
    GetExpectedReceivablesForecastInput,
    GetFinancialResponsibilitiesInput,
    GetIncomingFinancialEmailsInput,
    GetOverdueInvoicesInput,
    RecallClientPromisesInput,
    ReplyToFinancialEmailInput,
    SendReminderEmailInput,
    StoreClientPromiseInput,
    UpdateResponsibilityUrgencyInput,
)

try:
    from backend import tools as _backend_tools  # type: ignore
except ImportError:
    _backend_tools = None


def _dispatch(name: str, fallback: Callable[..., Any], **kwargs: Any) -> Any:
    if _backend_tools is not None:
        fn = getattr(_backend_tools, name, None)
        if callable(fn):
            return fn(**kwargs)
    return fallback(**kwargs)


@tool("get_overdue_invoices", args_schema=GetOverdueInvoicesInput)
def get_overdue_invoices(min_days: int = 30) -> dict[str, Any]:
    """Fetch all overdue invoices where days_overdue >= min_days."""
    result = _dispatch("get_overdue_invoices", mock_store.mock_get_overdue_invoices, min_days=min_days)
    if isinstance(result, list):
        return {"count": len(result), "invoices": result}
    return result


@tool("get_client_history", args_schema=GetClientHistoryInput)
def get_client_history(client_id: str) -> dict[str, Any]:
    """Fetch historical payment behavior and prior reminder count for a client."""
    return _dispatch("get_client_history", mock_store.mock_get_client_history, client_id=client_id)


@tool("send_reminder_email", args_schema=SendReminderEmailInput)
def send_reminder_email(invoice_id: str, tone: str, message_body: str) -> dict[str, Any]:
    """Send a polite or firm overdue reminder email for a specific invoice."""
    return _dispatch("send_reminder_email", mock_store.mock_send_reminder_email, invoice_id=invoice_id, tone=tone, message_body=message_body)


@tool("flag_for_accounting", args_schema=FlagForAccountingInput)
def flag_for_accounting(invoice_id: str, risk_level: str, reason: str) -> dict[str, Any]:
    """Escalate an invoice, dispute, or critical unfunded obligation to a human accountant."""
    return _dispatch("flag_for_accounting", mock_store.mock_flag_for_accounting, invoice_id=invoice_id, risk_level=risk_level, reason=reason)


@tool("get_incoming_financial_emails", args_schema=GetIncomingFinancialEmailsInput)
def get_incoming_financial_emails(unread_only: bool = True) -> dict[str, Any]:
    """Fetch incoming financial emails from the finance inbox."""
    return _dispatch("get_incoming_financial_emails", mock_store.mock_get_incoming_financial_emails, unread_only=unread_only)


@tool("get_financial_responsibilities", args_schema=GetFinancialResponsibilitiesInput)
def get_financial_responsibilities() -> dict[str, Any]:
    """Fetch current financial responsibilities along with available_balance."""
    return _dispatch("get_financial_responsibilities", mock_store.mock_get_financial_responsibilities)


@tool("allocate_funds", args_schema=AllocateFundsInput)
def allocate_funds(responsibility_id: str, amount: float, priority: UrgencyLevel, rationale: str) -> dict[str, Any]:
    """Allocate funds from available_balance to a financial responsibility."""
    return _dispatch("allocate_funds", mock_store.mock_allocate_funds, responsibility_id=responsibility_id, amount=amount, priority=priority, rationale=rationale)


@tool("reply_to_financial_email", args_schema=ReplyToFinancialEmailInput)
def reply_to_financial_email(email_id: str, subject: str, reply_body: str, linked_responsibility_id: Optional[str] = None) -> dict[str, Any]:
    """Send a tailored reply to an incoming financial email and mark it handled."""
    return _dispatch("reply_to_financial_email", mock_store.mock_reply_to_financial_email, email_id=email_id, subject=subject, reply_body=reply_body, linked_responsibility_id=linked_responsibility_id)


@tool("get_expected_receivables_forecast", args_schema=GetExpectedReceivablesForecastInput)
def get_expected_receivables_forecast() -> dict[str, Any]:
    """Estimate near-term AR cash inflows by client payment reliability."""
    return _dispatch("get_expected_receivables_forecast", mock_store.mock_get_expected_receivables_forecast)


@tool("update_responsibility_urgency", args_schema=UpdateResponsibilityUrgencyInput)
def update_responsibility_urgency(responsibility_id: str, new_urgency: UrgencyLevel, reason: str) -> dict[str, Any]:
    """Dynamically upgrade or update a financial responsibility's urgency level."""
    return _dispatch("update_responsibility_urgency", mock_store.mock_update_responsibility_urgency, responsibility_id=responsibility_id, new_urgency=new_urgency, reason=reason)


@tool("store_client_promise", args_schema=StoreClientPromiseInput)
def store_client_promise(client_id: str, invoice_id: str, promise_text: str, promised_date: str) -> dict[str, Any]:
    """Store a client payment promise in semantic memory."""
    return _dispatch("store_client_promise", mock_store.mock_store_client_promise, client_id=client_id, invoice_id=invoice_id, promise_text=promise_text, promised_date=promised_date)


@tool("recall_client_promises", args_schema=RecallClientPromisesInput)
def recall_client_promises(client_id: str, query: str = "") -> dict[str, Any]:
    """Recall stored payment promises and detect broken promises for a client."""
    return _dispatch("recall_client_promises", mock_store.mock_recall_client_promises, client_id=client_id, query=query)


ALL_TOOLS = [
    get_overdue_invoices,
    get_client_history,
    send_reminder_email,
    flag_for_accounting,
    get_incoming_financial_emails,
    get_financial_responsibilities,
    allocate_funds,
    reply_to_financial_email,
    get_expected_receivables_forecast,
    update_responsibility_urgency,
    store_client_promise,
    recall_client_promises,
]

TOOL_MAP = {t.name: t for t in ALL_TOOLS}

__all__ = [
    "ALL_TOOLS",
    "TOOL_MAP",
    "allocate_funds",
    "flag_for_accounting",
    "get_client_history",
    "get_expected_receivables_forecast",
    "get_financial_responsibilities",
    "get_incoming_financial_emails",
    "get_mock_store",
    "get_overdue_invoices",
    "recall_client_promises",
    "reply_to_financial_email",
    "reset_mock_store",
    "send_reminder_email",
    "store_client_promise",
    "update_responsibility_urgency",
]
