from contextlib import contextmanager
from collections.abc import Iterator

from sqlalchemy import text
from sqlalchemy.orm import Session


def set_tenant_context(db: Session, hospital_id: int) -> None:
    """Set the institution scope for this request's pooled connection."""
    if hospital_id <= 0:
        raise ValueError("hospital_id must be positive")
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        db.execute(
            text("SELECT set_config('app.current_hospital_id', :hospital_id, false)"),
            {"hospital_id": str(hospital_id)},
        )


@contextmanager
def authentication_lookup(db: Session) -> Iterator[None]:
    """Temporarily allow credential lookup before the tenant is known.

    Only SELECT policies consume this flag. It is always reset in a finally
    block and does not grant cross-tenant writes.
    """
    if db.bind is None or db.bind.dialect.name != "postgresql":
        yield
        return
    db.execute(text("SELECT set_config('app.auth_lookup', 'on', false)"))
    try:
        yield
    finally:
        db.execute(text("SELECT set_config('app.auth_lookup', '', false)"))
