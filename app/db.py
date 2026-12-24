import sqlite3
from pathlib import Path

from flask import current_app, g

from .security import hash_password


DEFAULT_DEPARTMENTS = [
    ("IT & Network Support", "IT", "Handles hardware, software, Wi-Fi, portal, and account access issues.", "it-support@smarttrack.local"),
    ("Facilities & Maintenance", "FAC", "Electrical, plumbing, HVAC, furniture, cleanliness, and building maintenance.", "facilities@smarttrack.local"),
    ("Billing & Finance", "FIN", "Invoices, fee payments, refunds, reimbursements, and financial discrepancies.", "finance@smarttrack.local"),
    ("Administration & HR", "ADM", "Documentation, records, staff conduct, policy queries, and general administration.", "admin-hr@smarttrack.local"),
    ("Security & Safety", "SEC", "Campus/office safety, access cards, CCTV, parking, and emergency hazards.", "security@smarttrack.local"),
    ("Operations & Service Desk", "OPS", "Transport, scheduling, logistics, and cross-departmental coordination.", "operations@smarttrack.local"),
]

DEFAULT_CATEGORIES = [
    ("IT / Technical Issue", "IT", "Network outages, portal bugs, hardware faults, or login errors."),
    ("Infrastructure & Maintenance", "FAC", "Broken fixtures, power outages, water supply, AC, or cleanliness."),
    ("Billing & Payments", "FIN", "Payment failures, duplicate charges, receipts, or refund delays."),
    ("Service Quality & Delay", "OPS", "Delays in processing, unfulfilled requests, or poor service quality."),
    ("Workplace / Conduct", "ADM", "Policy violations, documentation delays, or interpersonal concerns."),
    ("Safety & Security", "SEC", "Access control issues, unsafe areas, lost items, or security incidents."),
    ("General Inquiry / Other", "ADM", "Complaints that do not fit neatly into the above categories."),
]


def get_db():
    """Return a per-request database connection.

    Uses SQLite by default for zero-config portability. If DB_BACKEND=mysql,
    connects via PyMySQL with a matching ?-to-%s query wrapper if needed.
    """
    if "db" not in g:
        backend = current_app.config.get("DB_BACKEND", "sqlite")
        if backend == "mysql":
            import pymysql  # Optional dependency; see requirements-mysql.txt

            g.db = _MySQLConnectionWrapper(
                pymysql.connect(
                    host=current_app.config["MYSQL_HOST"],
                    port=current_app.config["MYSQL_PORT"],
                    user=current_app.config["MYSQL_USER"],
                    password=current_app.config["MYSQL_PASSWORD"],
                    database=current_app.config["MYSQL_DATABASE"],
                    charset="utf8mb4",
                    cursorclass=pymysql.cursors.DictCursor,
                    autocommit=False,
                )
            )
        else:
            db_path = Path(current_app.config["DATABASE_PATH"])
            try:
                db_path.parent.mkdir(parents=True, exist_ok=True)
            except OSError:
                db_path = Path("/tmp/smarttrack/complaints.db")
                db_path.parent.mkdir(parents=True, exist_ok=True)
                current_app.config["DATABASE_PATH"] = str(db_path)
            conn = sqlite3.connect(str(db_path))
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON;")
            g.db = conn
    return g.db


class _MySQLConnectionWrapper:
    """Thin adapter so SQLite-style db.execute(..., params) works on MySQL too."""

    def __init__(self, raw_conn):
        self._conn = raw_conn

    def execute(self, sql, params=()):
        translated = sql.replace("?", "%s")
        cursor = self._conn.cursor()
        cursor.execute(translated, params)
        return cursor

    def executescript(self, script):
        cursor = self._conn.cursor()
        for stmt in script.split(";"):
            cleaned = stmt.strip()
            if cleaned:
                cursor.execute(cleaned)
        return cursor

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        self._conn.close()


def close_db(e=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db(app):
    """Create schema tables and ensure baseline reference data exists."""
    with app.app_context():
        db = get_db()
        if app.config.get("DB_BACKEND", "sqlite") == "sqlite":
            schema_file = Path(__file__).resolve().parent / "schema.sql"
            db.executescript(schema_file.read_text(encoding="utf-8"))
            db.commit()
        ensure_reference_data(db)


def ensure_reference_data(db):
    """Idempotently seed default departments, categories, and a default admin account."""
    dept_ids = {}
    for name, code, desc, email in DEFAULT_DEPARTMENTS:
        row = db.execute("SELECT id FROM departments WHERE code = ?", (code,)).fetchone()
        if row:
            dept_ids[code] = row["id"]
        else:
            cur = db.execute(
                "INSERT INTO departments (name, code, description, contact_email) VALUES (?, ?, ?, ?)",
                (name, code, desc, email),
            )
            dept_ids[code] = cur.lastrowid

    for name, dept_code, desc in DEFAULT_CATEGORIES:
        existing = db.execute("SELECT id FROM categories WHERE name = ?", (name,)).fetchone()
        if not existing:
            db.execute(
                "INSERT INTO categories (name, default_department_id, description) VALUES (?, ?, ?)",
                (name, dept_ids.get(dept_code), desc),
            )

    # Ensure at least one admin account exists so evaluators can sign in immediately
    admin_exists = db.execute("SELECT id FROM users WHERE role = 'admin' LIMIT 1").fetchone()
    if not admin_exists:
        import os

        admin_email = os.environ.get("DEFAULT_ADMIN_EMAIL", "admin@smarttrack.local")
        admin_password = os.environ.get("DEFAULT_ADMIN_PASSWORD", "Admin@12345")
        db.execute(
            """
            INSERT INTO users (full_name, email, password_hash, role, phone, department_label)
            VALUES (?, ?, ?, 'admin', ?, ?)
            """,
            (
                "System Administrator",
                admin_email,
                hash_password(admin_password),
                "+91-9000000001",
                "Central Administration",
            ),
        )

    db.commit()
