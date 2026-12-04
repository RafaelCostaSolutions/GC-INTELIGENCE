"""GC-144: consent terms, signed consents and encounter incidents."""
from fastapi.testclient import TestClient

from app.db.session import SessionLocal
from app.main import app
from app.modules.models import AuditEvent

client = TestClient(app)


def register(hospital_id: int, email: str, role: str) -> dict[str, str]:
    response = client.post("/api/v1/auth/register", json={
        "hospital_id": hospital_id, "name": "Usuária Teste", "email": email,
        "password": "senha12345", "role": role,
    })
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def setup_clinic(name: str) -> tuple[int, dict[str, str]]:
    hospital_id = client.post("/api/v1/hospitals", json={"name": name}).json()["id"]
    slug = name.replace(" ", "").lower()
    return hospital_id, register(hospital_id, f"{slug}.gestor@example.com", "gestor")


def create_term(headers: dict[str, str], version: str = "1.0") -> dict:
    response = client.post("/api/v1/consent-terms", headers=headers, json={
        "title": "Termo de sedação", "version": version,
        "content": "Autorizo a realização do procedimento com sedação.",
    })
    assert response.status_code == 201, response.text
    return response.json()


def create_encounter(hospital_id: int, manager: dict[str, str], patient_id: int, slug: str) -> int:
    doctor = register(hospital_id, f"{slug}.medico@example.com", "medico")
    professional = client.post("/api/v1/professionals", headers=manager, json={
        "name": "Dra. Paula", "kind": "medico",
    }).json()
    encounter = client.post("/api/v1/encounters", headers=doctor, json={
        "patient_id": patient_id, "professional_id": professional["id"],
    })
    assert encounter.status_code == 201, encounter.text
    return encounter.json()["id"]


def audit_actions(hospital_id: int) -> list[str]:
    with SessionLocal() as db:
        return [e.action for e in db.query(AuditEvent).filter_by(hospital_id=hospital_id).all()]


def test_term_versions_cannot_repeat_and_only_managers_create_terms():
    hospital_id, manager = setup_clinic("Consent Terms")
    create_term(manager, "1.0")
    create_term(manager, "2.0")

    duplicated = client.post("/api/v1/consent-terms", headers=manager, json={
        "title": "Termo de sedação", "version": "1.0", "content": "Outro texto do mesmo termo.",
    })
    assert duplicated.status_code == 409

    versions = [t["version"] for t in client.get("/api/v1/consent-terms", headers=manager).json()]
    assert versions == ["1.0", "2.0"]

    reception = register(hospital_id, "consentterms.recepcao@example.com", "recepcionista")
    forbidden = client.post("/api/v1/consent-terms", headers=reception, json={
        "title": "Termo", "version": "1", "content": "Texto do termo de teste.",
    })
    assert forbidden.status_code == 403


def test_signed_consent_keeps_version_date_and_signatories():
    hospital_id, manager = setup_clinic("Consent Signing")
    term = create_term(manager)
    patient = client.post("/api/v1/patients", headers=manager, json={"name": "Ana Souza"}).json()

    signed = client.post(f"/api/v1/patients/{patient['id']}/consents", headers=manager, json={
        "term_id": term["id"],
        "signatories": [
            {"name": "Ana Souza", "role": "patient", "document": "52998224725"},
            {"name": "Carlos Lima", "role": "witness"},
        ],
    })
    assert signed.status_code == 201, signed.text
    consent = signed.json()
    assert consent["term_version"] == "1.0"
    assert consent["status"] == "signed"
    assert consent["signed_at"]
    assert [s["role"] for s in consent["signatories"]] == ["patient", "witness"]

    # The consent can be consulted later
    assert client.get(f"/api/v1/consents/{consent['id']}", headers=manager).json() == consent
    listed = client.get(f"/api/v1/patients/{patient['id']}/consents", headers=manager).json()
    assert [c["id"] for c in listed] == [consent["id"]]
    assert "patient_consent.signed" in audit_actions(hospital_id)


def test_consent_needs_patient_or_guardian():
    _, manager = setup_clinic("Consent Signatories")
    term = create_term(manager)
    patient = client.post("/api/v1/patients", headers=manager, json={"name": "Bruno"}).json()

    response = client.post(f"/api/v1/patients/{patient['id']}/consents", headers=manager, json={
        "term_id": term["id"], "signatories": [{"name": "Testemunha", "role": "witness"}],
    })
    assert response.status_code == 422


def test_revoked_consent_stays_registered():
    hospital_id, manager = setup_clinic("Consent Revoke")
    term = create_term(manager)
    patient = client.post("/api/v1/patients", headers=manager, json={"name": "Clara"}).json()
    consent = client.post(f"/api/v1/patients/{patient['id']}/consents", headers=manager, json={
        "term_id": term["id"], "signatories": [{"name": "Clara", "role": "patient"}],
    }).json()

    revoked = client.post(f"/api/v1/consents/{consent['id']}/revoke", headers=manager,
                          json={"reason": "Paciente desistiu do procedimento"})
    assert revoked.status_code == 200
    assert revoked.json()["status"] == "revoked"
    assert revoked.json()["revoked_at"]

    again = client.post(f"/api/v1/consents/{consent['id']}/revoke", headers=manager,
                        json={"reason": "De novo"})
    assert again.status_code == 409
    assert "patient_consent.revoked" in audit_actions(hospital_id)


def test_other_hospital_cannot_see_terms_or_consents():
    _, manager_a = setup_clinic("Consent Tenant A")
    _, manager_b = setup_clinic("Consent Tenant B")
    term = create_term(manager_a)
    patient = client.post("/api/v1/patients", headers=manager_a, json={"name": "Diego"}).json()
    consent = client.post(f"/api/v1/patients/{patient['id']}/consents", headers=manager_a, json={
        "term_id": term["id"], "signatories": [{"name": "Diego", "role": "patient"}],
    }).json()

    assert client.get(f"/api/v1/consent-terms/{term['id']}", headers=manager_b).status_code == 404
    assert client.get(f"/api/v1/consents/{consent['id']}", headers=manager_b).status_code == 404
    assert client.get("/api/v1/consent-terms", headers=manager_b).json() == []
    cross = client.post(f"/api/v1/patients/{patient['id']}/consents", headers=manager_b, json={
        "term_id": term["id"], "signatories": [{"name": "Diego", "role": "patient"}],
    })
    assert cross.status_code == 404


def test_consent_encounter_must_belong_to_the_patient():
    hospital_id, manager = setup_clinic("Consent Encounter")
    term = create_term(manager)
    first = client.post("/api/v1/patients", headers=manager, json={"name": "Eva"}).json()
    second = client.post("/api/v1/patients", headers=manager, json={"name": "Fábio"}).json()
    encounter_id = create_encounter(hospital_id, manager, first["id"], "consentencounter")

    linked = client.post(f"/api/v1/patients/{first['id']}/consents", headers=manager, json={
        "term_id": term["id"], "encounter_id": encounter_id,
        "signatories": [{"name": "Eva", "role": "patient"}],
    })
    assert linked.status_code == 201
    assert linked.json()["encounter_id"] == encounter_id

    wrong = client.post(f"/api/v1/patients/{second['id']}/consents", headers=manager, json={
        "term_id": term["id"], "encounter_id": encounter_id,
        "signatories": [{"name": "Fábio", "role": "patient"}],
    })
    assert wrong.status_code == 422


def test_incidents_are_linked_to_the_encounter_and_audited():
    hospital_id, manager = setup_clinic("Incident Clinic")
    patient = client.post("/api/v1/patients", headers=manager, json={"name": "Gabriel"}).json()
    encounter_id = create_encounter(hospital_id, manager, patient["id"], "incidentclinic")
    nurse = register(hospital_id, "incidentclinic.enfermeira@example.com", "enfermeiro")

    created = client.post(f"/api/v1/encounters/{encounter_id}/incidents", headers=nurse, json={
        "description": "Paciente teve queda de pressão durante o procedimento.",
        "severity": "moderate", "occurred_at": "2026-12-01T10:30:00",
    })
    assert created.status_code == 201, created.text
    incident = created.json()
    assert incident["encounter_id"] == encounter_id
    assert incident["patient_id"] == patient["id"]

    updated = client.patch(f"/api/v1/incidents/{incident['id']}", headers=nurse, json={
        "actions_taken": "Soro aplicado e pressão estabilizada.",
    })
    assert updated.status_code == 200
    assert updated.json()["actions_taken"] == "Soro aplicado e pressão estabilizada."

    listed = client.get(f"/api/v1/encounters/{encounter_id}/incidents", headers=manager).json()
    assert [i["id"] for i in listed] == [incident["id"]]

    assert client.delete(f"/api/v1/incidents/{incident['id']}", headers=nurse).status_code == 200
    assert client.get(f"/api/v1/encounters/{encounter_id}/incidents", headers=manager).json() == []

    actions = audit_actions(hospital_id)
    for action in ("encounter_incident.reported", "encounter_incident.updated",
                   "encounter_incident.deactivated"):
        assert action in actions


def test_reception_cannot_report_incidents():
    hospital_id, manager = setup_clinic("Incident Roles")
    patient = client.post("/api/v1/patients", headers=manager, json={"name": "Helena"}).json()
    encounter_id = create_encounter(hospital_id, manager, patient["id"], "incidentroles")
    reception = register(hospital_id, "incidentroles.recepcao@example.com", "recepcionista")

    response = client.post(f"/api/v1/encounters/{encounter_id}/incidents", headers=reception, json={
        "description": "Tentativa sem permissão.", "severity": "low",
        "occurred_at": "2026-12-01T11:00:00",
    })
    assert response.status_code == 403
