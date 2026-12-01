# Frontend integration

Use `/docs` or `documentation/openapi.json`. All operations use `/api/v1` and Bearer access tokens (15 minutes default). Keep access tokens in memory; platform secure storage protects refresh tokens; rotate via `/auth/refresh` and clear on logout. Browser clients should add a same-origin BFF with HttpOnly/Secure/SameSite cookies and CSRF protection instead of localStorage. CORS is closed by default.

1. Bootstrap an admin, invite clinicians, accept single-use invitations and optionally enroll TOTP.
2. Clinician POSTs `/patients`, then `/auth/invitations` with patient role and patient_id. The patient accepts with a ≥12-character password. SMTP uses STARTTLS; local development returns an invitation token instead of sending email.
3. Patient POSTs `/consents?patient_id=UUID`: `{"kind":"data_processing","granted":true,"version":"v1"}`. Research consent is separate and optional. Revocation blocks processing; export/deletion remain available.
4. POST `/onboarding`; clinician verifies that version. GET `/onboarding/baseline` for missing/review status.
5. Import CGM `/glucose/import`, labs `/biomarkers/import` or `/biomarkers/import/csv`, microbiome `/microbiome/import`. Uploads are encrypted/quarantined; PDF extraction is disabled pending a reviewed provider.
6. Log `/meals` with measured_at, timezone, source, quality, provenance, preparation, confirmed and food IDs/grams. AI recognition candidates remain unconfirmed. Corrections append supersedes_id. Plot measured responses using `/glucose/meal-response/{meal_id}` and paginated `/glucose`.
7. Send `/activity`, `/sleep`, `/wearables/ingest`. HealthKit/Health Connect require compatible native clients and explicit OS permissions. Forward original upstream measurement IDs and methodology. Official OAuth integrations need credentials, scopes and approved contracts.
8. EMA/instrument responses use `/assessments`; display the not-continuously-monitored notice. The clinician dashboard exposes review flags and acknowledgment. No emergency response is promised.
9. Timeline/reports/dashboards are descriptive. `/analysis/metabolic-psychiatry` requires clinical access; render exploratory labels and limitations alongside estimates.
10. Clinician POSTs `/nutrition/plans` with explicit foods/bounds/exclusions, then `/nutrition/plans/{id}/approve`. Foods need curator-reviewed allergen status. Patient plan listings expose approved versions only. Treatment records/outcomes/comparisons support follow-up.
11. `/jobs/report` returns job ID; poll `/jobs/{id}`. `/patients/{id}/export` includes linked records. Raw encrypted documents are authorized attachments via `/uploads/{id}/download`.

Example generic CGM body:
```json
{"provider":"generic","unit":"mmol/L","timezone":"Europe/Zurich","content":"timestamp,glucose\n2026-01-01T10:00:00+01:00,5.2\n2026-01-01T10:05:00+01:00,5.3"}
```

Errors use `{"error":{"code":"...","message":"..."}}`; validation may include locations/types without sensitive values. Handle 401 renew/login; 403 role/consent; 404 missing/inaccessible; 409 version conflict; 422 invalid/insufficient constraints; 429 retry; 503 unavailable. Lists use items and offset/limit where implemented; not every domain has identical pagination. No browser UI or mobile client is delivered.

Phase 3 adds the aggregated workspace, competing mechanisms, neurotechnology, adaptive meal models and controlled learning lifecycle. See [Phase 3 API contracts](phase3-api.md) and [fictional demo accounts](phase3-demo-accounts.json). Experimental indicators must remain visible; clinical predictions remain inactive.
