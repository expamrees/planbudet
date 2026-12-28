"""Stage 2: versioned evidence, review and publication gates."""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.execute('\nCREATE TABLE audit_entries (\n\tentity_type VARCHAR(80) NOT NULL, \n\tentity_id UUID NOT NULL, \n\taction VARCHAR(80) NOT NULL, \n\tactor VARCHAR(120) NOT NULL, \n\tdetails JSONB NOT NULL, \n\tid UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id)\n)\n\n')
    op.execute('CREATE INDEX ix_audit_entries_entity_id ON audit_entries (entity_id)')
    op.execute('\nCREATE TABLE events (\n\tid UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id)\n)\n\n')
    op.execute("\nCREATE TABLE sources (\n\tslug VARCHAR(80) NOT NULL, \n\tname TEXT NOT NULL, \n\tsubmitted_url TEXT NOT NULL, \n\tfetch_url TEXT NOT NULL, \n\tkind VARCHAR(32) NOT NULL, \n\tscope VARCHAR(32) NOT NULL, \n\taccess_status VARCHAR(32) NOT NULL, \n\tenabled BOOLEAN DEFAULT 'false' NOT NULL, \n\trobots_status VARCHAR(16) NOT NULL, \n\tterms_status VARCHAR(16) NOT NULL, \n\tnotes TEXT NOT NULL, \n\tid UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT source_kind CHECK (kind IN ('primary_candidate','secondary','social')), \n\tCONSTRAINT source_scope CHECK (scope IN ('spb_candidate','mixed','excluded')), \n\tCONSTRAINT source_policy CHECK (robots_status IN ('pending','allowed','denied') AND terms_status IN ('pending','allowed','denied')), \n\tCONSTRAINT source_enable_gate CHECK (NOT enabled OR (robots_status = 'allowed' AND terms_status = 'allowed' AND access_status = 'reviewed' AND scope != 'excluded' AND kind = 'primary_candidate')), \n\tUNIQUE (slug), \n\tUNIQUE (submitted_url)\n)\n\n")
    op.execute("\nCREATE TABLE raw_snapshots (\n\tsource_id UUID NOT NULL, \n\trequested_url TEXT NOT NULL, \n\tfinal_url TEXT NOT NULL, \n\tfetched_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\thttp_status INTEGER NOT NULL, \n\tcontent_type VARCHAR(120) NOT NULL, \n\tbody TEXT NOT NULL, \n\tsha256 VARCHAR(64) NOT NULL, \n\tresponse_metadata JSONB NOT NULL, \n\tid UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT snapshot_http_status CHECK (http_status BETWEEN 100 AND 599), \n\tCONSTRAINT snapshot_hash CHECK (sha256 ~ '^[0-9a-f]{64}$'), \n\tCONSTRAINT snapshot_body_hash CHECK (sha256 = encode(sha256(convert_to(body, 'UTF8')), 'hex')), \n\tCONSTRAINT snapshot_size CHECK (octet_length(body) <= 2097152), \n\tFOREIGN KEY(source_id) REFERENCES sources (id) ON DELETE RESTRICT\n)\n\n")
    op.execute('CREATE INDEX ix_raw_snapshots_source_id ON raw_snapshots (source_id)')
    op.execute('\nCREATE TABLE candidates (\n\tsnapshot_id UUID NOT NULL, \n\tprevious_id UUID, \n\textractor VARCHAR(120) NOT NULL, \n\tschema_version INTEGER NOT NULL, \n\tpayload JSONB NOT NULL, \n\tid UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT candidate_schema_version CHECK (schema_version > 0), \n\tFOREIGN KEY(snapshot_id) REFERENCES raw_snapshots (id) ON DELETE RESTRICT, \n\tFOREIGN KEY(previous_id) REFERENCES candidates (id) ON DELETE RESTRICT\n)\n\n')
    op.execute('CREATE INDEX ix_candidates_snapshot_id ON candidates (snapshot_id)')
    op.execute('\nCREATE TABLE evidence (\n\tcandidate_id UUID NOT NULL, \n\tsnapshot_id UUID NOT NULL, \n\tfield_path VARCHAR(200) NOT NULL, \n\tlocator TEXT NOT NULL, \n\texcerpt TEXT NOT NULL, \n\tid UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT evidence_nonempty CHECK (length(field_path) > 0 AND length(locator) > 0 AND length(excerpt) > 0), \n\tFOREIGN KEY(candidate_id) REFERENCES candidates (id) ON DELETE RESTRICT, \n\tFOREIGN KEY(snapshot_id) REFERENCES raw_snapshots (id) ON DELETE RESTRICT\n)\n\n')
    op.execute('CREATE INDEX ix_evidence_candidate_id ON evidence (candidate_id)')
    op.execute("\nCREATE TABLE review_decisions (\n\tcandidate_id UUID NOT NULL, \n\tdecision VARCHAR(16) NOT NULL, \n\treviewer VARCHAR(120) NOT NULL, \n\treason TEXT NOT NULL, \n\tid UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_review_gate UNIQUE (id, candidate_id, decision), \n\tCONSTRAINT review_decision CHECK (decision IN ('approved','rejected') AND length(trim(reviewer)) > 0 AND length(trim(reason)) > 0), \n\tFOREIGN KEY(candidate_id) REFERENCES candidates (id) ON DELETE RESTRICT\n)\n\n")
    op.execute('CREATE INDEX ix_review_decisions_candidate_id ON review_decisions (candidate_id)')
    op.execute("\nCREATE TABLE validation_runs (\n\tcandidate_id UUID NOT NULL, \n\tvalidator_version VARCHAR(80) NOT NULL, \n\tpassed BOOLEAN NOT NULL, \n\tissues JSONB NOT NULL, \n\tid UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_validation_gate UNIQUE (id, candidate_id, passed), \n\tCONSTRAINT validation_issues CHECK (jsonb_typeof(issues) = 'array' AND (NOT passed OR jsonb_array_length(issues) = 0)), \n\tFOREIGN KEY(candidate_id) REFERENCES candidates (id) ON DELETE RESTRICT\n)\n\n")
    op.execute('CREATE INDEX ix_validation_runs_candidate_id ON validation_runs (candidate_id)')
    op.execute("\nCREATE TABLE publications (\n\tevent_id UUID NOT NULL, \n\tversion INTEGER NOT NULL, \n\tcandidate_id UUID NOT NULL, \n\tvalidation_id UUID NOT NULL, \n\tvalidation_passed BOOLEAN NOT NULL, \n\treview_id UUID NOT NULL, \n\treview_decision VARCHAR(16) NOT NULL, \n\tpublished_by VARCHAR(120) NOT NULL, \n\tid UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_event_version UNIQUE (event_id, version), \n\tCONSTRAINT publication_gate CHECK (version > 0 AND validation_passed AND review_decision = 'approved' AND length(trim(published_by)) > 0), \n\tFOREIGN KEY(validation_id, candidate_id, validation_passed) REFERENCES validation_runs (id, candidate_id, passed) ON DELETE RESTRICT, \n\tFOREIGN KEY(review_id, candidate_id, review_decision) REFERENCES review_decisions (id, candidate_id, decision) ON DELETE RESTRICT, \n\tFOREIGN KEY(event_id) REFERENCES events (id) ON DELETE RESTRICT, \n\tUNIQUE (candidate_id), \n\tFOREIGN KEY(candidate_id) REFERENCES candidates (id) ON DELETE RESTRICT\n)\n\n")
    op.execute('CREATE INDEX ix_publications_event_id ON publications (event_id)')
    op.execute("\nCREATE TABLE sessions (\n\tpublication_id UUID NOT NULL, \n\tsource_session_key TEXT NOT NULL, \n\tstarts_on DATE NOT NULL, \n\tends_on DATE, \n\tstarts_at TIMESTAMP WITH TIME ZONE, \n\tends_at TIMESTAMP WITH TIME ZONE, \n\ttimezone VARCHAR(64) NOT NULL, \n\toriginal_schedule TEXT NOT NULL, \n\tcity TEXT NOT NULL, \n\taddress TEXT NOT NULL, \n\tprice_kind VARCHAR(16) NOT NULL, \n\tprice_min NUMERIC(12, 2), \n\tprice_max NUMERIC(12, 2), \n\tcurrency VARCHAR(3), \n\tid UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_publication_session_key UNIQUE (publication_id, source_session_key), \n\tCONSTRAINT session_location CHECK (timezone = 'Europe/Moscow' AND city = 'Санкт-Петербург' AND length(trim(address)) > 0), \n\tCONSTRAINT session_dates CHECK (ends_on IS NULL OR ends_on >= starts_on), \n\tCONSTRAINT session_times CHECK ((ends_at IS NULL OR (starts_at IS NOT NULL AND ends_at >= starts_at)) AND (starts_at IS NULL OR (starts_at AT TIME ZONE 'Europe/Moscow')::date = starts_on) AND (ends_at IS NULL OR (ends_at AT TIME ZONE 'Europe/Moscow')::date = COALESCE(ends_on, starts_on))), \n\tCONSTRAINT session_price CHECK ((price_kind = 'unknown' AND price_min IS NULL AND price_max IS NULL AND currency IS NULL) OR (price_kind = 'free' AND price_min IS NOT NULL AND price_max IS NOT NULL AND currency IS NOT NULL AND price_min = 0 AND price_max = 0 AND currency = 'RUB') OR (price_kind = 'paid' AND price_min IS NOT NULL AND currency IS NOT NULL AND price_min > 0 AND (price_max IS NULL OR price_max >= price_min) AND currency = 'RUB')), \n\tFOREIGN KEY(publication_id) REFERENCES publications (id) ON DELETE RESTRICT\n)\n\n")
    op.execute('CREATE INDEX ix_sessions_publication_id ON sessions (publication_id)')
    op.execute("CREATE FUNCTION reject_history_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'history records are append-only'; END; $$")
    op.execute('CREATE TRIGGER immutable_audit_entries BEFORE UPDATE OR DELETE ON audit_entries FOR EACH ROW EXECUTE FUNCTION reject_history_mutation()')
    op.execute('CREATE TRIGGER immutable_events BEFORE UPDATE OR DELETE ON events FOR EACH ROW EXECUTE FUNCTION reject_history_mutation()')
    op.execute('CREATE TRIGGER immutable_raw_snapshots BEFORE UPDATE OR DELETE ON raw_snapshots FOR EACH ROW EXECUTE FUNCTION reject_history_mutation()')
    op.execute('CREATE TRIGGER immutable_candidates BEFORE UPDATE OR DELETE ON candidates FOR EACH ROW EXECUTE FUNCTION reject_history_mutation()')
    op.execute('CREATE TRIGGER immutable_evidence BEFORE UPDATE OR DELETE ON evidence FOR EACH ROW EXECUTE FUNCTION reject_history_mutation()')
    op.execute('CREATE TRIGGER immutable_review_decisions BEFORE UPDATE OR DELETE ON review_decisions FOR EACH ROW EXECUTE FUNCTION reject_history_mutation()')
    op.execute('CREATE TRIGGER immutable_validation_runs BEFORE UPDATE OR DELETE ON validation_runs FOR EACH ROW EXECUTE FUNCTION reject_history_mutation()')
    op.execute('CREATE TRIGGER immutable_publications BEFORE UPDATE OR DELETE ON publications FOR EACH ROW EXECUTE FUNCTION reject_history_mutation()')
    op.execute('CREATE TRIGGER immutable_sessions BEFORE UPDATE OR DELETE ON sessions FOR EACH ROW EXECUTE FUNCTION reject_history_mutation()')
    op.execute("CREATE FUNCTION audit_source_change() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN\n INSERT INTO audit_entries(id, created_at, entity_type, entity_id, action, actor, details)\n VALUES (gen_random_uuid(), now(), 'source', NEW.id, lower(TG_OP), current_user,\n jsonb_build_object('before', CASE WHEN TG_OP = 'UPDATE' THEN to_jsonb(OLD) ELSE NULL END, 'after', to_jsonb(NEW)));\n RETURN NEW; END; $$")
    op.execute("CREATE TRIGGER source_history AFTER INSERT OR UPDATE ON sources FOR EACH ROW EXECUTE FUNCTION audit_source_change()")
    op.execute("CREATE TRIGGER immutable_sources BEFORE DELETE ON sources FOR EACH ROW EXECUTE FUNCTION reject_history_mutation()")


def downgrade():
    op.execute("DROP TRIGGER source_history ON sources")
    op.execute("DROP FUNCTION audit_source_change()")
    op.drop_table('sessions')
    op.drop_table('publications')
    op.drop_table('validation_runs')
    op.drop_table('review_decisions')
    op.drop_table('evidence')
    op.drop_table('candidates')
    op.drop_table('raw_snapshots')
    op.drop_table('sources')
    op.drop_table('events')
    op.drop_table('audit_entries')
    op.execute("DROP FUNCTION reject_history_mutation()")
