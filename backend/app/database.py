"""SQLAlchemy database engine, session management, and MySQL/SQLite configuration."""

import os
from pathlib import Path
from urllib.parse import quote_plus

from dotenv import load_dotenv
from sqlalchemy import create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker

APP_DIR = Path(__file__).resolve().parent
BACKEND_DIR = APP_DIR.parent
PROJECT_ROOT = BACKEND_DIR.parent

# Load .env from project root without overwriting already-exported environment variables
load_dotenv(PROJECT_ROOT / ".env", override=False)


def build_database_url() -> str:
    """Resolve the SQLAlchemy database URL from environment variables.

    Priority:
      1. DATABASE_URL (explicit MySQL URI, or SQLite URI for isolated automated tests)
      2. MYSQL_* variables -> mysql+pymysql://user:password@host:port/database?charset=utf8mb4
    """
    explicit_url = os.environ.get("DATABASE_URL", "").strip()
    if explicit_url:
        return explicit_url

    host = os.environ.get("MYSQL_HOST", "localhost").strip() or "localhost"
    port = os.environ.get("MYSQL_PORT", "3306").strip() or "3306"
    user = os.environ.get("MYSQL_USER", "root").strip() or "root"
    password = os.environ.get("MYSQL_PASSWORD", "")
    database = os.environ.get("MYSQL_DATABASE", "bankreach_db").strip() or "bankreach_db"

    credentials = f"{quote_plus(user)}:{quote_plus(password)}" if password else quote_plus(user)
    return f"mysql+pymysql://{credentials}@{host}:{port}/{database}?charset=utf8mb4"


def create_db_engine(database_url: str | None = None):
    """Create a configured SQLAlchemy engine for MySQL 8 or isolated SQLite tests."""
    url = database_url or build_database_url()
    is_sqlite = url.startswith("sqlite")

    engine_kwargs = {"echo": False}
    if is_sqlite:
        engine_kwargs["connect_args"] = {"check_same_thread": False}
    else:
        engine_kwargs["pool_pre_ping"] = True
        engine_kwargs["pool_recycle"] = 3600
        engine_kwargs["pool_size"] = 10
        engine_kwargs["max_overflow"] = 20

    db_engine = create_engine(url, **engine_kwargs)

    # Enable foreign key enforcement on SQLite for test parity with MySQL
    if is_sqlite:
        @event.listens_for(db_engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return db_engine


DATABASE_URL = build_database_url()
engine = create_db_engine(DATABASE_URL)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    """FastAPI dependency yielding a transactional database session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_masked_database_url() -> str:
    """Return the active database URL with any password masked for safe diagnostics."""
    return engine.url.render_as_string(hide_password=True)
