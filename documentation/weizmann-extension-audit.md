# Weizmann-inspired extension — repository audit (2026-12-03)

Scope: the supplied archive `betterhealth-platform-phase4-source.zip`
(SHA-256 `53d84e51a75ca683a6c38b2b85384a2567c63543bbae8160093fa2487551b9ac`, 334 files, no Git
history). It was imported unchanged into `platform/` as baseline commit `80cf859` of the
`betterhealth-website` repository. The Phase 4 commit `04e31db` named in the brief is not
recoverable from the archive and is not claimed.

## Baseline executed before any change

| Check | Command | Result |
|---|---|---|
| Install | `uv sync --frozen --extra ml --extra research --extra neuro` | OK, `.venv` 1.6 GB |
| SQLite tests | `uv run pytest -q` | **84 passed, 2 skipped** (31 s) |
| PostgreSQL 16 tests | `TEST_DATABASE_URL=postgresql+psycopg://…/bh_test uv run pytest -q` | **85 passed, 1 skipped** (40 s) |
| Lint / format / types | `ruff check`, `ruff format --check`, `mypy backend/app ml` | all pass (141 files, 89 sources) |
| Migrations | `alembic upgrade head` + `alembic check` on PostgreSQL | upgrade OK, no drift |
| Core-only import | locked core deps only (`uv export --no-dev`), `import app.main` | OK, 479 MB venv |

Differences from the Phase 4 record (86 PG; 85 SQLite + 1 skip):

- One additional skip in both runs: `test_research.py:352` needs an offline-trained artifact that
  lives in the git-ignored `artifacts/` directory and is not in the archive. Not a regression.
- With only `--extra ml` the suite fails to collect (`networkx` from `ml/research/causal.py`), and
  with `ml+research` one test fails (`mne`). The full suite needs all three extras; the API does not.

## Implemented functionality (reused, not rebuilt)

| Area | Where | State |
|---|---|---|
| CGM import (LibreView, Dexcom, generic CSV, Nightscout), DST-safe UTC parsing, unit conversion | `app/glucose/processing.py`, `app/api/clinical.py` | Working, tested |
| CGM summary metrics (TIR, CV, coverage, gap rules) | `glucose/processing.metrics` | Working |
| Meal response `iauc-v1-premeal15min-positive-linear-maxgap15` + signed variant | `glucose/processing.meal_response` | Working; returns iAUC, baseline, peak, time-to-peak only |
| Food composition with missing-value propagation | `app/nutrition/composition.py` | Working |
| Swiss FSVO workbook import with explicit mapping | `app/nutrition/swiss.py`, `scripts/import_swiss.py`, `documentation/swiss-v7.1-mapping.json` | Working; workbook not redistributed |
| Labs, same-specimen HOMA-IR, medications, medical history, wearables | `app/api/routes.py`, `app/api/clinical.py` | Working |
| Microbiome MetaPhlAn/HUMAnN import + CLR | `app/microbiome/processing.py` | Import only; no features in models |
| Care episodes (11-state machine), challenges field, diary, lab review | `app/product/*` | Working; challenge is a JSON list with required keys, no scheduling/repeatability |
| Exact-match meal-response profile | `product/routes.meal_profile` | Working; fingerprint = sorted (food, grams) + preparation |
| Conventional OR-Tools optimizer | `ml/nutritional_optimization/optimizer.py` | Working; quantities in 50 g units, same items every day, fixed 30/35/35 split |
| Plans with exact-version clinician approval | `/nutrition/plans`, `/approve` | Working |
| features-v1 (14 features) | `ml/feature_engineering/features.py` | Working; no history, meds, labs, microbiome |
| Model registry + gated inference with abstention | `ml/model_registry/inference.py`, `/predictions/glucose` | Working; only on recorded meals |
| Hierarchical offset personalization | `ml/adaptive/personalization.py` | Working; negative real-data result |
| Research: NHANES baselines, PyMC, causal DAG, VOI, N-of-1, synthetic copula | `ml/research/*`, `app/research/*` | Working |
| Brain health: competing formulations, neuro records, learning snapshots, adaptive meal state | `app/brain_health/*` | Working |

## Incomplete functionality relevant to this phase

1. No extended response descriptors (pre-meal trend, signed + positive together, recovery,
   previous-meal exposure, context, quality grade, reproducibility).
2. No published-convention comparator for iAUC; v1 differs from Weizmann methods in baseline.
3. No versioned extended feature pipeline (history, labs, medications, microbiome, missingness).
4. Meal memory is exact-match only; no similarity retrieval or evidence tiers.
5. No prospective (unconsumed) meal analysis; prediction endpoint requires a recorded meal.
6. Planner returns one repeated food list; no recipes, structured meals, variety, modes B/C.
7. No random-slope or regularized individual models; no abstention by out-of-distribution.
8. No minimum-dataset / ablation study across data domains.
9. Synthetic generator is a 14-day snapshot (20 patients) plus NHANES copula; no 12-week journeys.
10. No standardized-challenge protocol objects, calibration-progress API, or longitudinal export.
11. Backend-only Compose did not exist; full Compose startup was never verified (disk).
12. Raw datasets (`research/raw`) and the Swiss workbook are absent from the archive.

## Scientific limitations carried forward (must remain visible)

- NHANES PHQ-9 MAE 2.552585 (conventional) vs 2.556298 (+metabolic): no added value.
- Duke→BUT external R² ≈ 0 or negative (CatBoost −0.0027, MAE 57.186).
- Hierarchical offset personalization: no consistent gain at 5/10/20/40 meals; 40-meal BUT n = 2.
- Bayesian interval coverage 90.4 % → 94.9 % at the price of ~41.5 % wider intervals.
- BUT has no fiber; Duke n = 14 people; time axes are de-identified/shifted.

## Integration opportunities

- Store extended responses as derived, recomputable views (no duplicate meal/measurement tables).
- Reuse `Episode.challenges` + `requirements` for calibration episodes; add challenge records.
- Reuse `NutritionPlan` + `ClinicalApproval` for 7-day plans (exact-version approval preserved).
- Reuse `ModelVersion`/abstention semantics for experimental individual calibration.
- Reuse `access_patient`, `clinician`, `audit`, consent checks on every new route.

## Outstanding dependencies

- Licensed data: HPP (controlled, DAC), Weizmann/DayTwo proprietary algorithm (not available).
- CGMacros: open on PhysioNet under a non-commercial licence → research-only artifacts.
- Swiss FSVO workbook: public download; attribution required; allergen curation still manual.
- Clinical/regulatory: all Phase 4 release gates remain closed.
