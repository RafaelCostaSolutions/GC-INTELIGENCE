from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session

from app.db.tenant import authentication_lookup
from app.legacy.auth.security import hash_password, hash_token, refresh_expires_at, reset_expires_at
from app.legacy.infra.sqlalchemy.models.models import PasswordResetToken, RefreshToken, User


class UserRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, user_id: int) -> Optional[User]:
        with authentication_lookup(self.db):
            return self.db.query(User).filter(User.id == user_id).first()

    def get_by_email(self, email: str) -> Optional[User]:
        with authentication_lookup(self.db):
            return self.db.query(User).filter(User.email == email.lower().strip()).first()

    def create(self, *, hospital_id: int, name: str, email: str, password: str, role: str) -> User:
        user = User(
            hospital_id=hospital_id, name=name.strip(), email=email.lower().strip(),
            password_hash=hash_password(password), role=role, active=True,
        )
        self.db.add(user)
        self.db.commit()
        self.db.refresh(user)
        return user

    def set_password(self, user: User, new_password: str) -> None:
        user.password_hash = hash_password(new_password)
        self.db.commit()

    def store_refresh_token(self, user_id: int, hospital_id: int, raw_token: str) -> RefreshToken:
        row = RefreshToken(
            user_id=user_id, hospital_id=hospital_id, token_hash=hash_token(raw_token),
            expires_at=refresh_expires_at(), revoked=False,
        )
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return row

    def get_valid_refresh(self, raw_token: str) -> Optional[RefreshToken]:
        with authentication_lookup(self.db):
            row = (
                self.db.query(RefreshToken)
                .filter(
                    RefreshToken.token_hash == hash_token(raw_token),
                    RefreshToken.revoked.is_(False),
                )
                .with_for_update()
                .first()
            )
        if row is None:
            return None
        exp = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=timezone.utc)
        return row if exp >= datetime.now(timezone.utc) else None

    def revoke_refresh(self, row: RefreshToken) -> None:
        row.revoked = True
        self.db.commit()

    def revoke_all_refresh_for_user(self, user_id: int) -> None:
        self.db.query(RefreshToken).filter(
            RefreshToken.user_id == user_id, RefreshToken.revoked.is_(False)
        ).update({"revoked": True})
        self.db.commit()

    def store_reset_token(self, user_id: int, hospital_id: int, raw_token: str) -> PasswordResetToken:
        self.db.query(PasswordResetToken).filter(
            PasswordResetToken.user_id == user_id,
            PasswordResetToken.used.is_(False),
        ).update({"used": True})
        row = PasswordResetToken(
            user_id=user_id, hospital_id=hospital_id, token_hash=hash_token(raw_token),
            expires_at=reset_expires_at(), used=False,
        )
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return row

    def get_valid_reset(self, raw_token: str) -> Optional[PasswordResetToken]:
        with authentication_lookup(self.db):
            row = (
                self.db.query(PasswordResetToken)
                .filter(
                    PasswordResetToken.token_hash == hash_token(raw_token),
                    PasswordResetToken.used.is_(False),
                )
                .with_for_update()
                .first()
            )
        if row is None:
            return None
        exp = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=timezone.utc)
        return row if exp >= datetime.now(timezone.utc) else None

    def complete_password_reset(self, user: User, row: PasswordResetToken, new_password: str) -> None:
        """Consume the reset token, change the password and revoke sessions atomically."""
        user.password_hash = hash_password(new_password)
        row.used = True
        self.db.query(RefreshToken).filter(
            RefreshToken.user_id == user.id,
            RefreshToken.revoked.is_(False),
        ).update({"revoked": True}, synchronize_session=False)
        # The caller commits the password change, token consumption, session revocation
        # and corresponding audit event as one transaction.

    def mark_reset_used(self, row: PasswordResetToken) -> None:
        row.used = True
        self.db.commit()
