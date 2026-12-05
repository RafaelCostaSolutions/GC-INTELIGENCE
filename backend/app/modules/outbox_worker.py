"""Persistent outbox worker. Run with: python -m app.modules.outbox_worker."""
import logging
import time
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, or_, text

from app.db.session import SessionLocal
from app.db.tenant import set_tenant_context
from app.modules.delivery import dispatch_event, MAX_ATTEMPTS
from app.modules.models import IntegrationEvent

logger = logging.getLogger("gc.outbox")
LEASE_MINUTES = 10
BATCH_SIZE = 50


def _tenant_ids() -> list[int]:
    discovery = SessionLocal()
    try:
        return [int(item) for item in discovery.execute(text("SELECT id FROM hospitals ORDER BY id")).scalars().all()]
    finally:
        discovery.close()


def _claim_one_event(hospital_id: int) -> int | None:
    """Claim one row immediately before dispatch so its lease does not age in a batch."""
    db = SessionLocal()
    try:
        set_tenant_context(db, hospital_id)
        now = datetime.now(UTC)
        due = or_(
            IntegrationEvent.status == "queued",
            and_(
                IntegrationEvent.status.in_(["failed", "processing"]),
                or_(IntegrationEvent.next_attempt_at.is_(None), IntegrationEvent.next_attempt_at <= now),
            ),
        )
        row = (
            db.query(IntegrationEvent)
            .filter(
                IntegrationEvent.hospital_id == hospital_id,
                IntegrationEvent.attempts < MAX_ATTEMPTS,
                due,
            )
            .order_by(IntegrationEvent.created_at.asc())
            .with_for_update(skip_locked=True)
            .first()
        )
        if row is None:
            db.rollback()
            return None
        row.status = "processing"  # type: ignore[assignment]
        row.next_attempt_at = now + timedelta(minutes=LEASE_MINUTES)  # type: ignore[assignment]
        event_id = int(row.id)
        db.commit()
        return event_id
    except Exception:
        db.rollback()
        logger.exception("Failed to claim integration outbox event for tenant %s", hospital_id)
        return None
    finally:
        db.close()


def process_due_events(batch_size: int = BATCH_SIZE) -> int:
    if batch_size <= 0:
        return 0
    tenant_ids = _tenant_ids()
    processed = 0
    # Round-robin tenants so one institution's backlog cannot monopolize each batch.
    while processed < batch_size:
        claimed_in_round = False
        for hospital_id in tenant_ids:
            event_id = _claim_one_event(hospital_id)
            if event_id is None:
                continue
            claimed_in_round = True
            try:
                dispatch_event(event_id, hospital_id)
            except Exception:
                logger.exception("Outbox dispatch failed for event %s", event_id)
            processed += 1
            if processed >= batch_size:
                return processed
        if not claimed_in_round:
            break
    return processed


def run_forever(poll_interval: float = 2.0) -> None:
    logging.basicConfig(level=logging.INFO)
    logger.info("GC Intelligence outbox worker started")
    while True:
        try:
            count = process_due_events()
        except Exception:
            logger.exception("Outbox worker iteration failed")
            count = 0
        if count == 0:
            time.sleep(poll_interval)


if __name__ == "__main__":
    run_forever()
