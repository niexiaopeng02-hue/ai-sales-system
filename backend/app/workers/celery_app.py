from celery import Celery
from app.core.config import settings

celery_app = Celery("ai_sales", broker=settings.redis_url, backend=settings.redis_url, include=["app.workers.tasks"])
celery_app.conf.update(task_track_started=True, task_acks_late=True, worker_prefetch_multiplier=1, task_reject_on_worker_lost=True)

