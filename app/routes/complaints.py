import math
from pathlib import Path

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)

from ..db import get_db
from ..security import login_required
from ..services import (
    PRIORITIES,
    build_complaint_query,
    compute_sla_due,
    create_notification,
    fetch_complaint_by_code,
    generate_complaint_code,
    notify_admins,
    save_attachment,
    utc_now_str,
)

bp = Blueprint("complaints", __name__, url_prefix="/complaints")


@bp.route("/")
@login_required
def list_complaints():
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

    user_scope = None if g.user["role"] == "admin" else g.user["id"]
    where_sql, params, order_by = build_complaint_query(filters, user_id=user_scope)

    total = db.execute(
        f"""
        SELECT COUNT(*) AS cnt
        FROM complaints c
        JOIN users u ON u.id = c.user_id
        WHERE {where_sql}
        """,
        params,
    ).fetchone()["cnt"]

    total_pages = max(math.ceil(total / per_page), 1)
    page = min(page, total_pages)
    offset = (page - 1) * per_page

    rows = db.execute(
        f"""
        SELECT
            c.*,
            u.full_name AS reporter_name,
            cat.name AS category_name,
            d.name AS department_name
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
    departments = db.execute("SELECT * FROM departments WHERE is_active = 1 ORDER BY name ASC").fetchall()

    return render_template(
        "complaints/list.html",
        complaints=rows,
        categories=categories,
        departments=departments,
        filters=filters,
        page=page,
        total_pages=total_pages,
        total=total,
    )


@bp.route("/new", methods=("GET", "POST"))
@login_required
def new_complaint():
    db = get_db()
    categories = db.execute("SELECT * FROM categories ORDER BY name ASC").fetchall()

    if request.method == "POST":
        title = (request.form.get("title") or "").strip()
        description = (request.form.get("description") or "").strip()
        category_id = (request.form.get("category_id") or "").strip()
        priority = (request.form.get("priority") or "Medium").strip()
        location = (request.form.get("location") or "").strip()
        attachment = request.files.get("attachment")

        errors = []
        if len(title) < 5:
            errors.append("Complaint title must be at least 5 characters.")
        if len(description) < 15:
            errors.append("Please provide a detailed description (at least 15 characters).")
        if priority not in PRIORITIES:
            errors.append("Invalid priority selected.")
        cat_row = None
        if not category_id.isdigit():
            errors.append("Please select a valid category.")
        else:
            cat_row = db.execute("SELECT * FROM categories WHERE id = ?", (int(category_id),)).fetchone()
            if not cat_row:
                errors.append("Selected category does not exist.")

        orig_name, stored_name = "", ""
        if not errors and attachment and attachment.filename:
            try:
                orig_name, stored_name = save_attachment(attachment)
            except ValueError as exc:
                errors.append(str(exc))

        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template(
                "complaints/new.html",
                categories=categories,
                form_data={
                    "title": title,
                    "description": description,
                    "category_id": category_id,
                    "priority": priority,
                    "location": location,
                },
            ), 400

        code = generate_complaint_code(db)
        now = utc_now_str()
        sla_due = compute_sla_due(priority)
        default_dept_id = cat_row["default_department_id"] if cat_row else None

        cur = db.execute(
            """
            INSERT INTO complaints (
                complaint_code, user_id, title, description, category_id,
                priority, status, location, department_id, sla_due_at,
                attachment_original_name, attachment_stored_name, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, 'Submitted', ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                code,
                g.user["id"],
                title,
                description,
                int(category_id),
                priority,
                location,
                default_dept_id,
                sla_due,
                orig_name,
                stored_name,
                now,
                now,
            ),
        )
        complaint_id = cur.lastrowid

        db.execute(
            """
            INSERT INTO complaint_updates (complaint_id, actor_id, old_status, new_status, note, is_internal, created_at)
            VALUES (?, ?, '', 'Submitted', ?, 0, ?)
            """,
            (complaint_id, g.user["id"], f"Complaint registered with {priority} priority.", now),
        )

        create_notification(
            db,
            g.user["id"],
            complaint_id,
            f"Complaint {code} Submitted",
            f"Your complaint '{title}' has been registered and assigned tracking ID {code}.",
            "info",
        )
        notify_admins(
            db,
            complaint_id,
            f"New {priority} Complaint: {code}",
            f"{g.user['full_name']} submitted '{title}' ({cat_row['name']}).",
            "warning" if priority in ("High", "Critical") else "info",
            exclude_user_id=g.user["id"],
        )
        db.commit()

        flash(f"Complaint submitted successfully! Your tracking ID is {code}.", "success")
        return redirect(url_for("complaints.detail", complaint_code=code))

    return render_template("complaints/new.html", categories=categories, form_data={"priority": "Medium"})


@bp.route("/<complaint_code>")
@login_required
def detail(complaint_code):
    db = get_db()
    complaint = fetch_complaint_by_code(db, complaint_code)
    if complaint is None:
        abort(404)

    is_admin = g.user["role"] == "admin"
    if not is_admin and complaint["user_id"] != g.user["id"]:
        abort(403)

    if is_admin:
        updates = db.execute(
            """
            SELECT cu.*, u.full_name AS actor_name, u.role AS actor_role
            FROM complaint_updates cu
            LEFT JOIN users u ON u.id = cu.actor_id
            WHERE cu.complaint_id = ?
            ORDER BY cu.created_at ASC, cu.id ASC
            """,
            (complaint["id"],),
        ).fetchall()
    else:
        updates = db.execute(
            """
            SELECT cu.*, u.full_name AS actor_name, u.role AS actor_role
            FROM complaint_updates cu
            LEFT JOIN users u ON u.id = cu.actor_id
            WHERE cu.complaint_id = ? AND cu.is_internal = 0
            ORDER BY cu.created_at ASC, cu.id ASC
            """,
            (complaint["id"],),
        ).fetchall()

    departments = db.execute("SELECT * FROM departments WHERE is_active = 1 ORDER BY name ASC").fetchall()
    return render_template(
        "complaints/detail.html",
        complaint=complaint,
        updates=updates,
        departments=departments,
        is_admin=is_admin,
    )


@bp.route("/<complaint_code>/comment", methods=("POST",))
@login_required
def add_comment(complaint_code):
    db = get_db()
    complaint = fetch_complaint_by_code(db, complaint_code)
    if complaint is None:
        abort(404)

    is_admin = g.user["role"] == "admin"
    if not is_admin and complaint["user_id"] != g.user["id"]:
        abort(403)

    note = (request.form.get("note") or "").strip()
    if len(note) < 3:
        flash("Comment must be at least 3 characters.", "danger")
        return redirect(url_for("complaints.detail", complaint_code=complaint["complaint_code"]))

    now = utc_now_str()
    db.execute(
        """
        INSERT INTO complaint_updates (complaint_id, actor_id, old_status, new_status, note, is_internal, created_at)
        VALUES (?, ?, ?, ?, ?, 0, ?)
        """,
        (complaint["id"], g.user["id"], complaint["status"], complaint["status"], note, now),
    )
    db.execute("UPDATE complaints SET updated_at = ? WHERE id = ?", (now, complaint["id"]))

    if is_admin:
        create_notification(
            db,
            complaint["user_id"],
            complaint["id"],
            f"New Reply on {complaint['complaint_code']}",
            f"Administrator replied: {note[:140]}",
            "info",
        )
    else:
        notify_admins(
            db,
            complaint["id"],
            f"User Reply on {complaint['complaint_code']}",
            f"{g.user['full_name']}: {note[:140]}",
            "info",
        )
    db.commit()
    flash("Comment posted.", "success")
    return redirect(url_for("complaints.detail", complaint_code=complaint["complaint_code"]))


@bp.route("/<complaint_code>/confirm", methods=("POST",))
@login_required
def user_status_action(complaint_code):
    """Allow complaint owner to confirm closure or request reopening of a resolved complaint."""
    db = get_db()
    complaint = fetch_complaint_by_code(db, complaint_code)
    if complaint is None:
        abort(404)
    if complaint["user_id"] != g.user["id"]:
        abort(403)

    action = request.form.get("action")
    reason = (request.form.get("reason") or "").strip()
    now = utc_now_str()

    if action == "close" and complaint["status"] == "Resolved":
        db.execute(
            "UPDATE complaints SET status = 'Closed', closed_at = ?, updated_at = ? WHERE id = ?",
            (now, now, complaint["id"]),
        )
        db.execute(
            """
            INSERT INTO complaint_updates (complaint_id, actor_id, old_status, new_status, note, is_internal, created_at)
            VALUES (?, ?, 'Resolved', 'Closed', ?, 0, ?)
            """,
            (complaint["id"], g.user["id"], reason or "Resolution confirmed by reporter. Complaint closed.", now),
        )
        notify_admins(
            db,
            complaint["id"],
            f"{complaint['complaint_code']} Closed",
            f"{g.user['full_name']} confirmed the resolution and closed this complaint.",
            "success",
        )
        db.commit()
        flash("Thank you for confirming! This complaint is now closed.", "success")
    elif action == "reopen" and complaint["status"] in ("Resolved", "Closed"):
        db.execute(
            "UPDATE complaints SET status = 'In Progress', resolved_at = NULL, closed_at = NULL, updated_at = ? WHERE id = ?",
            (now, complaint["id"]),
        )
        db.execute(
            """
            INSERT INTO complaint_updates (complaint_id, actor_id, old_status, new_status, note, is_internal, created_at)
            VALUES (?, ?, ?, 'In Progress', ?, 0, ?)
            """,
            (
                complaint["id"],
                g.user["id"],
                complaint["status"],
                reason or "Complaint reopened by reporter for further review.",
                now,
            ),
        )
        notify_admins(
            db,
            complaint["id"],
            f"{complaint['complaint_code']} Reopened",
            f"{g.user['full_name']} reopened this complaint: {reason[:120] or 'Further follow-up requested.'}",
            "warning",
        )
        db.commit()
        flash("Complaint reopened and sent back to the team.", "warning")
    else:
        flash("That action is not available for the current complaint status.", "danger")

    return redirect(url_for("complaints.detail", complaint_code=complaint["complaint_code"]))


@bp.route("/<complaint_code>/attachment")
@login_required
def download_attachment(complaint_code):
    db = get_db()
    complaint = fetch_complaint_by_code(db, complaint_code)
    if complaint is None:
        abort(404)
    if g.user["role"] != "admin" and complaint["user_id"] != g.user["id"]:
        abort(403)
    if not complaint["attachment_stored_name"]:
        abort(404)

    upload_dir = Path(current_app.config["UPLOAD_FOLDER"])
    return send_from_directory(
        upload_dir,
        complaint["attachment_stored_name"],
        as_attachment=True,
        download_name=complaint["attachment_original_name"] or complaint["attachment_stored_name"],
    )
