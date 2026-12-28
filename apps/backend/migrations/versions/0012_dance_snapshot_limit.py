"""Allow the larger official Let's Dance listing within a bounded limit."""

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint("snapshot_size", "raw_snapshots", type_="check")
    op.create_check_constraint(
        "snapshot_size", "raw_snapshots",
        "octet_length(body) <= CASE WHEN final_url = 'https://letsdancestudios.ru/' THEN 5242880 ELSE 2097152 END",
    )


def downgrade():
    op.drop_constraint("snapshot_size", "raw_snapshots", type_="check")
    op.execute("ALTER TABLE raw_snapshots ADD CONSTRAINT snapshot_size CHECK (octet_length(body) <= 2097152) NOT VALID")
