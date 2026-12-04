"""Rotate only explicitly fictional seeded accounts; preserve all patient records and MFA."""

from app.authentication.security import hasher
from app.core.config import get_settings
from app.database.session import SessionLocal
from app.models.entities import Organization, Patient, SessionToken, User
from sqlalchemy import select

from scripts.dev_credentials import dev_password


def rotate():
    cfg = get_settings()
    if cfg.environment == "production" or (
        cfg.environment == "staging" and not cfg.synthetic_preview
    ):
        raise ValueError("Credential rotation is restricted to an isolated synthetic preview")
    count = 0
    with SessionLocal() as db:
        organizations = select(Organization.id).where(
            Organization.name.in_(["SYNTHETIC BetterHealth", "SYNTHETIC E2E Practice"])
        )
        users = list(
            db.scalars(select(User).where(User.org_id.in_(organizations), User.active.is_(True)))
        )
        digest = hasher.hash(dev_password())
        for user in users:
            if not user.email.startswith("synthetic-") or not user.email.endswith("@example.com"):
                continue
            patient = db.scalar(select(Patient).where(Patient.user_id == user.id))
            if patient is not None and (not patient.synthetic or patient.deleted_at):
                raise ValueError("Non-synthetic account found in fictional seed scope")
            if patient is None and user.role not in {"admin", "clinician", "dietitian"}:
                continue
            user.password_hash = digest
            for session in db.scalars(select(SessionToken).where(SessionToken.user_id == user.id)):
                session.revoked = True
            count += 1
        db.commit()
    return {
        "fictional_accounts_rotated": count,
        "sessions_revoked": True,
        "patient_records_changed": False,
        "mfa_preserved": True,
        "password_printed": False,
    }


if __name__ == "__main__":
    import json

    print(json.dumps(rotate()))
