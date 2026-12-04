# Independent security, privacy and regulatory review preparation

This is an engineering gap assessment, not a compliance certification, penetration-test report, medical-device classification or clinical approval. All executed tests in this phase were performed by the implementation agent using synthetic records. Independent testing has **not** occurred. Patient-facing clinical release remains blocked.

## Implemented and exercised controls

- Organization isolation, assigned-clinician checks and self-record access; negative role/tenant tests; premium and research status do not gate personal records/safety information.
- Argon2 password hashes; expiring verification/recovery/invitation tokens; short-lived access sessions, hashed rotating refresh tokens and revocation; HttpOnly browser cookies, CSRF and trusted hosts; MFA enrollment requires the existing password in staging/production and revokes all sessions. Staff MFA is enforced at product activation.
- Separate care/research consent, withdrawal checks for research summaries/learning, synthetic-only preview guards, and separate product/pilot/model activation references. New observations never automatically deploy a model.
- Validation excludes raw health values/passwords from API errors. Operational logs retain route templates, status/request ID and exception class. Worker logging drops message arguments and tracebacks. No external crash/analytics service is configured. Proxy request-error logging is excluded; access logging is disabled. PostgreSQL statements/parameter error detail are disabled in the runtime configuration. Independent review must verify all infrastructure logs in the exact deployed stack.
- TLS-verified database/Redis/S3 configuration; authenticated Fernet encryption for documents/MFA secrets and backup frames; independent randomly generated synthetic secrets. Production requires provisioned secrets and reviewed immutable image digests.
- API database role has DML only, cannot alter schema, mutate the migration version, or update/delete audit/checkpoint/webhook history. Backup role has SELECT only. Actual PostgreSQL permission-denial checks are recorded in the backup report. Database owners and Docker administrators remain highly privileged.
- Signed, chained audit checkpoints detect covered-row changes/deletions and key/chain mismatch. They are **not** independently anchored WORM storage; a DB owner with the signing key can forge history. Rotate/export/anchor under independent custody before release.
- File type/signature/size validation; encrypted object storage; quarantined download blocked until a configured scanner returns clean. ClamAV INSTREAM adapter has clean/infected/inconclusive protocol tests. No live scanner/signature-update operation or independent malicious-file corpus was available.
- Patient export and reviewed erasure traverse the new pilot/commerce/appointment tables. Clinical retention is not an automatic age-based purge. Expired auth-token cleanup supports a dry run and explicit reviewed execution. Restores require independent current deletion tombstones and revoke sessions/action tokens.

## Dependency findings and boundaries

Public OSV metadata was queried for all 211 registry packages in `uv.lock`, transmitting package names/versions only. Initial findings affected cryptography 47.0.0, pytest 8.4.2 and setuptools 81.0.0. The lock now uses cryptography 50.0.2, pytest 9.2.0 and setuptools 84.2.1; NeuroKit2 0.2.12 avoids the incompatible setuptools cap in 0.2.13. Full locked tests pass after these changes. The final query returned zero affected packages; npm audit returned zero findings for its 140-package dependency graph. Reports include scope/time and do not cover future advisories, OS/container packages, configuration, supply-chain compromise or application vulnerabilities.

The production override refuses implicit development image tags through the deployment script. Operators must supply scanned, supported patch-level image digests. Local flattened PostgreSQL/SeaweedFS and older baseline service tags support synthetic testing only; they are not reviewed clinical release artifacts. Container OS/image CVE scanning and image signing were not completed here. No new vulnerability-free claim is made for those images.

## Release-blocking gaps

| Area | Required independent decision or operational proof |
|---|---|
| Swiss data protection / GDPR | Determine controller/processor roles, lawful bases for health/research processing, FADP/GDPR applicability, DPIA, privacy notices, subject rights, cross-border transfers, processor agreements and actual hosting/backups/support locations. This Cloud preview contains synthetic data and is not a Swiss clinical host. |
| Medical-device regulation | Determine intended purpose, Swiss/EU classification, manufacturer obligations, quality management, risk/usability/software lifecycle and clinical evaluation requirements. Research labels alone do not exempt a product. |
| Clinical governance | Medical director, care responsibilities, eligibility/contraindications, clinical protocols, consent capacity, safety rota, follow-up deadlines, adverse-event reporting, professional permissions and insurance. |
| Security | Independent BOLA/RBAC/CSRF/session/MFA/abuse testing; full browser/manual accessibility review; load/concurrency testing; container/OS scan; secret/key lifecycle and incident exercise; high-availability/capacity plan. |
| Storage and recovery | Encrypt host/database volumes at rest with approved key management; independent/off-host encrypted copies, key escrow, disaster-recovery drill, tested RPO/RTO, deletion-exclusion custody and backup legal retention. Fernet document encryption does not encrypt PostgreSQL volumes. |
| Audit and monitoring | Independently anchored immutable checkpoints, protected log retention, externally observed health/queue/backup/disk monitoring, staffed alerts and incident contacts. Local counters reset on restart and are not a monitoring service. |
| Identity / accounts | Real SMTP delivery/reputation, verified clinician licensing/identity, patient identity, recovery/compromise processes and independently verified lost-MFA-device recovery. Email delivery was tested with a fake SMTP transport, not a live provider. |
| Commerce | Merchant/provider contract and test credentials; actual webhook relay, payment/refund reconciliation, invoices/VAT, cancellation/consumer terms, supplier contracts and pricing. Live payment keys are rejected. Current statements are sandbox records, not tax invoices. |
| Diagnostic/hardware providers | Authorized OAuth/API specifications, supplier test environments, real lab/CGM/device integrations, measurement protocols and quality/clinical interpretation. Manual sandbox records are not transmitted orders. |
| Science and licensing | Instrument/translation permissions, rights-cleared matched validation cohorts, disease-specific applicability, independent prospective validation and model calibration/transport. Controlled/noncommercial research remains outside commercial care. |
| Design and language | Inspect forthcoming approved mockups; complete clinical-language/translation review and full accessibility audit. Current work preserves Phase 4 tokens; pixel matching is unverified. |

## Incident response procedure — exercise before pilot activation

1. Name incident lead, medical safety lead, privacy/legal lead and technical backup. Record actual contact details outside this public repository. Triage service outage, exposure/unauthorized access, data corruption, credential compromise and clinical safety separately.
2. Limit impact without destroying evidence: stop affected API/worker access, disable affected accounts/sessions, suspend model deployment/purchases and isolate compromised credentials. Protect continued access to essential care/safety arrangements through the clinical service.
3. Preserve minimized logs, signed checkpoints, image/configuration identifiers and encrypted snapshots under controlled custody. Do not copy patient payloads into issue trackers or third-party crash reports. Document time, affected scope, containment and uncertainty.
4. Independently assess access/exfiltration, integrity and clinical risk. Privacy/legal leads determine notification duties, recipients and statutory timing; this document does not supply legal deadlines or automatically notify authorities.
5. Rotate/revoke credentials according to exposure, with an explicit encryption-key migration plan; do not simply replace keys needed to decrypt retained records/backups. Restore only into an isolated reviewed environment, authenticate archives, apply current deletion exclusions, revoke restored sessions, reconcile objects and verify integrity before cutover.
6. Clinical/privacy/security leads approve restoration of service and communications. Complete root-cause analysis, preventive changes, follow-up and a documented tabletop/restore exercise. No real incident exercise was performed in this phase.
