"""Isolated SQLite database for the API acceptance suite.

PostgreSQL-specific RLS behavior is covered by test_rls_postgres.py when
GC_RLS_TEST_DATABASE_URL points to a disposable non-superuser test database.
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
