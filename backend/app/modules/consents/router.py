"""HTTP routes for consent terms, signed consents and encounter incidents (GC-144)."""
from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.legacy.auth.deps import current_hospital
from app.legacy.auth.rbac import Role, require_roles
from app.legacy.infra.sqlalchemy.models.models import User
from app.modules.consents import service
from app.modules.consents.models import ConsentTerm, EncounterIncident, PatientConsent
from app.modules.consents.schemas import (
    ConsentRevoke, ConsentTermCreate, ConsentTermOut, IncidentCreate, IncidentOut,
    IncidentUpdate, PatientConsentCreate, PatientConsentOut,
)

router = APIRouter(tags=["consents"])

ALL_CLINICAL = (
    Role.ADMIN.value, Role.GESTOR.value, Role.MEDICO.value,
    Role.ENFERMEIRO.value, Role.RECEPCIONISTA.value, Role.TECNICO_LAB.value,
)
TERM_MANAGERS = (Role.ADMIN.value, Role.GESTOR.value)
CONSENT_RECORDERS = (
    Role.ADMIN.value, Role.GESTOR.value, Role.MEDICO.value,
    Role.ENFERMEIRO.value, Role.RECEPCIONISTA.value,
)
INCIDENT_REPORTERS = (Role.ADMIN.value, Role.MEDICO.value, Role.ENFERMEIRO.value)


@router.post("/consent-terms", status_code=201, response_model=ConsentTermOut)
def create_consent_term(
    body: ConsentTermCreate, request: Request, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*TERM_MANAGERS)),
) -> ConsentTerm:
    return service.create_term(db, tenant, user, body, request)


@router.get("/consent-terms", response_model=list[ConsentTermOut])
def list_consent_terms(
    title: str | None = Query(default=None, max_length=200),
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*ALL_CLINICAL)),
) -> list[ConsentTerm]:
    query = db.query(ConsentTerm).filter_by(hospital_id=tenant, active=True)
    if title:
        query = query.filter(ConsentTerm.title.ilike(f"%{title.strip()}%"))
    return query.order_by(ConsentTerm.title, ConsentTerm.version).all()


@router.get("/consent-terms/{term_id}", response_model=ConsentTermOut)
def get_consent_term(
    term_id: int, tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*ALL_CLINICAL)),
) -> ConsentTerm:
    return service.get_term(db, tenant, term_id, only_active=False)


@router.delete("/consent-terms/{term_id}")
def deactivate_consent_term(
    term_id: int, request: Request, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*TERM_MANAGERS)),
) -> dict[str, str]:
    service.deactivate_term(db, tenant, user, term_id, request)
    return {"message": "Termo desativado"}


@router.post("/patients/{patient_id}/consents", status_code=201, response_model=PatientConsentOut)
def sign_patient_consent(
    patient_id: int, body: PatientConsentCreate, request: Request,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*CONSENT_RECORDERS)),
) -> PatientConsentOut:
    return service.sign_consent(db, tenant, user, patient_id, body, request)


@router.get("/patients/{patient_id}/consents", response_model=list[PatientConsentOut])
def list_patient_consents(
    patient_id: int, tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*ALL_CLINICAL)),
) -> list[PatientConsentOut]:
    service.get_patient(db, tenant, patient_id)
    rows = (db.query(PatientConsent).filter_by(hospital_id=tenant, patient_id=patient_id)
            .order_by(PatientConsent.signed_at.desc(), PatientConsent.id.desc()).all())
    return [service.consent_out(db, row) for row in rows]


@router.get("/consents/{consent_id}", response_model=PatientConsentOut)
def get_patient_consent(
    consent_id: int, tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*ALL_CLINICAL)),
) -> PatientConsentOut:
    return service.consent_out(db, service.get_consent(db, tenant, consent_id))


@router.post("/consents/{consent_id}/revoke", response_model=PatientConsentOut)
def revoke_patient_consent(
    consent_id: int, body: ConsentRevoke, request: Request,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*CONSENT_RECORDERS)),
) -> PatientConsentOut:
    return service.revoke_consent(db, tenant, user, consent_id, body.reason, request)


@router.post("/encounters/{encounter_id}/incidents", status_code=201, response_model=IncidentOut)
def report_encounter_incident(
    encounter_id: int, body: IncidentCreate, request: Request,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*INCIDENT_REPORTERS)),
) -> EncounterIncident:
    return service.report_incident(db, tenant, user, encounter_id, body, request)


@router.get("/encounters/{encounter_id}/incidents", response_model=list[IncidentOut])
def list_encounter_incidents(
    encounter_id: int, tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*ALL_CLINICAL)),
) -> list[EncounterIncident]:
    service.get_encounter(db, tenant, encounter_id)
    return (db.query(EncounterIncident)
            .filter_by(hospital_id=tenant, encounter_id=encounter_id, active=True)
            .order_by(EncounterIncident.occurred_at).all())


@router.patch("/incidents/{incident_id}", response_model=IncidentOut)
def update_encounter_incident(
    incident_id: int, body: IncidentUpdate, request: Request,
    tenant: int = Depends(current_hospital), db: Session = Depends(get_db),
    user: User = Depends(require_roles(*INCIDENT_REPORTERS)),
) -> EncounterIncident:
    return service.update_incident(db, tenant, user, incident_id, body, request)


@router.delete("/incidents/{incident_id}")
def deactivate_encounter_incident(
    incident_id: int, request: Request, tenant: int = Depends(current_hospital),
    db: Session = Depends(get_db), user: User = Depends(require_roles(*INCIDENT_REPORTERS)),
) -> dict[str, str]:
    service.deactivate_incident(db, tenant, user, incident_id, request)
    return {"message": "Intercorrência desativada"}
