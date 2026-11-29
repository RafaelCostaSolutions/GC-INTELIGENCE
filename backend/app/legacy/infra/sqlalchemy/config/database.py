from sqlalchemy import text

from app.db.base import Base
from app.db.session import SessionLocal, engine, get_db

SQLALCHEMY_DATABASE_URL = str(engine.url)


def set_tenant_context(db, hospital_id: int) -> None:
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        db.execute(
            text("SELECT set_config('app.current_hospital_id', :hospital_id, false)"),
            {"hospital_id": str(hospital_id)},
        )

__all__ = ["Base", "SessionLocal", "engine", "get_db", "set_tenant_context", "SQLALCHEMY_DATABASE_URL"]
