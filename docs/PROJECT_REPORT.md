# Final Project Report

**Project Title:** Smart Online Complaint Registration and Tracking Management System Using Python  
**Program:** Prime Vector — Full Stack Web Development Mini Project 01  
**Prepared For:** Dinesh  
**Date:** December 2026  

---

## 1. Abstract

Traditional manual complaint handling via paper logs, emails, or spreadsheets leads to misplaced issues, delayed responses, poor accountability, and zero visibility for reporters. **SmartTrack** is a full-stack web application developed using **Python (Flask)**, **HTML5/CSS3/JavaScript**, and **SQLite** (with seamless **MySQL** compatibility) that digitizes the entire complaint lifecycle. It enables registered users to submit categorized, prioritized complaints with unique tracking IDs and attachments, automatically routes issues to relevant departments, equips administrators with a comprehensive analytics and triage dashboard, and keeps users informed through live in-app notifications and a transparent activity timeline.

---

## 2. Problem Statement & Objectives

### Problem Statement
Organizations and institutions frequently receive grievances and service requests across IT, facilities, billing, security, and HR. Without a centralized platform, staff struggle to prioritize urgent tickets, track SLA deadlines, prevent duplicate work, and communicate status updates effectively.

### Objectives
1. Provide secure user registration, login, role-based access control, and profile management.
2. Allow users to file structured complaints with category, priority, location, and optional supporting evidence.
3. Generate unique, collision-safe complaint tracking IDs automatically (`CMP-YYYY-0001`).
4. Enable transparent status tracking via both authenticated dashboards and a public ID lookup page.
5. Support administrator department assignment, handler tracking, internal notes, resolution summaries, and CSV reporting.
6. Deliver automated in-app notifications for every complaint status change and reply.
7. Ensure clean database portability (SQLite default and MySQL 8+ schema), comprehensive automated testing, and deployment readiness.

---

## 3. Technology Stack

| Layer | Technology | Rationale |
|-------|------------|-----------|
| Backend | Python 3.14 & Flask 3.x | Modular Blueprint architecture, fast development, clean WSGI deployment |
| Frontend | HTML5, CSS3, Vanilla JS | Responsive zero-CDN design system; works offline without broken external assets |
| Database | SQLite 3 (default) / MySQL 8+ | Zero-setup portability for evaluation with drop-in production MySQL schema |
| Security | Werkzeug Security, HMAC CSRF, RBAC | Industry-standard password hashing, CSRF protection, parameterized SQL |
| Testing | pytest | Automated end-to-end tests using Flask test client and isolated temp DBs |
| Deployment | Gunicorn + `wsgi.py` / `Procfile` | Ready for Render, Railway, Heroku-compatible PaaS, or Nginx + Linux VM |

---

## 4. Requirements Specification

### Functional Requirements
- User registration, login, logout, profile updates, and password changes.
- Role-based dashboards (`user` vs. `admin`).
- Complaint creation with validation, category selection, priority/SLA assignment, and file upload.
- Sequential unique complaint ID generation.
- Public tracking lookup (`/track?code=...`).
- Department and category management for administrators.
- Complaint triage: status transitions (`Submitted`, `Under Review`, `Assigned`, `In Progress`, `Resolved`, `Closed`, `Rejected`), department assignment, handler name, internal notes, and resolution summary.
- User confirmation to close or reopen resolved complaints.
- Automated notification generation, unread counter polling API, and mark-read actions.
- Multi-field search, filtering, sorting, pagination, and filtered CSV export.

### Non-Functional Requirements
- **Security:** Hashed passwords, CSRF tokens, ownership checks, safe uploads, XSS escaping.
- **Usability:** Clean responsive UI supporting desktop, tablet, and mobile viewports.
- **Maintainability:** Separation of concerns across config, DB, security, services, routes, and templates.
- **Performance:** Indexed relational columns for user, status, priority, category, department, and notifications.
- **Portability:** Works on Windows, macOS, and Linux with minimal dependencies.

---

## 5. Module Mapping (Prime Vector 20-Task Specification)

| # | Allocated Task | Implementation |
|---|----------------|----------------|
| 1 | Requirements & application architecture | `docs/PROJECT_REPORT.md`, `docs/ARCHITECTURE.md` |
| 2 | Python development environment | `requirements.txt`, `requirements-mysql.txt`, `.env.example`, `.gitignore` |
| 3 | Workflow & database structure | `app/schema.sql`, `app/schema_mysql.sql`, Mermaid diagrams in `docs/ARCHITECTURE.md` |
| 4 | Frontend (HTML, CSS, JavaScript) | `app/templates/`, `app/static/css/styles.css`, `app/static/js/app.js` |
| 5 | Backend using Python Flask | `app/__init__.py`, modular Blueprints under `app/routes/` |
| 6 | User registration & login | `app/routes/auth.py`, `templates/auth/` |
| 7 | Role-based access (user & admin) | `app/security.py` (`@login_required`, `@admin_required`, ownership checks) |
| 8 | User profile management | `/profile` in `app/routes/main.py`, `templates/user/profile.html` |
| 9 | Online complaint submission forms | `/complaints/new` in `app/routes/complaints.py`, attachment validation |
| 10 | Category & priority selection | `categories` table + `Low`/`Medium`/`High`/`Critical` SLA levels |
| 11 | Unique complaint ID generation | `generate_complaint_code()` + `complaint_sequences` table (`CMP-YYYY-0001`) |
| 12 | Complaint status tracking | `/track`, stepper UI, `complaint_updates` audit history |
| 13 | Assignment to departments | `departments` table, default auto-routing, admin reassignment |
| 14 | Administrator dashboard | `/admin/`, KPI cards, status/priority/department charts, urgent queue |
| 15 | Update & resolution modules | `/admin/complaints/<code>/update`, resolution summary, close/reopen flow |
| 16 | Notifications for status changes | `notifications` table, `/notifications`, `/api/notifications/unread-count` |
| 17 | SQLite / MySQL integration | `app/db.py`, `app/schema.sql`, `app/schema_mysql.sql`, `DB_BACKEND` flag |
| 18 | Search & filtering | `build_complaint_query()` with keyword, status, priority, category, dept, dates, sort, pagination, CSV export |
| 19 | Testing, debugging & deployment | `tests/test_app.py`, `wsgi.py`, `Procfile`, deployment guide in `README.md` |
| 20 | Final documentation & report | `README.md`, `docs/ARCHITECTURE.md`, `docs/PROJECT_REPORT.md` |

---

## 6. Database Design

The application defines 7 normalized relational tables:
- `users` — Registered user and administrator accounts with hashed passwords and role flags.
- `departments` — Organizational units handling complaints (e.g., IT, Facilities, Finance, HR, Security, Operations).
- `categories` — Complaint types mapped optionally to a default department.
- `complaint_sequences` — Year-partitioned sequence table guaranteeing unique `CMP-YYYY-NNNN` codes.
- `complaints` — Core complaint record with status, priority, SLA target, assignment, attachment metadata, and timestamps.
- `complaint_updates` — Complete immutable audit timeline including public updates and admin-only internal notes.
- `notifications` — Per-user alert feed linked optionally to a complaint record.

See [ARCHITECTURE.md](ARCHITECTURE.md) for the full ER diagram.

---

## 7. Testing Plan & Automated Verification

The automated suite in `tests/test_app.py` verifies:
1. Health endpoint and landing page rendering.
2. CSRF rejection on missing tokens.
3. Registration, profile editing, password change, logout, and re-authentication.
4. Unique sequential complaint ID generation and attachment upload/download.
5. Role-based access denial (users blocked from `/admin/*` and other users' complaints/attachments).
6. Admin triage workflow: department assignment, internal note privacy, public resolution, search/filter, CSV export, and department creation.
7. User notification delivery, resolution confirmation (closure), and reopening.
8. Rejection of disallowed file upload extensions (e.g., `.exe`).

---

## 8. Future Enhancements

- Email / SMS / WhatsApp gateway alerts for critical SLA escalations.
- Dedicated Department Staff role scoped to a single department's queue.
- AI-assisted category & priority auto-classification from complaint descriptions.
- REST/JWT API for mobile companion applications.
- Satisfaction rating (1–5 stars) collected when a user closes a resolved complaint.

---

## 9. Conclusion

SmartTrack satisfies all 20 modules specified in the Prime Vector Mini Project 01 allocation. It delivers a clean, secure, responsive, and extensible full-stack solution suitable for real-world complaint tracking across educational institutions, offices, and service organizations.
