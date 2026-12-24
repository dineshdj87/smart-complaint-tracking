import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _resolve_default_data_dir():
    if os.environ.get("VERCEL") or os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
        return Path("/tmp/smarttrack")
    if not os.access(BASE_DIR, os.W_OK):
        return Path("/tmp/smarttrack")
    return BASE_DIR / "instance"


DEFAULT_DATA_DIR = _resolve_default_data_dir()


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-change-in-production-9f8e7d6c")
    DATABASE_URL = (
        os.environ.get("DATABASE_URL")
        or os.environ.get("POSTGRES_URL")
        or os.environ.get("POSTGRES_URL_NON_POOLING")
        or ""
    ).strip()
    DB_BACKEND = (
        os.environ.get("DB_BACKEND")
        or ("postgres" if DATABASE_URL.startswith(("postgres://", "postgresql://")) else "sqlite")
    ).lower()
    DATABASE_PATH = os.environ.get(
        "DATABASE_PATH",
        str(DEFAULT_DATA_DIR / "complaints.db"),
    )
    MYSQL_HOST = os.environ.get("MYSQL_HOST", "127.0.0.1")
    MYSQL_PORT = int(os.environ.get("MYSQL_PORT", "3306"))
    MYSQL_USER = os.environ.get("MYSQL_USER", "root")
    MYSQL_PASSWORD = os.environ.get("MYSQL_PASSWORD", "")
    MYSQL_DATABASE = os.environ.get("MYSQL_DATABASE", "smart_complaints")

    UPLOAD_FOLDER = os.environ.get(
        "UPLOAD_FOLDER",
        str(DEFAULT_DATA_DIR / "uploads"),
    )
    MAX_CONTENT_LENGTH = int(os.environ.get("MAX_CONTENT_LENGTH", str(5 * 1024 * 1024)))
    ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "pdf", "txt", "doc", "docx"}

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    CSRF_ENABLED = True
    ITEMS_PER_PAGE = 10


class TestingConfig(Config):
    TESTING = True
    SECRET_KEY = "test-secret-key"
    CSRF_ENABLED = True
