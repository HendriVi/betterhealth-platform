# Security and regulatory readiness

Technical safeguards do not establish Swiss FADP/GDPR compliance or medical-device authorization. This system is a synthetic research sandbox pending qualified clinical, legal and operational review.

## Implemented safeguards

- Argon2 passwords; single-use expiring invitation/email ownership tokens; short JWTs with issuer/audience/type checks; hashed rotating refresh tokens, session revocation and active-account checks.
- Optional TOTP with encrypted secrets. No recovery-code, WebAuthn or enterprise identity provider rollout is claimed.
- Server-side tenant/patient assignment checks; active processing consent; patient plan approval visibility. Cross-tenant and unassigned access tests.
- Strict request validation, bounded imports/uploads, file signature/type checks, SQL parameter binding, hidden SQL parameters, JSON errors without raw input and disabled HTTP access logs in container command.
- Rate limits with Redis in staging/production (fail closed); in-memory development limiter; trusted hosts; secure response headers; no CORS origins by default.
- Encrypted object payloads (Fernet authenticated encryption) under an independent key in production, optional storage KMS, TLS deployment template, raw files quarantined, no default external AI egress.
- Append-only API corrections, versioned plan approvals, auditable clinical writes/exports, consent-aware background jobs, privacy-reviewed erasure with minimal audit tombstones.
- Secret configuration gates, nonroot application containers, capability drop, read-only runtime, backups/restore scripts and CI.

## Required before any patient pilot

- [ ] Define intended use, target population, deployment role and responsible medical reviewer; obtain relevant Swissmedic/EU medical-device classification advice, including software qualification and applicable clinical evidence.
- [ ] Approve clinician/dietitian identity verification, clinical policies, contraindication constraints, instrument versions/rights, escalation thresholds, staffing, notification routes, response hours and incident follow-up. The app is not continuously monitored.
- [ ] Complete DPIA and data-flow inventory; controller/processor agreements, approved regions/subprocessors, Swiss hosting and cross-border transfer assessment, patient information/rights and retention/legal basis review.
- [ ] Implement and test signed clinical model promotion/rollback, external validation and prospective performance monitoring. Clinical activation environment flags alone are insufficient evidence.
- [ ] Commission threat modeling, dependency/image vulnerability scanning and penetration testing; verify BOLA, concurrency, refresh reuse, upload malware scanning, request-body streaming limits, privileged access and denial-of-service resilience.
- [ ] Provision separate secrets through an approved secret manager; test key rotation, encrypted DB/volume/object backups, S3 version erasure, restore-exclusion tombstones and scheduled recovery drills. Protect encryption keys separately from backups.
- [ ] Create separate migration/runtime PostgreSQL roles. Runtime gets required SELECT/INSERT and narrowly needed UPDATE/DELETE; prohibit schema/role changes and alteration of audit history. The local Compose DB user is for development only.
- [ ] Deploy approved TLS certificates and verified upstream transport, network isolation, authenticated Redis, least-privilege S3 credentials, protected MLflow, incident monitoring and access reviews. Disable default development credentials and synthetic accounts.
- [ ] Evaluate MFA enforcement, account recovery, organization lifecycle, consent/legal representative workflows, immutable/WORM audit evidence and privacy-safe operational alerting.
- [ ] Fund clinical/legal/security operations separately. No service purchase or external deployment was performed. The skill's CHF 50/month software operating ceiling is not a guarantee of clinically suitable hosting or organizational compliance costs.

## Erasure and retention

A patient or authorized practice user creates a deletion-review job. A tenant administrator must supply a retention/legal-basis reference and attest that backup restore-exclusion is recorded. The executor first removes uploaded objects including versions, then dependent health records; it deactivates/pseudonymizes the patient account and leaves minimal audit identifiers/tombstone. Failed storage removal blocks completion for retry. This is intentionally not an automatic expiration scheduler: clinical retention laws differ. Offline backups and external exports require governed expiry and exclusion on restore; the software cannot revoke copies outside operator control.

## Known technical limits

No penetration test, external security certification, full streaming-body WAF, immutable external audit sink, FHIR/EHR integration, production malware scanner, WebAuthn/recovery flow or production key-rotation drill has been completed. Read audit coverage is partial (clinical mutations, key reads, timeline/export are tracked); comprehensive per-record read auditing and tamper-evident audit storage remain pilot gates. Runtime/database object ownership and formal operational approvals must be reviewed before handling real data.
