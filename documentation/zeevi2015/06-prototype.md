# 06 · Glucose-response prototype (internal use only)

Status: **experimental research milestone; not clinically validated; never shown to patients.**
The default bundle (`zeevi-prototype`) is trained on Duke + BUT only, the initial commercially
eligible research candidate, **subject to dataset-rights verification** (its manifest carries
`rights_verification.status = "pending"` until a person verifies the terms; staging/production
refuse it until then). CGMacros is used only for non-commercial research
(`zeevi-prototype-research-nc`, explicit `--non-commercial-research`). The tests exercise the full
chain only on SYNTHETIC customer data. No real BetterHealth customer data was available or used.
Prospective validation: `documentation/glucose-response-validation-protocol.md`.

## 1. What was built

| Step | What it does | Where |
|---|---|---|
| Pooled model | CatBoost (Zeevi hyper-parameters) trained on every qualifying meal of CGMacros + Duke + BUT; 34 feature columns = 28 Zeevi features + 5 CGMacros extras; target = 2-h iAUC (mg/dl·h, Zeevi convention) | `ml/zeevi2015/prototype.py`, `scripts/zeevi_prototype_train.py` |
| Import pipeline | LibreView and Dexcom Clarity exports (unchanged files, mg/dL or mmol/L, 15- or 5-min), meal log CSV, blood-panel CSV with explicit units, participants CSV → same `Cohort` and feature table as the public data | `ml/zeevi2015/betterhealth.py` |
| Per-person calibration | Empirical-Bayes offset (`personalization.eb_offset`); switches on at **10 scored meals**; variance components from out-of-fold residuals | `PrototypePredictor.calibration` |
| Retraining | Public + customer data; accuracy only on people the model never saw (person-grouped CV, per source, leave-one-source-out, 10-meal calibration check, carbohydrate-only baseline) | `scripts/zeevi_prototype_train.py --betterhealth-dir D` |
| API | `POST /api/v1/precision/patients/{id}/glucose-response-predictions` | `app/precision/routes.py`, `app/precision/glucose_model.py` |
| Planner | Weekly plan mode C with `"response_model": "zeevi-prototype"`: per-recipe prediction is the planner's secondary cost; plan carries `predicted_response_ranking_by_slot` | `routes._prototype_recipe_estimates` |
| Synthetic test chain | Generated Libre/Dexcom exports, meal log, mixed-unit labs → import → train → calibrate → API → planner | `ml/zeevi2015/synthetic.py`, `backend/tests/test_glucose_prototype.py` |

## 2. Commands

```bash
cd platform && export UV_SYSTEM_CERTS=1 PYTHONPATH=backend:.
# default: Duke + BUT (commercially eligible candidate, rights verification pending)
uv run python scripts/zeevi_prototype_train.py
# non-commercial research model including CGMacros (CC BY-NC-SA 4.0) -> zeevi-prototype-research-nc
uv run python scripts/zeevi_prototype_train.py --sources cgmacros,duke,but --non-commercial-research
# public + BetterHealth exports (layout in ml/zeevi2015/betterhealth.py)
uv run python scripts/zeevi_prototype_train.py --betterhealth-dir /secure/path/export-2027-01
# synthetic export for trying the pipeline
uv run python -c "from ml.zeevi2015.synthetic import write_synthetic_export as w; w('/tmp/bh')"
```

Output: `<model_artifact_root>/precision/zeevi-prototype/{model.cbm, bundle.json, report.json}`
(non-commercial research model: `zeevi-prototype-research-nc`; the API only ever loads
`zeevi-prototype`)
(`artifacts/` is git-ignored). **Never commit these files**: the repository is public, the
weights are derived from CGMacros (share-alike, non-commercial) and, after retraining, from
customer data. The model file is CatBoost's own format (no pickle) and is checked against the
SHA-256 in `bundle.json` on every load. The backend never installs a bundle by itself; in
staging/production it refuses one with non-commercial sources, synthetic data or unverified
dataset rights (HTTP 409). The Docker image installs neither the bundle (`artifacts` is
docker-ignored) nor the `ml` extra (catboost); there the endpoint answers 409 "not installed" or
"needs the optional `ml` extra", and the rest of the application is unaffected.

## 3. Customer data format

```
<dir>/participants.csv   participant_id, age, sex, bmi  (or weight_kg, height_cm)
<dir>/meals.csv          participant_id, timestamp, timezone, energy_kcal, carbohydrate_g,
                         protein_g, fat_g, [fiber_g], [sugars_g], [weight_g]
<dir>/blood.csv          participant_id, analyte, value, unit, [measured_at]
<dir>/cgm/<participant_id>__libre.csv    LibreView export as downloaded
<dir>/cgm/<participant_id>__dexcom.csv   Dexcom Clarity export as downloaded
<dir>/import.json        optional {"libre_timestamp_format": "%d-%m-%Y %H:%M", ...}
```

Accepted lab units (anything else is rejected and listed, never guessed):

| Analyte | Units → canonical |
|---|---|
| hba1c | `%`; `mmol/mol` → NGSP % = 0.09148 × IFCC + 2.152 |
| fasting_glucose | `mg/dL`; `mmol/L` × 18.0182 |
| fasting_insulin | `uIU/mL`, `mIU/L`; `pmol/L` ÷ 6 |
| triglycerides | `mg/dL`; `mmol/L` × 88.57 |
| total_cholesterol, hdl, ldl | `mg/dL`; `mmol/L` × 38.67 |

An optional `caffeine_mg` column is recorded as meal context (`context_recorded_not_modelled`);
it is not a model feature. Meal times are converted with the stated IANA time zone and never
shifted. Meals lacking energy,
carbohydrate, protein or fat are rejected (Zeevi filter iv). The six Zeevi meal filters and the
iAUC definition are applied exactly as for the public data. Libre's 15-min history is handled by
scaling the "≥80 % of readings" rule and the gap tolerance (22.5 min) to the sensor's interval.

## 4. Prediction for a meal that has not been eaten

The model was trained with pre-meal context (glucose trend before the meal, recent intake). For a
planned meal that context does not exist yet, so each prediction reports its `context_source`:

1. `measured` — `consumed_at` given and CGM covers the 4 h before it (an "eat it now" question);
2. `typical_personal` — medians of the person's own scored meals within 2 h of that time of day;
3. `typical_population` — training medians for that time-of-day bin.

The calibration offset is added once the person has ≥ 10 scored meals. It shifts the level of all
of that person's predictions by the same amount; **it cannot change which of two meals ranks
lower for that person**. Ranking comes from the population model alone.

Each prediction has `status` `experimental_prediction` or `abstained`. It abstains (no estimate,
reasons listed) when energy, carbohydrate, protein or fat is missing, when energy, carbohydrate,
protein, fat or fiber lies outside the range seen in training (`feature_ranges` in the bundle),
or when the output is not finite. Abstained meals are never ranked (`not_ranked_abstained`).

`pooled_residual_range_80` = estimate + the 10th/90th percentile of out-of-fold residuals pooled
over all training people, clipped at 0 and always ordered `low ≤ estimate ≤ high`. It is **not a
validated individual prediction interval** and every response says so (`range_qualification`).
In the SAP dry run its coverage was 0.79 overall but as low as 0.42 for single people.

In mode C, only recipes that pass the planner's eligibility screen (allergens, restrictions,
slots) are scored and ranked; excluded recipes are never ranked. The ranking is shown only in the
clinician view of a research draft, with the range qualification; patient views stay
calorie-free and never show predictions.

## 5. Results

Public data only (no customer data exists yet). Full reports:
`research/zeevi2015/reports/prototype-cgmacros-duke-but.json` (all three sources,
non-commercial research only) and `prototype-duke-but.json` (default candidate). 5-fold person-grouped CV, seed 0, 4,000 trees.
Every number below is on people the scoring model never saw.

**A. Pooled model, accuracy on unseen people from cohorts it did see** (3,147 meals, 121 people)

| Test people from | Prototype R / R² / MAE | Carbohydrate-only line R / MAE | Within-person Spearman (median) |
|---|---|---|---|
| CGMacros (45) | 0.60 / 0.36 / 31.7 | 0.18 / 38.1 | 0.64 |
| BUT (63) | 0.50 / 0.25 / 15.5 | 0.29 / 21.5 | 0.57 |
| Duke (13) | 0.47 / 0.22 / 22.6 | 0.33 / 25.7 | 0.60 |
| All pooled | 0.62 / 0.38 / 22.4 | 0.19 / 28.3 | 0.60 |

The pooled R (0.62) is flattered by differences *between* cohorts (CGMacros responses are about
twice BUT's); read the per-source rows. MAE is in mg/dl·h of 2-h iAUC.

**B. Unseen cohort (leave-one-source-out: train on the other two)** — this is the situation of a
new sensor/population such as BetterHealth customers before any of their data is in training.

| Held-out cohort | R | R² | MAE | Mean observed → predicted |
|---|---|---|---|---|
| CGMacros | 0.27 | −0.04 | 36.2 | 53.8 → 35.8 (under-predicts by a third) |
| BUT | 0.42 | 0.10 | 17.7 | 28.7 → 30.7 |
| Duke | 0.44 | 0.19 | 23.1 | 36.4 → 34.4 |

Accuracy drops sharply for a cohort the model has not seen. This is consistent with the external-
validation failure in `02-results.md` §4: **the prototype should not be trusted for BetterHealth
customers until their own data is in training and the unseen-people report is re-run.**

**C. Per-person calibration after 10 meals** (people with ≥ 15 scored meals; first 10 as history)

| People from | People | MAE without → with offset | Change | People improved |
|---|---|---|---|---|
| CGMacros | 44 | 30.8 → 27.8 | −9.8 % | 28 / 44 |
| BUT | 61 | 15.9 → 15.6 | −1.4 % | 32 / 61 |
| Duke | 11 | 24.7 → 24.6 | −0.7 % | 5 / 11 |
| All | 116 | 22.5 → 21.1 | −5.9 % | 65 / 116 |

The offset helps where people differ in their overall level (CGMacros) and barely anywhere else.
It never changes a person's meal ranking.

**D. Commercial-sources-only model (Duke + BUT)**: unseen-people R 0.49, MAE 16.8 (BUT 0.50 /
15.6, Duke 0.44 / 24.0); leave-one-source-out R 0.36 (BUT) and 0.42 (Duke); calibration −1.7 %.
Its manifest permits commercial use (ODC-By + CC BY attribution); it has not been evaluated on any
population like BetterHealth's.

**E. Synthetic chain** (`backend/tests/test_glucose_prototype.py`, 13 tests): import of Libre
(mmol/L and mg/dL, 15 min) and Dexcom (5 min) exports and SI/conventional labs; training; checksum
and licence refusal; calibration switching on exactly at 10 meals; API gating (patient 403, no
consent 403, no bundle 409, missing nutrients 422, production refusal); ranking; mode-C plan with
per-slot ranking that stays an unapprovable research draft; ordered and qualified ranges;
abstention; ineligible recipes never ranked; missing `ml` extra. These tests prove the software works;
the synthetic numbers say nothing about real glucose responses.

**Not tested**: real LibreView/Dexcom files from BetterHealth's devices and locales, real lab
reports, any customer population, prospective accuracy, any clinical outcome.

## 6. Rules kept

- Experimental output: clinician/dietitian/researcher role + patient research consent + a
  research authorization reference; patients get 403. Audited (`glucose_response.predict`).
- Nothing is recorded: the endpoint never creates meals or observations.
- Mode C plans stay `research_draft` and cannot be approved. Mode C without
  `response_model` is unchanged (still needs a fitted calibration).
- The existing prospective meal comparison is untouched: it still gives no score or ranking.
  Ranking exists only in this experimental, research-gated path.
- No people are linked across datasets; customer ids are prefixed `betterhealth:`.
