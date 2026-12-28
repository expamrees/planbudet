"""Exclude the Yekaterinburg studio from the Saint Petersburg catalog."""

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("UPDATE sources SET scope = 'excluded', enabled = false WHERE slug = 'uhh'")


def downgrade():
    op.execute("UPDATE sources SET scope = 'spb_candidate' WHERE slug = 'uhh' AND scope = 'excluded'")
