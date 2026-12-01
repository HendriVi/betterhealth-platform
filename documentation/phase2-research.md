# Phase 2 — computational research engine

This phase extends the existing backend; clinical prediction and plan approval remain separate. Research outputs are experimental and cannot authorize diagnosis, medication, stimulation parameters or ketogenic therapy. All human records used here are public deidentified research data; no clinical patient records were used to train these models or transmitted to AI services.

## Reproduction

```sh
uv sync --frozen --extra ml --extra research
export PYTHONPATH=backend:.
export XDG_CACHE_HOME=/tmp/betterhealth-cache
export MPLCONFIGDIR=/tmp/betterhealth-mpl
export PYTENSOR_FLAGS=base_compiledir=/tmp/betterhealth-pytensor
uv run alembic upgrade head
uv run python scripts/research_registry.py
uv run python scripts/research_evidence.py
uv run python scripts/research_download_nhanes.py
uv run python scripts/research_download_cgm.py
uv run python scripts/research_baselines.py
uv run python scripts/research_phenotypes.py
uv run python scripts/research_cgm.py
uv run python scripts/research_external_validation.py
uv run python scripts/research_bayesian.py
uv run python scripts/research_meal_bayesian.py
uv run python scripts/research_import_registry.py
uv run python scripts/research_release_report.py
```

Run commands from the repository root. Download scripts use fixed public providers and bounded downloads, verify XPORT signatures/official checksums/release licenses and never bypass access controls. Changes to Figshare version/license require review. Raw/processed records and operator-managed model artifacts are excluded from Git and default Docker images. Mount approved research data/artifacts separately for background runs. `RESEARCH_ROOT` configures API artifact lookup. Research patient data requires separate processing and research consent.

Notebooks under `research/notebooks` are valid reproducible notebook documents, with no fabricated outputs. They have not been executed in a notebook kernel in this session; the underlying download, harmonization and modelling scripts were executed directly. Optional notebook execution needs a compatible Python kernel. PyMC/ArviZ required NumPy/Numba compatibility constraints; the lock now uses stable NumPy 2.2.6 / Numba 0.61.2 instead of an incompatible prerelease combination.

## Acquired and processed

- NHANES 2013–14 and 2015–16: 29 XPORT components, including demographics, depression screener, fasting glucose/insulin, HbA1c, lipids, body measures, blood pressure, smoking, activity, sleep, diet recall and 2015 fasting questionnaire. Models use distinct people/cycles; SEQN joins occur only within a cycle. Public-use rights require the NCHS agreement and prohibit reidentification. The survey is repeated cross-sectional, not individual longitudinal monitoring.
- Duke BIG IDEAs 1.1.3: all 16 CGM files and 16 food logs plus demographics/license/checksums. One malformed food-log header was excluded rather than guessed. Cleaning produced 268 eligible meal responses from 14 individuals. No microbiome or psychiatric outcomes exist for these meal records.
- BUT CGM 1.0.0: 63 CGM recording files and corresponding meal logs, questionnaire/subject metadata, license and checksums. Recording identifiers are distinguished from individual identifiers. Published cohort size is 60; 63 CGM files cover 58 distinct individuals in the retrieved subset. No psychiatric clinical efficacy label is imputed.
- Shanghai Figshare v5: archive retrieved and checksum verified; XLS/XLSX data parsed with explicit mg/dL-to-mmol/L conversion. There are 125 recording files for 112 individuals. Two files lack explicit CGM units and are quarantined. Clinical summaries/medication/ketone columns remain source data; only descriptive CGM processing was performed, not psychiatric or intervention training.

Exact retrieval URLs, SHA-256 values, rights and versions are in `research/registry`. BUT and Duke downloaded files were checked against official PhysioNet SHA256SUMS (no unlisted files). Raw timestamps in these cohorts are local/deidentified or shifted; an arbitrary UTC analysis axis preserves within-record intervals and wall clock features, not a claim that original timezones were UTC.

CGMacros was not downloaded/trained because its noncommercial terms are not cleared for this commercial-intent platform. HPP, UK Biobank, CATIE, CAMP, FGFP and Stanford PMH are represented with access/contract restrictions. No account/application, credential, fee payment or restricted record retrieval occurred. Workbench metabolomics is a discovered candidate with unverified study-specific rights, not an incorporated dataset. Public article results are distinct from individual-level trial permissions.

## Implemented engine

`ml/research` adds explicit variable/unit mappings, survey missing-code handling, patient/cohort boundaries, conventional vs metabolic predictive comparisons, grouped meal-model validation, temporal holdout, external CGM evaluation, nested/shared Phase 1 evaluation primitives, missingness sensitivity, phenotype clustering, PyMC hierarchical regression and posterior prediction, ArviZ diagnostics, evidence-prior eligibility/overlap guards, connected posterior uncertainty simulation, causal DAG identification, Bayesian/linear causal reference estimators, individual conjugate updating, empirical synthetic generation, N-of-1 period analysis and value-of-information.

Three synthesis routes were considered: SDV adds a separate dependency/license surface; learned Bayesian networks need stronger structure/data support; a physiologic simulator needs validated mechanistic parameters. The implemented empirical Gaussian rank copula uses available public marginals and shrinkage correlations, with explicit physiologic bounds, deterministic HOMA calculation and an assumption-labelled scenario layer. It does not claim that unsupported bipolar/medication scenarios were learned from NHANES.

The selected causal implementation uses NetworkX backdoor checks and appropriate conditional Bayesian regression rather than adding DoWhy/EconML solely for naming compliance. It requires time order, consistency, positivity, selection justification and no unmeasured confounding. Cyclic feedback must be time-indexed; post-treatment adjustment is rejected. Missing identification yields a hypothesis-only result, not a treatment estimate. No eligible individual randomized psychiatric intervention dataset was acquired, so no real Model C treatment-effect model was fitted.

## API and persistence

New tables: datasets, evidence studies/estimates, tenant cohorts, tenant/patient-linked research runs, versioned hypotheses, N-of-1 protocols, individual beliefs/idempotent updates and research recommendations. Alembic adds two revisions with SQLite batch and PostgreSQL migration support. Existing clinical tables are reused for observations, consent, ownership, users and audit.

Endpoints under `/api/v1/research` provide datasets/evidence, cohort definitions, background baseline runs/status, phenotype reports, integrity-checked experimental NHANES prediction, connected-model abstention, patient hypotheses, experiment planning/analysis, belief updates, value-of-information and reviewed research recommendations. See generated OpenAPI for exact request schemas. Research-role access never grants access to individual clinical records. Patient-linked runs enforce assignment, tenant isolation and separate research consent; they participate in export/erasure through explicit foreign keys. A reviewed research recommendation is not a clinical prescription or clinical model release.

The connected API deliberately abstains: Duke's acute iAUC is not the same variable/time scale as NHANES HOMA-IR, HbA1c or psychiatric symptom burden. Propagation utilities can simulate compatible posterior components, but no validated real-data end-to-end nutrition→psychiatric bridge or feedback-loop causal model exists. Combining two associations cannot create one.

## Interpretation and limitations

NHANES regression uses fasting subsample weights for predictive evaluation and a PSU-within-stratum bootstrap for added-value uncertainty. It does not provide complete design-based population inference. Bayesian regression is an unweighted exploratory 600-person subset with survey-stratum partial pooling and weak regularization. Sleep definitions differ across cycles, and assay/calibration differences, medication, selection and other confounding limit interpretation. PHQ-9 symptom burden is not a verified disorder label. Disorder-specific fitting explicitly refuses missing verified bipolar/schizophrenia/MDD labels.

Intervals are checked on held-out observations; convergence diagnostics do not establish calibration, benefit or clinical validity. Phenotypes are exploratory clusters, not biological disease categories. Synthetic fidelity/privacy diagnostics are not DP guarantees. No independent prospective clinical or treatment-selection validation has been completed.

Background `public_nhanes_baseline` runs require a cohort definition exactly `{"benchmark":"nhanes-2013-2015-v1"}`. Other cohort definitions are stored as proposed research metadata and cannot silently run on a different population. General controlled-dataset extraction remains a provider gate. For worker deployment, mount approved processed data read-only and the research artifact directory writable to the worker/read-only to the API. Uploaded paths/URLs cannot select a dataset or model.

Exploratory phenotype analysis includes a Gaussian mixture with 2–4 components selected by training-cohort BIC, membership entropy and component weights. This is a statistical latent-phenotype model, not a disease taxonomy. BP uses the first recorded systolic exam measurement; further assay/survey harmonization is required for substantive population inference.
