"""Cross-module boundaries that neither predecessor could test in isolation."""

from datetime import timedelta
from uuid import UUID

import pytest
from app.core.config import get_settings
from app.database.session import utcnow
from app.models.entities import Consent, NutritionPlan, Organization, Patient, User

P = "/api/v1"


def test_research_plan_visibility_is_consistent_across_clinical_surfaces(setup):
    client, headers, ids, factory = setup
    pid = ids["patient"]
    with factory() as db:
        row = NutritionPlan(
            patient_id=UUID(pid),
            created_by=UUID(ids["clinician"]),
            strategy="maintenance",
            status="research_draft",
            version=1,
            constraints={"mode": "C"},
            content={"mode": "experimental_predictive", "sensitive_experimental_estimate": 123.456},
        )
        db.add(row)
        db.commit()
        rid = str(row.id)

    def clinical_surfaces():
        for path, key in [
            (f"/nutrition/plans?patient_id={pid}", "items"),
            (f"/precision/patients/{pid}/report", "plans"),
        ]:
            response = client.get(P + path, headers=headers["c"])
            assert response.status_code == 200
            assert all(r["id"] != rid for r in response.json()[key])
        for path in [f"/patients/{pid}/timeline", f"/product/patients/{pid}/timeline"]:
            response = client.get(P + path, headers=headers["c"])
            assert response.status_code == 200
            assert all(r["record"]["id"] != rid for r in response.json()["items"])

    clinical_surfaces()
    assert (
        client.get(P + f"/precision/plans/{rid}/explanation", headers=headers["c"]).status_code
        == 404
    )
    with factory() as db:
        db.add(
            Consent(
                patient_id=UUID(pid),
                actor_id=UUID(ids["patient_user"]),
                kind="research",
                granted=True,
                version="SYNTHETIC explicit research",
            )
        )
        db.commit()
    assert (
        client.get(P + f"/precision/plans/{rid}/explanation", headers=headers["c"]).status_code
        == 200
    )
    for who in ["c", "p"]:
        output = client.get(P + f"/patients/{pid}/export", headers=headers[who]).json()
        assert all(r["id"] != rid for r in output["records"]["nutrition_plans"])
        assert "sensitive_experimental_estimate" not in str(output)
    assert (
        client.post(
            P + f"/nutrition/plans/{rid}/approve",
            headers=headers["c"],
            json={"rationale": "SYNTHETIC cannot promote experimental plan"},
        ).status_code
        == 409
    )
    with factory() as db:
        db.add(
            Consent(
                patient_id=UUID(pid),
                actor_id=UUID(ids["patient_user"]),
                kind="research",
                granted=False,
                version="SYNTHETIC revoked",
            )
        )
        db.commit()
    clinical_surfaces()
    assert (
        client.get(P + f"/precision/plans/{rid}/explanation", headers=headers["p"]).status_code
        == 404
    )


def test_challenge_cannot_link_another_patients_care_episode(setup):
    from app.precision.models import ChallengeProtocol
    from app.product.models import Episode

    client, headers, ids, factory = setup
    with factory() as db:
        other = Patient(
            org_id=UUID(ids["org"]), label="SYNTHETIC unassigned other patient", synthetic=True
        )
        db.add(other)
        db.flush()
        episode = Episode(
            patient_id=other.id,
            owner_id=UUID(ids["clinician"]),
            goal="SYNTHETIC isolation",
            review_at=utcnow() + timedelta(days=7),
            requirements={},
            challenges=[],
        )
        protocol = ChallengeProtocol(
            org_id=UUID(ids["org"]),
            key="synthetic-isolation",
            name="SYNTHETIC relationship test",
            items=[],
            instructions="SYNTHETIC relationship authorization test",
            eligibility={},
            recording_requirements={},
            repeatability_criteria={},
            created_by=UUID(ids["clinician"]),
        )
        db.add_all([episode, protocol])
        db.commit()
        eid = str(episode.id)
        prid = str(protocol.id)
    r = client.post(
        P + f"/precision/patients/{ids['patient']}/challenges",
        headers=headers["c"],
        json={
            "protocol_id": prid,
            "episode_id": eid,
            "scheduled_for": (utcnow() + timedelta(days=1)).isoformat(),
            "clinical_authorization": "SYNTHETIC explicit review does not authorize another patient",
        },
    )
    assert r.status_code == 404


def test_non_synthetic_study_enrollment_keeps_phase5_pilot_gate(setup, monkeypatch):
    client, headers, ids, factory = setup
    monkeypatch.setattr(get_settings(), "pilot_activation", False)
    with factory() as db:
        patient = db.get(Patient, UUID(ids["patient"]))
        patient.synthetic = False
        db.add(
            Consent(
                patient_id=patient.id,
                actor_id=UUID(ids["patient_user"]),
                kind="research",
                granted=True,
                version="SYNTHETIC fixture representing consent",
            )
        )
        db.commit()
    r = client.post(
        P + f"/precision/patients/{ids['patient']}/study-periods",
        headers=headers["c"],
        json={
            "study_key": "synthetic-gate",
            "phase": "calibration",
            "starts_at": utcnow().isoformat(),
            "ends_at": (utcnow() + timedelta(days=14)).isoformat(),
        },
    )
    assert r.status_code == 403 and "pilot activation" in r.text


@pytest.mark.parametrize("branch", ["851a8f258be8", "067a70208bee"])
def test_branch_upgrade_and_merge_roundtrip_preserve_existing_records(
    tmp_path, monkeypatch, branch
):
    import app.core.config as config_module
    from alembic import command
    from alembic.config import Config
    from app.core.config import Settings
    from app.operations.models import Appointment
    from app.precision.models import StudyPeriod
    from sqlalchemy import create_engine, inspect, text
    from sqlalchemy.orm import Session

    target = "sqlite:///" + str(tmp_path / "merge-test.db")
    monkeypatch.setattr(config_module, "get_settings", lambda: Settings(database_url=target))
    cfg = Config("alembic.ini")
    command.upgrade(cfg, branch)
    engine = create_engine(target)
    with Session(engine) as db:
        org = Organization(name="SYNTHETIC preserved branch")
        db.add(org)
        db.flush()
        user = User(
            org_id=org.id,
            email="synthetic-preserved@example.com",
            password_hash="not-a-login",
            role="clinician",
            verified=True,
        )
        db.add(user)
        db.flush()
        patient = Patient(org_id=org.id, label="SYNTHETIC preserved patient", synthetic=True)
        db.add(patient)
        db.flush()
        model = Appointment if branch == "851a8f258be8" else StudyPeriod
        extra = (
            {"kind": "consultation", "preferred_at": utcnow(), "timezone": "Europe/Zurich"}
            if model is Appointment
            else {
                "study_key": "synthetic-preserve",
                "phase": "calibration",
                "starts_at": utcnow(),
                "ends_at": utcnow() + timedelta(days=14),
                "recorded_by": user.id,
            }
        )
        record = model(patient_id=patient.id, **extra)
        db.add(record)
        db.commit()
        pid = patient.id
        record_id = record.id

    def counts():
        with engine.connect() as c:
            return {
                t: c.execute(text('SELECT count(*) FROM "' + t + '"')).scalar()
                for t in inspect(engine).get_table_names()
                if t != "alembic_version"
            }

    before = counts()
    command.upgrade(cfg, "head")
    command.check(cfg)
    assert all(counts()[t] == v for t, v in before.items())
    from alembic.util import CommandError

    with pytest.raises(CommandError, match="Ambiguous walk"):
        command.downgrade(cfg, "-1")
    merged_counts = counts()
    # A merge has two parents: select one explicitly to unmerge its version row only.
    command.downgrade(cfg, "851a8f258be8")
    assert counts() == merged_counts
    command.upgrade(cfg, "head")
    command.check(cfg)
    with Session(engine) as db:
        assert db.get(Patient, pid).label == "SYNTHETIC preserved patient"
        assert db.get(model, record_id).patient_id == pid
    assert all(counts()[t] == v for t, v in before.items())
    engine.dispose()
