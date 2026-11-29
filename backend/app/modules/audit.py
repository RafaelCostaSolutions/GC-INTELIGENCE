"""Tenant-scoped, append-only audit event writer."""
from fastapi import Request
from sqlalchemy.orm import Session
from app.modules.models import AuditEvent


def record_audit(
    db: Session, *, hospital_id: int, actor_user_id: int | None,
    action: str, resource_type: str, resource_id: str | int | None = None,
    before_data: dict | None = None, after_data: dict | None = None,
    request: Request | None = None,
) -> AuditEvent:
    event = AuditEvent(
        hospital_id=hospital_id, actor_user_id=actor_user_id, action=action,
        resource_type=resource_type, resource_id=str(resource_id) if resource_id is not None else None,
        before_data=before_data, after_data=after_data,
        request_id=getattr(getattr(request, "state", None), "request_id", None),
        ip_address=request.client.host if request and request.client else None,
        user_agent=request.headers.get("user-agent", "")[:300] if request else None,
    )
    db.add(event)
    db.flush()
    return event
