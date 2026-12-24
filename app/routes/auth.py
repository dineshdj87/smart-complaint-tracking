import re

from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from ..db import get_db
from ..security import is_safe_url, login_required
from ..services import create_notification, utc_now_str

bp = Blueprint("auth", __name__)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@bp.route("/register", methods=("GET", "POST"))
def register():
    if g.user is not None:
        return redirect(url_for("main.dashboard"))

    if request.method == "POST":
        full_name = (request.form.get("full_name") or "").strip()
        email = (request.form.get("email") or "").strip().lower()
        role = (request.form.get("role") or "user").strip().lower()
        phone = (request.form.get("phone") or "").strip()
        department_label = (request.form.get("department_label") or "").strip()
        password = request.form.get("password") or ""
        confirm_password = request.form.get("confirm_password") or ""

        errors = []
        if len(full_name) < 2:
            errors.append("Full name must be at least 2 characters.")
        if not EMAIL_RE.match(email):
            errors.append("Please enter a valid email address.")
        if role not in ("user", "admin"):
            errors.append("Invalid account role selected.")
        if len(password) < 8:
            errors.append("Password must be at least 8 characters long.")
        if password != confirm_password:
            errors.append("Passwords do not match.")

        db = get_db()
        if not errors:
            existing = db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
            if existing:
                errors.append("An account with this email already exists.")

        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template(
                "auth/register.html",
                form_data={
                    "full_name": full_name,
                    "email": email,
                    "role": role,
                    "phone": phone,
                    "department_label": department_label,
                },
            ), 400

        cur = db.execute(
            """
            INSERT INTO users (full_name, email, password_hash, role, phone, department_label, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                full_name,
                email,
                generate_password_hash(password),
                role,
                phone,
                department_label,
                utc_now_str(),
                utc_now_str(),
            ),
        )
        new_user_id = cur.lastrowid
        create_notification(
            db,
            new_user_id,
            None,
            "Welcome to SmartTrack",
            (
                "Your administrator account is ready. Manage complaints, departments, users, and the database from your console."
                if role == "admin"
                else "Your account is ready. Submit a complaint anytime and track its resolution in real time."
            ),
            "success",
        )
        db.commit()

        session.clear()
        session["user_id"] = new_user_id
        flash(f"Account created successfully as {role.capitalize()}! Welcome aboard.", "success")
        return redirect(url_for("admin.dashboard") if role == "admin" else url_for("main.dashboard"))

    return render_template("auth/register.html", form_data={"role": "user"})


@bp.route("/login", methods=("GET", "POST"))
def login():
    if g.user is not None:
        return redirect(url_for("admin.dashboard") if g.user["role"] == "admin" else url_for("main.dashboard"))

    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        next_url = request.form.get("next") or request.args.get("next") or ""

        db = get_db()
        user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()

        if user is None or not user["is_active"] or not check_password_hash(user["password_hash"], password):
            flash("Invalid email or password.", "danger")
            return render_template("auth/login.html", email=email, next_url=next_url), 401

        session.clear()
        session["user_id"] = user["id"]
        flash(f"Welcome back, {user['full_name']}!", "success")

        if next_url and is_safe_url(next_url):
            return redirect(next_url)
        if user["role"] == "admin":
            return redirect(url_for("admin.dashboard"))
        return redirect(url_for("main.dashboard"))

    return render_template("auth/login.html", email="", next_url=request.args.get("next") or "")


@bp.route("/logout", methods=("POST",))
@login_required
def logout():
    session.clear()
    flash("You have been logged out securely.", "info")
    return redirect(url_for("main.index"))
