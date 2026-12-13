"""LLM provider initialization (Gemini & Groq) and offline smoke-test model."""

from __future__ import annotations

import os
from typing import Any

from langchain_core.messages import AIMessage

from agent.config import DEFAULT_POLICY, FinancialPolicyConfig
from agent.state import AgentMode
from agent.tool_contracts import ALL_TOOLS, TOOL_MAP

_MODE_TOOL_NAMES: dict[AgentMode, tuple[str, ...]] = {
    "ar_only": (
        "get_overdue_invoices",
        "get_client_history",
        "send_reminder_email",
        "flag_for_accounting",
        "recall_client_promises",
    ),
    "inbox_allocation_only": (
        "get_incoming_financial_emails",
        "get_financial_responsibilities",
        "allocate_funds",
        "reply_to_financial_email",
        "get_expected_receivables_forecast",
        "update_responsibility_urgency",
        "flag_for_accounting",
    ),
}


def _tools_for_mode(mode: AgentMode) -> list[Any]:
    if mode == "full":
        return ALL_TOOLS
    return [TOOL_MAP[name] for name in _MODE_TOOL_NAMES[mode]]


def has_live_llm_config(policy: FinancialPolicyConfig = DEFAULT_POLICY) -> bool:
    """Return True if the configured LLM_PROVIDER has an API key set."""
    key_name = "GROQ_API_KEY" if policy.llm_provider == "groq" else "GEMINI_API_KEY"
    api_key = os.getenv(key_name, "").strip()
    return bool(api_key and not api_key.lower().startswith("your_"))


def build_llm(policy: FinancialPolicyConfig = DEFAULT_POLICY, mode: AgentMode = "full") -> Any:
    """Initialize Gemini or Groq chat model bound with tools for the requested workflow."""
    if policy.llm_provider == "groq":
        from langchain_groq import ChatGroq

        api_key = os.getenv("GROQ_API_KEY")
        if not api_key:
            raise ValueError("GROQ_API_KEY is not set in the environment.")
        llm = ChatGroq(model=policy.groq_model, api_key=api_key, temperature=0, max_retries=4)
    else:
        from langchain_google_genai import ChatGoogleGenerativeAI

        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise ValueError("GEMINI_API_KEY is not set in the environment.")
        llm = ChatGoogleGenerativeAI(model=policy.gemini_model, google_api_key=api_key, temperature=0)
    return llm.bind_tools(_tools_for_mode(mode))


class DeterministicSmokeLLM:
    """Simulates tool-calling LLM turns exercising all 5 advanced features offline."""

    def __init__(self, mode: AgentMode) -> None:
        self.mode = mode
        self._turn = 0

    def invoke(self, _messages: list[Any]) -> AIMessage:
        self._turn += 1
        if self._turn == 1:
            return AIMessage(
                content="Executing batched AR follow-ups, urgency upgrade, priority allocations, and email replies.",
                tool_calls=self._action_calls(),
            )
        return AIMessage(
            content=(
                "Completed full run: INV-1001 polite reminder sent; INV-1002 firm notice (broken promise) "
                "queued for HITL; INV-1003 escalated; INV-1004 blocked by 7d cooldown; RESP-001 ($2,400 CRITICAL) "
                "funded & confirmed; RESP-002 upgraded LOW->HIGH, capped at $600 ($500 reserve preserved), "
                "negotiation reply queued for HITL; EMAIL-203 dispute escalated."
            )
        )

    def _action_calls(self) -> list[dict[str, Any]]:
        calls: list[dict[str, Any]] = []
        if self.mode in ("full", "ar_only"):
            calls.extend([
                {
                    "id": "call_ar_1",
                    "name": "send_reminder_email",
                    "args": {"invoice_id": "INV-1001", "tone": "polite", "message_body": "Friendly reminder: INV-1001 ($1,250.00) is 35 days past due."},
                },
                {
                    "id": "call_ar_2",
                    "name": "send_reminder_email",
                    "args": {
                        "invoice_id": "INV-1002",
                        "tone": "firm",
                        "message_body": "Firm notice: INV-1002 ($2,800.00) is 52 days overdue and your prior settlement promise has lapsed. Please remit immediately.",
                    },
                },
                {
                    "id": "call_ar_3",
                    "name": "flag_for_accounting",
                    "args": {"invoice_id": "INV-1003", "risk_level": "CRITICAL", "reason": "INV-1003 ($7,400.00) is 68 days overdue and exceeds $5,000."},
                },
                {
                    "id": "call_ar_4",
                    "name": "send_reminder_email",
                    "args": {"invoice_id": "INV-1004", "tone": "polite", "message_body": "Reminder for INV-1004 ($900.00)."},
                },
            ])
        if self.mode in ("full", "inbox_allocation_only"):
            calls.extend([
                {
                    "id": "call_urg_1",
                    "name": "update_responsibility_urgency",
                    "args": {"responsibility_id": "RESP-002", "new_urgency": "HIGH", "reason": "Email cites 15% late penalty within 24 hours."},
                },
                {
                    "id": "call_alloc_1",
                    "name": "allocate_funds",
                    "args": {"responsibility_id": "RESP-001", "amount": 2400.00, "priority": "CRITICAL", "rationale": "Critical cloud server bill due tomorrow."},
                },
                {
                    "id": "call_alloc_2",
                    "name": "allocate_funds",
                    "args": {"responsibility_id": "RESP-002", "amount": 1100.00, "priority": "HIGH", "rationale": "Allocate remaining funds toward penalty-risk retainer."},
                },
                {
                    "id": "call_rep_1",
                    "name": "reply_to_financial_email",
                    "args": {
                        "email_id": "EMAIL-201",
                        "subject": "Re: URGENT: Final Notice - Production Cloud Server Bill ($2,400)",
                        "reply_body": "Confirmed: Full $2,400.00 payment for #CH-991 has been allocated.",
                        "linked_responsibility_id": "RESP-001",
                    },
                },
                {
                    "id": "call_rep_2",
                    "name": "reply_to_financial_email",
                    "args": {
                        "email_id": "EMAIL-202",
                        "subject": "Re: Invoice #NS-884 - Partial Payment Proposal",
                        "reply_body": "We have allocated $600.00 now (preserving our reserve floor) and expect $1,250.00 in high-confidence receivables within 5-7 days to settle the $1,200.00 balance.",
                        "linked_responsibility_id": "RESP-002",
                    },
                },
                {
                    "id": "call_rep_3",
                    "name": "reply_to_financial_email",
                    "args": {
                        "email_id": "EMAIL-203",
                        "subject": "Re: Invoice Dispute - #V-409",
                        "reply_body": "Reviewing dispute.",
                        "linked_responsibility_id": None,
                    },
                },
            ])
        return calls
