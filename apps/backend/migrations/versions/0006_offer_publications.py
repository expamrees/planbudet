"""Source-backed public offers and publication history."""
from alembic import op
revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None

def upgrade():
    op.execute("\nCREATE TABLE offer_publications (\n\tcandidate_id UUID NOT NULL, \n\tvalidation_id UUID NOT NULL, \n\tvalidation_passed BOOLEAN NOT NULL, \n\tpublished_by VARCHAR(120) NOT NULL, \n\tmode VARCHAR(16) NOT NULL, \n\treason TEXT NOT NULL, \n\tid UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT offer_publication_actor CHECK (mode IN ('automatic','editor') AND length(trim(published_by)) > 0 AND length(trim(reason)) > 0), \n\tFOREIGN KEY(validation_id, candidate_id, validation_passed) REFERENCES validation_runs (id, candidate_id, passed) ON DELETE RESTRICT, \n\tUNIQUE (candidate_id), \n\tFOREIGN KEY(candidate_id) REFERENCES candidates (id) ON DELETE RESTRICT\n)\n\n")
    op.execute("CREATE TRIGGER immutable_offer_publications BEFORE UPDATE OR DELETE ON offer_publications FOR EACH ROW EXECUTE FUNCTION reject_history_mutation()")

def downgrade():
    op.drop_table('offer_publications')
