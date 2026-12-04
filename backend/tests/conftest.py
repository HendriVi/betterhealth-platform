import os

os.environ["ENVIRONMENT"] = "test"
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "sqlite:////tmp/betterhealth-tests.db"
)

import pytest
from sqlalchemy.engine import make_url

if "test" not in (make_url(os.environ["DATABASE_URL"]).database or "").lower():
    raise RuntimeError("Refusing destructive fixtures: database name must explicitly contain test")
from app.authentication.security import hasher
from app.database.session import Base, engine, get_db
from app.main import app
from app.models.entities import Assignment, Consent, Organization, Patient, User
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker
from synthetic_credentials import TEST_PASSWORD

os.environ["BETTERHEALTH_DEV_PASSWORD"] = TEST_PASSWORD


@pytest.fixture
def setup():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    with factory() as db:
        org = Organization(name="SYNTHETIC Practice")
        other = Organization(name="SYNTHETIC Other")
        db.add_all([org, other])
        db.flush()
        password = hasher.hash(TEST_PASSWORD)
        c = User(
            org_id=org.id,
            email="clinician@example.com",
            role="clinician",
            verified=True,
            password_hash=password,
        )
        p = User(
            org_id=org.id,
            email="patient@example.com",
            role="patient",
            verified=True,
            password_hash=password,
        )
        alien = User(
            org_id=other.id,
            email="alien@example.com",
            role="clinician",
            verified=True,
            password_hash=password,
        )
        unassigned = User(
            org_id=org.id,
            email="unassigned@example.com",
            role="clinician",
            verified=True,
            password_hash=password,
        )
        db.add_all([c, p, alien, unassigned])
        db.flush()
        patient = Patient(
            org_id=org.id,
            user_id=p.id,
            label="SYNTHETIC Case",
            age=35,
            sex="female",
            synthetic=True,
        )
        db.add(patient)
        db.flush()
        db.add(Assignment(patient_id=patient.id, clinician_id=c.id))
        db.add(
            Consent(
                patient_id=patient.id,
                kind="data_processing",
                granted=True,
                version="v1",
                actor_id=p.id,
            )
        )
        db.commit()
        ids = {
            "patient": str(patient.id),
            "clinician": str(c.id),
            "patient_user": str(p.id),
            "org": str(org.id),
        }

    def override():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = override
    app.middleware_stack = None
    with TestClient(app) as client:

        def login(email):
            r = client.post("/api/v1/auth/login", json={"email": email, "password": TEST_PASSWORD})
            assert r.status_code == 200, r.text
            return {"Authorization": "Bearer " + r.json()["access_token"]}

        headers = {
            k: login(v + "@example.com")
            for k, v in [("c", "clinician"), ("p", "patient"), ("a", "alien"), ("u", "unassigned")]
        }
        yield client, headers, ids, factory
    app.dependency_overrides.clear()


@pytest.fixture
def timed():
    return {
        "measured_at": "2026-01-01T10:00:00+00:00",
        "timezone": "UTC",
        "source": "synthetic",
        "quality": "synthetic",
        "provenance": {"synthetic": True},
    }


@pytest.fixture
def onboard():
    return {
        "height_cm": 170,
        "weight_kg": 70,
        "sleep_hours": 7,
        "activity": "walking",
        "symptoms": ["fatigue"],
        "goals": ["stable energy"],
        "allergies": ["peanut"],
    }
