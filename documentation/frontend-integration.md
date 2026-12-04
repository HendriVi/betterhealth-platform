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

Errors use `{"error":{"code":"...","message":"..."}}`; validation may include locations/types without sensitive values. Handle 401 renew/login; 403 role/consent; 404 missing/inaccessible; 409 version conflict; 422 invalid/insufficient constraints; 429 retry; 503 unavailable. Lists use items and offset/limit where implemented; not every domain has identical pagination. This paragraph describes the original API-only stage; the current web application is documented below. Native mobile clients remain future work.

Phase 3 adds the aggregated workspace, competing mechanisms, neurotechnology, adaptive meal models and controlled learning lifecycle. See [Phase 3 API contracts](phase3-api.md) and generated fictional accounts (`.local/`, excluded from Git). Experimental indicators must remain visible; clinical predictions remain inactive.
# Phase 4 browser application and contract

`frontend/` contains the working patient/clinician application. `npm ci && npm run build` creates assets served by FastAPI; development Vite proxies `/api` to the backend without a separate API contract. [Reproduction](phase4-reproduction.md) lists actual accounts and commands. The complete generated schemas remain in [OpenAPI](openapi.json).

Browser sequence: GET `/api/v1/auth/browser/config` establishes a CSRF nonce; POST `/auth/browser/login` with `X-BH-CSRF` and same-origin credentials establishes HttpOnly cookies. Refresh rotates the session; concurrent frontend calls share one renewal. No access/refresh token is persisted in browser local storage. Bearer API clients continue using the original auth endpoints. Invitation and local verification/reset use single-use tokens; actual email delivery is an explicit gate.

Product endpoints live under `/api/v1/product`: session, patient episodes/diary/meal-profile/progress/timeline/weekly-nutrition, versioned episode transition/revision/history, laboratory verification and clinical issue review. Commerce endpoints live under `/api/v1/commerce`: catalog, patient entitlements/packages/orders/checkouts, signed sandbox events, manual fulfillment/cancellation/refund and minimized business summaries. The frontend also calls existing onboarding, foods/meals, observations, microbiome, neurotechnology, hypotheses, plan approval, treatment, consent and export APIs. Every patient request is independently authorized on the server.

Do not treat experimental flags, synthetic data, missing observations, calculated metrics and clinician-reviewed interpretations as interchangeable. Patient UI and ordinary exports withhold unapproved derived research outputs. Package entitlement does not authorize diagnosis, model promotion or treatment. External-user clinical referral, complete German localization, specialist questionnaire/scheduling screens, live providers and production operating workflows remain incomplete; see [results](phase4-results.md).

## Metabolic backend rc2 integration

The unified API exposes `/api/v1/precision`; the generated OpenAPI is authoritative. Client Meals and clinician Nutrition & CGM consume these routes with the same secure cookies/CSRF handling and patient assignment controls as existing workflows. Weekly drafts are ordinary `nutrition/plans` records; approval uses the existing exact-version endpoint. There is no separate backend URL, login or billing system. The weekly `content.days` renderer also supports the original flat plan format.

Use `python scripts/build_frontend.py` for ordinary assets and `--synthetic-preview` only for isolated fictional accounts. Generated credentials live outside tracked source. Do not copy preview assets into a clinical build. Research results require current separate research consent; no population prior is automatically activated. Missing observations and abstentions must remain explicit in future UI changes.
