from celery import Celery

from app.core.config import settings

celery_app = Celery(
    "tracker_pipeline",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["data_pipeline.scheduled_jobs.tasks"],
)

celery_app.conf.update(
    timezone="UTC",
    enable_utc=True,
    beat_schedule={
        "sync-live-vehicle-feeds-every-30s": {
            "task": "data_pipeline.scheduled_jobs.tasks.sync_all_operator_feeds",
            "schedule": 30.0,
        }
    },
)
