import os
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

from flask import current_app
from werkzeug.utils import secure_filename

PRIORITIES = ("Low", "Medium", "High", "Critical")

PRIORITY_SLA_HOURS = {
    "Critical": 6,
    "High": 24,
    "Medium": 72,
    "Low": 120,
}

STATUSES = (
    "Submitted",
    "Under Review",
    "Assigned",
    "In Progress",
    "Resolved",
    "Closed",
    "Rejected",
)

OPEN_STATUSES = ("Submitted", "Under Review", "Assigned", "In Progress")

STATUS_STEPS = ("Submitted", "Under Review", "Assigned", "In Progress", "Resolved", "Closed")

STATUS_NOTIFICATION_TYPE = {
    "Submitted": "info",
    "Under Review": "info",
    "Assigned": "info",
    "In Progress": "warning",
    "Resolved": "success",
    "Closed": "success",
    "Rejected": "danger",
}


def utc_now_str():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def compute_sla_due(priority):
    hours = PRIORITY_SLA_HOURS.get(priority, 72)
    return (datetime.now(timezone.utc) + timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")


def is_overdue(complaint):
    if not complaint:
        return False
    if complaint["status"] in ("Resolved", "Closed", "Rejected"):
        return False
    due_raw = complaint["sla_due_at"]
    if not due_raw:
        return False
    try:
        due = datetime.strptime(due_raw, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        return datetime.now(timezone.utc) > due
    except ValueError:
        return False


def generate_complaint_code(db):
    """Generate a unique, sequential, human-readable complaint ID: CMP-YYYY-0001."""
    year = datetime.now(timezone.utc).year
    row = db.execute("SELECT last_number FROM complaint_sequences WHERE year = ?", (year,)).fetchone()
    if row is None:
        # Handle DBs where complaints may already exist before sequence initialization
        next_num = 1
        db.execute("INSERT INTO complaint_sequences (year, last_number) VALUES (?, ?)", (year, next_num))
    else:
        next_num = row["last_number"] + 1
        db.execute("UPDATE complaint_sequences SET last_number = ? WHERE year = ?", (next_num, year))

    code = f"CMP-{year}-{next_num:04d}"
    while db.execute("SELECT 1 FROM complaints WHERE complaint_code = ?", (code,)).fetchone():
        next_num += 1
        db.execute("UPDATE complaint_sequences SET last_number = ? WHERE year = ?", (next_num, year))
        code = f"CMP-{year}-{next_num:04d}"
    return code


def save_attachment(file_storage):
    """Validate and save an uploaded attachment under a randomized server filename."""
    if not file_storage or not file_storage.filename:
        return "", ""

    original_name = secure_filename(file_storage.filename)
    if not original_name or "." not in original_name:
        return "", ""

    ext = original_name.rsplit(".", 1)[1].lower()
    if ext not in current_app.config.get("ALLOWED_EXTENSIONS", set()):
        raise ValueError(f"File type '.{ext}' is not allowed.")

    upload_dir = Path(current_app.config["UPLOAD_FOLDER"])
    upload_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{secrets.token_hex(16)}.{ext}"
    file_storage.save(upload_dir / stored_name)
    return original_name, stored_name


def remove_attachment_file(stored_name):
    if not stored_name:
        return
    path = Path(current_app.config["UPLOAD_FOLDER"]) / os.path.basename(stored_name)
    if path.exists() and path.is_file():
        path.unlink(missing_ok=True)


def create_notification(db, user_id, complaint_id, title, message, notif_type="info"):
    if notif_type not in ("info", "success", "warning", "danger"):
        notif_type = "info"
    db.execute(
        """
        INSERT INTO notifications (user_id, complaint_id, title, message, type, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (user_id, complaint_id, title, message, notif_type, utc_now_str()),
    )


def notify_admins(db, complaint_id, title, message, notif_type="info", exclude_user_id=None):
    admins = db.execute("SELECT id FROM users WHERE role = 'admin' AND is_active = 1").fetchall()
    for admin in admins:
        if exclude_user_id and admin["id"] == exclude_user_id:
            continue
        create_notification(db, admin["id"], complaint_id, title, message, notif_type)


def fetch_complaint_by_code(db, complaint_code):
    return db.execute(
        """
        SELECT
            c.*,
            u.full_name AS reporter_name,
            u.email AS reporter_email,
            u.phone AS reporter_phone,
            cat.name AS category_name,
            d.name AS department_name,
            d.code AS department_code,
            d.contact_email AS department_email
        FROM complaints c
        JOIN users u ON u.id = c.user_id
        JOIN categories cat ON cat.id = c.category_id
        LEFT JOIN departments d ON d.id = c.department_id
        WHERE UPPER(c.complaint_code) = UPPER(?)
        """,
        (complaint_code.strip(),),
    ).fetchone()


def build_complaint_query(filters, user_id=None):
    """Build parameterized SQL WHERE clause and ORDER BY for search & filtering."""
    clauses = ["1 = 1"]
    params = []

    if user_id is not None:
        clauses.append("c.user_id = ?")
        params.append(user_id)

    search = (filters.get("q") or "").strip()
    if search:
        like = f"%{search}%"
        clauses.append(
            "(c.complaint_code LIKE ? OR c.title LIKE ? OR c.description LIKE ? OR u.full_name LIKE ? OR c.location LIKE ?)"
        )
        params.extend([like, like, like, like, like])

    status = (filters.get("status") or "").strip()
    if status == "open":
        placeholders = ",".join("?" for _ in OPEN_STATUSES)
        clauses.append(f"c.status IN ({placeholders})")
        params.extend(OPEN_STATUSES)
    elif status in STATUSES:
        clauses.append("c.status = ?")
        params.append(status)

    priority = (filters.get("priority") or "").strip()
    if priority in PRIORITIES:
        clauses.append("c.priority = ?")
        params.append(priority)

    category_id = (filters.get("category_id") or "").strip()
    if category_id.isdigit():
        clauses.append("c.category_id = ?")
        params.append(int(category_id))

    department_id = (filters.get("department_id") or "").strip()
    if department_id == "unassigned":
        clauses.append("c.department_id IS NULL")
    elif department_id.isdigit():
        clauses.append("c.department_id = ?")
        params.append(int(department_id))

    date_from = (filters.get("date_from") or "").strip()
    if date_from:
        clauses.append("DATE(c.created_at) >= ?")
        params.append(date_from)

    date_to = (filters.get("date_to") or "").strip()
    if date_to:
        clauses.append("DATE(c.created_at) <= ?")
        params.append(date_to)

    sort_map = {
        "newest": "c.created_at DESC, c.id DESC",
        "oldest": "c.created_at ASC, c.id ASC",
        "updated": "c.updated_at DESC, c.id DESC",
        "priority": """
            CASE c.priority
                WHEN 'Critical' THEN 1
                WHEN 'High' THEN 2
                WHEN 'Medium' THEN 3
                WHEN 'Low' THEN 4
                ELSE 5
            END ASC, c.created_at DESC
        """,
        "sla": "CASE WHEN c.status IN ('Resolved','Closed','Rejected') THEN 1 ELSE 0 END ASC, c.sla_due_at ASC",
    }
    sort_key = (filters.get("sort") or "newest").strip()
    order_by = sort_map.get(sort_key, sort_map["newest"])

    return " AND ".join(clauses), params, order_by


def get_dashboard_stats(db, user_id=None):
    where = "WHERE user_id = ?" if user_id is not None else ""
    params = (user_id,) if user_id is not None else ()

    summary = db.execute(
        f"""
        SELECT
            COUNT(*) AS total,
            SUM(CASE WHEN status IN ('Submitted', 'Under Review', 'Assigned', 'In Progress') THEN 1 ELSE 0 END) AS open_count,
            SUM(CASE WHEN status = 'In Progress' THEN 1 ELSE 0 END) AS in_progress,
            SUM(CASE WHEN status IN ('Resolved', 'Closed') THEN 1 ELSE 0 END) AS resolved,
            SUM(CASE WHEN status = 'Rejected' THEN 1 ELSE 0 END) AS rejected,
            SUM(CASE WHEN priority = 'Critical' AND status NOT IN ('Resolved', 'Closed', 'Rejected') THEN 1 ELSE 0 END) AS critical_open,
            SUM(CASE WHEN department_id IS NULL AND status NOT IN ('Resolved', 'Closed', 'Rejected') THEN 1 ELSE 0 END) AS unassigned_open
        FROM complaints
        {where}
        """,
        params,
    ).fetchone()

    now_str = utc_now_str()
    overdue_sql = (
        "SELECT COUNT(*) AS cnt FROM complaints WHERE status NOT IN ('Resolved','Closed','Rejected') AND sla_due_at IS NOT NULL AND sla_due_at < ?"
    )
    overdue_params = [now_str]
    if user_id is not None:
        overdue_sql += " AND user_id = ?"
        overdue_params.append(user_id)
    overdue_count = db.execute(overdue_sql, overdue_params).fetchone()["cnt"]

    by_status_rows = db.execute(
        f"SELECT status, COUNT(*) AS cnt FROM complaints {where} GROUP BY status",
        params,
    ).fetchall()
    status_counts = {s: 0 for s in STATUSES}
    for row in by_status_rows:
        status_counts[row["status"]] = row["cnt"]

    by_priority_rows = db.execute(
        f"SELECT priority, COUNT(*) AS cnt FROM complaints {where} GROUP BY priority",
        params,
    ).fetchall()
    priority_counts = {p: 0 for p in PRIORITIES}
    for row in by_priority_rows:
        priority_counts[row["priority"]] = row["cnt"]

    cat_where = "WHERE c.user_id = ?" if user_id is not None else ""
    category_rows = db.execute(
        f"""
        SELECT cat.name, COUNT(c.id) AS cnt
        FROM categories cat
        LEFT JOIN complaints c ON c.category_id = cat.id {"AND c.user_id = ?" if user_id is not None else ""}
        GROUP BY cat.id, cat.name
        ORDER BY cnt DESC, cat.name ASC
        """,
        params,
    ).fetchall()

    dept_rows = db.execute(
        """
        SELECT
            d.name,
            d.code,
            COUNT(c.id) AS total,
            SUM(CASE WHEN c.status NOT IN ('Resolved','Closed','Rejected') THEN 1 ELSE 0 END) AS open_cnt
        FROM departments d
        LEFT JOIN complaints c ON c.department_id = d.id
        GROUP BY d.id, d.name, d.code
        ORDER BY total DESC, d.name ASC
        """
    ).fetchall()

    avg_hours = None
    resolved_rows = db.execute(
        f"SELECT created_at, resolved_at FROM complaints WHERE resolved_at IS NOT NULL {'AND user_id = ?' if user_id is not None else ''}",
        params,
    ).fetchall()
    if resolved_rows:
        diffs = []
        for r in resolved_rows:
            try:
                c_dt = datetime.strptime(r["created_at"], "%Y-%m-%d %H:%M:%S")
                r_dt = datetime.strptime(r["resolved_at"], "%Y-%m-%d %H:%M:%S")
                diffs.append(max((r_dt - c_dt).total_seconds() / 3600.0, 0.0))
            except ValueError:
                pass
        if diffs:
            avg_hours = round(sum(diffs) / len(diffs), 1)

    return {
        "total": summary["total"] or 0,
        "open": summary["open_count"] or 0,
        "in_progress": summary["in_progress"] or 0,
        "resolved": summary["resolved"] or 0,
        "rejected": summary["rejected"] or 0,
        "critical_open": summary["critical_open"] or 0,
        "unassigned_open": summary["unassigned_open"] or 0,
        "overdue": overdue_count or 0,
        "avg_resolution_hours": avg_hours,
        "status_counts": status_counts,
        "priority_counts": priority_counts,
        "category_rows": category_rows,
        "department_rows": dept_rows,
    }
