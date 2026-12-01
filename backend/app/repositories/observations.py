import hashlib
import json

from sqlalchemy import select

from app.models.entities import Observation


def add_observation(db, patient_id, kind, body):
    from app.core.measurement_rules import validate_measurement

    validate_measurement(body.code, body.value, body.unit)
    external = (
        body.external_id
        or hashlib.sha256(
            json.dumps(
                [kind, body.code, body.measured_at.isoformat(), body.value, body.unit],
                sort_keys=True,
            ).encode()
        ).hexdigest()
    )
    old = db.scalar(
        select(Observation).where(
            Observation.patient_id == patient_id,
            Observation.source == body.source,
            Observation.external_id == external,
        )
    )
    if old:
        if old.value != body.value or old.unit != body.unit:
            raise ValueError("Conflicting duplicate; submit explicit versioned correction")
        return old, False
    if body.supersedes_id:
        prev = db.get(Observation, body.supersedes_id)
        if not prev or prev.patient_id != patient_id or prev.kind != kind:
            raise ValueError("Correction target outside patient/domain")
    row = Observation(
        patient_id=patient_id,
        kind=kind,
        external_id=external,
        **body.model_dump(
            exclude={"external_id"},
            include={
                "code",
                "value",
                "unit",
                "measured_at",
                "timezone",
                "source",
                "quality",
                "provenance",
                "details",
                "supersedes_id",
            },
        ),
    )
    db.add(row)
    db.flush()
    return row, True


def current_observations(patient_id, kind=None):
    superseded = select(Observation.supersedes_id).where(Observation.supersedes_id.is_not(None))
    q = select(Observation).where(
        Observation.patient_id == patient_id, Observation.id.not_in(superseded)
    )
    if kind:
        q = q.where(Observation.kind == kind)
    return q.order_by(Observation.measured_at)
