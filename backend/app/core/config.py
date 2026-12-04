from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, ValidationInfo, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = Field(default="GC Intelligence API", validation_alias="APP_NAME")
    environment: Literal["development", "test", "staging", "production"] = Field(default="development", validation_alias="APP_ENV")
    api_v1_prefix: str = Field(default="/api/v1", validation_alias="API_V1_PREFIX")
    database_url: str = Field(default="postgresql+psycopg://gc_app:gc_app_dev_only@localhost:5432/gc_intelligence", validation_alias="DATABASE_URL")
    migration_database_url: str | None = Field(default=None, validation_alias="MIGRATION_DATABASE_URL")
    secret_key: SecretStr = Field(default=SecretStr("development-only-change-this-secret-key-32-chars"), validation_alias="SECRET_KEY")
    jwt_algorithm: str = Field(default="HS256", validation_alias="JWT_ALGORITHM")
    access_token_expire_minutes: int = Field(default=15, ge=1, le=1440)
    refresh_token_expire_days: int = Field(default=7, ge=1, le=90)
    password_reset_expire_minutes: int = Field(default=60, ge=1, le=1440)
    auth_debug: bool = Field(default=False, validation_alias="AUTH_DEBUG")
    auth_allow_public_registration: bool = Field(default=True, validation_alias="AUTH_ALLOW_PUBLIC_REGISTRATION")

    upload_dir: str = Field(default="./uploads", validation_alias="UPLOAD_DIR")
    max_upload_bytes: int = Field(default=10 * 1024 * 1024, validation_alias="MAX_UPLOAD_BYTES")
    signing_key: SecretStr | None = Field(default=None, validation_alias="SIGNING_KEY")

    redis_url: str = Field(default="redis://localhost:6379/0", validation_alias="REDIS_URL")\n    rate_limit_enabled: bool = Field(default=True, validation_alias="RATE_LIMIT_ENABLED")\n    rate_limit_requests_per_minute: int = Field(default=120, ge=1, le=10000, validation_alias="RATE_LIMIT_REQUESTS_PER_MINUTE")\n    rate_limit_window_seconds: int = Field(default=60, ge=1, le=3600, validation_alias="RATE_LIMIT_WINDOW_SECONDS")
    s3_enabled: bool = Field(default=False, validation_alias="S3_ENABLED")
    s3_endpoint_url: str | None = Field(default=None, validation_alias="S3_ENDPOINT_URL")
    s3_bucket: str = Field(default="gc-intelligence", validation_alias="S3_BUCKET")
    s3_region: str = Field(default="sa-east-1", validation_alias="S3_REGION")

    metrics_enabled: bool = Field(default=False, validation_alias="METRICS_ENABLED")
    metrics_token: SecretStr | None = Field(default=None, validation_alias="METRICS_TOKEN")
    cors_origins: list[str] = ["http://localhost:5173"]
    whatsapp_access_token: SecretStr | None = Field(default=None, validation_alias="WHATSAPP_ACCESS_TOKEN")
    whatsapp_phone_number_id: str | None = Field(default=None, validation_alias="WHATSAPP_PHONE_NUMBER_ID")
    whatsapp_api_version: str = Field(default="v22.0", validation_alias="WHATSAPP_API_VERSION")
    frontend_base_url: str = Field(default="http://localhost:5173", validation_alias="FRONTEND_BASE_URL")

    @field_validator("secret_key")
    @classmethod
    def validate_production_secret(cls, value: SecretStr, info: ValidationInfo) -> SecretStr:
        if info.data and info.data.get("environment") == "production" and len(value.get_secret_value()) < 32:
            raise ValueError("SECRET_KEY must contain at least 32 characters in production")
        return value

    @model_validator(mode="after")
    def validate_production_controls(self) -> Settings:
        if self.environment == "production":
            if self.signing_key is None or len(self.signing_key.get_secret_value()) < 32:
                raise ValueError("SIGNING_KEY with at least 32 characters is required in production")
            if self.auth_allow_public_registration or self.auth_debug:
                raise ValueError("Public registration and AUTH_DEBUG must be disabled in production")
            if self.metrics_enabled and (
                self.metrics_token is None
                or len(self.metrics_token.get_secret_value()) < 32
            ):
                raise ValueError("METRICS_TOKEN with at least 32 characters is required when metrics are enabled")
        if self.max_upload_bytes < 1024:
            raise ValueError("MAX_UPLOAD_BYTES must be at least 1024")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
