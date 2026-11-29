"""Pure, deterministic Python guardrails for AR, liquidity reserve, disputes, and HITL routing."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from agent.approval_queue import ApprovalActionType, get_approval_queue
from agent.config import DEFAULT_POLICY, FinancialPolicyConfig
from agent.state import ActionRecord, AgentState
from agent.tool_contracts import flag_for_accounting, get_overdue_invoices
from agent.trace_logger import TraceLogger


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _find_invoice(state: AgentState, invoice_id: str) -> Optional[dict[str, Any]]:
    for inv in state.get("overdue_invoices", []):
        if inv.get("invoice_id") == invoice_id:
            return inv
    res = get_overdue_invoices.invoke({"min_days": 0})
    return next((inv for inv in res.get("invoices", []) if inv.get("invoice_id") == invoice_id), None)


def _find_by_key(items: list[dict[str, Any]], key: str, value: Optional[str]) -> Optional[dict[str, Any]]:
    return next((item for item in items if value and item.get(key) == value), None)


def _reroute_to_accounting(
    target_id: str, risk_level: str, reason: str, tool_name: str, args: dict[str, Any], trace_logger: TraceLogger
) -> tuple[dict[str, Any], dict[str, Any]]:
    trace_logger.log_guardrail(f"BLOCKED {tool_name} for {target_id}; rerouting to accounting.", tool_name, args)
    result = flag_for_accounting.invoke({"invoice_id": target_id, "risk_level": risk_level, "reason": reason})
    action = ActionRecord(action_type="GUARDRAIL_REROUTE", target_id=target_id, details=result, timestamp=_now_iso()).model_dump()
    return result, action


def _queue_for_hitl(
    action_type: ApprovalActionType,
    target_id: str,
    recipient: str,
    subject: str,
    draft_body: str,
    reason: str,
    trace_logger: TraceLogger,
) -> tuple[dict[str, Any], dict[str, Any]]:
    item = get_approval_queue().enqueue(action_type, target_id, recipient, subject, draft_body, reason).model_dump()
    trace_logger.log_hitl_queued(item)
    action = ActionRecord(action_type="HITL_QUEUED", target_id=target_id, details=item, timestamp=_now_iso()).model_dump()
    return {"status": "PENDING_APPROVAL", "approval_item": item}, action


def evaluate_ar_email_guardrail(
    state: AgentState,
    args: dict[str, Any],
    trace_logger: TraceLogger,
    policy: FinancialPolicyConfig = DEFAULT_POLICY,
) -> tuple[Optional[dict[str, Any]], Optional[dict[str, Any]]]:
    """Enforce 7-day cooldown, escalation caps, and HITL routing for firm notices."""
    inv_id = args.get("invoice_id", "")
    inv = _find_invoice(state, inv_id)
    if inv is None:
        return None, None

    amount = float(inv.get("amount", 0.0))
    days = int(inv.get("days_overdue", 0))
    status = str(inv.get("status", "")).upper()
    last_contacted = inv.get("last_contacted_days_ago")

    if last_contacted is not None and int(last_contacted) <= policy.duplicate_cooldown_days:
        msg = f"BLOCKED {inv_id}: contacted {last_contacted}d ago ({policy.duplicate_cooldown_days}d cooldown)."
        trace_logger.log_guardrail(msg, "send_reminder_email", args)
        return {"status": "BLOCKED", "reason": msg}, None

    if amount > policy.escalation_amount_cap or days > policy.escalation_days_overdue or status == "DISPUTED":
        reason = f"Policy breach on {inv_id}: amount=${amount:.2f}, days_overdue={days}, status={status}."
        risk = "CRITICAL" if amount > policy.escalation_amount_cap else "HIGH"
        return _reroute_to_accounting(inv_id, risk, reason, "send_reminder_email", args, trace_logger)

    tone = str(args.get("tone", "")).lower()
    if tone == "firm" and amount >= policy.hitl_firm_notice_threshold:
        return _queue_for_hitl(
            action_type="FIRM_AR_NOTICE",
            target_id=inv_id,
            recipient=str(inv.get("client_email", "")),
            subject=f"Firm Overdue Notice: Invoice {inv_id} (${amount:,.2f})",
            draft_body=str(args.get("message_body", "")),
            reason=f"Firm notice >= ${policy.hitl_firm_notice_threshold:,.2f} HITL threshold.",
            trace_logger=trace_logger,
        )
    return None, None


def evaluate_allocation_guardrail(
    state: AgentState,
    args: dict[str, Any],
    trace_logger: TraceLogger,
    policy: FinancialPolicyConfig = DEFAULT_POLICY,
) -> tuple[Optional[dict[str, Any]], Optional[dict[str, Any]]]:
    """Enforce available_balance ceiling and minimum cash reserve floor for non-CRITICAL items."""
    req_amount = float(args.get("amount", 0.0))
    resp_id = args.get("responsibility_id", "")
    priority = str(args.get("priority", "LOW")).upper()
    available = float(state.get("available_balance", 0.0))

    if req_amount <= 0 or req_amount > available:
        msg = f"BLOCKED allocate_funds for {resp_id}: ${req_amount:.2f} exceeds available ${available:.2f}."
        trace_logger.log_guardrail(msg, "allocate_funds", args)
        return {"status": "BLOCKED", "reason": msg, "available_balance": available}, None

    if priority != "CRITICAL":
        max_above_reserve = max(0.0, round(available - policy.min_reserve_balance, 2))
        if max_above_reserve <= 0.0:
            msg = f"BLOCKED allocate_funds for {resp_id}: balance ${available:.2f} at/below ${policy.min_reserve_balance:.2f} reserve floor."
            trace_logger.log_guardrail(msg, "allocate_funds", args)
            return {"status": "BLOCKED", "reason": msg, "available_balance": available}, None
        if req_amount > max_above_reserve:
            msg = (
                f"CAPPED allocate_funds for {resp_id} from ${req_amount:.2f} to ${max_above_reserve:.2f} "
                f"to preserve ${policy.min_reserve_balance:.2f} reserve floor."
            )
            trace_logger.log_guardrail(msg, "allocate_funds", args)
            args["amount"] = max_above_reserve
    return None, None


def evaluate_reply_guardrail(
    state: AgentState,
    args: dict[str, Any],
    trace_logger: TraceLogger,
    policy: FinancialPolicyConfig = DEFAULT_POLICY,
) -> tuple[Optional[dict[str, Any]], Optional[dict[str, Any]]]:
    """Block disputes/unfunded criticals and route vendor negotiation replies to HITL."""
    email_id = args.get("email_id", "")
    linked_id = args.get("linked_responsibility_id")
    email_obj = _find_by_key(state.get("incoming_emails", []), "email_id", email_id)
    resp_obj = _find_by_key(state.get("financial_responsibilities", []), "responsibility_id", linked_id)

    is_dispute = False
    if email_obj is not None:
        cat = str(email_obj.get("suggested_category", "")).upper()
        blob = f"{email_obj.get('subject', '')} {email_obj.get('body', '')}".lower()
        is_dispute = cat == "DISPUTE" or "dispute" in blob

    is_unfunded_critical = False
    is_partial_or_unfunded = False
    if resp_obj is not None:
        urg = str(resp_obj.get("urgency_level", "")).upper()
        amt, alloc = float(resp_obj.get("amount", 0.0)), float(resp_obj.get("allocated_amount", 0.0))
        is_partial_or_unfunded = alloc < amt
        is_unfunded_critical = (urg == "CRITICAL" or amt > policy.escalation_amount_cap) and is_partial_or_unfunded

    if is_dispute or is_unfunded_critical:
        target = linked_id or email_id
        reason = "Dispute detected." if is_dispute else "CRITICAL/high-value obligation unfunded."
        return _reroute_to_accounting(target, "CRITICAL", reason, "reply_to_financial_email", args, trace_logger)

    reply_text = f"{args.get('subject', '')} {args.get('reply_body', '')}".lower()
    if is_partial_or_unfunded or "partial" in reply_text or "extension" in reply_text:
        recipient = str(email_obj.get("sender", "")) if email_obj else ""
        return _queue_for_hitl(
            action_type="VENDOR_NEGOTIATION_REPLY",
            target_id=email_id,
            recipient=recipient,
            subject=str(args.get("subject", "")),
            draft_body=str(args.get("reply_body", "")),
            reason="Partial-payment or extension negotiation requires human approval.",
            trace_logger=trace_logger,
        )
    return None, None


def apply_pre_guardrails(
    tool_name: str,
    state: AgentState,
    args: dict[str, Any],
    trace_logger: TraceLogger,
    policy: FinancialPolicyConfig = DEFAULT_POLICY,
) -> tuple[Optional[dict[str, Any]], Optional[dict[str, Any]]]:
    """Dispatch pre-execution guardrails by tool name."""
    handlers = {
        "send_reminder_email": evaluate_ar_email_guardrail,
        "allocate_funds": evaluate_allocation_guardrail,
        "reply_to_financial_email": evaluate_reply_guardrail,
    }
    handler = handlers.get(tool_name)
    return handler(state, args, trace_logger, policy) if handler else (None, None)
