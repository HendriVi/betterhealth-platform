# System architecture

A modular FastAPI monolith owns authorization and clinical workflows. SQLAlchemy 2 / PostgreSQL is the source of truth; Alembic owns schema changes. Redis transports Celery jobs and production rate-limit counters without raw clinical payloads. Application-encrypted S3 objects retain source documents. Optional ML dependencies run in a separate offline environment. No external deployment or frontend is included.

```mermaid
flowchart LR
    Client[Web or mobile] --> HTTPS[Caddy HTTPS]
    HTTPS --> API[FastAPI v1]
    API --> Auth[JWT sessions / assignments / consent]
    API --> DB[(PostgreSQL)]
    API --> S3[(Encrypted S3 objects)]
    API --> Redis[Redis]
    Redis --> Worker[Celery]
    Worker --> DB
    Offline[Rights-cleared offline training] --> Registry[Reviewed artifacts and registry]
    Registry --> Gates[Integrity / population / approval gates]
    Gates --> API
```

Three persistence routes were considered: microservices add distributed access/consistency burdens; unstructured documents weaken relational provenance; the requested relational modular monolith provides one auditable transaction boundary. SQLite is a convenience for development tests, never a production recommendation.

`api` orchestrates workflows, `authentication` owns access decisions, `repositories` owns immutable observation insertion, domain modules own processing, and `ml` provides offline estimation/analysis. Atomic numeric observations share a normalized envelope with glucose/laboratory detail tables. Species, genes and pathways are rows linked to method/batch/versioned samples. Foods link to nutrients; recipes/meals link to ingredient rows. Separate tables cover identity, assignments, consent, onboarding, history, medications, assessments, treatment, outcomes, predictions, analyses, plan versions, approvals, uploads, jobs and audit. Method-specific metadata, item responses and plan snapshots are versioned JSON documents.

Health records require same organization plus patient ownership or clinical assignment; administrators have explicitly privileged tenant access. Research consent does not grant record access to researcher accounts. Corrections append unique supersession links. Clinical approval applies to an exact plan version. New versions start as drafts; patient plan listings hide drafts. Operator-managed artifacts are never accepted as public uploads. Joblib loading requires a trusted local artifact plus integrity hash; production needs a signed release chain and read-only mounts.

No proprietary Weizmann/DayTwo algorithm, microbiome causal simulator, allostatic score or psychiatric diagnostic model is included.

## Phase 3 extension

`app.brain_health` reuses existing authentication, patient assignments, consent, hypotheses, treatments and audit services. `ml.adaptive` supplies empirical-Bayes meal updating, finite-rank posterior interval calibration and survey phenotype studies. Nine new tables store formulations, neuro recordings, adaptive states/updates, learning snapshots/members, candidate versions, shadow deployments and drift events. Population training and validation use separate patient sets; explicit review precedes research shadow deployment. Consent withdrawal invalidates training/validation eligibility and active releases. No automated clinical promotion exists.

Signals and processed features remain patient-owned; raw files use encrypted quarantine. The frontend aggregate hides experimental hypotheses from patients and exposes reviewed descriptive neuro measurements. Conditional posterior uncertainty is labelled separately from validated clinical evidence. The scientific audit and executed negative results are preserved under research/phase3.
# Phase 4 product extension

The existing modular backend now serves one shared React/TypeScript application from `frontend/dist` alongside `/api/v1`. `backend/app/product` owns care episodes/version events, corrected daily diary records, laboratory verification, sandbox catalog/entitlements/checkouts and diagnostic order history. Existing patient/organization assignments and consent checks authorize all patient-bound operations; authentication is shared with the existing API. Browser access/refresh tokens are HttpOnly cookies with same-origin CSRF protection. No research files are publicly mounted.

Measured-response summaries reuse the existing CGM/iAUC functions; the interface does not introduce predictive weights. Clinicians draft adequate conventional OR-Tools plans and approve exact versions before patient access. Optional premium summaries use real server-side entitlements independently of access to own records/safety. Local HMAC-signed sandbox events have replay/idempotency checks; no payment or laboratory network provider is implied. Staging/production product endpoints are independently activation-gated.

See [Phase 4 results](phase4-results.md), updated ERD/OpenAPI, [frontend contract](frontend-integration.md), [evidence coverage](phase4-evidence-coverage.json) and [release gates](phase4-release-gates.md). Production operations, tamper-evident audit storage and supplier integrations remain incomplete.
