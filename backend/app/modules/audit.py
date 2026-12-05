# mypy: disable-error-code="no-untyped-def"
"""Tenant-scoped, append-only audit event writer."""
from fastapi import Request
from sqlalchemy import event, inspect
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
        request_id=(getattr(getattr(request, "state", None), "request_id", None) or db.info.get("request_id")),
        ip_address=request.client.host if request and request.client else None,
        user_agent=request.headers.get("user-agent", "")[:300] if request else None,
    )
    db.add(event)
    db.flush()
    return event


# Capture tenant-scoped ORM mutations without copying clinical/financial values.

@event.listens_for(Session, "before_flush")
def _audit_orm_mutations(session, flush_context, instances):
    actor_id = session.info.get("actor_user_id")
    for obj in list(session.new) + list(session.dirty) + list(session.deleted):
        if isinstance(obj, AuditEvent) or obj.__class__.__name__ in {"User", "FinanceTransaction", "RolePermissionGrant", "ReportJob", "WebhookEndpoint", "IntegrationEvent"}:
            continue
        tenant_id = getattr(obj, "hospital_id", None) or session.info.get("hospital_id")
        if not tenant_id:
            continue
        state = inspect(obj)
        if obj in session.new:
            action = "record.created"
            changed = [column.key for column in state.mapper.column_attrs if column.key not in {"password_hash", "signature", "token_hash"}]
        elif obj in session.deleted:
            action = "record.deleted"
            changed = [column.key for column in state.mapper.column_attrs if column.key not in {"password_hash", "signature", "token_hash"}]
        else:
            changed = [attr.key for attr in state.attrs if attr.history.has_changes() and attr.key not in {"password_hash", "signature", "token_hash"}]
            if not changed:
                continue
            action = "record.updated"
        session.add(AuditEvent(
            hospital_id=tenant_id, actor_user_id=actor_id, action=action,
            resource_type=obj.__class__.__name__.lower(),
            resource_id=str(getattr(obj, "id", "")) or None,
            before_data={"changed_fields": changed} if action != "record.created" else None,
            after_data={"changed_fields": changed} if action != "record.deleted" else None,
            request_id=session.info.get("request_id"),
            ip_address=session.info.get("ip_address"),
            user_agent=session.info.get("user_agent"),
        ))
