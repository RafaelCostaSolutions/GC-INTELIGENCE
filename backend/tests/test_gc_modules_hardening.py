"""Regression tests for security, finance correctness and reliability in GC-03/14."""
import socket
from datetime import date, UTC
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.modules import delivery
from app.legacy.auth.service import _increment_login_attempt
from app.modules.router import _month_bounds, _paid_totals


def test_webhook_dns_rejects_private_address(monkeypatch):
    monkeypatch.setattr(
        delivery.socket, "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", 443))
        ],
    )
    with pytest.raises(ValueError, match="webhook_private_destination_blocked"):
        delivery._resolve_public_addresses("attacker.example", 443)


def test_webhook_dns_rejects_mixed_public_and_private_answers(monkeypatch):
    monkeypatch.setattr(
        delivery.socket, "getaddrinfo",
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


def test_finance_summary_totals_only_paid_income_and_expenses():
    rows = [
        SimpleNamespace(kind="income", amount=Decimal("125.50")),
        SimpleNamespace(kind="expense", amount=Decimal("25.25")),
        SimpleNamespace(kind="income", amount=Decimal("80.00")),
    ]
    assert _paid_totals(rows) == (Decimal("205.50"), Decimal("25.25"))


@pytest.mark.parametrize(
    ("today", "expected_start", "expected_next"),
    [
        (date(2026, 12, 5), (2026, 12, 1), (2027, 1, 1)),
        (date(2026, 2, 28), (2026, 2, 1), (2026, 3, 1)),
    ],
)
def test_month_bounds_handle_month_and_year_rollover(today, expected_start, expected_next):
    start, end = _month_bounds(today)
    assert (start.year, start.month, start.day) == expected_start
    assert (end.year, end.month, end.day) == expected_next
    assert start.tzinfo == UTC and end.tzinfo == UTC



def test_webhook_rejects_header_control_characters():
    with pytest.raises(ValueError, match="webhook_invalid_header"):
        delivery._validate_headers({"X-GC-Event": "patient.created\r\nX-Injected: yes"})


def test_webhook_accepts_valid_event_header():
    delivery._validate_headers({"X-GC-Event": "patient.created"})



def test_outbox_claims_one_event_per_tenant_in_round_robin(monkeypatch):
    from app.modules import outbox_worker

    queues = {1: [11, 12], 2: [21, 22]}
    dispatched = []
    monkeypatch.setattr(outbox_worker, "_tenant_ids", lambda: [1, 2])

    def claim(hospital_id):
        return queues[hospital_id].pop(0) if queues[hospital_id] else None

    monkeypatch.setattr(outbox_worker, "_claim_one_event", claim)
    monkeypatch.setattr(
        outbox_worker, "dispatch_event",
        lambda event_id, hospital_id: dispatched.append((hospital_id, event_id)),
    )

    assert outbox_worker.process_due_events(batch_size=4) == 4
    assert dispatched == [(1, 11), (2, 21), (1, 12), (2, 22)]
