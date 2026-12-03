import sqlite3
import uuid
from pathlib import Path
# from fastmcp import FastMCP
from mcp.server.fastmcp import FastMCP

DB_PATH = Path(__file__).parent / "db" / "erp_mock.db"

# mcp = FastMCP("Zero-Trust ERP SoD Gatekeeper")
mcp = FastMCP("Zero-Trust ERP SoD Gatekeeper", host="127.0.0.1", port=8000)


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


@mcp.tool()
def get_identity_user_profile(email: str) -> dict:
    """
    Fetch a user's Identity Provider profile (Entra ID / Google Workspace)
    and their currently assigned ERP roles. Always call this first before
    evaluating or granting any ERP access.
    """
    with get_conn() as conn:
        user = conn.execute(
            "SELECT * FROM identity_users WHERE email = ?", (email,)
        ).fetchone()
        if not user:
            return {"error": f"User '{email}' not found in Identity Provider."}

        roles = conn.execute(
            """
            SELECT r.role_id, r.role_name, r.risk_level
            FROM user_erp_roles ur
            JOIN erp_roles r ON ur.role_id = r.role_id
            WHERE ur.user_id = ?
            """,
            (user["user_id"],),
        ).fetchall()

        return {
            "identity": dict(user),
            "current_erp_roles": [dict(r) for r in roles],
        }


@mcp.tool()
def simulate_erp_sod_risk(email: str, requested_role_id: str) -> dict:
    """
    Simulate Segregation of Duties (SoD) conflicts if `requested_role_id`
    were assigned to the user. Returns whether the request is compliant
    or lists any blocking SoD rules.
    """
    with get_conn() as conn:
        user = conn.execute(
            "SELECT user_id, status FROM identity_users WHERE email = ?", (email,)
        ).fetchone()
        if not user:
            return {"error": f"User '{email}' not found."}
        if user["status"] != "ACTIVE":
            return {"compliant": False, "reason": "Identity account is DISABLED."}

        current_roles = [
            r["role_id"]
            for r in conn.execute(
                "SELECT role_id FROM user_erp_roles WHERE user_id = ?",
                (user["user_id"],),
            ).fetchall()
        ]

        conflicts = []
        for existing in current_roles:
            rule = conn.execute(
                """
                SELECT * FROM sod_rules
                WHERE (role_a = ? AND role_b = ?) OR (role_a = ? AND role_b = ?)
                """,
                (existing, requested_role_id, requested_role_id, existing),
            ).fetchone()
            if rule:
                conflicts.append(dict(rule))

        return {
            "email": email,
            "requested_role": requested_role_id,
            "compliant": len(conflicts) == 0,
            "conflicts": conflicts,
            "safe_alternative_hint": "Z_AP_INVOICE_DISPLAY" if conflicts else None,
        }


@mcp.tool()
def provision_erp_role(email: str, role_id: str) -> dict:
    """
    Provision an ERP role to a user. Enforces a hard Zero-Trust guardrail:
    refuses execution if the user is inactive or if an SoD conflict exists.
    """
    sim = simulate_erp_sod_risk(email, role_id)
    if not sim.get("compliant"):
        return {
            "status": "BLOCKED",
            "message": "Hard guardrail triggered: Cannot provision role due to SoD conflict or inactive identity.",
            "details": sim,
        }

    with get_conn() as conn:
        user = conn.execute(
            "SELECT user_id FROM identity_users WHERE email = ?", (email,)
        ).fetchone()
        conn.execute(
            "INSERT OR IGNORE INTO user_erp_roles (user_id, role_id) VALUES (?, ?)",
            (user["user_id"], role_id),
        )
        conn.commit()

    return {"status": "PROVISIONED", "email": email, "role_id": role_id}


@mcp.tool()
def create_exception_ticket(
    email: str, requested_role_id: str, business_justification: str
) -> dict:
    """
    Create a formal GRC exception approval ticket routed to the user's manager
    when an SoD conflict blocks automatic provisioning.
    """
    ticket_id = f"GRC-{uuid.uuid4().hex[:6].upper()}"
    with get_conn() as conn:
        user = conn.execute(
            "SELECT user_id, manager_email FROM identity_users WHERE email = ?",
            (email,),
        ).fetchone()
        if not user:
            return {"error": f"User '{email}' not found."}

        conn.execute(
            """
            INSERT INTO audit_tickets (ticket_id, user_id, requested_role, status, justification)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                ticket_id,
                user["user_id"],
                requested_role_id,
                "PENDING_MANAGER_APPROVAL",
                business_justification,
            ),
        )
        conn.commit()

    return {
        "ticket_id": ticket_id,
        "routed_to_manager": user["manager_email"],
        "status": "PENDING_MANAGER_APPROVAL",
    }


if __name__ == "__main__":
    mcp.run(transport="streamable-http")