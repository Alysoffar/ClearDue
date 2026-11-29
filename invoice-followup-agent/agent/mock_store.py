"""Standalone in-memory mock store and fallback tool handlers for all 12 tools."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

from agent.approval_queue import reset_approval_queue
from agent.config import DEFAULT_POLICY
from agent.memory import get_promise_store, reset_promise_store
from agent.mock_data import DEFAULT_MOCK_STATE
from agent.state import UrgencyLevel

_MOCK_STORE: dict[str, Any] = deepcopy(DEFAULT_MOCK_STATE)


def reset_mock_store() -> None:
    """Reset mock store, promise memory, and HITL approval queue to initial demo state."""
    global _MOCK_STORE
    _MOCK_STORE = deepcopy(DEFAULT_MOCK_STATE)
    reset_promise_store(use_in_memory=True)
    reset_approval_queue()


def get_mock_store() -> dict[str, Any]:
    return _MOCK_STORE


def mock_get_overdue_invoices(min_days: int = 30) -> dict[str, Any]:
    invoices = [inv for inv in _MOCK_STORE["invoices"] if inv["days_overdue"] >= min_days]
    return {"count": len(invoices), "invoices": invoices}


def mock_get_client_history(client_id: str) -> dict[str, Any]:
    history = _MOCK_STORE["client_histories"].get(client_id)
    return history if history is not None else {"error": f"Client '{client_id}' not found."}


def mock_send_reminder_email(invoice_id: str, tone: str, message_body: str) -> dict[str, Any]:
    record = {"invoice_id": invoice_id, "tone": tone, "message_body": message_body, "sent_at": datetime.now(timezone.utc).isoformat(), "status": "SENT"}
    _MOCK_STORE["sent_emails"].append(record)
    for inv in _MOCK_STORE["invoices"]:
        if inv["invoice_id"] == invoice_id:
            inv["last_contacted_days_ago"] = 0
            break
    return {"status": "SENT", "record": record}


def mock_flag_for_accounting(invoice_id: str, risk_level: str, reason: str) -> dict[str, Any]:
    record = {"target_id": invoice_id, "risk_level": risk_level, "reason": reason, "flagged_at": datetime.now(timezone.utc).isoformat(), "status": "ESCALATED"}
    _MOCK_STORE["escalations"].append(record)
    return {"status": "ESCALATED", "record": record}


def mock_get_incoming_financial_emails(unread_only: bool = True) -> dict[str, Any]:
    emails = [em for em in _MOCK_STORE["incoming_emails"] if (not unread_only) or em.get("unread", True)]
    return {"count": len(emails), "emails": emails}


def mock_get_financial_responsibilities() -> dict[str, Any]:
    return {"available_balance": _MOCK_STORE["available_balance"], "responsibilities": _MOCK_STORE["responsibilities"]}


def mock_allocate_funds(responsibility_id: str, amount: float, priority: UrgencyLevel, rationale: str) -> dict[str, Any]:
    balance = _MOCK_STORE["available_balance"]
    if amount <= 0 or amount > balance:
        return {"status": "REJECTED", "error": f"Insufficient funds (balance=${balance:.2f}).", "available_balance": balance}
    if priority != "CRITICAL" and (balance - amount) < DEFAULT_POLICY.min_reserve_balance:
        return {
            "status": "REJECTED",
            "error": f"Reserve floor breach: non-CRITICAL allocation cannot reduce balance below ${DEFAULT_POLICY.min_reserve_balance:.2f}.",
            "available_balance": balance,
        }
    _MOCK_STORE["available_balance"] = round(balance - amount, 2)
    title, req_amt = responsibility_id, amount
    for resp in _MOCK_STORE["responsibilities"]:
        if resp["responsibility_id"] == responsibility_id:
            resp["allocated_amount"] = round(resp["allocated_amount"] + amount, 2)
            req_amt, title = resp["amount"], resp["title"]
            resp["status"] = "FUNDED" if resp["allocated_amount"] >= req_amt else "PARTIALLY_FUNDED"
            break
    decision = {
        "responsibility_id": responsibility_id,
        "title": title,
        "priority": priority,
        "requested_amount": req_amt,
        "allocated_amount": amount,
        "rationale": rationale,
        "status": "FUNDED" if amount >= req_amt else "PARTIALLY_FUNDED",
        "remaining_balance": _MOCK_STORE["available_balance"],
    }
    _MOCK_STORE["allocations"].append(decision)
    return {"status": "ALLOCATED", "allocation": decision}


def mock_reply_to_financial_email(
    email_id: str, subject: str, reply_body: str, linked_responsibility_id: str | None = None
) -> dict[str, Any]:
    record = {
        "email_id": email_id,
        "subject": subject,
        "reply_body": reply_body,
        "linked_responsibility_id": linked_responsibility_id,
        "sent_at": datetime.now(timezone.utc).isoformat(),
        "status": "REPLIED",
    }
    _MOCK_STORE["email_replies"].append(record)
    for em in _MOCK_STORE["incoming_emails"]:
        if em["email_id"] == email_id:
            em["unread"] = False
            break
    return {"status": "REPLIED", "record": record}


def mock_get_expected_receivables_forecast() -> dict[str, Any]:
    forecasts, high_conf_total = [], 0.0
    for inv in _MOCK_STORE["invoices"]:
        hist = _MOCK_STORE["client_histories"].get(inv["client_id"], {})
        is_clean = not hist.get("repeat_late_payer", True) and inv["days_overdue"] <= DEFAULT_POLICY.escalation_days_overdue
        conf = "HIGH_CONFIDENCE" if is_clean else "LOW_CONFIDENCE"
        window = "5-7 days" if is_clean else "14-30+ days (uncertain)"
        if is_clean:
            high_conf_total += float(inv["amount"])
        forecasts.append({"invoice_id": inv["invoice_id"], "client_name": inv["client_name"], "amount": inv["amount"], "confidence": conf, "expected_window": window})
    return {"high_confidence_inflow_5_7_days": round(high_conf_total, 2), "forecasts": forecasts}


def mock_update_responsibility_urgency(responsibility_id: str, new_urgency: UrgencyLevel, reason: str) -> dict[str, Any]:
    for resp in _MOCK_STORE["responsibilities"]:
        if resp["responsibility_id"] == responsibility_id:
            old = resp["urgency_level"]
            resp["urgency_level"] = new_urgency
            return {"status": "UPDATED", "responsibility_id": responsibility_id, "old_urgency": old, "new_urgency": new_urgency, "reason": reason}
    return {"status": "NOT_FOUND", "error": f"Responsibility '{responsibility_id}' not found."}


def mock_store_client_promise(client_id: str, invoice_id: str, promise_text: str, promised_date: str) -> dict[str, Any]:
    return get_promise_store().store_promise(client_id, invoice_id, promise_text, promised_date)


def mock_recall_client_promises(client_id: str, query: str = "") -> dict[str, Any]:
    return get_promise_store().recall_promises(client_id, query)
