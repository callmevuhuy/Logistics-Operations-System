"""Backup restore & database invariant verification runner (NFR-09, DB-34)."""

from __future__ import annotations

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine, text

from app.core.config import get_settings

INVARIANTS: tuple[tuple[str, str], ...] = (
    (
        "I-1_stock_ledger_matches_on_hand",
        "SELECT COUNT(*) FROM v_lot_stock WHERE on_hand <> "
        "(total_inbound - total_outbound - total_adj_reduce_inbound + total_adj_reverse_outbound)",
    ),
    (
        "I-2_order_collected_matches_payments",
        "SELECT COUNT(*) FROM service_orders o WHERE o.collected_total <> COALESCE(("
        "SELECT SUM(CASE WHEN p.entry_type = 'PAYMENT' THEN p.amount ELSE -p.amount END) "
        "FROM payments p WHERE p.order_id = o.id), 0)",
    ),
    (
        "I-3_order_approved_surcharge_sync",
        "SELECT COUNT(*) FROM service_orders o WHERE o.approved_surcharge_total <> COALESCE(("
        "SELECT SUM(s.amount) FROM surcharges s "
        "WHERE s.order_id = o.id AND s.status = 'APPROVED'), 0)",
    ),
    (
        "I-4_no_negative_stock",
        "SELECT COUNT(*) FROM lot_lines WHERE on_hand < 0",
    ),
    (
        "I-5_no_over_collection",
        "SELECT COUNT(*) FROM service_orders "
        "WHERE collected_total > quoted_amount + approved_surcharge_total",
    ),
    (
        "I-6_one_active_admin",
        "SELECT CASE WHEN EXISTS ("
        "SELECT 1 FROM user_roles ur JOIN roles r ON r.id = ur.role_id "
        "JOIN users u ON u.id = ur.user_id WHERE r.code = 'ADM' AND u.status = 'ACTIVE'"
        ") THEN 0 ELSE 1 END",
    ),
)


def verify_sha256(file_path: Path, sha_file: Path) -> None:
    """Verify backup dump integrity against recorded SHA-256 digest."""
    expected = sha_file.read_text(encoding="utf-8").split()[0].lower()
    actual = hashlib.sha256(file_path.read_bytes()).hexdigest().lower()
    if actual != expected:
        raise RuntimeError(f"Checksum mismatch for {file_path}: {actual} != {expected}")


def verify_db_invariants(db_url: str) -> dict[str, int]:
    """Run core invariants I-1..I-6 as least-privileged runtime role against target DB."""
    engine = create_engine(db_url, future=True)
    failures: dict[str, int] = {}
    with engine.connect() as conn:
        for name, query in INVARIANTS:
            cnt = int(conn.execute(text(query)).scalar_one())
            if cnt != 0:
                failures[name] = cnt
    return failures


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verify backup checksum, optional restore, and DB invariants"
    )
    parser.add_argument("--dump-file", type=Path, default=None)
    parser.add_argument("--restore-url", type=str, default=None)
    parser.add_argument("--check-url", type=str, default=None)
    args = parser.parse_args()

    if args.dump_file is not None:
        sha = args.dump_file.with_suffix(args.dump_file.suffix + ".sha256")
        if sha.exists():
            verify_sha256(args.dump_file, sha)
            print(f"[restore_check] SHA-256 OK for {args.dump_file}")
        if args.restore_url:
            pg_url = args.restore_url.replace("postgresql+psycopg:", "postgresql:")
            subprocess.run(
                [
                    "pg_restore",
                    "--clean",
                    "--if-exists",
                    "--no-owner",
                    "-d",
                    pg_url,
                    str(args.dump_file),
                ],
                check=True,
            )
            print("[restore_check] pg_restore completed")

    target_url = args.check_url or get_settings().database_url
    failures = verify_db_invariants(target_url)
    if failures:
        print(f"[restore_check] INVARIANT FAILURES: {failures}", file=sys.stderr)
        return 1
    print("[restore_check] All PostgreSQL invariants I-1..I-6 verified cleanly (0 anomalies).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
