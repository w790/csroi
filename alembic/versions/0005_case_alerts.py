from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_case_alerts"
down_revision: str | Sequence[str] | None = "0004_inventory_snapshots"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "case_alerts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("chat_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "case_id", sa.Integer(), sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("metric", sa.String(5), nullable=False),
        sa.Column("threshold", sa.Numeric(14, 2), nullable=False),
        sa.CheckConstraint("metric IN ('price', 'roi')", name="ck_case_alerts_metric"),
        sa.UniqueConstraint(
            "chat_id", "case_id", "metric", "threshold", name="uq_case_alerts_rule"
        ),
    )


def downgrade() -> None:
    op.drop_table("case_alerts")
