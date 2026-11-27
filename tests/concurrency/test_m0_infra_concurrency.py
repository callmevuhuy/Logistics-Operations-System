"""Concurrency and PostgreSQL DB-invariant tests for M0 infrastructure."""

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import delete, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from app.core.audit import AuditLog, record_audit
from app.core.clock import now
from app.core.idempotency import IdempotencyRecord, run_idempotent
from app.core.permissions import Actor, ActorType, RoleCode
from app.core.sequences import SequenceCounter, next_code
from tests.conftest import run_with_barrier

pytestmark = pytest.mark.concurrency


def test_concurrent_sequence_codes_are_unique(db_session_factory: sessionmaker[Session]) -> None:
    prefix = "M0TST"
    with db_session_factory() as s:
        s.execute(delete(SequenceCounter).where(SequenceCounter.prefix == prefix))
        s.commit()

    def _issue() -> str:
        with db_session_factory() as s:
            code = next_code(s, prefix)
            s.commit()
            return code

    codes = run_with_barrier([_issue for _ in range(10)])
    assert len(set(codes)) == 10


def test_concurrent_idempotency_executes_once(db_session_factory: sessionmaker[Session]) -> None:
    scope = "M0_TEST"
    key = f"key-{uuid.uuid4()}"
    exec_count = 0

    with db_session_factory() as s:
        s.execute(delete(IdempotencyRecord).where(IdempotencyRecord.scope == scope))
        s.commit()

    def _call() -> tuple[int, dict[str, object], bool]:
        nonlocal exec_count
        with db_session_factory() as s:

            def _work() -> tuple[int, dict[str, object]]:
                nonlocal exec_count
                exec_count += 1
                return 201, {"created": True, "seq": exec_count}

            res = run_idempotent(
                s,
                scope=scope,
                idempotency_key=key,
                actor_key="user:1",
                request_payload={"x": 1},
                fn=_work,
            )
            s.commit()
            return res

    results = run_with_barrier([_call for _ in range(5)])
    assert exec_count == 1
    bodies = {r[1]["seq"] for r in results}
    assert bodies == {1}
    assert sum(1 for r in results if not r[2]) == 1
    assert sum(1 for r in results if r[2]) == 4


def test_audit_log_is_append_only_via_trigger(db_session_factory: sessionmaker[Session]) -> None:
    actor = Actor(
        user_id=99,
        username="m0_tester",
        actor_type=ActorType.HUMAN,
        roles=frozenset({RoleCode.ADM}),
    )
    with db_session_factory() as s:
        entry = record_audit(
            s,
            actor=actor,
            object_type="SYSTEM",
            object_id=1,
            action="M0_VERIFY",
            after_data={"ok": True, "expires": (now() + timedelta(days=1)).isoformat()},
        )
        s.commit()
        entry_id = entry.id

    with db_session_factory() as s:
        with pytest.raises(DBAPIError):
            s.execute(
                text("UPDATE audit_log SET action = 'TAMPERED' WHERE id = :id"), {"id": entry_id}
            )
            s.commit()
        s.rollback()

        with pytest.raises(DBAPIError):
            s.execute(text("DELETE FROM audit_log WHERE id = :id"), {"id": entry_id})
            s.commit()
        s.rollback()
        assert s.get(AuditLog, entry_id) is not None
