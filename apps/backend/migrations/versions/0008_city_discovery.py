"""Permit the two reviewed secondary city calendars to run as discovery feeds."""
from alembic import op

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None

BASE_GATE = ("NOT enabled OR (robots_status = 'allowed' AND terms_status = 'allowed' "
             "AND access_status = 'reviewed' AND scope != 'excluded' AND ")


def upgrade():
    op.drop_constraint('source_enable_gate','sources',type_='check')
    op.create_check_constraint('source_enable_gate','sources',BASE_GATE+
        "(kind = 'primary_candidate' OR (kind = 'secondary' AND slug IN ('spbcult','visit-petersburg'))))")


def downgrade():
    op.execute("UPDATE sources SET enabled = false WHERE enabled AND kind = 'secondary'")
    op.drop_constraint('source_enable_gate','sources',type_='check')
    op.create_check_constraint('source_enable_gate','sources',BASE_GATE+"kind = 'primary_candidate')")
