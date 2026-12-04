"""One visibility policy for conventional care and research-only weekly plans."""

from sqlalchemy import select

from app.models.entities import Consent


def research_plan(row):
    def field(name, default=None):
        return row.get(name, default) if isinstance(row, dict) else getattr(row, name, default)

    return (
        field("status") == "research_draft"
        or (field("constraints", {}) or {}).get("mode") == "C"
        or (field("content", {}) or {}).get("mode") == "experimental_predictive"
    )


def visible_plan(db, user, row):
    if user.role == "patient":
        return row.status == "approved" and not research_plan(row)
    if not research_plan(row):
        return True
    if user.role not in {"clinician", "dietitian", "researcher"}:
        return False
    consent = db.scalar(
        select(Consent)
        .where(Consent.patient_id == row.patient_id, Consent.kind == "research")
        .order_by(Consent.created_at.desc())
    )
    return bool(consent and consent.granted)
