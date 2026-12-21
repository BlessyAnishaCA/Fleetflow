"""Celery configuration (Milestone 3, task vii).
Needs Redis. Start with:
  celery -A app.celery_app worker --pool=solo --loglevel=info     (Windows needs --pool=solo)
  celery -A app.celery_app beat --loglevel=info
and run the API with the environment variable FLEETFLOW_USE_CELERY=1."""
import os

from celery import Celery
from celery.schedules import crontab

from . import jobs

BROKER = os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0")
celery = Celery("fleetflow", broker=BROKER, backend=BROKER)
celery.conf.timezone = "Asia/Kolkata"
celery.conf.beat_schedule = {
    "maintenance-check": {"task": "fleetflow.run_job", "schedule": 300.0, "args": ["maintenance_check"]},
    "delay-check": {"task": "fleetflow.run_job", "schedule": 120.0, "args": ["delay_check"]},
    "notification-dispatch": {"task": "fleetflow.run_job", "schedule": 60.0, "args": ["notification_dispatch"]},
    "daily-report": {"task": "fleetflow.run_job", "schedule": crontab(hour=8, minute=0), "args": ["daily_report"]},
}


@celery.task(name="fleetflow.run_job")
def run_job(name):
    return jobs.run_job(name, "celery")
