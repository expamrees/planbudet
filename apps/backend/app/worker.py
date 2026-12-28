from celery import Celery
from celery.schedules import crontab
from app.config import settings

celery_app = Celery("culture", broker=settings.redis_url, include=["app.ingestion.tasks","app.normalization.tasks","app.pipeline_tasks"])
celery_app.conf.update(timezone="Europe/Moscow", enable_utc=True,
                       task_serializer="json", accept_content=["json"],
                       broker_connection_retry_on_startup=True,worker_prefetch_multiplier=1,
                       broker_transport_options={'visibility_timeout':900},
                       beat_schedule={"collect-enabled-daily": {
                           "task":"culture.collect_enabled", "schedule":crontab(hour=4,minute=0)},
                           'reconcile-city-daily':{'task':'culture.reconcile_city','schedule':crontab(hour=5,minute=0)},
                           'prune-analytics-daily':{'task':'culture.prune_analytics','schedule':crontab(hour=5,minute=15)},
                           'recover-pipeline-every-minute':{'task':'culture.dispatch_pipeline','schedule':60.0}})
# Daily collection at 04:00 Europe/Moscow. Every request still checks robots.
