from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db import engine
from app.models import IngestionRun,Source
from app.worker import celery_app
from app.ingestion.collector import collect
from app.city_reconciliation import CITY_FEEDS,reconcile_latest


@celery_app.task(bind=True,name="culture.collect_source",max_retries=2,acks_late=True,reject_on_worker_lost=True)
def collect_source(self, slug: str):
    result=collect(slug,task_id=self.request.id)
    if slug == "stage-standup" and result.code == "widget_listing":
        from app.ingestion.stage_widgets import widget_cards
        from app.models import RawSnapshot
        with Session(engine) as db:
            run = db.get(IngestionRun, result.run_id)
            snapshot = db.get(RawSnapshot, run.snapshot_id)
            collect_stage_batch.delay(str(snapshot.id), list(widget_cards(snapshot.body)))
    if result.status in {'success','unchanged'}:
        if slug in CITY_FEEDS:
            try:reconcile_city.delay()
            except Exception:pass  # The scheduled pass also catches lost notifications.
            return result.model_dump(mode="json")
        # The durable job was created in the same transaction as IngestionRun.
        # A lost notification is recovered by the periodic dispatcher.
        from app.pipeline_tasks import dispatch_pipeline
        try:dispatch_pipeline.delay()
        except Exception:pass
    if result.status=="error" and result.code in {"network_error","http_server_error"}:
        raise self.retry(countdown=60 * 2**self.request.retries)
    # Access denials and 429 never trigger an automatic immediate retry.
    return result.model_dump(mode="json")


@celery_app.task(bind=True, name="culture.collect_stage_widget", max_retries=4,
                 acks_late=True, reject_on_worker_lost=True)
def collect_stage_widget(self, listing_id, event_id):
    from app.ingestion.stage_widgets import collect_widget
    result = collect_widget(listing_id, event_id, task_id=self.request.id)
    if result.get("retry_after") and result["code"] in {"rate_limit", "http_429"}:
        raise self.retry(countdown=result["retry_after"])
    if result["code"] in {"network_error", "http_server_error"}:
        raise self.retry(countdown=60 * 2**self.request.retries)
    if result.get("item_count"):
        from app.pipeline_tasks import dispatch_pipeline
        dispatch_pipeline.delay()
    return result


@celery_app.task(name="culture.collect_stage_batch")
def collect_stage_batch(listing_id, event_ids):
    # Keep every ETA below the broker visibility timeout. A long month's
    # calendar must not reserve tasks hours ahead and cause redeliveries.
    for index, event_id in enumerate(event_ids[:40]):
        collect_stage_widget.apply_async(args=[listing_id, event_id], countdown=index * 12)
    if len(event_ids) > 40:
        collect_stage_batch.apply_async(args=[listing_id, event_ids[40:]], countdown=480)
    return {"queued": min(40, len(event_ids))}


@celery_app.task(name="culture.collect_enabled")
def collect_enabled():
    with Session(engine) as db:
        slugs=list(db.scalars(select(Source.slug).where(Source.enabled.is_(True))))
    for slug in slugs:collect_source.delay(slug)
    return {"queued":len(slugs)}


@celery_app.task(name="culture.reconcile_city")
def reconcile_city():
    return reconcile_latest()
