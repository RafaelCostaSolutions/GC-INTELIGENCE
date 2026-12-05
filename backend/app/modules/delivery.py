# mypy: disable-error-code="assignment, arg-type, attr-defined, call-overload, var-annotated"
"""Reliable outbound webhook delivery with DNS-pinned HTTPS and HMAC."""
import base64
import hashlib
import hmac
import http.client
import ipaddress
import json
import re

import httpx
import socket
import ssl
from datetime import UTC, datetime, timedelta
from typing import cast
from urllib.parse import urlsplit

from cryptography.fernet import Fernet
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import SessionLocal
from app.db.tenant import set_tenant_context
from app.legacy.infra.sqlalchemy.models.models import Patient
from app.modules.clinical_models import CommunicationConsent, PrescriptionDelivery
from app.modules.models import IntegrationEvent, WebhookEndpoint

MAX_ATTEMPTS = 8


def _fernet() -> Fernet:
    key = base64.urlsafe_b64encode(hashlib.sha256(settings.secret_key.get_secret_value().encode()).digest())
    return Fernet(key)


def encrypt_webhook_secret(secret: str) -> str:
    return _fernet().encrypt(secret.encode()).decode()


def decrypt_webhook_secret(ciphertext: str) -> str:
    return _fernet().decrypt(ciphertext.encode()).decode()


def _resolve_public_addresses(host: str, port: int) -> list[tuple]:
    try:
        records = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError("webhook_dns_failed") from exc
    if not records:
        raise ValueError("webhook_dns_failed")
    validated = []
    for family, socktype, proto, _canonname, sockaddr in records:
        address = ipaddress.ip_address(sockaddr[0])
        if not address.is_global:
            raise ValueError("webhook_private_destination_blocked")
        validated.append((family, socktype, proto, sockaddr))
    return validated


def _validate_headers(headers: dict[str, str]) -> None:
    """Reject invalid names and control characters before serializing HTTP headers."""
    for name, value in headers.items():
        if not re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+", name) or any(
            ord(char) < 32 or ord(char) == 127 for char in value
        ):
            raise ValueError("webhook_invalid_header")


def _post_pinned_https(url: str, body: bytes, headers: dict[str, str], timeout: float = 8.0) -> int:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("webhook_requires_safe_https_url")
    host = parsed.hostname
    port = parsed.port or 443
    _validate_headers(headers)
    addresses = _resolve_public_addresses(host, port)
    context = ssl.create_default_context()
    last_error = None
    for family, socktype, proto, sockaddr in addresses:
        raw = socket.socket(family, socktype, proto)
        raw.settimeout(timeout)
        try:
            # Connect to the exact IP already validated; no second DNS lookup occurs.
            raw.connect(sockaddr)
            tls = context.wrap_socket(raw, server_hostname=host)
            path = parsed.path or "/"
            if parsed.query:
                path += "?" + parsed.query
            host_header = f"[{host}]" if ":" in host else host
            if port != 443:
                host_header += f":{port}"
            request_headers: dict[str, str] = {
                "Host": host_header,
                "Connection": "close",
                "Content-Length": str(len(body)),
                **headers,
            }
            lines = [f"POST {path} HTTP/1.1"] + [f"{key}: {value}" for key, value in request_headers.items()]
            tls.sendall(("\r\n".join(lines) + "\r\n\r\n").encode("ascii") + body)
            response = http.client.HTTPResponse(tls)
            response.begin()
            status = response.status
            response.read(1024)
            tls.close()
            if status < 200 or status >= 300:
                raise RuntimeError(f"webhook_http_status_{status}")
            return status
        except Exception as exc:
            last_error = exc
            try:
                raw.close()
            except OSError:
                pass
    raise RuntimeError("webhook_connection_failed") from last_error



def _dispatch_clinical_whatsapp(db: Session, event: IntegrationEvent, hospital_id: int) -> str | None:
    payload: dict = cast(dict, event.payload or {})
    delivery_id = payload.get("delivery_id") if isinstance(payload, dict) else None
    if not isinstance(delivery_id, int):
        return "INVALID_DELIVERY_EVENT"
    delivery = db.query(PrescriptionDelivery).filter_by(
        id=delivery_id, hospital_id=hospital_id
    ).with_for_update().first()
    if delivery is None:
        return "DELIVERY_NOT_FOUND"
    if delivery.status == "sent":
        return None
    patient = db.query(Patient).filter_by(
        id=delivery.patient_id, hospital_id=hospital_id, active=True
    ).first()
    if patient is None or not patient.phone:
        delivery.status = "failed"
        delivery.error_code = "PATIENT_PHONE_UNAVAILABLE"
        return cast(str, delivery.error_code)
    consent = db.query(CommunicationConsent).filter_by(
        hospital_id=hospital_id, patient_id=patient.id, channel="whatsapp", granted=True
    ).first()
    if consent is None:
        delivery.status = "failed"
        delivery.error_code = "WHATSAPP_CONSENT_REVOKED"
        return cast(str, delivery.error_code)
    if not settings.whatsapp_access_token or not settings.whatsapp_phone_number_id:
        delivery.status = "failed"
        delivery.error_code = "WHATSAPP_NOT_CONFIGURED"
        return cast(str, delivery.error_code)
    digits = re.sub(r"\D", "", patient.phone)
    if len(digits) < 10 or len(digits) > 15:
        delivery.status = "failed"
        delivery.error_code = "INVALID_DESTINATION"
        return cast(str, delivery.error_code)
    document_label = "prescrição" if delivery.prescription_id else "solicitação de exame"
    message = (
        f"GC Intelligence: você possui uma {document_label} disponível. "
        f"Acesse o portal seguro da instituição: {settings.frontend_base_url}"
    )
    url = (
        f"https://graph.facebook.com/{settings.whatsapp_api_version}/"
        f"{settings.whatsapp_phone_number_id}/messages"
    )
    try:
        response = httpx.post(
            url,
            headers={"Authorization": f"Bearer {settings.whatsapp_access_token.get_secret_value()}"},
            json={
                "messaging_product": "whatsapp", "to": digits, "type": "text",
                "text": {"preview_url": False, "body": message},
            },
            timeout=10.0,
        )
        response.raise_for_status()
        messages = response.json().get("messages") or []
        delivery.provider_message_id = messages[0].get("id") if messages else None
        delivery.error_code = None
        delivery.status = "sent"
        return None
    except Exception:
        delivery.status = "failed"
        delivery.error_code = "WHATSAPP_DELIVERY_FAILED"
        return cast(str, delivery.error_code)


def dispatch_event(event_id: int, hospital_id: int) -> None:
    db: Session = SessionLocal()
    try:
        set_tenant_context(db, hospital_id)
        event = db.query(IntegrationEvent).filter_by(id=event_id, hospital_id=hospital_id).first()
        if event is None or event.status == "delivered":
            return
        endpoints = db.query(WebhookEndpoint).filter_by(hospital_id=hospital_id, active=True).all()
        event_type = cast(str, event.event_type)
        matching = [endpoint for endpoint in endpoints if event_type in (endpoint.events or [])]
        failures = 0
        failure_code = "WEBHOOK_DELIVERY_FAILED"
        if event_type == "clinical.whatsapp.notification":
            delivery_error = _dispatch_clinical_whatsapp(db, event, hospital_id)
            if delivery_error:
                failures += 1
                failure_code = delivery_error
        if not matching and failures == 0:
            event.status = "delivered"
            event.next_attempt_at = None
            event.last_error_code = None
            db.commit()
            return
        body = json.dumps(
            {"id": event.id, "type": event_type,
             "occurred_at": event.created_at.isoformat() if event.created_at else None,
             "data": event.payload},
            separators=(",", ":"), ensure_ascii=False,
        ).encode()
        for endpoint in matching:
            try:
                secret = decrypt_webhook_secret(endpoint.secret_encrypted)
                signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
                _post_pinned_https(endpoint.url, body, {
                    "Content-Type": "application/json",
                    "X-GC-Event": event_type,
                    "X-GC-Event-Id": str(event.id),
                    "X-GC-Signature": "sha256=" + signature,
                })
            except Exception:
                failures += 1
        if failures == 0:
            event.status = "delivered"
            event.next_attempt_at = None
            event.last_error_code = None
        else:
            event.attempts += 1
            event.last_error_code = failure_code
            if event.attempts >= MAX_ATTEMPTS:
                event.status = "failed"
                event.next_attempt_at = None
            else:
                event.status = "failed"
                delay_minutes = min(2 ** min(event.attempts, 8), 240)
                event.next_attempt_at = datetime.now(UTC) + timedelta(minutes=delay_minutes)
        db.commit()
    finally:
        db.close()
