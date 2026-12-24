import io
import re

import pytest

from app import create_app
from app.config import TestingConfig
from app.db import get_db


def extract_csrf(response):
    html = response.get_data(as_text=True)
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    assert match, "Expected CSRF token in form HTML"
    return match.group(1)


@pytest.fixture
def app(tmp_path):
    db_file = tmp_path / "test_complaints.db"
    upload_dir = tmp_path / "uploads"
    app = create_app(
        TestingConfig,
        {
            "DATABASE_PATH": str(db_file),
            "UPLOAD_FOLDER": str(upload_dir),
        },
    )
    yield app


@pytest.fixture
def client(app):
    return app.test_client()


def register_user(client, name="Test User", email="user@example.com", password="Password@123"):
    page = client.get("/register")
    token = extract_csrf(page)
    return client.post(
        "/register",
        data={
            "csrf_token": token,
            "full_name": name,
            "email": email,
            "phone": "+91-9876543210",
            "department_label": "Engineering",
            "password": password,
            "confirm_password": password,
        },
        follow_redirects=True,
    )


def login(client, email, password):
    page = client.get("/login")
    token = extract_csrf(page)
    return client.post(
        "/login",
        data={"csrf_token": token, "email": email, "password": password},
        follow_redirects=True,
    )


def logout(client):
    page = client.get("/profile")
    token = extract_csrf(page)
    return client.post("/logout", data={"csrf_token": token}, follow_redirects=True)


def get_first_category_id(app):
    with app.app_context():
        db = get_db()
        return db.execute("SELECT id FROM categories ORDER BY id ASC LIMIT 1").fetchone()["id"]


def submit_sample_complaint(client, app, title="Wi-Fi disconnects on 3rd floor", priority="High", attachment=None):
    cat_id = get_first_category_id(app)
    page = client.get("/complaints/new")
    token = extract_csrf(page)
    data = {
        "csrf_token": token,
        "title": title,
        "description": "The wireless network keeps dropping every ten minutes for the entire engineering wing.",
        "category_id": str(cat_id),
        "priority": priority,
        "location": "Block B, 3rd Floor",
    }
    if attachment:
        data["attachment"] = attachment
    return client.post("/complaints/new", data=data, content_type="multipart/form-data", follow_redirects=True)


def test_health_and_home(client):
    assert client.get("/api/health").get_json()["status"] == "ok"
    res = client.get("/")
    assert res.status_code == 200
    assert b"SmartTrack" in res.data


def test_csrf_blocks_unprotected_post(client):
    res = client.post("/login", data={"email": "x@y.com", "password": "secret"})
    assert res.status_code == 400


def test_register_login_profile_and_password_change(client):
    res = register_user(client)
    assert res.status_code == 200
    assert b"Account created successfully" in res.data

    # Profile update
    prof_page = client.get("/profile")
    token = extract_csrf(prof_page)
    res = client.post(
        "/profile",
        data={
            "csrf_token": token,
            "action": "update_profile",
            "full_name": "Updated User",
            "phone": "+91-9000090000",
            "department_label": "QA",
            "address": "Tower 2",
        },
        follow_redirects=True,
    )
    assert b"Profile updated successfully" in res.data
    assert b"Updated User" in res.data

    # Change password
    prof_page = client.get("/profile")
    token = extract_csrf(prof_page)
    res = client.post(
        "/profile",
        data={
            "csrf_token": token,
            "action": "change_password",
            "current_password": "Password@123",
            "new_password": "NewPassword@456",
            "confirm_password": "NewPassword@456",
        },
        follow_redirects=True,
    )
    assert b"Password updated successfully" in res.data

    # Logout and login with new password
    logout(client)
    res = login(client, "user@example.com", "NewPassword@456")
    assert b"Welcome back" in res.data


def test_complaint_submission_unique_ids_and_attachment(client, app):
    register_user(client)
    res1 = submit_sample_complaint(
        client,
        app,
        title="Network outage in lab A",
        priority="Critical",
        attachment=(io.BytesIO(b"diagnostic log data"), "diag.txt"),
    )
    assert res1.status_code == 200
    html1 = res1.get_data(as_text=True)
    m1 = re.search(r"CMP-\d{4}-\d{4}", html1)
    assert m1, "Expected unique complaint ID"
    code1 = m1.group(0)

    # Attachment download works for owner
    dl = client.get(f"/complaints/{code1}/attachment")
    assert dl.status_code == 200
    assert dl.data == b"diagnostic log data"

    res2 = submit_sample_complaint(client, app, title="Broken printer on 2nd floor", priority="Low")
    html2 = res2.get_data(as_text=True)
    m2 = re.search(r"CMP-\d{4}-\d{4}", html2)
    assert m2 and m2.group(0) != code1

    # Public track lookup works
    track = client.get(f"/track?code={code1}")
    assert track.status_code == 200
    assert b"Network outage in lab A" in track.data


def test_rbac_and_ownership_isolation(client, app):
    # User 1 creates complaint
    register_user(client, name="Alice", email="alice@example.com")
    res = submit_sample_complaint(client, app, title="Alice private complaint")
    code = re.search(r"CMP-\d{4}-\d{4}", res.get_data(as_text=True)).group(0)

    # User 1 cannot access admin pages
    assert client.get("/admin/").status_code == 403
    assert client.get("/admin/complaints").status_code == 403
    assert client.get("/admin/users").status_code == 403

    logout(client)

    # User 2 cannot view Alice's complaint or attachment
    register_user(client, name="Bob", email="bob@example.com")
    assert client.get(f"/complaints/{code}").status_code == 403
    assert client.get(f"/complaints/{code}/attachment").status_code == 403


def test_admin_workflow_internal_notes_notifications_and_csv(client, app):
    register_user(client, name="Alice", email="alice@example.com")
    res = submit_sample_complaint(client, app, title="Portal login timeout bug", priority="High")
    code = re.search(r"CMP-\d{4}-\d{4}", res.get_data(as_text=True)).group(0)
    logout(client)

    # Sign in as default seeded admin
    login(client, "admin@smarttrack.local", "Admin@12345")
    assert client.get("/admin/").status_code == 200

    with app.app_context():
        db = get_db()
        dept_id = db.execute("SELECT id FROM departments WHERE code = 'SEC'").fetchone()["id"]

    # Post an internal note (hidden from user)
    detail_page = client.get(f"/complaints/{code}")
    token = extract_csrf(detail_page)
    client.post(
        f"/admin/complaints/{code}/update",
        data={
            "csrf_token": token,
            "status": "In Progress",
            "department_id": str(dept_id),
            "assigned_to": "Ravi Security",
            "note": "SECRET_INTERNAL_DIAGNOSTIC",
            "is_internal": "1",
        },
        follow_redirects=True,
    )

    # Resolve complaint publicly
    detail_page = client.get(f"/complaints/{code}")
    token = extract_csrf(detail_page)
    client.post(
        f"/admin/complaints/{code}/update",
        data={
            "csrf_token": token,
            "status": "Resolved",
            "department_id": str(dept_id),
            "assigned_to": "Ravi Security",
            "resolution_summary": "Increased session timeout and fixed reverse proxy headers.",
            "note": "Issue has been fixed in production.",
        },
        follow_redirects=True,
    )

    # Search & filter
    search_res = client.get("/admin/complaints?q=timeout&status=Resolved")
    assert code.encode() in search_res.data

    # CSV export
    csv_res = client.get("/admin/complaints/export?status=Resolved")
    assert csv_res.status_code == 200
    assert csv_res.mimetype == "text/csv"
    assert code in csv_res.get_data(as_text=True)

    # Admin can add department
    dept_page = client.get("/admin/departments")
    token = extract_csrf(dept_page)
    add_dept = client.post(
        "/admin/departments",
        data={
            "csrf_token": token,
            "action": "add_department",
            "name": "Quality Assurance",
            "code": "QA",
            "contact_email": "qa@smarttrack.local",
            "description": "Testing and release quality.",
        },
        follow_redirects=True,
    )
    assert b"Quality Assurance" in add_dept.data

    logout(client)

    # Alice verifies internal note is hidden & public resolution/notification are visible
    login(client, "alice@example.com", "Password@123")
    alice_detail = client.get(f"/complaints/{code}")
    assert b"SECRET_INTERNAL_DIAGNOSTIC" not in alice_detail.data
    assert b"Increased session timeout" in alice_detail.data

    public_track = client.get(f"/track?code={code}")
    assert b"SECRET_INTERNAL_DIAGNOSTIC" not in public_track.data

    notifs = client.get("/notifications")
    assert b"Resolved" in notifs.data

    # Alice confirms closure
    token = extract_csrf(alice_detail)
    close_res = client.post(
        f"/complaints/{code}/confirm",
        data={"csrf_token": token, "action": "close"},
        follow_redirects=True,
    )
    assert b"now closed" in close_res.data

    # Alice can reopen if issue returns
    reopen_page = client.get(f"/complaints/{code}")
    token = extract_csrf(reopen_page)
    reopen_res = client.post(
        f"/complaints/{code}/confirm",
        data={"csrf_token": token, "action": "reopen", "reason": "Timeout occurred again."},
        follow_redirects=True,
    )
    assert b"reopened" in reopen_res.data


def test_disallowed_attachment_rejected(client, app):
    register_user(client)
    res = submit_sample_complaint(
        client,
        app,
        title="Executable upload test case",
        attachment=(io.BytesIO(b"MZ"), "malware.exe"),
    )
    assert res.status_code == 400
    assert b"not allowed" in res.data


def test_admin_database_viewer_and_delete_user(client, app):
    register_user(client, name="Temp User", email="temp@example.com")
    sub = submit_sample_complaint(
        client,
        app,
        title="Temp user complaint with file",
        attachment=(io.BytesIO(b"temp evidence"), "evidence.txt"),
    )
    code = re.search(r"CMP-\d{4}-\d{4}", sub.get_data(as_text=True)).group(0)

    # Regular user blocked from database viewer and user deletion
    assert client.get("/admin/database").status_code == 403
    logout(client)

    login(client, "admin@smarttrack.local", "Admin@12345")

    # Database viewer shows tables and hides password_hash
    db_users = client.get("/admin/database?table=users")
    assert db_users.status_code == 200
    assert b"temp@example.com" in db_users.data
    assert b"scrypt:" not in db_users.data
    assert b"pbkdf2:" not in db_users.data

    # Invalid table falls back cleanly
    assert client.get("/admin/database?table=users;DROP").status_code == 200

    with app.app_context():
        db = get_db()
        admin_id = db.execute("SELECT id FROM users WHERE role = 'admin'").fetchone()["id"]
        temp_id = db.execute("SELECT id FROM users WHERE email = 'temp@example.com'").fetchone()["id"]

    # Admin cannot delete self
    users_page = client.get("/admin/users")
    token = extract_csrf(users_page)
    self_del = client.post(f"/admin/users/{admin_id}/delete", data={"csrf_token": token}, follow_redirects=True)
    assert b"cannot delete your own" in self_del.data

    # Admin deletes regular user -> cascades complaint
    users_page = client.get("/admin/users")
    token = extract_csrf(users_page)
    del_res = client.post(f"/admin/users/{temp_id}/delete", data={"csrf_token": token}, follow_redirects=True)
    assert b"Deleted user" in del_res.data
    assert b"temp@example.com" not in del_res.data

    with app.app_context():
        db = get_db()
        assert db.execute("SELECT 1 FROM users WHERE id = ?", (temp_id,)).fetchone() is None
        assert db.execute("SELECT 1 FROM complaints WHERE complaint_code = ?", (code,)).fetchone() is None


def test_register_always_creates_standard_user(client, app):
    page = client.get("/register")
    assert b'name="role"' not in page.data
    token = extract_csrf(page)
    res = client.post(
        "/register",
        data={
            "csrf_token": token,
            "full_name": "Tamper Attempt",
            "email": "tamper@example.com",
            "role": "admin",
            "password": "Password@123",
            "confirm_password": "Password@123",
        },
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert client.get("/admin/").status_code == 403
    with app.app_context():
        db = get_db()
        row = db.execute("SELECT role FROM users WHERE email = 'tamper@example.com'").fetchone()
        assert row["role"] == "user"


def test_postgres_sql_translator():
    from app.db import _translate_sql_for_postgres

    sql, override, want_id = _translate_sql_for_postgres("INSERT INTO users (email) VALUES (?)")
    assert sql == "INSERT INTO users (email) VALUES (%s) RETURNING id"
    assert override is None
    assert want_id is True

    seq_sql, _, seq_want_id = _translate_sql_for_postgres("INSERT INTO complaint_sequences (year, last_number) VALUES (?, ?)")
    assert "RETURNING" not in seq_sql
    assert seq_want_id is False

    search_sql, _, _ = _translate_sql_for_postgres("SELECT * FROM complaints c WHERE c.title LIKE ? AND DATE(c.created_at) >= ?")
    assert "ILIKE" in search_sql
    assert "SUBSTRING(c.created_at FROM 1 FOR 10)" in search_sql
    assert "?" not in search_sql

    pragma_sql, pragma_params, _ = _translate_sql_for_postgres("PRAGMA table_info(users)")
    assert "information_schema.columns" in pragma_sql
    assert pragma_params == ("users",)
