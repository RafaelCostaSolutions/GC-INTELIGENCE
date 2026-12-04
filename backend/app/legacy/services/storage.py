"""Validated local/S3-compatible storage with SHA-256 and HMAC signatures."""
from hashlib import sha256
from hmac import compare_digest, new as hmac_new
from pathlib import Path
from uuid import uuid4

import boto3

from app.legacy.infra.sqlalchemy.config.settings import settings


def detect_content_type(data: bytes) -> str:
    """Inspect file signatures instead of trusting the multipart Content-Type."""
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if b"\x00" not in data:
        try:
            data.decode("utf-8")
            return "text/plain"
        except UnicodeDecodeError:
            pass
    raise ValueError("unsupported_type")


def _signing_secret() -> bytes:
    if settings.signing_key:
        return settings.signing_key.encode("utf-8")
    if settings.environment != "production":
        return settings.jwt_secret.encode("utf-8")
    raise RuntimeError("SIGNING_KEY must be configured separately from JWT secrets")


def signing_key_id() -> str:
    return sha256(_signing_secret()).hexdigest()[:16]


def ensure_upload_dir() -> Path:
    path = Path(settings.upload_dir).resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path


def sha256_bytes(data: bytes) -> str:
    return sha256(data).hexdigest()


def sign_hash(file_hash: str, user_id: int) -> str:
    """HMAC-SHA256 binds the exact file hash to the signing user."""
    message = f"{file_hash}:{user_id}".encode("utf-8")
    return hmac_new(_signing_secret(), message, sha256).hexdigest()


def verify_signature(file_hash: str, user_id: int, signature: str) -> bool:
    return compare_digest(sign_hash(file_hash, user_id), signature)


def _s3_client():
    return boto3.client(
        "s3",
        region_name=settings.s3_region,
        endpoint_url=settings.s3_endpoint_url,
    )


def save_upload(data: bytes, original_filename: str, hospital_id: int) -> tuple[str, str, int]:
    if not data:
        raise ValueError("empty")
    if len(data) > settings.max_upload_bytes:
        raise ValueError("too_large")
    content_type = detect_content_type(data)
    file_hash = sha256_bytes(data)

    extension = Path(original_filename).suffix.lower()
    if len(extension) > 12 or (extension and not extension[1:].isalnum()):
        extension = ""
    object_name = f"{uuid4().hex}{extension}"
    object_key = f"institutions/{hospital_id}/laudos/{object_name}"

    if settings.s3_enabled:
        _s3_client().put_object(
            Bucket=settings.s3_bucket,
            Key=object_key,
            Body=data,
            ContentType=content_type,
            Metadata={"sha256": file_hash, "institution_id": str(hospital_id)},
            ServerSideEncryption="AES256",
        )
        stored_path = f"s3://{settings.s3_bucket}/{object_key}"
    else:
        destination = ensure_upload_dir() / f"{hospital_id}_{object_name}"
        destination.write_bytes(data)
        stored_path = str(destination)

    return stored_path, file_hash, len(data)


def read_and_hash(stored_path: str) -> str:
    if stored_path.startswith("s3://"):
        bucket_and_key = stored_path[5:]
        bucket, key = bucket_and_key.split("/", 1)
        response = _s3_client().get_object(Bucket=bucket, Key=key)
        data = response["Body"].read(settings.max_upload_bytes + 1)
        if len(data) > settings.max_upload_bytes:
            raise ValueError("stored_file_too_large")
    else:
        path = Path(stored_path).resolve()
        root = ensure_upload_dir()
        if root not in path.parents:
            raise ValueError("invalid_storage_path")
        data = path.read_bytes()
    return sha256_bytes(data)
