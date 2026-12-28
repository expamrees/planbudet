"""Stage 3: controlled collection and immutable observations."""
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.create_unique_constraint("uq_snapshot_content", "raw_snapshots", ["source_id", "final_url", "sha256"])
    op.execute("\nCREATE TABLE source_policy_reviews (\n\tsource_id UUID NOT NULL, \n\treviewer VARCHAR(120) NOT NULL, \n\texpires_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tallowed_urls JSONB NOT NULL, \n\tevidence JSONB NOT NULL, \n\tterms_note TEXT NOT NULL, \n\tid UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT policy_review_valid CHECK (expires_at > created_at AND length(trim(reviewer)) > 0 AND length(trim(terms_note)) > 0), \n\tCONSTRAINT policy_urls CHECK (jsonb_typeof(allowed_urls) = 'array' AND jsonb_array_length(allowed_urls) > 0), \n\tFOREIGN KEY(source_id) REFERENCES sources (id) ON DELETE RESTRICT\n)\n\n")
    op.execute('CREATE INDEX ix_source_policy_reviews_source_id ON source_policy_reviews (source_id)')
    op.execute('CREATE TRIGGER immutable_source_policy_reviews BEFORE UPDATE OR DELETE ON source_policy_reviews FOR EACH ROW EXECUTE FUNCTION reject_history_mutation()')
    op.execute('\nCREATE TABLE ingested_items (\n\tsnapshot_id UUID NOT NULL, \n\tadapter_version VARCHAR(80) NOT NULL, \n\tsource_key TEXT NOT NULL, \n\ttitle_text TEXT NOT NULL, \n\tschedule_text TEXT, \n\tdetail_url TEXT, \n\tlocators JSONB NOT NULL, \n\tid UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_ingested_item UNIQUE (snapshot_id, adapter_version, source_key), \n\tCONSTRAINT ingested_item_text CHECK (length(trim(title_text)) > 0 AND length(trim(source_key)) > 0), \n\tFOREIGN KEY(snapshot_id) REFERENCES raw_snapshots (id) ON DELETE RESTRICT\n)\n\n')
    op.execute('CREATE INDEX ix_ingested_items_snapshot_id ON ingested_items (snapshot_id)')
    op.execute('CREATE TRIGGER immutable_ingested_items BEFORE UPDATE OR DELETE ON ingested_items FOR EACH ROW EXECUTE FUNCTION reject_history_mutation()')
    op.execute("\nCREATE TABLE ingestion_runs (\n\tsource_id UUID NOT NULL, \n\tsnapshot_id UUID, \n\tpolicy_review_id UUID, \n\tstarted_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tfinished_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tstatus VARCHAR(24) NOT NULL, \n\tcode VARCHAR(80) NOT NULL, \n\ttask_id VARCHAR(120), \n\titem_count INTEGER NOT NULL, \n\tid UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT ingestion_run_state CHECK (status IN ('success','unchanged','blocked','deferred','error') AND finished_at >= started_at AND item_count >= 0), \n\tFOREIGN KEY(source_id) REFERENCES sources (id) ON DELETE RESTRICT, \n\tFOREIGN KEY(snapshot_id) REFERENCES raw_snapshots (id) ON DELETE RESTRICT, \n\tFOREIGN KEY(policy_review_id) REFERENCES source_policy_reviews (id) ON DELETE RESTRICT\n)\n\n")
    op.execute('CREATE INDEX ix_ingestion_runs_source_id ON ingestion_runs (source_id)')
    op.execute('CREATE TRIGGER immutable_ingestion_runs BEFORE UPDATE OR DELETE ON ingestion_runs FOR EACH ROW EXECUTE FUNCTION reject_history_mutation()')


def downgrade():
    op.drop_table('ingestion_runs')
    op.drop_table('ingested_items')
    op.drop_table('source_policy_reviews')
    op.drop_constraint("uq_snapshot_content", "raw_snapshots", type_="unique")
