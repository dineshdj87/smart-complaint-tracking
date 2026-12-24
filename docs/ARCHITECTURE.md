# System Architecture & Database Design

## 1. High-Level Architecture

```mermaid
flowchart LR
    Client["Browser (HTML5 / CSS3 / Vanilla JS)"] -->|HTTP / Form / JSON Fetch| Flask["Flask Application Factory (app/__init__.py)"]
    Flask --> Sec["Security Layer (Session, CSRF, RBAC)"]
    Sec --> BP["Route Blueprints (main, auth, complaints, admin, api)"]
    BP --> Svc["Service Layer (ID Gen, SLA, Query Builder, Stats, Notifications)"]
    Svc --> DB[("SQLite (default) or MySQL 8+")]
    Svc --> FS[("Attachment Storage (instance/uploads)")]
```

## 2. Complaint Lifecycle Workflow

```mermaid
stateDiagram-v2
    [*] --> Submitted: User submits complaint
    Submitted --> Under_Review: Admin reviews
    Under_Review --> Assigned: Routed to department / handler
    Assigned --> In_Progress: Work started
    In_Progress --> Resolved: Admin logs resolution summary
    Resolved --> Closed: User confirms or Admin closes
    Resolved --> In_Progress: User reopens
    Closed --> In_Progress: User reopens
    Submitted --> Rejected: Invalid / duplicate
    Under_Review --> Rejected: Out of scope
```

## 3. Entity-Relationship (ER) Schema

```mermaid
erDiagram
    USERS ||--o{ COMPLAINTS : submits
    USERS ||--o{ COMPLAINT_UPDATES : writes
    USERS ||--o{ NOTIFICATIONS : receives
    DEPARTMENTS ||--o{ CATEGORIES : default_for
    DEPARTMENTS ||--o{ COMPLAINTS : assigned_to
    CATEGORIES ||--o{ COMPLAINTS : classifies
    COMPLAINTS ||--o{ COMPLAINT_UPDATES : tracks
    COMPLAINTS ||--o{ NOTIFICATIONS : triggers

    USERS {
        int id PK
        string full_name
        string email UK
        string password_hash
        string role
        string phone
        string address
        string department_label
        int is_active
        datetime created_at
    }
    DEPARTMENTS {
        int id PK
        string name UK
        string code UK
        string contact_email
        string description
        int is_active
    }
    CATEGORIES {
        int id PK
        string name UK
        int default_department_id FK
        string description
    }
    COMPLAINT_SEQUENCES {
        int year PK
        int last_number
    }
    COMPLAINTS {
        int id PK
        string complaint_code UK
        int user_id FK
        int category_id FK
        int department_id FK
        string title
        text description
        string priority
        string status
        string assigned_to
        text resolution_summary
        datetime sla_due_at
        datetime resolved_at
        datetime closed_at
        string attachment_original_name
        string attachment_stored_name
    }
    COMPLAINT_UPDATES {
        int id PK
        int complaint_id FK
        int actor_id FK
        string old_status
        string new_status
        text note
        int is_internal
        datetime created_at
    }
    NOTIFICATIONS {
        int id PK
        int user_id FK
        int complaint_id FK
        string title
        text message
        string type
        int is_read
        datetime created_at
    }
```

## 4. Security Architecture

| Concern | Mitigation |
|---------|------------|
| Password storage | Salted hash via `werkzeug.security.generate_password_hash` |
| SQL Injection | 100% parameterized queries across SQLite and MySQL |
| Cross-Site Request Forgery (CSRF) | Per-session `secrets.token_urlsafe(32)` validated with `hmac.compare_digest` on all mutating methods |
| Cross-Site Scripting (XSS) | Jinja2 automatic HTML escaping on all user content |
| Broken Access Control (IDOR / RBAC) | `@login_required`, `@admin_required`, and explicit ownership checks on complaint detail, comments, actions, and attachment downloads |
| Open Redirect | `is_safe_url()` validates same-origin `next` targets after login |
| Unrestricted File Upload | Extension allow-list, 5 MB request cap, randomized server filenames via `secrets.token_hex(16)`, served with `as_attachment=True` |
| Browser Hardening | `HttpOnly` & `SameSite=Lax` cookies, `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy` |
