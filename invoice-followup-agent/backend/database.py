import os
import sqlite3
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def get_db_path() -> Path:
    """Return the resolved path to the SQLite database file."""
    raw_path = os.getenv("DATABASE_PATH", "data/finance.db")
    db_path = Path(raw_path)
    if not db_path.is_absolute():
        db_path = PROJECT_ROOT / db_path
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return db_path


def get_connection() -> sqlite3.Connection:
    """Open a SQLite connection with dict-like rows and foreign key enforcement."""
    conn = sqlite3.connect(get_db_path())
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db() -> None:
    """Create the four core tables if they do not already exist."""
    schema_sql = """
    CREATE TABLE IF NOT EXISTS clients (
        client_id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        email TEXT NOT NULL,
        category TEXT NOT NULL DEFAULT 'General',
        reliability_score INTEGER NOT NULL DEFAULT 100,
        prior_late_count INTEGER NOT NULL DEFAULT 0,
        flexible_terms INTEGER NOT NULL DEFAULT 0, -- 0 = Strict, 1 = Open to extensions
        late_penalty TEXT DEFAULT 'None',
        notes TEXT DEFAULT ''
    );

    CREATE TABLE IF NOT EXISTS invoices (
        invoice_id TEXT PRIMARY KEY,
        client_id TEXT NOT NULL,
        amount REAL NOT NULL,
        due_date TEXT NOT NULL,                    -- ISO format: YYYY-MM-DD
        status TEXT NOT NULL DEFAULT 'UNPAID',     -- UNPAID, PAID, EXTENSION_REQUESTED, SCHEDULED_FOR_PAYMENT, ESCALATED
        importance_level TEXT NOT NULL DEFAULT 'MEDIUM', -- CRITICAL, HIGH, MEDIUM, LOW
        priority_rank INTEGER DEFAULT NULL,        -- 1 = Pay First, set by agent
        priority_reason TEXT DEFAULT NULL,         -- Agent explanation for rank
        reminder_count INTEGER NOT NULL DEFAULT 0,
        extension_requested INTEGER NOT NULL DEFAULT 0, -- 0 = No, 1 = Yes
        requested_new_due_date TEXT DEFAULT NULL,  -- ISO date if extension requested
        last_contacted TEXT DEFAULT NULL,          -- ISO timestamp or NULL
        disputed INTEGER NOT NULL DEFAULT 0,       -- 0 = False, 1 = True
        FOREIGN KEY (client_id) REFERENCES clients(client_id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS followup_logs (
        log_id INTEGER PRIMARY KEY AUTOINCREMENT,
        invoice_id TEXT NOT NULL,
        client_id TEXT NOT NULL,
        action_taken TEXT NOT NULL,                -- e.g., REQUEST_EXTENSION, SEND_REMINDER, PRIORITIZE
        tone TEXT NOT NULL,                        -- POLITE, FIRM, EXTENSION_REQUEST
        email_body TEXT NOT NULL,
        timestamp TEXT NOT NULL,
        FOREIGN KEY (invoice_id) REFERENCES invoices(invoice_id) ON DELETE CASCADE,
        FOREIGN KEY (client_id) REFERENCES clients(client_id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS escalations (
        esc_id INTEGER PRIMARY KEY AUTOINCREMENT,
        invoice_id TEXT NOT NULL,
        client_id TEXT NOT NULL,
        risk_level TEXT NOT NULL,                  -- MEDIUM or HIGH
        reason TEXT NOT NULL,
        resolved INTEGER NOT NULL DEFAULT 0,       -- 0 = Open, 1 = Resolved
        timestamp TEXT NOT NULL,
        FOREIGN KEY (invoice_id) REFERENCES invoices(invoice_id) ON DELETE CASCADE,
        FOREIGN KEY (client_id) REFERENCES clients(client_id) ON DELETE CASCADE
    );
    """
    with get_connection() as conn:
        conn.executescript(schema_sql)
        conn.commit()


def reset_tables() -> None:
    """Drop all tables and recreate a clean schema (used by seed_db and /reset-db)."""
    drop_sql = """
    PRAGMA foreign_keys = OFF;
    DROP TABLE IF EXISTS escalations;
    DROP TABLE IF EXISTS followup_logs;
    DROP TABLE IF EXISTS invoices;
    DROP TABLE IF EXISTS clients;
    PRAGMA foreign_keys = ON;
    """
    with get_connection() as conn:
        conn.executescript(drop_sql)
        conn.commit()
    init_db()


if __name__ == "__main__":
    init_db()
    print(f"Database initialized at: {get_db_path()}")