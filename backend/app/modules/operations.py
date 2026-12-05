# mypy: disable-error-code="assignment, arg-type, attr-defined, call-overload, no-untyped-def, var-annotated"
"""GC-05/08/09/10 tenant-scoped operations APIs."""
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.legacy.auth.deps import current_hospital
from app.legacy.auth.rbac import Role, require_roles
from app.legacy.errors import ApiError, not_found
from app.legacy.infra.sqlalchemy.models.models import User
from app.modules.audit import record_audit
from app.modules.models import FinanceTransaction
from app.modules.operations_models import Equipment, OperationalAlert, PreventiveMaintenance

router = APIRouter()
MANAGERS = (Role.ADMIN.value, Role.GESTOR.value)


class EquipmentCreate(BaseModel):
    asset_tag: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=2, max_length=160)
    category: str = Field(min_length=2, max_length=80)
    manufacturer: str | None = Field(default=None, max_length=120)
    model: str | None = Field(default=None, max_length=120)
    serial_number: str | None = Field(default=None, max_length=120)
    location: str | None = Field(default=None, max_length=160)
    status: Literal["active", "maintenance", "inactive", "disposed"] = "active"
    criticality: Literal["low", "medium", "high", "critical"] = "medium"
    acquired_on: date | None = None
    warranty_until: date | None = None
    notes: str | None = None


class EquipmentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    category: str | None = Field(default=None, min_length=2, max_length=80)
    manufacturer: str | None = Field(default=None, max_length=120)
    model: str | None = Field(default=None, max_length=120)
    serial_number: str | None = Field(default=None, max_length=120)
    location: str | None = Field(default=None, max_length=160)
    status: Literal["active", "maintenance", "inactive", "disposed"] | None = None
    criticality: Literal["low", "medium", "high", "critical"] | None = None
    acquired_on: date | None = None
    warranty_until: date | None = None
    notes: str | None = None
    active: bool | None = None


class MaintenanceCreate(BaseModel):
    equipment_id: int = Field(gt=0)
    maintenance_type: Literal["preventive", "corrective"] = "preventive"
    title: str = Field(min_length=2, max_length=160)
    description: str | None = None
    scheduled_for: date
    provider: str | None = Field(default=None, max_length=160)
    cost: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)


class MaintenanceUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=160)
    description: str | None = None
    scheduled_for: date | None = None
    status: Literal["scheduled", "in_progress", "completed", "cancelled"] | None = None
    provider: str | None = Field(default=None, max_length=160)
    cost: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)


class AlertCreate(BaseModel):
    category: str = Field(min_length=2, max_length=80)
    severity: Literal["info", "warning", "critical"] = "warning"
    title: str = Field(min_length=2, max_length=180)
    message: str = Field(min_length=2, max_length=4000)
    source: str | None = Field(default=None, max_length=120)


@router.get("/equipment")
def list_equipment(
    status: str | None = None, category: str | None = None,
    include_inactive: bool = False, limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0), tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS)),
):
    query = db.query(Equipment).filter(Equipment.hospital_id == tenant)
    if not include_inactive:
        query = query.filter(Equipment.active == 1)
    if status:
        query = query.filter(Equipment.status == status)
    if category:
        query = query.filter(Equipment.category == category)
    return {"items": query.order_by(Equipment.name).offset(offset).limit(limit).all(),
            "limit": limit, "offset": offset}


@router.post("/equipment", status_code=201)
def create_equipment(
    body: EquipmentCreate, request: Request, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS)),
):
    duplicate = db.query(Equipment).filter_by(hospital_id=tenant, asset_tag=body.asset_tag).first()
    if duplicate:
        raise ApiError(409, "CONFLICT", "Já existe equipamento com este patrimônio")
    row = Equipment(hospital_id=tenant, created_by=user.id, **body.model_dump())
    db.add(row)
    db.flush()
    record_audit(db, hospital_id=tenant, actor_user_id=user.id, action="equipment.created",
                 resource_type="equipment", resource_id=row.id,
                 after_data={"asset_tag": row.asset_tag, "category": row.category}, request=request)
    db.commit()
    db.refresh(row)
    return row


@router.get("/equipment/{equipment_id}")
def get_equipment(
    equipment_id: int, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS)),
):
    row = db.query(Equipment).filter_by(id=equipment_id, hospital_id=tenant).first()
    if row is None:
        raise not_found("Equipamento")
    return row


@router.patch("/equipment/{equipment_id}")
def update_equipment(
    equipment_id: int, body: EquipmentUpdate, request: Request,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*MANAGERS)),
):
    row = db.query(Equipment).filter_by(id=equipment_id, hospital_id=tenant).first()
    if row is None:
        raise not_found("Equipamento")
    changes = body.model_dump(exclude_unset=True)
    if "active" in changes:
        row.active = 1 if changes.pop("active") else 0
    for key, value in changes.items():
        setattr(row, key, value)
    record_audit(db, hospital_id=tenant, actor_user_id=user.id, action="equipment.updated",
                 resource_type="equipment", resource_id=row.id,
                 after_data={"changed_fields": sorted(body.model_fields_set)}, request=request)
    db.commit()
    db.refresh(row)
    return row


@router.get("/maintenance")
def list_maintenance(
    status: str | None = None, due_before: date | None = None,
    equipment_id: int | None = None, limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0), tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS)),
):
    query = db.query(PreventiveMaintenance).filter(PreventiveMaintenance.hospital_id == tenant)
    if status:
        query = query.filter(PreventiveMaintenance.status == status)
    if due_before:
        query = query.filter(PreventiveMaintenance.scheduled_for <= due_before)
    if equipment_id:
        query = query.filter(PreventiveMaintenance.equipment_id == equipment_id)
    return {"items": query.order_by(PreventiveMaintenance.scheduled_for).offset(offset).limit(limit).all(),
            "limit": limit, "offset": offset}


@router.post("/maintenance", status_code=201)
def create_maintenance(
    body: MaintenanceCreate, request: Request, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS)),
):
    equipment = db.query(Equipment).filter_by(id=body.equipment_id, hospital_id=tenant, active=1).first()
    if equipment is None:
        raise not_found("Equipamento")
    row = PreventiveMaintenance(hospital_id=tenant, created_by=user.id, **body.model_dump())
    db.add(row)
    db.flush()
    record_audit(db, hospital_id=tenant, actor_user_id=user.id, action="maintenance.scheduled",
                 resource_type="preventive_maintenance", resource_id=row.id,
                 after_data={"equipment_id": row.equipment_id, "scheduled_for": row.scheduled_for.isoformat()},
                 request=request)
    db.commit()
    db.refresh(row)
    return row


@router.patch("/maintenance/{maintenance_id}")
def update_maintenance(
    maintenance_id: int, body: MaintenanceUpdate, request: Request,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*MANAGERS)),
):
    # Lock the row so concurrent requests cannot bypass lifecycle validation.
    row = (
        db.query(PreventiveMaintenance)
        .filter_by(id=maintenance_id, hospital_id=tenant)
        .with_for_update()
        .first()
    )
    if row is None:
        raise not_found("Manutenção")
    changes = body.model_dump(exclude_unset=True)
    previous_status = str(row.status)
    requested_status = changes.get("status", previous_status)
    allowed_transitions = {
        "scheduled": {"scheduled", "in_progress", "completed", "cancelled"},
        "in_progress": {"in_progress", "completed", "cancelled"},
        "completed": {"completed"},
        "cancelled": {"cancelled"},
    }
    if requested_status not in allowed_transitions[previous_status]:
        raise ApiError(409, "INVALID_STATE_TRANSITION", "Transição de manutenção não permitida")
    for key, value in changes.items():
        setattr(row, key, value)
    if row.status == "completed":
        if previous_status != "completed" or row.completed_at is None:
            row.completed_at = datetime.now(UTC)
    else:
        row.completed_at = None
    record_audit(db, hospital_id=tenant, actor_user_id=user.id, action="maintenance.updated",
                 resource_type="preventive_maintenance", resource_id=row.id,
                 after_data={"changed_fields": sorted(body.model_fields_set), "status": row.status},
                 request=request)
    db.commit()
    db.refresh(row)
    return row


@router.get("/alerts")
def list_alerts(
    status: Literal["open", "acknowledged", "resolved"] | None = None,
    severity: Literal["info", "warning", "critical"] | None = None,
    limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0),
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*MANAGERS)),
):
    query = db.query(OperationalAlert).filter(OperationalAlert.hospital_id == tenant)
    if status:
        query = query.filter(OperationalAlert.status == status)
    if severity:
        query = query.filter(OperationalAlert.severity == severity)
    return {"items": query.order_by(OperationalAlert.created_at.desc()).offset(offset).limit(limit).all(),
            "limit": limit, "offset": offset}


@router.post("/alerts", status_code=201)
def create_alert(
    body: AlertCreate, request: Request, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS)),
):
    row = OperationalAlert(hospital_id=tenant, **body.model_dump())
    db.add(row)
    db.flush()
    record_audit(db, hospital_id=tenant, actor_user_id=user.id, action="alert.created",
                 resource_type="operational_alert", resource_id=row.id,
                 after_data={"severity": row.severity, "category": row.category}, request=request)
    db.commit()
    db.refresh(row)
    return row


@router.post("/alerts/{alert_id}/acknowledge")
def acknowledge_alert(
    alert_id: int, request: Request, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS)),
):
    row = (
        db.query(OperationalAlert)
        .filter_by(id=alert_id, hospital_id=tenant)
        .with_for_update()
        .first()
    )
    if row is None:
        raise not_found("Alerta")
    if row.status != "open":
        raise ApiError(409, "INVALID_STATE_TRANSITION", "Somente alertas abertos podem ser reconhecidos")
    row.status = "acknowledged"
    row.acknowledged_by = user.id
    row.acknowledged_at = datetime.now(UTC)
    record_audit(db, hospital_id=tenant, actor_user_id=user.id, action="alert.acknowledged",
                 resource_type="operational_alert", resource_id=row.id, request=request)
    db.commit()
    db.refresh(row)
    return row


@router.post("/alerts/{alert_id}/resolve")
def resolve_alert(
    alert_id: int, request: Request, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS)),
):
    row = (
        db.query(OperationalAlert)
        .filter_by(id=alert_id, hospital_id=tenant)
        .with_for_update()
        .first()
    )
    if row is None:
        raise not_found("Alerta")
    if row.status == "resolved":
        raise ApiError(409, "INVALID_STATE_TRANSITION", "Alerta já foi resolvido")
    row.status = "resolved"
    row.resolved_at = datetime.now(UTC)
    record_audit(db, hospital_id=tenant, actor_user_id=user.id, action="alert.resolved",
                 resource_type="operational_alert", resource_id=row.id, request=request)
    db.commit()
    db.refresh(row)
    return row


@router.get("/indicators/summary")
def indicators_summary(
    date_from: date | None = None, date_to: date | None = None,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*MANAGERS)),
):
    if date_from and date_to and date_from > date_to:
        raise ApiError(422, "VALIDATION_ERROR", "Período inválido")
    equipment_total = db.query(func.count(Equipment.id)).filter(
        Equipment.hospital_id == tenant, Equipment.active == 1
    ).scalar() or 0
    equipment_in_maintenance = db.query(func.count(Equipment.id)).filter(
        Equipment.hospital_id == tenant, Equipment.active == 1, Equipment.status == "maintenance"
    ).scalar() or 0
    today = date.today()
    maintenance_query = db.query(PreventiveMaintenance).filter(
        PreventiveMaintenance.hospital_id == tenant
    )
    if date_from:
        maintenance_query = maintenance_query.filter(PreventiveMaintenance.scheduled_for >= date_from)
    if date_to:
        maintenance_query = maintenance_query.filter(PreventiveMaintenance.scheduled_for <= date_to)
    maintenance_due = maintenance_query.filter(
        PreventiveMaintenance.status == "scheduled",
        PreventiveMaintenance.scheduled_for <= today,
    ).count()
    open_alerts = db.query(func.count(OperationalAlert.id)).filter(
        OperationalAlert.hospital_id == tenant, OperationalAlert.status == "open"
    ).scalar() or 0
    critical_alerts = db.query(func.count(OperationalAlert.id)).filter(
        OperationalAlert.hospital_id == tenant, OperationalAlert.status == "open",
        OperationalAlert.severity == "critical",
    ).scalar() or 0
    finance_query = db.query(FinanceTransaction).filter(
        FinanceTransaction.hospital_id == tenant,
        FinanceTransaction.status == "paid",
        FinanceTransaction.paid_at.is_not(None),
    )
    if date_from:
        period_start = datetime.combine(date_from, time.min, tzinfo=UTC)
        finance_query = finance_query.filter(FinanceTransaction.paid_at >= period_start)
    if date_to:
        period_end_exclusive = datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=UTC)
        finance_query = finance_query.filter(FinanceTransaction.paid_at < period_end_exclusive)
    finance_rows = finance_query.all()
    revenue = sum((item.amount for item in finance_rows if item.kind == "income"), Decimal("0"))
    expenses = sum((item.amount for item in finance_rows if item.kind == "expense"), Decimal("0"))
    return {
        "hospital_id": tenant,
        "period": {"from": date_from, "to": date_to},
        "equipment": {"active_total": equipment_total, "in_maintenance": equipment_in_maintenance},
        "maintenance": {"overdue_or_due": maintenance_due},
        "alerts": {"open": open_alerts, "critical_open": critical_alerts},
        "finance": {"paid_revenue": revenue, "paid_expenses": expenses, "balance": revenue - expenses},
        "generated_at": datetime.now(UTC),
    }
