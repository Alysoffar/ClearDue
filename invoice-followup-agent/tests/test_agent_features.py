"""Deterministic unit tests for guardrails, reserve floor, HITL queue, promise memory, and urgency."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

import agent.tool_contracts as tool_contracts
from agent import (
    FinancialPolicyConfig,
    list_pending_approvals,
    resolve_approval,
    run_agent,
)
from agent.guardrails import (
    evaluate_allocation_guardrail,
    evaluate_ar_email_guardrail,
    evaluate_reply_guardrail,
)
from agent.llm import has_live_llm_config
from agent.memory import PromiseMemoryStore, reset_promise_store
from agent.tool_contracts import (
    get_expected_receivables_forecast,
    reset_mock_store,
    update_responsibility_urgency,
)
from agent.trace_logger import TraceLogger


@pytest.fixture(autouse=True)
def use_mock_tool_store(monkeypatch):
    monkeypatch.setattr(tool_contracts, "_backend_tools", None)


def test_placeholder_api_key_does_not_enable_live_llm(monkeypatch):
    policy = FinancialPolicyConfig(llm_provider="gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "your_gemini_api_key_here")
    assert has_live_llm_config(policy) is False

    monkeypatch.setenv("GEMINI_API_KEY", "configured-test-key")
    assert has_live_llm_config(policy) is True


def _base_state(balance: float = 3500.0) -> dict:
    return {
        "messages": [],
        "mode": "full",
        "available_balance": balance,
        "overdue_invoices": [
            {"invoice_id": "INV-1001", "client_id": "CLI-001", "client_email": "a@test.com", "amount": 1250.0, "days_overdue": 35, "status": "OVERDUE", "last_contacted_days_ago": None},
            {"invoice_id": "INV-1002", "client_id": "CLI-002", "client_email": "b@test.com", "amount": 2800.0, "days_overdue": 52, "status": "OVERDUE", "last_contacted_days_ago": 14},
            {"invoice_id": "INV-1003", "client_id": "CLI-003", "client_email": "c@test.com", "amount": 7400.0, "days_overdue": 68, "status": "OVERDUE", "last_contacted_days_ago": 20},
            {"invoice_id": "INV-1004", "client_id": "CLI-004", "client_email": "d@test.com", "amount": 900.0, "days_overdue": 38, "status": "OVERDUE", "last_contacted_days_ago": 2},
        ],
        "incoming_emails": [],
        "financial_responsibilities": [],
        "allocations": [],
        "actions_taken": [],
        "pending_approvals": [],
        "trace": [],
        "summary": "",
    }


def test_reserve_floor_allows_critical_and_caps_non_critical() -> None:
    reset_mock_store()
    policy = FinancialPolicyConfig(min_reserve_balance=500.0)
    logger = TraceLogger()

    # Non-CRITICAL with $1,100 balance -> capped at $600 to preserve $500 floor
    args_high = {"responsibility_id": "RESP-002", "amount": 1100.0, "priority": "HIGH", "rationale": "Test"}
    res_high, _ = evaluate_allocation_guardrail(_base_state(1100.0), args_high, logger, policy)
    assert res_high is None
    assert args_high["amount"] == 600.0

    # Non-CRITICAL when at $500 floor -> blocked
    args_blocked = {"responsibility_id": "RESP-002", "amount": 200.0, "priority": "MEDIUM", "rationale": "Test"}
    res_blocked, _ = evaluate_allocation_guardrail(_base_state(500.0), args_blocked, logger, policy)
    assert res_blocked is not None and res_blocked["status"] == "BLOCKED"

    # CRITICAL allowed to spend down to $0.00
    args_crit = {"responsibility_id": "RESP-001", "amount": 500.0, "priority": "CRITICAL", "rationale": "Outage"}
    res_crit, _ = evaluate_allocation_guardrail(_base_state(500.0), args_crit, logger, policy)
    assert res_crit is None and args_crit["amount"] == 500.0


def test_ar_cooldown_and_escalation_guardrails() -> None:
    reset_mock_store()
    policy = FinancialPolicyConfig()
    logger = TraceLogger()
    state = _base_state()

    # 7-day duplicate cooldown blocks INV-1004 (last_contacted_days_ago=2)
    res_cool, action_cool = evaluate_ar_email_guardrail(state, {"invoice_id": "INV-1004", "tone": "polite", "message_body": "Hi"}, logger, policy)
    assert res_cool is not None and res_cool["status"] == "BLOCKED"
    assert action_cool is None

    # >$5,000 and >60d reroutes INV-1003 to flag_for_accounting
    res_esc, action_esc = evaluate_ar_email_guardrail(state, {"invoice_id": "INV-1003", "tone": "firm", "message_body": "Pay"}, logger, policy)
    assert res_esc is not None and res_esc["status"] == "ESCALATED"
    assert action_esc is not None and action_esc["action_type"] == "GUARDRAIL_REROUTE"


def test_hitl_queue_routing_approve_edit_reject() -> None:
    reset_mock_store()
    policy = FinancialPolicyConfig(hitl_firm_notice_threshold=2000.0)
    logger = TraceLogger()
    state = _base_state()

    # Firm notice >= $2,000 is queued for HITL approval
    res, action = evaluate_ar_email_guardrail(state, {"invoice_id": "INV-1002", "tone": "firm", "message_body": "Original draft"}, logger, policy)
    assert res is not None and res["status"] == "PENDING_APPROVAL"
    assert action is not None and action["action_type"] == "HITL_QUEUED"

    pending = list_pending_approvals()
    assert len(pending) == 1
    aid = pending[0]["approval_id"]

    edited = resolve_approval(aid, "EDIT_AND_APPROVE", edited_body="Edited firm notice")
    assert edited["status"] == "APPROVED"
    assert edited["draft_body"] == "Edited firm notice"
    assert list_pending_approvals() == []

    # Enqueue another and test REJECT
    res2, _ = evaluate_reply_guardrail(
        state,
        {"email_id": "EMAIL-202", "subject": "Partial Payment", "reply_body": "Proposing partial payment", "linked_responsibility_id": None},
        logger,
        policy,
    )
    assert res2 is not None and res2["status"] == "PENDING_APPROVAL"
    aid2 = res2["approval_item"]["approval_id"]
    rejected = resolve_approval(aid2, "REJECT")
    assert rejected["status"] == "REJECTED"


def test_promise_memory_store_and_broken_promise_detection() -> None:
    store = PromiseMemoryStore(use_in_memory=True)
    past_date = (date.today() - timedelta(days=10)).isoformat()
    future_date = (date.today() + timedelta(days=5)).isoformat()

    store.store_promise("CLI-002", "INV-1002", "Will wire $2,800 by Friday", past_date)
    store.store_promise("CLI-001", "INV-1001", "Will pay $1,250 next week", future_date)

    recalled_broken = store.recall_promises("CLI-002", "wire settlement")
    assert recalled_broken["count"] == 1
    assert recalled_broken["broken_promises_count"] == 1
    assert recalled_broken["promises"][0]["is_broken"] is True

    recalled_clean = store.recall_promises("CLI-001", "pay next week")
    assert recalled_clean["count"] == 1
    assert recalled_clean["broken_promises_count"] == 0


def test_dynamic_urgency_upgrade_and_full_smoke_run() -> None:
    reset_mock_store()
    reset_promise_store(use_in_memory=True)

    upd = update_responsibility_urgency.invoke({
        "responsibility_id": "RESP-002",
        "new_urgency": "HIGH",
        "reason": "15% late penalty in 24h",
    })
    assert upd["status"] == "UPDATED"
    assert upd["old_urgency"] == "LOW" and upd["new_urgency"] == "HIGH"

    forecast = get_expected_receivables_forecast.invoke({})
    assert forecast["high_confidence_inflow_5_7_days"] > 0

    reset_mock_store()
    result = run_agent(mode="full", use_mock_llm=True)
    assert result["remaining_balance"] == 500.0
    assert len(result["pending_approvals"]) == 2
    phases = {step["phase"] for step in result["trace"]}
    assert {"THOUGHT", "TOOL_CALL", "OBSERVATION", "GUARDRAIL", "PRIORITY_UPGRADED", "HITL_QUEUED", "FINAL_ACTION"} <= phases
