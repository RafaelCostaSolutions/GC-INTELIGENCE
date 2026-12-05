"""Persistent outbox worker. Run with: python -m app.modules.outbox_worker."""
import logging
import time
from datetime import UTC, datetime, timedelta
from typing import cast

from sqlalchemy import and_, or_, text
from app.db.session import SessionLocal
from app.db.tenant import set_tenant_context
from app.modules.delivery import dispatch_event, MAX_ATTEMPTS
from app.modules.models import IntegrationEvent

logger = logging.getLogger("gc.outbox")
LEASE_MINUTES = 10
BATCH_SIZE = 50


def process_due_events(batch_size: int = BATCH_SIZE) -> int:
    processed = 0
    discovery = SessionLocal()
    try:
        # The worker discovers tenant IDs, then applies RLS context before touching tenant data.
        tenant_ids = discovery.execute(text("SELECT id FROM hospitals ORDER BY id")).scalars().all()
    finally:
        discovery.close()

    for hospital_id in tenant_ids:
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
            rows = (
                db.query(IntegrationEvent)
                .filter(
                    IntegrationEvent.hospital_id == hospital_id,
                    IntegrationEvent.attempts < MAX_ATTEMPTS,
                    due,
                )
                .order_by(IntegrationEvent.created_at.asc())
                .with_for_update(skip_locked=True)
                .limit(max(1, batch_size - processed))
                .all()
            )
            claimed = []
            for row in rows:
                row.status = "processing"  # type: ignore[assignment]
                row.next_attempt_at = now + timedelta(minutes=LEASE_MINUTES)  # type: ignore[assignment]
                claimed.append(cast(int, row.id))
            db.commit()
        except Exception:
            db.rollback()
            logger.exception("Failed to claim integration outbox events")
            continue
        finally:
            db.close()

        for event_id in claimed:
            try:
                dispatch_event(event_id, hospital_id)
                processed += 1
            except Exception:
                logger.exception("Outbox dispatch failed for event %s", event_id)
            if processed >= batch_size:
                return processed
    return processed


def run_forever(poll_interval: float = 2.0) -> None:
    logger.info("GC Intelligence outbox worker started")
    while True:
        count = process_due_events()
        if count == 0:
            time.sleep(poll_interval)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run_forever()
