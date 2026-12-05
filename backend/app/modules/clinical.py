# mypy: disable-error-code="assignment, arg-type, attr-defined, call-overload, no-untyped-def, union-attr, var-annotated"
"""BE-10..15 and GC-20..26 clinical workflow APIs.

Clinical note content and prescription payloads are never copied into audit metadata.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db
from app.legacy.auth.deps import current_hospital
from app.legacy.auth.rbac import Role, require_roles
from app.legacy.errors import ApiError, not_found
from app.legacy.infra.sqlalchemy.models.models import Hospital, Patient, Professional, User
from app.modules.audit import record_audit
from app.modules.clinical_models import (
    Appointment, ClinicalNote, CommunicationConsent, Encounter, ExamOrder,
    MedicationInteractionRule, MedicationSafetyAlert, PatientAllergy,
    Prescription, PrescriptionDelivery, PrescriptionTemplate,
    ProfessionalLink, ProfessionalSpecialty, Room, Specialty,
)
from app.modules.models import IntegrationEvent
from app.modules.operations_models import Equipment

router = APIRouter()
CLINICAL_ROLES = (
    Role.ADMIN.value, Role.GESTOR.value, Role.MEDICO.value,
    Role.ENFERMEIRO.value, Role.RECEPCIONISTA.value, Role.TECNICO_LAB.value,
)
PRESCRIBER_ROLES = (Role.ADMIN.value, Role.MEDICO.value)
MEDICAL_PRESCRIBER_ROLES = (Role.MEDICO.value,)
CLINICAL_RECORD_ROLES = (Role.MEDICO.value, Role.ENFERMEIRO.value)
LAB_ORDER_ROLES = (Role.MEDICO.value, Role.ENFERMEIRO.value, Role.TECNICO_LAB.value)


def _patient(db: Session, tenant: int, patient_id: int) -> Patient:
    row = db.query(Patient).filter_by(id=patient_id, hospital_id=tenant, active=True).first()
    if row is None:
        raise not_found("Paciente")
    return row


def _professional(db: Session, tenant: int, professional_id: int) -> Professional:
    row = db.query(Professional).filter_by(id=professional_id, hospital_id=tenant, active=True).first()
    if row is None:
        raise not_found("Profissional")
    return row


def _lock_appointment_schedule(db: Session, tenant: int) -> None:
    """Serialize appointment writes per institution on PostgreSQL."""
    db.query(Hospital).filter_by(id=tenant).with_for_update().first()


def _appointment_conflict(
    db: Session, tenant: int, start: datetime, duration: int,
    professional_id: int, room_id: int | None, exclude_id: int | None = None,
) -> bool:
    end = start + timedelta(minutes=duration)
    # Portable overlap check: fetch the bounded same-day candidate set and
    # compare end times in Python (works on PostgreSQL and SQLite).
    candidates = db.query(Appointment).filter(
        Appointment.hospital_id == tenant,
        Appointment.status.notin_(("cancelled", "no_show")),
        Appointment.scheduled_at >= start - timedelta(days=1),
        Appointment.scheduled_at <= end,
    ).all()
    for item in candidates:
        if exclude_id is not None and item.id == exclude_id:
            continue
        item_start = (
            item.scheduled_at.astimezone(UTC).replace(tzinfo=None)
            if item.scheduled_at.tzinfo else item.scheduled_at
        )
        start_cmp = start.astimezone(UTC).replace(tzinfo=None) if start.tzinfo else start
        end_cmp = end.astimezone(UTC).replace(tzinfo=None) if end.tzinfo else end
        item_end = item_start + timedelta(minutes=item.duration_minutes)
        overlaps = start_cmp < item_end and item_start < end_cmp
        if overlaps and (
            item.professional_id == professional_id
            or (room_id is not None and item.room_id == room_id)
        ):
            return True
    return False


def _audit(
    db: Session, tenant: int, user: User, request: Request,
    action: str, resource: str, resource_id: int | str,
    metadata: dict | None = None,
) -> None:
    record_audit(
        db, hospital_id=tenant, actor_user_id=user.id, action=action,
        resource_type=resource, resource_id=resource_id,
        after_data=metadata, request=request,
    )


class SpecialtyCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    code: str | None = Field(default=None, max_length=30)


class SpecialtyUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    code: str | None = Field(default=None, max_length=30)


class AppointmentUpdate(BaseModel):
    scheduled_at: datetime | None = None
    duration_minutes: int | None = Field(default=None, ge=5, le=480)
    professional_id: int | None = Field(default=None, gt=0)
    room_id: int | None = Field(default=None, gt=0)
    reason: str | None = Field(default=None, max_length=500)


class ProfessionalSpecialtyCreate(BaseModel):
    specialty_id: int = Field(gt=0)
    is_primary: bool = False


class ProfessionalLinkCreate(BaseModel):
    link_type: str = Field(min_length=2, max_length=40)
    description: str | None = Field(default=None, max_length=180)
    starts_on: date | None = None
    ends_on: date | None = None


class RoomCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    room_type: str = Field(default="consultorio", max_length=40)


class AppointmentCreate(BaseModel):
    patient_id: int = Field(gt=0)
    professional_id: int = Field(gt=0)
    room_id: int | None = Field(default=None, gt=0)
    scheduled_at: datetime
    duration_minutes: int = Field(default=30, ge=5, le=480)
    reason: str | None = Field(default=None, max_length=500)
    return_for_id: int | None = Field(default=None, gt=0)


class NoteCreate(BaseModel):
    note_type: Literal["anamnesis", "evolution"]
    content: str = Field(min_length=1, max_length=20000)


class EncounterCreate(BaseModel):
    patient_id: int = Field(gt=0)
    professional_id: int = Field(gt=0)
    appointment_id: int | None = Field(default=None, gt=0)


class AllergyCreate(BaseModel):
    substance: str = Field(min_length=2, max_length=160)
    reaction: str | None = Field(default=None, max_length=300)
    severity: Literal["unknown", "mild", "moderate", "severe"] = "unknown"


class InteractionRuleCreate(BaseModel):
    ingredient_a: str = Field(min_length=2, max_length=160)
    ingredient_b: str = Field(min_length=2, max_length=160)
    severity: Literal["info", "warning", "critical"] = "warning"
    description: str = Field(min_length=3, max_length=500)
    source_reference: str | None = Field(default=None, max_length=300)


class PrescriptionItemInput(BaseModel):
    medication: str = Field(min_length=2, max_length=180)
    active_ingredient: str | None = Field(default=None, max_length=160)
    dosage: str = Field(min_length=1, max_length=100)
    route: str = Field(min_length=2, max_length=60)
    frequency: str = Field(min_length=2, max_length=120)
    duration: str | None = Field(default=None, max_length=100)
    quantity: str | None = Field(default=None, max_length=60)
    instructions: str | None = Field(default=None, max_length=500)


class PrescriptionCreate(BaseModel):
    patient_id: int = Field(gt=0)
    professional_id: int = Field(gt=0)
    encounter_id: int | None = Field(default=None, gt=0)
    prescription_type: Literal["standard", "controlled", "special"] = "standard"
    items: list[PrescriptionItemInput] = Field(min_length=1, max_length=30)
    instructions: str | None = Field(default=None, max_length=3000)


class PrescriptionUpdate(BaseModel):
    items: list[PrescriptionItemInput] | None = Field(default=None, min_length=1, max_length=30)
    instructions: str | None = Field(default=None, max_length=3000)


class TemplateCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    items: list[PrescriptionItemInput] = Field(min_length=1, max_length=30)
    instructions: str | None = Field(default=None, max_length=3000)
    favorite: bool = False


class ExamOrderCreate(BaseModel):
    patient_id: int = Field(gt=0)
    requesting_professional_id: int = Field(gt=0)
    destination_hospital_id: int | None = Field(default=None, gt=0)
    encounter_id: int | None = Field(default=None, gt=0)
    items: list[str] = Field(min_length=1, max_length=50)
    clinical_justification: str | None = Field(default=None, max_length=3000)
    priority: Literal["routine", "urgent", "stat"] = "routine"


class ConsentUpdate(BaseModel):
    granted: bool


def _medication_alerts(
    db: Session, tenant: int, patient_id: int, prescription_id: int,
    items: list[dict],
) -> list[dict]:
    alerts: list[dict] = []
    ingredients = [
        str(item.get("active_ingredient") or "").strip().casefold()
        for item in items if item.get("active_ingredient")
    ]
    previous = db.query(Prescription).filter(
        Prescription.hospital_id == tenant, Prescription.patient_id == patient_id,
        Prescription.status == "signed",
    ).all()
    existing_ingredients = {
        str(item.get("active_ingredient") or "").strip().casefold()
        for prescription in previous for item in (prescription.items or [])
        if item.get("active_ingredient")
    }
    for ingredient in ingredients:
        if ingredient in existing_ingredients:
            alerts.append({"type": "duplicate", "severity": "warning",
                           "message": f"Ingrediente já consta em prescrição assinada anterior: {ingredient}"})
    seen: set[str] = set()
    for ingredient in ingredients:
        if ingredient in seen:
            alerts.append({"type": "duplicate", "severity": "warning",
                           "message": f"Ingrediente ativo duplicado na prescrição: {ingredient}"})
        seen.add(ingredient)

    allergies = db.query(PatientAllergy).filter_by(
        hospital_id=tenant, patient_id=patient_id, active=True
    ).all()
    allergy_names = {row.substance.strip().casefold() for row in allergies}
    for ingredient in ingredients:
        if ingredient in allergy_names:
            alerts.append({"type": "allergy", "severity": "critical",
                           "message": f"Ingrediente coincide com alergia registrada: {ingredient}"})

    rules = db.query(MedicationInteractionRule).filter_by(hospital_id=tenant, enabled=True).all()
    all_ingredients = list(dict.fromkeys(ingredients + sorted(existing_ingredients)))
    for i, first in enumerate(all_ingredients):
        for second in all_ingredients[i + 1:]:
            pair = {first, second}
            for rule in rules:
                if pair == {rule.ingredient_a.strip().casefold(), rule.ingredient_b.strip().casefold()}:
                    alerts.append({"type": "interaction", "severity": rule.severity,
                                   "message": rule.description})

    for alert in alerts:
        row = MedicationSafetyAlert(
            hospital_id=tenant, patient_id=patient_id, prescription_id=prescription_id,
            alert_type=alert["type"], severity=alert["severity"], message=alert["message"],
        )
        db.add(row)
        db.flush()
        alert["id"] = row.id
    return alerts


@router.post("/specialties", status_code=201)
def create_specialty(
    body: SpecialtyCreate, request: Request, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*PRESCRIBER_ROLES, Role.GESTOR.value)),
):
    name = body.name.strip()
    if db.query(Specialty).filter_by(hospital_id=tenant, name=name).first():
        raise ApiError(409, "CONFLICT", "Especialidade já cadastrada")
    row = Specialty(hospital_id=tenant, name=name, code=body.code)
    db.add(row)
    db.flush()
    _audit(db, tenant, user, request, "specialty.created", "specialty", row.id)
    db.commit()
    db.refresh(row)
    return row


@router.get("/specialties")
def list_specialties(
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*CLINICAL_ROLES)),
):
    return db.query(Specialty).filter_by(hospital_id=tenant, active=True).order_by(Specialty.name).all()


@router.patch("/specialties/{specialty_id}")
def update_specialty(
    specialty_id: int, body: SpecialtyUpdate, request: Request,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*PRESCRIBER_ROLES, Role.GESTOR.value)),
):
    row = db.query(Specialty).filter_by(id=specialty_id, hospital_id=tenant, active=True).first()
    if row is None:
        raise not_found("Especialidade")
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(row, key, value)
    _audit(db, tenant, user, request, "specialty.updated", "specialty", row.id)
    db.commit()
    db.refresh(row)
    return row


@router.delete("/specialties/{specialty_id}")
def deactivate_specialty(
    specialty_id: int, request: Request, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*PRESCRIBER_ROLES, Role.GESTOR.value)),
):
    row = db.query(Specialty).filter_by(id=specialty_id, hospital_id=tenant, active=True).first()
    if row is None:
        raise not_found("Especialidade")
    row.active = False
    _audit(db, tenant, user, request, "specialty.deactivated", "specialty", row.id)
    db.commit()
    return {"message": "Especialidade desativada"}


@router.get("/professionals/{professional_id}/specialties")
def list_professional_specialties(
    professional_id: int, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*CLINICAL_ROLES)),
):
    _professional(db, tenant, professional_id)
    return db.query(ProfessionalSpecialty).filter_by(
        hospital_id=tenant, professional_id=professional_id
    ).all()


@router.get("/professionals/{professional_id}/links")
def list_professional_links(
    professional_id: int, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*CLINICAL_ROLES)),
):
    _professional(db, tenant, professional_id)
    return db.query(ProfessionalLink).filter_by(
        hospital_id=tenant, professional_id=professional_id, active=True
    ).all()


@router.delete("/professional-links/{link_id}")
def deactivate_professional_link(
    link_id: int, request: Request, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*PRESCRIBER_ROLES, Role.GESTOR.value)),
):
    row = db.query(ProfessionalLink).filter_by(id=link_id, hospital_id=tenant, active=True).first()
    if row is None:
        raise not_found("Vínculo profissional")
    row.active = False
    _audit(db, tenant, user, request, "professional.link.deactivated", "professional_link", row.id)
    db.commit()
    return {"message": "Vínculo desativado"}


@router.post("/professionals/{professional_id}/specialties", status_code=201)
def add_professional_specialty(
    professional_id: int, body: ProfessionalSpecialtyCreate, request: Request,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*PRESCRIBER_ROLES, Role.GESTOR.value)),
):
    _professional(db, tenant, professional_id)
    specialty = db.query(Specialty).filter_by(id=body.specialty_id, hospital_id=tenant, active=True).first()
    if specialty is None:
        raise not_found("Especialidade")
    if body.is_primary:
        db.query(ProfessionalSpecialty).filter_by(hospital_id=tenant, professional_id=professional_id).update({"is_primary": False})
    row = ProfessionalSpecialty(hospital_id=tenant, professional_id=professional_id,
                                specialty_id=specialty.id, is_primary=body.is_primary)
    db.add(row)
    db.flush()
    _audit(db, tenant, user, request, "professional.specialty.added", "professional", professional_id)
    db.commit()
    db.refresh(row)
    return row


@router.post("/professionals/{professional_id}/links", status_code=201)
def add_professional_link(
    professional_id: int, body: ProfessionalLinkCreate, request: Request,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*PRESCRIBER_ROLES, Role.GESTOR.value)),
):
    _professional(db, tenant, professional_id)
    if body.starts_on and body.ends_on and body.ends_on < body.starts_on:
        raise ApiError(422, "VALIDATION_ERROR", "Data final do vínculo anterior à data inicial")
    row = ProfessionalLink(hospital_id=tenant, professional_id=professional_id, **body.model_dump())
    db.add(row)
    db.flush()
    _audit(db, tenant, user, request, "professional.link.created", "professional_link", row.id)
    db.commit()
    db.refresh(row)
    return row


@router.post("/rooms", status_code=201)
def create_room(
    body: RoomCreate, request: Request, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*PRESCRIBER_ROLES, Role.GESTOR.value)),
):
    if db.query(Room).filter_by(hospital_id=tenant, name=body.name.strip()).first():
        raise ApiError(409, "CONFLICT", "Sala já cadastrada")
    row = Room(hospital_id=tenant, name=body.name.strip(), room_type=body.room_type)
    db.add(row)
    db.flush()
    _audit(db, tenant, user, request, "room.created", "room", row.id)
    db.commit()
    db.refresh(row)
    return row


@router.get("/rooms")
def list_rooms(
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*CLINICAL_ROLES)),
):
    return db.query(Room).filter_by(hospital_id=tenant, active=True).order_by(Room.name).all()


@router.post("/appointments", status_code=201)
def create_appointment(
    body: AppointmentCreate, request: Request, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*CLINICAL_ROLES)),
):
    _lock_appointment_schedule(db, tenant)
    _patient(db, tenant, body.patient_id)
    _professional(db, tenant, body.professional_id)
    if body.room_id and db.query(Room).filter_by(id=body.room_id, hospital_id=tenant, active=True).first() is None:
        raise not_found("Sala")
    if body.return_for_id and db.query(Appointment).filter_by(
        id=body.return_for_id, hospital_id=tenant, patient_id=body.patient_id
    ).first() is None:
        raise not_found("Consulta de origem")
    if _appointment_conflict(db, tenant, body.scheduled_at, body.duration_minutes, body.professional_id, body.room_id):
        raise ApiError(409, "SCHEDULE_CONFLICT", "Conflito de horário com profissional ou sala")
    row = Appointment(hospital_id=tenant, created_by=user.id, **body.model_dump())
    db.add(row)
    db.flush()
    _audit(db, tenant, user, request, "appointment.created", "appointment", row.id,
           {"status": row.status, "scheduled_at": row.scheduled_at.isoformat()})
    db.commit()
    db.refresh(row)
    return row


@router.patch("/appointments/{appointment_id}")
def reschedule_appointment(
    appointment_id: int, body: AppointmentUpdate, request: Request,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*CLINICAL_ROLES)),
):
    _lock_appointment_schedule(db, tenant)
    row = db.query(Appointment).filter_by(id=appointment_id, hospital_id=tenant).first()
    if row is None:
        raise not_found("Consulta")
    if row.status != "scheduled":
        raise ApiError(409, "INVALID_STATUS_TRANSITION", "Somente consultas agendadas podem ser alteradas")
    changes = body.model_dump(exclude_unset=True)
    professional_id = changes.get("professional_id", row.professional_id)
    room_id = changes.get("room_id", row.room_id)
    scheduled_at = changes.get("scheduled_at", row.scheduled_at)
    duration = changes.get("duration_minutes", row.duration_minutes)
    _professional(db, tenant, professional_id)
    if room_id and db.query(Room).filter_by(id=room_id, hospital_id=tenant, active=True).first() is None:
        raise not_found("Sala")
    if _appointment_conflict(db, tenant, scheduled_at, duration, professional_id, room_id, row.id):
        raise ApiError(409, "SCHEDULE_CONFLICT", "Conflito de horário com profissional ou sala")
    for key, value in changes.items():
        setattr(row, key, value)
    _audit(db, tenant, user, request, "appointment.rescheduled", "appointment", row.id,
           {"changed_fields": sorted(changes)})
    db.commit()
    db.refresh(row)
    return row


@router.post("/appointments/{appointment_id}/cancel")
def cancel_appointment(
    appointment_id: int, request: Request, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*CLINICAL_ROLES)),
):
    row = db.query(Appointment).filter_by(id=appointment_id, hospital_id=tenant).first()
    if row is None:
        raise not_found("Consulta")
    if row.status not in ("scheduled", "checked_in"):
        raise ApiError(409, "INVALID_STATUS_TRANSITION", "Atendimento iniciado ou encerrado não pode ser cancelado por este fluxo")
    row.status = "cancelled"
    _audit(db, tenant, user, request, "appointment.cancelled", "appointment", row.id)
    db.commit()
    db.refresh(row)
    return row


@router.get("/appointments")
def list_appointments(
    date_from: datetime | None = None, date_to: datetime | None = None,
    professional_id: int | None = None, room_id: int | None = None,
    status: str | None = None, limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0), tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*CLINICAL_ROLES)),
):
    query = db.query(Appointment).filter_by(hospital_id=tenant)
    if date_from:
        query = query.filter(Appointment.scheduled_at >= date_from)
    if date_to:
        query = query.filter(Appointment.scheduled_at <= date_to)
    if professional_id:
        query = query.filter_by(professional_id=professional_id)
    if room_id:
        query = query.filter_by(room_id=room_id)
    if status:
        query = query.filter_by(status=status)
    return {"items": query.order_by(Appointment.scheduled_at).offset(offset).limit(limit).all(),
            "limit": limit, "offset": offset}


@router.post("/appointments/{appointment_id}/check-in")
def appointment_checkin(
    appointment_id: int, request: Request, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*CLINICAL_ROLES)),
):
    row = db.query(Appointment).filter_by(id=appointment_id, hospital_id=tenant).first()
    if row is None:
        raise not_found("Consulta")
    if row.status != "scheduled":
        raise ApiError(409, "INVALID_STATUS_TRANSITION", "Check-in permitido somente para consultas agendadas")
    row.status = "checked_in"
    row.checked_in_at = datetime.now(UTC)
    _audit(db, tenant, user, request, "appointment.checked_in", "appointment", row.id)
    db.commit()
    db.refresh(row)
    return row


@router.post("/appointments/{appointment_id}/start")
def appointment_start(
    appointment_id: int, request: Request, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*MEDICAL_PRESCRIBER_ROLES, Role.ENFERMEIRO.value)),
):
    row = db.query(Appointment).filter_by(id=appointment_id, hospital_id=tenant).first()
    if row is None:
        raise not_found("Consulta")
    if row.status != "checked_in":
        raise ApiError(409, "INVALID_STATUS_TRANSITION", "A consulta precisa estar em check-in")
    row.status = "in_progress"
    row.started_at = datetime.now(UTC)
    encounter = db.query(Encounter).filter_by(hospital_id=tenant, appointment_id=row.id).first()
    if encounter is None:
        encounter = Encounter(hospital_id=tenant, patient_id=row.patient_id,
                              professional_id=row.professional_id, appointment_id=row.id)
        db.add(encounter)
    _audit(db, tenant, user, request, "appointment.started", "appointment", row.id)
    db.commit()
    db.refresh(row)
    return {"appointment": row, "encounter": encounter}


@router.post("/appointments/{appointment_id}/complete")
def appointment_complete(
    appointment_id: int, request: Request, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*MEDICAL_PRESCRIBER_ROLES, Role.ENFERMEIRO.value)),
):
    row = db.query(Appointment).filter_by(id=appointment_id, hospital_id=tenant).first()
    if row is None:
        raise not_found("Consulta")
    if row.status != "in_progress":
        raise ApiError(409, "INVALID_STATUS_TRANSITION", "Somente atendimentos em andamento podem ser concluídos")
    row.status = "completed"
    row.completed_at = datetime.now(UTC)
    encounter = db.query(Encounter).filter_by(hospital_id=tenant, appointment_id=row.id).first()
    if encounter:
        encounter.status = "closed"
        encounter.closed_at = datetime.now(UTC)
    _audit(db, tenant, user, request, "appointment.completed", "appointment", row.id)
    db.commit()
    db.refresh(row)
    return row


@router.post("/encounters", status_code=201)
def create_encounter(
    body: EncounterCreate, request: Request, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*MEDICAL_PRESCRIBER_ROLES)),
):
    _patient(db, tenant, body.patient_id)
    _professional(db, tenant, body.professional_id)
    if body.appointment_id:
        appointment = db.query(Appointment).filter_by(
            id=body.appointment_id, hospital_id=tenant, patient_id=body.patient_id,
            professional_id=body.professional_id,
        ).first()
        if appointment is None:
            raise not_found("Consulta")
        if appointment.status not in ("checked_in", "in_progress"):
            raise ApiError(409, "INVALID_STATUS_TRANSITION", "Consulta ainda não está em atendimento")
        existing = db.query(Encounter).filter_by(hospital_id=tenant, appointment_id=body.appointment_id).first()
        if existing:
            return existing
    row = Encounter(hospital_id=tenant, **body.model_dump())
    db.add(row)
    db.flush()
    _audit(db, tenant, user, request, "encounter.created", "encounter", row.id)
    db.commit()
    db.refresh(row)
    return row


@router.get("/patients/{patient_id}/clinical-history")
def clinical_history(
    patient_id: int, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*PRESCRIBER_ROLES, Role.ENFERMEIRO.value)),
):
    _patient(db, tenant, patient_id)
    encounters = db.query(Encounter).filter_by(hospital_id=tenant, patient_id=patient_id).order_by(Encounter.started_at.desc()).all()
    result = []
    for encounter in encounters:
        notes = db.query(ClinicalNote).filter_by(hospital_id=tenant, encounter_id=encounter.id).order_by(ClinicalNote.created_at).all()
        result.append({"encounter": encounter, "notes": notes})
    return {"patient_id": patient_id, "encounters": result}


@router.post("/encounters/{encounter_id}/notes", status_code=201)
def add_clinical_note(
    encounter_id: int, body: NoteCreate, request: Request,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*CLINICAL_RECORD_ROLES)),
):
    encounter = db.query(Encounter).filter_by(id=encounter_id, hospital_id=tenant).first()
    if encounter is None:
        raise not_found("Atendimento")
    if encounter.status != "open":
        raise ApiError(409, "ENCOUNTER_CLOSED", "Não é possível incluir evolução em atendimento encerrado")
    row = ClinicalNote(hospital_id=tenant, encounter_id=encounter.id, author_id=user.id, **body.model_dump())
    db.add(row)
    db.flush()
    _audit(db, tenant, user, request, f"clinical_note.{body.note_type}.created", "clinical_note", row.id,
           {"note_type": row.note_type})
    db.commit()
    db.refresh(row)
    return row


@router.post("/patients/{patient_id}/allergies", status_code=201)
def add_patient_allergy(
    patient_id: int, body: AllergyCreate, request: Request,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*CLINICAL_RECORD_ROLES)),
):
    _patient(db, tenant, patient_id)
    substance = body.substance.strip()
    existing = db.query(PatientAllergy).filter(
        PatientAllergy.hospital_id == tenant, PatientAllergy.patient_id == patient_id,
        PatientAllergy.substance.ilike(substance),
    ).first()
    if existing:
        existing.active = True
        existing.reaction = body.reaction
        existing.severity = body.severity
        row = existing
    else:
        row = PatientAllergy(hospital_id=tenant, patient_id=patient_id,
                             recorded_by=user.id, substance=substance, **body.model_dump(exclude={"substance"}))
        db.add(row)
    db.flush()
    _audit(db, tenant, user, request, "patient.allergy.recorded", "patient_allergy", row.id,
           {"severity": row.severity})
    db.commit()
    db.refresh(row)
    return row


@router.get("/patients/{patient_id}/allergies")
def list_patient_allergies(
    patient_id: int, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*CLINICAL_RECORD_ROLES)),
):
    _patient(db, tenant, patient_id)
    return db.query(PatientAllergy).filter_by(hospital_id=tenant, patient_id=patient_id, active=True).all()


@router.post("/medication-interaction-rules", status_code=201)
def create_interaction_rule(
    body: InteractionRuleCreate, request: Request, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*PRESCRIBER_ROLES, Role.GESTOR.value)),
):
    a, b = sorted((body.ingredient_a.strip().casefold(), body.ingredient_b.strip().casefold()))
    if a == b:
        raise ApiError(422, "VALIDATION_ERROR", "Os princípios ativos devem ser diferentes")
    row = MedicationInteractionRule(
        hospital_id=tenant, ingredient_a=a, ingredient_b=b,
        reviewed_by=user.id, **body.model_dump(exclude={"ingredient_a", "ingredient_b"}),
    )
    db.add(row)
    db.flush()
    _audit(db, tenant, user, request, "medication.interaction_rule.created", "medication_interaction_rule", row.id)
    db.commit()
    db.refresh(row)
    return row


@router.post("/prescriptions", status_code=201)
def create_prescription(
    body: PrescriptionCreate, request: Request, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*MEDICAL_PRESCRIBER_ROLES)),
):
    _patient(db, tenant, body.patient_id)
    professional = _professional(db, tenant, body.professional_id)
    if professional.kind.casefold() != "medico" or professional.user_id != user.id:
        raise ApiError(403, "FORBIDDEN", "A prescrição exige vínculo com o profissional médico autenticado")
    if body.encounter_id and db.query(Encounter).filter_by(
        id=body.encounter_id, hospital_id=tenant, patient_id=body.patient_id, status="open"
    ).first() is None:
        raise not_found("Atendimento")
    items = [item.model_dump() for item in body.items]
    row = Prescription(
        hospital_id=tenant, patient_id=body.patient_id, professional_id=body.professional_id,
        encounter_id=body.encounter_id, prescription_type=body.prescription_type,
        items=items, instructions=body.instructions,
        created_by=user.id, status="draft",
    )
    db.add(row)
    db.flush()
    if body.prescription_type != "standard":
        row.control_number = f"GC-{date.today().year}-{tenant:04d}-{row.id:08d}"
    alerts = _medication_alerts(db, tenant, body.patient_id, row.id, items)
    _audit(db, tenant, user, request, "prescription.created", "prescription", row.id,
           {"item_count": len(items), "prescription_type": row.prescription_type})
    db.commit()
    db.refresh(row)
    return {"prescription": row, "safety_alerts": alerts,
            "safety_notice": "Verificação baseada apenas nas alergias cadastradas e nas regras locais habilitadas; não substitui revisão farmacêutica/clínica."}


@router.patch("/prescriptions/{prescription_id}")
def update_prescription(
    prescription_id: int, body: PrescriptionUpdate, request: Request,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*MEDICAL_PRESCRIBER_ROLES)),
):
    row = db.query(Prescription).filter_by(id=prescription_id, hospital_id=tenant).first()
    if row is None:
        raise not_found("Prescrição")
    if row.status != "draft":
        raise ApiError(409, "PRESCRIPTION_LOCKED", "Prescrição assinada ou cancelada não pode ser editada")
    professional = _professional(db, tenant, row.professional_id)
    if professional.kind.casefold() != "medico" or professional.user_id != user.id:
        raise ApiError(403, "FORBIDDEN", "Somente o prescritor vinculado pode editar esta receita")
    changes = body.model_dump(exclude_unset=True)
    if "items" in changes:
        changes["items"] = [item.model_dump() if hasattr(item, "model_dump") else item for item in body.items or []]
    for key, value in changes.items():
        setattr(row, key, value)
    db.query(MedicationSafetyAlert).filter_by(hospital_id=tenant, prescription_id=row.id).delete()
    alerts = _medication_alerts(db, tenant, row.patient_id, row.id, row.items)
    _audit(db, tenant, user, request, "prescription.updated", "prescription", row.id,
           {"changed_fields": sorted(changes)})
    db.commit()
    db.refresh(row)
    return {"prescription": row, "safety_alerts": alerts}


@router.get("/prescriptions/{prescription_id}")
def get_prescription(
    prescription_id: int, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*CLINICAL_RECORD_ROLES)),
):
    row = db.query(Prescription).filter_by(id=prescription_id, hospital_id=tenant).first()
    if row is None:
        raise not_found("Prescrição")
    alerts = db.query(MedicationSafetyAlert).filter_by(hospital_id=tenant, prescription_id=row.id).all()
    return {"prescription": row, "safety_alerts": alerts}


@router.post("/prescriptions/{prescription_id}/safety-alerts/{alert_id}/acknowledge")
def acknowledge_medication_alert(
    prescription_id: int, alert_id: int, request: Request,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*MEDICAL_PRESCRIBER_ROLES)),
):
    alert = db.query(MedicationSafetyAlert).filter_by(
        id=alert_id, prescription_id=prescription_id, hospital_id=tenant
    ).first()
    if alert is None:
        raise not_found("Alerta medicamentoso")
    alert.acknowledged = True
    _audit(db, tenant, user, request, "medication.alert.acknowledged", "medication_safety_alert", alert.id)
    db.commit()
    db.refresh(alert)
    return alert


@router.post("/prescriptions/{prescription_id}/sign")
def sign_prescription(
    prescription_id: int, request: Request, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*MEDICAL_PRESCRIBER_ROLES)),
):
    row = db.query(Prescription).filter_by(id=prescription_id, hospital_id=tenant).first()
    if row is None:
        raise not_found("Prescrição")
    if row.status != "draft":
        raise ApiError(409, "PRESCRIPTION_LOCKED", "Somente prescrições em rascunho podem ser assinadas")
    professional = _professional(db, tenant, row.professional_id)
    if professional.kind.casefold() != "medico" or professional.user_id != user.id:
        raise ApiError(403, "FORBIDDEN", "Somente o profissional médico vinculado pode assinar esta receita")
    pending_critical = db.query(MedicationSafetyAlert).filter_by(
        hospital_id=tenant, prescription_id=row.id, severity="critical", acknowledged=False
    ).count()
    if pending_critical:
        raise ApiError(409, "SAFETY_REVIEW_REQUIRED", "Há alertas críticos não reconhecidos")
    if settings.signing_key is None:
        raise ApiError(503, "SIGNING_NOT_CONFIGURED", "Chave de assinatura não configurada")
    canonical = json.dumps({
        "hospital_id": tenant, "prescription_id": row.id, "patient_id": row.patient_id,
        "professional_id": row.professional_id, "signed_by": user.id,
        "type": row.prescription_type, "items": row.items, "instructions": row.instructions,
    }, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    row.signature_hash = hmac.new(
        settings.signing_key.get_secret_value().encode(), canonical, hashlib.sha256
    ).hexdigest()
    row.signed_by = user.id
    row.signed_at = datetime.now(UTC)
    row.status = "signed"
    _audit(db, tenant, user, request, "prescription.signed", "prescription", row.id,
           {"signature_algorithm": "HMAC-SHA256", "signed_by": user.id})
    db.commit()
    db.refresh(row)
    return row


@router.get("/prescriptions/{prescription_id}/verify")
def verify_prescription_signature(
    prescription_id: int, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*MEDICAL_PRESCRIBER_ROLES)),
):
    row = db.query(Prescription).filter_by(
        id=prescription_id, hospital_id=tenant, status="signed"
    ).first()
    if row is None:
        raise not_found("Prescrição assinada")
    if settings.signing_key is None or not row.signature_hash or not row.signed_by:
        return {"valid": False, "reason": "signature_unavailable"}
    canonical = json.dumps({
        "hospital_id": tenant, "prescription_id": row.id, "patient_id": row.patient_id,
        "professional_id": row.professional_id, "signed_by": row.signed_by,
        "type": row.prescription_type, "items": row.items, "instructions": row.instructions,
    }, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    expected = hmac.new(
        settings.signing_key.get_secret_value().encode(), canonical, hashlib.sha256
    ).hexdigest()
    return {"valid": hmac.compare_digest(expected, row.signature_hash),
            "algorithm": "HMAC-SHA256", "signed_at": row.signed_at}


@router.post("/prescriptions/{prescription_id}/cancel")
def cancel_prescription(
    prescription_id: int, request: Request,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*MEDICAL_PRESCRIBER_ROLES)),
):
    row = db.query(Prescription).filter_by(id=prescription_id, hospital_id=tenant).first()
    if row is None:
        raise not_found("Prescrição")
    if row.status != "draft":
        raise ApiError(409, "PRESCRIPTION_LOCKED", "Prescrição assinada deve seguir fluxo formal de revogação")
    row.status = "cancelled"
    _audit(db, tenant, user, request, "prescription.cancelled", "prescription", row.id)
    db.commit()
    db.refresh(row)
    return row


@router.post("/prescription-templates", status_code=201)
def create_prescription_template(
    body: TemplateCreate, request: Request, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*MEDICAL_PRESCRIBER_ROLES)),
):
    row = PrescriptionTemplate(
        hospital_id=tenant, owner_user_id=user.id, name=body.name,
        items=[item.model_dump() for item in body.items],
        instructions=body.instructions, favorite=body.favorite,
    )
    db.add(row)
    db.flush()
    _audit(db, tenant, user, request, "prescription_template.created", "prescription_template", row.id)
    db.commit()
    db.refresh(row)
    return row


@router.get("/prescription-templates")
def list_prescription_templates(
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*MEDICAL_PRESCRIBER_ROLES)),
):
    return db.query(PrescriptionTemplate).filter_by(
        hospital_id=tenant, owner_user_id=user.id
    ).order_by(PrescriptionTemplate.favorite.desc(), PrescriptionTemplate.name).all()


@router.post("/exam-orders", status_code=201)
def create_exam_order(
    body: ExamOrderCreate, request: Request, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*MEDICAL_PRESCRIBER_ROLES)),
):
    _patient(db, tenant, body.patient_id)
    professional = _professional(db, tenant, body.requesting_professional_id)
    if professional.kind.casefold() != "medico" or professional.user_id != user.id:
        raise ApiError(403, "FORBIDDEN", "A solicitação exige vínculo com o profissional médico autenticado")
    if body.destination_hospital_id:
        destination = db.query(Hospital).filter_by(id=body.destination_hospital_id).first()
        if destination is None or destination.institution_type not in ("diagnostic_lab", "hospital"):
            raise ApiError(422, "INVALID_DESTINATION", "Destino deve ser laboratório diagnóstico ou hospital")
        if destination.id == tenant:
            raise ApiError(422, "INVALID_DESTINATION", "O destino deve ser outra instituição")
    patient = _patient(db, tenant, body.patient_id)
    row = ExamOrder(
        hospital_id=tenant, created_by=user.id,
        patient_context={
            "name": patient.name,
            "birth_date": patient.birth_date.isoformat() if patient.birth_date else None,
            "sex": patient.sex,
        },
        **body.model_dump(),
    )
    db.add(row)
    db.flush()
    _audit(db, tenant, user, request, "exam_order.created", "exam_order", row.id,
           {"item_count": len(body.items), "destination_hospital_id": row.destination_hospital_id})
    db.commit()
    db.refresh(row)
    return row


@router.get("/exam-orders")
def list_exam_orders(
    status: str | None = None, limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0), tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*LAB_ORDER_ROLES)),
):
    if user.role == Role.TECNICO_LAB.value:
        query = db.query(ExamOrder).filter(ExamOrder.destination_hospital_id == tenant)
    else:
        query = db.query(ExamOrder).filter(ExamOrder.hospital_id == tenant)
    if status:
        query = query.filter(ExamOrder.status == status)
    rows = query.order_by(ExamOrder.created_at.desc()).offset(offset).limit(limit).all()
    if user.role == Role.TECNICO_LAB.value:
        items = [{
            "id": row.id, "patient_context": row.patient_context,
            "items": row.items, "priority": row.priority,
            "status": row.status, "created_at": row.created_at,
        } for row in rows]
    else:
        items = rows
    return {"items": items, "limit": limit, "offset": offset}


@router.patch("/exam-orders/{order_id}/status")
def update_exam_order_status(
    order_id: int, status: Literal["accepted", "collected", "completed", "cancelled"],
    request: Request, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*LAB_ORDER_ROLES)),
):
    row = db.query(ExamOrder).filter(
        ExamOrder.id == order_id,
        or_(ExamOrder.hospital_id == tenant, ExamOrder.destination_hospital_id == tenant),
    ).with_for_update().first()
    if row is None:
        raise not_found("Solicitação de exame")
    if user.role == Role.TECNICO_LAB.value:
        if row.destination_hospital_id != tenant:
            raise ApiError(403, "FORBIDDEN", "Laboratório só pode atualizar solicitações destinadas à sua instituição")
        allowed = {"requested": "accepted", "accepted": "collected", "collected": "completed"}
        if allowed.get(str(row.status)) != status:
            raise ApiError(409, "INVALID_STATUS_TRANSITION", "Transição laboratorial não permitida")
    else:
        if row.hospital_id != tenant:
            raise ApiError(403, "FORBIDDEN", "Somente a instituição solicitante pode cancelar o pedido")
        if status != "cancelled" or row.status not in ("requested", "accepted"):
            raise ApiError(409, "INVALID_STATUS_TRANSITION", "A instituição solicitante só pode cancelar pedidos ainda não concluídos")
    row.status = status
    _audit(db, tenant, user, request, "exam_order.status_updated", "exam_order", row.id,
           {"status": status})
    db.commit()
    db.refresh(row)
    return row


@router.put("/patients/{patient_id}/communication-consent/whatsapp")
def set_whatsapp_consent(
    patient_id: int, body: ConsentUpdate, request: Request,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*CLINICAL_ROLES)),
):
    _patient(db, tenant, patient_id)
    row = db.query(CommunicationConsent).filter_by(
        hospital_id=tenant, patient_id=patient_id, channel="whatsapp"
    ).first()
    if row is None:
        row = CommunicationConsent(hospital_id=tenant, patient_id=patient_id,
                                   channel="whatsapp", recorded_by=user.id, granted=body.granted)
        db.add(row)
    else:
        row.granted = body.granted
        row.recorded_by = user.id
        row.recorded_at = datetime.now(UTC)
    _audit(db, tenant, user, request, "patient.communication_consent.updated",
           "communication_consent", row.id or "new", {"channel": "whatsapp", "granted": body.granted})
    db.commit()
    db.refresh(row)
    return row


def _mask_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone)
    return f"***{digits[-4:]}" if len(digits) >= 4 else "***"


def _queue_whatsapp(
    db: Session, tenant: int, patient: Patient, user: User,
    request: Request, prescription_id: int | None = None,
    exam_order_id: int | None = None,
) -> PrescriptionDelivery:
    consent = db.query(CommunicationConsent).filter_by(
        hospital_id=tenant, patient_id=patient.id, channel="whatsapp", granted=True
    ).first()
    if consent is None:
        raise ApiError(403, "WHATSAPP_CONSENT_REQUIRED", "Paciente não autorizou comunicação por WhatsApp")
    if not patient.phone:
        raise ApiError(422, "PATIENT_PHONE_MISSING", "Paciente não possui telefone cadastrado")
    if not settings.whatsapp_access_token or not settings.whatsapp_phone_number_id:
        raise ApiError(503, "WHATSAPP_NOT_CONFIGURED", "Configure as credenciais da WhatsApp Cloud API")
    label = "prescrição" if prescription_id else "solicitação de exame"
    row = PrescriptionDelivery(
        hospital_id=tenant, prescription_id=prescription_id, exam_order_id=exam_order_id,
        patient_id=patient.id, destination_masked=_mask_phone(patient.phone),
        requested_by=user.id, status="queued",
    )
    db.add(row)
    db.flush()
    db.add(IntegrationEvent(
        hospital_id=tenant, event_type="clinical.whatsapp.notification",
        payload={"delivery_id": row.id},
    ))
    _audit(db, tenant, user, request, "whatsapp.notification.queued", "prescription_delivery", row.id,
           {"document_type": label, "destination": row.destination_masked})
    return row


@router.post("/prescriptions/{prescription_id}/send-whatsapp", status_code=202)
def send_prescription_whatsapp(
    prescription_id: int, request: Request,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*MEDICAL_PRESCRIBER_ROLES)),
):
    row = db.query(Prescription).filter_by(
        id=prescription_id, hospital_id=tenant, status="signed"
    ).first()
    if row is None:
        raise not_found("Prescrição assinada")
    professional = _professional(db, tenant, row.professional_id)
    if professional.user_id != user.id or professional.kind.casefold() != "medico":
        raise ApiError(403, "FORBIDDEN", "Somente o prescritor vinculado pode notificar o paciente")
    patient = _patient(db, tenant, row.patient_id)
    delivery = _queue_whatsapp(db, tenant, patient, user, request, prescription_id=row.id)
    db.commit()
    db.refresh(delivery)
    return delivery


@router.post("/exam-orders/{order_id}/send-whatsapp", status_code=202)
def send_exam_order_whatsapp(
    order_id: int, request: Request,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*MEDICAL_PRESCRIBER_ROLES)),
):
    row = db.query(ExamOrder).filter_by(id=order_id, hospital_id=tenant).first()
    if row is None:
        raise not_found("Solicitação de exame")
    professional = _professional(db, tenant, row.requesting_professional_id)
    if professional.user_id != user.id or professional.kind.casefold() != "medico":
        raise ApiError(403, "FORBIDDEN", "Somente o solicitante vinculado pode notificar o paciente")
    patient = _patient(db, tenant, row.patient_id)
    delivery = _queue_whatsapp(db, tenant, patient, user, request, exam_order_id=row.id)
    db.commit()
    db.refresh(delivery)
    return delivery


@router.get("/search")
def global_search(
    q: str = Query(min_length=2, max_length=100),
    limit: int = Query(10, ge=1, le=50),
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*CLINICAL_ROLES)),
):
    term = f"%{q.strip()}%"
    patients = db.query(Patient).filter(
        Patient.hospital_id == tenant, Patient.active.is_(True),
        or_(Patient.name.ilike(term), Patient.cpf.ilike(term)),
    ).limit(limit).all()
    professionals = db.query(Professional).filter(
        Professional.hospital_id == tenant, Professional.active.is_(True),
        Professional.name.ilike(term),
    ).limit(limit).all()
    appointments = db.query(Appointment).join(
        Patient, Patient.id == Appointment.patient_id
    ).filter(
        Appointment.hospital_id == tenant,
        or_(Patient.name.ilike(term), Appointment.reason.ilike(term)),
    ).order_by(Appointment.scheduled_at.desc()).limit(limit).all()
    equipment = db.query(Equipment).filter(
        Equipment.hospital_id == tenant,
        or_(Equipment.name.ilike(term), Equipment.asset_tag.ilike(term)),
    ).limit(limit).all()
    return {
        "query": q,
        "results": {
            "patients": [{"id": x.id, "name": x.name,
                          "cpf_masked": (f"***.***.***-{x.cpf[-2:]}" if x.cpf and len(x.cpf) >= 2 else None)}
                         for x in patients],
            "professionals": [{"id": x.id, "name": x.name, "specialty": x.specialty} for x in professionals],
            "appointments": [{"id": x.id, "scheduled_at": x.scheduled_at, "status": x.status,
                              "patient_id": x.patient_id} for x in appointments],
            "equipment": [{"id": x.id, "name": x.name, "asset_tag": x.asset_tag} for x in equipment],
        },
    }
