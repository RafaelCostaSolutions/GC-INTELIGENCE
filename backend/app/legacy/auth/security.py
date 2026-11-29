"""Password hashing, JWT access tokens and opaque refresh/reset tokens."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from secrets import token_urlsafe
from typing import Any
import jwt
from pwdlib import PasswordHash
from app.legacy.infra.sqlalchemy.config.settings import settings

password_hash = PasswordHash.recommended()

def hash_password(password: str) -> str:
    return password_hash.hash(password)

def verify_password(plain: str, hashed: str) -> bool:
    return password_hash.verify(plain, hashed)

def create_access_token(user_id: int, hospital_id: int, role: str, email: str) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.access_token_expire_minutes)
    payload = {"sub": str(user_id), "hospital_id": hospital_id, "role": role, "email": email, "type": "access", "jti": token_urlsafe(16), "exp": expire}
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)

def decode_access_token(token: str) -> dict[str, Any] | None:
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
        return payload if payload.get("type") == "access" else None
    except jwt.InvalidTokenError:
        return None

def new_opaque_token() -> str:
    return token_urlsafe(32)

def hash_token(raw: str) -> str:
    return sha256(raw.encode("utf-8")).hexdigest()

def refresh_expires_at() -> datetime:
    return datetime.now(timezone.utc) + timedelta(days=settings.refresh_token_expire_days)

def reset_expires_at() -> datetime:
    return datetime.now(timezone.utc) + timedelta(minutes=settings.password_reset_expire_minutes)
