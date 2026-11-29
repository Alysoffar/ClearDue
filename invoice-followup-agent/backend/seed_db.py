from datetime import date, datetime, timedelta
from backend.database import get_connection, get_db_path, reset_tables


def days_ago(n: int) -> str:
    """Return an ISO date string (YYYY-MM-DD) for n days before today."""
    return (date.today() - timedelta(days=n)).isoformat()


def timestamp_days_ago(n: int) -> str:
    """Return an ISO datetime string for n days before now."""
    return (datetime.now() - timedelta(days=n)).isoformat(timespec="seconds")


def seed_database() -> None:
    """Reset the SQLite schema and populate realistic demo data."""
    reset_tables()

    # (client_id, name, email, category, reliability_score, prior_late_count, flexible_terms, late_penalty, notes)
    clients = [
        ("CLI-001", "CloudCore Hosting", "billing@cloudcore.io", "Infrastructure", 98, 0, 0, "Service suspension after 45d", "Runs production servers; must be paid first."),
        ("CLI-002", "Nile Raw Materials", "finance@nileraw.com", "Core Supplier", 90, 1, 0, "5% late fee + delivery hold", "Primary supply chain vendor; critical to operations."),
        ("CLI-003", "Vertex Industrial", "accounts@vertexind.com", "Equipment Lease", 60, 2, 0, "Legal escalation after 60d", "High-value contract; strict terms."),
        ("CLI-004", "Horizon Med Supply", "billing@horizonmed.com", "Operations", 95, 0, 1, "None", "Always settles smoothly."),
        ("CLI-005", "Delta Office Supplies", "ap@deltaoffice.com", "Office Supplies", 85, 1, 1, "None", "Flexible vendor; usually approves 14-day extensions."),
        ("CLI-006", "Oasis Tech Solutions", "finance@oasistech.io", "Software", 70, 1, 0, "2% monthly interest", "Active billing dispute over seat count."),
        ("CLI-007", "Red Sea Marketing", "billing@redseamktg.com", "Marketing", 88, 0, 1, "None", "Non-essential campaign invoice; open to extra time."),
        ("CLI-008", "Metro Pantry & Catering", "orders@metropantry.com", "Office Perks", 80, 1, 1, "None", "Low-priority catering; already requested extension 2 days ago."),
    ]

    # (invoice_id, client_id, amount, due_date, status, importance_level, priority_rank, priority_reason,
    #  reminder_count, extension_requested, requested_new_due_date, last_contacted, disputed)
    invoices = [
        # 1. CRITICAL: Production servers -> Agent should rank Priority #1 (Pay First)
        ("INV-1001", "CLI-001", 2400.00, days_ago(35), "UNPAID", "CRITICAL", None, None, 0, 0, None, None, 0),

        # 2. HIGH: Core supplier with late fee -> Agent should rank Priority #2
        ("INV-1002", "CLI-002", 3200.00, days_ago(42), "UNPAID", "HIGH", None, None, 1, 0, None, timestamp_days_ago(14), 0),

        # 3. ESCALATE: >60 days overdue AND >$5,000 -> Flag for accounting
        ("INV-1003", "CLI-003", 8500.00, days_ago(65), "UNPAID", "CRITICAL", None, None, 2, 0, None, timestamp_days_ago(20), 0),

        # 4. PAID: Already settled -> Ignore
        ("INV-1004", "CLI-004", 950.00, days_ago(10), "PAID", "MEDIUM", None, None, 0, 0, None, None, 0),

        # 5. LOW + FLEXIBLE: Office supplies -> Agent should email asking for extra time to pay
        ("INV-1005", "CLI-005", 650.00, days_ago(38), "UNPAID", "LOW", None, None, 0, 0, None, None, 0),

        # 6. DISPUTED: Active dispute -> Flag for accounting (do not pay or request extension)
        ("INV-1006", "CLI-006", 1900.00, days_ago(36), "UNPAID", "MEDIUM", None, None, 0, 0, None, None, 1),

        # 7. LOW + FLEXIBLE: Non-essential marketing -> Agent should email asking for extra time
        ("INV-1007", "CLI-007", 1100.00, days_ago(47), "UNPAID", "LOW", None, None, 0, 0, None, None, 0),

        # 8. DUPLICATE PREVENTION: Extension already requested 2 days ago -> Skip
        ("INV-1008", "CLI-008", 480.00, days_ago(40), "EXTENSION_REQUESTED", "LOW", 8, "Low priority; extension already sent.", 1, 1, days_ago(-12), timestamp_days_ago(2), 0),

        # 9. UNDER 30 DAYS: Not yet past 30-day threshold -> Ignore
        ("INV-1009", "CLI-001", 780.00, days_ago(15), "UNPAID", "HIGH", None, None, 0, 0, None, None, 0),

        # 10. ESCALATE (>60 days): Overdue 72 days -> Flag for accounting
        ("INV-1010", "CLI-005", 890.00, days_ago(72), "UNPAID", "MEDIUM", None, None, 2, 0, None, timestamp_days_ago(25), 0),
    ]

    followup_logs = [
        (
            "INV-1002",
            "CLI-002",
            "PRIORITIZE",
            "POLITE",
            "Logged vendor warning: 5% late fee applies if unpaid past 45 days.",
            timestamp_days_ago(14),
        ),
        (
            "INV-1008",
            "CLI-008",
            "REQUEST_EXTENSION",
            "EXTENSION_REQUEST",
            "Hi Metro Pantry Team, could we request a 14-day extension on invoice INV-1008 ($480.00) while we finalize this month's payables?",
            timestamp_days_ago(2),
        ),
    ]

    with get_connection() as conn:
        conn.executemany(
            """
            INSERT INTO clients (
                client_id, name, email, category, reliability_score,
                prior_late_count, flexible_terms, late_penalty, notes
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            clients,
        )
        conn.executemany(
            """
            INSERT INTO invoices (
                invoice_id, client_id, amount, due_date, status,
                importance_level, priority_rank, priority_reason,
                reminder_count, extension_requested, requested_new_due_date,
                last_contacted, disputed
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            invoices,
        )
        conn.executemany(
            """
            INSERT INTO followup_logs (
                invoice_id, client_id, action_taken, tone, email_body, timestamp
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            followup_logs,
        )
        conn.commit()

    print(f"Seeded database successfully at: {get_db_path()}")
    print(f"Inserted {len(clients)} accounts, {len(invoices)} invoices, and {len(followup_logs)} historical logs.")


if __name__ == "__main__":
    seed_database()