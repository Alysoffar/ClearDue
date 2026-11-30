from datetime import date, datetime, timedelta
from typing import Any, Literal
from pydantic import BaseModel, Field

from backend.database import get_connection


# ----------------------------
# Pydantic Input Schemas
# ----------------------------
class OverdueInvoicesInput(BaseModel):
    min_days: int = Field(default=30, ge=0, description="Minimum days past due date.")


class ClientHistoryInput(BaseModel):
    client_id: str = Field(..., min_length=1, description="Account/Vendor ID (e.g., CLI-001).")


class RankPriorityInput(BaseModel):
    invoice_id: str = Field(..., min_length=1)
    priority_rank: int = Field(..., ge=1, le=20, description="1 = highest priority (pay first).")
    priority_reason: str = Field(..., min_length=5, description="Short justification for the rank.")
    schedule_payment: bool = Field(
        default=True,
        description="If True, marks UNPAID invoice as SCHEDULED_FOR_PAYMENT.",
    )


class ExtensionRequestInput(BaseModel):
    invoice_id: str = Field(..., min_length=1)
    extra_days: int = Field(default=14, ge=3, le=30, description="Number of extra days requested.")
    message_body: str = Field(..., min_length=10, description="Polite email requesting extra time.")


class SendReminderInput(BaseModel):
    invoice_id: str = Field(..., min_length=1)
    tone: Literal["POLITE", "FIRM"] = Field(..., description="Reminder tone.")
    message_body: str = Field(..., min_length=10, description="Email content.")


class EscalationInput(BaseModel):
    invoice_id: str = Field(..., min_length=1)
    risk_level: Literal["MEDIUM", "HIGH", "CRITICAL"] = Field(default="HIGH")
    reason: str = Field(..., min_length=5, description="Why human accounting review is required.")


# ----------------------------
# Helpers
# ----------------------------
def _days_overdue(due_date_str: str) -> int:
    due = date.fromisoformat(due_date_str)
    return max(0, (date.today() - due).days)


def _contacted_recently(last_contacted: str | None, cooldown_days: int = 7) -> bool:
    if not last_contacted:
        return False
    try:
        last_dt = datetime.fromisoformat(last_contacted)
        return (datetime.now() - last_dt).days < cooldown_days
    except ValueError:
        return False


def _days_since_contact(last_contacted: str | None) -> int | None:
    if not last_contacted:
        return None
    try:
        last_dt = datetime.fromisoformat(last_contacted)
        now = datetime.now(last_dt.tzinfo) if last_dt.tzinfo else datetime.now()
        return max(0, (now - last_dt).days)
    except ValueError:
        return None


# ----------------------------
# Agent Tool Functions
# ----------------------------
def get_overdue_invoices(min_days: int = 30) -> list[dict[str, Any]]:
    """Return unpaid/open invoices that are past the overdue threshold."""
    params = OverdueInvoicesInput(min_days=min_days)

    query = """
    SELECT
        i.invoice_id,
        i.client_id,
        c.name AS client_name,
        c.email AS client_email,
        c.category,
        c.flexible_terms,
        c.late_penalty,
        i.amount,
        i.due_date,
        i.status,
        i.importance_level,
        i.priority_rank,
        i.priority_reason,
        i.reminder_count,
        i.extension_requested,
        i.requested_new_due_date,
        i.last_contacted,
        i.disputed
    FROM invoices i
    JOIN clients c ON i.client_id = c.client_id
    WHERE i.status NOT IN ('PAID', 'RESOLVED', 'ESCALATED')
    """
    with get_connection() as conn:
        rows = conn.execute(query).fetchall()

    results = []
    for row in rows:
        item = dict(row)
        item["days_overdue"] = _days_overdue(item["due_date"])
        item["flexible_terms"] = bool(item["flexible_terms"])
        item["disputed"] = bool(item["disputed"])
        item["extension_requested"] = bool(item["extension_requested"])
        item["last_contacted_days_ago"] = _days_since_contact(item["last_contacted"])
        if item["days_overdue"] >= params.min_days:
            results.append(item)

    results.sort(key=lambda x: x["days_overdue"], reverse=True)
    return results


def get_client_history(client_id: str) -> dict[str, Any]:
    """Retrieve account profile, terms, prior follow-up logs, and open escalations."""
    params = ClientHistoryInput(client_id=client_id)

    with get_connection() as conn:
        client = conn.execute(
            "SELECT * FROM clients WHERE client_id = ?", (params.client_id,)
        ).fetchone()
        if not client:
            return {"error": f"Client {params.client_id} not found."}

        logs = conn.execute(
            """
            SELECT log_id, invoice_id, action_taken, tone, email_body, timestamp
            FROM followup_logs
            WHERE client_id = ?
            ORDER BY timestamp DESC
            """,
            (params.client_id,),
        ).fetchall()

        escalations = conn.execute(
            """
            SELECT esc_id, invoice_id, risk_level, reason, resolved, timestamp
            FROM escalations
            WHERE client_id = ?
            ORDER BY timestamp DESC
            """,
            (params.client_id,),
        ).fetchall()

    profile = dict(client)
    profile["flexible_terms"] = bool(profile["flexible_terms"])
    return {
        "client": profile,
        "past_followups": [dict(r) for r in logs],
        "past_escalations": [dict(r) for r in escalations],
    }


def rank_invoice_priority(
    invoice_id: str,
    priority_rank: int,
    priority_reason: str,
    schedule_payment: bool = True,
) -> dict[str, Any]:
    """Assign a payment priority rank (1 = pay first) and optionally schedule payment."""
    params = RankPriorityInput(
        invoice_id=invoice_id,
        priority_rank=priority_rank,
        priority_reason=priority_reason,
        schedule_payment=schedule_payment,
    )

    with get_connection() as conn:
        inv = conn.execute(
            "SELECT invoice_id, client_id, status FROM invoices WHERE invoice_id = ?",
            (params.invoice_id,),
        ).fetchone()
        if not inv:
            return {"success": False, "error": f"Invoice {params.invoice_id} not found."}

        new_status = (
            "SCHEDULED_FOR_PAYMENT"
            if (params.schedule_payment and inv["status"] == "UNPAID")
            else inv["status"]
        )

        conn.execute(
            """
            UPDATE invoices
            SET priority_rank = ?, priority_reason = ?, status = ?
            WHERE invoice_id = ?
            """,
            (params.priority_rank, params.priority_reason, new_status, params.invoice_id),
        )
        conn.commit()

    return {
        "success": True,
        "invoice_id": params.invoice_id,
        "priority_rank": params.priority_rank,
        "status": new_status,
        "priority_reason": params.priority_reason,
    }


def request_payment_extension(
    invoice_id: str,
    extra_days: int = 14,
    message_body: str = "",
) -> dict[str, Any]:
    """Email a flexible/low-priority vendor requesting extra time to pay and log it."""
    params = ExtensionRequestInput(
        invoice_id=invoice_id,
        extra_days=extra_days,
        message_body=message_body,
    )

    with get_connection() as conn:
        inv = conn.execute(
            """
            SELECT i.*, c.name AS client_name, c.email AS client_email
            FROM invoices i
            JOIN clients c ON i.client_id = c.client_id
            WHERE i.invoice_id = ?
            """,
            (params.invoice_id,),
        ).fetchone()

        if not inv:
            return {"success": False, "error": f"Invoice {params.invoice_id} not found."}
        if inv["disputed"]:
            return {"success": False, "error": "Guardrail: Cannot request extension on a disputed invoice."}
        if _contacted_recently(inv["last_contacted"], cooldown_days=7):
            return {"success": False, "error": "Guardrail: Already contacted within the last 7 days."}

        now_iso = datetime.now().isoformat(timespec="seconds")
        new_due = (date.today() + timedelta(days=params.extra_days)).isoformat()

        conn.execute(
            """
            INSERT INTO followup_logs (invoice_id, client_id, action_taken, tone, email_body, timestamp)
            VALUES (?, ?, 'REQUEST_EXTENSION', 'EXTENSION_REQUEST', ?, ?)
            """,
            (params.invoice_id, inv["client_id"], params.message_body, now_iso),
        )
        conn.execute(
            """
            UPDATE invoices
            SET status = 'EXTENSION_REQUESTED',
                extension_requested = 1,
                requested_new_due_date = ?,
                reminder_count = reminder_count + 1,
                last_contacted = ?
            WHERE invoice_id = ?
            """,
            (new_due, now_iso, params.invoice_id),
        )
        conn.commit()

    return {
        "success": True,
        "invoice_id": params.invoice_id,
        "recipient": inv["client_email"],
        "requested_new_due_date": new_due,
        "status": "EXTENSION_REQUESTED",
        "timestamp": now_iso,
    }


def send_reminder_email(
    invoice_id: str,
    tone: str,
    message_body: str,
) -> dict[str, Any]:
    """Log/send a polite or firm follow-up email and update invoice status."""
    params = SendReminderInput(
        invoice_id=invoice_id,
        tone=tone.upper(),
        message_body=message_body,
    )

    with get_connection() as conn:
        inv = conn.execute(
            """
            SELECT i.*, c.email AS client_email
            FROM invoices i
            JOIN clients c ON i.client_id = c.client_id
            WHERE i.invoice_id = ?
            """,
            (params.invoice_id,),
        ).fetchone()

        if not inv:
            return {"success": False, "error": f"Invoice {params.invoice_id} not found."}
        if inv["status"] in ("PAID", "RESOLVED", "ESCALATED"):
            return {"success": False, "error": f"Cannot send a reminder for an invoice with status {inv['status']}."}
        if inv["disputed"]:
            return {"success": False, "error": "Guardrail: Disputed invoices must be escalated, not emailed."}
        if _contacted_recently(inv["last_contacted"], cooldown_days=7):
            return {"success": False, "error": "Guardrail: Already contacted within the last 7 days."}

        now_iso = datetime.now().isoformat(timespec="seconds")
        new_status = "FIRM_NOTICE_SENT" if params.tone == "FIRM" else "REMINDER_1_SENT"

        conn.execute(
            """
            INSERT INTO followup_logs (invoice_id, client_id, action_taken, tone, email_body, timestamp)
            VALUES (?, ?, 'SEND_REMINDER', ?, ?, ?)
            """,
            (params.invoice_id, inv["client_id"], params.tone, params.message_body, now_iso),
        )
        conn.execute(
            """
            UPDATE invoices
            SET status = ?, reminder_count = reminder_count + 1, last_contacted = ?
            WHERE invoice_id = ?
            """,
            (new_status, now_iso, params.invoice_id),
        )
        conn.commit()

    return {
        "success": True,
        "invoice_id": params.invoice_id,
        "recipient": inv["client_email"],
        "tone": params.tone,
        "status": new_status,
        "timestamp": now_iso,
    }


def flag_for_accounting(
    invoice_id: str,
    risk_level: Literal["MEDIUM", "HIGH"],
    reason: str,
) -> dict[str, Any]:
    """Escalate a high-risk, >60d, >$5,000, or disputed invoice for human review."""
    params = EscalationInput(
        invoice_id=invoice_id,
        risk_level=risk_level,
        reason=reason,
    )

    with get_connection() as conn:
        inv = conn.execute(
            "SELECT invoice_id, client_id FROM invoices WHERE invoice_id = ?",
            (params.invoice_id,),
        ).fetchone()
        if not inv:
            return {"success": False, "error": f"Invoice {params.invoice_id} not found."}

        now_iso = datetime.now().isoformat(timespec="seconds")

        conn.execute(
            """
            INSERT INTO escalations (invoice_id, client_id, risk_level, reason, resolved, timestamp)
            VALUES (?, ?, ?, ?, 0, ?)
            """,
            (params.invoice_id, inv["client_id"], params.risk_level, params.reason, now_iso),
        )
        conn.execute(
            "UPDATE invoices SET status = 'ESCALATED' WHERE invoice_id = ?",
            (params.invoice_id,),
        )
        conn.commit()

    return {
        "success": True,
        "invoice_id": params.invoice_id,
        "risk_level": params.risk_level,
        "status": "ESCALATED",
        "timestamp": now_iso,
    }