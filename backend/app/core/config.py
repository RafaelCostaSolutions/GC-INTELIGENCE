from functools import lru_cache
from typing import Literal
from pydantic import Field, SecretStr, ValidationInfo, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")
    app_name: str = Field(default="GC Intelligence API", validation_alias="APP_NAME")
    environment: Literal["development", "test", "staging", "production"] = Field(default="development", validation_alias="APP_ENV")
    api_v1_prefix: str = Field(default="/api/v1", validation_alias="API_V1_PREFIX")
    database_url: str = Field(default="postgresql+psycopg://postgres:postgres@localhost:5432/gc_intelligence", validation_alias="DATABASE_URL")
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
    redis_url: str = "redis://localhost:6379/0"
    s3_endpoint_url: str | None = None
    s3_bucket: str = "gc-intelligence"
    s3_region: str = "sa-east-1"
    cors_origins: list[str] = ["http://localhost:5173"]

    @field_validator("secret_key")
    @classmethod
    def validate_production_secret(cls, value: SecretStr, info: ValidationInfo) -> SecretStr:
        if info.data and info.data.get("environment") == "production" and len(value.get_secret_value()) < 32:
            raise ValueError("SECRET_KEY must contain at least 32 characters in production")
        return value

@lru_cache
def get_settings() -> Settings:
    return Settings()

settings = get_settings()
