"""Stage 4: normalized versions, validation linkage and AI budget ledger."""
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.execute('\nCREATE TABLE ai_reservations (\n\titem_id UUID NOT NULL, \n\trequest_hash VARCHAR(64) NOT NULL, \n\tattempt INTEGER NOT NULL, \n\tbudget_day DATE NOT NULL, \n\tmodel VARCHAR(120) NOT NULL, \n\treserved_usd NUMERIC(16, 8) NOT NULL, \n\tinput_byte_limit INTEGER NOT NULL, \n\tmax_output_tokens INTEGER NOT NULL, \n\tid UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_ai_attempt UNIQUE (item_id, request_hash, attempt), \n\tCONSTRAINT ai_reservation_limits CHECK (attempt BETWEEN 1 AND 2 AND reserved_usd > 0 AND input_byte_limit > 0 AND max_output_tokens > 0), \n\tFOREIGN KEY(item_id) REFERENCES ingested_items (id) ON DELETE RESTRICT\n)\n\n')
    op.execute('CREATE INDEX ix_ai_reservations_budget_day ON ai_reservations (budget_day)')
    op.execute('CREATE INDEX ix_ai_reservations_item_id ON ai_reservations (item_id)')
    op.execute('CREATE TRIGGER immutable_ai_reservations BEFORE UPDATE OR DELETE ON ai_reservations FOR EACH ROW EXECUTE FUNCTION reject_history_mutation()')
    op.execute("\nCREATE TABLE ai_outcomes (\n\treservation_id UUID NOT NULL, \n\tstatus VARCHAR(24) NOT NULL, \n\tcode VARCHAR(80) NOT NULL, \n\tresponse_id VARCHAR(200), \n\tusage JSONB NOT NULL, \n\tselection JSONB, \n\tid UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT ai_outcome_status CHECK (status IN ('success','refused','incomplete','error','invalid')), \n\tUNIQUE (reservation_id), \n\tFOREIGN KEY(reservation_id) REFERENCES ai_reservations (id) ON DELETE RESTRICT\n)\n\n")
    op.execute('CREATE TRIGGER immutable_ai_outcomes BEFORE UPDATE OR DELETE ON ai_outcomes FOR EACH ROW EXECUTE FUNCTION reject_history_mutation()')
    op.execute('\nCREATE TABLE normalization_runs (\n\titem_id UUID NOT NULL, \n\tcandidate_id UUID NOT NULL, \n\tvalidation_id UUID NOT NULL, \n\tfingerprint VARCHAR(64) NOT NULL, \n\tnormalizer_version VARCHAR(120) NOT NULL, \n\tcontext JSONB NOT NULL, \n\tid UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_normalization_input UNIQUE (item_id, fingerprint), \n\tFOREIGN KEY(item_id) REFERENCES ingested_items (id) ON DELETE RESTRICT, \n\tUNIQUE (candidate_id), \n\tFOREIGN KEY(candidate_id) REFERENCES candidates (id) ON DELETE RESTRICT, \n\tUNIQUE (validation_id), \n\tFOREIGN KEY(validation_id) REFERENCES validation_runs (id) ON DELETE RESTRICT\n)\n\n')
    op.execute('CREATE INDEX ix_normalization_runs_item_id ON normalization_runs (item_id)')
    op.execute('CREATE TRIGGER immutable_normalization_runs BEFORE UPDATE OR DELETE ON normalization_runs FOR EACH ROW EXECUTE FUNCTION reject_history_mutation()')


def downgrade():
    op.drop_table('normalization_runs')
    op.drop_table('ai_outcomes')
    op.drop_table('ai_reservations')
