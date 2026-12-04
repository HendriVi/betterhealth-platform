import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import login, logout, refresh
from app.authentication.security import audit, current_user, digest, hasher
from app.core.config import get_settings
from app.database.session import get_db, utcnow
from app.models.entities import ActionToken, Consent, Organization, Patient, SessionToken, User
from app.product.schemas import EmailInput, Register, Reset
from app.schemas.inputs import Login, TokenInput

router = APIRouter(prefix="/auth/browser", tags=["browser sessions"])
DB = Depends(get_db)


def cookies(response, result):
    settings = get_settings()
    secure = settings.environment in {"staging", "production"} or (
        settings.synthetic_preview and settings.public_url.startswith("https://")
    )
    response.set_cookie(
        "bh_access",
        result["access_token"],
        httponly=True,
        secure=secure,
        samesite="strict",
        max_age=settings.access_minutes * 60,
        path="/",
    )
    response.set_cookie(
        "bh_refresh",
        result["refresh_token"],
        httponly=True,
        secure=secure,
        samesite="strict",
        max_age=settings.refresh_days * 86400,
        path="/api/v1/auth/browser",
    )


@router.get("/config")
def config(response: Response):
    settings = get_settings()
    nonce = secrets.token_urlsafe(32)
    response.set_cookie(
        "bh_csrf",
        nonce,
        secure=settings.environment in {"staging", "production"}
        or (settings.synthetic_preview and settings.public_url.startswith("https://")),
        samesite="strict",
        max_age=86400,
        path="/",
    )
    return {
        "csrf": nonce,
        "sandbox": settings.environment in {"development", "test"} or settings.synthetic_preview,
        "clinical_activation": False,
        "country": "CH",
        "monitoring": "Not continuously monitored",
    }


@router.post("/login")
def browser_login(body: Login, response: Response, db: Session = DB):
    cookies(response, login(body, db))
    user = db.scalar(select(User).where(User.email == str(body.email).lower()))
    return {
        "authenticated": True,
        "mfa_setup_required": bool(
            get_settings().enforce_staff_mfa
            and user
            and user.role in {"admin", "clinician", "dietitian", "researcher"}
            and not user.mfa_enabled
        ),
    }


@router.post("/refresh")
def browser_refresh(request: Request, response: Response, db: Session = DB):
    raw = request.cookies.get("bh_refresh")
    if not raw:
        raise HTTPException(401, "Sign in required")
    cookies(response, refresh(TokenInput(token=raw), db))
    return {"authenticated": True}


@router.post("/logout")
def browser_logout(response: Response, user=Depends(current_user), db: Session = DB):
    logout(user, db)
    response.delete_cookie("bh_access", path="/")
    response.delete_cookie("bh_refresh", path="/api/v1/auth/browser")
    return {"authenticated": False}


def development():
    if (
        get_settings().environment not in {"development", "test"}
        and not get_settings().synthetic_preview
    ):
        raise HTTPException(
            503,
            "Public enrollment and recovery require reviewed mail and clinical release configuration",
        )


@router.post("/register", status_code=201)
def register(body: Register, db: Session = DB):
    cfg = get_settings()
    synthetic = cfg.environment in {"development", "test"} or cfg.synthetic_preview
    if not synthetic and not cfg.public_enrollment_enabled:
        raise HTTPException(
            503, "Public enrollment awaits configured mail delivery and independent release review"
        )
    if db.scalar(select(User).where(User.email == str(body.email).lower())):
        raise HTTPException(409, "Account unavailable; sign in or request recovery")
    org = Organization(
        name="SYNTHETIC external demo account" if synthetic else "External personal account"
    )
    db.add(org)
    db.flush()
    user = User(
        org_id=org.id,
        email=str(body.email).lower(),
        password_hash=hasher.hash(body.password),
        role="patient",
        verified=False,
    )
    db.add(user)
    db.flush()
    patient = Patient(
        org_id=org.id, user_id=user.id, label=body.label, age=body.age, synthetic=synthetic
    )
    db.add(patient)
    db.flush()
    db.add(
        Consent(
            patient_id=patient.id,
            actor_id=user.id,
            kind="data_processing",
            granted=True,
            version="phase4-v1",
        )
    )
    raw = secrets.token_urlsafe(40)
    db.add(
        ActionToken(
            user_id=user.id,
            token_hash=digest(raw),
            purpose="verify_email",
            expires_at=utcnow() + timedelta(hours=24),
        )
    )
    audit(
        db,
        user,
        "auth.self_register.synthetic" if synthetic else "auth.self_register",
        patient.id,
        patient.id,
    )
    if not synthetic:
        from app.integrations.email import send_action

        try:
            send_action(user.email, "verify", raw)
        except Exception:
            raise HTTPException(
                503, "Verification delivery unavailable; please retry later"
            ) from None
    db.commit()
    return {
        "status": "verification_required",
        "synthetic": synthetic,
        **({"development_token": raw} if synthetic else {"delivery": "smtp"}),
    }


@router.post("/verify")
def verify(body: TokenInput, db: Session = DB):
    row = db.scalar(
        select(ActionToken).where(ActionToken.token_hash == digest(body.token)).with_for_update()
    )
    if not row or row.used or row.purpose != "verify_email" or row.expires_at <= utcnow():
        raise HTTPException(400, "Expired or invalid verification")
    user = db.get(User, row.user_id)
    if not user:
        raise HTTPException(400, "Account unavailable")
    user.verified = True
    row.used = True
    audit(db, user, "auth.email_verified", user.id)
    db.commit()
    return {"verified": True}


@router.post("/recovery")
def recovery(body: EmailInput, db: Session = DB):
    cfg = get_settings()
    synthetic = cfg.environment in {"development", "test"} or cfg.synthetic_preview
    if not synthetic and not cfg.public_enrollment_enabled:
        raise HTTPException(
            503, "Recovery awaits configured mail delivery and independent release review"
        )
    result = {
        "status": "If eligible, recovery instructions are available through the configured service"
    }
    user = db.scalar(select(User).where(User.email == str(body.email).lower()))
    if user:
        raw = secrets.token_urlsafe(40)
        db.add(
            ActionToken(
                user_id=user.id,
                token_hash=digest(raw),
                purpose="password_reset",
                expires_at=utcnow() + timedelta(minutes=30),
            )
        )
        if synthetic:
            result["development_token"] = raw
        else:
            from app.integrations.email import send_action

            try:
                send_action(user.email, "reset", raw)
            except Exception:
                db.rollback()
                return result
        db.commit()
    return result


@router.post("/reset")
def reset(body: Reset, db: Session = DB):
    row = db.scalar(
        select(ActionToken).where(ActionToken.token_hash == digest(body.token)).with_for_update()
    )
    if not row or row.used or row.purpose != "password_reset" or row.expires_at <= utcnow():
        raise HTTPException(400, "Expired or invalid recovery")
    user = db.get(User, row.user_id)
    if not user:
        raise HTTPException(400, "Account unavailable")
    user.password_hash = hasher.hash(body.password)
    row.used = True
    for session in db.scalars(select(SessionToken).where(SessionToken.user_id == user.id)):
        session.revoked = True
    audit(db, user, "auth.password_reset", user.id)
    db.commit()
    return {"status": "password_reset"}
