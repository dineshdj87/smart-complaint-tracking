import re
import sqlite3
import ssl
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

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
        if backend in ("postgres", "postgresql"):
            import pg8000.dbapi

            raw_url = current_app.config.get("DATABASE_URL", "")
            parsed = urlparse(raw_url)
            query = parse_qs(parsed.query)
            sslmode = (query.get("sslmode", [""])[0] or "").lower()
            ssl_ctx = None
            if sslmode != "disable" and parsed.hostname not in ("127.0.0.1", "localhost"):
                ssl_ctx = ssl.create_default_context()
                if sslmode not in ("verify-ca", "verify-full"):
                    # Match libpq sslmode=require behavior for managed poolers (e.g. Supabase Supavisor)
                    # whose intermediate/root CA is not in Vercel's default OS trust bundle.
                    ssl_ctx.check_hostname = False
                    ssl_ctx.verify_mode = ssl.CERT_NONE

            g.db = _PostgresConnectionWrapper(
                pg8000.dbapi.connect(
                    host=parsed.hostname or "127.0.0.1",
                    port=parsed.port or 5432,
                    user=unquote(parsed.username or "postgres"),
                    password=unquote(parsed.password or ""),
                    database=(parsed.path or "/postgres").lstrip("/") or "postgres",
                    ssl_context=ssl_ctx,
                )
            )
        elif backend == "mysql":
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


class _DictRow(dict):
    """Row supporting both dict key lookup (row['col']) and positional index (row[0])."""

    def __init__(self, columns, values):
        super().__init__(zip(columns, values))
        self._values = tuple(values)

    def __getitem__(self, key):
        if isinstance(key, int):
            return self._values[key]
        return super().__getitem__(key)


class _PostgresCursorWrapper:
    def __init__(self, cursor, lastrowid=None):
        self._cursor = cursor
        self.lastrowid = lastrowid
        self._columns = [d[0] for d in cursor.description] if cursor.description else []

    def fetchone(self):
        row = self._cursor.fetchone()
        if row is None:
            return None
        return _DictRow(self._columns, row)

    def fetchall(self):
        rows = self._cursor.fetchall()
        return [_DictRow(self._columns, r) for r in rows]


_INSERT_RE = re.compile(r"^\s*INSERT\s+INTO\s+([a-zA-Z_][a-zA-Z0-9_]*)", re.IGNORECASE)
_DATE_FN_RE = re.compile(r"\bDATE\(\s*([a-zA-Z0-9_.]+)\s*\)", re.IGNORECASE)
_PRAGMA_RE = re.compile(r"^\s*PRAGMA\s+table_info\(\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\)\s*;?\s*$", re.IGNORECASE)


def _translate_sql_for_postgres(sql):
    pragma_match = _PRAGMA_RE.match(sql)
    if pragma_match:
        table = pragma_match.group(1)
        return (
            "SELECT column_name AS name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = %s ORDER BY ordinal_position",
            (table,),
            False,
        )

    translated = _DATE_FN_RE.sub(r"SUBSTRING(\1 FROM 1 FOR 10)", sql)
    translated = re.sub(r"\bLIKE\b", "ILIKE", translated, flags=re.IGNORECASE)
    translated = translated.replace("?", "%s")

    wants_lastrowid = False
    insert_match = _INSERT_RE.match(translated)
    if (
        insert_match
        and insert_match.group(1).lower() != "complaint_sequences"
        and "RETURNING" not in translated.upper()
    ):
        translated = translated.rstrip().rstrip(";") + " RETURNING id"
        wants_lastrowid = True

    return translated, None, wants_lastrowid


class _PostgresConnectionWrapper:
    """Thin adapter so SQLite-style db.execute(..., params) works seamlessly on PostgreSQL."""

    def __init__(self, raw_conn):
        self._conn = raw_conn

    def execute(self, sql, params=()):
        translated, override_params, wants_lastrowid = _translate_sql_for_postgres(sql)
        cursor = self._conn.cursor()
        cursor.execute(translated, override_params if override_params is not None else params)
        lastrowid = None
        if wants_lastrowid:
            inserted = cursor.fetchone()
            lastrowid = inserted[0] if inserted else None
        return _PostgresCursorWrapper(cursor, lastrowid=lastrowid)

    def executescript(self, script):
        cursor = self._conn.cursor()
        # Strip SQL line comments before splitting on semicolons
        lines = [line for line in script.splitlines() if not line.strip().startswith("--")]
        cleaned_script = "\n".join(lines)
        for stmt in cleaned_script.split(";"):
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
        backend = app.config.get("DB_BACKEND", "sqlite")
        if backend == "sqlite":
            schema_file = Path(__file__).resolve().parent / "schema.sql"
            db.executescript(schema_file.read_text(encoding="utf-8"))
            db.commit()
        elif backend in ("postgres", "postgresql"):
            schema_file = Path(__file__).resolve().parent / "schema_postgres.sql"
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
