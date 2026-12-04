import os
from uuid import UUID

from celery import Celery
from celery.signals import setup_logging
from sqlalchemy import select

from app.core.config import get_settings
from app.core.logging import configure_worker_logging
from app.database.session import SessionLocal
from app.glucose.processing import metrics
from app.models.entities import Consent, Job
from app.repositories.observations import current_observations

celery = Celery("betterhealth", broker=get_settings().redis_url, backend=get_settings().redis_url)
setup_logging.connect(configure_worker_logging, weak=False)
celery.conf.update(
    imports=["app.research.tasks"],
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_time_limit=300,
    task_soft_time_limit=270,
    broker_connection_retry_on_startup=True,
    task_ignore_result=True,
    broker_connection_timeout=3,
    task_publish_retry=False,
)


@celery.task(name="betterhealth.generate_report")
def generate_report(job_id):
    with SessionLocal() as db:
        job = db.get(Job, UUID(job_id))
        if not job or job.status == "completed":
            return
        consent = db.scalar(
            select(Consent)
            .where(Consent.patient_id == job.patient_id, Consent.kind == "data_processing")
            .order_by(Consent.created_at.desc())
        )
        if not consent or not consent.granted:
            job.status = "blocked_consent"
            db.commit()
            return
        job.status = "running"
        db.commit()
        rows = [
            (r.measured_at, r.value)
            for r in db.scalars(current_observations(job.patient_id, "glucose"))
        ]
        job.result = {"glucose": metrics(rows), "mode": "descriptive"}
        job.status = "completed"
        db.commit()


# An explicitly enabled scheduler never retrains or promotes a clinical model.

celery.conf.imports = ("app.research.tasks", "app.operations.tasks")
if os.environ.get("BACKUP_SCHEDULE_ENABLED") == "true":
    celery.conf.beat_schedule = {
        "encrypted-daily-backup": {"task": "betterhealth.encrypted_backup", "schedule": 86400.0}
    }

celery.conf.beat_schedule_filename = "/tmp/betterhealth-beat-schedule"
