# mypy: disable-error-code="no-untyped-def, var-annotated, arg-type, assignment, attr-defined, union-attr"
"""LGPD governance, laboratory patient journey and cross-sector maintenance impact APIs."""
from __future__ import annotations

import hashlib
import hmac
import re
from datetime import UTC, datetime, timedelta
from typing import Literal

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import SessionLocal, get_db
from app.db.tenant import set_tenant_context
from app.legacy.auth.deps import current_hospital
from app.legacy.auth.rbac import Role, require_roles
from app.legacy.errors import ApiError, not_found
from app.legacy.infra.sqlalchemy.models.models import Patient, User
from app.modules.audit import record_audit
from app.modules.clinical_models import Appointment, CommunicationConsent
from app.modules.lab_models import LabCollectionAppointment, LabOrder, LabSpecimen
from app.modules.operations_models import PreventiveMaintenance
from app.modules.privacy_messaging_models import (
    DataSubjectRequest, LabPatientJourneyMessage, MaintenanceImpact,
    ProcessingActivity, ProcessingActivityEvent, ProcessingConsent,
)

router = APIRouter(tags=["privacy-messaging"])
MANAGERS = (Role.ADMIN.value, Role.GESTOR.value)
CLINICAL = MANAGERS + (Role.MEDICO.value, Role.ENFERMEIRO.value, Role.RECEPCIONISTA.value, Role.TECNICO_LAB.value)
LEGAL_BASES = {
    "consent", "contract", "legal_obligation", "health_protection", "public_policy",
    "legitimate_interest", "credit_protection", "court", "research", "life", "regular_rights",
}
MESSAGE_TEMPLATES = {
    "booking_received": "Recebemos sua solicitação de agendamento. Nossa equipe confirmará os detalhes em breve.",
    "appointment_reminder": "Lembrete: você possui um atendimento laboratorial agendado. Consulte os detalhes no portal da instituição.",
    "appointment_confirmation": "Seu agendamento laboratorial foi confirmado. Consulte os detalhes no portal da instituição.",
    "queue_update": "Há uma atualização sobre sua posição/etapa de atendimento. Consulte o portal da instituição.",
    "result_available": "Seu resultado laboratorial está disponível no portal seguro da instituição. Não responda com informações clínicas.",
    "recollection_required": "É necessário entrar em contato com a instituição sobre uma nova coleta. Nossa equipe poderá orientar você.",
    "satisfaction_request": "Gostaríamos de conhecer sua experiência. Acesse o portal da instituição para responder à pesquisa.",
}


def _audit(db: Session, tenant: int, user: User, request: Request, action: str,
           resource: str, rid: int | str, metadata: dict | None = None) -> None:
    record_audit(db, hospital_id=tenant, actor_user_id=user.id, action=action,
                 resource_type=resource, resource_id=rid, after_data=metadata, request=request)


def _privacy_event(db: Session, tenant: int, patient_id: int | None, purpose: str,
                   legal_basis: str, action: str, resource: str, resource_id: int | str,
                   user: User, metadata: dict | None = None) -> None:
    db.add(ProcessingActivityEvent(
        hospital_id=tenant, patient_id=patient_id, purpose_code=purpose,
        legal_basis=legal_basis, action=action, resource_type=resource,
        resource_id=str(resource_id), actor_user_id=user.id, metadata_json=metadata or {},
    ))


def _patient(db: Session, tenant: int, patient_id: int) -> Patient:
    row = db.query(Patient).filter_by(id=patient_id, hospital_id=tenant, active=True).first()
    if row is None:
        raise not_found("Paciente")
    return row


def _mask_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone)
    return f"***{digits[-4:]}" if len(digits) >= 4 else "***"


class ProcessingActivityIn(BaseModel):
    purpose_code: str = Field(pattern=r"^[a-z][a-z0-9_]{2,79}$")
    purpose: str = Field(min_length=5, max_length=240)
    legal_basis: str = Field(min_length=3, max_length=40)
    data_categories: list[str] = Field(default_factory=list, max_length=30)
    retention_days: int | None = Field(default=None, ge=1, le=36500)
    owner_department: str | None = Field(default=None, max_length=120)
    active: bool = True


class ProcessingConsentIn(BaseModel):
    purpose_code: str = Field(min_length=3, max_length=80)
    consent_version: str = Field(min_length=1, max_length=40)
    granted: bool
    source: Literal["institutional", "portal", "paper", "whatsapp"] = "institutional"


class DataSubjectRequestIn(BaseModel):
    patient_id: int | None = Field(default=None, gt=0)
    request_type: Literal["access", "correction", "deletion", "portability", "objection", "information"]
    request_summary: str = Field(min_length=5, max_length=500)


class DataSubjectRequestUpdate(BaseModel):
    status: Literal["identity_verification", "in_progress", "legal_review", "completed", "rejected"]
    resolution_summary: str | None = Field(default=None, max_length=1000)
    assigned_to: int | None = Field(default=None, gt=0)


class JourneyMessageIn(BaseModel):
    patient_id: int = Field(gt=0)
    order_id: int | None = Field(default=None, gt=0)
    collection_appointment_id: int | None = Field(default=None, gt=0)
    event_type: Literal["booking_received", "appointment_reminder", "appointment_confirmation",
                        "queue_update", "result_available", "recollection_required", "satisfaction_request"]


class HandoffIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)
    assigned_team: str = Field(default="atendimento", max_length=80)


class MaintenanceImpactIn(BaseModel):
    sector: Literal["clinic", "laboratory"]
    affected_service: str = Field(min_length=2, max_length=180)
    expected_delay_minutes: int = Field(default=0, ge=0, le=10080)
    order_id: int | None = Field(default=None, gt=0)
    appointment_id: int | None = Field(default=None, gt=0)
    impact_note: str | None = Field(default=None, max_length=500)


class MaintenanceImpactUpdate(BaseModel):
    status: Literal["mitigated", "closed"]
    impact_note: str | None = Field(default=None, max_length=500)


@router.post("/privacy/processing-activities", status_code=201)
def create_processing_activity(
    body: ProcessingActivityIn, request: Request, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS)),
):
    if body.legal_basis not in LEGAL_BASES:
        raise ApiError(422, "INVALID_LEGAL_BASIS", "Base legal não reconhecida")
    row = db.query(ProcessingActivity).filter_by(
        hospital_id=tenant, purpose_code=body.purpose_code,
    ).first()
    if row:
        raise ApiError(409, "PURPOSE_ALREADY_EXISTS", "Finalidade já cadastrada; atualize a atividade existente")
    row = ProcessingActivity(hospital_id=tenant, created_by=user.id, **body.model_dump())
    db.add(row)
    db.flush()
    _audit(db, tenant, user, request, "privacy.processing_activity.created",
           "processing_activity", row.id, {"purpose_code": row.purpose_code, "legal_basis": row.legal_basis})
    db.commit()
    db.refresh(row)
    return row


@router.patch("/privacy/processing-activities/{purpose_code}")
def update_processing_activity(
    purpose_code: str, body: ProcessingActivityIn, request: Request,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*MANAGERS)),
):
    row = db.query(ProcessingActivity).filter_by(
        hospital_id=tenant, purpose_code=purpose_code,
    ).first()
    if row is None:
        raise not_found("Atividade de tratamento")
    if body.purpose_code != purpose_code:
        raise ApiError(422, "PURPOSE_CODE_IMMUTABLE", "O código da finalidade não pode ser alterado")
    if body.legal_basis not in LEGAL_BASES:
        raise ApiError(422, "INVALID_LEGAL_BASIS", "Base legal não reconhecida")
    for key, value in body.model_dump(exclude={"purpose_code"}).items():
        setattr(row, key, value)
    _audit(db, tenant, user, request, "privacy.processing_activity.updated",
           "processing_activity", row.id, {"purpose_code": row.purpose_code, "legal_basis": row.legal_basis})
    db.commit()
    db.refresh(row)
    return row


@router.get("/privacy/processing-activities")
def list_processing_activities(
    include_inactive: bool = False, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS)),
):
    query = db.query(ProcessingActivity).filter_by(hospital_id=tenant)
    if not include_inactive:
        query = query.filter_by(active=True)
    return query.order_by(ProcessingActivity.purpose_code).all()


@router.post("/privacy/patients/{patient_id}/consents", status_code=201)
def record_processing_consent(
    patient_id: int, body: ProcessingConsentIn, request: Request,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*CLINICAL)),
):
    _patient(db, tenant, patient_id)
    activity = db.query(ProcessingActivity).filter_by(
        hospital_id=tenant, purpose_code=body.purpose_code, active=True,
    ).first()
    if activity is None:
        raise not_found("Finalidade de tratamento")
    if activity.legal_basis != "consent":
        raise ApiError(409, "CONSENT_NOT_LEGAL_BASIS", "A atividade não utiliza consentimento como base legal")
    for previous in db.query(ProcessingConsent).filter_by(
        hospital_id=tenant, patient_id=patient_id, purpose_code=body.purpose_code, status="granted",
    ).all():
        previous.status = "revoked"
        previous.revoked_at = datetime.now(UTC)
        previous.revoked_by = user.id
        previous.revocation_reason = "Substituído por novo registro de consentimento"
    row = ProcessingConsent(
        hospital_id=tenant, patient_id=patient_id, purpose_code=body.purpose_code,
        legal_basis=activity.legal_basis, consent_version=body.consent_version,
        status="granted" if body.granted else "denied", source=body.source,
        recorded_by=user.id, revoked_at=None if body.granted else datetime.now(UTC),
        revoked_by=None if body.granted else user.id,
        revocation_reason=None if body.granted else "Consentimento não concedido",
    )
    db.add(row)
    db.flush()
    _privacy_event(db, tenant, patient_id, body.purpose_code, activity.legal_basis,
                   "consent_granted" if body.granted else "consent_denied",
                   "processing_consent", row.id, user, {"version": body.consent_version, "source": body.source})
    _audit(db, tenant, user, request, "privacy.processing_consent.recorded",
           "processing_consent", row.id, {"purpose_code": body.purpose_code, "granted": body.granted})
    db.commit()
    db.refresh(row)
    return row


@router.get("/privacy/patients/{patient_id}/consents")
def list_processing_consents(
    patient_id: int, tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*CLINICAL)),
):
    _patient(db, tenant, patient_id)
    return db.query(ProcessingConsent).filter_by(
        hospital_id=tenant, patient_id=patient_id,
    ).order_by(ProcessingConsent.recorded_at.desc()).all()


@router.post("/privacy/consents/{consent_id}/revoke")
def revoke_processing_consent(
    consent_id: int, reason: str = Query(min_length=3, max_length=500),
    request: Request = None, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*CLINICAL)),
):
    row = db.query(ProcessingConsent).filter_by(id=consent_id, hospital_id=tenant).first()
    if row is None:
        raise not_found("Consentimento de tratamento")
    if row.status == "revoked":
        raise ApiError(409, "CONSENT_ALREADY_REVOKED", "Consentimento já revogado")
    row.status = "revoked"
    row.revoked_at = datetime.now(UTC)
    row.revoked_by = user.id
    row.revocation_reason = reason
    _privacy_event(db, tenant, row.patient_id, row.purpose_code, row.legal_basis,
                   "consent_revoked", "processing_consent", row.id, user, {"reason": reason})
    if request is not None:
        _audit(db, tenant, user, request, "privacy.processing_consent.revoked",
               "processing_consent", row.id, {"purpose_code": row.purpose_code})
    db.commit()
    db.refresh(row)
    return row


@router.post("/privacy/data-subject-requests", status_code=201)
def create_data_subject_request(
    body: DataSubjectRequestIn, request: Request, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*MANAGERS)),
):
    if body.patient_id is not None:
        _patient(db, tenant, body.patient_id)
    now = datetime.now(UTC)
    row = DataSubjectRequest(
        hospital_id=tenant, patient_id=body.patient_id, request_type=body.request_type,
        request_summary=body.request_summary, due_at=now + timedelta(days=15), created_by=user.id,
    )
    db.add(row)
    db.flush()
    _privacy_event(db, tenant, body.patient_id, "data_subject_rights", "legal_obligation",
                   "request_received", "data_subject_request", row.id, user,
                   {"request_type": body.request_type, "status": row.status})
    _audit(db, tenant, user, request, "privacy.data_subject_request.created",
           "data_subject_request", row.id, {"request_type": row.request_type, "due_at": row.due_at.isoformat()})
    db.commit()
    db.refresh(row)
    return row


@router.get("/privacy/data-subject-requests")
def list_data_subject_requests(
    status: str | None = None, patient_id: int | None = None,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*MANAGERS)),
):
    query = db.query(DataSubjectRequest).filter_by(hospital_id=tenant)
    if status:
        query = query.filter_by(status=status)
    if patient_id:
        query = query.filter_by(patient_id=patient_id)
    return query.order_by(DataSubjectRequest.requested_at.desc()).limit(500).all()


@router.patch("/privacy/data-subject-requests/{request_id}")
def update_data_subject_request(
    request_id: int, body: DataSubjectRequestUpdate, request: Request,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*MANAGERS)),
):
    row = db.query(DataSubjectRequest).filter_by(id=request_id, hospital_id=tenant).first()
    if row is None:
        raise not_found("Solicitação do titular")
    if body.status == "completed" and not body.resolution_summary:
        raise ApiError(422, "RESOLUTION_REQUIRED", "Informe a resolução antes de concluir")
    if row.request_type == "deletion" and body.status == "completed" and row.status != "legal_review":
        raise ApiError(409, "LEGAL_REVIEW_REQUIRED", "Pedido de eliminação só pode ser encerrado após revisão de retenção e aprovação jurídica")
    row.status = body.status
    if body.assigned_to is not None:
        assignee = db.query(User).filter_by(id=body.assigned_to, hospital_id=tenant, active=True).first()
        if assignee is None:
            raise not_found("Responsável")
        row.assigned_to = assignee.id
    if body.resolution_summary is not None:
        row.resolution_summary = body.resolution_summary
    if body.status in ("completed", "rejected"):
        row.completed_at = datetime.now(UTC)
    _privacy_event(db, tenant, row.patient_id, "data_subject_rights", "legal_obligation",
                   "request_status_changed", "data_subject_request", row.id, user,
                   {"status": body.status})
    _audit(db, tenant, user, request, "privacy.data_subject_request.updated",
           "data_subject_request", row.id, {"status": body.status})
    db.commit()
    db.refresh(row)
    return row


@router.get("/privacy/processing-events")
def list_processing_events(
    patient_id: int | None = None, purpose_code: str | None = None,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*MANAGERS)),
):
    query = db.query(ProcessingActivityEvent).filter_by(hospital_id=tenant)
    if patient_id:
        query = query.filter_by(patient_id=patient_id)
    if purpose_code:
        query = query.filter_by(purpose_code=purpose_code)
    return query.order_by(ProcessingActivityEvent.occurred_at.desc()).limit(500).all()


def _deliver_journey_message(message_id: int, tenant: int, phone: str, text: str) -> None:
    session = SessionLocal()
    try:
        set_tenant_context(session, tenant)
        row = session.query(LabPatientJourneyMessage).filter_by(
            id=message_id, hospital_id=tenant,
        ).first()
        if row is None:
            return
        communication = session.query(CommunicationConsent).filter_by(
            hospital_id=tenant, patient_id=row.patient_id, channel="whatsapp", granted=True,
        ).first()
        processing = session.query(ProcessingConsent).filter_by(
            hospital_id=tenant, patient_id=row.patient_id,
            purpose_code="lab_patient_communications", status="granted",
        ).first()
        if communication is None or processing is None:
            row.status = "opted_out"
            row.error_code = "CONSENT_REVOKED_OR_MISSING"
            session.commit()
            return
        if not settings.whatsapp_access_token or not settings.whatsapp_phone_number_id:
            row.status = "failed"
            row.error_code = "WHATSAPP_NOT_CONFIGURED"
            session.commit()
            return
        digits = re.sub(r"\D", "", phone)
        if len(digits) < 10 or len(digits) > 15:
            row.status = "failed"
            row.error_code = "INVALID_DESTINATION"
            session.commit()
            return
        url = f"https://graph.facebook.com/{settings.whatsapp_api_version}/{settings.whatsapp_phone_number_id}/messages"
        try:
            response = httpx.post(
                url,
                headers={"Authorization": f"Bearer {settings.whatsapp_access_token.get_secret_value()}"},
                json={"messaging_product": "whatsapp", "to": digits, "type": "text",
                      "text": {"preview_url": False, "body": text}},
                timeout=10.0,
            )
            response.raise_for_status()
            messages = response.json().get("messages") or []
            row.provider_message_id = messages[0].get("id") if messages else None
            row.status = "sent" if row.provider_message_id else "failed"
            row.error_code = None if row.provider_message_id else "PROVIDER_RESPONSE_MISSING_ID"
        except Exception:
            row.status = "failed"
            row.error_code = "WHATSAPP_DELIVERY_FAILED"
        session.commit()
    finally:
        session.close()


@router.post("/lab/patient-journey/messages", status_code=202)
def create_lab_journey_message(
    body: JourneyMessageIn, background: BackgroundTasks, request: Request,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*CLINICAL)),
):
    patient = _patient(db, tenant, body.patient_id)
    if not patient.phone:
        raise ApiError(422, "PATIENT_PHONE_MISSING", "Paciente não possui telefone cadastrado")
    communication = db.query(CommunicationConsent).filter_by(
        hospital_id=tenant, patient_id=patient.id, channel="whatsapp", granted=True,
    ).first()
    processing = db.query(ProcessingConsent).filter_by(
        hospital_id=tenant, patient_id=patient.id,
        purpose_code="lab_patient_communications", status="granted",
    ).first()
    if communication is None or processing is None:
        raise ApiError(403, "WHATSAPP_CONSENT_REQUIRED", "Consentimento de comunicação e finalidade LGPD são obrigatórios")
    order = None
    if body.order_id is not None:
        order = db.query(LabOrder).filter_by(id=body.order_id, hospital_id=tenant, patient_id=patient.id).first()
        if order is None:
            raise not_found("Pedido laboratorial")
    collection = None
    if body.collection_appointment_id is not None:
        collection = db.query(LabCollectionAppointment).filter_by(
            id=body.collection_appointment_id, hospital_id=tenant,
        ).first()
        if collection is None or (order is not None and collection.order_id != order.id):
            raise not_found("Agendamento de coleta")
        if order is None:
            order = db.query(LabOrder).filter_by(
                id=collection.order_id, hospital_id=tenant, patient_id=patient.id,
            ).first()
            if order is None:
                raise not_found("Pedido laboratorial")
    if body.event_type in ("queue_update", "result_available", "recollection_required", "satisfaction_request") and order is None:
        raise ApiError(422, "LAB_ORDER_REQUIRED", "Este evento exige um pedido laboratorial vinculado")
    if body.event_type in ("appointment_reminder", "appointment_confirmation") and collection is None:
        raise ApiError(422, "COLLECTION_APPOINTMENT_REQUIRED", "Lembrete e confirmação exigem agendamento de coleta")
    if body.event_type in ("result_available", "satisfaction_request") and order.status != "completed":
        raise ApiError(409, "LAB_ORDER_NOT_COMPLETED", "O pedido ainda não foi concluído")
    if body.event_type == "recollection_required":
        recollection = db.query(LabSpecimen).filter_by(
            hospital_id=tenant, order_id=order.id, status="recollect_required",
        ).first()
        if recollection is None:
            raise ApiError(409, "RECOLLECTION_NOT_REQUIRED", "Não há amostra marcada para recoleta")
    template = MESSAGE_TEMPLATES[body.event_type]
    row = LabPatientJourneyMessage(
        hospital_id=tenant, patient_id=patient.id, order_id=order.id if order else None,
        collection_appointment_id=collection.id if collection else None,
        event_type=body.event_type, destination_masked=_mask_phone(patient.phone),
        message_template=body.event_type, requested_by=user.id,
        status="queued" if settings.whatsapp_access_token and settings.whatsapp_phone_number_id else "failed",
        error_code=None if settings.whatsapp_access_token and settings.whatsapp_phone_number_id else "WHATSAPP_NOT_CONFIGURED",
        context_json={"consent_id": communication.id, "processing_consent_id": processing.id},
    )
    db.add(row)
    db.flush()
    _privacy_event(db, tenant, patient.id, "lab_patient_communications", "consent",
                   "message_requested", "lab_patient_journey_message", row.id,
                   user, {"event_type": body.event_type, "channel": "whatsapp"})
    _audit(db, tenant, user, request, "lab.patient_journey.message_requested",
           "lab_patient_journey_message", row.id, {"event_type": body.event_type, "destination": row.destination_masked})
    if row.status == "queued":
        background.add_task(_deliver_journey_message, row.id, tenant, patient.phone, f"GC Intelligence: {template}")
    db.commit()
    db.refresh(row)
    return row


@router.get("/lab/patient-journey")
def list_lab_patient_journey(
    patient_id: int | None = None, order_id: int | None = None,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*CLINICAL)),
):
    query = db.query(LabPatientJourneyMessage).filter_by(hospital_id=tenant)
    if patient_id is not None:
        _patient(db, tenant, patient_id)
        query = query.filter_by(patient_id=patient_id)
    if order_id is not None:
        order = db.query(LabOrder).filter_by(id=order_id, hospital_id=tenant).first()
        if order is None:
            raise not_found("Pedido laboratorial")
        query = query.filter_by(order_id=order_id)
    return query.order_by(LabPatientJourneyMessage.created_at.desc()).limit(500).all()


@router.post("/lab/patient-journey/{message_id}/handoff")
def handoff_lab_journey(
    message_id: int, body: HandoffIn, request: Request,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*CLINICAL)),
):
    row = db.query(LabPatientJourneyMessage).filter_by(id=message_id, hospital_id=tenant).first()
    if row is None:
        raise not_found("Mensagem da jornada")
    row.status = "human_handoff"
    row.context_json = {**(row.context_json or {}), "handoff_reason": body.reason,
                        "assigned_team": body.assigned_team, "handed_off_at": datetime.now(UTC).isoformat()}
    _audit(db, tenant, user, request, "lab.patient_journey.handoff",
           "lab_patient_journey_message", row.id, {"assigned_team": body.assigned_team})
    db.commit()
    db.refresh(row)
    return {"message": row, "context_preserved": True}


@router.post("/lab/patient-journey/{message_id}/opt-out")
def opt_out_lab_journey(
    message_id: int, request: Request, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*CLINICAL)),
):
    row = db.query(LabPatientJourneyMessage).filter_by(id=message_id, hospital_id=tenant).first()
    if row is None:
        raise not_found("Mensagem da jornada")
    communication = db.query(CommunicationConsent).filter_by(
        hospital_id=tenant, patient_id=row.patient_id, channel="whatsapp",
    ).first()
    if communication:
        communication.granted = False
        communication.recorded_by = user.id
        communication.recorded_at = datetime.now(UTC)
    for consent in db.query(ProcessingConsent).filter_by(
        hospital_id=tenant, patient_id=row.patient_id,
        purpose_code="lab_patient_communications", status="granted",
    ).all():
        consent.status = "revoked"
        consent.revoked_at = datetime.now(UTC)
        consent.revoked_by = user.id
        consent.revocation_reason = "Opt-out de comunicação"
    row.status = "opted_out"
    _privacy_event(db, tenant, row.patient_id, "lab_patient_communications", "consent",
                   "communication_opt_out", "lab_patient_journey_message", row.id, user)
    _audit(db, tenant, user, request, "lab.patient_journey.opt_out",
           "lab_patient_journey_message", row.id, {"channel": "whatsapp"})
    db.commit()
    db.refresh(row)
    return {"message": row, "future_messages_blocked": True}


@router.post("/maintenance/{maintenance_id}/impacts", status_code=201)
def create_maintenance_impact(
    maintenance_id: int, body: MaintenanceImpactIn, request: Request,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*MANAGERS)),
):
    maintenance = db.query(PreventiveMaintenance).filter_by(
        id=maintenance_id, hospital_id=tenant,
    ).first()
    if maintenance is None:
        raise not_found("Chamado de manutenção")
    if body.sector == "laboratory" and body.order_id is None:
        raise ApiError(422, "LAB_ORDER_REQUIRED", "Impacto no Laboratório exige pedido laboratorial vinculado")
    if body.sector == "clinic" and body.appointment_id is None:
        raise ApiError(422, "APPOINTMENT_REQUIRED", "Impacto na Clínica exige agendamento vinculado")
    if body.order_id is not None:
        order = db.query(LabOrder).filter_by(id=body.order_id, hospital_id=tenant).first()
        if order is None:
            raise not_found("Pedido laboratorial")
    if body.appointment_id is not None:
        appointment = db.query(Appointment).filter_by(
            id=body.appointment_id, hospital_id=tenant,
        ).first()
        if appointment is None:
            raise not_found("Agendamento clínico")
    row = MaintenanceImpact(hospital_id=tenant, maintenance_id=maintenance.id,
                            created_by=user.id, **body.model_dump())
    db.add(row)
    db.flush()
    _audit(db, tenant, user, request, "maintenance.impact.created",
           "maintenance_impact", row.id, {"sector": row.sector, "expected_delay_minutes": row.expected_delay_minutes})
    db.commit()
    db.refresh(row)
    return row


@router.get("/clinic-lab/maintenance-impacts")
def list_maintenance_impacts(
    sector: Literal["clinic", "laboratory"] | None = None,
    status: Literal["open", "mitigated", "closed"] | None = None,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*CLINICAL)),
):
    query = db.query(MaintenanceImpact).filter_by(hospital_id=tenant)
    if sector:
        query = query.filter_by(sector=sector)
    if status:
        query = query.filter_by(status=status)
    return query.order_by(MaintenanceImpact.created_at.desc()).limit(500).all()


@router.patch("/maintenance-impacts/{impact_id}")
def update_maintenance_impact(
    impact_id: int, body: MaintenanceImpactUpdate, request: Request,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*MANAGERS)),
):
    row = db.query(MaintenanceImpact).filter_by(id=impact_id, hospital_id=tenant).first()
    if row is None:
        raise not_found("Impacto de manutenção")
    row.status = body.status
    if body.impact_note is not None:
        row.impact_note = body.impact_note
    _audit(db, tenant, user, request, "maintenance.impact.updated",
           "maintenance_impact", row.id, {"status": row.status})
    db.commit()
    db.refresh(row)
    return row
