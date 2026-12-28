"""Store first-party anonymous visit actions."""
from alembic import op
import sqlalchemy as sa

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "analytics_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("visit_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("area", sa.String(24), nullable=False),
        sa.Column("device", sa.String(12), nullable=False),
        sa.Column("detail", sa.String(40)),
        sa.Column("offer_id", sa.Uuid()),
        sa.Column("venue", sa.Text()),
        sa.Column("event_title", sa.Text()),
        sa.Column("source", sa.String(100)),
        sa.Column("medium", sa.String(60)),
        sa.Column("campaign", sa.String(80)),
        sa.Column("page", sa.String(120)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_analytics_events_created_at", "analytics_events", ["created_at"])


def downgrade():
    op.drop_table("analytics_events")
