# mypy: disable-error-code="no-untyped-def,arg-type,assignment,union-attr,attr-defined"
# SQLAlchemy 1.x Column declarations in these legacy-compatible models are not Mapped-typed.
"""BE-40..47 laboratory APIs. All queries are tenant-scoped and sensitive changes audited."""
from __future__ import annotations

import secrets
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.legacy.auth.deps import current_hospital
from app.legacy.auth.rbac import Role, require_roles
from app.legacy.errors import ApiError, not_found
from app.legacy.infra.sqlalchemy.models.models import Patient, Professional, User
from app.modules.audit import record_audit
from app.modules.lab_models import (
    LabExam, LabPayer, LabPrice, LabPanel, LabSupport, LabOrder,
    LabCollectionAppointment, LabSpecimen, LabSpecimenEvent,
)
from app.modules.lab_integration_models import LabCollectionHistory, LabPanelPrice

router = APIRouter()
LAB_ROLES = (Role.ADMIN.value, Role.GESTOR.value, Role.MEDICO.value, Role.ENFERMEIRO.value, Role.RECEPCIONISTA.value, Role.TECNICO_LAB.value)
MANAGERS = (Role.ADMIN.value, Role.GESTOR.value)


def _audit(db: Session, tenant: int, user: User, request: Request, action: str, kind: str, rid: int, metadata: dict | None = None) -> None:
    record_audit(db, hospital_id=tenant, actor_user_id=user.id, action=action, resource_type=kind, resource_id=rid, after_data=metadata, request=request)


def _exam(db: Session, tenant: int, exam_id: int, active: bool = True) -> LabExam:
    q = db.query(LabExam).filter_by(id=exam_id, hospital_id=tenant)
    if active:
        q = q.filter_by(active=True)
    row = q.first()
    if row is None:
        raise not_found("Exame")
    return row


def _order(db: Session, tenant: int, order_id: int) -> LabOrder:
    row = db.query(LabOrder).filter_by(id=order_id, hospital_id=tenant).first()
    if row is None:
        raise not_found("Pedido de exame")
    return row


def _specimen(db: Session, tenant: int, specimen_id: int) -> LabSpecimen:
    row = db.query(LabSpecimen).filter_by(id=specimen_id, hospital_id=tenant).first()
    if row is None:
        raise not_found("Amostra")
    return row


def _event(db: Session, tenant: int, user: User, specimen: LabSpecimen, event: str, request: Request, reason: str | None = None, destination: str | None = None, metadata: dict | None = None) -> LabSpecimenEvent:
    row = LabSpecimenEvent(hospital_id=tenant, specimen_id=specimen.id, event_type=event, from_location=specimen.location, to_location=destination or specimen.location, reason=reason, metadata_json=metadata or {}, actor_user_id=user.id)
    if destination:
        specimen.location = destination
    db.add(row)
    db.flush()
    _audit(db, tenant, user, request, "lab.specimen." + event, "lab_specimen", specimen.id, {"event_id": row.id, "status": specimen.status})
    return row


class ExamCreate(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=2, max_length=180)
    area: str = Field(min_length=2, max_length=100)
    specimen_type: str = Field(min_length=2, max_length=80)
    reference_ranges: list[dict] = Field(default_factory=list)
    preparation: str | None = None


class ExamUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=180)
    area: str | None = Field(default=None, max_length=100)
    specimen_type: str | None = Field(default=None, max_length=80)
    reference_ranges: list[dict] | None = None
    preparation: str | None = None
    active: bool | None = None


class PayerCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)


class PriceCreate(BaseModel):
    payer_id: int
    exam_id: int
    price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    valid_from: date
    valid_until: date | None = None


class PanelCreate(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=2, max_length=160)
    exam_ids: list[int] = Field(min_length=1)


class SupportCreate(BaseModel):
    name: str = Field(min_length=2, max_length=180)
    contact: str | None = None


class OrderCreate(BaseModel):
    patient_id: int
    requester_professional_id: int
    exam_ids: list[int] = Field(min_length=1)
    payer_id: int | None = None
    priority: Literal["normal", "urgent", "emergency"] = "normal"


class AuthorizationUpdate(BaseModel):
    status: Literal["pending", "authorized", "denied", "not_required"]
    reference: str | None = Field(default=None, max_length=120)
    failure_reason: str | None = Field(default=None, max_length=500)


class CollectionCreate(BaseModel):
    scheduled_at: datetime


class CollectionChange(BaseModel):
    scheduled_at: datetime
    reason: str = Field(min_length=3, max_length=500)


class SpecimenCreate(BaseModel):
    specimen_type: str = Field(min_length=2, max_length=80)
    barcode: str | None = Field(default=None, min_length=4, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")
    location: str | None = Field(default="coleta", max_length=160)


class ReasonBody(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class TransportBody(BaseModel):
    destination: str = Field(min_length=2, max_length=160)
    carrier_reference: str | None = Field(default=None, max_length=120)


class SupportSend(BaseModel):
    support_lab_id: int
    sent_at: datetime | None = None


class SupportResult(BaseModel):
    result_reference: str = Field(min_length=1, max_length=180)
    returned_at: datetime | None = None


@router.get("/lab/exams")
def list_exams(q: str | None = None, area: str | None = None, active: bool = True, limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0), tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*LAB_ROLES))):
    query = db.query(LabExam).filter_by(hospital_id=tenant, active=active)
    if q:
        query = query.filter(LabExam.name.ilike(f"%{q.strip()}%") | LabExam.code.ilike(f"%{q.strip()}%"))
    if area:
        query = query.filter(LabExam.area == area)
    return {"items": query.order_by(LabExam.name).offset(offset).limit(limit).all(), "limit": limit, "offset": offset}


@router.post("/lab/exams", status_code=201)
def create_exam(body: ExamCreate, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    if db.query(LabExam).filter_by(hospital_id=tenant, code=body.code).first():
        raise ApiError(409, "CONFLICT", "Código de exame já cadastrado")
    row = LabExam(hospital_id=tenant, created_by=user.id, **body.model_dump())
    db.add(row)
    db.flush()
    _audit(db, tenant, user, request, "lab.exam.created", "lab_exam", row.id, {"code": row.code, "version": row.version})
    db.commit()
    db.refresh(row)
    return row


@router.patch("/lab/exams/{exam_id}")
def update_exam(exam_id: int, body: ExamUpdate, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    row = _exam(db, tenant, exam_id, active=False)
    changes = body.model_dump(exclude_unset=True)
    if any(k in changes for k in ("reference_ranges", "preparation")):
        row.version += 1
    for key, value in changes.items():
        setattr(row, key, value)
    row.updated_at = datetime.now(UTC)
    _audit(db, tenant, user, request, "lab.exam.updated", "lab_exam", row.id, {"changed_fields": sorted(changes), "version": row.version})
    db.commit()
    db.refresh(row)
    return row


@router.post("/lab/payers", status_code=201)
def create_payer(body: PayerCreate, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    row = LabPayer(hospital_id=tenant, name=body.name.strip())
    db.add(row)
    db.flush()
    _audit(db, tenant, user, request, "lab.payer.created", "lab_payer", row.id)
    db.commit()
    db.refresh(row)
    return row


@router.post("/lab/prices", status_code=201)
def create_price(body: PriceCreate, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    if body.valid_until and body.valid_until < body.valid_from:
        raise ApiError(422, "VALIDATION_ERROR", "Vigência final anterior à inicial")
    _exam(db, tenant, body.exam_id)
    payer = db.query(LabPayer).filter_by(id=body.payer_id, hospital_id=tenant, active=True).first()
    if payer is None:
        raise not_found("Convênio")
    overlap = db.query(LabPrice).filter(LabPrice.hospital_id == tenant, LabPrice.payer_id == body.payer_id, LabPrice.exam_id == body.exam_id, LabPrice.active.is_(True), LabPrice.valid_from <= (body.valid_until or date.max), (LabPrice.valid_until.is_(None)) | (LabPrice.valid_until >= body.valid_from)).first()
    if overlap:
        raise ApiError(409, "CONFLICT", "Já existe preço com vigência sobreposta")
    row = LabPrice(hospital_id=tenant, created_by=user.id, **body.model_dump())
    db.add(row)
    db.flush()
    _audit(db, tenant, user, request, "lab.price.created", "lab_price", row.id)
    db.commit()
    db.refresh(row)
    return row


@router.post("/lab/panels", status_code=201)
def create_panel(body: PanelCreate, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    if len(set(body.exam_ids)) != len(body.exam_ids):
        raise ApiError(422, "VALIDATION_ERROR", "Exames duplicados no pacote")
    for exam_id in body.exam_ids:
        _exam(db, tenant, exam_id)
    row = LabPanel(hospital_id=tenant, code=body.code, name=body.name, exam_ids=body.exam_ids)
    db.add(row)
    db.flush()
    _audit(db, tenant, user, request, "lab.panel.created", "lab_panel", row.id)
    db.commit()
    db.refresh(row)
    return row


@router.post("/lab/support-labs", status_code=201)
def create_support_lab(body: SupportCreate, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    row = LabSupport(hospital_id=tenant, **body.model_dump())
    db.add(row)
    db.flush()
    _audit(db, tenant, user, request, "lab.support.created", "lab_support", row.id)
    db.commit()
    db.refresh(row)
    return row


@router.post("/lab/orders", status_code=201)
def create_order(body: OrderCreate, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*LAB_ROLES))):
    patient = db.query(Patient).filter_by(id=body.patient_id, hospital_id=tenant, active=True).first()
    professional = db.query(Professional).filter_by(id=body.requester_professional_id, hospital_id=tenant, active=True).first()
    if patient is None:
        raise not_found("Paciente")
    if professional is None:
        raise not_found("Profissional solicitante")
    expanded: list[int] = []
    panel_ids: list[int] = []
    for item_id in body.exam_ids:
        panel = db.query(LabPanel).filter_by(id=item_id, hospital_id=tenant, active=True).first()
        if panel:
            panel_ids.append(panel.id)
            expanded.extend(panel.exam_ids or [])
        else:
            _exam(db, tenant, item_id)
            expanded.append(item_id)
    if not expanded or len(set(expanded)) != len(expanded):
        raise ApiError(422, "VALIDATION_ERROR", "Pedido contém exames duplicados ou inválidos")
    payer = None
    if body.payer_id:
        payer = db.query(LabPayer).filter_by(id=body.payer_id, hospital_id=tenant, active=True).first()
        if payer is None:
            raise not_found("Convênio")
    total = Decimal("0")
    if payer:
        today = date.today()
        panel_exam_ids: set[int] = set()
        for panel_id in panel_ids:
            panel_price = db.query(LabPanelPrice).filter(
                LabPanelPrice.hospital_id == tenant, LabPanelPrice.payer_id == payer.id,
                LabPanelPrice.panel_id == panel_id, LabPanelPrice.active.is_(True),
                LabPanelPrice.valid_from <= today,
                (LabPanelPrice.valid_until.is_(None)) | (LabPanelPrice.valid_until >= today),
            ).order_by(LabPanelPrice.valid_from.desc()).first()
            if panel_price:
                panel = db.query(LabPanel).filter_by(id=panel_id, hospital_id=tenant).first()
                panel_exam_ids.update(panel.exam_ids or [])
                total += panel_price.price
        for exam_id in expanded:
            if exam_id in panel_exam_ids:
                continue
            price = db.query(LabPrice).filter(LabPrice.hospital_id == tenant, LabPrice.payer_id == payer.id, LabPrice.exam_id == exam_id, LabPrice.active.is_(True), LabPrice.valid_from <= today, (LabPrice.valid_until.is_(None)) | (LabPrice.valid_until >= today)).order_by(LabPrice.valid_from.desc()).first()
            if price is None:
                raise ApiError(409, "PRICE_NOT_FOUND", f"Preço vigente não cadastrado para exame {exam_id}")
            total += price.price
    row = LabOrder(hospital_id=tenant, patient_id=patient.id, requester_professional_id=professional.id, payer_id=payer.id if payer else None, priority=body.priority, authorization_status="pending" if payer else "not_required", exam_ids=expanded, panel_ids=panel_ids, total_price=total if payer else None, created_by=user.id)
    db.add(row)
    db.flush()
    _audit(db, tenant, user, request, "lab.order.created", "lab_order", row.id, {"priority": row.priority, "exam_count": len(expanded)})
    db.commit()
    db.refresh(row)
    return row


@router.patch("/lab/orders/{order_id}/authorization")
def update_authorization(order_id: int, body: AuthorizationUpdate, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    row = _order(db, tenant, order_id)
    row.authorization_status = body.status
    row.authorization_reference = body.reference
    if body.status == "denied":
        row.status = "cancelled"
    _audit(db, tenant, user, request, "lab.order.authorization_updated", "lab_order", row.id, {"authorization_status": body.status, "has_reference": bool(body.reference), "failure_reason": body.failure_reason})
    db.commit()
    db.refresh(row)
    return row


@router.get("/lab/orders/queue")
def order_queue(tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*LAB_ROLES))):
    from sqlalchemy import case
    return db.query(LabOrder).filter(LabOrder.hospital_id == tenant, LabOrder.status.notin_(("completed", "cancelled"))).order_by(case((LabOrder.priority == "emergency", 0), (LabOrder.priority == "urgent", 1), else_=2), LabOrder.created_at).all()


@router.post("/lab/orders/{order_id}/appointments", status_code=201)
def schedule_collection(order_id: int, body: CollectionCreate, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*LAB_ROLES))):
    order = _order(db, tenant, order_id)
    if order.authorization_status in ("pending", "denied"):
        raise ApiError(409, "AUTHORIZATION_REQUIRED", "Pedido sem autorização válida")
    existing = db.query(LabCollectionAppointment).filter_by(
        hospital_id=tenant, order_id=order.id, status="scheduled"
    ).first()
    if existing:
        raise ApiError(409, "COLLECTION_ALREADY_SCHEDULED", "Pedido já possui coleta agendada; utilize a remarcação")
    row = LabCollectionAppointment(hospital_id=tenant, order_id=order.id, scheduled_at=body.scheduled_at, created_by=user.id)
    order.status = "scheduled"
    db.add(row)
    db.flush()
    db.add(LabCollectionHistory(
        hospital_id=tenant, appointment_id=row.id, event_type="scheduled",
        new_scheduled_at=body.scheduled_at, actor_user_id=user.id,
    ))
    _audit(db, tenant, user, request, "lab.collection.scheduled", "lab_collection_appointment", row.id)
    db.commit()
    db.refresh(row)
    return row


@router.patch("/lab/appointments/{appointment_id}")
def change_collection(appointment_id: int, body: CollectionChange, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*LAB_ROLES))):
    row = db.query(LabCollectionAppointment).filter_by(id=appointment_id, hospital_id=tenant, status="scheduled").first()
    if row is None:
        raise not_found("Agendamento ativo")
    conflict = db.query(LabCollectionAppointment).filter(
        LabCollectionAppointment.hospital_id == tenant,
        LabCollectionAppointment.order_id == row.order_id,
        LabCollectionAppointment.status == "scheduled",
        LabCollectionAppointment.id != row.id,
    ).first()
    if conflict:
        raise ApiError(409, "COLLECTION_ALREADY_SCHEDULED", "Já existe outro agendamento ativo para este pedido")
    previous_scheduled_at = row.scheduled_at
    row.scheduled_at = body.scheduled_at
    row.change_reason = body.reason
    db.add(LabCollectionHistory(
        hospital_id=tenant, appointment_id=row.id, event_type="rescheduled",
        previous_scheduled_at=previous_scheduled_at, new_scheduled_at=body.scheduled_at,
        reason=body.reason, actor_user_id=user.id,
    ))
    _audit(db, tenant, user, request, "lab.collection.rescheduled", "lab_collection_appointment", row.id,
           {"previous_scheduled_at": str(previous_scheduled_at), "new_scheduled_at": str(body.scheduled_at), "reason": body.reason})
    db.commit()
    db.refresh(row)
    return row


@router.delete("/lab/appointments/{appointment_id}")
def cancel_collection(appointment_id: int, body: ReasonBody, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*LAB_ROLES))):
    row = db.query(LabCollectionAppointment).filter_by(id=appointment_id, hospital_id=tenant, status="scheduled").first()
    if row is None:
        raise not_found("Agendamento ativo")
    previous_scheduled_at = row.scheduled_at
    row.status = "cancelled"
    row.change_reason = body.reason
    db.add(LabCollectionHistory(
        hospital_id=tenant, appointment_id=row.id, event_type="cancelled",
        previous_scheduled_at=previous_scheduled_at, reason=body.reason, actor_user_id=user.id,
    ))
    _audit(db, tenant, user, request, "lab.collection.cancelled", "lab_collection_appointment", row.id,
           {"previous_scheduled_at": str(previous_scheduled_at), "reason": body.reason})
    db.commit()
    return {"status": row.status, "id": row.id}


@router.get("/lab/appointments/{appointment_id}/history")
def collection_history(appointment_id: int, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*LAB_ROLES))):
    appointment = db.query(LabCollectionAppointment).filter_by(id=appointment_id, hospital_id=tenant).first()
    if appointment is None:
        raise not_found("Agendamento")
    return db.query(LabCollectionHistory).filter_by(
        hospital_id=tenant, appointment_id=appointment_id
    ).order_by(LabCollectionHistory.created_at.asc(), LabCollectionHistory.id.asc()).all()


@router.post("/lab/orders/{order_id}/specimens", status_code=201)
def collect_specimen(order_id: int, body: SpecimenCreate, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*LAB_ROLES))):
    order = _order(db, tenant, order_id)
    if order.status in ("cancelled", "completed"):
        raise ApiError(409, "INVALID_ORDER_STATE", "Pedido não aceita coleta")
    barcode = body.barcode or ("GC" + secrets.token_hex(10).upper())
    if db.query(LabSpecimen).filter_by(hospital_id=tenant, barcode=barcode).first():
        raise ApiError(409, "DUPLICATE_BARCODE", "Código de barras já utilizado")
    row = LabSpecimen(hospital_id=tenant, order_id=order.id, barcode=barcode, specimen_type=body.specimen_type, location=body.location, collected_by=user.id)
    db.add(row)
    db.flush()
    order.status = "collected"
    _event(db, tenant, user, row, "collected", request, destination=body.location, metadata={"barcode": barcode})
    db.commit()
    db.refresh(row)
    return row


@router.get("/lab/specimens/scan/{barcode}")
def scan_specimen(barcode: str, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*LAB_ROLES))):
    row = db.query(LabSpecimen).filter_by(hospital_id=tenant, barcode=barcode).first()
    if row is None:
        raise not_found("Código de barras")
    latest = db.query(LabSpecimenEvent).filter_by(hospital_id=tenant, specimen_id=row.id).order_by(LabSpecimenEvent.created_at.desc()).first()
    return {"specimen": row, "current_location": row.location, "current_status": row.status, "last_event": latest}


@router.post("/lab/specimens/{specimen_id}/receive")
def receive_specimen(specimen_id: int, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*LAB_ROLES))):
    row = _specimen(db, tenant, specimen_id)
    if row.status not in ("collected", "in_transit"):
        raise ApiError(409, "INVALID_SPECIMEN_STATE", "Amostra não pode ser recebida neste estado")
    row.status = "received"
    row.received_at = datetime.now(UTC)
    _event(db, tenant, user, row, "received", request, destination="triagem")
    db.commit()
    db.refresh(row)
    return row


@router.post("/lab/specimens/{specimen_id}/transport")
def transport_specimen(specimen_id: int, body: TransportBody, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*LAB_ROLES))):
    row = _specimen(db, tenant, specimen_id)
    if row.status not in ("collected", "received", "processing"):
        raise ApiError(409, "INVALID_SPECIMEN_STATE", "Amostra não pode ser transportada neste estado")
    row.status = "in_transit"
    _event(db, tenant, user, row, "transported", request, destination=body.destination, metadata={"carrier_reference": body.carrier_reference})
    db.commit()
    db.refresh(row)
    return row


@router.post("/lab/specimens/{specimen_id}/recollect")
def recollect_specimen(specimen_id: int, body: ReasonBody, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*LAB_ROLES))):
    row = _specimen(db, tenant, specimen_id)
    if row.status in ("disposed", "rejected"):
        raise ApiError(409, "INVALID_SPECIMEN_STATE", "Amostra encerrada")
    row.status = "recollect_required"
    _event(db, tenant, user, row, "recollection_requested", request, reason=body.reason)
    db.commit()
    db.refresh(row)
    return row


@router.post("/lab/specimens/{specimen_id}/dispose")
def dispose_specimen(specimen_id: int, body: ReasonBody, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    raise ApiError(409, "CONTROLLED_DISPOSAL_REQUIRED", "Utilize o fluxo de descarte controlado para validar retenção e autorização")


@router.post("/lab/orders/{order_id}/send-to-support")
def send_to_support_lab(order_id: int, body: SupportSend, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*LAB_ROLES))):
    raise ApiError(409, "PERSISTENT_REFERRAL_REQUIRED", "Utilize o fluxo persistente de encaminhamento em /lab/orders/{order_id}/support-referrals")


@router.post("/lab/orders/{order_id}/support-result")
def receive_support_result(order_id: int, body: SupportResult, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*LAB_ROLES))):
    raise ApiError(409, "PERSISTENT_REFERRAL_REQUIRED", "Registre o resultado no encaminhamento persistente do laboratório de apoio")


@router.get("/lab/specimens/{specimen_id}/history")
def specimen_history(specimen_id: int, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*LAB_ROLES))):
    _specimen(db, tenant, specimen_id)
    return db.query(LabSpecimenEvent).filter_by(hospital_id=tenant, specimen_id=specimen_id).order_by(LabSpecimenEvent.created_at.asc()).all()
