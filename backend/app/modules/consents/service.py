# mypy: disable-error-code="arg-type, assignment"
"""Business rules for consent terms, signed consents and encounter incidents (GC-144)."""
from datetime import UTC, datetime

from fastapi import Request
from sqlalchemy.orm import Session

from app.legacy.errors import ApiError, not_found
from app.legacy.infra.sqlalchemy.models.models import Patient, User
from app.modules.audit import record_audit
from app.modules.clinical_models import Encounter
from app.modules.consents.models import (
    ConsentSignatory, ConsentTerm, EncounterIncident, PatientConsent,
)
from app.modules.consents.schemas import (
    ConsentTermCreate, IncidentCreate, IncidentUpdate, PatientConsentCreate,
    PatientConsentOut, SignatoryOut,
)


def get_patient(db: Session, tenant: int, patient_id: int) -> Patient:
    row = db.query(Patient).filter_by(id=patient_id, hospital_id=tenant, active=True).first()
    if row is None:
        raise not_found("Paciente")
    return row


def get_encounter(db: Session, tenant: int, encounter_id: int) -> Encounter:
    row = db.query(Encounter).filter_by(id=encounter_id, hospital_id=tenant).first()
    if row is None:
        raise not_found("Atendimento")
    return row


def get_term(db: Session, tenant: int, term_id: int, *, only_active: bool = True) -> ConsentTerm:
    query = db.query(ConsentTerm).filter_by(id=term_id, hospital_id=tenant)
    if only_active:
        query = query.filter_by(active=True)
    row = query.first()
    if row is None:
        raise not_found("Termo")
    return row


def create_term(db: Session, tenant: int, user: User, body: ConsentTermCreate, request: Request) -> ConsentTerm:
    title = body.title.strip()
    version = body.version.strip()
    exists = db.query(ConsentTerm).filter_by(hospital_id=tenant, title=title, version=version).first()
    if exists:
        raise ApiError(409, "CONFLICT", "Já existe um termo com esse título e versão")
    term = ConsentTerm(hospital_id=tenant, title=title, version=version,
                       content=body.content, created_by=user.id)
    db.add(term)
    db.flush()
    record_audit(db, hospital_id=tenant, actor_user_id=user.id, action="consent_term.created",
                 resource_type="consent_term", resource_id=term.id,
                 after_data={"version": version}, request=request)
    db.commit()
    db.refresh(term)
    return term


def deactivate_term(db: Session, tenant: int, user: User, term_id: int, request: Request) -> None:
    term = get_term(db, tenant, term_id)
    term.active = False
    record_audit(db, hospital_id=tenant, actor_user_id=user.id, action="consent_term.deactivated",
                 resource_type="consent_term", resource_id=term.id, request=request)
    db.commit()


def consent_out(db: Session, consent: PatientConsent) -> PatientConsentOut:
    term = db.query(ConsentTerm).filter_by(id=consent.term_id).one()
    signatories = (db.query(ConsentSignatory)
                   .filter_by(hospital_id=consent.hospital_id, consent_id=consent.id)
                   .order_by(ConsentSignatory.id).all())
    return PatientConsentOut(
        id=consent.id, patient_id=consent.patient_id, term_id=term.id,
        term_title=term.title, term_version=consent.term_version,
        encounter_id=consent.encounter_id, status=consent.status,
        signed_at=consent.signed_at, recorded_by=consent.recorded_by,
        revoked_at=consent.revoked_at, revocation_reason=consent.revocation_reason,
        signatories=[SignatoryOut.model_validate(s) for s in signatories],
    )


def sign_consent(
    db: Session, tenant: int, user: User, patient_id: int,
    body: PatientConsentCreate, request: Request,
) -> PatientConsentOut:
    get_patient(db, tenant, patient_id)
    term = get_term(db, tenant, body.term_id)
    if body.encounter_id is not None:
        encounter = get_encounter(db, tenant, body.encounter_id)
        if encounter.patient_id != patient_id:
            raise ApiError(422, "VALIDATION_ERROR", "O atendimento não pertence a este paciente")
    if not any(s.role in ("patient", "guardian") for s in body.signatories):
        raise ApiError(422, "VALIDATION_ERROR", "O termo precisa ser assinado pelo paciente ou pelo responsável")

    consent = PatientConsent(hospital_id=tenant, patient_id=patient_id, term_id=term.id,
                             encounter_id=body.encounter_id, term_version=term.version,
                             recorded_by=user.id)
    db.add(consent)
    db.flush()
    for signatory in body.signatories:
        db.add(ConsentSignatory(hospital_id=tenant, consent_id=consent.id, name=signatory.name.strip(),
                                role=signatory.role, document=signatory.document))
    record_audit(db, hospital_id=tenant, actor_user_id=user.id, action="patient_consent.signed",
                 resource_type="patient_consent", resource_id=consent.id,
                 after_data={"term_id": term.id, "term_version": term.version,
                             "signatories": len(body.signatories)},
                 request=request)
    db.commit()
    db.refresh(consent)
    return consent_out(db, consent)


def get_consent(db: Session, tenant: int, consent_id: int) -> PatientConsent:
    row = db.query(PatientConsent).filter_by(id=consent_id, hospital_id=tenant).first()
    if row is None:
        raise not_found("Consentimento")
    return row


def revoke_consent(
    db: Session, tenant: int, user: User, consent_id: int, reason: str, request: Request,
) -> PatientConsentOut:
    consent = get_consent(db, tenant, consent_id)
    if consent.status == "revoked":
        raise ApiError(409, "CONFLICT", "Este consentimento já foi revogado")
    consent.status = "revoked"
    consent.revoked_at = datetime.now(UTC)
    consent.revoked_by = user.id
    consent.revocation_reason = reason
    record_audit(db, hospital_id=tenant, actor_user_id=user.id, action="patient_consent.revoked",
                 resource_type="patient_consent", resource_id=consent.id, request=request)
    db.commit()
    db.refresh(consent)
    return consent_out(db, consent)


def report_incident(
    db: Session, tenant: int, user: User, encounter_id: int,
    body: IncidentCreate, request: Request,
) -> EncounterIncident:
    encounter = get_encounter(db, tenant, encounter_id)
    incident = EncounterIncident(hospital_id=tenant, encounter_id=encounter.id,
                                 patient_id=encounter.patient_id, reported_by=user.id,
                                 **body.model_dump())
    db.add(incident)
    db.flush()
    # Only the severity goes to the audit trail, never the clinical description.
    record_audit(db, hospital_id=tenant, actor_user_id=user.id, action="encounter_incident.reported",
                 resource_type="encounter_incident", resource_id=incident.id,
                 after_data={"encounter_id": encounter.id, "severity": incident.severity},
                 request=request)
    db.commit()
    db.refresh(incident)
    return incident


def get_incident(db: Session, tenant: int, incident_id: int) -> EncounterIncident:
    row = db.query(EncounterIncident).filter_by(id=incident_id, hospital_id=tenant, active=True).first()
    if row is None:
        raise not_found("Intercorrência")
    return row


def update_incident(
    db: Session, tenant: int, user: User, incident_id: int,
    body: IncidentUpdate, request: Request,
) -> EncounterIncident:
    incident = get_incident(db, tenant, incident_id)
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    if not changes:
        raise ApiError(422, "VALIDATION_ERROR", "Nenhum campo para alterar")
    for key, value in changes.items():
        setattr(incident, key, value)
    record_audit(db, hospital_id=tenant, actor_user_id=user.id, action="encounter_incident.updated",
                 resource_type="encounter_incident", resource_id=incident.id,
                 after_data={"changed_fields": sorted(changes)}, request=request)
    db.commit()
    db.refresh(incident)
    return incident


def deactivate_incident(db: Session, tenant: int, user: User, incident_id: int, request: Request) -> None:
    incident = get_incident(db, tenant, incident_id)
    incident.active = False
    record_audit(db, hospital_id=tenant, actor_user_id=user.id, action="encounter_incident.deactivated",
                 resource_type="encounter_incident", resource_id=incident.id, request=request)
    db.commit()
