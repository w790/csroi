import sqlalchemy as sa
from alembic import op

revision = "0006_case_odds"
down_revision = "0005_case_alerts"


def upgrade() -> None:
    op.create_table(
        "case_odds",
        sa.Column("tier", sa.String(64), primary_key=True),
        sa.Column("probability", sa.Numeric(7, 6), nullable=False),
        sa.CheckConstraint("probability > 0 AND probability <= 1", name="ck_case_odds_range"),
    )
    op.execute(
        """
        INSERT INTO case_odds (tier, probability) VALUES
            ('Mil-Spec Grade', 0.7992),
            ('Restricted', 0.1598),
            ('Classified', 0.0320),
            ('Covert', 0.0064),
            ('Special', 0.0026)
        """
    )


def downgrade() -> None:
    op.drop_table("case_odds")
