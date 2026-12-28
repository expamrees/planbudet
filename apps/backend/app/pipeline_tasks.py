from uuid import UUID
from app.worker import celery_app
from app.pipeline import dispatch,process


@celery_app.task(name='culture.dispatch_pipeline')
def dispatch_pipeline():return dispatch(lambda identifier:process_pipeline.delay(identifier))


@celery_app.task(name='culture.process_pipeline',acks_late=True,reject_on_worker_lost=False,
                 soft_time_limit=180,time_limit=240)
def process_pipeline(identifier:str):return process(UUID(identifier))


@celery_app.task(name="culture.prune_analytics")
def prune_analytics_task():
    from app.analytics import prune_analytics
    prune_analytics()
