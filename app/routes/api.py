from flask import Blueprint, g, jsonify

from ..db import get_db
from ..services import get_dashboard_stats

bp = Blueprint("api", __name__, url_prefix="/api")


@bp.route("/health")
def health():
    from flask import current_app

    startup_err = current_app.config.get("_STARTUP_ERROR")
    if startup_err:
        return jsonify({"status": "error", "error": startup_err}), 500
    return jsonify(
        {
            "status": "ok",
            "service": "smart-complaint-tracking",
            "database": current_app.config.get("DB_BACKEND", "sqlite"),
        }
    )


@bp.route("/notifications/unread-count")
def unread_count():
    if g.user is None:
        return jsonify({"unread": 0})
    return jsonify({"unread": g.unread_notifications})


@bp.route("/stats")
def stats():
    if g.user is None:
        return jsonify({"error": "Authentication required"}), 401
    db = get_db()
    scope = None if g.user["role"] == "admin" else g.user["id"]
    data = get_dashboard_stats(db, user_id=scope)
    return jsonify(
        {
            "total": data["total"],
            "open": data["open"],
            "in_progress": data["in_progress"],
            "resolved": data["resolved"],
            "overdue": data["overdue"],
            "status_counts": data["status_counts"],
            "priority_counts": data["priority_counts"],
        }
    )
