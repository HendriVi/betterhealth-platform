"""Explicitly reviewed erasure; minimal audit tombstone persists under a documented legal basis."""

import secrets

from sqlalchemy import delete, select

from app.authentication.security import hasher
from app.database.session import Base, utcnow
from app.integrations.providers import object_store
from app.models.entities import Job, SessionToken, Upload, User


def erase_patient(db, patient):
    from app.brain_health.learning import invalidate_patient_learning

    invalidate_patient_learning(db, patient.id)
    uploads = list(db.scalars(select(Upload).where(Upload.patient_id == patient.id)))
    # Remove objects first. Any provider failure prevents metadata deletion and permits retry.
    if uploads:
        store = object_store()
        for upload in uploads:
            store.purge(upload.object_key)
    selected = {}
    parent_ids = {}
    for table in Base.metadata.sorted_tables:
        if "patient_id" in table.c and table.name not in {"audit_logs", "jobs"}:
            condition = table.c.patient_id == patient.id
            selected[table.name] = condition
            if "id" in table.c:
                parent_ids[table.name] = list(db.scalars(select(table.c.id).where(condition)))
    for table in Base.metadata.sorted_tables:
        if table.name in selected:
            continue
        for column in table.c:
            for fk in column.foreign_keys:
                if fk.column.table.name in parent_ids:
                    selected[table.name] = column.in_(parent_ids[fk.column.table.name])
    for table in reversed(Base.metadata.sorted_tables):
        if table.name in selected:
            db.execute(
                delete(table).where(selected[table.name]),
                execution_options={"synchronize_session": False},
            )
    for job in db.scalars(select(Job).where(Job.patient_id == patient.id)):
        job.result = {}
        job.status = "erased"
    if patient.user_id:
        user = db.get(User, patient.user_id)
        user.active = False
        user.email = "erased-" + user.id.hex + "@example.invalid"
        user.password_hash = hasher.hash(secrets.token_urlsafe(40))
        user.mfa_secret = None
        user.mfa_enabled = False
        for session in db.scalars(select(SessionToken).where(SessionToken.user_id == user.id)):
            session.revoked = True
    patient.label = "Erased patient"
    patient.age = None
    patient.sex = None
    patient.deleted_at = utcnow()
