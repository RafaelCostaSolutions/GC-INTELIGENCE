from app.db.session import SessionLocal
from app.db.tenant import set_tenant_context


def test_tenant_context_helper_is_safe_on_sqlite():
    with SessionLocal() as db:
        set_tenant_context(db, 1)
