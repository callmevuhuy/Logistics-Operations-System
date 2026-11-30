"""G0 Foundations: extensions, domain, native sequences, helpers, base triggers.

Revision ID: 0001_g0_foundations
Revises:
Create Date: 2026-11-30
"""

from collections.abc import Sequence
from pathlib import Path

from alembic import op

revision: str = "0001_g0_foundations"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"


def upgrade() -> None:
    sql = (SQL_DIR / "001_foundations.sql").read_text(encoding="utf-8")
    op.execute(sql)


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS trg_append_only()")
    op.execute("DROP FUNCTION IF EXISTS trg_immutable_code()")
    op.execute("DROP FUNCTION IF EXISTS fn_app_change_reason()")
    op.execute("DROP FUNCTION IF EXISTS fn_app_correlation_id()")
    op.execute("DROP FUNCTION IF EXISTS fn_app_actor_type()")
    op.execute("DROP FUNCTION IF EXISTS fn_app_actor_id()")
    op.execute("DROP FUNCTION IF EXISTS fn_local_today()")
    op.execute("DROP FUNCTION IF EXISTS fn_next_code(TEXT)")
    for seq in (
        "seq_drv",
        "seq_veh",
        "seq_adj",
        "seq_sur",
        "seq_pay",
        "seq_doc",
        "seq_lot",
        "seq_rnt",
        "seq_trp",
        "seq_ord",
        "seq_qte",
        "seq_req",
        "seq_cus",
    ):
        op.execute(f"DROP SEQUENCE IF EXISTS {seq}")
    op.execute("DROP DOMAIN IF EXISTS service_type_t")
