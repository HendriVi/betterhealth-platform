"""Real HTTPS/API/queue/storage smoke check; requires an isolated seeded synthetic stack."""

import argparse
import json
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx

from scripts.dev_credentials import dev_password


def checked(response, expected=200):
    if response.status_code != expected:
        raise RuntimeError(
            f"Synthetic runtime check returned HTTP {response.status_code}, expected {expected}"
        )
    return response.json()


def verify(url, ca):
    if urlparse(url).hostname not in {"localhost", "127.0.0.1"} or not url.startswith("https://"):
        raise ValueError(
            "Smoke checks are restricted to an isolated loopback HTTPS synthetic stack"
        )
    with httpx.Client(base_url=url, verify=str(ca), timeout=30, trust_env=False) as client:
        ready = checked(client.get("/health/ready"))
        assert ready["profile"] == "synthetic_review"
        assert set(ready["dependencies_checked"]) == {"database", "redis", "object_storage"}

        def login(email):
            token = checked(
                client.post(
                    "/api/v1/auth/login",
                    json={"email": email, "password": dev_password()},
                )
            )["access_token"]
            return {"Authorization": "Bearer " + token}

        clinician = login("synthetic-clinician@example.com")
        patient = login("synthetic-patient-01@example.com")
        people = checked(client.get("/api/v1/patients", headers=clinician))["items"]
        assert len(people) >= 2 and all(p["synthetic"] for p in people)
        pid = checked(client.get("/api/v1/patients", headers=patient))["items"][0]["id"]
        other = next(p["id"] for p in people if p["id"] != pid)
        assert client.get("/api/v1/patients/" + other, headers=patient).status_code == 404
        job = checked(
            client.post("/api/v1/jobs/report", params={"patient_id": pid}, headers=patient), 202
        )
        for _ in range(40):
            result = checked(client.get("/api/v1/jobs/" + job["id"], headers=patient))
            if result["status"] == "completed":
                break
            time.sleep(0.5)
        assert result["status"] == "completed" and result["result"]["mode"] == "descriptive"
        payload = b"%PDF-1.4\n% SYNTHETIC signature fixture, not a patient report\n%%EOF"
        upload = checked(
            client.post(
                "/api/v1/uploads",
                params={"patient_id": pid},
                headers=patient,
                files={"file": ("synthetic.pdf", payload, "application/pdf")},
            ),
            201,
        )
        assert upload["status"] == "quarantined"
        assert (
            client.get("/api/v1/uploads/" + upload["id"] + "/download", headers=patient).status_code
            == 409
        )
        # Scanner is deliberately absent in the reference synthetic configuration.
        assert (
            client.post(
                "/api/v1/operations/uploads/" + upload["id"] + "/scan", headers=clinician
            ).status_code
            == 503
        )
        exported = checked(client.get("/api/v1/patients/" + pid + "/export", headers=patient))
        assert exported["synthetic"]
        checked(client.post("/api/v1/operations/audit/checkpoint", headers=clinician), 201)
        audit = checked(client.get("/api/v1/operations/audit/verify", headers=clinician))
        assert audit["valid"] is True
        return {
            "synthetic_only": True,
            "ready": ready,
            "patient_isolation": "passed",
            "real_queue_persisted_report": "passed",
            "real_object_upload": "passed",
            "unscanned_download_blocked": "passed",
            "missing_scanner_fail_closed": "passed",
            "data_export": "passed",
            "signed_audit_checkpoint": "passed",
            "external_audit_anchoring": False,
            "real_payment_test": False,
            "clinical_validation": False,
        }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--url", required=True)
    p.add_argument("--ca", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    result = verify(a.url, a.ca)
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))
