from flask import Blueprint, flash, g, redirect, render_template, request, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from ..db import get_db
from ..security import login_required
from ..services import fetch_complaint_by_code, get_dashboard_stats, utc_now_str

bp = Blueprint("main", __name__)


@bp.route("/")
def index():
    db = get_db()
    stats = get_dashboard_stats(db)
    categories = db.execute("SELECT name, description FROM categories ORDER BY name ASC").fetchall()
    return render_template("index.html", stats=stats, categories=categories)


@bp.route("/dashboard")
@login_required
def dashboard():
    if g.user["role"] == "admin":
        return redirect(url_for("admin.dashboard"))

    db = get_db()
    stats = get_dashboard_stats(db, user_id=g.user["id"])
    recent_complaints = db.execute(
        """
        SELECT c.*, cat.name AS category_name, d.name AS department_name
        FROM complaints c
        JOIN categories cat ON cat.id = c.category_id
        LEFT JOIN departments d ON d.id = c.department_id
        WHERE c.user_id = ?
        ORDER BY c.updated_at DESC, c.id DESC
        LIMIT 6
        """,
        (g.user["id"],),
    ).fetchall()
    recent_notifications = db.execute(
        """
        SELECT n.*, c.complaint_code
        FROM notifications n
        LEFT JOIN complaints c ON c.id = n.complaint_id
        WHERE n.user_id = ?
        ORDER BY n.created_at DESC, n.id DESC
        LIMIT 5
        """,
        (g.user["id"],),
    ).fetchall()
    return render_template(
        "user/dashboard.html",
        stats=stats,
        recent_complaints=recent_complaints,
        recent_notifications=recent_notifications,
    )


@bp.route("/track")
def track():
    code = (request.args.get("code") or "").strip()
    complaint = None
    updates = []
    searched = bool(code)

    if code:
        db = get_db()
        complaint = fetch_complaint_by_code(db, code)
        if complaint:
            # Show non-internal updates on the public tracking page
            updates = db.execute(
                """
                SELECT cu.old_status, cu.new_status, cu.note, cu.created_at, u.role AS actor_role
                FROM complaint_updates cu
                LEFT JOIN users u ON u.id = cu.actor_id
                WHERE cu.complaint_id = ? AND cu.is_internal = 0
                ORDER BY cu.created_at ASC, cu.id ASC
                """,
                (complaint["id"],),
            ).fetchall()

    return render_template("track.html", code=code, searched=searched, complaint=complaint, updates=updates)


@bp.route("/profile", methods=("GET", "POST"))
@login_required
def profile():
    db = get_db()
    if request.method == "POST":
        action = request.form.get("action") or "update_profile"
        if action == "change_password":
            current_password = request.form.get("current_password") or ""
            new_password = request.form.get("new_password") or ""
            confirm_password = request.form.get("confirm_password") or ""

            if not check_password_hash(g.user["password_hash"], current_password):
                flash("Current password is incorrect.", "danger")
            elif len(new_password) < 8:
                flash("New password must be at least 8 characters long.", "danger")
            elif new_password != confirm_password:
                flash("New passwords do not match.", "danger")
            else:
                db.execute(
                    "UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?",
                    (generate_password_hash(new_password), utc_now_str(), g.user["id"]),
                )
                db.commit()
                flash("Password updated successfully.", "success")
        else:
            full_name = (request.form.get("full_name") or "").strip()
            phone = (request.form.get("phone") or "").strip()
            address = (request.form.get("address") or "").strip()
            department_label = (request.form.get("department_label") or "").strip()

            if len(full_name) < 2:
                flash("Full name must be at least 2 characters.", "danger")
            else:
                db.execute(
                    """
                    UPDATE users
                    SET full_name = ?, phone = ?, address = ?, department_label = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (full_name, phone, address, department_label, utc_now_str(), g.user["id"]),
                )
                db.commit()
                flash("Profile updated successfully.", "success")
        return redirect(url_for("main.profile"))

    stats = get_dashboard_stats(db, user_id=g.user["id"]) if g.user["role"] == "user" else get_dashboard_stats(db)
    return render_template("user/profile.html", stats=stats)


@bp.route("/notifications")
@login_required
def notifications():
    db = get_db()
    items = db.execute(
        """
        SELECT n.*, c.complaint_code
        FROM notifications n
        LEFT JOIN complaints c ON c.id = n.complaint_id
        WHERE n.user_id = ?
        ORDER BY n.created_at DESC, n.id DESC
        """,
        (g.user["id"],),
    ).fetchall()
    return render_template("user/notifications.html", notifications=items)


@bp.route("/notifications/<int:notification_id>/read", methods=("POST",))
@login_required
def mark_notification_read(notification_id):
    db = get_db()
    db.execute(
        "UPDATE notifications SET is_read = 1 WHERE id = ? AND user_id = ?",
        (notification_id, g.user["id"]),
    )
    db.commit()
    next_url = request.form.get("next")
    if next_url and next_url.startswith("/"):
        return redirect(next_url)
    return redirect(url_for("main.notifications"))


@bp.route("/notifications/read-all", methods=("POST",))
@login_required
def mark_all_notifications_read():
    db = get_db()
    db.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ?", (g.user["id"],))
    db.commit()
    flash("All notifications marked as read.", "success")
    return redirect(url_for("main.notifications"))
