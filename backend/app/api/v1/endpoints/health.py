from fastapi import APIRouter, HTTPException
from redis import Redis
from sqlalchemy import text

from app.core.config import settings
from app.db.session import engine

router = APIRouter()


@router.get("/health", summary="Compatibility health check")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/health/live", summary="Process liveness")
def liveness() -> dict[str, str]:
    return {"status": "alive"}


@router.get("/health/ready", summary="Database and cache readiness")
def readiness() -> dict[str, str]:
    dependencies: dict[str, str] = {}
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            if connection.dialect.name == "postgresql":
                role = connection.execute(text(
                    "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
                )).one()
                if role[0] or role[1]:
                    raise HTTPException(status_code=503, detail="database_role_bypasses_rls")
        dependencies["database"] = "ok"
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail="database_unavailable") from exc

    client = Redis.from_url(settings.redis_url, socket_connect_timeout=1, socket_timeout=1)
    try:
        client.ping()
        dependencies["redis"] = "ok"
    except Exception as exc:
        raise HTTPException(status_code=503, detail="redis_unavailable") from exc
    finally:
        client.close()

    return {"status": "ready", **dependencies}
