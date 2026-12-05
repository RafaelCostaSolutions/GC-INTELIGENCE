"""Authentication business logic."""
from sqlalchemy.orm import Session
import logging
import hashlib
from redis import Redis
from app.core.config import settings as app_settings

from app.db.tenant import set_tenant_context
from app.legacy.auth.rbac import ALL_ROLES, is_valid_role
from app.legacy.auth.security import create_access_token, new_opaque_token, verify_password
from app.legacy.errors import ApiError
from app.legacy.infra.sqlalchemy.config.settings import settings
from app.legacy.infra.sqlalchemy.models.models import User
from app.legacy.infra.sqlalchemy.repositories.hospital import HospitalRepository
from app.legacy.infra.sqlalchemy.repositories.user import UserRepository
from app.legacy.schema.schemas import TokenResponse, UserOut
from app.modules.mailer import send_password_reset_email
from app.modules.audit import record_audit

_LOGIN_RATE_LIMIT_SCRIPT = """
local count = redis.call('INCR', KEYS[1])
if count == 1 then
  redis.call('EXPIRE', KEYS[1], tonumber(ARGV[1]))
end
return count
"""


def _increment_login_attempt(redis: Redis, key: str, ttl_seconds: int = 900) -> int:
    """Atomically increment attempts and set the first-hit TTL in one Redis operation."""
    return int(redis.eval(_LOGIN_RATE_LIMIT_SCRIPT, 1, key, ttl_seconds))


def _issue_tokens(db: Session, user: User) -> TokenResponse:
    set_tenant_context(db, user.hospital_id)
    access = create_access_token(user.id, user.hospital_id, user.role, user.email)
    refresh = new_opaque_token()
    UserRepository(db).store_refresh_token(user.id, user.hospital_id, refresh)
    return TokenResponse(
        access_token=access, refresh_token=refresh, token_type="bearer",
        expires_in=settings.access_token_expire_minutes * 60,
        user=UserOut.model_validate(user),
    )


def register_user(
    db: Session, *, hospital_id: int, name: str, email: str, password: str, role: str,
) -> TokenResponse:
    if not is_valid_role(role):
        raise ApiError(422, "VALIDATION_ERROR", f"Papel inválido. Use um de: {', '.join(sorted(ALL_ROLES))}")
    if HospitalRepository(db).get(hospital_id) is None:
        raise ApiError(404, "NOT_FOUND", "Instituição não encontrada")
    repo = UserRepository(db)
    if repo.get_by_email(email) is not None:
        raise ApiError(409, "CONFLICT", "Já existe um usuário com este e-mail")
    set_tenant_context(db, hospital_id)
    user = repo.create(hospital_id=hospital_id, name=name, email=email, password=password, role=role)
    record_audit(
        db, hospital_id=hospital_id, actor_user_id=None, action="user.registered",
        resource_type="user", resource_id=user.id,
        after_data={"role": user.role, "active": user.active},
    )
    db.commit()
    return _issue_tokens(db, user)


_local_login_attempts: dict[str, tuple[int, float]] = {}


def login(db: Session, email: str, password: str, ip_address: str | None = None) -> TokenResponse:
    rate_key = "gc:auth:login:" + hashlib.sha256(((ip_address or "unknown") + ":" + email.lower()).encode()).hexdigest()
    redis = None
    try:
        redis = Redis.from_url(app_settings.redis_url, socket_connect_timeout=1, socket_timeout=1)
        attempts = _increment_login_attempt(redis, rate_key, 900)
    except Exception:
        if app_settings.environment == "production":
            raise ApiError(503, "AUTH_RATE_LIMIT_UNAVAILABLE", "Autenticação temporariamente indisponível")
        import time
        count, expires = _local_login_attempts.get(rate_key, (0, time.monotonic() + 900))
        if expires <= time.monotonic():
            count, expires = 0, time.monotonic() + 900
        attempts = count + 1
        _local_login_attempts[rate_key] = (attempts, expires)
    finally:
        try:
            if redis is not None:
                redis.close()
        except Exception:
            pass
    if attempts > 10:
        raise ApiError(429, "RATE_LIMITED", "Muitas tentativas de login. Tente novamente em 15 minutos.")
    user = UserRepository(db).get_by_email(email)
    if user is None or not verify_password(password, user.password_hash) or not user.active:
        raise ApiError(401, "UNAUTHORIZED", "E-mail ou senha inválidos")
    try:
        redis = Redis.from_url(app_settings.redis_url, socket_connect_timeout=1, socket_timeout=1)
        redis.delete(rate_key)
        redis.close()
    except Exception:
        _local_login_attempts.pop(rate_key, None)
    return _issue_tokens(db, user)


def refresh(db: Session, raw_refresh: str) -> TokenResponse:
    repo = UserRepository(db)
    row = repo.get_valid_refresh(raw_refresh)
    if row is None:
        raise ApiError(401, "UNAUTHORIZED", "Refresh token inválido ou expirado")
    set_tenant_context(db, row.hospital_id)
    repo.revoke_refresh(row)
    user = repo.get_by_id(row.user_id)
    if user is None or not user.active or user.hospital_id != row.hospital_id:
        raise ApiError(401, "UNAUTHORIZED", "Usuário inativo ou não encontrado")
    return _issue_tokens(db, user)


def logout(db: Session, raw_refresh: str) -> None:
    repo = UserRepository(db)
    row = repo.get_valid_refresh(raw_refresh)
    if row is not None:
        set_tenant_context(db, row.hospital_id)
        repo.revoke_refresh(row)


def forgot_password(db: Session, email: str) -> dict:
    repo = UserRepository(db)
    user = repo.get_by_email(email)
    message = "Se o e-mail existir, enviaremos instruções de recuperação"
    if user is None or not user.active:
        return {"message": message, "reset_token": None}
    set_tenant_context(db, user.hospital_id)
    raw = new_opaque_token()
    repo.store_reset_token(user.id, user.hospital_id, raw)
    try:
        send_password_reset_email(user.email, raw)
    except Exception as exc:
        logging.getLogger("gc.auth").warning("Password recovery email delivery unavailable", extra={"error_type": type(exc).__name__})
    return {"message": message, "reset_token": raw if settings.auth_debug and app_settings.environment != "production" else None}


def reset_password(db: Session, raw_token: str, new_password: str) -> None:
    repo = UserRepository(db)
    row = repo.get_valid_reset(raw_token)
    if row is None:
        raise ApiError(400, "BAD_REQUEST", "Token de recuperação inválido ou expirado")
    set_tenant_context(db, row.hospital_id)
    user = repo.get_by_id(row.user_id)
    if user is None or user.hospital_id != row.hospital_id:
        raise ApiError(400, "BAD_REQUEST", "Token de recuperação inválido ou expirado")
    repo.complete_password_reset(user, row, new_password)
    record_audit(
        db, hospital_id=user.hospital_id, actor_user_id=user.id,
        action="auth.password_reset", resource_type="user", resource_id=user.id,
        after_data={"password_changed": True, "sessions_revoked": True},
    )
    db.commit()
