"""Transactional outbox_events watermark consumer reading Phase 1 events safely (docs/12 §4)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from ai_enhancement.config import ai_now
from ai_enhancement.db import AiOutboxOffset


def poll_outbox_events(
    *,
    phase1_ro_engine: Engine,
    ai_session: Session,
    consumer_name: str = "stage2_analytics",
    batch_limit: int = 200,
) -> dict[str, Any]:
    """Read committed outbox_events strictly below pg_snapshot_xmin without touching operational tables."""
    cursor = ai_session.get(AiOutboxOffset, consumer_name)
    last_id = int(cursor.last_event_id) if cursor is not None else 0

    with phase1_ro_engine.connect() as conn:
        rows = (
            conn.execute(
                text(
                    """
                SELECT id, event_type, aggregate_type, aggregate_id, aggregate_code,
                       occurred_at, actor_type, actor_user_id, payload, txid
                FROM outbox_events
                WHERE id > :last_id
                  AND txid < pg_snapshot_xmin(pg_current_snapshot())::text::bigint
                ORDER BY id ASC
                LIMIT :limit
                """
                ),
                {"last_id": last_id, "limit": batch_limit},
            )
            .mappings()
            .all()
        )

    events = [dict(r) for r in rows]
    counts: dict[str, int] = {}
    max_id = last_id
    max_txid = int(cursor.last_txid) if cursor is not None else 0
    for ev in events:
        etype = str(ev["event_type"])
        counts[etype] = counts.get(etype, 0) + 1
        max_id = max(max_id, int(ev["id"]))
        max_txid = max(max_txid, int(ev["txid"]))

    if cursor is None:
        cursor = AiOutboxOffset(
            consumer_name=consumer_name,
            last_event_id=max_id,
            last_txid=max_txid,
            updated_at=ai_now(),
        )
        ai_session.add(cursor)
    else:
        cursor.last_event_id = max_id
        cursor.last_txid = max_txid
        cursor.updated_at = ai_now()
    ai_session.flush()

    return {
        "consumer_name": consumer_name,
        "polled_count": len(events),
        "new_last_event_id": max_id,
        "counts_by_type": counts,
        "events": events,
    }
