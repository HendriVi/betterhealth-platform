import secrets
import smtplib
import ssl
from datetime import timedelta
from email.message import EmailMessage

import pyotp
from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.authentication.security import (
    access_patient,
    audit,
    crypt,
    current_user,
    digest,
    hasher,
    tokens,
)
from app.core.config import get_settings
from app.database.session import get_db, utcnow
from app.models.entities import ActionToken, SessionToken, User
from app.schemas.inputs import AcceptInvitation, Invitation, Login, Strict, TokenInput
from app.schemas.outputs import TokenOutput

router = APIRouter(prefix="/auth", tags=["authentication"])
settings = get_settings()


def send_invitation(email, token):
    if not settings.smtp_host or settings.mail_mode == "local_outbox":
        if settings.environment in {"staging", "production"} and not settings.synthetic_preview:
            raise HTTPException(503, "Mail provider unavailable")
        return {"delivery": "development_only", "invitation_token": token}
    msg = EmailMessage()
    msg["From"] = settings.mail_from
    msg["To"] = email
    msg["Subject"] = "BetterHealth invitation"
    msg.set_content(
        f"Accept your invitation at {settings.public_url}/invitation using token: {token}"
    )
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        if settings.smtp_user:
            smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(msg)
    return {"delivery": "sent"}


@router.post("/login", response_model=TokenOutput)
def login(body: Login, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == str(body.email).lower()))
    dummy = hasher.hash("timing-defense-dummy") if not user else user.password_hash
    valid = hasher.verify(body.password, dummy)
    if not user or not valid or not user.active or not user.verified:
        raise HTTPException(401, "Invalid credentials")
    if user.mfa_enabled and (
        not body.otp
        or not user.mfa_secret
        or not pyotp.TOTP(crypt().decrypt(user.mfa_secret.encode()).decode()).verify(
            body.otp, valid_window=1
        )
    ):
        raise HTTPException(401, "Invalid credentials")
    result = tokens(db, user)
    audit(db, user, "auth.login", user.id)
    db.commit()
    return result


@router.post("/refresh", response_model=TokenOutput)
def refresh(body: TokenInput, db: Session = Depends(get_db)):
    session = db.scalar(
        select(SessionToken).where(SessionToken.token_hash == digest(body.token)).with_for_update()
    )
    if not session or session.revoked or session.expires_at <= utcnow():
        raise HTTPException(401, "Invalid refresh token")
    user = db.get(User, session.user_id)
    if not user or not user.active or not user.verified:
        raise HTTPException(401, "Inactive account")
    session.revoked = True
    result = tokens(db, user)
    db.commit()
    return result


@router.post("/logout")
def logout(user=Depends(current_user), db: Session = Depends(get_db)):
    for row in db.scalars(select(SessionToken).where(SessionToken.user_id == user.id)):
        row.revoked = True
    audit(db, user, "auth.revoke_all", user.id)
    db.commit()
    return {"status": "revoked"}


@router.post("/invitations", status_code=201)
def invite(body: Invitation, user=Depends(current_user), db: Session = Depends(get_db)):
    if user.role not in {"admin", "clinician"} or (
        user.role == "clinician" and body.role != "patient"
    ):
        raise HTTPException(403, "Invitation not permitted")
    if db.scalar(select(User).where(User.email == str(body.email).lower())):
        raise HTTPException(409, "Account already exists")
    if body.role == "patient" and not body.patient_id:
        raise HTTPException(422, "Patient ID required")
    patient = access_patient(db, user, body.patient_id, False) if body.patient_id else None
    if patient and patient.user_id:
        raise HTTPException(409, "Patient already linked")
    invited = User(
        org_id=user.org_id,
        email=str(body.email).lower(),
        role=body.role,
        password_hash=hasher.hash(secrets.token_urlsafe(40)),
    )
    db.add(invited)
    db.flush()
    if patient:
        patient.user_id = invited.id
    raw = secrets.token_urlsafe(40)
    db.add(
        ActionToken(
            user_id=invited.id,
            token_hash=digest(raw),
            purpose="invitation",
            expires_at=utcnow() + timedelta(hours=24),
        )
    )
    result = send_invitation(invited.email, raw)
    audit(db, user, "auth.invite", invited.id)
    db.commit()
    return result


@router.post("/invitations/accept")
def accept(body: AcceptInvitation, db: Session = Depends(get_db)):
    row = db.scalar(
        select(ActionToken).where(ActionToken.token_hash == digest(body.token)).with_for_update()
    )
    if not row or row.used or row.purpose != "invitation" or row.expires_at <= utcnow():
        raise HTTPException(400, "Expired or invalid invitation")
    user = db.get(User, row.user_id)
    if not user:
        raise HTTPException(400, "Account unavailable")
    user.password_hash = hasher.hash(body.password)
    user.verified = True
    row.used = True
    audit(db, user, "auth.invitation_accept", user.id)
    db.commit()
    return {"status": "verified"}


class MFASetupInput(Strict):
    password: str | None = Field(default=None, min_length=12, max_length=128)


@router.post("/mfa/setup")
def mfa_setup(
    body: MFASetupInput | None = None, user=Depends(current_user), db: Session = Depends(get_db)
):
    if get_settings().environment in {"staging", "production"} and (
        not body or not body.password or not hasher.verify(body.password, user.password_hash)
    ):
        raise HTTPException(403, "Confirm your current password before enrolling an authenticator")
    if user.mfa_enabled:
        raise HTTPException(409, "MFA already enabled")
    secret = pyotp.random_base32()
    user.mfa_secret = crypt().encrypt(secret.encode()).decode()
    db.commit()
    return {
        "provisioning_uri": pyotp.TOTP(secret).provisioning_uri(
            user.email, issuer_name="BetterHealth"
        )
    }


@router.post("/mfa/enable")
def mfa_enable(body: TokenInput, user=Depends(current_user), db: Session = Depends(get_db)):
    if not user.mfa_secret or not pyotp.TOTP(
        crypt().decrypt(user.mfa_secret.encode()).decode()
    ).verify(body.token, valid_window=1):
        raise HTTPException(400, "Invalid MFA challenge")
    user.mfa_enabled = True
    for session in db.scalars(select(SessionToken).where(SessionToken.user_id == user.id)):
        session.revoked = True
    audit(db, user, "auth.mfa_enable", user.id)
    db.commit()
    return {"enabled": True, "reauthentication_required": True}
