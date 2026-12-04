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
os.environ["SIGNING_KEY"] = "test-only-signing-key-with-at-least-32-characters"
os.environ["AUTH_ALLOW_PUBLIC_REGISTRATION"] = "true"

from app.db.base import Base  # noqa: E402
from app.db.session import engine  # noqa: E402
from app.legacy.infra.sqlalchemy.models import models  # noqa: E402, F401
from app.modules import models as gc_module_models  # noqa: E402, F401
from app.modules import operations_models as gc_operations_models  # noqa: E402, F401
from app.modules import clinical_models as gc_clinical_models  # noqa: E402, F401
from app.modules import lab_models as gc_lab_models  # noqa: E402, F401
from app.modules import lab_integration_models as gc_lab_integration_models  # noqa: E402, F401
from app.modules.consents import models as gc_consent_models  # noqa: E402, F401
from app.modules import clinic_lab_extensions_models as gc_clinic_lab_extension_models  # noqa: E402, F401\nfrom app.modules import privacy_messaging_models as gc_privacy_messaging_models  # noqa: E402, F401

Base.metadata.create_all(bind=engine)
