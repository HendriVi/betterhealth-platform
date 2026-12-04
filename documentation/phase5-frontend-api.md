> rc2 integration: use generated local synthetic credentials, never the retired fixed password. See [current readiness](backend-integration-rc2-readiness.md).

# Phase 5 frontend/API extension guide

The existing React/TypeScript application and `/api/v1` backend remain one origin. There is no local role switch or local health-record/token cache. Browser mutations obtain the CSRF nonce from `/auth/browser/config`; access/refresh cookies are HttpOnly, Secure for HTTPS synthetic previews/staging/production, and session renewal remains rotating. Native clients use the existing bearer-token endpoints and patient/organization authorization. All errors use the existing error envelope; forms expose pending/error/empty states.

The generated `openapi.json` and database ERD include the nine new operation/pilot tables. Existing endpoint behavior and research abstention remain. The new workflow entry point is **Care operations** for clinicians; client plan/settings/progress expose the corresponding patient-scoped functions.

| API group | Functional use and boundary |
|---|---|
| `/operations/patients/{id}/appointments` | GET/POST requests; PATCH `/operations/appointments/{id}` confirms, cancels or completes with optimistic version. Actual timezone-aware confirmation is distinct from a preferred date. Manual scheduling; no external calendar. |
| `/operations/patients/{id}/invoices` | Personal sandbox statements remain visible independently of premium. No legally issued tax invoice or actual paid amount is implied. |
| `/payments/checkouts/{id}/session` | Creates an authorized Stripe **test** hosted checkout through the REST adapter when configured. Without credentials returns unavailable; local sandbox has its own clearly labelled confirmation. |
| `/payments/stripe/webhook` | HMAC raw-body, timestamp and API-version validation; false livemode required; local attempt, CHF amount/currency and idempotency checks. Supports the implemented checkout/invoice/cancellation/full-current-charge refund events. Partial/prorated/historic reconciliation remains manual review. |
| `/operations/patients/{id}/uploads`, `/uploads` | Metadata list/upload; ciphertext stored through S3 adapter. POST `/operations/uploads/{id}/scan` requires clinical access; GET `/uploads/{id}/download` rejects quarantined/infected records. No implicit PDF extraction. |
| `/operations/care-directory`, `/operations/patients/{id}/referrals` | Opted-in care sites and explicit patient transfer consent; accepting clinician must belong to the target site. Old-practice access/research membership is removed. |
| `/operations/audit/checkpoints`, `/operations/audit/verify` | Create/verify signed organization-scoped checkpoints. Response states independent anchoring is false. |
| `/operations/retention` | Admin-only expired-auth-token dry run/execute. Does not blanket-delete health records. |
| `/pilot/protocols`, review, enroll | Configurable 12-week feasibility protocol, target 30–50, optional 7–14-day CGM, anchors/stop rules, review and nonsynthetic activation gates. |
| `/pilot/patients/{id}/enrollments` | Week 0–12 schedule, due dates, missing/recorded observations, latest revision and enrollment status. |
| `/pilot/enrollments/{id}/visits`, withdraw | Immutable weekly observations and superseding corrections; actual time must match the declared window. Staff-only time/cost fields; patient correction cannot overwrite them. |
| `/pilot/protocols/{id}/summary?research=true` | Separate optional-research-consent filter. Feasibility/cost/completeness summaries and unestimated ablation requirements; no treatment effect. |
| `/metrics`, `/health/live`, `/health/ready` | Operations bearer token for PHI-minimized metrics; readiness checks exact Alembic head and, in staging/production, Redis and object storage. Development review readiness checks the database only and reports that scope. |

Care operations also connects the existing biomarker CSV importer, item-value psychometric/cognitive scoring, processed neurophysiology and linked clinician-directed treatments. The unified timeline now includes appointment and pilot observations. Existing client nutrition/lifestyle/medication, consent/export, clinical-plan approval, hypotheses and follow-up remain connected.

All statistical associations, experimental predictions, reviewed measurements and clinician-approved plans retain their distinct API status fields. Review of an experimental neurophysiological measurement is not validation of a disease biomarker. No subscription, purchase, consent or hypothetical model authorizes autonomous treatment selection.

Demonstration accounts: `synthetic-clinician@example.com`, `synthetic-patient-01@example.com`, `synthetic-patient-02@example.com`, password `GENERATED_LOCAL_DEMO_PASSWORD`. They are explicitly fictional and limited to the isolated preview. `phase5_seed.py` creates 30 fictional 14-day histories and a target-40 protocol, with CGM only for the first two cases; absent CGM is not replaced with zero. Buttons for these accounts are suppressed outside sandbox configuration.

Five headless real-API browser journeys cover client logging/persistence, clinician plan approval and patient visibility, external signup/verification/subscription/cancellation with records retained, appointment/weekly pilot exchange, and processed qEEG/psychiatric-response clinical review. Selected desktop/mobile Axe checks passed after scroll regions were made keyboard focusable. These checks do not establish complete manual WCAG coverage, all suppliers/devices, all browser families or visual equivalence to missing approved mockups.
