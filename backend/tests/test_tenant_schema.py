from app.legacy.infra.sqlalchemy.models.models import (
    LaudoFile, PasswordResetToken, Patient, Professional, RefreshToken, User,
)


def test_every_institution_owned_model_has_hospital_id():
    for model in (User, Patient, Professional, LaudoFile, RefreshToken, PasswordResetToken):
        assert "hospital_id" in model.__table__.columns
        assert model.__table__.columns["hospital_id"].nullable is False
