"""Signed audit checkpoints detect changes; independent anchoring is an operational requirement."""

import hashlib
import hmac
import json

from sqlalchemy import select

from app.core.config import get_settings
from app.models.entities import Audit
from app.operations.models import AuditCheckpoint


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()


def event_hashes(db, org):
    return [
        {
            "id": str(a.id),
            "sha256": hashlib.sha256(
                canonical(
                    {
                        "id": a.id,
                        "org_id": a.org_id,
                        "actor_id": a.actor_id,
                        "patient_id": a.patient_id,
                        "action": a.action,
                        "resource_id": a.resource_id,
                        "created_at": a.created_at.isoformat(),
                    }
                )
            ).hexdigest(),
        }
        for a in db.scalars(
            select(Audit).where(Audit.org_id == org).order_by(Audit.created_at, Audit.id)
        )
    ]


def signing_key():
    cfg = get_settings()
    if cfg.audit_signing_key:
        return cfg.audit_signing_key.encode()
    if cfg.environment in {"staging", "production"}:
        raise ValueError("Independent audit signing key required")
    return (cfg.secret_key + ":audit-development-only").encode()


def checkpoint(db, user):
    from app.models.entities import Organization

    # Serialize checkpoints for this organization, including concurrent PostgreSQL requests.
    db.scalar(select(Organization).where(Organization.id == user.org_id).with_for_update())
    previous = db.scalar(
        select(AuditCheckpoint)
        .where(AuditCheckpoint.org_id == user.org_id)
        .order_by(AuditCheckpoint.created_at.desc(), AuditCheckpoint.id.desc())
    )
    hashes = event_hashes(db, user.org_id)
    prior = previous.digest if previous else "0" * 64
    digest = hashlib.sha256(canonical({"previous": prior, "events": hashes})).hexdigest()
    key = signing_key()
    row = AuditCheckpoint(
        org_id=user.org_id,
        actor_id=user.id,
        event_hashes=hashes,
        previous_digest=prior,
        digest=digest,
        signature=hmac.new(key, digest.encode(), hashlib.sha256).hexdigest(),
        key_id=hashlib.sha256(key).hexdigest()[:16],
    )
    db.add(row)
    db.flush()
    return row


def verify(db, org):
    rows = list(
        db.scalars(
            select(AuditCheckpoint)
            .where(AuditCheckpoint.org_id == org)
            .order_by(AuditCheckpoint.created_at, AuditCheckpoint.id)
        )
    )
    current = {r["id"]: r["sha256"] for r in event_hashes(db, org)}
    previous = "0" * 64
    key = signing_key()
    for row in rows:
        digest = hashlib.sha256(
            canonical({"previous": row.previous_digest, "events": row.event_hashes})
        ).hexdigest()
        valid = (
            row.previous_digest == previous
            and digest == row.digest
            and hmac.compare_digest(
                row.signature, hmac.new(key, digest.encode(), hashlib.sha256).hexdigest()
            )
        )
        if not valid or any(current.get(r["id"]) != r["sha256"] for r in row.event_hashes):
            return {
                "valid": False,
                "checkpoint_id": str(row.id),
                "reason": "Audit change, deletion, chain break or signing-key mismatch detected",
            }
        previous = row.digest
    return {
        "valid": True if rows else None,
        "checkpoints": len(rows),
        "covered_events": len(rows[-1].event_hashes) if rows else 0,
        "uncheckpointed_events": len(current) - (len(rows[-1].event_hashes) if rows else 0),
        "independently_anchored": False,
        "limitation": "Export checkpoints to independently controlled immutable storage; an operator holding both DB and signing key can forge history",
    }
