from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings

connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(settings.database_url, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """Yield one session and scrub every session-scoped security context before pool return."""
    db = SessionLocal()
    try:
        yield db
    finally:
        try:
            if db.bind is not None and db.bind.dialect.name == "postgresql":
                db.rollback()
                db.execute(text("SELECT set_config('app.current_hospital_id', '', false)"))
                db.execute(text("SELECT set_config('app.auth_lookup', '', false)"))
                db.commit()
        except Exception:
            db.rollback()
        finally:
            db.close()
