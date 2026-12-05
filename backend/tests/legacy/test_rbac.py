"""GC-4 RBAC acceptance tests.

- Médico does not access finance
- Recepcionista does not sign laudos
"""
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _hospital(name: str) -> int:
    return client.post("/api/v1/hospitals", json={"name": name}).json()["id"]


def _register(hospital_id: int, email: str, role: str, password: str = "senha12345") -> dict:
    r = client.post(
        "/api/v1/auth/register",
        json={
            "hospital_id": hospital_id,
            "name": role.title(),
            "email": email,
            "password": password,
            "role": role,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def _auth(tokens: dict) -> dict:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def test_medico_cannot_access_finance():
    h = _hospital("H Medico Finance")
    medico = _register(h, "medico@teste.com", "medico")
    gestor = _register(h, "gestor-fin@teste.com", "gestor")

    # Médico is blocked
    r = client.get("/api/v1/finance/summary", headers=_auth(medico))
    assert r.status_code == 403, r.text
    assert r.json()["code"] == "FORBIDDEN"
    assert "medico" in r.json()["message"]

    # Gestor is allowed
    r = client.get("/api/v1/finance/summary", headers=_auth(gestor))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["hospital_id"] == h
    assert "receita_mes" in body


def test_recepcionista_cannot_sign_laudo():
    h = _hospital("H Recep Laudo")
    recep = _register(h, "recep@teste.com", "recepcionista")
    medico = _register(h, "medico-laudo@teste.com", "medico")

    payload = {"exam_id": "EX-001", "conclusion": "Sem alterações"}

    # Recepcionista is blocked
    r = client.post("/api/v1/laudos/sign", headers=_auth(recep), json=payload)
    assert r.status_code == 403, r.text
    assert r.json()["code"] == "FORBIDDEN"
    assert "recepcionista" in r.json()["message"]

    # Médico can sign
    r = client.post("/api/v1/laudos/sign", headers=_auth(medico), json=payload)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["exam_id"] == "EX-001"
    assert body["role"] == "medico"
    assert body["message"] == "Laudo assinado com sucesso"


def test_invalid_role_on_register():
    h = _hospital("H Role")
    r = client.post(
        "/api/v1/auth/register",
        json={
            "hospital_id": h,
            "name": "X",
            "email": "x@teste.com",
            "password": "senha12345",
            "role": "superuser",
        },
    )
    assert r.status_code == 422
    assert r.json()["code"] == "VALIDATION_ERROR"


def test_admin_has_all_critical_permissions():
    h = _hospital("H Admin")
    admin = _register(h, "admin@teste.com", "admin")

    assert client.get("/api/v1/finance/summary", headers=_auth(admin)).status_code == 200
    r = client.post(
        "/api/v1/laudos/sign",
        headers=_auth(admin),
        json={"exam_id": "EX-ADM", "conclusion": "OK"},
    )
    assert r.status_code == 200



def test_gestor_can_manage_users_but_not_role_permissions():
    h = _hospital("H Gestor User Management")
    gestor = _register(h, "gestor-users@teste.com", "gestor")
    headers = _auth(gestor)

    listed = client.get("/api/v1/admin/users", headers=headers)
    assert listed.status_code == 200, listed.text

    created = client.post(
        "/api/v1/admin/users",
        headers=headers,
        json={
            "name": "Recepcionista",
            "email": "recepcao-nova@teste.com",
            "password": "senha1234567",
            "role": "recepcionista",
        },
    )
    assert created.status_code == 201, created.text

    promoted = client.post(
        "/api/v1/admin/users",
        headers=headers,
        json={
            "name": "Admin indevido",
            "email": "admin-indevido@teste.com",
            "password": "senha1234567",
            "role": "admin",
        },
    )
    assert promoted.status_code == 403

    created_user_id = created.json()["id"]
    updated = client.patch(
        f"/api/v1/admin/users/{created_user_id}",
        headers=headers,
        json={"role": "enfermeiro"},
    )
    assert updated.status_code == 200, updated.text
    assert "password_hash" not in updated.json()

    promote_existing = client.patch(
        f"/api/v1/admin/users/{created_user_id}",
        headers=headers,
        json={"role": "admin"},
    )
    assert promote_existing.status_code == 403

    self_promote = client.patch(
        f"/api/v1/admin/users/{gestor['user']['id']}",
        headers=headers,
        json={"role": "medico"},
    )
    assert self_promote.status_code == 409

    permissions = client.get("/api/v1/admin/permissions", headers=headers)
    assert permissions.status_code == 403



def test_admin_user_email_uniqueness_is_global_across_tenants():
    h1 = _hospital("H Duplicate Email 1")
    h2 = _hospital("H Duplicate Email 2")
    admin1 = _register(h1, "admin-duplicate-1@teste.com", "admin")
    admin2 = _register(h2, "admin-duplicate-2@teste.com", "admin")

    created = client.post(
        "/api/v1/admin/users",
        headers=_auth(admin1),
        json={
            "name": "Conta Compartilhada",
            "email": "same-global-email@teste.com",
            "password": "senha1234567",
            "role": "recepcionista",
        },
    )
    assert created.status_code == 201, created.text

    duplicate = client.post(
        "/api/v1/admin/users",
        headers=_auth(admin2),
        json={
            "name": "Duplicada",
            "email": "same-global-email@teste.com",
            "password": "senha1234567",
            "role": "recepcionista",
        },
    )
    assert duplicate.status_code == 409
