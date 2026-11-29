from sqlalchemy import text
from sqlalchemy.orm import Session

def set_tenant_context(db: Session, hospital_id: int) -> None:
    """Set tenant context for the request; get_db clears it before pool return.

    The current repositories commit inside requests, so transaction-local context
    would be cleared after the first repository commit. This is session-scoped and
    explicitly reset in the request dependency's finally block.
    """
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        db.execute(
            text("SELECT set_config('app.current_hospital_id', :hospital_id, false)"),
            {"hospital_id": str(hospital_id)},
        )
