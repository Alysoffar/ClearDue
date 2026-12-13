from datetime import date
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from agent.config import DEFAULT_POLICY
from agent.llm import has_live_llm_config
from backend.database import get_connection, init_db
from backend.seed_db import seed_database
from backend.tools import (
    flag_for_accounting,
    get_client_history,
    get_overdue_invoices,
    rank_invoice_priority,
    request_payment_extension,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"

app = FastAPI(title="ClearDue — Invoice & Payment Priority Agent API")


@app.get("/.well-known/appspecific/com.chrome.devtools.json", include_in_schema=False)
def chrome_devtools_config() -> Response:
    return Response(status_code=204)


# Allow a separately served local frontend to call the API.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def startup_event() -> None:
    init_db()
    with get_connection() as conn:
        has_clients = conn.execute("SELECT EXISTS(SELECT 1 FROM clients)").fetchone()[0]
    if not has_clients:
        seed_database()


def _days_overdue(due_date_str: str) -> int:
    return max(0, (date.today() - date.fromisoformat(due_date_str)).days)


def _run_fallback_workflow() -> list[dict[str, str]]:
    """
    Run the offline AR workflow with the same SQLite tools as the AI agent.
    """
    trace: list[dict[str, str]] = []
    trace.append({
        "type": "perception",
        "label": "1. Perception",
        "message": "Calling get_overdue_invoices(min_days=30) on finance.db...",
    })

    overdue = get_overdue_invoices(min_days=30)
    if not overdue:
        trace.append({
            "type": "action",
            "label": "Complete",
            "message": "No unprocessed overdue invoices found.",
        })
        return trace

    trace.append({
        "type": "tool",
        "label": "Tool Output",
        "message": f"Found {len(overdue)} overdue invoice(s): {', '.join(i['invoice_id'] for i in overdue)}",
    })

    importance_weight = {"CRITICAL": 1, "HIGH": 2, "MEDIUM": 3, "LOW": 4}
    overdue.sort(key=lambda x: (importance_weight.get(x["importance_level"], 5), -x["days_overdue"]))

    next_rank = 1
    for inv in overdue:
        inv_id = inv["invoice_id"]
        history = get_client_history(inv["client_id"])
        notes = history.get("client", {}).get("notes", "")

        trace.append({
            "type": "memory",
            "label": f"Memory Lookup ({inv_id})",
            "message": f"get_client_history({inv['client_id']}) -> {notes}",
        })

        # 1. Escalation Guardrails (>60d, >$5,000, or disputed)
        if inv["disputed"] or inv["days_overdue"] > 60 or inv["amount"] > 5000:
            reason = (
                "Active billing dispute flagged in database."
                if inv["disputed"]
                else f"Exceeded autonomy guardrail ({inv['days_overdue']}d overdue, ${inv['amount']:,.2f})."
            )
            trace.append({
                "type": "reasoning",
                "label": f"Reasoning ({inv_id})",
                "message": f"{reason} Escalating to human accounting review.",
            })
            flag_for_accounting(inv_id, "HIGH", reason)
            trace.append({
                "type": "escalate",
                "label": "Tool -> flag_for_accounting()",
                "message": f"Locked {inv_id} as ESCALATED (HIGH risk).",
            })
            continue

        # 2. Low-priority & flexible terms -> Request extra time to pay
        if inv["importance_level"] == "LOW" and inv["flexible_terms"]:
            if inv["extension_requested"]:
                trace.append({
                    "type": "reasoning",
                    "label": f"Duplicate Guardrail ({inv_id})",
                    "message": "Extension already requested recently. Skipping to avoid spamming vendor.",
                })
                continue

            rank_invoice_priority(
                inv_id,
                priority_rank=8,
                priority_reason="Low operational urgency with flexible vendor terms; defer payment.",
                schedule_payment=False,
            )
            email_body = (
                f"Hi {inv['client_name']} Team,\n\n"
                f"We are reviewing our payables for this cycle and noticed invoice {inv_id} "
                f"(${inv['amount']:,.2f}). Could we request a 14-day extension while we finalize "
                f"critical vendor disbursements? Thank you for your flexibility."
            )
            res = request_payment_extension(inv_id, extra_days=14, message_body=email_body)
            if res.get("success"):
                trace.append({
                    "type": "action",
                    "label": "Tool -> request_payment_extension()",
                    "message": f"Sent 14-day extension request to {inv['client_email']} (new target: {res['requested_new_due_date']}).",
                })
            else:
                trace.append({
                    "type": "reasoning",
                    "label": f"Guardrail ({inv_id})",
                    "message": res.get("error", "Skipped."),
                })
            continue

        # 3. Critical / High priority -> Rank to pay first
        reason = f"{inv['importance_level']} importance ({inv['category']}); penalty: {inv['late_penalty']}."
        trace.append({
            "type": "reasoning",
            "label": f"Reasoning ({inv_id})",
            "message": f"Ranking Priority #{next_rank} (Pay First) — {reason}",
        })
        rank_invoice_priority(
            inv_id,
            priority_rank=next_rank,
            priority_reason=reason,
            schedule_payment=True,
        )
        trace.append({
            "type": "action",
            "label": "Tool -> rank_invoice_priority()",
            "message": f"Set {inv_id} to Priority #{next_rank} and status SCHEDULED_FOR_PAYMENT.",
        })
        next_rank += 1

    trace.append({
        "type": "action",
        "label": "Run Complete",
        "message": "Finished evaluating overdue invoices and synced finance.db.",
    })
    return trace


@app.get("/dashboard-state")
def get_dashboard_state() -> dict[str, Any]:
    """Return invoices (ordered by priority rank), sent emails, and escalations."""
    with get_connection() as conn:
        inv_rows = conn.execute(
            """
            SELECT
                i.*,
                c.name AS client_name,
                c.email AS client_email,
                c.category,
                c.flexible_terms,
                c.late_penalty,
                c.notes AS history
            FROM invoices i
            JOIN clients c ON i.client_id = c.client_id
            ORDER BY
                CASE WHEN i.priority_rank IS NULL THEN 999 ELSE i.priority_rank END ASC,
                i.due_date ASC
            """
        ).fetchall()

        email_rows = conn.execute(
            """
            SELECT
                f.log_id,
                f.invoice_id,
                c.name AS client_name,
                c.email AS client_email,
                f.action_taken,
                f.tone,
                f.email_body AS body,
                f.timestamp
            FROM followup_logs f
            JOIN clients c ON f.client_id = c.client_id
            ORDER BY f.timestamp DESC
            """
        ).fetchall()

        esc_rows = conn.execute(
            """
            SELECT
                e.esc_id,
                e.invoice_id,
                c.name AS client_name,
                i.amount,
                e.risk_level,
                e.reason,
                e.resolved,
                e.timestamp
            FROM escalations e
            JOIN clients c ON e.client_id = c.client_id
            JOIN invoices i ON e.invoice_id = i.invoice_id
            WHERE e.resolved = 0
            ORDER BY e.timestamp DESC
            """
        ).fetchall()

    invoices = []
    for r in inv_rows:
        item = dict(r)
        item["days_overdue"] = (
            _days_overdue(item["due_date"])
            if item["status"] not in ("PAID", "RESOLVED")
            else 0
        )
        item["flexible_terms"] = bool(item["flexible_terms"])
        item["disputed"] = bool(item["disputed"])
        item["extension_requested"] = bool(item["extension_requested"])
        invoices.append(item)

    escalations = []
    for r in esc_rows:
        item = dict(r)
        item["resolved"] = bool(item["resolved"])
        escalations.append(item)

    return {
        "invoices": invoices,
        "emails": [dict(r) for r in email_rows],
        "escalations": escalations,
    }


@app.post("/run-agent")
def run_agent_endpoint() -> dict[str, Any]:
    """Run database-backed AR follow-up using the configured agent or safe offline workflow."""
    if has_live_llm_config(DEFAULT_POLICY):
        from agent.agent import run_agent

        result = run_agent(mode="ar_only")
        trace = result["trace"]
        mode = "llm_agent"
    else:
        trace = _run_fallback_workflow()
        mode = "offline_rules"

    return {"status": "ok", "mode": mode, "trace": trace, "dashboard": get_dashboard_state()}


@app.post("/reset-db")
def reset_db_endpoint() -> dict[str, str]:
    """Restore the demo SQLite database from backend/seed_db.py."""
    seed_database()
    return {"status": "ok", "message": "Database reset to initial demo state."}


@app.post("/escalations/{esc_id}/resolve")
def resolve_escalation(esc_id: int) -> dict[str, Any]:
    """Mark an accounting escalation as resolved."""
    with get_connection() as conn:
        esc = conn.execute(
            "SELECT esc_id, invoice_id FROM escalations WHERE esc_id = ?", (esc_id,)
        ).fetchone()
        if not esc:
            raise HTTPException(status_code=404, detail="Escalation not found.")

        conn.execute("UPDATE escalations SET resolved = 1 WHERE esc_id = ?", (esc_id,))
        conn.execute("UPDATE invoices SET status = 'RESOLVED' WHERE invoice_id = ?", (esc["invoice_id"],))
        conn.commit()

    return {"status": "ok", "esc_id": esc_id, "invoice_id": esc["invoice_id"]}


# Optional: serve frontend/ directly from FastAPI if index.html is placed there
if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

    @app.get("/")
    def serve_index():
        index_file = FRONTEND_DIR / "index.html"
        if index_file.exists():
            return FileResponse(str(index_file))
        return {"message": "ClearDue API is running. Visit /docs to test endpoints."}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "backend.main:app",
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "8000")),
    )