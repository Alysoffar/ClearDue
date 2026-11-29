"""Centralized financial policy and LLM configuration (zero magic numbers)."""

from __future__ import annotations

import os

from pydantic import BaseModel, Field

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass


class FinancialPolicyConfig(BaseModel):
    """Pydantic configuration for all financial guardrails, HITL thresholds, and LLM settings."""

    escalation_amount_cap: float = Field(default=5000.0, gt=0.0)
    escalation_days_overdue: int = Field(default=60, ge=1)
    duplicate_cooldown_days: int = Field(default=7, ge=0)
    min_reserve_balance: float = Field(default=500.0, ge=0.0)
    hitl_firm_notice_threshold: float = Field(default=2000.0, ge=0.0)
    llm_provider: str = Field(default="gemini")
    gemini_model: str = Field(default="gemini-2.5-flash")
    groq_model: str = Field(default="openai/gpt-oss-120b")
    chroma_persist_dir: str = Field(default="data/chroma_db")

    @classmethod
    def from_env(cls) -> "FinancialPolicyConfig":
        """Load policy overrides from environment variables."""
        return cls(
            escalation_amount_cap=float(os.getenv("ESCALATION_AMOUNT_CAP", "5000.0")),
            escalation_days_overdue=int(os.getenv("ESCALATION_DAYS_OVERDUE", "60")),
            duplicate_cooldown_days=int(os.getenv("DUPLICATE_COOLDOWN_DAYS", "7")),
            min_reserve_balance=float(os.getenv("MIN_RESERVE_BALANCE", "500.0")),
            hitl_firm_notice_threshold=float(os.getenv("HITL_FIRM_NOTICE_THRESHOLD", "2000.0")),
            llm_provider=os.getenv("LLM_PROVIDER", "gemini").strip().lower(),
            gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
            groq_model=os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"),
            chroma_persist_dir=os.getenv("CHROMA_PERSIST_DIR", "data/chroma_db"),
        )


DEFAULT_POLICY = FinancialPolicyConfig.from_env()
