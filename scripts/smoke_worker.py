"""Local disposable smoke check against an explicitly supplied Redis broker."""

import os
import subprocess
import time

from app.database.session import Base, SessionLocal, engine
from app.models.entities import Consent, Job, Organization, Patient, User
from app.workers.tasks import generate_report

if not os.environ.get("DATABASE_URL", "").startswith("sqlite:////tmp/"):
    raise SystemExit("Requires a disposable SQLite database under /tmp")
Base.metadata.create_all(engine)
with SessionLocal() as db:
    org = Organization(name="SYNTHETIC worker check")
    db.add(org)
    db.flush()
    user = User(
        org_id=org.id,
        email="synthetic-worker@example.com",
        role="clinician",
        verified=True,
        password_hash="not-a-login",
    )
    db.add(user)
    db.flush()
    patient = Patient(org_id=org.id, label="SYNTHETIC worker patient", synthetic=True)
    db.add(patient)
    db.flush()
    db.add(
        Consent(
            patient_id=patient.id,
            kind="data_processing",
            granted=True,
            version="synthetic-v1",
            actor_id=user.id,
        )
    )
    job = Job(patient_id=patient.id, kind="descriptive_report")
    db.add(job)
    db.commit()
    job_id = job.id
worker = subprocess.Popen(
    [
        ".venv/bin/celery",
        "-A",
        "app.workers.tasks.celery",
        "worker",
        "--pool=solo",
        "--loglevel=WARNING",
        "--without-gossip",
        "--without-mingle",
        "--without-heartbeat",
    ],
    stdout=subprocess.DEVNULL,
    stderr=subprocess.DEVNULL,
)
try:
    generate_report.delay(str(job_id))
    for _ in range(25):
        with SessionLocal() as db:
            completed = db.get(Job, job_id)
            if completed and completed.status == "completed":
                assert completed.result["mode"] == "descriptive"
                print("Real Redis broker -> Celery worker -> persisted completed report: passed")
                break
        time.sleep(0.5)
    else:
        raise RuntimeError("Worker did not finish")
finally:
    worker.terminate()
    worker.wait(timeout=10)
