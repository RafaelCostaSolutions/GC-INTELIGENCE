# mypy: disable-error-code="assignment, arg-type, attr-defined, call-overload, no-untyped-def, var-annotated"
"""GC-03/04/11/12/13/14 API modules."""
from __future__ import annotations
import csv
import hashlib
import io
import secrets
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Literal, cast
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field, HttpUrl
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.legacy.auth.deps import current_hospital
from app.legacy.auth.rbac import Permission, require_permission, require_roles, Role, is_valid_role, effective_permissions
from app.legacy.auth.security import hash_password
from app.legacy.errors import ApiError, not_found
from app.legacy.infra.sqlalchemy.models.models import User
from app.legacy.infra.sqlalchemy.repositories.user import UserRepository
from app.legacy.schema.schemas import UserOut
from app.modules.audit import record_audit
from app.modules.delivery import encrypt_webhook_secret
from app.modules.models import (
    AuditEvent, FinanceTransaction, IntegrationEvent, ReportJob,
    RolePermissionGrant, WebhookEndpoint,
)

router = APIRouter()


class FinanceCreate(BaseModel):
    kind: Literal["income", "expense"]
    description: str = Field(min_length=2, max_length=240)
    category: str = Field(min_length=1, max_length=80)
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    due_date: date
    status: Literal["pending", "paid", "cancelled", "overdue"] = "pending"
    reference: str | None = Field(default=None, max_length=120)
    notes: str | None = None


class FinanceUpdate(BaseModel):
    description: str | None = Field(default=None, min_length=2, max_length=240)
    category: str | None = Field(default=None, max_length=80)
    amount: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=2)
    due_date: date | None = None
    status: Literal["pending", "paid", "cancelled", "overdue"] | None = None
    reference: str | None = Field(default=None, max_length=120)
    notes: str | None = None


class AdminUserCreate(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    email: str = Field(min_length=5, max_length=150)
    password: str = Field(min_length=12, max_length=128)
    role: str = Field(min_length=2, max_length=30)


class AdminUserUpdate(BaseModel):
    role: str | None = None
    active: bool | None = None


class PermissionUpdate(BaseModel):
    role: str = Field(min_length=2, max_length=30)
    permission: str = Field(min_length=3, max_length=80)
    granted: bool


class ReportRequest(BaseModel):
    report_type: Literal["finance_transactions", "audit_events"]
    format: Literal["csv", "xlsx", "pdf"] = "csv"
    date_from: date | None = None
    date_to: date | None = None


class IntegrationEventRequest(BaseModel):
    event_type: str = Field(min_length=2, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,119}$")
    payload: dict


class WebhookCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    url: HttpUrl
    events: list[str] = Field(min_length=1, max_length=30)


def _month_bounds(today: date) -> tuple[datetime, datetime]:
    start = datetime.combine(today.replace(day=1), time.min, tzinfo=UTC)
    if today.month == 12:
        next_month = date(today.year + 1, 1, 1)
    else:
        next_month = date(today.year, today.month + 1, 1)
    return start, datetime.combine(next_month, time.min, tzinfo=UTC)


def _paid_totals(rows: list[FinanceTransaction]) -> tuple[Decimal, Decimal]:
    income = sum((cast(Decimal, row.amount) for row in rows if cast(str, row.kind) == "income"), Decimal("0"))
    expense = sum((cast(Decimal, row.amount) for row in rows if cast(str, row.kind) == "expense"), Decimal("0"))
    return income, expense


@router.get("/finance/transactions")
def list_finance(
    date_from: date | None = None, date_to: date | None = None,
    kind: Literal["income", "expense"] | None = None,
    status: str | None = None, limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0),
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_permission(Permission.FINANCE_READ.value)),
):
    q = db.query(FinanceTransaction).filter(FinanceTransaction.hospital_id == tenant)
    if date_from:
        q = q.filter(FinanceTransaction.due_date >= date_from)
    if date_to:
        q = q.filter(FinanceTransaction.due_date <= date_to)
    if kind:
        q = q.filter(FinanceTransaction.kind == kind)
    if status:
        q = q.filter(FinanceTransaction.status == status)
    return {"items": q.order_by(FinanceTransaction.due_date.desc()).offset(offset).limit(limit).all(), "limit": limit, "offset": offset}


@router.post("/finance/transactions", status_code=201)
def create_finance(
    body: FinanceCreate, request: Request, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_permission(Permission.FINANCE_WRITE.value)),
):
    row = FinanceTransaction(hospital_id=tenant, created_by=user.id, **body.model_dump())
    if row.status == "paid":
        row.paid_at = datetime.now(UTC)
    db.add(row)
    db.flush()
    record_audit(db, hospital_id=tenant, actor_user_id=user.id, action="finance.transaction.created", resource_type="finance_transaction", resource_id=row.id, after_data={"kind": row.kind, "amount": str(row.amount), "status": row.status}, request=request)
    db.commit()
    db.refresh(row)
    return row


@router.patch("/finance/transactions/{transaction_id}")
def update_finance(
    transaction_id: int, body: FinanceUpdate, request: Request,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_permission(Permission.FINANCE_WRITE.value)),
):
    row = db.query(FinanceTransaction).filter_by(id=transaction_id, hospital_id=tenant).first()
    if row is None:
        raise not_found("Lançamento financeiro")
    before = {"kind": row.kind, "description": row.description, "category": row.category, "amount": str(row.amount), "due_date": row.due_date.isoformat(), "status": row.status, "paid_at": row.paid_at.isoformat() if row.paid_at else None, "reference": row.reference}
    changes = body.model_dump(exclude_unset=True)
    previous_status = row.status
    for key, value in changes.items():
        if value is not None or key in {"reference", "notes"}:
            setattr(row, key, value)
    if row.status == "paid":
        if previous_status != "paid" or row.paid_at is None:
            row.paid_at = datetime.now(UTC)
    else:
        # A payment timestamp must not survive a transition out of the paid state.
        row.paid_at = None
    record_audit(db, hospital_id=tenant, actor_user_id=user.id, action="finance.transaction.updated", resource_type="finance_transaction", resource_id=row.id, before_data=before, after_data={"kind": row.kind, "description": row.description, "category": row.category, "amount": str(row.amount), "due_date": row.due_date.isoformat(), "status": row.status, "paid_at": row.paid_at.isoformat() if row.paid_at else None, "reference": row.reference}, request=request)
    db.commit()
    db.refresh(row)
    return row


@router.get("/finance/summary")
def finance_summary(
    date_from: date | None = None, date_to: date | None = None,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_permission(Permission.FINANCE_READ.value)),
):
    if date_from and date_to and date_from > date_to:
        raise ApiError(422, "VALIDATION_ERROR", "Período inválido")
    query = db.query(FinanceTransaction).filter(
        FinanceTransaction.hospital_id == tenant,
        FinanceTransaction.status == "paid",
        FinanceTransaction.paid_at.is_not(None),
    )
    if date_from:
        query = query.filter(FinanceTransaction.paid_at >= datetime.combine(date_from, time.min, tzinfo=UTC))
    if date_to:
        query = query.filter(FinanceTransaction.paid_at < datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=UTC))
    period_rows = query.all()
    revenue, expenses = _paid_totals(period_rows)

    month_start, next_month = _month_bounds(datetime.now(UTC).date())
    month_rows = db.query(FinanceTransaction).filter(
        FinanceTransaction.hospital_id == tenant,
        FinanceTransaction.status == "paid",
        FinanceTransaction.paid_at >= month_start,
        FinanceTransaction.paid_at < next_month,
    ).all()
    month_revenue, month_expenses = _paid_totals(month_rows)
    return {
        "hospital_id": tenant,
        "period": {"date_from": date_from.isoformat() if date_from else None, "date_to": date_to.isoformat() if date_to else None},
        "revenue": revenue,
        "expenses": expenses,
        "balance": revenue - expenses,
        "currency": "BRL",
        "monthly": {
            "year": month_start.year,
            "month": month_start.month,
            "revenue": month_revenue,
            "expenses": month_expenses,
            "balance": month_revenue - month_expenses,
        },
        "receita_mes": month_revenue,
        "despesa_mes": month_expenses,
        "margem": month_revenue - month_expenses,
    }


@router.get("/admin/users")
def list_users(tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_permission(Permission.USERS_MANAGE.value))):
    return [UserOut.model_validate(row) for row in db.query(User).filter_by(hospital_id=tenant).order_by(User.id).all()]


@router.post("/admin/users", status_code=201)
def create_user(body: AdminUserCreate, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_permission(Permission.USERS_MANAGE.value))):
    if not is_valid_role(body.role):
        raise ApiError(422, "VALIDATION_ERROR", "Perfil inválido")
    if body.role == Role.ADMIN.value and user.role != Role.ADMIN.value:
        raise ApiError(403, "FORBIDDEN", "Somente administradores podem atribuir o perfil admin")
    email = body.email.strip().lower()
    if UserRepository(db).get_by_email(email) is not None:
        raise ApiError(409, "CONFLICT", "Já existe um usuário com este e-mail")
    row = User(hospital_id=tenant, name=body.name.strip(), email=email, password_hash=hash_password(body.password), role=body.role, active=True)
    db.add(row)
    db.flush()
    record_audit(db, hospital_id=tenant, actor_user_id=user.id, action="user.created", resource_type="user", resource_id=row.id, after_data={"role": row.role, "active": row.active}, request=request)
    db.commit()
    db.refresh(row)
    return UserOut.model_validate(row)


@router.patch("/admin/users/{user_id}")
def update_user(user_id: int, body: AdminUserUpdate, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_permission(Permission.USERS_MANAGE.value))):
    row = db.query(User).filter_by(id=user_id, hospital_id=tenant).first()
    if row is None:
        raise not_found("Usuário")
    if row.id == user.id and body.active is False:
        raise ApiError(409, "CONFLICT", "Não é permitido desativar a própria conta")
    changes = body.model_dump(exclude_unset=True)
    if row.id == user.id and changes.get("role") not in (None, row.role):
        raise ApiError(409, "CONFLICT", "Não é permitido alterar o próprio perfil")
    if "role" in changes and changes["role"] is not None and not is_valid_role(changes["role"]):
        raise ApiError(422, "VALIDATION_ERROR", "Perfil inválido")
    if user.role != Role.ADMIN.value and (row.role == Role.ADMIN.value or changes.get("role") == Role.ADMIN.value):
        raise ApiError(403, "FORBIDDEN", "Somente administradores podem gerenciar contas com perfil admin")
    before = {"role": row.role, "active": row.active}
    for key, value in changes.items():
        if value is not None:
            setattr(row, key, value)
    record_audit(db, hospital_id=tenant, actor_user_id=user.id, action="user.updated", resource_type="user", resource_id=row.id, before_data=before, after_data={"role": row.role, "active": row.active}, request=request)
    db.commit()
    db.refresh(row)
    return UserOut.model_validate(row)


@router.get("/admin/permissions")
def list_permissions(
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(Role.ADMIN.value)),
):
    return db.query(RolePermissionGrant).filter_by(hospital_id=tenant).order_by(RolePermissionGrant.role, RolePermissionGrant.permission).all()


@router.put("/admin/permissions")
def set_permission(
    body: PermissionUpdate, request: Request, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(Role.ADMIN.value)),
):
    if not is_valid_role(body.role) or body.permission not in {permission.value for permission in Permission}:
        raise ApiError(422, "VALIDATION_ERROR", "Perfil ou permissão inválida")
    row = db.query(RolePermissionGrant).filter_by(hospital_id=tenant, role=body.role, permission=body.permission).first()
    before = {"granted": row.granted} if row else None
    if row is None:
        row = RolePermissionGrant(hospital_id=tenant, role=body.role, permission=body.permission, updated_by=user.id, granted=body.granted)
        db.add(row)
    else:
        row.granted = body.granted
        row.updated_by = user.id
        row.updated_at = datetime.now(UTC)
    record_audit(db, hospital_id=tenant, actor_user_id=user.id, action="rbac.permission.updated", resource_type="role_permission", resource_id=f"{body.role}:{body.permission}", before_data=before, after_data={"granted": body.granted}, request=request)
    db.commit()
    db.refresh(row)
    return row


@router.get("/audit/events")
def list_audit(
    date_from: datetime | None = None, date_to: datetime | None = None,
    resource_type: str | None = None, limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0),
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_permission(Permission.AUDIT_READ.value)),
):
    q = db.query(AuditEvent).filter(AuditEvent.hospital_id == tenant)
    if date_from:
        q = q.filter(AuditEvent.created_at >= date_from)
    if date_to:
        q = q.filter(AuditEvent.created_at <= date_to)
    if resource_type:
        q = q.filter(AuditEvent.resource_type == resource_type)
    return q.order_by(AuditEvent.created_at.desc()).offset(offset).limit(limit).all()


@router.get("/reports/{job_id}/download")
def download_report(job_id: int, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_permission(Permission.REPORTS_READ.value))):
    from fastapi.responses import Response
    job = db.query(ReportJob).filter_by(id=job_id, hospital_id=tenant).first()
    if job is None:
        raise not_found("Relatório")
    if job.report_type == "audit_events" and Permission.AUDIT_READ.value not in effective_permissions(user, db):
        raise ApiError(403, "FORBIDDEN", "Sem permissão para exportar auditoria")
    if job.report_type == "finance_transactions" and Permission.FINANCE_READ.value not in effective_permissions(user, db):
        raise ApiError(403, "FORBIDDEN", "Sem permissão para exportar dados financeiros")
    filters = job.filters or {}
    date_from = date.fromisoformat(filters["date_from"]) if filters.get("date_from") else None
    date_to = date.fromisoformat(filters["date_to"]) if filters.get("date_to") else None
    if job.report_type == "finance_transactions":
        headers = ["id", "kind", "description", "category", "amount_brl", "due_date", "status", "reference"]
        query = db.query(FinanceTransaction).filter_by(hospital_id=tenant)
        if date_from:
            query = query.filter(FinanceTransaction.due_date >= date_from)
        if date_to:
            query = query.filter(FinanceTransaction.due_date <= date_to)
        rows = [[r.id, r.kind, r.description, r.category, str(r.amount), r.due_date.isoformat(), r.status, r.reference or ""] for r in query.order_by(FinanceTransaction.due_date).limit(5000).all()]
    else:
        headers = ["id", "created_at", "actor_user_id", "action", "resource_type", "resource_id", "request_id"]
        query = db.query(AuditEvent).filter_by(hospital_id=tenant)
        if date_from:
            query = query.filter(AuditEvent.created_at >= datetime.combine(date_from, datetime.min.time(), tzinfo=UTC))
        if date_to:
            query = query.filter(AuditEvent.created_at <= datetime.combine(date_to, datetime.max.time(), tzinfo=UTC))
        rows = [[r.id, r.created_at.isoformat() if r.created_at else "", r.actor_user_id or "", r.action, r.resource_type, r.resource_id or "", r.request_id or ""] for r in query.order_by(AuditEvent.created_at).limit(5000).all()]
    safe_rows = [[("'" + str(v)) if isinstance(v, str) and v.startswith(("=", "+", "-", "@")) else v for v in row] for row in rows]
    if job.format == "xlsx":
        from io import BytesIO
        from openpyxl import Workbook
        from openpyxl.styles import Font
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "GC Intelligence"
        sheet.append(headers)
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        for row in safe_rows:
            sheet.append(row)
        stream = BytesIO()
        workbook.save(stream)
        data = stream.getvalue()
        media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        extension = "xlsx"
    elif job.format == "pdf":
        from io import BytesIO
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph
        from reportlab.lib.styles import getSampleStyleSheet
        stream = BytesIO()
        document = SimpleDocTemplate(stream, pagesize=landscape(A4), title="Relatório GC Intelligence")
        table = Table([headers] + [[str(v) for v in row] for row in safe_rows], repeatRows=1)
        table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#263445")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("GRID", (0, 0), (-1, -1), 0.25, colors.grey), ("FONTSIZE", (0, 0), (-1, -1), 7), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        document.build([Paragraph("GC Intelligence — Relatório", getSampleStyleSheet()["Title"]), table])
        data = stream.getvalue()
        media_type = "application/pdf"
        extension = "pdf"
    else:
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(headers)
        writer.writerows(safe_rows)
        data = output.getvalue().encode("utf-8-sig")
        media_type = "text/csv; charset=utf-8"
        extension = "csv"
    job.status = "completed"
    job.completed_at = datetime.now(UTC)
    record_audit(
        db, hospital_id=tenant, actor_user_id=user.id, action="report.downloaded",
        resource_type="report_job", resource_id=job.id,
        after_data={"report_type": job.report_type, "format": job.format}, request=request,
    )
    db.commit()
    return Response(content=data, media_type=media_type, headers={"Content-Disposition": "attachment; filename=gc-report-" + str(job.id) + "." + extension})


@router.post("/reports", status_code=202)
def request_report(
    body: ReportRequest, request: Request, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_permission(Permission.REPORTS_READ.value)),
):
    if body.report_type == "audit_events" and Permission.AUDIT_READ.value not in effective_permissions(user, db):
        raise ApiError(403, "FORBIDDEN", "Sem permissão para relatórios de auditoria")
    if body.report_type == "finance_transactions" and Permission.FINANCE_READ.value not in effective_permissions(user, db):
        raise ApiError(403, "FORBIDDEN", "Sem permissão para relatórios financeiros")
    if body.date_from and body.date_to and body.date_from > body.date_to:
        raise ApiError(422, "VALIDATION_ERROR", "Período inválido")
    filters = {"date_from": body.date_from.isoformat() if body.date_from else None, "date_to": body.date_to.isoformat() if body.date_to else None}
    job = ReportJob(hospital_id=tenant, report_type=body.report_type, format=body.format, filters=filters, requested_by=user.id, status="queued")
    db.add(job)
    db.flush()
    record_audit(db, hospital_id=tenant, actor_user_id=user.id, action="report.requested", resource_type="report_job", resource_id=job.id, after_data={"report_type": body.report_type, "format": body.format}, request=request)
    db.commit()
    db.refresh(job)
    return {"id": job.id, "status": job.status, "message": "Solicitação registrada. Faça o download para gerar o arquivo."}


@router.get("/reports/{job_id}")
def get_report(
    job_id: int, tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_permission(Permission.REPORTS_READ.value)),
):
    job = db.query(ReportJob).filter_by(id=job_id, hospital_id=tenant).first()
    if job is None:
        raise not_found("Relatório")
    return job


@router.post("/integrations/webhooks", status_code=201)
def create_webhook(
    body: WebhookCreate, request: Request, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_permission(Permission.INTEGRATIONS_MANAGE.value)),
):
    parsed = urlparse(str(body.url))
    if parsed.scheme != "https" or not parsed.hostname:
        raise ApiError(422, "VALIDATION_ERROR", "Webhook deve usar HTTPS")
    secret = secrets.token_urlsafe(32)
    row = WebhookEndpoint(hospital_id=tenant, name=body.name, url=str(body.url), secret_hash=hashlib.sha256(secret.encode()).hexdigest(), secret_encrypted=encrypt_webhook_secret(secret), events=body.events, created_by=user.id)
    db.add(row)
    db.flush()
    record_audit(db, hospital_id=tenant, actor_user_id=user.id, action="integration.webhook.created", resource_type="webhook_endpoint", resource_id=row.id, after_data={"name": row.name, "events": row.events}, request=request)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "name": row.name, "url": row.url, "events": row.events, "signing_secret": secret, "warning": "Guarde este segredo agora; ele não será exibido novamente."}


@router.post("/integrations/events", status_code=202)
def enqueue_integration_event(
    body: IntegrationEventRequest, request: Request,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_permission(Permission.INTEGRATIONS_MANAGE.value)),
):
    import json
    if len(body.payload) > 100 or len(json.dumps(body.payload, ensure_ascii=False)) > 65536:
        raise ApiError(422, "VALIDATION_ERROR", "Payload excede o limite de 64 KB")
    row = IntegrationEvent(hospital_id=tenant, event_type=body.event_type, payload=body.payload)
    db.add(row)
    db.flush()
    record_audit(db, hospital_id=tenant, actor_user_id=user.id, action="integration.event.queued", resource_type="integration_event", resource_id=row.id, after_data={"event_type": body.event_type}, request=request)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "status": row.status, "delivery": "queued_for_persistent_worker"}


@router.post("/integrations/events/{event_id}/retry", status_code=202)
def retry_integration_event(
    event_id: int, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_permission(Permission.INTEGRATIONS_MANAGE.value)),
):
    row = db.query(IntegrationEvent).filter_by(id=event_id, hospital_id=tenant).with_for_update().first()
    if row is None:
        raise not_found("Evento de integração")
    if row.status == "delivered":
        raise ApiError(409, "CONFLICT", "Evento já foi entregue")
    if row.status == "processing":
        raise ApiError(409, "CONFLICT", "Evento está em processamento; tente novamente após a conclusão")
    previous = {"status": row.status, "attempts": row.attempts}
    row.status = "queued"
    row.attempts = 0
    row.last_error_code = None
    row.next_attempt_at = None
    record_audit(
        db, hospital_id=tenant, actor_user_id=user.id,
        action="integration.event.retried", resource_type="integration_event",
        resource_id=row.id, before_data=previous,
        after_data={"status": "queued", "attempts": 0}, request=request,
    )
    db.commit()
    return {"id": row.id, "status": row.status}
