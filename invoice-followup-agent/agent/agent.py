"""Public entrypoints for the AR Follow-Up & Financial Allocation Agent."""

from __future__ import annotations

from typing import Any, Optional

from agent.approval_queue import list_pending_approvals
from agent.config import DEFAULT_POLICY, FinancialPolicyConfig
from agent.graph import build_agent_graph
from agent.llm import DeterministicSmokeLLM, build_llm, has_live_llm_config
from agent.state import AgentMode, AgentState
from agent.trace_logger import TraceLogger


def run_agent(
    mode: AgentMode = "full",
    *,
    use_mock_llm: Optional[bool] = None,
    initial_balance: Optional[float] = None,
    policy: Optional[FinancialPolicyConfig] = None,
) -> dict[str, Any]:
    """Execute the LangGraph agent and return summary, actions, allocations, approvals, balance, and trace."""
    active_policy = policy or DEFAULT_POLICY
    trace_logger = TraceLogger()
    if use_mock_llm is None:
        use_mock_llm = not has_live_llm_config(active_policy)

    llm = DeterministicSmokeLLM(mode=mode) if use_mock_llm else build_llm(active_policy, mode)
    app = build_agent_graph(llm=llm, trace_logger=trace_logger, policy=active_policy)

    initial_state: AgentState = {
        "messages": [],
        "mode": mode,
        "available_balance": float(initial_balance) if initial_balance is not None else 0.0,
        "overdue_invoices": [],
        "incoming_emails": [],
        "financial_responsibilities": [],
        "allocations": [],
        "actions_taken": [],
        "pending_approvals": list_pending_approvals(),
        "trace": [],
        "summary": "",
    }

    final_state = app.invoke(initial_state)
    return {
        "summary": final_state.get("summary", ""),
        "actions_taken": final_state.get("actions_taken", []),
        "allocations": final_state.get("allocations", []),
        "remaining_balance": final_state.get("available_balance", 0.0),
        "pending_approvals": final_state.get("pending_approvals", list_pending_approvals()),
        "trace": final_state.get("trace", []),
    }


def run_ar_followup(**kwargs: Any) -> dict[str, Any]:
    """Run only the Accounts Receivable (AR) overdue invoice follow-up workflow."""
    return run_agent(mode="ar_only", **kwargs)


def run_inbox_and_allocation(**kwargs: Any) -> dict[str, Any]:
    """Run only the Inbound Financial Email & Priority Fund Allocation workflow."""
    return run_agent(mode="inbox_allocation_only", **kwargs)
