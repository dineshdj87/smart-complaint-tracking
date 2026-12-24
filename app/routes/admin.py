import csv
import io
import math

from flask import Blueprint, Response, abort, current_app, flash, g, redirect, render_template, request, url_for

from ..db import get_db
from ..security import admin_required
from ..services import (
    STATUS_NOTIFICATION_TYPE,
    STATUSES,
    build_complaint_query,
    create_notification,
    fetch_complaint_by_code,
    get_dashboard_stats,
    remove_attachment_file,
    utc_now_str,
)

bp = Blueprint("admin", __name__, url_prefix="/admin")


@bp.route("/")
@admin_required
def dashboard():
    db = get_db()
    stats = get_dashboard_stats(db)
    recent_complaints = db.execute(
        """
        SELECT c.*, u.full_name AS reporter_name, cat.name AS category_name,
               d.name AS department_name, d.code AS department_code
        FROM complaints c
        JOIN users u ON u.id = c.user_id
        JOIN categories cat ON cat.id = c.category_id
        LEFT JOIN departments d ON d.id = c.department_id
        ORDER BY c.created_at DESC, c.id DESC
        LIMIT 8
        """
    ).fetchall()
    urgent_complaints = db.execute(
        """
        SELECT c.*, u.full_name AS reporter_name, d.name AS department_name
        FROM complaints c
        JOIN users u ON u.id = c.user_id
        LEFT JOIN departments d ON d.id = c.department_id
        WHERE c.status NOT IN ('Resolved', 'Closed', 'Rejected')
        ORDER BY
            CASE c.priority WHEN 'Critical' THEN 1 WHEN 'High' THEN 2 WHEN 'Medium' THEN 3 ELSE 4 END ASC,
            c.sla_due_at ASC
        LIMIT 5
        """
    ).fetchall()
    return render_template(
        "admin/dashboard.html",
        stats=stats,
        recent_complaints=recent_complaints,
        urgent_complaints=urgent_complaints,
    )


@bp.route("/complaints")
@admin_required
def complaints():
    db = get_db()
    filters = {
        "q": request.args.get("q", ""),
        "status": request.args.get("status", ""),
        "priority": request.args.get("priority", ""),
        "category_id": request.args.get("category_id", ""),
        "department_id": request.args.get("department_id", ""),
        "date_from": request.args.get("date_from", ""),
        "date_to": request.args.get("date_to", ""),
        "sort": request.args.get("sort", "newest"),
    }
    page = max(request.args.get("page", 1, type=int), 1)
    per_page = current_app.config.get("ITEMS_PER_PAGE", 10)

    where_sql, params, order_by = build_complaint_query(filters)
    total = db.execute(
        f"SELECT COUNT(*) AS cnt FROM complaints c JOIN users u ON u.id = c.user_id WHERE {where_sql}",
        params,
    ).fetchone()["cnt"]
    total_pages = max(math.ceil(total / per_page), 1)
    page = min(page, total_pages)
    offset = (page - 1) * per_page

    rows = db.execute(
        f"""
        SELECT c.*, u.full_name AS reporter_name, u.email AS reporter_email,
               cat.name AS category_name, d.name AS department_name
        FROM complaints c
        JOIN users u ON u.id = c.user_id
        JOIN categories cat ON cat.id = c.category_id
        LEFT JOIN departments d ON d.id = c.department_id
        WHERE {where_sql}
        ORDER BY {order_by}
        LIMIT ? OFFSET ?
        """,
        (*params, per_page, offset),
    ).fetchall()

    categories = db.execute("SELECT * FROM categories ORDER BY name ASC").fetchall()
    departments = db.execute("SELECT * FROM departments ORDER BY name ASC").fetchall()
    return render_template(
        "admin/complaints.html",
        complaints=rows,
        categories=categories,
        departments=departments,
        filters=filters,
        page=page,
        total_pages=total_pages,
        total=total,
    )


@bp.route("/complaints/export")
@admin_required
def export_csv():
    db = get_db()
    filters = {k: request.args.get(k, "") for k in ("q", "status", "priority", "category_id", "department_id", "date_from", "date_to", "sort")}
    where_sql, params, order_by = build_complaint_query(filters)

    rows = db.execute(
        f"""
        SELECT c.complaint_code, c.title, u.full_name AS reporter_name, u.email AS reporter_email,
               cat.name AS category_name, c.priority, c.status, d.name AS department_name,
               c.assigned_to, c.location, c.created_at, c.sla_due_at, c.resolved_at, c.resolution_summary
        FROM complaints c
        JOIN users u ON u.id = c.user_id
        JOIN categories cat ON cat.id = c.category_id
        LEFT JOIN departments d ON d.id = c.department_id
        WHERE {where_sql}
        ORDER BY {order_by}
        """,
        params,
    ).fetchall()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "Complaint ID",
            "Title",
            "Reporter",
            "Email",
            "Category",
            "Priority",
            "Status",
            "Department",
            "Assigned To",
            "Location",
            "Created At",
            "SLA Due",
            "Resolved At",
            "Resolution Summary",
        ]
    )
    for r in rows:
        writer.writerow([r[col] or "" for col in r.keys()])

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=complaints_export.csv"},
    )


@bp.route("/complaints/<complaint_code>/update", methods=("POST",))
@admin_required
def update_complaint(complaint_code):
    db = get_db()
    complaint = fetch_complaint_by_code(db, complaint_code)
    if complaint is None:
        abort(404)

    new_status = (request.form.get("status") or complaint["status"]).strip()
    dept_raw = (request.form.get("department_id") or "").strip()
    assigned_to = (request.form.get("assigned_to") or "").strip()
    resolution_summary = (request.form.get("resolution_summary") or "").strip()
    note = (request.form.get("note") or "").strip()
    is_internal = 1 if request.form.get("is_internal") == "1" else 0

    if new_status not in STATUSES:
        flash("Invalid status selected.", "danger")
        return redirect(url_for("complaints.detail", complaint_code=complaint["complaint_code"]))

    department_id = int(dept_raw) if dept_raw.isdigit() else None
    dept_name = "Unassigned"
    if department_id is not None:
        dept = db.execute("SELECT name FROM departments WHERE id = ?", (department_id,)).fetchone()
        if dept is None:
            flash("Selected department does not exist.", "danger")
            return redirect(url_for("complaints.detail", complaint_code=complaint["complaint_code"]))
        dept_name = dept["name"]

    old_status = complaint["status"]
    now = utc_now_str()
    resolved_at = complaint["resolved_at"]
    closed_at = complaint["closed_at"]

    if new_status == "Resolved" and not resolved_at:
        resolved_at = now
    elif new_status == "Closed":
        if not resolved_at:
            resolved_at = now
        closed_at = now
    elif new_status in ("Submitted", "Under Review", "Assigned", "In Progress"):
        resolved_at = None
        closed_at = None

    final_resolution = resolution_summary if resolution_summary or new_status in ("Resolved", "Closed") else complaint["resolution_summary"]

    db.execute(
        """
        UPDATE complaints
        SET status = ?, department_id = ?, assigned_to = ?, resolution_summary = ?,
            resolved_at = ?, closed_at = ?, updated_at = ?
        WHERE id = ?
        """,
        (new_status, department_id, assigned_to, final_resolution, resolved_at, closed_at, now, complaint["id"]),
    )

    changes = []
    if old_status != new_status:
        changes.append(f"Status changed from {old_status} to {new_status}.")
    if complaint["department_id"] != department_id:
        changes.append(f"Assigned to department: {dept_name}.")
    if (complaint["assigned_to"] or "") != assigned_to and assigned_to:
        changes.append(f"Handler: {assigned_to}.")
    if note:
        changes.append(note)
    if not changes:
        changes.append("Complaint record updated.")

    timeline_note = " ".join(changes)
    db.execute(
        """
        INSERT INTO complaint_updates (complaint_id, actor_id, old_status, new_status, note, is_internal, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (complaint["id"], g.user["id"], old_status, new_status, timeline_note, is_internal, now),
    )

    if not is_internal and (old_status != new_status or complaint["department_id"] != department_id or note):
        notif_title = (
            f"{complaint['complaint_code']} Status: {new_status}"
            if old_status != new_status
            else f"Update on {complaint['complaint_code']}"
        )
        create_notification(
            db,
            complaint["user_id"],
            complaint["id"],
            notif_title,
            timeline_note[:220],
            STATUS_NOTIFICATION_TYPE.get(new_status, "info"),
        )

    db.commit()
    flash(f"Complaint {complaint['complaint_code']} updated.", "success")
    return redirect(url_for("complaints.detail", complaint_code=complaint["complaint_code"]))


@bp.route("/complaints/<complaint_code>/delete", methods=("POST",))
@admin_required
def delete_complaint(complaint_code):
    db = get_db()
    complaint = fetch_complaint_by_code(db, complaint_code)
    if complaint is None:
        abort(404)
    stored_file = complaint["attachment_stored_name"]
    db.execute("DELETE FROM complaints WHERE id = ?", (complaint["id"],))
    db.commit()
    remove_attachment_file(stored_file)
    flash(f"Complaint {complaint['complaint_code']} was permanently deleted.", "info")
    return redirect(url_for("admin.complaints"))


@bp.route("/departments", methods=("GET", "POST"))
@admin_required
def departments():
    db = get_db()
    if request.method == "POST":
        action = request.form.get("action")
        if action == "add_department":
            name = (request.form.get("name") or "").strip()
            code = (request.form.get("code") or "").strip().upper()
            contact_email = (request.form.get("contact_email") or "").strip()
            description = (request.form.get("description") or "").strip()
            if not name or not code:
                flash("Department name and code are required.", "danger")
            else:
                exists = db.execute("SELECT id FROM departments WHERE name = ? OR code = ?", (name, code)).fetchone()
                if exists:
                    flash("A department with that name or code already exists.", "danger")
                else:
                    db.execute(
                        "INSERT INTO departments (name, code, contact_email, description) VALUES (?, ?, ?, ?)",
                        (name, code, contact_email, description),
                    )
                    db.commit()
                    flash(f"Department '{name}' created.", "success")
        elif action == "add_category":
            name = (request.form.get("name") or "").strip()
            dept_id = (request.form.get("default_department_id") or "").strip()
            description = (request.form.get("description") or "").strip()
            if not name:
                flash("Category name is required.", "danger")
            else:
                exists = db.execute("SELECT id FROM categories WHERE name = ?", (name,)).fetchone()
                if exists:
                    flash("Category already exists.", "danger")
                else:
                    db.execute(
                        "INSERT INTO categories (name, default_department_id, description) VALUES (?, ?, ?)",
                        (name, int(dept_id) if dept_id.isdigit() else None, description),
                    )
                    db.commit()
                    flash(f"Category '{name}' created.", "success")
        return redirect(url_for("admin.departments"))

    depts = db.execute(
        """
        SELECT d.*, COUNT(c.id) AS complaint_count
        FROM departments d
        LEFT JOIN complaints c ON c.department_id = d.id
        GROUP BY d.id
        ORDER BY d.name ASC
        """
    ).fetchall()
    categories = db.execute(
        """
        SELECT cat.*, d.name AS department_name, COUNT(c.id) AS complaint_count
        FROM categories cat
        LEFT JOIN departments d ON d.id = cat.default_department_id
        LEFT JOIN complaints c ON c.category_id = cat.id
        GROUP BY cat.id
        ORDER BY cat.name ASC
        """
    ).fetchall()
    return render_template("admin/departments.html", departments=depts, categories=categories)


@bp.route("/users")
@admin_required
def users():
    db = get_db()
    all_users = db.execute(
        """
        SELECT u.*, COUNT(c.id) AS complaint_count
        FROM users u
        LEFT JOIN complaints c ON c.user_id = u.id
        GROUP BY u.id
        ORDER BY u.role ASC, u.created_at DESC
        """
    ).fetchall()
    return render_template("admin/users.html", users=all_users)


@bp.route("/users/<int:user_id>/toggle-role", methods=("POST",))
@admin_required
def toggle_user_role(user_id):
    if user_id == g.user["id"]:
        flash("You cannot change your own role.", "warning")
        return redirect(url_for("admin.users"))

    db = get_db()
    user = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if user is None:
        abort(404)

    new_role = "admin" if user["role"] == "user" else "user"
    db.execute("UPDATE users SET role = ?, updated_at = ? WHERE id = ?", (new_role, utc_now_str(), user_id))
    db.commit()
    flash(f"Updated {user['full_name']}'s role to {new_role}.", "success")
    return redirect(url_for("admin.users"))


@bp.route("/users/<int:user_id>/delete", methods=("POST",))
@admin_required
def delete_user(user_id):
    if user_id == g.user["id"]:
        flash("You cannot delete your own active admin account.", "warning")
        return redirect(url_for("admin.users"))

    db = get_db()
    user = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if user is None:
        abort(404)

    if user["role"] == "admin":
        admin_count = db.execute("SELECT COUNT(*) AS cnt FROM users WHERE role = 'admin'").fetchone()["cnt"]
        if admin_count <= 1:
            flash("Cannot delete the last remaining administrator account.", "danger")
            return redirect(url_for("admin.users"))

    attachments = db.execute(
        "SELECT attachment_stored_name FROM complaints WHERE user_id = ? AND attachment_stored_name != ''",
        (user_id,),
    ).fetchall()
    stored_files = [row["attachment_stored_name"] for row in attachments]

    db.execute("DELETE FROM users WHERE id = ?", (user_id,))
    db.commit()
    for stored in stored_files:
        remove_attachment_file(stored)

    flash(f"Deleted user '{user['full_name']}' and their associated complaints.", "info")
    return redirect(url_for("admin.users"))


DATABASE_TABLES = (
    ("users", "Registered accounts (password hashes redacted)"),
    ("complaints", "Submitted complaints, status, SLA, and attachments"),
    ("complaint_updates", "Activity timeline and internal notes"),
    ("departments", "Routing departments and contact info"),
    ("categories", "Complaint categories and default department links"),
    ("notifications", "Per-user in-app notifications"),
    ("complaint_sequences", "Yearly complaint ID sequence counters"),
)

ALLOWED_DB_TABLES = {name for name, _ in DATABASE_TABLES}


@bp.route("/database")
@admin_required
def database_viewer():
    db = get_db()
    selected = (request.args.get("table") or "complaints").strip()
    if selected not in ALLOWED_DB_TABLES:
        selected = "complaints"

    table_stats = []
    for tbl_name, desc in DATABASE_TABLES:
        count = db.execute(f"SELECT COUNT(*) AS cnt FROM {tbl_name}").fetchone()["cnt"]
        table_stats.append({"name": tbl_name, "description": desc, "count": count})

    page = max(request.args.get("page", 1, type=int), 1)
    per_page = 25
    total = next((t["count"] for t in table_stats if t["name"] == selected), 0)
    total_pages = max(math.ceil(total / per_page), 1)
    page = min(page, total_pages)
    offset = (page - 1) * per_page

    rows = db.execute(f"SELECT * FROM {selected} LIMIT ? OFFSET ?", (per_page, offset)).fetchall()
    columns = []
    records = []
    if rows:
        columns = [c for c in rows[0].keys() if c != "password_hash"]
        for r in rows:
            records.append([r[c] for c in columns])
    else:
        backend = current_app.config.get("DB_BACKEND", "sqlite")
        if backend in ("sqlite", "postgres", "postgresql"):
            info_rows = db.execute(f"PRAGMA table_info({selected})").fetchall()
            columns = [r["name"] for r in info_rows if r["name"] != "password_hash"]

    db_backend = current_app.config.get("DB_BACKEND", "sqlite").upper()
    if db_backend == "SQLITE":
        db_location = current_app.config.get("DATABASE_PATH")
    elif db_backend in ("POSTGRES", "POSTGRESQL"):
        from urllib.parse import urlparse

        parsed = urlparse(current_app.config.get("DATABASE_URL", ""))
        db_location = f"{parsed.hostname or 'postgres'}:{parsed.port or 5432}{(parsed.path or '/postgres')}"
    else:
        db_location = f"{current_app.config.get('MYSQL_HOST')}:{current_app.config.get('MYSQL_PORT')}/{current_app.config.get('MYSQL_DATABASE')}"

    return render_template(
        "admin/database.html",
        table_stats=table_stats,
        selected_table=selected,
        columns=columns,
        records=records,
        page=page,
        total_pages=total_pages,
        total=total,
        db_backend=db_backend,
        db_location=db_location,
    )
