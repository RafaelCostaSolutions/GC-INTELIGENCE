# mypy: disable-error-code="assignment, arg-type, call-overload"
"""Outbound webhook delivery with HMAC signatures and basic SSRF defenses."""
import base64
import hashlib
import hmac
import ipaddress
import json
import socket
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse

import httpx
from cryptography.fernet import Fernet
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import SessionLocal
from app.db.tenant import set_tenant_context
from app.modules.models import IntegrationEvent, WebhookEndpoint


def _fernet() -> Fernet:
    key = base64.urlsafe_b64encode(hashlib.sha256(settings.secret_key.get_secret_value().encode()).digest())
    return Fernet(key)


def encrypt_webhook_secret(secret: str) -> str:
    return _fernet().encrypt(secret.encode()).decode()


def decrypt_webhook_secret(ciphertext: str) -> str:
    return _fernet().decrypt(ciphertext.encode()).decode()


def _assert_public_destination(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("webhook_requires_https")
    addresses = socket.getaddrinfo(parsed.hostname, parsed.port or 443, type=socket.SOCK_STREAM)
    if not addresses:
        raise ValueError("webhook_dns_failed")
    for address in addresses:
        ip = ipaddress.ip_address(address[4][0])
        if not ip.is_global:
            raise ValueError("webhook_private_destination_blocked")


def dispatch_event(event_id: int, hospital_id: int) -> None:
    db: Session = SessionLocal()
    try:
        set_tenant_context(db, hospital_id)
        event = db.query(IntegrationEvent).filter_by(id=event_id, hospital_id=hospital_id).first()
        if event is None:
            return
        endpoints = db.query(WebhookEndpoint).filter_by(hospital_id=hospital_id, active=True).all()
        matching = [endpoint for endpoint in endpoints if event.event_type in (endpoint.events or [])]
        if not matching:
            event.status = "delivered"
            db.commit()
            return
        body = json.dumps({"id": event.id, "type": event.event_type, "occurred_at": event.created_at.isoformat() if event.created_at else None, "data": event.payload}, separators=(",", ":"), ensure_ascii=False).encode()
        delivered = 0
        for endpoint in matching:
            try:
                _assert_public_destination(endpoint.url)
                secret = decrypt_webhook_secret(endpoint.secret_encrypted)
                signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
                response = httpx.post(endpoint.url, content=body, headers={"Content-Type": "application/json", "X-GC-Event": event.event_type, "X-GC-Event-Id": str(event.id), "X-GC-Signature": "sha256=" + signature}, timeout=8.0, follow_redirects=False, trust_env=False)
                response.raise_for_status()
                delivered += 1
            except Exception:
                event.attempts += 1
                event.last_error_code = "WEBHOOK_DELIVERY_FAILED"
        if delivered == len(matching):
            event.status = "delivered"
            event.last_error_code = None
        else:
            event.status = "failed"
            event.next_attempt_at = datetime.now(UTC) + timedelta(minutes=min(2 ** min(event.attempts, 8), 240))
        db.commit()
    finally:
        db.close()
