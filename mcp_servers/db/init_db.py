import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "erp_mock.db"


def init_db():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.executescript(
        """
        DROP TABLE IF EXISTS identity_users;
        DROP TABLE IF EXISTS erp_roles;
        DROP TABLE IF EXISTS user_erp_roles;
        DROP TABLE IF EXISTS sod_rules;
        DROP TABLE IF EXISTS audit_tickets;

        CREATE TABLE identity_users (
            user_id TEXT PRIMARY KEY,
            email TEXT UNIQUE NOT NULL,
            full_name TEXT NOT NULL,
            department TEXT NOT NULL,
            manager_email TEXT NOT NULL,
            status TEXT NOT NULL  -- ACTIVE, DISABLED
        );

        CREATE TABLE erp_roles (
            role_id TEXT PRIMARY KEY,
            role_name TEXT NOT NULL,
            description TEXT NOT NULL,
            risk_level TEXT NOT NULL -- LOW, MEDIUM, HIGH
        );

        CREATE TABLE user_erp_roles (
            user_id TEXT NOT NULL,
            role_id TEXT NOT NULL,
            assigned_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, role_id)
        );

        CREATE TABLE sod_rules (
            rule_id TEXT PRIMARY KEY,
            role_a TEXT NOT NULL,
            role_b TEXT NOT NULL,
            severity TEXT NOT NULL, -- CRITICAL, HIGH, MEDIUM
            risk_description TEXT NOT NULL
        );

        CREATE TABLE audit_tickets (
            ticket_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            requested_role TEXT NOT NULL,
            status TEXT NOT NULL, -- PENDING_MANAGER_APPROVAL, APPROVED, REJECTED
            justification TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        """
    )

    # Seed Identity Users (Entra ID / Google Workspace mock)
    cur.executemany(
        "INSERT INTO identity_users VALUES (?, ?, ?, ?, ?, ?)",
        [
            ("U1001", "alex.chen@acme.com", "Alex Chen", "Finance - AP", "maria.gomez@acme.com", "ACTIVE"),
            ("U1002", "sam.lee@acme.com", "Sam Lee", "Procurement", "david.kim@acme.com", "DISABLED"),
        ],
    )

    # Seed ERP Roles
    cur.executemany(
        "INSERT INTO erp_roles VALUES (?, ?, ?, ?)",
        [
            ("Z_AP_VENDOR_CREATE", "Maintain Vendor Master", "Create and edit vendor bank details (FK01/XK01)", "HIGH"),
            ("Z_AP_PAYMENT_RUN", "Execute Vendor Payments", "Run automatic payment program (F110)", "HIGH"),
            ("Z_AP_INVOICE_DISPLAY", "Display Vendor Invoices", "Read-only invoice reporting (FB03)", "LOW"),
        ],
    )

    # Seed Existing Role Assignments (Alex already creates vendors)
    cur.execute(
        "INSERT INTO user_erp_roles (user_id, role_id) VALUES ('U1001', 'Z_AP_VENDOR_CREATE')"
    )

    # Seed SoD Ruleset
    cur.execute(
        "INSERT INTO sod_rules VALUES (?, ?, ?, ?, ?)",
        (
            "SOD-FIN-001",
            "Z_AP_VENDOR_CREATE",
            "Z_AP_PAYMENT_RUN",
            "CRITICAL",
            "Fictitious Vendor Fraud: User can create a fake vendor and execute payments to them.",
        ),
    )

    conn.commit()
    conn.close()
    print(f"Database initialized at {DB_PATH}")


if __name__ == "__main__":
    init_db()