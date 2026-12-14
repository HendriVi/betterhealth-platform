# Reproduction, API and deployment notes

## 1. Reproduce every number in `02-results.md`

From `platform/`, Python 3.12, uv:

```bash
export UV_SYSTEM_CERTS=1 PYTHONPATH=backend:.
uv sync --frozen --extra ml --extra research
uv run python scripts/weizmann_download_cgmacros.py   # CGMacros 1.0.0, SHA-256 checked
uv run python scripts/research_download_cgm.py        # Duke 1.1.3 + BUT 1.0.0, SHA256SUMS checked
                                                      # (stops at the Shanghai rights guard afterwards: expected)
uv run pytest -q backend/tests/test_zeevi2015.py      # 13 unit tests, synthetic inputs
uv run python scripts/zeevi_reconstruct.py            # ~1 h on 4 CPUs; --quick for a smoke run
uv run python scripts/zeevi_reconstruct.py --only population   # one section
```

- Outputs: `research/zeevi2015/reports/{preprocessing,population,ablation,external,personalization,seeds}.json`.
  Aggregate metrics only; no row-level data, no fitted model.
- Seeds are fixed (0); bootstrap uses 1,000 participant resamples. Library versions are written into
  every report. Re-running on the same versions gives identical numbers except where XGBoost/LightGBM
  multithreading introduces floating-point reordering (see `seeds.json` for seed sensitivity).
- Raw data stay in `research/raw/` (git-ignored, not redistributed).

## 2. Python API (`ml/zeevi2015`)

```python
from ml.zeevi2015.datasets import load_cgmacros, load_duke, load_but, Cohort
from ml.zeevi2015.features import build_table, GROUPS          # one row per qualifying meal
from ml.zeevi2015.iauc import iauc_zeevi, premeal_features     # outcome + CGM features
from ml.zeevi2015.meals import preprocess_meals, MealFilterConfig
from ml.zeevi2015.models import ZeeviSGB, ZEEVI_FAMILY          # predictor + library equivalents
from ml.zeevi2015.evaluation import lopo_predict, point_metrics, bootstrap, lopo_conformal
from ml.zeevi2015.personalization import eb_offset, eb_carb_slope, variance_components
```

| Function | Input | Output |
|---|---|---|
| `iauc_zeevi(t_min, glucose_mgdl, meal_min, interval_min=5, max_gap_min=15)` | readings on a minute axis | `IaucResult(status, iauc [mg/dl·h], baseline, peak_delta)`; `status != "ok"` names the exclusion reason |
| `preprocess_meals(meals, connection, cfg)` | meal log (`subject_id, t_min, energy, carbohydrate, protein, fat, …`), `{subject: (first, last)}` | filtered meals + per-filter counts |
| `build_table(cohort)` | a `Cohort` | training table + audit counts |
| `ZeeviSGB(...)` | sklearn estimator interface (`fit`, `predict`) | per-tree sampled stochastic GB; `feature_use_` = number of trees using each feature (Zeevi's selection statistic) |
| `lopo_predict(df, make, features, seed, n_jobs)` | table, model factory, feature list *or* in-fold selector | out-of-person predictions |
| `point_metrics(y, p, groups)` | | Pearson R, R², MAE, RMSE, calibration slope/intercept, within-person Spearman and pair concordance |
| `bootstrap(y, preds, groups, reps, seed, ref)` | | participant-bootstrap 95% CIs and paired differences vs `ref` |
| `eb_offset(...)`, `eb_carb_slope(...)` | person's earlier meals + population predictions | adapted predictions |

To train on new data, build a `Cohort` (glucose series in mg/dl per subject, meal log, optional
subject table) and call `build_table`; every later step is dataset-agnostic.

## 3. HTTP API

The existing backend (`backend-v0.2.0-rc2`, 166 OpenAPI paths) already exposes the product-side
workflow under `/api/v1/precision` — measured responses, calibration protocols, prospective-meal
comparison and the weekly planner (see `weizmann-extension-reproduction.md` §6). Its rules apply
unchanged: experimental predictions require research consent and a clinical/research role, never
reach patients, and a population prior is never installed automatically.

**This reconstruction adds no HTTP endpoint**, deliberately:
- the only cohort large enough to train it (CGMacros) is non-commercial, so no deployable model can
  be built from it;
- the commercially usable cohorts (Duke, BUT; 76 people) do not transfer to other cohorts (results §5).

The integration point, once a legitimately trained and externally validated model exists, is the
existing research-only population-prior slot (`ml/model_registry`, manifest with `allowed_uses` and
licence) used by planner mode C. The predictor would be registered there, not wired in directly.

## 4. Deployment

No deployment of this predictor is recommended at present (see `05-roadmap.md`). The backend
deployment procedure itself is unchanged: `documentation/deployment.md`.
