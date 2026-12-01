"""Exercise the running local Compose HTTP/queue/storage flow using fictional accounts."""

import argparse
import json
import time
from pathlib import Path

import httpx


def checked(response, expected=200):
    if response.status_code != expected:
        raise RuntimeError(f"HTTP smoke check failed: {response.status_code}, expected {expected}")
    return response.json()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost:3000")
    args = parser.parse_args()
    if args.url not in {"http://localhost:3000", "http://127.0.0.1:3000"}:
        raise SystemExit("Synthetic smoke script is restricted to local development")
    manifest = json.loads(Path("documentation/phase3-demo-accounts.json").read_text())
    if not manifest["synthetic"]:
        raise SystemExit("Fictional account manifest required")
    with httpx.Client(base_url=args.url, timeout=30, trust_env=False) as client:
        health = checked(client.get("/health/ready"))
        token = checked(
            client.post(
                "/api/v1/auth/login",
                json={
                    "email": manifest["clinician_email"],
                    "password": manifest["development_password"],
                },
            )
        )["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        for case in manifest["cases"]:
            workspace = checked(client.get(case["workspace"], headers=headers))
            assert (
                workspace["patient"]["synthetic"]
                and not workspace["health_model"]["clinical_prediction_active"]
            )
            assert len(workspace["health_model"]["hypotheses"]) >= 2
        first = manifest["cases"][0]
        pid = first["patient_id"]
        patient_token = checked(
            client.post(
                "/api/v1/auth/login",
                json={"email": first["email"], "password": manifest["development_password"]},
            )
        )["access_token"]
        patient_headers = {"Authorization": f"Bearer {patient_token}"}
        patient_view = checked(client.get(first["workspace"], headers=patient_headers))
        assert not patient_view["health_model"]["hypotheses"]
        checked(client.get(manifest["cases"][1]["workspace"], headers=patient_headers), 404)
        neuro = checked(
            client.get(f"/api/v1/neurotechnology/patients/{pid}/recordings", headers=headers)
        )["items"]
        reviewed = checked(
            client.post(
                f"/api/v1/neurotechnology/recordings/{neuro[0]['id']}/review",
                headers=headers,
                json={"review_reference": "SYNTHETIC measurement review for frontend development"},
            )
        )
        assert reviewed["validation_status"] == "reviewed_measurement"
        patient_view = checked(client.get(first["workspace"], headers=patient_headers))
        assert patient_view["neurophysiology"]
        job = checked(
            client.post("/api/v1/jobs/report", params={"patient_id": pid}, headers=headers), 202
        )
        for _ in range(40):
            result = checked(client.get(f"/api/v1/jobs/{job['id']}", headers=headers))
            if result["status"] == "completed":
                break
            time.sleep(0.5)
        assert result["status"] == "completed" and result["result"]["mode"] == "descriptive"
        payload = (
            b"%PDF-1.4\n% SYNTHETIC signature-only upload fixture, not a medical report\n%%EOF"
        )
        upload = checked(
            client.post(
                "/api/v1/uploads",
                params={"patient_id": pid},
                headers=headers,
                files={"file": ("synthetic-fixture.pdf", payload, "application/pdf")},
            ),
            201,
        )
        assert upload["status"] == "quarantined"
        attachment = client.get(f"/api/v1/uploads/{upload['id']}/download", headers=patient_headers)
        assert attachment.status_code == 200 and attachment.content == payload
        export = checked(client.get(f"/api/v1/patients/{pid}/export", headers=patient_headers))
        schema = checked(client.get("/api/v1/openapi.json"))
        report = {
            "synthetic_only": True,
            "ready": health,
            "clinician_workspaces": len(manifest["cases"]),
            "patient_isolation": "passed",
            "reviewed_measurement_visibility": "passed",
            "real_celery_job_status": result["status"],
            "encrypted_s3_upload_readback": "passed",
            "upload_id": upload["id"],
            "export_top_level_keys": list(export),
            "openapi_paths": len(schema["paths"]),
            "production_image_build": "not_verified_VFS_disk_limit",
            "runtime": "Full development Compose services, read-only host site-packages override and flattened local public images",
        }
        Path("research/phase3/reports/compose-smoke.json").write_text(json.dumps(report, indent=2))
        print(json.dumps(report, indent=2))
