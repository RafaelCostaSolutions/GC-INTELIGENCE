from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session


def set_tenant_context(db: Session, tenant_id: UUID) -> None:
    """Set tenant context for the current transaction (PostgreSQL RLS).

    RLS policies should read current_setting('app.current_tenant_id', true).
    The value is transaction-local so it cannot leak through pooled connections.
    Call this before tenant-scoped queries in the same transaction.
    """
    db.execute(
        text("SELECT set_config('app.current_tenant_id', :tenant_id, true)"),
        {"tenant_id": str(tenant_id)},
    )
