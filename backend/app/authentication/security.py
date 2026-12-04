import hashlib
import secrets
from datetime import timedelta
from uuid import UUID

import jwt
from cryptography.fernet import Fernet
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.session import get_db, utcnow
from app.models.entities import Assignment, Audit, Consent, Patient, SessionToken, User

hasher = PasswordHash.recommended()
bearer = HTTPBearer(auto_error=False)
settings = get_settings()


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def crypt():
    key = settings.totp_encryption_key
    if not key:
        import base64

        key = base64.urlsafe_b64encode(
            hashlib.sha256(settings.secret_key.encode()).digest()
        ).decode()
    return Fernet(key.encode())


def audit(db, user, action, resource_id, patient_id=None):
    db.add(
        Audit(
            org_id=user.org_id,
            actor_id=user.id,
            patient_id=patient_id,
            action=action,
            resource_id=str(resource_id),
        )
    )


def tokens(db, user):
    raw = secrets.token_urlsafe(48)
    session = SessionToken(
        user_id=user.id,
        token_hash=digest(raw),
        expires_at=utcnow() + timedelta(days=settings.refresh_days),
    )
    db.add(session)
    db.flush()
    access = jwt.encode(
        {
            "sub": str(user.id),
            "sid": str(session.id),
            "type": "access",
            "iat": utcnow(),
            "exp": utcnow() + timedelta(minutes=settings.access_minutes),
            "iss": "betterhealth",
            "aud": "betterhealth-api",
        },
        settings.secret_key,
        algorithm="HS256",
    )
    return {
        "access_token": access,
        "refresh_token": raw,
        "token_type": "bearer",
        "expires_in": settings.access_minutes * 60,
    }


def current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
):
    try:
        claim = jwt.decode(
            credentials.credentials if credentials else request.cookies.get("bh_access", ""),
            settings.secret_key,
            algorithms=["HS256"],
            audience="betterhealth-api",
            issuer="betterhealth",
        )
        if claim["type"] != "access":
            raise ValueError()
        user = db.get(User, UUID(claim["sub"]))
        session = db.get(SessionToken, UUID(claim["sid"]))
        if (
            not user
            or not user.active
            or not user.verified
            or not session
            or session.revoked
            or session.user_id != user.id
            or session.expires_at <= utcnow()
        ):
            raise ValueError()
        if (
            settings.enforce_staff_mfa
            and user.role in {"admin", "clinician", "dietitian", "researcher"}
            and not user.mfa_enabled
            and not request.url.path.startswith("/api/v1/auth/mfa/")
        ):
            raise HTTPException(
                403, "Set up two-factor authentication before accessing clinical records"
            )
        return user
    except (jwt.PyJWTError, ValueError, KeyError):
        raise HTTPException(401, "Invalid or revoked session") from None


def clinician(user):
    if user.role not in {"clinician", "dietitian"}:
        raise HTTPException(403, "Clinical role required")


def access_patient(db, user, patient_id, require_consent=True):
    patient = db.get(Patient, patient_id)
    if not patient or patient.deleted_at is not None or patient.org_id != user.org_id:
        raise HTTPException(404, "Patient not found")
    if settings.synthetic_preview and not patient.synthetic:
        raise HTTPException(404, "Patient not found")
    allowed = (
        user.role == "admin"
        or patient.user_id == user.id
        or (
            user.role in {"clinician", "dietitian"}
            and db.get(Assignment, (patient.id, user.id)) is not None
        )
    )
    if not allowed:
        raise HTTPException(404, "Patient not found")
    if require_consent:
        consent = db.scalar(
            select(Consent)
            .where(Consent.patient_id == patient.id, Consent.kind == "data_processing")
            .order_by(Consent.created_at.desc())
        )
        if not consent or not consent.granted:
            raise HTTPException(403, "Active data-processing consent required")
    return patient
