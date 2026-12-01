# Phase 3 frontend and research API

All paths below start with `/api/v1`. OpenAPI is available at `/api/v1/openapi.json`, `/docs`, and `documentation/openapi.json`. Existing onboarding, nutrition, glucose, laboratory, microbiome, lifestyle, assessments, treatment, plan approval, timeline, export and research APIs are retained.

| Path | Method | Purpose and authorization |
|---|---|---|
| `/frontend/patients/{id}/workspace` | GET | Assigned clinician or owning patient; onboarding, baseline, timeline, approved plans, treatments, reviewed neurophysiology and uncertainty indicators. Experimental hypotheses are clinician-only. |
| `/brain-health/patients/{id}/mechanisms` | POST | Assigned clinician/dietitian records a versioned hypothesis, domain, supporting observations, counterevidence, uncertainty and discriminating measurement. |
| `/brain-health/patients/{id}/formulations` | POST, GET | Multiple competing mechanisms, goals, outcome codes and review date. Covers metabolic psychiatry, TBI, cognition/longevity, stress, sleep, inflammation and vascular risk. |
| `/neurotechnology/patients/{id}/recordings` | POST, GET | Assigned clinician; EEG/qEEG, ERP, processed fNIRS, HRV biofeedback, neurofeedback, cognition, rTMS and TBS provenance/features. GET is paginated. |
| `/neurotechnology/compare` | GET | `first_id`, `second_id`; identical patient, device, protocol, algorithm and accepted quality required. Descriptive nested feature differences; no causal treatment attribution. |
| `/neurotechnology/recordings/{id}/review` | POST | Clinician releases accepted-quality descriptive measurements to the patient workspace. This does not validate a disease biomarker. |
| `/learning/snapshots` | POST | 5–50 assigned patients, each with current processing/research consent and at least five eligible measured meal responses. References are quarantined and versioned. |
| `/learning/candidates` | POST | Propose an immutable population model version for a snapshot. |
| `/learning/candidates/{id}/train` | POST | Explicit training action; population regression with individual random intercepts. No deployment side effect. |
| `/learning/candidates/{id}/validate` | POST | Disjoint validation-patient snapshot, MAE and coverage criteria, protocol reference. Stores observed metrics. |
| `/learning/candidates/{id}/approve` | POST | Clinician review after successful independent research validation. |
| `/learning/candidates/{id}/deploy` | POST | Approved, integrity-checked **research shadow** slot only; clinical activation is false. |
| `/learning/deployments/{id}/rollback` | POST | Restore eligible previous version; all relevant consent/approval gates remain required. |
| `/learning/candidates/{id}/monitor` | POST | Method/unit compatibility, KS and standardized Wasserstein drift flags. No automatic retraining or release. |
| `/adaptive/patients/{id}/meal-model` | POST | `candidate_id`; assigned research clinician, active research consent, patient excluded from population training. |
| `/adaptive/meal-models/{id}/observe` | POST | `meal_id`; learns from the measured clean response, checks chronological order and duplicate updates. Client-supplied response targets are not accepted. |
| `/adaptive/meal-models/{id}/predict` | POST | `meal_id`; confirmed meal and premeal inputs only; learned response windows must end before prediction. Experimental intervals, units, version and observation count returned. |

Existing `/research/patients/{id}/experiments`, `/research/experiments/{id}/analyze`, beliefs, value-of-information and reviewed recommendation endpoints remain the N-of-1/research workflow. Existing `/nutrition/plans` and `/nutrition/plans/{id}/approve` remain the clinical dietary workflow. No rTMS/TBS settings or psychiatric treatments are generated.

Research actions require clinician/dietitian role, organization membership, patient assignment and separate research consent. Clinical descriptive recording uses processing consent without forcing research participation. Withdrawal invalidates affected training or validation candidates and disables their active shadow deployments. Erasure uses the existing reviewed privacy workflow. Audit events record actions and identifiers, not signal arrays or clinical narratives.

Neurotechnology input requires an offset-aware `measured_at`, IANA `timezone`, explicit `unit`, device manufacturer/model/firmware/methodology, protocol id/version/conditions, quality and provenance. EEG additionally requires montage/reference. ERP uses prespecified baseline/window. fNIRS concentrations require chromophore, optode geometry and motion/short-separation provenance. Cognition requires assessment version, practice count and completion conditions. rTMS/TBS/neurofeedback must link an existing clinician-directed treatment. Raw EDF/SNIRF attachments use encrypted quarantined `/uploads`; no automated clearance or disease classifier is provided. Signal JSON is capped at 500,000 samples and raw uploads at the configured size limit. Full streaming request limits remain an operational requirement.

```json
{
  "domain": "tbi_neurorehabilitation",
  "family": "injury",
  "statement": "Prior injury is one possible contributor to attention symptoms",
  "supporting_observation_ids": [],
  "counterevidence_observation_ids": [],
  "uncertainty": "Etiology remains uncertain; sleep and medication effects also need assessment",
  "discriminating_measure": "Repeated standardized attention testing and clinical history",
  "status": "uncertain"
}
```

Review bodies use `{"review_reference":"documented clinician review reference"}`. Render `clinical_use`, `validation_status`, units, uncertainty, source and limitations beside every result. `reviewed_measurement` means human-reviewed descriptive data, not a validated diagnostic biomarker. Do not present research shadow output as an approved treatment plan. Display the existing **not continuously monitored** notice.

`documentation/phase3-demo-accounts.json` lists three fictional scenarios in the existing 20-patient, 14-day population. Accounts use `synthetic-…@example.com` and the explicitly local-only password in that file. UUIDs change when seeding a new database; regenerate the manifest. No real patient accounts or frontend application were created.
