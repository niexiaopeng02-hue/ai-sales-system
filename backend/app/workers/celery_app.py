from celery import Celery
from app.core.config import settings

celery_app = Celery("ai_sales", broker=settings.redis_url, backend=settings.redis_url, include=["app.workers.tasks"])
celery_app.conf.update(task_track_started=True, task_acks_late=True, worker_prefetch_multiplier=1, task_reject_on_worker_lost=True)
celery_app.conf.beat_schedule = {
    "dispatch-due-lead-campaigns": {"task": "dispatch_due_lead_campaigns", "schedule": 60.0},
    "prepare-outreach-followups": {"task": "prepare_outreach_followups", "schedule": 60.0},
    "sync-outreach-inboxes": {"task": "sync_outreach_inboxes", "schedule": 300.0},
}
