from flask import Flask, g, render_template, session

from .config import Config
from .db import close_db, get_db, init_db
from .security import generate_csrf_token, validate_csrf
from .services import PRIORITIES, STATUSES, STATUS_STEPS, is_overdue


def create_app(config_class=Config, config_overrides=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_class)
    if config_overrides:
        app.config.update(config_overrides)

    app.teardown_appcontext(close_db)

    @app.before_request
    def load_logged_in_user():
        user_id = session.get("user_id")
        if user_id is None:
            g.user = None
            g.unread_notifications = 0
        else:
            db = get_db()
            user = db.execute("SELECT * FROM users WHERE id = ? AND is_active = 1", (user_id,)).fetchone()
            if user is None:
                session.clear()
                g.user = None
                g.unread_notifications = 0
            else:
                g.user = user
                g.unread_notifications = db.execute(
                    "SELECT COUNT(*) AS cnt FROM notifications WHERE user_id = ? AND is_read = 0",
                    (user["id"],),
                ).fetchone()["cnt"]
        validate_csrf()

    @app.context_processor
    def inject_globals():
        return {
            "csrf_token": generate_csrf_token,
            "current_user": g.get("user"),
            "unread_notifications": g.get("unread_notifications", 0),
            "all_statuses": STATUSES,
            "all_priorities": PRIORITIES,
            "status_steps": STATUS_STEPS,
            "is_overdue": is_overdue,
        }

    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    @app.errorhandler(403)
    def forbidden(e):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(e):
        return render_template("errors/404.html"), 404

    @app.errorhandler(413)
    def request_entity_too_large(e):
        return render_template("errors/500.html", message="Uploaded file exceeds the maximum allowed size (5 MB)."), 413

    @app.errorhandler(500)
    def server_error(e):
        return render_template("errors/500.html"), 500

    # Register Blueprints
    from .routes.admin import bp as admin_bp
    from .routes.api import bp as api_bp
    from .routes.auth import bp as auth_bp
    from .routes.complaints import bp as complaints_bp
    from .routes.main import bp as main_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(complaints_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(api_bp)

    app.config["_STARTUP_ERROR"] = None
    try:
        init_db(app)
    except Exception as exc:  # pragma: no cover - surfaces cold-start issues in serverless logs
        import traceback

        app.config["_STARTUP_ERROR"] = f"{type(exc).__name__}: {exc}"
        traceback.print_exc()
    return app
