"""Integration tests for the API, database tools, and AI tool contracts."""

from agent.tool_contracts import get_overdue_invoices as agent_get_overdue_invoices
from backend import main as api
from backend.database import get_connection
from backend.tools import flag_for_accounting, send_reminder_email
import agent.agent as ai_agent
from fastapi.testclient import TestClient


def _initialize_demo_db(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "finance.db"))
    api.startup_event()


def test_agent_tools_and_dashboard_share_the_database(monkeypatch, tmp_path):
    _initialize_demo_db(monkeypatch, tmp_path)

    overdue = agent_get_overdue_invoices.invoke({"min_days": 30})
    assert overdue["count"] > 0
    assert any(invoice["invoice_id"] == "INV-1001" for invoice in overdue["invoices"])

    sent = send_reminder_email(
        "INV-1001",
        "polite",
        "Hello, this is a reminder that invoice INV-1001 is overdue.",
    )
    assert sent["success"] is True

    dashboard = api.get_dashboard_state()
    invoice = next(item for item in dashboard["invoices"] if item["invoice_id"] == "INV-1001")
    assert invoice["status"] == "REMINDER_1_SENT"
    assert any(email["invoice_id"] == "INV-1001" for email in dashboard["emails"])


def test_agent_run_returns_database_state(monkeypatch, tmp_path):
    _initialize_demo_db(monkeypatch, tmp_path)
    monkeypatch.setattr(api, "has_live_llm_config", lambda _policy: False)

    result = api.run_agent_endpoint()

    assert result["status"] == "ok"
    assert result["mode"] == "offline_rules"
    assert result["trace"]
    assert result["dashboard"]["invoices"]
    assert result["dashboard"]["escalations"]
    with get_connection() as conn:
        status = conn.execute(
            "SELECT status FROM invoices WHERE invoice_id = 'INV-1003'"
        ).fetchone()["status"]
    assert status == "ESCALATED"


def test_agent_endpoint_runs_the_ar_agent_when_configured(monkeypatch, tmp_path):
    _initialize_demo_db(monkeypatch, tmp_path)
    modes = []
    monkeypatch.setattr(api, "has_live_llm_config", lambda _policy: True)
    monkeypatch.setattr(
        ai_agent,
        "run_agent",
        lambda mode: modes.append(mode) or {"trace": [{"phase": "FINAL_ACTION"}]},
    )

    result = api.run_agent_endpoint()

    assert modes == ["ar_only"]
    assert result["mode"] == "llm_agent"
    assert result["trace"][0]["phase"] == "FINAL_ACTION"
    assert result["dashboard"]["invoices"]


def test_dashboard_loads_assets_from_static_mount(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "finance.db"))

    with TestClient(api.app) as client:
        page = client.get("/")
        assert page.status_code == 200
        assert 'href="/static/styles.css"' in page.text
        assert 'src="/static/app.js"' in page.text
        assert client.get("/static/styles.css").status_code == 200
        assert client.get("/static/app.js").status_code == 200


def test_dashboard_can_resolve_an_escalation(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "finance.db"))

    with TestClient(api.app) as client:
        flag_for_accounting("INV-1003", "HIGH", "Requires accountant review.")
        escalation = api.get_dashboard_state()["escalations"][0]

        response = client.post(f"/escalations/{escalation['esc_id']}/resolve")

        assert response.status_code == 200
        assert response.json()["status"] == "ok"
        assert api.get_dashboard_state()["escalations"] == []
