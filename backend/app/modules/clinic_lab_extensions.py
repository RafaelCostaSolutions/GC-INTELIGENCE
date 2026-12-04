# mypy: disable-error-code="arg-type,assignment,attr-defined,no-untyped-def,union-attr,var-annotated"
"""BE-32..BE-60 clinic and laboratory extension APIs.

The AI endpoint is intentionally evidence-based and rule-driven: it does not claim
to run a trained predictive model or execute operational actions.
"""
from __future__ import annotations

import hashlib
from datetime import date, datetime, timedelta, timezone
import hmac
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db
from app.legacy.auth.deps import current_hospital
from app.legacy.auth.rbac import Role, require_roles
from app.legacy.errors import ApiError, not_found
from app.legacy.infra.sqlalchemy.models.models import Patient, Professional, User
from app.modules.audit import record_audit
from app.modules.clinical_models import Appointment, CommunicationConsent, Room
from app.modules.lab_models import LabExam, LabOrder
from app.modules.operations_models import Equipment
from app.modules.clinic_lab_extensions_models import (
    TherapeuticGoal, VaccinationRecord, OutpatientProcedure, SterilizationBatch,
    CleaningRecord, ProfessionalShift, ProfessionalPayout, LabResultRecord,
    InpatientResultLink, LabReportVersion, LabResultDelivery, QualityControlRun,
    InventoryItem, InventoryMovement, InventoryRecipe, ConsumptionDiscrepancy,
    LabFinanceEntry, ClinicClaim, ClinicReceivable, ClinicResourceSuggestion,
)

router = APIRouter(tags=["clinic-lab-extensions"])
MANAGERS = (Role.ADMIN.value, Role.GESTOR.value)
CLINICAL = MANAGERS + (Role.MEDICO.value, Role.ENFERMEIRO.value, Role.RECEPCIONISTA.value)
LAB = CLINICAL + (Role.TECNICO_LAB.value,)


def audit(db: Session, tenant: int, user: User, request: Request, action: str, kind: str, rid: int, data: dict | None = None) -> None:
    record_audit(db, hospital_id=tenant, actor_user_id=user.id, action=action,
                 resource_type=kind, resource_id=rid, after_data=data, request=request)


def patient(db: Session, tenant: int, patient_id: int) -> Patient:
    row = db.query(Patient).filter_by(id=patient_id, hospital_id=tenant, active=True).first()
    if row is None:
        raise not_found("Paciente")
    return row


def professional(db: Session, tenant: int, professional_id: int) -> Professional:
    row = db.query(Professional).filter_by(id=professional_id, hospital_id=tenant, active=True).first()
    if row is None:
        raise not_found("Profissional")
    return row


def lab_result(db: Session, tenant: int, result_id: int) -> LabResultRecord:
    row = db.query(LabResultRecord).filter_by(id=result_id, hospital_id=tenant).first()
    if row is None:
        raise not_found("Resultado")
    return row


def item(db: Session, tenant: int, item_id: int) -> InventoryItem:
    row = db.query(InventoryItem).filter_by(id=item_id, hospital_id=tenant, active=True).first()
    if row is None:
        raise not_found("Insumo")
    return row


def save(db: Session, row, tenant: int, user: User, request: Request, action: str, kind: str, metadata: dict | None = None):
    db.add(row)
    db.flush()
    audit(db, tenant, user, request, action, kind, row.id, metadata)
    db.commit()
    db.refresh(row)
    return row


class GoalIn(BaseModel):
    patient_id: int
    title: str = Field(min_length=2, max_length=180)
    metric: str = Field(min_length=1, max_length=80)
    target_value: Decimal
    current_value: Decimal | None = None
    due_date: date | None = None


class VaccinationIn(BaseModel):
    patient_id: int
    vaccine: str = Field(min_length=2, max_length=160)
    dose: str = Field(min_length=1, max_length=60)
    administered_at: date
    next_due_at: date | None = None
    batch: str | None = Field(default=None, max_length=100)


class ProcedureIn(BaseModel):
    patient_id: int
    professional_id: int
    room_id: int
    equipment_id: int | None = None
    title: str = Field(min_length=2, max_length=180)
    starts_at: datetime
    ends_at: datetime


class SterilizationIn(BaseModel):
    batch_code: str = Field(min_length=2, max_length=100)
    cycle_reference: str = Field(min_length=2, max_length=100)
    processed_at: datetime
    expires_at: datetime
    status: Literal["pending", "approved", "rejected"] = "pending"


class CleaningIn(BaseModel):
    room_id: int
    cleaned_at: datetime
    status: Literal["approved", "rejected", "pending"]
    checklist: dict = Field(default_factory=dict)


class ShiftIn(BaseModel):
    professional_id: int
    starts_at: datetime
    ends_at: datetime


class PayoutIn(BaseModel):
    professional_id: int
    period_start: date
    period_end: date
    contract_model: Literal["fixed", "percentage", "per_visit"]
    fixed_amount: Decimal = Decimal("0")
    percentage: Decimal = Field(default=Decimal("0"), ge=0, le=100)
    visit_count: int = Field(default=0, ge=0)
    per_visit_amount: Decimal = Field(default=Decimal("0"), ge=0)
    gross_revenue: Decimal = Field(default=Decimal("0"), ge=0)
    fixed_amount: Decimal = Field(default=Decimal("0"), ge=0)


class ResultIn(BaseModel):
    order_id: int
    patient_id: int
    exam_id: int
    analyte: str = Field(min_length=1, max_length=160)
    value: str = Field(min_length=1, max_length=180)
    unit: str | None = None
    reference_range: str | None = None
    critical: bool = False


class InpatientLinkIn(BaseModel):
    bed: str = Field(min_length=1, max_length=40)
    unit: str = Field(min_length=1, max_length=120)


class ReportIn(BaseModel):
    content: str = Field(min_length=10, max_length=100000)
    second_copy: bool = False


class DeliveryIn(BaseModel):
    channel: Literal["portal", "whatsapp", "email", "print"]
    destination: str | None = Field(default=None, max_length=180)


class QualityControlIn(BaseModel):
    reagent_lot: str = Field(min_length=1, max_length=100)
    control_name: str = Field(min_length=1, max_length=160)
    measured_value: Decimal
    lower_limit: Decimal
    upper_limit: Decimal


class InventoryItemIn(BaseModel):
    sku: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=2, max_length=180)
    category: Literal["clinic_supply", "lab_reagent", "other"]
    unit: str = Field(min_length=1, max_length=30)
    lot: str = Field(min_length=1, max_length=100)
    expires_at: date | None = None
    opening_quantity: Decimal = Field(default=Decimal("0"), ge=0)
    minimum_quantity: Decimal = Field(default=Decimal("0"), ge=0)
    unit_cost: Decimal = Field(default=Decimal("0"), ge=0)


class MovementIn(BaseModel):
    item_id: int
    movement_type: Literal["in", "out", "adjustment", "loss"]
    quantity: Decimal = Field(gt=0)
    reference_type: str | None = Field(default=None, max_length=40)
    reference_id: int | None = None
    notes: str | None = Field(default=None, max_length=500)


class RecipeIn(BaseModel):
    exam_id: int
    item_id: int
    expected_quantity: Decimal = Field(gt=0)


class PeriodIn(BaseModel):
    period_start: date
    period_end: date


class LabFinanceIn(BaseModel):
    order_id: int
    exam_id: int
    revenue: Decimal = Field(ge=0)
    direct_cost: Decimal = Field(ge=0)
    performed_on: date
    source_reference: str | None = Field(default=None, max_length=120)


class ClaimIn(BaseModel):
    payer_name: str = Field(min_length=2, max_length=180)
    reference: str = Field(min_length=1, max_length=120)
    amount: Decimal = Field(gt=0)
    status: Literal["submitted", "denied", "approved", "paid"] = "submitted"
    denial_reason: str | None = Field(default=None, max_length=500)
    appeal_status: Literal["not_applicable", "pending", "in_progress", "accepted", "rejected"] = "not_applicable"


class ReceivableIn(BaseModel):
    payer_name: str = Field(min_length=2, max_length=180)
    patient_id: int | None = None
    reference: str = Field(min_length=1, max_length=120)
    amount: Decimal = Field(gt=0)
    due_date: date


# BE-32 — therapeutic goals and vaccination history
@router.post("/clinic/therapeutic-goals", status_code=201)
def create_goal(body: GoalIn, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*CLINICAL))):
    patient(db, tenant, body.patient_id)
    row = TherapeuticGoal(hospital_id=tenant, created_by=user.id, **body.model_dump())
    return save(db, row, tenant, user, request, "clinic.goal.created", "therapeutic_goal", {"metric": body.metric})


@router.get("/clinic/therapeutic-goals")
def list_goals(patient_id: int | None = None, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*CLINICAL))):
    q = db.query(TherapeuticGoal).filter_by(hospital_id=tenant)
    if patient_id:
        q = q.filter_by(patient_id=patient_id)
    return q.order_by(TherapeuticGoal.due_date).all()


@router.post("/clinic/vaccinations", status_code=201)
def add_vaccination(body: VaccinationIn, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*CLINICAL))):
    patient(db, tenant, body.patient_id)
    return save(db, VaccinationRecord(hospital_id=tenant, recorded_by=user.id, **body.model_dump()), tenant, user, request, "clinic.vaccination.recorded", "vaccination_record", {"vaccine": body.vaccine})


@router.get("/clinic/vaccinations")
def list_vaccinations(patient_id: int, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*CLINICAL))):
    patient(db, tenant, patient_id)
    return db.query(VaccinationRecord).filter_by(hospital_id=tenant, patient_id=patient_id).order_by(VaccinationRecord.administered_at.desc()).all()


# BE-33 — room/equipment reservation with overlap protection
@router.post("/clinic/procedures", status_code=201)
def book_procedure(body: ProcedureIn, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*CLINICAL))):
    patient(db, tenant, body.patient_id)
    professional(db, tenant, body.professional_id)
    room = db.query(Room).filter_by(id=body.room_id, hospital_id=tenant, active=True).first()
    if room is None:
        raise not_found("Sala")
    if body.ends_at <= body.starts_at:
        raise ApiError(422, "VALIDATION_ERROR", "O término deve ser posterior ao início")
    if body.equipment_id:
        equipment = db.query(Equipment).filter_by(id=body.equipment_id, hospital_id=tenant, active=1, status="active").first()
        if equipment is None:
            raise not_found("Equipamento disponível")
    resource_conflicts = [
        OutpatientProcedure.room_id == body.room_id,
        OutpatientProcedure.professional_id == body.professional_id,
    ]
    if body.equipment_id is not None:
        resource_conflicts.append(OutpatientProcedure.equipment_id == body.equipment_id)
    conflict = db.query(OutpatientProcedure).filter(
        OutpatientProcedure.hospital_id == tenant,
        OutpatientProcedure.status.in_(("scheduled", "in_progress")),
        OutpatientProcedure.starts_at < body.ends_at,
        OutpatientProcedure.ends_at > body.starts_at,
        or_(*resource_conflicts),
    ).first()
    if conflict:
        raise ApiError(409, "RESOURCE_CONFLICT", "Sala, profissional ou equipamento já reservado no período")
    row = OutpatientProcedure(hospital_id=tenant, created_by=user.id, **body.model_dump())
    return save(db, row, tenant, user, request, "clinic.procedure.scheduled", "outpatient_procedure", {"room_id": body.room_id, "equipment_id": body.equipment_id})


@router.post("/clinic/procedures/{procedure_id}/cancel")
def cancel_procedure(procedure_id: int, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    row = db.query(OutpatientProcedure).filter_by(id=procedure_id, hospital_id=tenant).first()
    if row is None:
        raise not_found("Procedimento")
    if row.status == "completed":
        raise ApiError(409, "INVALID_STATE", "Procedimento concluído não pode ser cancelado")
    row.status = "cancelled"
    audit(db, tenant, user, request, "clinic.procedure.cancelled", "outpatient_procedure", row.id)
    db.commit()
    db.refresh(row)
    return row


# BE-34 — sterilization and cleaning traceability
@router.post("/clinic/sterilization/batches", status_code=201)
def create_sterilization(body: SterilizationIn, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    if body.expires_at <= body.processed_at:
        raise ApiError(422, "VALIDATION_ERROR", "Validade deve ser posterior ao ciclo")
    row = SterilizationBatch(hospital_id=tenant, created_by=user.id, **body.model_dump())
    return save(db, row, tenant, user, request, "clinic.sterilization.created", "sterilization_batch", {"batch_code": body.batch_code})


@router.post("/clinic/sterilization/batches/{batch_id}/validate")
def validate_sterilization(batch_id: int, approved: bool, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    row = db.query(SterilizationBatch).filter_by(id=batch_id, hospital_id=tenant).first()
    if row is None:
        raise not_found("Lote de esterilização")
    row.status = "approved" if approved else "rejected"
    row.validated_by = user.id
    audit(db, tenant, user, request, "clinic.sterilization.validated", "sterilization_batch", row.id, {"status": row.status})
    db.commit()
    db.refresh(row)
    return row


@router.post("/clinic/cleaning-records", status_code=201)
def record_cleaning(body: CleaningIn, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*CLINICAL))):
    if db.query(Room).filter_by(id=body.room_id, hospital_id=tenant).first() is None:
        raise not_found("Sala")
    return save(db, CleaningRecord(hospital_id=tenant, performed_by=user.id, **body.model_dump()), tenant, user, request, "clinic.cleaning.recorded", "cleaning_record", {"room_id": body.room_id, "status": body.status})


# BE-36 — shifts and reproducible payout calculations
@router.post("/clinic/professional-shifts", status_code=201)
def create_shift(body: ShiftIn, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    professional(db, tenant, body.professional_id)
    if body.ends_at <= body.starts_at:
        raise ApiError(422, "VALIDATION_ERROR", "Escala inválida")
    overlap = db.query(ProfessionalShift).filter(ProfessionalShift.hospital_id == tenant, ProfessionalShift.professional_id == body.professional_id, ProfessionalShift.status == "scheduled", ProfessionalShift.starts_at < body.ends_at, ProfessionalShift.ends_at > body.starts_at).first()
    if overlap:
        raise ApiError(409, "SHIFT_CONFLICT", "Já existe escala sobreposta para o profissional")
    return save(db, ProfessionalShift(hospital_id=tenant, created_by=user.id, **body.model_dump()), tenant, user, request, "clinic.shift.created", "professional_shift", {"professional_id": body.professional_id})


@router.get("/clinic/professional-productivity")
def professional_productivity(professional_id: int, date_from: date, date_to: date, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    professional(db, tenant, professional_id)
    if date_to < date_from:
        raise ApiError(422, "INVALID_PERIOD", "Período inválido")
    start = datetime.combine(date_from, datetime.min.time())
    end = datetime.combine(date_to + timedelta(days=1), datetime.min.time())
    completed = db.query(Appointment).filter(
        Appointment.hospital_id == tenant,
        Appointment.professional_id == professional_id,
        Appointment.status == "completed",
        Appointment.scheduled_at >= start,
        Appointment.scheduled_at < end,
    ).count()
    return {"professional_id": professional_id, "period": {"from": date_from, "to": date_to}, "completed_appointments": completed, "source": "appointments", "targets_configured": False}


@router.post("/clinic/professional-payouts", status_code=201)
def calculate_payout(body: PayoutIn, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    professional(db, tenant, body.professional_id)
    if body.period_end < body.period_start:
        raise ApiError(422, "VALIDATION_ERROR", "Período inválido")
    if body.contract_model == "fixed":
        amount = body.fixed_amount
    elif body.contract_model == "percentage":
        if body.percentage > 100:
            raise ApiError(422, "VALIDATION_ERROR", "Percentual não pode exceder 100")
        amount = body.gross_revenue * body.percentage / Decimal("100")
    else:
        amount = Decimal(body.visit_count) * body.per_visit_amount
    row = ProfessionalPayout(hospital_id=tenant, created_by=user.id, calculated_amount=amount, **body.model_dump())
    return save(db, row, tenant, user, request, "clinic.payout.calculated", "professional_payout", {"contract_model": body.contract_model, "calculated_amount": str(amount)})


# BE-48 and BE-50 — results, inpatient bed/unit context and validation
@router.post("/lab/results", status_code=201)
def create_lab_result(body: ResultIn, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*LAB))):
    patient(db, tenant, body.patient_id)
    order = db.query(LabOrder).filter_by(id=body.order_id, hospital_id=tenant).first()
    exam = db.query(LabExam).filter_by(id=body.exam_id, hospital_id=tenant, active=True).first()
    if order is None or exam is None or order.patient_id != body.patient_id or body.exam_id not in (order.exam_ids or []):
        raise ApiError(422, "INVALID_REFERENCE", "Pedido, paciente ou exame não pertencem à instituição ou não correspondem")
    row = LabResultRecord(hospital_id=tenant, created_by=user.id, **body.model_dump())
    return save(db, row, tenant, user, request, "lab.result.created", "lab_result", {"order_id": body.order_id, "exam_id": body.exam_id})


@router.post("/lab/results/{result_id}/inpatient-link")
def link_inpatient_result(result_id: int, body: InpatientLinkIn, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*LAB))):
    result = lab_result(db, tenant, result_id)
    link = db.query(InpatientResultLink).filter_by(hospital_id=tenant, result_id=result.id).first()
    if link:
        link.bed, link.unit = body.bed, body.unit
        link.linked_by = user.id
    else:
        link = InpatientResultLink(hospital_id=tenant, result_id=result.id, bed=body.bed, unit=body.unit, linked_by=user.id)
        db.add(link)
    audit(db, tenant, user, request, "lab.result.inpatient_linked", "lab_result", result.id, {"bed": body.bed, "unit": body.unit})
    db.commit()
    db.refresh(link)
    return {"result_id": result.id, "patient_id": result.patient_id, "bed": link.bed, "unit": link.unit, "critical": result.critical}


@router.get("/lab/inpatient-results")
def inpatient_results(unit: str | None = None, bed: str | None = None, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*LAB))):
    q = db.query(LabResultRecord, InpatientResultLink).join(InpatientResultLink, InpatientResultLink.result_id == LabResultRecord.id).filter(LabResultRecord.hospital_id == tenant, InpatientResultLink.hospital_id == tenant)
    if unit:
        q = q.filter(InpatientResultLink.unit == unit)
    if bed:
        q = q.filter(InpatientResultLink.bed == bed)
    return [{"result_id": r.id, "patient_id": r.patient_id, "analyte": r.analyte, "value": r.value, "critical": r.critical, "status": r.status, "bed": l.bed, "unit": l.unit} for r, l in q.order_by(LabResultRecord.created_at.desc()).all()]


@router.get("/lab/results/{result_id}/history")
def compare_lab_result_history(result_id: int, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*LAB))):
    current = lab_result(db, tenant, result_id)
    rows = db.query(LabResultRecord).filter(
        LabResultRecord.hospital_id == tenant,
        LabResultRecord.patient_id == current.patient_id,
        LabResultRecord.exam_id == current.exam_id,
        LabResultRecord.id != current.id,
        LabResultRecord.status == "released",
    ).order_by(LabResultRecord.released_at.desc()).limit(20).all()
    return {"current": current, "history": rows, "comparison": "historical_values_only", "clinical_interpretation": False}


@router.post("/lab/results/{result_id}/validate")
def validate_lab_result(result_id: int, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS, Role.MEDICO.value, Role.TECNICO_LAB.value))):
    row = lab_result(db, tenant, result_id)
    if row.status == "released":
        raise ApiError(409, "INVALID_STATE", "Resultado já liberado")
    if row.critical:
        if row.validated_by is None:
            row.validated_by, row.validated_at = user.id, datetime.now(timezone.utc)
            row.status = "awaiting_second_validation"
            audit(db, tenant, user, request, "lab.result.first_validation", "lab_result", row.id)
            db.commit()
            db.refresh(row)
            return {"status": row.status, "message": "Resultado crítico requer segunda validação por outro profissional"}
        if row.validated_by == user.id:
            raise ApiError(409, "DUAL_VALIDATION_REQUIRED", "A segunda validação deve ser feita por outro profissional")
    row.status = "released"
    row.released_at = datetime.now(timezone.utc)
    row.validated_by = user.id
    row.validated_at = datetime.now(timezone.utc)
    audit(db, tenant, user, request, "lab.result.released", "lab_result", row.id, {"critical": row.critical})
    db.commit()
    db.refresh(row)
    return row


# BE-51 — immutable report versions; SHA-256 is an integrity digest, not ICP-Brasil signature
@router.post("/lab/results/{result_id}/reports", status_code=201)
def issue_report(result_id: int, body: ReportIn, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS, Role.MEDICO.value, Role.TECNICO_LAB.value))):
    result = lab_result(db, tenant, result_id)
    if result.status != "released":
        raise ApiError(409, "RESULT_NOT_RELEASED", "Somente resultados liberados podem gerar laudo")
    last = db.query(LabReportVersion).filter_by(hospital_id=tenant, result_id=result.id).order_by(LabReportVersion.version.desc()).first()
    version = (last.version + 1) if last else 1
    digest = hashlib.sha256(body.content.encode("utf-8")).hexdigest()
    # Current signing key is used only to bind this immutable payload to this service.
    signing_secret = settings.signing_key or settings.secret_key
    signature = hmac.new(signing_secret.get_secret_value().encode("utf-8"), digest.encode("utf-8"), hashlib.sha256).hexdigest()
    row = LabReportVersion(hospital_id=tenant, result_id=result.id, version=version, content=body.content,
                           content_sha256=digest, signature_hash=signature, is_second_copy=body.second_copy,
                           requested_by=user.id)
    return save(db, row, tenant, user, request, "lab.report.issued", "lab_report_version", {"result_id": result.id, "version": version, "second_copy": body.second_copy})


# BE-52 — register delivery attempts; external dispatch requires provider adapters
@router.post("/lab/results/{result_id}/deliveries", status_code=201)
def request_result_delivery(result_id: int, body: DeliveryIn, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*LAB))):
    result = lab_result(db, tenant, result_id)
    if result.status != "released":
        raise ApiError(409, "RESULT_NOT_RELEASED", "Resultado ainda não foi liberado")
    consent_verified = False
    if body.channel in ("whatsapp", "email"):
        consent = db.query(CommunicationConsent).filter_by(
            hospital_id=tenant, patient_id=result.patient_id, channel=body.channel, granted=True
        ).first()
        if consent is None:
            raise ApiError(403, "CONSENT_REQUIRED", "Não há consentimento ativo registrado para este canal")
        consent_verified = True
    destination = body.destination
    masked = None
    if destination:
        if "@" in destination:
            local, domain = destination.split("@", 1)
            masked = (local[:1] + "***@" + domain) if local else "***@" + domain
        else:
            masked = ("*" * max(0, len(destination) - 4)) + destination[-4:]
    row = LabResultDelivery(hospital_id=tenant, result_id=result.id, channel=body.channel,
                            destination_masked=masked, consent_verified=consent_verified,
                            status="queued", requested_by=user.id)
    return save(db, row, tenant, user, request, "lab.result.delivery_queued", "lab_result_delivery", {"channel": body.channel})


# BE-53 — failed QC blocks reagent lot until manager review
@router.post("/lab/quality-controls", status_code=201)
def record_quality_control(body: QualityControlIn, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*LAB))):
    if body.upper_limit < body.lower_limit:
        raise ApiError(422, "INVALID_REFERENCE_RANGE", "Limite superior menor que o inferior")
    passed = body.lower_limit <= body.measured_value <= body.upper_limit
    row = QualityControlRun(hospital_id=tenant, performed_by=user.id, outcome="pass" if passed else "fail", blocked=not passed, **body.model_dump())
    if not passed:
        db.query(InventoryItem).filter_by(hospital_id=tenant, lot=body.reagent_lot).update({"qc_blocked": True}, synchronize_session=False)
    return save(db, row, tenant, user, request, "lab.qc.recorded", "quality_control_run", {"reagent_lot": body.reagent_lot, "outcome": row.outcome})


@router.post("/lab/quality-controls/{control_id}/review")
def review_quality_control(control_id: int, release_lot: bool, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    row = db.query(QualityControlRun).filter_by(id=control_id, hospital_id=tenant).first()
    if row is None:
        raise not_found("Controle de qualidade")
    if row.outcome == "fail" and release_lot:
        raise ApiError(409, "FAILED_QC_CANNOT_RELEASE", "Controle reprovado não pode liberar o lote; registre controle aprovado após ação corretiva")
    if row.outcome == "pass" and release_lot:
        # A reviewed passing control supersedes older failed controls for this lot.
        db.query(QualityControlRun).filter(
            QualityControlRun.hospital_id == tenant,
            QualityControlRun.reagent_lot == row.reagent_lot,
            QualityControlRun.outcome == "fail",
        ).update({"blocked": False}, synchronize_session=False)
        db.query(InventoryItem).filter_by(hospital_id=tenant, lot=row.reagent_lot).update({"qc_blocked": False}, synchronize_session=False)
    row.reviewed_by = user.id
    row.blocked = not release_lot
    audit(db, tenant, user, request, "lab.qc.reviewed", "quality_control_run", row.id, {"blocked": row.blocked})
    db.commit()
    db.refresh(row)
    return row


# BE-56 — inventory and lot-aware movements
@router.post("/inventory/items", status_code=201)
def create_inventory_item(body: InventoryItemIn, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    qc_hold = db.query(QualityControlRun).filter_by(hospital_id=tenant, reagent_lot=body.lot, blocked=True).count() > 0
    row = InventoryItem(hospital_id=tenant, created_by=user.id, quantity=body.opening_quantity,
                        minimum_quantity=body.minimum_quantity, unit_cost=body.unit_cost,
                        sku=body.sku, name=body.name, category=body.category, unit=body.unit,
                        lot=body.lot, expires_at=body.expires_at, qc_blocked=qc_hold)
    db.add(row)
    db.flush()
    if body.opening_quantity > 0:
        db.add(InventoryMovement(hospital_id=tenant, item_id=row.id, movement_type="in",
                                 quantity=body.opening_quantity, reference_type="opening_balance",
                                 performed_by=user.id))
    audit(db, tenant, user, request, "inventory.item.created", "inventory_item", row.id,
          {"sku": body.sku, "lot": body.lot, "opening_quantity": str(body.opening_quantity)})
    db.commit()
    db.refresh(row)
    return row


@router.get("/inventory/items")
def list_inventory_items(low_stock: bool = False, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    q = db.query(InventoryItem).filter_by(hospital_id=tenant, active=True)
    rows = q.order_by(InventoryItem.name).all()
    if low_stock:
        rows = [r for r in rows if r.quantity <= r.minimum_quantity]
    return rows


@router.post("/inventory/movements", status_code=201)
def create_inventory_movement(body: MovementIn, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS, Role.TECNICO_LAB.value))):
    stock = item(db, tenant, body.item_id)
    if stock.recalled or stock.qc_blocked or (stock.expires_at and stock.expires_at < date.today()):
        raise ApiError(409, "LOT_BLOCKED", "Lote vencido ou em recall não pode ser movimentado")
    if body.movement_type in ("out", "loss") and stock.quantity < body.quantity:
        raise ApiError(409, "INSUFFICIENT_STOCK", "Saldo insuficiente")
    if body.movement_type == "in":
        stock.quantity += body.quantity
    elif body.movement_type in ("out", "loss"):
        stock.quantity -= body.quantity
    else:
        stock.quantity = body.quantity
    row = InventoryMovement(hospital_id=tenant, performed_by=user.id, **body.model_dump())
    db.add(row)
    db.flush()
    audit(db, tenant, user, request, "inventory.movement.recorded", "inventory_movement", row.id, {"item_id": stock.id, "movement_type": body.movement_type, "quantity": str(body.quantity)})
    db.commit()
    db.refresh(row)
    return {"movement": row, "current_quantity": stock.quantity, "low_stock": stock.quantity <= stock.minimum_quantity}


@router.post("/inventory/recipes", status_code=201)
def set_inventory_recipe(body: RecipeIn, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    if db.query(LabExam).filter_by(id=body.exam_id, hospital_id=tenant).first() is None:
        raise not_found("Exame")
    item(db, tenant, body.item_id)
    row = db.query(InventoryRecipe).filter_by(hospital_id=tenant, exam_id=body.exam_id, item_id=body.item_id).first()
    if row:
        row.expected_quantity = body.expected_quantity
        audit(db, tenant, user, request, "inventory.recipe.updated", "inventory_recipe", row.id)
        db.commit()
        db.refresh(row)
        return row
    return save(db, InventoryRecipe(hospital_id=tenant, **body.model_dump()), tenant, user, request, "inventory.recipe.created", "inventory_recipe", {"exam_id": body.exam_id, "item_id": body.item_id})


# BE-57 — compare expected recipe consumption with explicit stock-out records; never auto-debit
@router.post("/inventory/discrepancies/detect")
def detect_consumption_discrepancies(body: PeriodIn, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    if body.period_end < body.period_start:
        raise ApiError(422, "INVALID_PERIOD", "Período inválido")
    orders = db.query(LabOrder).filter(LabOrder.hospital_id == tenant, LabOrder.created_at >= datetime.combine(body.period_start, datetime.min.time()), LabOrder.created_at < datetime.combine(body.period_end + timedelta(days=1), datetime.min.time()), LabOrder.status.in_(("completed",))).all()
    created = []
    for order in orders:
        for exam_id in (order.exam_ids or []):
            recipes = db.query(InventoryRecipe).filter_by(hospital_id=tenant, exam_id=int(exam_id)).all()
            for recipe in recipes:
                expected = Decimal(str(recipe.expected_quantity))
                movements = db.query(InventoryMovement).filter_by(hospital_id=tenant, item_id=recipe.item_id, reference_type="lab_order", reference_id=order.id, movement_type="out").all()
                actual = sum((Decimal(str(m.quantity)) for m in movements), Decimal("0"))
                difference = expected - actual
                if difference > 0:
                    discrepancy = ConsumptionDiscrepancy(hospital_id=tenant, item_id=recipe.item_id, exam_id=int(exam_id), period_start=body.period_start, period_end=body.period_end, expected_quantity=expected, recorded_quantity=actual, difference=difference, status="review")
                    db.add(discrepancy)
                    db.flush()
                    created.append(discrepancy)
                    audit(db, tenant, user, request, "inventory.consumption_discrepancy.detected", "consumption_discrepancy", discrepancy.id, {"order_id": order.id, "difference": str(difference)})
    db.commit()
    return {"items": created, "count": len(created), "automatic_stock_debit": False}


# BE-54 — exam-level margin from traceable entries
@router.post("/finance/lab/entries", status_code=201)
def create_lab_finance_entry(body: LabFinanceIn, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    if db.query(LabOrder).filter_by(id=body.order_id, hospital_id=tenant).first() is None or db.query(LabExam).filter_by(id=body.exam_id, hospital_id=tenant).first() is None:
        raise ApiError(422, "INVALID_REFERENCE", "Pedido ou exame não pertence à instituição")
    return save(db, LabFinanceEntry(hospital_id=tenant, created_by=user.id, **body.model_dump()), tenant, user, request, "finance.lab.entry.created", "lab_finance_entry", {"exam_id": body.exam_id, "revenue": str(body.revenue), "cost": str(body.direct_cost)})


@router.get("/finance/lab/margins")
def lab_margins(date_from: date, date_to: date, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    if date_to < date_from:
        raise ApiError(422, "INVALID_PERIOD", "Período inválido")
    rows = db.query(LabFinanceEntry, LabExam).join(LabExam, LabExam.id == LabFinanceEntry.exam_id).filter(LabFinanceEntry.hospital_id == tenant, LabFinanceEntry.performed_on >= date_from, LabFinanceEntry.performed_on <= date_to).all()
    totals = {}
    for entry, exam in rows:
        bucket = totals.setdefault(exam.id, {"exam_id": exam.id, "exam": exam.name, "revenue": Decimal("0"), "cost": Decimal("0")})
        bucket["revenue"] += Decimal(str(entry.revenue))
        bucket["cost"] += Decimal(str(entry.direct_cost))
    return [{"exam_id": v["exam_id"], "exam": v["exam"], "revenue": v["revenue"], "cost": v["cost"], "margin": v["revenue"]-v["cost"], "negative_margin": v["revenue"] < v["cost"]} for v in totals.values()]


# BE-55 — denials and receivables
@router.post("/finance/clinic/claims", status_code=201)
def create_claim(body: ClaimIn, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    if body.status == "denied" and not body.denial_reason:
        raise ApiError(422, "DENIAL_REASON_REQUIRED", "Glosa exige motivo")
    return save(db, ClinicClaim(hospital_id=tenant, created_by=user.id, **body.model_dump()), tenant, user, request, "finance.clinic.claim.created", "clinic_claim", {"reference": body.reference, "status": body.status})


@router.post("/finance/clinic/receivables", status_code=201)
def create_receivable(body: ReceivableIn, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    if body.patient_id:
        patient(db, tenant, body.patient_id)
    return save(db, ClinicReceivable(hospital_id=tenant, created_by=user.id, **body.model_dump()), tenant, user, request, "finance.clinic.receivable.created", "clinic_receivable", {"reference": body.reference, "amount": str(body.amount)})


@router.get("/finance/clinic/claims")
def list_claims(status: str | None = None, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    q = db.query(ClinicClaim).filter_by(hospital_id=tenant)
    if status:
        q = q.filter_by(status=status)
    return q.order_by(ClinicClaim.submitted_at.desc()).all()


@router.post("/finance/clinic/claims/{claim_id}/appeal")
def appeal_claim(claim_id: int, appeal_status: Literal["pending", "in_progress", "accepted", "rejected"], request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    row = db.query(ClinicClaim).filter_by(id=claim_id, hospital_id=tenant).first()
    if row is None:
        raise not_found("Glosa")
    if row.status != "denied":
        raise ApiError(409, "INVALID_STATE", "Somente glosas podem receber recurso")
    row.appeal_status = appeal_status
    audit(db, tenant, user, request, "finance.clinic.claim.appeal_updated", "clinic_claim", row.id, {"appeal_status": appeal_status})
    db.commit()
    db.refresh(row)
    return row


@router.post("/finance/clinic/receivables/{receivable_id}/settle")
def settle_receivable(receivable_id: int, request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    row = db.query(ClinicReceivable).filter_by(id=receivable_id, hospital_id=tenant).first()
    if row is None:
        raise not_found("Conta a receber")
    if row.status != "pending":
        raise ApiError(409, "INVALID_STATE", "Conta não está pendente")
    row.status = "paid"
    row.received_at = datetime.now(timezone.utc)
    audit(db, tenant, user, request, "finance.clinic.receivable.settled", "clinic_receivable", row.id, {"status": row.status})
    db.commit()
    db.refresh(row)
    return row


@router.get("/finance/clinic/receivables")
def list_receivables(overdue_only: bool = False, payer: str | None = None, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    q = db.query(ClinicReceivable).filter_by(hospital_id=tenant)
    if overdue_only:
        q = q.filter(ClinicReceivable.due_date < date.today(), ClinicReceivable.status == "pending")
    if payer:
        q = q.filter(ClinicReceivable.payer_name.ilike(f"%{payer.strip()}%"))
    return q.order_by(ClinicReceivable.due_date).all()


# BE-60 — Modo IA: explainable operational rules, no automatic action
@router.post("/ai/clinica/suggest")
def clinic_ai_suggestions(request: Request, tenant: int = Depends(current_hospital), db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS))):
    now = date.today()
    suggestions = []
    low_stock = db.query(InventoryItem).filter(InventoryItem.hospital_id == tenant, InventoryItem.active.is_(True), InventoryItem.quantity <= InventoryItem.minimum_quantity).all()
    if low_stock:
        suggestions.append({"category": "estoque", "evidence": {"items_below_minimum": len(low_stock), "skus": [x.sku for x in low_stock[:20]]}, "suggestion": "Revisar reposição dos itens abaixo do estoque mínimo.", "confidence": "high", "horizon": "imediato"})
    overdue = db.query(ClinicReceivable).filter(ClinicReceivable.hospital_id == tenant, ClinicReceivable.status == "pending", ClinicReceivable.due_date < now).all()
    if overdue:
        suggestions.append({"category": "financeiro", "evidence": {"overdue_receivables": len(overdue), "amount": str(sum((Decimal(str(x.amount)) for x in overdue), Decimal("0")))}, "suggestion": "Priorizar conciliação e cobrança das contas vencidas.", "confidence": "high", "horizon": "7 dias"})
    blocked_qc = db.query(QualityControlRun).filter_by(hospital_id=tenant, blocked=True).count()
    if blocked_qc:
        suggestions.append({"category": "qualidade", "evidence": {"blocked_controls": blocked_qc}, "suggestion": "Manter os lotes bloqueados e encaminhar os controles reprovados para revisão técnica.", "confidence": "high", "horizon": "imediato"})
    active_procedures = db.query(OutpatientProcedure).filter(OutpatientProcedure.hospital_id == tenant, OutpatientProcedure.status.in_(("scheduled", "in_progress"))).count()
    if active_procedures:
        suggestions.append({"category": "capacidade", "evidence": {"scheduled_procedures": active_procedures}, "suggestion": "Avaliar a distribuição da agenda e a disponibilidade de salas/equipamentos.", "confidence": "low", "horizon": "7 dias"})
    response = []
    for data in suggestions:
        row = ClinicResourceSuggestion(hospital_id=tenant, category=data["category"], evidence=data["evidence"], suggestion=data["suggestion"], confidence=data["confidence"], horizon=data["horizon"])
        db.add(row)
        db.flush()
        audit(db, tenant, user, request, "ai.clinic.suggestion.generated", "clinic_resource_suggestion", row.id, {"category": row.category, "confidence": row.confidence})
        response.append({"id": row.id, **data})
    db.commit()
    return {"mode": "rule_based_assistance", "generated_at": datetime.now(timezone.utc), "period": {"as_of": now.isoformat()}, "uncertainty": "Estas recomendações são regras operacionais explicáveis, não previsões produzidas por modelo treinado.", "suggestions": response, "automatic_actions_executed": False}
