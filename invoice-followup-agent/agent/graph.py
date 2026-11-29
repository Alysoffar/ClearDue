"""LangGraph StateGraph with parallel pre-fetch, reasoning, and guarded tool execution."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph

from agent.approval_queue import list_pending_approvals
from agent.config import DEFAULT_POLICY, FinancialPolicyConfig
from agent.guardrails import apply_pre_guardrails
from agent.prompts import build_system_prompt
from agent.state import ActionRecord, AgentMode, AgentState
from agent.tool_contracts import (
    TOOL_MAP,
    get_client_history,
    get_expected_receivables_forecast,
    get_financial_responsibilities,
    get_incoming_financial_emails,
    get_overdue_invoices,
    recall_client_promises,
)
from agent.trace_logger import TraceLogger

_SIMPLE_ACTION_MAP = {
    "send_reminder_email": ("SEND_REMINDER_EMAIL", "invoice_id"),
    "flag_for_accounting": ("FLAG_FOR_ACCOUNTING", "invoice_id"),
    "reply_to_financial_email": ("REPLY_TO_EMAIL", "email_id"),
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _run_and_log(tool_fn: Any, args: dict[str, Any], trace_logger: TraceLogger) -> Any:
    trace_logger.log_tool_call(tool_name=tool_fn.name, tool_input=args)
    result = tool_fn.invoke(args)
    trace_logger.log_observation(tool_name=tool_fn.name, tool_input=args, output=result)
    return result


def _sync_state(name: str, args: dict[str, Any], result: Any, state_buf: dict[str, Any], trace_logger: TraceLogger) -> None:
    if not isinstance(result, dict):
        return
    if name == "update_responsibility_urgency" and result.get("status") == "UPDATED":
        rid = result.get("responsibility_id", "")
        old_u, new_u = result.get("old_urgency", ""), result.get("new_urgency", "")
        for resp in state_buf["financial_responsibilities"]:
            if resp.get("responsibility_id") == rid:
                resp["urgency_level"] = new_u
        trace_logger.log_priority_upgraded(rid, str(old_u), str(new_u), str(result.get("reason", "")))
        state_buf["actions_taken"].append(ActionRecord(action_type="PRIORITY_UPGRADED", target_id=rid, details=result, timestamp=_now_iso()).model_dump())
    elif name == "allocate_funds" and result.get("status") == "ALLOCATED":
        alloc = result.get("allocation", {})
        state_buf["allocations"].append(alloc)
        state_buf["available_balance"] = float(alloc.get("remaining_balance", state_buf["available_balance"]))
        for resp in state_buf["financial_responsibilities"]:
            if resp.get("responsibility_id") == args.get("responsibility_id"):
                resp["allocated_amount"] = float(resp.get("allocated_amount", 0.0)) + float(args.get("amount", 0.0))
                resp["status"] = alloc.get("status", resp.get("status"))
        state_buf["actions_taken"].append(ActionRecord(action_type="ALLOCATE_FUNDS", target_id=args.get("responsibility_id", ""), details=alloc, timestamp=_now_iso()).model_dump())
    elif name in _SIMPLE_ACTION_MAP:
        action_type, id_key = _SIMPLE_ACTION_MAP[name]
        state_buf["actions_taken"].append(ActionRecord(action_type=action_type, target_id=args.get(id_key, ""), details=result, timestamp=_now_iso()).model_dump())


def _prefetch_parallel(mode: AgentMode, trace_logger: TraceLogger) -> dict[str, Any]:
    """Run independent discovery reads concurrently using ThreadPoolExecutor."""
    overdue_invoices: list[dict[str, Any]] = []
    client_histories: dict[str, Any] = {}
    client_promises: dict[str, Any] = {}
    incoming_emails: list[dict[str, Any]] = []
    responsibilities: list[dict[str, Any]] = []
    forecast: dict[str, Any] = {}
    available_balance = 0.0

    with ThreadPoolExecutor(max_workers=6) as pool:
        f_inv = pool.submit(_run_and_log, get_overdue_invoices, {"min_days": 30}, trace_logger) if mode in ("full", "ar_only") else None
        f_em = pool.submit(_run_and_log, get_incoming_financial_emails, {"unread_only": True}, trace_logger) if mode in ("full", "inbox_allocation_only") else None
        f_resp = pool.submit(_run_and_log, get_financial_responsibilities, {}, trace_logger) if mode in ("full", "inbox_allocation_only") else None
        f_fore = pool.submit(_run_and_log, get_expected_receivables_forecast, {}, trace_logger) if mode in ("full", "inbox_allocation_only") else None

        if f_inv is not None:
            res = f_inv.result()
            overdue_invoices = res.get("invoices", []) if isinstance(res, dict) else []
            cids = list({inv["client_id"] for inv in overdue_invoices if inv.get("client_id")})
            hist_futs = {cid: pool.submit(_run_and_log, get_client_history, {"client_id": cid}, trace_logger) for cid in cids}
            prom_futs = {cid: pool.submit(_run_and_log, recall_client_promises, {"client_id": cid, "query": "payment promise"}, trace_logger) for cid in cids}
            client_histories = {cid: fut.result() for cid, fut in hist_futs.items()}
            client_promises = {cid: fut.result() for cid, fut in prom_futs.items()}
        if f_em is not None:
            em_res = f_em.result()
            incoming_emails = em_res.get("emails", []) if isinstance(em_res, dict) else []
        if f_resp is not None:
            resp_res = f_resp.result()
            if isinstance(resp_res, dict):
                available_balance = float(resp_res.get("available_balance", 0.0))
                responsibilities = resp_res.get("responsibilities", [])
        if f_fore is not None:
            forecast = f_fore.result()

    return {
        "mode": mode,
        "available_balance": available_balance,
        "overdue_invoices": overdue_invoices,
        "client_histories": client_histories,
        "client_promises": client_promises,
        "incoming_emails": incoming_emails,
        "financial_responsibilities": responsibilities,
        "expected_receivables_forecast": forecast,
    }


def build_agent_graph(llm: Any, trace_logger: TraceLogger, policy: FinancialPolicyConfig = DEFAULT_POLICY) -> Any:
    """Construct and compile the LangGraph StateGraph with parallel pre-fetch and guardrails."""

    def fetch_context_node(state: AgentState) -> dict[str, Any]:
        ctx = _prefetch_parallel(state.get("mode", "full"), trace_logger)
        return {
            "messages": [HumanMessage(content="Pre-fetched financial context:\n" + json.dumps(ctx, default=str))],
            "overdue_invoices": ctx["overdue_invoices"],
            "incoming_emails": ctx["incoming_emails"],
            "financial_responsibilities": ctx["financial_responsibilities"],
            "available_balance": ctx["available_balance"],
            "trace": trace_logger.get_trace(),
        }

    def reasoning_node(state: AgentState) -> dict[str, Any]:
        mode: AgentMode = state.get("mode", "full")
        ai_msg: AIMessage = llm.invoke([SystemMessage(content=build_system_prompt(mode, policy)), *state.get("messages", [])])
        if ai_msg.content:
            trace_logger.log_thought(str(ai_msg.content)) if ai_msg.tool_calls else trace_logger.log_final_action(str(ai_msg.content))
        for tc in ai_msg.tool_calls or []:
            trace_logger.log_tool_call(tool_name=tc["name"], tool_input=dict(tc.get("args", {})))
        return {"messages": [ai_msg], "trace": trace_logger.get_trace(), "summary": str(ai_msg.content) if not ai_msg.tool_calls else state.get("summary", "")}

    def guarded_tool_node(state: AgentState) -> dict[str, Any]:
        tool_calls = getattr(state["messages"][-1], "tool_calls", []) or []
        tool_messages: list[ToolMessage] = []
        state_buf: dict[str, Any] = {
            "overdue_invoices": list(state.get("overdue_invoices", [])),
            "incoming_emails": list(state.get("incoming_emails", [])),
            "financial_responsibilities": list(state.get("financial_responsibilities", [])),
            "allocations": list(state.get("allocations", [])),
            "actions_taken": list(state.get("actions_taken", [])),
            "available_balance": float(state.get("available_balance", 0.0)),
        }
        for tc in tool_calls:
            name, args, call_id = tc["name"], dict(tc.get("args", {})), tc.get("id", tc["name"])
            result, extra_action = apply_pre_guardrails(name, {**state, **state_buf}, args, trace_logger, policy)  # type: ignore[arg-type]
            if extra_action is not None:
                state_buf["actions_taken"].append(extra_action)
            elif result is None:
                tool_fn = TOOL_MAP.get(name)
                result = tool_fn.invoke(args) if tool_fn else {"error": f"Unknown tool '{name}'"}
                _sync_state(name, args, result, state_buf, trace_logger)
            trace_logger.log_observation(tool_name=name, tool_input=args, output=result)
            tool_messages.append(ToolMessage(content=json.dumps(result, default=str), tool_call_id=call_id, name=name))
        return {"messages": tool_messages, **state_buf, "pending_approvals": list_pending_approvals(), "trace": trace_logger.get_trace()}

    def should_continue(state: AgentState) -> str:
        return "tools" if getattr(state["messages"][-1], "tool_calls", None) else END

    graph = StateGraph(AgentState)
    graph.add_node("fetch_context", fetch_context_node)
    graph.add_node("reasoning", reasoning_node)
    graph.add_node("tools", guarded_tool_node)
    graph.add_edge(START, "fetch_context")
    graph.add_edge("fetch_context", "reasoning")
    graph.add_conditional_edges("reasoning", should_continue, {"tools": "tools", END: END})
    graph.add_edge("tools", "reasoning")
    return graph.compile()
