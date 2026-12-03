from celery import Celery

from app.config import REDIS_URL, STOCK_SYNC_INTERVAL

celery_app = Celery(
    "email_tasks",
    broker=REDIS_URL,
    backend=REDIS_URL,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    worker_prefetch_multiplier=1,
    task_acks_late=True,
    beat_schedule={
        "periodic-stock-sync": {
            "task": "app.stock_sync.periodic_stock_sync",
            "schedule": STOCK_SYNC_INTERVAL,
        },
    },
)
