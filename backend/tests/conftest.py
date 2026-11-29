"""Isolated SQLite schema for API acceptance tests.

PostgreSQL migrations and RLS are validated separately by CI before pytest.
"""
import os
import tempfile
from pathlib import Path

_TEST_DB = Path(tempfile.gettempdir()) / f"gc_intelligence_tests_{os.getpid()}.db"
_TEST_DB.unlink(missing_ok=True)
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DB.as_posix()}"
os.environ["AUTH_DEBUG"] = "true"
os.environ["AUTH_ALLOW_PUBLIC_REGISTRATION"] = "true"

# Import models before create_all so SQLAlchemy registers every mapped table.
from app.db.base import Base
from app.db.session import engine
from app.legacy.infra.sqlalchemy.models import models  # noqa: F401

Base.metadata.create_all(bind=engine)
