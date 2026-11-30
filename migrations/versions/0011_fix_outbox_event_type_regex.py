"""Allow underscore in outbox_events event_type prefix (e.g. cancel_request.status_changed).

Revision ID: 0011_fix_outbox_event_type_regex
Revises: 0010_g9_rules
Create Date: 2026-11-30
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0011_fix_outbox_event_type_regex"
down_revision: str | Sequence[str] | None = "0010_g9_rules"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("ck_outbox_event_type", "outbox_events", type_="check")
    op.create_check_constraint(
        "ck_outbox_event_type",
        "outbox_events",
        r"event_type ~ '^[a-z_]+(\.[a-z_]+)+$'",
    )


def downgrade() -> None:
    op.drop_constraint("ck_outbox_event_type", "outbox_events", type_="check")
    op.create_check_constraint(
        "ck_outbox_event_type",
        "outbox_events",
        r"event_type ~ '^[a-z]+(\.[a-z_]+)+$'",
    )
