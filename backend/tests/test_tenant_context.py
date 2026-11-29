from uuid import uuid4

from sqlalchemy import text

from app.db.session import SessionLocal
from app.db.tenant import set_tenant_context


def test_tenant_context_is_transaction_local():
    tenant_id = uuid4()

    with SessionLocal() as db:
        with db.begin():
            set_tenant_context(db, tenant_id)
            current_tenant = db.execute(
                text("SELECT current_setting('app.current_tenant_id', true)")
            ).scalar_one()
            assert current_tenant == str(tenant_id)

        # The setting must not leak into the next transaction on a pooled connection.
        with db.begin():
            current_tenant = db.execute(
                text("SELECT current_setting('app.current_tenant_id', true)")
            ).scalar_one_or_none()
            assert current_tenant in (None, "")
