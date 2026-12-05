from celery import Celery
from app.core.config import settings

# Create Celery app
celery_app = Celery(
    "sanctions_screening",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
    include=['app.services.celery_tasks']
)

# Configure Celery
celery_app.conf.update(
    task_serializer='json',
    accept_content=['json'],
    result_serializer='json',
    timezone='UTC',
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    
    # Beat schedule for periodic tasks
    beat_schedule={
        'continuous-screening': {
            'task': 'app.services.celery_tasks.run_continuous_screening',
            'schedule': 300.0,  # Run every 5 minutes
        },
        'cleanup-old-alerts': {
            'task': 'app.services.celery_tasks.cleanup_old_alerts',
            'schedule': 86400.0,  # Run daily
        },
        'update-watchlist-schedules': {
            'task': 'app.services.celery_tasks.update_watchlist_schedules',
            'schedule': 3600.0,  # Run hourly
        },
    },
)