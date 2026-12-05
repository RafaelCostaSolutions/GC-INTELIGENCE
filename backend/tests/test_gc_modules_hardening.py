"""Regression tests for security and reliability fixes in GC-03/14."""
import socket

import pytest

from app.modules import delivery
from app.legacy.auth.service import _increment_login_attempt


def test_webhook_dns_rejects_private_address(monkeypatch):
    monkeypatch.setattr(
        delivery.socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", 443))
        ],
    )
    with pytest.raises(ValueError, match="webhook_private_destination_blocked"):
        delivery._resolve_public_addresses("attacker.example", 443)


def test_webhook_dns_rejects_mixed_public_and_private_answers(monkeypatch):
    monkeypatch.setattr(
        delivery.socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("1.1.1.1", 443)),
            (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("10.0.0.8", 443)),
        ],
    )
    with pytest.raises(ValueError, match="webhook_private_destination_blocked"):
        delivery._resolve_public_addresses("mixed.example", 443)


def test_login_rate_limit_uses_atomic_redis_script():
    class FakeRedis:
        def __init__(self):
            self.calls = []

        def eval(self, script, key_count, key, ttl):
            self.calls.append((script, key_count, key, ttl))
            return 4

    client = FakeRedis()
    assert _increment_login_attempt(client, "gc:auth:test", 900) == 4
    assert len(client.calls) == 1
    script, key_count, key, ttl = client.calls[0]
    assert "INCR" in script and "EXPIRE" in script
    assert key_count == 1 and key == "gc:auth:test" and ttl == 900
