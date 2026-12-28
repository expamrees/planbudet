"""Durable collection-to-moderation delivery and retry history."""
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("\nCREATE TABLE pipeline_jobs (\n\tingestion_run_id UUID NOT NULL, \n\tsnapshot_id UUID NOT NULL, \n\tstate VARCHAR(16) NOT NULL, \n\tattempts INTEGER NOT NULL, \n\tavailable_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tlease_until TIMESTAMP WITH TIME ZONE, \n\tlast_error VARCHAR(80), \n\tid UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT pipeline_job_state CHECK (state IN ('pending','queued','done','failed') AND attempts >= 0), \n\tUNIQUE (ingestion_run_id), \n\tFOREIGN KEY(ingestion_run_id) REFERENCES ingestion_runs (id) ON DELETE RESTRICT, \n\tFOREIGN KEY(snapshot_id) REFERENCES raw_snapshots (id) ON DELETE RESTRICT\n)\n\n")
    op.execute('CREATE INDEX ix_pipeline_jobs_snapshot_id ON pipeline_jobs (snapshot_id)')
    op.execute('CREATE INDEX ix_pipeline_jobs_state ON pipeline_jobs (state)')
    op.execute("\nCREATE TABLE pipeline_attempts (\n\tjob_id UUID NOT NULL, \n\tstatus VARCHAR(16) NOT NULL, \n\tcode VARCHAR(80) NOT NULL, \n\tdetails JSONB NOT NULL, \n\tid UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT pipeline_attempt_status CHECK (status IN ('queued','success','error','recovered','retried')), \n\tFOREIGN KEY(job_id) REFERENCES pipeline_jobs (id) ON DELETE RESTRICT\n)\n\n")
    op.execute('CREATE INDEX ix_pipeline_attempts_job_id ON pipeline_attempts (job_id)')
    op.execute("CREATE TRIGGER immutable_pipeline_attempts BEFORE UPDATE OR DELETE ON pipeline_attempts FOR EACH ROW EXECUTE FUNCTION reject_history_mutation()")
    op.execute("INSERT INTO pipeline_jobs (id,created_at,ingestion_run_id,snapshot_id,state,attempts,available_at) SELECT gen_random_uuid(),now(),id,snapshot_id,'pending',0,now() FROM ingestion_runs WHERE status IN ('success','unchanged') AND snapshot_id IS NOT NULL")


def downgrade():
    op.drop_table('pipeline_attempts')
    op.drop_table('pipeline_jobs')
