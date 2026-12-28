"""Explicit non-expiring operator approvals; old temporary reviews stay intact."""
from alembic import op
revision='0007'
down_revision='0006'
branch_labels=None
depends_on=None


def upgrade():
    op.execute('ALTER TABLE source_policy_reviews ALTER COLUMN expires_at DROP NOT NULL')
    op.execute('ALTER TABLE source_policy_reviews DROP CONSTRAINT policy_review_valid')
    op.execute("ALTER TABLE source_policy_reviews ADD CONSTRAINT policy_review_valid CHECK ((expires_at IS NULL OR expires_at > created_at) AND length(trim(reviewer)) > 0 AND length(trim(terms_note)) > 0)")


def downgrade():
    # Immutable operator decisions must never be rewritten to invent expiry dates.
    op.execute("DO $$ BEGIN IF EXISTS (SELECT 1 FROM source_policy_reviews WHERE expires_at IS NULL) THEN RAISE EXCEPTION 'Cannot downgrade while permanent operator approvals exist'; END IF; END $$")
    op.execute('ALTER TABLE source_policy_reviews DROP CONSTRAINT policy_review_valid')
    op.execute("ALTER TABLE source_policy_reviews ADD CONSTRAINT policy_review_valid CHECK (expires_at > created_at AND length(trim(reviewer)) > 0 AND length(trim(terms_note)) > 0)")
    op.execute('ALTER TABLE source_policy_reviews ALTER COLUMN expires_at SET NOT NULL')
