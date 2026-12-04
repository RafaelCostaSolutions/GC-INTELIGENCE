from types import SimpleNamespace

from app.core.config import settings as app_settings

settings = SimpleNamespace(
    database_url=app_settings.database_url,
    environment=app_settings.environment,
    jwt_secret=app_settings.secret_key.get_secret_value(),
    jwt_algorithm=app_settings.jwt_algorithm,
    access_token_expire_minutes=app_settings.access_token_expire_minutes,
    refresh_token_expire_days=app_settings.refresh_token_expire_days,
    password_reset_expire_minutes=app_settings.password_reset_expire_minutes,
    auth_debug=app_settings.auth_debug and app_settings.environment != "production",
    upload_dir=app_settings.upload_dir,
    max_upload_bytes=app_settings.max_upload_bytes,
    signing_key=(
        app_settings.signing_key.get_secret_value()
        if app_settings.signing_key else None
    ),
    s3_enabled=app_settings.s3_enabled,
    s3_endpoint_url=app_settings.s3_endpoint_url,
    s3_bucket=app_settings.s3_bucket,
    s3_region=app_settings.s3_region,
)
