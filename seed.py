"""Populate the database with realistic sample users, complaints, updates, and notifications."""

from datetime import datetime, timedelta, timezone

from werkzeug.security import generate_password_hash

from app import create_app
from app.db import get_db
from app.services import create_notification, generate_complaint_code


def ts_days_ago(days, hours=0):
    return (datetime.now(timezone.utc) - timedelta(days=days, hours=hours)).strftime("%Y-%m-%d %H:%M:%S")


def ts_hours_from(base_str, hours):
    dt = datetime.strptime(base_str, "%Y-%m-%d %H:%M:%S")
    return (dt + timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")


def run_seed():
    app = create_app()
    with app.app_context():
        db = get_db()

        sample_users = [
            ("Priya Sharma", "priya@smarttrack.local", "User@12345", "+91-9876543210", "Engineering Dept"),
            ("Rahul Verma", "rahul@smarttrack.local", "User@12345", "+91-9876543211", "Operations"),
            ("Ananya Nair", "ananya@smarttrack.local", "User@12345", "+91-9876543212", "Finance"),
        ]
        user_ids = {}
        for name, email, pwd, phone, dept in sample_users:
            row = db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
            if row:
                user_ids[email] = row["id"]
            else:
                cur = db.execute(
                    """
                    INSERT INTO users (full_name, email, password_hash, role, phone, department_label)
                    VALUES (?, ?, ?, 'user', ?, ?)
                    """,
                    (name, email, generate_password_hash(pwd), phone, dept),
                )
                user_ids[email] = cur.lastrowid

        admin = db.execute("SELECT id FROM users WHERE role = 'admin' LIMIT 1").fetchone()
        admin_id = admin["id"] if admin else None

        existing_complaints = db.execute("SELECT COUNT(*) AS cnt FROM complaints").fetchone()["cnt"]
        if existing_complaints > 0:
            db.commit()
            print("Database already has complaints; skipping sample complaint seeding.")
            return

        categories = {r["name"]: r["id"] for r in db.execute("SELECT id, name FROM categories").fetchall()}
        departments = {r["code"]: r["id"] for r in db.execute("SELECT id, code FROM departments").fetchall()}

        samples = [
            {
                "user": "priya@smarttrack.local",
                "title": "Wi-Fi dropping repeatedly on 3rd floor wing B",
                "desc": "For the past two days the wireless network disconnects every 15 minutes during meetings and blocks access to internal tools.",
                "cat": "IT / Technical Issue",
                "dept": "IT",
                "priority": "High",
                "status": "In Progress",
                "location": "Block B, 3rd Floor",
                "assigned_to": "Arjun Mehta (NetOps)",
                "days_ago": 2,
                "note": "Access point firmware diagnostics started; replacement AP scheduled if packet loss persists.",
            },
            {
                "user": "rahul@smarttrack.local",
                "title": "Air conditioning not cooling in Conference Room 204",
                "desc": "Room temperature exceeds 29°C during afternoon client presentations. Thermostat appears unresponsive.",
                "cat": "Infrastructure & Maintenance",
                "dept": "FAC",
                "priority": "Medium",
                "status": "Assigned",
                "location": "Main Building, Room 204",
                "assigned_to": "HVAC Team",
                "days_ago": 3,
                "note": "Assigned to Facilities HVAC technician for compressor inspection.",
            },
            {
                "user": "ananya@smarttrack.local",
                "title": "Duplicate invoice charge on monthly service receipt",
                "desc": "Invoice #INV-4421 shows two identical line items of Rs. 2,500 processed on December 14. Requesting reversal.",
                "cat": "Billing & Payments",
                "dept": "FIN",
                "priority": "Critical",
                "status": "Under Review",
                "location": "Billing Portal",
                "assigned_to": "Kavita Rao",
                "days_ago": 1,
                "note": "Payment gateway logs requested to verify duplicate capture.",
            },
            {
                "user": "priya@smarttrack.local",
                "title": "Main lobby access card reader unresponsive after 7 PM",
                "desc": "Employees with valid RFID badges cannot enter through the east turnstile after office hours.",
                "cat": "Safety & Security",
                "dept": "SEC",
                "priority": "High",
                "status": "Resolved",
                "location": "East Lobby Turnstile",
                "assigned_to": "Security Desk",
                "days_ago": 6,
                "resolution": "Replaced faulty reader controller and verified badge sync across 24/7 access profiles.",
                "note": "Reader hardware swapped and tested with after-hours badges.",
            },
            {
                "user": "rahul@smarttrack.local",
                "title": "Delay in reimbursement approval for November travel",
                "desc": "Claim #TRV-884 was submitted 18 days ago with all receipts attached, still awaiting processing.",
                "cat": "Service Quality & Delay",
                "dept": "OPS",
                "priority": "Low",
                "status": "Closed",
                "location": "HR/Expense Portal",
                "assigned_to": "Payroll Desk",
                "days_ago": 12,
                "resolution": "Claim approved and credited to bank account in batch payout #BP-2026-12.",
                "note": "Reimbursement processed and confirmed by employee.",
            },
            {
                "user": "ananya@smarttrack.local",
                "title": "Broken desk chair armrest in Finance bay",
                "desc": "Workstation F-12 chair armrest snapped off and poses a minor pinch hazard during daily use.",
                "cat": "Infrastructure & Maintenance",
                "dept": "FAC",
                "priority": "Low",
                "status": "Submitted",
                "location": "Finance Bay, Seat F-12",
                "assigned_to": "",
                "days_ago": 0,
                "note": "Complaint registered with Low priority.",
            },
            {
                "user": "priya@smarttrack.local",
                "title": "Server VPN certificate expiry warning blocking remote deploys",
                "desc": "Staging VPN client throws TLS expiry errors since this morning, halting remote QA deployments.",
                "cat": "IT / Technical Issue",
                "dept": "IT",
                "priority": "Critical",
                "status": "In Progress",
                "location": "Remote / VPN Gateway",
                "assigned_to": "Sneha Kulkarni",
                "days_ago": 0,
                "note": "Renewing intermediate certificate on primary gateway node.",
            },
            {
                "user": "rahul@smarttrack.local",
                "title": "Incorrect shift schedule notification sent to evening staff",
                "desc": "Several team members received duplicate holiday shift SMS alerts causing roster confusion.",
                "cat": "Workplace / Conduct",
                "dept": "ADM",
                "priority": "Medium",
                "status": "Resolved",
                "location": "Roster System",
                "assigned_to": "HR Coordinator",
                "days_ago": 5,
                "resolution": "Sent corrected shift roster email and patched duplicate trigger rule in scheduler.",
                "note": "Corrected schedule communicated to affected staff.",
            },
        ]

        sla_hours = {"Critical": 6, "High": 24, "Medium": 72, "Low": 120}
        for s in samples:
            code = generate_complaint_code(db)
            created_at = ts_days_ago(s["days_ago"], hours=2)
            sla_due = ts_hours_from(created_at, sla_hours[s["priority"]])
            resolved_at = ts_hours_from(created_at, 18) if s["status"] in ("Resolved", "Closed") else None
            closed_at = ts_hours_from(created_at, 36) if s["status"] == "Closed" else None

            cur = db.execute(
                """
                INSERT INTO complaints (
                    complaint_code, user_id, title, description, category_id, priority,
                    status, location, department_id, assigned_to, resolution_summary,
                    sla_due_at, resolved_at, closed_at, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    code,
                    user_ids[s["user"]],
                    s["title"],
                    s["desc"],
                    categories[s["cat"]],
                    s["priority"],
                    s["status"],
                    s["location"],
                    departments[s["dept"]],
                    s["assigned_to"],
                    s.get("resolution", ""),
                    sla_due,
                    resolved_at,
                    closed_at,
                    created_at,
                    resolved_at or created_at,
                ),
            )
            cid = cur.lastrowid
            db.execute(
                """
                INSERT INTO complaint_updates (complaint_id, actor_id, old_status, new_status, note, is_internal, created_at)
                VALUES (?, ?, '', 'Submitted', ?, 0, ?)
                """,
                (cid, user_ids[s["user"]], f"Complaint registered with {s['priority']} priority.", created_at),
            )
            if s["status"] != "Submitted":
                db.execute(
                    """
                    INSERT INTO complaint_updates (complaint_id, actor_id, old_status, new_status, note, is_internal, created_at)
                    VALUES (?, ?, 'Submitted', ?, ?, 0, ?)
                    """,
                    (cid, admin_id, s["status"], s["note"], ts_hours_from(created_at, 4)),
                )
            create_notification(
                db,
                user_ids[s["user"]],
                cid,
                f"{code}: {s['status']}",
                s["note"],
                "success" if s["status"] in ("Resolved", "Closed") else "info",
            )

        db.commit()
        print(f"Seeded {len(samples)} sample complaints successfully.")
        print("Demo accounts:")
        print("  Admin: admin@smarttrack.local / Admin@12345")
        print("  User : priya@smarttrack.local / User@12345")
        print("  User : rahul@smarttrack.local / User@12345")
        print("  User : ananya@smarttrack.local / User@12345")


if __name__ == "__main__":
    run_seed()
