"""GC-3 Auth acceptance tests.

Criteria:
- Login works
- Access token expires and can be renewed via refresh token
- Password recovery flow works
"""
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
import jwt

from app.legacy.infra.sqlalchemy.config.settings import settings
from app.main import app

client = TestClient(app)


def _create_hospital(name: str = "Hospital Auth") -> int:
    return client.post("/api/v1/hospitals", json={"name": name}).json()["id"]


def _register(hospital_id: int, email: str = "gestor@teste.com", password: str = "senha12345") -> dict:
    r = client.post(
        "/api/v1/auth/register",
        json={
            "hospital_id": hospital_id,
            "name": "Gestor Teste",
            "email": email,
            "password": password,
            "role": "gestor",
        },
    )
    assert r.status_code == 201, r.text
    result = r.json()
    result["refresh_token"] = r.cookies.get("gc_refresh_token")
    return result


def test_login_works():
    h = _create_hospital("H Login")
    _register(h, email="login@teste.com", password="senha12345")

    r = client.post("/api/v1/auth/login", json={"email": "login@teste.com", "password": "senha12345"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]
    assert "refresh_token" not in body
    assert r.cookies.get("gc_refresh_token")
    cookie_header = r.headers.get("set-cookie", "").lower()
    assert "httponly" in cookie_header
    assert "samesite=lax" in cookie_header
    assert "path=/api/v1/auth" in cookie_header
    assert body["expires_in"] == settings.access_token_expire_minutes * 60
    assert body["user"]["email"] == "login@teste.com"
    assert body["user"]["hospital_id"] == h

    # /auth/me with Bearer token
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200
    assert me.json()["email"] == "login@teste.com"


def test_login_rejects_wrong_password():
    h = _create_hospital("H Wrong")
    _register(h, email="wrong@teste.com", password="senha12345")
    r = client.post("/api/v1/auth/login", json={"email": "wrong@teste.com", "password": "outra"})
    assert r.status_code == 401
    assert r.json()["code"] == "UNAUTHORIZED"


def test_access_token_expires_and_refresh_renews():
    h = _create_hospital("H Refresh")
    tokens = _register(h, email="refresh@teste.com", password="senha12345")

    # Forge an already-expired access token with the same secret
    expired = jwt.encode(
        {
            "sub": str(tokens["user"]["id"]),
            "hospital_id": h,
            "role": "gestor",
            "email": "refresh@teste.com",
            "type": "access",
            "exp": datetime.now(timezone.utc) - timedelta(minutes=1),
        },
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired}"})
    assert me.status_code == 401
    assert me.json()["code"] == "UNAUTHORIZED"

    # Refresh issues a new valid pair
    r = client.post("/api/v1/auth/refresh")
    assert r.status_code == 200, r.text
    new_tokens = r.json()
    new_refresh = r.cookies.get("gc_refresh_token")
    assert new_tokens["access_token"] != tokens["access_token"]
    assert new_refresh and new_refresh != tokens["refresh_token"]  # rotated
    assert "refresh_token" not in new_tokens

    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {new_tokens['access_token']}"})
    assert me.status_code == 200

    # Old refresh token must be rejected (rotation)
    r = client.post("/api/v1/auth/refresh", cookies={"gc_refresh_token": tokens["refresh_token"]})
    assert r.status_code == 401


def test_logout_revokes_refresh():
    h = _create_hospital("H Logout")
    tokens = _register(h, email="logout@teste.com", password="senha12345")

    r = client.post("/api/v1/auth/logout")
    assert r.status_code == 200

    r = client.post("/api/v1/auth/refresh", cookies={"gc_refresh_token": tokens["refresh_token"]})
    assert r.status_code == 401


def test_forgot_and_reset_password():
    h = _create_hospital("H Reset")
    tokens = _register(h, email="reset@teste.com", password="senha12345")

    r = client.post("/api/v1/auth/forgot-password", json={"email": "reset@teste.com"})
    assert r.status_code == 200
    body = r.json()
    assert "message" in body
    # AUTH_DEBUG=true exposes the token for local testing
    assert body.get("reset_token"), "reset_token should be present when AUTH_DEBUG=true"

    r = client.post(
        "/api/v1/auth/reset-password",
        json={"token": body["reset_token"], "new_password": "novaSenha99"},
    )
    assert r.status_code == 200, r.text

    from app.db.session import SessionLocal
    from app.modules.models import AuditEvent
    audit_db = SessionLocal()
    try:
        reset_audit = audit_db.query(AuditEvent).filter_by(
            hospital_id=h, action="auth.password_reset", resource_id=str(tokens["user"]["id"])
        ).first()
        assert reset_audit is not None
    finally:
        audit_db.close()

    # Reset tokens are one-time and all existing refresh sessions are revoked.
    reused = client.post(
        "/api/v1/auth/reset-password",
        json={"token": body["reset_token"], "new_password": "outraSenha88"},
    )
    assert reused.status_code == 400
    revoked = client.post("/api/v1/auth/refresh", cookies={"gc_refresh_token": tokens["refresh_token"]})
    assert revoked.status_code == 401

    # Old password fails, new works
    assert client.post("/api/v1/auth/login", json={"email": "reset@teste.com", "password": "senha12345"}).status_code == 401
    r = client.post("/api/v1/auth/login", json={"email": "reset@teste.com", "password": "novaSenha99"})
    assert r.status_code == 200


def test_jwt_scopes_hospital_on_patients():
    """After login, patients are scoped by hospital_id inside the JWT (no X-Hospital-Id)."""
    h = _create_hospital("H Scope")
    tokens = _register(h, email="scope@teste.com", password="senha12345")
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    r = client.post("/api/v1/patients", headers=headers, json={"name": "Paciente JWT", "cpf": "529.982.247-25"})
    assert r.status_code == 201, r.text
    assert r.json()["hospital_id"] == h

    listed = client.get("/api/v1/patients", headers=headers)
    assert listed.status_code == 200
    assert len(listed.json()) == 1



def test_refresh_cookie_rejects_untrusted_origin():
    h = _create_hospital("H CSRF")
    tokens = _register(h, email="csrf@teste.com")
    response = client.post(
        "/api/v1/auth/refresh",
        cookies={"gc_refresh_token": tokens["refresh_token"]},
        headers={"Origin": "https://attacker.invalid"},
    )
    assert response.status_code == 403


def test_login_and_register_reject_untrusted_browser_origin():
    hospital_id = _create_hospital("H Origin")
    registration = client.post(
        "/api/v1/auth/register",
        headers={"Origin": "https://untrusted.invalid"},
        json={
            "hospital_id": hospital_id,
            "name": "Origin Test",
            "email": "origin-test@example.com",
            "password": "senha12345",
            "role": "gestor",
        },
    )
    assert registration.status_code == 403
    assert registration.json()["code"] == "FORBIDDEN"

    login = client.post(
        "/api/v1/auth/login",
        headers={"Origin": "https://untrusted.invalid"},
        json={"email": "missing@example.com", "password": "wrong-password"},
    )
    assert login.status_code == 403
    assert login.json()["code"] == "FORBIDDEN"
