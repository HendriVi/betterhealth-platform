"""End-to-end acceptance of the precision-nutrition workflow over real HTTP (synthetic data only).

Runs against a live API (e.g. docker-compose.backend.yml) backed by PostgreSQL. All accounts,
patients and measurements are synthetic and labelled SYNTHETIC. Refuses non-local targets.

  1. bootstrap SQL for one synthetic admin (development databases only):
       python scripts/weizmann_e2e.py --print-bootstrap-sql | docker compose -f docker-compose.backend.yml exec -T db psql -U betterhealth -d betterhealth
  2. run:
       PYTHONPATH=backend:. python scripts/weizmann_e2e.py --base-url http://127.0.0.1:3000

Writes a JSON acceptance log to research/weizmann/reports/e2e-acceptance.json.
"""

from __future__ import annotations

import argparse
import json
import secrets
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse

import httpx

from scripts.dev_credentials import dev_password

ADMIN_EMAIL = "synthetic-admin@example.com"
PASSWORD = dev_password()  # generated per machine; see scripts/dev_credentials.py
OUT = (
    Path(__file__).resolve().parents[1]
    / "research"
    / "weizmann"
    / "reports"
    / "e2e-acceptance.json"
)
LABS = [
    ("hba1c", "%"),
    ("fasting_glucose", "mmol/L"),
    ("fasting_insulin", "uIU/mL"),
    ("triglycerides", "mg/dL"),
    ("hdl", "mg/dL"),
]


def bootstrap_sql():
    from pwdlib import PasswordHash

    org, user = uuid.uuid4(), uuid.uuid4()
    digest = PasswordHash.recommended().hash(PASSWORD)
    now = datetime.now(UTC).isoformat()
    return (
        "BEGIN;\n"
        f"INSERT INTO organizations (id, name, created_at) VALUES ('{org}', 'SYNTHETIC E2E Practice', '{now}');\n"
        "INSERT INTO users (id, org_id, email, password_hash, role, verified, active, mfa_enabled, created_at) "
        f"VALUES ('{user}', '{org}', '{ADMIN_EMAIL}', '{digest}', 'admin', true, true, false, '{now}')\n"
        # Re-running sets the existing synthetic admin to the current generated password.
        "ON CONFLICT (email) DO UPDATE SET password_hash = EXCLUDED.password_hash;\n"
        "COMMIT;\n"
    )


class PoliteClient(httpx.Client):
    """Honours 429 Retry-After from the API's rate limiter instead of failing."""

    def request(self, *args, **kwargs):
        import time

        for _ in range(5):
            response = super().request(*args, **kwargs)
            if response.status_code != 429:
                return response
            time.sleep(int(response.headers.get("Retry-After", "60")))
        return response


class Run:
    def __init__(self, base):
        host = urlparse(base).hostname
        if host not in {"127.0.0.1", "localhost"}:
            raise SystemExit("Refusing non-local target")
        self.c = PoliteClient(base_url=base.rstrip("/") + "/api/v1", timeout=120)
        self.log: list[dict] = []
        self.failures = 0

    def check(self, step, name, ok, detail=None):
        self.log.append({"step": step, "check": name, "passed": bool(ok), "detail": detail})
        print(
            ("PASS " if ok else "FAIL ")
            + f"[{step}] {name}"
            + (f" -> {detail}" if not ok and detail else "")
        )
        if not ok:
            self.failures += 1
        return ok

    def login(self, email, password=PASSWORD):
        r = self.c.post("/auth/login", json={"email": email, "password": password})
        r.raise_for_status()
        return {"Authorization": "Bearer " + r.json()["access_token"]}

    def invite(self, headers, email, role, patient_id=None):
        body = {"email": email, "role": role, **({"patient_id": patient_id} if patient_id else {})}
        r = self.c.post("/auth/invitations", headers=headers, json=body)
        r.raise_for_status()
        token = r.json()["invitation_token"]
        self.c.post(
            "/auth/invitations/accept", json={"token": token, "password": PASSWORD}
        ).raise_for_status()
        return self.login(email)


def timed(at, **extra):
    return {
        "measured_at": at,
        "timezone": "UTC",
        "source": "synthetic",
        "quality": "synthetic",
        "provenance": {"synthetic": True, "generator": "journeys-v1"},
        **extra,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:3000")
    ap.add_argument("--print-bootstrap-sql", action="store_true")
    ap.add_argument("--profile", type=int, default=0)
    ap.add_argument("--output", type=Path, default=OUT)
    ap.add_argument("--target-label", default="local docker-compose.backend.yml (PostgreSQL)")
    args = ap.parse_args()
    if args.print_bootstrap_sql:
        sys.stdout.write(bootstrap_sql())
        return
    from ml.research.journeys import FOODS, generate

    j = generate(1 + args.profile, seed=2026)[args.profile]
    run = Run(args.base_url)
    tag = secrets.token_hex(3)
    admin = run.login(ADMIN_EMAIL)
    c = run.invite(admin, f"synthetic-clinician-{tag}@example.com", "clinician")
    other = run.invite(admin, f"synthetic-unassigned-{tag}@example.com", "clinician")
    r = run.c.post(
        "/patients",
        headers=c,
        json={
            "label": f"SYNTHETIC {j['profile_id']}",
            "age": j["age"],
            "sex": j["sex"],
            "synthetic": True,
        },
    )
    r.raise_for_status()
    pid = r.json()["id"]
    p = run.invite(c, f"synthetic-patient-{tag}@example.com", "patient", pid)
    q = {"patient_id": pid}
    run.c.post(
        "/consents",
        params=q,
        headers=p,
        json={"kind": "data_processing", "granted": True, "version": "v1"},
    ).raise_for_status()

    # 1 intake
    intake = {
        "height_cm": 170,
        "weight_kg": round(j["bmi"] * 1.7**2, 1),
        "sleep_hours": 7,
        "activity": "walking",
        "symptoms": ["fatigue"],
        "goals": ["stable energy"],
        "allergies": j["allergies"] or ["peanut"],
        "medications": [m["name"] for m in j["medications"]],
    }
    r = run.c.post("/onboarding", params=q, headers=p, json=intake)
    run.check(1, "patient intake recorded", r.status_code == 201, r.text)
    onboarding_id = r.json()["id"]
    plan_body = {
        "energy_min": 1500,
        "energy_max": 2600,
        "protein_min": 50,
        "fiber_min": 15,
        "max_recipe_repeats_per_week": 7,
    }
    r = run.c.post(f"/precision/patients/{pid}/plans/weekly", headers=c, json=plan_body)
    run.check(
        1,
        "planning blocked before clinician verification of intake",
        r.status_code == 409,
        r.status_code,
    )
    r = run.c.post(f"/onboarding/{onboarding_id}/verify", headers=c)
    run.check(1, "clinician verified intake", r.status_code == 200, r.text)

    # incomplete-data variant: calibration before bloodwork/CGM
    r = run.c.get(f"/precision/patients/{pid}/calibration", headers=c)
    missing = r.json().get("missing", [])
    run.check(
        2,
        "incomplete data reported explicitly before bloodwork/CGM",
        any("bloodwork" in m for m in missing) and any("CGM" in m for m in missing),
        missing,
    )

    # 2 bloodwork
    t0 = datetime.fromisoformat(j["meals"][0]["consumed_at"]).replace(hour=7, minute=0)
    ok = True
    for code, unit in LABS:
        body = {
            **timed(t0.isoformat()),
            "code": code,
            "value": j["labs_baseline"][code],
            "unit": unit,
            "fasting": True,
            "specimen_id": f"SYN-{code}",
            "methodology": "synthetic laboratory",
        }
        ok &= run.c.post("/biomarkers", params=q, headers=c, json=body).status_code == 201
    run.check(2, "baseline bloodwork recorded (5 analytes)", ok)

    # 3 medications
    meds = j["medications"] or [{"name": "Quetiapine"}]
    ok = all(
        run.c.post(
            "/medications",
            params=q,
            headers=c,
            json={
                "name": m["name"],
                "category": "medication",
                "started_at": "2025-06-01T00:00:00+00:00",
                "source": "synthetic",
            },
        ).status_code
        == 201
        for m in meds
    )
    run.check(3, "medication list recorded by clinician", ok)

    # 4 optional microbiome
    if j["microbiome"]:
        micro = {
            "collected_at": j["microbiome"]["collected_at"],
            "timezone": "UTC",
            "methodology": "synthetic summary",
            "database_version": "synthetic-v1",
            "batch": "syn",
            "provenance": {"synthetic": True},
            "format": "generic",
            "content": f"shannon\t{j['microbiome']['shannon']}",
            "kind": "alpha_diversity",
            "unit": "index",
        }
        r = run.c.post("/microbiome/import", params=q, headers=c, json=micro)
        run.check(4, "optional microbiome summary recorded", r.status_code == 201, r.text)
    else:
        run.check(4, "microbiome absent and treated as optional", True)

    # 5 CGM calibration (weeks 1-2)
    end_calibration = datetime.fromisoformat(j["cgm"][0][0]) + timedelta(days=14)
    week12_start = end_calibration + timedelta(days=63)
    calib = [(t, v) for t, v in j["cgm"] if datetime.fromisoformat(t) < end_calibration]
    csv = "timestamp,glucose\n" + "\n".join(f"{t},{v}" for t, v in calib)
    r = run.c.post("/glucose/import", params=q, headers=p, json={"content": csv, "unit": "mmol/L"})
    run.check(
        5,
        "14-day CGM imported",
        r.status_code == 200 and r.json().get("imported", 0) > 3000,
        r.text[:200],
    )

    # 6 habitual logging: foods + confirmed meals (logged ones only; omissions preserved)
    foods = {}
    for name, (carb, fiber, protein, fat, energy) in FOODS.items():
        body = {
            "name": f"SYNTHETIC {name} {tag}",
            "source": "synthetic",
            "source_version": "journeys-v1",
            "source_record": {"synthetic": True, "Category": "synthetic"},
            "license": "CC0 synthetic",
            "allergen_reviewed": True,
            "allergens": [],
            "tags": ["vegetarian"] if name not in {"salad_chicken", "potato_fish"} else [],
            "price_per_100g": 1.0,
            "nutrients": [
                {"code": c, "per_100g": v, "unit": "kcal" if c == "energy" else "g"}
                for c, v in zip(
                    ["carbohydrate", "fiber", "protein", "fat", "energy"],
                    [carb, fiber, protein, fat, energy],
                )
            ]
            + [{"code": "sugar", "per_100g": carb / 5, "unit": "g"}],
        }
        foods[name] = run.c.post("/foods", headers=c, json=body).json()["id"]
    peanut = run.c.post(
        "/foods",
        headers=c,
        json={**body, "name": f"SYNTHETIC peanut snack {tag}", "allergens": ["peanut"], "tags": []},
    ).json()["id"]
    meal_ids = {}
    logged = [
        m
        for m in j["meals"]
        if m["logged"] and datetime.fromisoformat(m["consumed_at"]) < end_calibration
    ]
    for m in logged:
        r = run.c.post(
            "/meals",
            params=q,
            headers=p,
            json={
                **timed(m["consumed_at"]),
                "items": [{"food_id": foods[m["food"]], "grams": 100}],
                "preparation": "standard",
                "confirmed": True,
            },
        )
        meal_ids[m["consumed_at"]] = r.json()["meal"]["id"]
    run.check(
        6,
        "habitual meals logged (omissions kept unlogged)",
        len(meal_ids) == len(logged),
        f"{len(meal_ids)}/{len(logged)}",
    )

    # 7 standardized challenges (configured, not auto-prescribed)
    r = run.c.post(
        "/precision/challenge-protocols",
        headers=c,
        json={
            "key": f"white-bread-{tag}",
            "name": "SYNTHETIC white bread 50 g available carbohydrate",
            "items": [{"food_id": foods["white_bread_meal"], "grams": 100}],
            "instructions": "After an overnight fast of at least 8 hours; no food or strenuous activity for 2 hours.",
            "eligibility": {"required_confirmations": ["clinician_reviewed_diabetes_medication"]},
            "target_repeats": 3,
        },
    )
    run.check(7, "challenge protocol configured by clinician", r.status_code == 201, r.text)
    protocol = r.json()["id"]
    recorded = 0
    for m in [m for m in logged if m["challenge"]]:
        s = run.c.post(
            f"/precision/patients/{pid}/challenges",
            headers=c,
            json={
                "protocol_id": protocol,
                "scheduled_for": m["consumed_at"],
                "clinical_authorization": "SYNTHETIC clinician eligibility review",
                "conditions": {"clinician_reviewed_diabetes_medication": True},
            },
        )
        rec = run.c.post(
            f"/precision/challenges/{s.json()['id']}/record",
            headers=p,
            json={
                "meal_id": meal_ids[m["consumed_at"]],
                "conditions": {
                    "fasting_confirmed": True,
                    "no_food_after_confirmed": True,
                    "no_strenuous_activity_confirmed": True,
                },
            },
        )
        recorded += rec.status_code == 200
    ch = run.c.get(f"/precision/patients/{pid}/challenges", headers=c).json()
    run.check(
        7,
        "challenge repeats recorded with repeatability summary",
        recorded >= 1 and protocol in ch["protocols"],
        ch["protocols"],
    )

    # 8 analysis
    resp = run.c.get(f"/precision/patients/{pid}/responses", headers=c).json()
    scored = [e for e in resp["items"] if e["status"] == "ok"]
    run.check(
        8,
        "measured responses scored with explicit exclusions",
        len(scored) >= 10 and resp["predictions"] is None,
        {"scored": len(scored), "excluded": resp["excluded"]},
    )
    zeevi = run.c.get(
        f"/precision/patients/{pid}/responses",
        params={"convention": "iauc-zeevi2015op-premeal30min-positive-linear-maxgap20"},
        headers=c,
    )
    run.check(
        8, "alternative Zeevi convention available as separate target", zeevi.status_code == 200
    )

    # 9 calibration
    cal = run.c.get(f"/precision/patients/{pid}/calibration", headers=c).json()
    run.check(9, "calibration progress computed", "requirements" in cal, cal.get("missing"))
    r = run.c.post(
        f"/precision/patients/{pid}/calibrations",
        headers=c,
        json={"research_reference": "SYNTHETIC research protocol E2E"},
    )
    run.check(
        9,
        "experimental calibration refused without research consent",
        r.status_code == 403,
        r.status_code,
    )
    run.c.post(
        "/consents",
        params=q,
        headers=p,
        json={"kind": "research", "granted": True, "version": "v1"},
    ).raise_for_status()
    r = run.c.post(
        f"/precision/patients/{pid}/calibrations",
        headers=c,
        json={"research_reference": "SYNTHETIC research protocol E2E"},
    )
    run.check(
        9,
        "calibration abstains without an installed trusted population prior",
        r.status_code == 201 and r.json()["status"] == "abstained",
        r.text[:200],
    )

    # 10 prospective comparison
    planned = (end_calibration + timedelta(hours=8)).isoformat()
    body = {
        "planned_at": planned,
        "alternatives": [
            {
                "label": "white bread",
                "items": [{"food_id": foods["white_bread_meal"], "grams": 100}],
                "preparation": "standard",
            },
            {
                "label": "lentil stew",
                "items": [{"food_id": foods["lentil_stew"], "grams": 100}],
                "preparation": "standard",
            },
            {"label": "peanut snack", "items": [{"food_id": peanut, "grams": 50}]},
        ],
    }
    meals_before = len(run.c.get("/meals", params={**q, "limit": 200}, headers=c).json()["items"])
    r = run.c.post(f"/precision/patients/{pid}/prospective-meals", headers=p, json=body)
    out = r.json()
    by = {a["label"]: a for a in out["alternatives"]}
    run.check(
        10,
        "prospective comparison returns evidence tiers, no ranking or score",
        out["consumed"] is False
        and out["comparison"]["ranking"] is None
        and "measured_evidence_available" in by["white bread"]["evidence_status"],
        [a["evidence_status"] for a in out["alternatives"]],
    )
    run.check(
        10, "allergen conflict surfaced", by["peanut snack"]["safety"]["status"] == "conflict"
    )
    run.check(
        10,
        "proposed meals not recorded as consumed",
        len(run.c.get("/meals", params={**q, "limit": 200}, headers=c).json()["items"])
        == meals_before,
    )
    r = run.c.post(
        f"/precision/patients/{pid}/prospective-meals",
        headers=p,
        json={**body, "mode": "experimental"},
    )
    run.check(
        10,
        "patient account cannot request experimental estimates",
        r.status_code == 403,
        r.status_code,
    )
    r = run.c.post(
        f"/precision/patients/{pid}/prospective-meals",
        headers=c,
        json={**body, "mode": "experimental"},
    )
    run.check(
        10,
        "experimental estimate abstains without fitted calibration",
        all("prediction_abstained" in a["evidence_status"] for a in r.json()["alternatives"]),
    )

    # 9b/10b individual-only learning (no population prior), data quality, protocol design
    r = run.c.get(f"/precision/patients/{pid}/response-quality", headers=c)
    quality = r.json() if r.status_code == 200 else {}
    run.check(
        9,
        "response quality: timestamp confidence and contamination per meal",
        r.status_code == 200
        and quality["meals"]
        and all("confidence" in m["timestamp"] for m in quality["meals"]),
        quality.get("summary"),
    )
    r = run.c.post(
        f"/precision/patients/{pid}/calibrations",
        headers=p,
        json={"method": "individual-only-v1", "research_reference": "SYNTHETIC research E2E"},
    )
    run.check(9, "patient cannot fit individual-only model", r.status_code == 403, r.status_code)
    r = run.c.post(
        f"/precision/patients/{pid}/calibrations",
        headers=c,
        json={"method": "individual-only-v1", "research_reference": "SYNTHETIC research E2E"},
    )
    ind = r.json() if r.status_code == 201 else {}
    run.check(
        9,
        "individual-only model fitted from own measured responses (no population prior)",
        ind.get("status") in {"experimental", "abstained"} and ind.get("research_only") is True,
        {k: ind.get(k) for k in ["status", "n_meals", "reason"]},
    )
    unc = run.c.get(f"/precision/patients/{pid}/model-uncertainty", headers=c).json()
    run.check(
        9,
        "individual-only uncertainty reports no population prior",
        unc.get("population_prior_used") is False,
        unc.get("status"),
    )
    huge = {
        "label": "huge bread",
        "items": [{"food_id": foods["white_bread_meal"], "grams": 3000}],
        "preparation": "standard",
    }
    r = run.c.post(
        f"/precision/patients/{pid}/prospective-meals",
        headers=c,
        json={**body, "mode": "experimental", "alternatives": body["alternatives"] + [huge]},
    )
    exp = {a["label"]: a["experimental"] for a in r.json()["alternatives"]}
    allowed = {"experimental_prediction_available", "prediction_abstained"}
    run.check(
        10,
        "individual-only estimates carry intervals or abstain; never forced",
        all(e["status"] in allowed for e in exp.values())
        and all(
            e["interval90"][0] <= e["estimate"] <= e["interval90"][1]
            for e in exp.values()
            if e["status"] == "experimental_prediction_available"
        ),
        {k: e["status"] for k, e in exp.items()},
    )
    run.check(
        10,
        "unmeasured meal size abstains",
        exp["huge bread"]["status"] == "prediction_abstained",
        exp["huge bread"],
    )
    meal_times = sorted(m["consumed_at"] for m in quality.get("meals", []))
    split = {"split_at": meal_times[len(meal_times) // 2]} if meal_times else {}
    url = f"/precision/patients/{pid}/prospective-evaluation"
    r = run.c.get(url, headers=p, params=split)
    run.check(9, "patient cannot run prospective evaluation", r.status_code == 403, r.status_code)
    r = run.c.get(url, headers=c, params=split)
    pe = r.json() if r.status_code == 200 else {}
    run.check(
        9,
        "pre-specified prospective evaluation (research-only, sequential)",
        pe.get("version") == "prospective-sap-v0.1"
        and pe.get("classification") == "research_only_not_for_clinical_use"
        and pe.get("status") in {"evaluated", "no_test_meals"},
        {k: pe.get(k) for k in ["status", "n_history", "n_test", "n_answered"]},
    )
    r = run.c.post("/precision/calibration-protocols/design", headers=c, json={"days": 14})
    run.check(
        9,
        "14-day calibration protocol designed with expected information",
        r.status_code == 200 and len(r.json()["schedule"]["days"]) == 14,
        r.status_code,
    )
    r = run.c.post(
        "/precision/calibration-protocols/design", headers=c, json={"preset": "recommended"}
    )
    rec = r.json() if r.status_code == 200 else {}
    run.check(
        9,
        "recommended protocol: 6 independently timestamped structured meals",
        rec.get("preset") == "recommended"
        and rec["schedule"]["structured_meals"] == 6
        and all("timestamp_capture" in s for d in rec["schedule"]["days"] for s in d["structured"]),
        r.status_code,
    )
    r = run.c.get(f"/precision/patients/{pid}/calibration-progress", headers=p)
    cp = r.json() if r.status_code == 200 else {}
    run.check(
        9,
        "calibration progress: completeness, repeated meals, quality, remaining requirements",
        cp.get("version") == "calibration-progress-v1"
        and cp.get("status")
        in {"insufficient", "observed_responses_only", "informative_for_experimental_estimates"}
        and "remaining_requirements" in cp
        and "not_established" in cp,
        {k: cp.get(k) for k in ["status", "current"]},
    )
    r = run.c.post(f"/precision/patients/{pid}/meal-starts", headers=p, json={})
    ms = r.json() if r.status_code == 201 else {}
    run.check(
        9,
        "real-time start-of-meal confirmation is server-timestamped and verified",
        ms.get("verification", {}).get("class") == "verified_server_receipt"
        and ms.get("server_received_at") is not None,
        r.status_code,
    )
    future = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    r = run.c.post(
        f"/precision/patients/{pid}/meal-starts",
        headers=p,
        json={"capture_mode": "offline_queue", "reported_start_at": future},
    )
    run.check(9, "future self-reported start time rejected", r.status_code == 422, r.status_code)
    r = run.c.get(f"/precision/patients/{pid}/meal-timing", headers=c)
    mt = r.json() if r.status_code == 200 else {}
    run.check(
        9,
        "meal timing provenance distinguishes verified from self-reported times",
        r.status_code == 200 and "self_reported_meal_log_only" in mt.get("class_counts", {}),
        mt.get("class_counts"),
    )
    study = f"e2e-{tag}"
    now = datetime.now(UTC)
    for phase, a, b in [("calibration", -20, -6), ("evaluation", -6, 1)]:
        r = run.c.post(
            f"/precision/patients/{pid}/study-periods",
            headers=c,
            json={
                "study_key": study,
                "phase": phase,
                "starts_at": (now + timedelta(days=a)).isoformat(),
                "ends_at": (now + timedelta(days=b)).isoformat(),
                "arm": "B",
                "protocol_preset": "recommended",
            },
        )
    run.check(9, "study periods recorded (research consent)", r.status_code == 201, r.text[:200])
    export_url = f"/precision/research/studies/{study}/export"
    r = run.c.get(export_url, headers=c)
    run.check(9, "clinician cannot run the research export", r.status_code == 403, r.status_code)
    r = run.c.get(export_url, headers=admin, params={"include_glucose": "false"})
    ex = r.json() if r.status_code == 200 else {}
    man = ex.get("manifest", {})
    run.check(
        9,
        "pseudonymised research export separates calibration and evaluation, no predictions",
        r.status_code == 200
        and man.get("n_participants") == 1
        and man.get("contains_predictions") is False
        and pid not in r.text
        and {"calibration_meals", "evaluation_meals"} <= set(ex["participants"][0]),
        {k: man.get(k) for k in ["n_calibration_meals", "n_evaluation_meals"]},
    )

    # 11 planning
    for name, slots in [
        ("white_bread_meal", ["breakfast"]),
        ("oat_porridge", ["breakfast"]),
        ("yogurt_fruit", ["breakfast"]),
        ("lentil_stew", ["lunch", "dinner"]),
        ("rice_bowl", ["lunch", "dinner"]),
        ("pasta", ["lunch", "dinner"]),
        ("salad_chicken", ["lunch", "dinner"]),
        ("potato_fish", ["lunch", "dinner"]),
    ]:
        rid = run.c.post(
            "/recipes",
            headers=c,
            json={
                "name": f"SYNTHETIC {name} {tag}",
                "servings": 1,
                "preparation": "standard",
                "items": [{"food_id": foods[name], "grams": 200}],
            },
        ).json()["recipe"]["id"]
        run.c.post(
            f"/precision/recipes/{rid}/profile",
            headers=c,
            json={"meal_types": slots, "prep_minutes": 20},
        )
    targets = run.c.get(f"/precision/patients/{pid}/nutrient-targets", headers=c).json()
    run.check(
        11,
        "conventional nutrient targets require clinician confirmation",
        targets["status"].startswith("conventional_estimate"),
        targets.get("status"),
    )
    considerations = targets["medication_considerations"]
    ack = [m["category"] for m in considerations]
    if ack:
        r = run.c.post(f"/precision/patients/{pid}/plans/weekly", headers=c, json=plan_body)
        run.check(
            11,
            "medication considerations require acknowledgement",
            r.status_code == 422,
            r.status_code,
        )
    r = run.c.post(f"/precision/patients/{pid}/plans/weekly", headers=p, json=plan_body)
    run.check(11, "patient cannot generate plans", r.status_code == 403, r.status_code)
    r = run.c.post(
        f"/precision/patients/{pid}/plans/weekly",
        headers=c,
        json={**plan_body, "mode": "B", "medication_acknowledgements": ack},
    )
    run.check(
        11,
        "7-day measured-response (mode B) plan generated under hard constraints",
        r.status_code == 201 and len(r.json()["content"]["days"]) == 7,
        r.text[:300],
    )
    plan = r.json()
    meals_b = [m for d in plan.get("content", {}).get("days", []) for m in d["meals"]]
    run.check(
        11,
        "mode B plan meals labelled with evidence class (reliable observed only)",
        bool(meals_b)
        and all(
            m.get("evidence_class") in {"observed_reliable", "no_individual_evidence"}
            for m in meals_b
        ),
        plan.get("content", {}).get("response_evidence_by_recipe"),
    )
    r = run.c.post(
        f"/precision/patients/{pid}/plans/weekly",
        headers=c,
        json={**plan_body, "mode": "C", "medication_acknowledgements": ack},
    )
    run.check(
        11, "mode C refused without research authorization", r.status_code == 403, r.status_code
    )
    r = run.c.post(
        f"/precision/patients/{pid}/plans/weekly",
        headers=c,
        json={**plan_body, "strategy": "ketogenic", "medication_acknowledgements": ack},
    )
    run.check(
        11,
        "ketogenic plan refused without explicit authorization",
        r.status_code == 422,
        r.status_code,
    )

    # 12 clinician approval (exact version)
    run.check(
        12,
        "draft plan hidden from patient",
        run.c.get(f"/precision/plans/{plan['id']}/explanation", headers=p).status_code == 404,
    )
    r = run.c.post(
        f"/nutrition/plans/{plan['id']}/approve",
        headers=c,
        json={"rationale": "SYNTHETIC clinician review of exact plan version"},
    )
    run.check(12, "clinician approved exact plan version", r.status_code == 200, r.text[:200])
    run.check(
        12,
        "second approval of same version refused",
        run.c.post(
            f"/nutrition/plans/{plan['id']}/approve",
            headers=c,
            json={"rationale": "SYNTHETIC duplicate approval"},
        ).status_code
        == 409,
    )

    # 13 patient view
    r = run.c.get(f"/precision/plans/{plan['id']}/explanation", headers=p)
    run.check(
        13,
        "patient sees approved plan with rationale",
        r.status_code == 200 and r.json()["rationale"],
    )

    # unauthorized variants
    run.check(
        13,
        "unassigned clinician cannot access patient",
        run.c.get(f"/precision/patients/{pid}/responses", headers=other).status_code == 404,
    )
    run.check(
        13,
        "patient cannot read research reports",
        run.c.get("/precision/research/ablation", headers=p).status_code == 403,
    )

    # 14 monitoring
    for day in range(14):
        at = (end_calibration + timedelta(days=day, hours=7)).isoformat()
        run.c.post(
            "/sleep",
            params=q,
            headers=p,
            json={
                **timed(at),
                "code": "sleep_hours",
                "value": j["sleep"][14 + day]["sleep_hours"],
                "unit": "h",
            },
        )
    prog = run.c.get(f"/precision/patients/{pid}/progress", headers=c).json()
    run.check(
        14,
        "monitoring series available, no causal attribution",
        prog["causal_interpretation"] is None and "sleep_hours" in prog["series"],
    )

    # 15 reassessment (week 12 CGM + labs)
    week12 = [(t, v) for t, v in j["cgm"] if datetime.fromisoformat(t) >= week12_start]
    r = run.c.post(
        "/glucose/import",
        params=q,
        headers=p,
        json={
            "content": "timestamp,glucose\n" + "\n".join(f"{t},{v}" for t, v in week12),
            "unit": "mmol/L",
        },
    )
    at12 = (week12_start + timedelta(days=6, hours=7)).isoformat()
    ok = r.status_code == 200
    for code, unit in LABS:
        ok &= (
            run.c.post(
                "/biomarkers",
                params=q,
                headers=c,
                json={
                    **timed(at12),
                    "code": code,
                    "value": j["labs_week12"][code],
                    "unit": unit,
                    "fasting": True,
                    "specimen_id": f"SYN-12-{code}",
                    "methodology": "synthetic laboratory",
                },
            ).status_code
            == 201
        )
    prog = run.c.get(f"/precision/patients/{pid}/progress", headers=c).json()
    run.check(
        15,
        "reassessment: week-12 CGM and labs compared descriptively",
        ok and "hba1c" in prog["first_to_latest"] and len(prog["weekly_glucose"]) >= 3,
        list(prog["first_to_latest"]),
    )
    mp = run.c.post(
        f"/precision/patients/{pid}/metabolic-psychiatry",
        headers=c,
        json={"pairs": [["sleep_hours", "glucose_daily_mean"]], "lag_days": 0},
    )
    run.check(
        15,
        "metabolic-psychiatry view exploratory, no autonomous decisions",
        mp.status_code == 200 and mp.json()["autonomous_decisions"] is None,
        mp.text[:200],
    )

    # 16 longitudinal report + export
    rep = run.c.get(f"/precision/patients/{pid}/report", headers=p)
    run.check(
        16,
        "patient longitudinal report excludes experimental outputs",
        rep.status_code == 200 and rep.json()["experimental_outputs_included"] is False,
    )
    export = run.c.get(f"/patients/{pid}/export", headers=c).json()
    withheld = all("state" not in r for r in export["records"].get("individual_calibrations", []))
    run.check(16, "clinical export withholds experimental calibration state", withheld)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(
            {
                "generated_at": datetime.now(UTC).isoformat(),
                "target": args.target_label,
                "synthetic_only": True,
                "profile": j["profile_id"],
                "checks": run.log,
                "failures": run.failures,
            },
            indent=1,
        )
    )
    print(f"{len(run.log) - run.failures}/{len(run.log)} checks passed")
    sys.exit(1 if run.failures else 0)


if __name__ == "__main__":
    main()
