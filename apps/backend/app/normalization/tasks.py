from uuid import UUID
from app.worker import celery_app
from app.normalization.service import normalize_snapshot


@celery_app.task(name='culture.normalize_snapshot')
def normalize_collected_snapshot(snapshot_id:str):
    results=normalize_snapshot(UUID(snapshot_id))
    return {'processed':len(results),'passed':sum(r.passed for r in results)}
