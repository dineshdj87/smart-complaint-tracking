# SmartTrack — Smart Online Complaint Registration and Tracking Management System

A full-stack Python web application built with **Flask**, **HTML/CSS/JavaScript**, and **SQLite** (with built-in **MySQL** support) for **Prime Vector Full Stack Web Development Mini Project 01**.

---

## Features (All 20 Allocated Modules Covered)

- **Authentication & Security:** User registration, login/logout, PBKDF2/scrypt password hashing via Werkzeug, CSRF token validation on all state-changing requests, secure session cookies, safe redirect validation, and HTTP security headers.
- **Role-Based Access Control (RBAC):** Separate **User** and **Admin** roles with strict route decorators and complaint ownership enforcement.
- **Profile Management:** Edit full name, phone, unit/department, address, and change password.
- **Complaint Registration:** Structured submission form with title, detailed description, category, priority (`Low`, `Medium`, `High`, `Critical`), location/reference, and optional validated file attachment (max 5 MB).
- **Automatic Unique Complaint IDs:** Sequential, collision-safe tracking IDs formatted as `CMP-YYYY-0001`.
- **SLA & Priority Tracking:** Automatic SLA due timestamps per priority (Critical: 6h, High: 24h, Medium: 72h, Low: 120h) with live overdue indicators.
- **Public & Authenticated Tracking:** Lookup any complaint by ID on `/track` with a visual 6-step progress bar and public activity timeline.
- **Department Routing & Admin Dashboard:** Default category-to-department mapping, reassignment to departments/handlers, internal admin-only notes, resolution summaries, KPI metrics, pure-CSS status/priority/department charts, and CSV export.
- **Resolution & Follow-Up Loop:** Threaded comments for users and admins, plus user self-service **Confirm & Close** and **Reopen** actions.
- **In-App Notifications:** Automatic notifications on registration, assignment, status changes, replies, and resolutions, with unread badge polling (`/api/notifications/unread-count`), mark-read, and mark-all-read.
- **Search, Filtering & Pagination:** Multi-criteria filtering by keyword, status, priority, category, department, date range, and sort order.
- **Database:** Zero-config **SQLite** database (`instance/complaints.db`) defined in `app/schema.sql`.

---

## Project Structure

```text
smart complaint tracking/
├── app/
│   ├── __init__.py          # Flask app factory, hooks, CSRF, error handlers
│   ├── config.py            # SQLite/MySQL & security configuration
│   ├── db.py                # Connection management, schema init, baseline seeding
│   ├── schema.sql           # SQLite schema & indexes
│   ├── security.py          # CSRF helpers, RBAC decorators, safe URL/file checks
│   ├── services.py          # Complaint ID generator, SLA logic, search builder, stats
│   ├── routes/
│   │   ├── main.py          # Home, user dashboard, public tracker, profile, alerts
│   │   ├── auth.py          # Register, login, logout
│   │   ├── complaints.py    # Submission, list/filter, detail, comments, attachments
│   │   ├── admin.py         # Admin dashboard, triage, CSV export, departments, users
│   │   └── api.py           # JSON health, unread notification count, stats API
│   ├── static/
│   │   ├── css/styles.css   # Responsive modern design system (zero CDN needed)
│   │   └── js/app.js        # Mobile nav, confirmations, char counter, alert polling
│   └── templates/           # Jinja2 templates for all pages & error views
├── docs/
│   ├── ARCHITECTURE.md      # System architecture, workflow & ER diagrams
│   └── PROJECT_REPORT.md    # Complete final mini-project report
├── tests/
│   └── test_app.py          # Automated pytest suite
├── .env.example             # Environment variable template
├── requirements.txt         # Core dependencies (Flask, pytest)
├── run.py                   # Local development server entry point
└── seed.py                  # Sample demo data generator
```

---

## Quick Start (Windows PowerShell)

```powershell
# 1. Create and activate a virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Seed realistic demo users & complaints (optional but recommended)
python seed.py

# 4. Run the development server
python run.py
```

Open **http://127.0.0.1:5000** in your browser.

### Demo Accounts (after running `python seed.py`)

| Role  | Email | Password |
|-------|-------|----------|
| Admin | `admin@smarttrack.local` | `Admin@12345` |
| User  | `priya@smarttrack.local` | `User@12345` |
| User  | `rahul@smarttrack.local` | `User@12345` |
| User  | `ananya@smarttrack.local` | `User@12345` |

---

## Running Automated Tests

```powershell
pytest -v
```

---

## Documentation

- Architecture & ER Diagrams: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- Final Project Report: [docs/PROJECT_REPORT.md](docs/PROJECT_REPORT.md)
